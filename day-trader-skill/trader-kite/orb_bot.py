#!/usr/bin/env python3
"""Opening-range breakout (ORB) bot for NIFTY / BANK NIFTY / SENSEX options on Kite.
Standard library only.

This file only DECIDES. It reads a state file of Kite data (fetched through the
Kite connector: 5-minute index candles, today's orders and positions, option
quotes) and prints, as JSON, the exact Kite order calls to make. It never talks
to Kite itself and never places anything: every order it proposes still goes to
the account holder for approval in Kite (see SKILL.md).

The strategy, one trade per underlying per day:
  1. Opening range = the first 15 minutes (09:15 to 09:30 IST, three 5-minute bars).
  2. The first completed 5-minute bar to CLOSE outside the range sets the day's
     direction: above the high -> buy the ATM call (CE); below the low -> buy
     the ATM put (PE). Options are only ever bought, never written.
  3. Entry: a LIMIT buy, immediate-or-cancel, a little above the option's last
     price, sized so the loss at the stop fits max_loss_per_trade_inr.
  4. Stop: option premium minus stop_pct, placed as an SL order once filled.
     Target: entry + reward_risk x risk.
  5. Exit early on the target, or when the index closes back through the middle
     of the opening range, and always by the square-off time.

Commands (each reads --state FILE, or JSON on stdin):
  signal   -> is there an entry? which contract to look up?
  order    -> the entry order and its stop / target, once the contract is quoted
  manage   -> stop orders to place and exits to make for open bot positions
"""

import argparse
import datetime as dt
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "trader-exit"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from market_calendar_indian import is_market_open, holiday_list_warning  # noqa: E402
from exit_indian import round_to_tick  # noqa: E402

CONFIG_FILE = os.path.join(ROOT, "config_indian.json")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SESSION_OPEN = dt.time(9, 15)
BAR = dt.timedelta(minutes=5)
WEEKLY_MONTH_CODES = "123456789OND"
LIVE_ORDER = {"OPEN", "TRIGGER PENDING", "AMO REQ RECEIVED", "OPEN PENDING", "VALIDATION PENDING",
              "PUT ORDER REQ RECEIVED", "MODIFY PENDING", "MODIFY VALIDATION PENDING", "TRIGGER PENDING"}
DEAD_ORDER = {"REJECTED", "CANCELLED"}

DEFAULTS = {
    "enabled": True,
    "mode": "approve",              # "approve": propose orders for approval; "paper": propose nothing to place
    "tag": "ORBBOT",                # Kite order tag that marks the bot's orders
    "product": "MIS",
    "underlyings": {
        "NIFTY": {"spot_id": "NSE:NIFTY 50", "spot_token": 256265, "exchange": "NFO", "strike_step": 50},
    },
    "directions": ["CE", "PE"],
    "orb_minutes": 15,
    "entry_end": "14:00",           # no new entries once the signal bar closes after this
    "squareoff": "14:55",           # exit everything from this time
    "max_signal_age_minutes": 45,   # skip a breakout that happened longer ago than this
    "skip_expiry_day": True,        # on expiry day, trade the next expiry instead
    "budget_inr": 50000,
    "stop_pct": 25,
    "reward_risk": 2,
    "min_premium": 20,
    "max_premium": 500,
    "entry_buffer_pct": 1,          # limit price above the last price, to get filled
    "exit_buffer_pct": 2,           # limit price below the last price, to get out
}


# --------------------------------------------------------------------------- helpers


def load_config(path=CONFIG_FILE):
    """Risk limits from config_indian.json plus its "kite_bot" section over DEFAULTS."""
    raw = {}
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    cfg = dict(DEFAULTS)
    cfg.update(raw.get("kite_bot", {}))
    for key, default in (("max_loss_per_trade_inr", 2000), ("max_daily_loss_inr", 5000), ("max_trades_per_day", 3)):
        cfg[key] = raw.get(key, default)
    # max_trades_per_day counts the entries of every bot (this one and the SMC bot)
    cfg["count_tags"] = [cfg["tag"], raw.get("smc_bot", {}).get("tag", "SMCBOT")]
    return cfg


def hhmm(s):
    return dt.datetime.strptime(s, "%H:%M").time()


def parse_ist(value):
    """ISO timestamp -> naive IST datetime (an offset, if any, is converted to IST)."""
    t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if t.tzinfo is not None:
        t = t.astimezone(IST).replace(tzinfo=None)
    return t


def unwrap(obj, key="data"):
    """Kite connector results wrap lists in {"data": [...]}; accept either."""
    if isinstance(obj, dict) and key in obj:
        return obj[key]
    return obj if obj is not None else []


def candles_of(raw):
    out = []
    for c in unwrap(raw):
        try:
            out.append({"start": parse_ist(c["date"]), "open": float(c["open"]), "high": float(c["high"]),
                        "low": float(c["low"]), "close": float(c["close"])})
        except (KeyError, TypeError, ValueError):
            continue
    out.sort(key=lambda c: c["start"])
    return out


def opening_range(candles, day, minutes=15):
    """(high, low) of the first `minutes` of `day`, or None while it is incomplete."""
    start = dt.datetime.combine(day, SESSION_OPEN)
    end = start + dt.timedelta(minutes=minutes)
    bars = [c for c in candles if start <= c["start"] < end]
    if len(bars) < minutes // 5:
        return None
    return max(c["high"] for c in bars), min(c["low"] for c in bars)


def completed(candles, now):
    """Bars that have closed by `now`."""
    return [c for c in candles if c["start"] + BAR <= now]


def first_breakout(candles, day, now, minutes=15):
    """The first completed bar after the opening range to close outside it."""
    orr = opening_range(candles, day, minutes)
    if orr is None:
        return None, None
    high, low = orr
    range_end = dt.datetime.combine(day, SESSION_OPEN) + dt.timedelta(minutes=minutes)
    for c in completed(candles, now):
        if c["start"] < range_end or c["start"].date() != day:
            continue
        if c["close"] > high:
            return orr, {"side": "CE", "bar": c}
        if c["close"] < low:
            return orr, {"side": "PE", "bar": c}
    return orr, None


def atm_strike(spot, step):
    return int(round(spot / step) * step)


def is_monthly_expiry(expiry, expiries):
    """The last listed expiry of its month is the monthly contract."""
    same_month = [e for e in expiries if (e.year, e.month) == (expiry.year, expiry.month)]
    return expiry == max(same_month)


def option_symbol(name, expiry, strike, kind, monthly):
    """NSE/BSE option trading symbol: NIFTY26D0825800CE (weekly), NIFTY26DEC25800CE (monthly)."""
    yy = expiry.strftime("%y")
    if monthly:
        return f"{name}{yy}{expiry.strftime('%b').upper()}{strike}{kind}"
    return f"{name}{yy}{WEEKLY_MONTH_CODES[expiry.month - 1]}{expiry.day:02d}{strike}{kind}"


def pick_expiry(expiries, today, skip_expiry_day=True):
    ahead = sorted(e for e in expiries if e > today or (e == today and not skip_expiry_day))
    return ahead[0] if ahead else None


def bot_orders(orders, tag):
    return [o for o in unwrap(orders) if (o.get("tag") or "") == tag]


def bot_entries(orders, tag, underlying=None):
    out = []
    for o in bot_orders(orders, tag):
        if o.get("transaction_type") != "BUY" or o.get("status") in DEAD_ORDER:
            continue
        if underlying and not str(o.get("tradingsymbol", "")).startswith(underlying):
            continue
        out.append(o)
    return out


def entries_today(orders, cfg):
    """Entries of every bot listed in cfg["count_tags"] (for max_trades_per_day)."""
    out = []
    for tag in dict.fromkeys(cfg.get("count_tags") or [cfg["tag"]]):
        out.extend(bot_entries(orders, tag))
    return out


def day_pnl(positions):
    total = 0.0
    for p in unwrap(positions):
        if p.get("exchange") in ("NFO", "BFO"):
            total += float(p.get("pnl", 0) or 0)
    return total


def none(reason, **extra):
    out = {"action": "none", "reason": reason}
    out.update(extra)
    return out


# --------------------------------------------------------------------------- signal


def signal(state, cfg):
    """Decide whether an underlying has a fresh entry signal, and which contract it needs."""
    now = parse_ist(state["now"])
    underlying = state.get("underlying", "NIFTY")
    spec = cfg["underlyings"].get(underlying)
    if not cfg.get("enabled", True):
        return none("bot disabled in config (kite_bot.enabled = false)")
    if spec is None:
        return none(f"{underlying} is not configured in kite_bot.underlyings")
    ok, why = is_market_open(now)
    if not ok:
        return none(why)
    warning = holiday_list_warning(now)

    orders, positions = state.get("orders", []), state.get("positions", [])
    if bot_entries(orders, cfg["tag"], underlying):
        return none(f"already traded {underlying} today (one ORB trade per underlying per day)")
    if len(entries_today(orders, cfg)) >= cfg["max_trades_per_day"]:
        return none(f"reached max_trades_per_day ({cfg['max_trades_per_day']})")
    pnl = day_pnl(positions)
    if pnl <= -cfg["max_daily_loss_inr"]:
        return none(f"daily loss ₹{-pnl:,.2f} has reached the ₹{cfg['max_daily_loss_inr']:,} limit")

    candles = candles_of(state.get("candles"))
    orr, brk = first_breakout(candles, now.date(), now, cfg["orb_minutes"])
    if orr is None:
        return none("opening range is still forming")
    high, low = orr
    if brk is None:
        return none(f"no close outside the range {low:,.2f} - {high:,.2f} yet", or_high=high, or_low=low)
    side, bar = brk["side"], brk["bar"]
    bar_close_time = bar["start"] + BAR
    info = {"or_high": high, "or_low": low, "side": side,
            "signal_bar": bar["start"].strftime("%H:%M"), "signal_close": bar["close"]}
    if side not in cfg["directions"]:
        return none(f"first breakout was {side}, which is not in kite_bot.directions", **info)
    if bar_close_time.time() > hhmm(cfg["entry_end"]):
        return none(f"breakout bar closed after the {cfg['entry_end']} entry cut-off", **info)
    age = (now - bar_close_time).total_seconds() / 60
    if age > cfg["max_signal_age_minutes"]:
        return none(f"breakout at {info['signal_bar']} is {age:.0f} min old "
                    f"(limit {cfg['max_signal_age_minutes']})", **info)
    last = completed(candles, now)[-1]
    if (side == "CE" and last["close"] <= high) or (side == "PE" and last["close"] >= low):
        return none(f"price closed back inside the range at {last['start'].strftime('%H:%M')}", **info)

    return lookup(state, underlying, spec, side, float(state.get("spot_ltp") or last["close"]), now, cfg, info,
                  warning)


def lookup(state, underlying, spec, side, spot, now, cfg, info, warning=None):
    """The ATM option contract to confirm and quote before the entry order."""
    expiries = sorted(dt.date.fromisoformat(e) for e in state.get("expiries", []))
    expiry = pick_expiry(expiries, now.date(), cfg["skip_expiry_day"])
    if expiry is None:
        return none("no usable option expiry in the state file", **info)
    strike = atm_strike(spot, spec["strike_step"])
    symbol = option_symbol(underlying, expiry, strike, side, is_monthly_expiry(expiry, expiries))
    out = {"action": "lookup", "underlying": underlying, "spot": spot, "strike": strike,
           "expiry": expiry.isoformat(), "tradingsymbol": symbol, "id": f"{spec['exchange']}:{symbol}",
           "exchange": spec["exchange"]}
    out.update(info)
    if warning:
        out["warning"] = warning
    return out


# --------------------------------------------------------------------------- order


def levels(entry_price, cfg, tick):
    stop = round_to_tick(entry_price * (1 - cfg["stop_pct"] / 100), tick, "down")
    risk = round(entry_price - stop, 2)
    target = round_to_tick(entry_price + cfg["reward_risk"] * risk, tick, "down")
    return stop, risk, target


def stop_order_call(tradingsymbol, exchange, qty, stop, cfg, tick):
    limit = round_to_tick(stop * (1 - cfg["exit_buffer_pct"] / 100), tick, "down")
    return {"mode": "place", "variety": "regular", "exchange": exchange, "tradingsymbol": tradingsymbol,
            "transaction_type": "SELL", "quantity": qty, "product": cfg["product"], "order_type": "SL",
            "trigger_price": stop, "price": max(limit, tick), "validity": "DAY", "tag": cfg["tag"]}


def order(state, cfg):
    """Turn a lookup signal plus the option's quote into the entry order."""
    sig, quote = state["signal"], state["quote"]
    if sig.get("action") != "lookup":
        return none("no signal to act on")
    if not cfg.get("enabled", True):
        return none("bot disabled in config (kite_bot.enabled = false)")
    ltp = float(quote.get("last_price") or 0)
    lot = int(quote.get("lot_size") or 0)
    tick = float(quote.get("tick_size") or 0.05)
    if ltp <= 0 or lot <= 0:
        return none(f"no usable quote for {sig['tradingsymbol']} (last_price {ltp}, lot_size {lot})")
    if not (cfg["min_premium"] <= ltp <= cfg["max_premium"]):
        return none(f"premium ₹{ltp} is outside ₹{cfg['min_premium']} - ₹{cfg['max_premium']}")

    entry = round_to_tick(ltp * (1 + cfg["entry_buffer_pct"] / 100), tick, "up")
    stop, risk, target = levels(entry, cfg, tick)
    units = min(cfg["max_loss_per_trade_inr"] / risk, cfg["budget_inr"] / entry)
    lots = int(math.floor(units / lot))
    if lots < 1:
        return none(f"one lot ({lot} x ₹{risk} risk = ₹{lot * risk:,.2f}, cost ₹{lot * entry:,.2f}) "
                    f"does not fit max loss ₹{cfg['max_loss_per_trade_inr']:,} / budget ₹{cfg['budget_inr']:,}")
    qty = lots * lot
    plan = {"tradingsymbol": sig["tradingsymbol"], "side": sig["side"], "lots": lots, "quantity": qty,
            "entry_limit": entry, "stop": stop, "target": target, "risk_per_unit": risk,
            "max_loss_inr": round(qty * risk, 2), "cost_inr": round(qty * entry, 2),
            "reward_inr": round(qty * (target - entry), 2)}
    call = {"mode": "place", "variety": "regular", "exchange": sig["exchange"],
            "tradingsymbol": sig["tradingsymbol"], "transaction_type": "BUY", "quantity": qty,
            "product": cfg["product"], "order_type": "LIMIT", "price": entry, "validity": "IOC",
            "tag": cfg["tag"]}
    if cfg["mode"] == "paper":
        return {"action": "paper", "plan": plan, "would_place": call}
    return {"action": "place", "plan": plan, "call": call,
            "why": (sig.get("why") or f"{sig['underlying']} closed {'above' if sig['side'] == 'CE' else 'below'} "
                                      f"the opening range at {sig['signal_bar']}")
                   + f": buy {lots} lot(s) of {sig['tradingsymbol']}"}


# --------------------------------------------------------------------------- manage


def manage(state, cfg, invalidate=None):
    """Stop orders to place and exits to make for the bot's open positions.

    `invalidate(state, cfg, sym, now)` returns a reason to exit early, or None;
    the default is the ORB rule (the index back through the range middle)."""
    invalidate = invalidate or invalidated
    now = parse_ist(state["now"])
    orders = unwrap(state.get("orders", []))
    mine = bot_orders(orders, cfg["tag"])
    entry_symbols = {o.get("tradingsymbol") for o in bot_entries(orders, cfg["tag"])}
    quotes = state.get("quotes", {})
    ticks = state.get("ticks", {})
    actions, notes = [], []
    held = set()

    for p in unwrap(state.get("positions", [])):
        sym, qty = p.get("tradingsymbol"), int(p.get("quantity", 0) or 0)
        if sym not in entry_symbols or p.get("product") != cfg["product"] or qty == 0:
            continue
        held.add(sym)
        if qty < 0:
            notes.append(f"{sym}: position is SHORT {qty}; the bot only buys options. Check it by hand.")
            continue
        exchange = p.get("exchange", "NFO")
        tick = float(ticks.get(sym, 0.05))
        ltp = float(quotes.get(sym, p.get("last_price", 0)) or 0)
        avg = float(p.get("average_price", 0) or 0)
        stop, _risk, target = levels(avg, cfg, tick)
        stop_order = next((o for o in mine if o.get("tradingsymbol") == sym and o.get("transaction_type") == "SELL"
                           and o.get("order_type") in ("SL", "SL-M") and o.get("status") in LIVE_ORDER), None)

        reason = None
        if now.time() >= hhmm(cfg["squareoff"]):
            reason = f"square-off time {cfg['squareoff']}"
        elif ltp and ltp >= target:
            reason = f"target ₹{target} reached (last ₹{ltp})"
        elif ltp and ltp <= stop:
            # a new SL order would trigger at once with its limit above the market, and a working one
            # that the price has fallen through is stuck there: sell at the market instead
            reason = f"price ₹{ltp} is at or below the stop ₹{stop}"
        else:
            reason = invalidate(state, cfg, sym, now)

        if reason:
            price = max(round_to_tick(ltp * (1 - cfg["exit_buffer_pct"] / 100), tick, "down"), tick) if ltp else None
            if price is None:
                notes.append(f"{sym}: exit due ({reason}) but there is no last price; fetch a quote and run again")
                continue
            if stop_order:
                call = {"mode": "modify", "variety": stop_order.get("variety", "regular"),
                        "order_id": stop_order["order_id"], "order_type": "LIMIT", "price": price, "quantity": qty}
                how = "turn the stop order into a LIMIT sell"
            else:
                call = {"mode": "place", "variety": "regular", "exchange": exchange, "tradingsymbol": sym,
                        "transaction_type": "SELL", "quantity": qty, "product": cfg["product"],
                        "order_type": "LIMIT", "price": price, "validity": "DAY", "tag": cfg["tag"]}
                how = "LIMIT sell"
            actions.append({"kind": "exit", "why": f"{sym}: exit, {reason}: {how} {qty} @ ₹{price}", "call": call})
        elif stop_order is None:
            actions.append({"kind": "stop", "why": f"{sym}: no stop order yet: SL sell {qty} triggering at ₹{stop} "
                                                  f"(entry ₹{avg}, target ₹{target})",
                            "call": stop_order_call(sym, exchange, qty, stop, cfg, tick)})
        else:
            notes.append(f"{sym}: holding {qty}, last ₹{ltp}, stop ₹{stop_order.get('trigger_price')}, target ₹{target}")

    for o in mine:
        if (o.get("transaction_type") == "SELL" and o.get("status") in LIVE_ORDER
                and o.get("tradingsymbol") not in held):
            actions.append({"kind": "cancel", "why": f"{o.get('tradingsymbol')}: position is closed: cancel the "
                                                    f"leftover {o.get('order_type')} sell order",
                            "call": {"mode": "cancel", "variety": o.get("variety", "regular"),
                                     "order_id": o["order_id"]}})

    if cfg["mode"] == "paper":
        return {"action": "paper", "would_do": actions, "notes": notes}
    return {"action": "act" if actions else "none", "actions": actions, "notes": notes}


def invalidated(state, cfg, sym, now):
    """Exit when the index closes back through the middle of the opening range."""
    for underlying in cfg["underlyings"]:
        if not sym.startswith(underlying):
            continue
        if any(sym.startswith(u) and len(u) > len(underlying) for u in cfg["underlyings"]):
            continue
        candles = candles_of(state.get("candles", {}).get(underlying) if isinstance(state.get("candles"), dict)
                             else None)
        orr = opening_range(candles, now.date(), cfg["orb_minutes"])
        done = completed(candles, now)
        if orr is None or not done:
            return None
        mid = (orr[0] + orr[1]) / 2
        last = done[-1]["close"]
        if sym.endswith("CE") and last < mid:
            return f"{underlying} closed at {last:,.2f}, back below the range middle {mid:,.2f}"
        if sym.endswith("PE") and last > mid:
            return f"{underlying} closed at {last:,.2f}, back above the range middle {mid:,.2f}"
    return None


# --------------------------------------------------------------------------- CLI


def main(argv=None):
    parser = argparse.ArgumentParser(description="ORB bot engine for Kite (decides only; never places orders)")
    parser.add_argument("command", choices=["signal", "order", "manage", "config"])
    parser.add_argument("--state", help="State JSON file (default: read stdin)")
    parser.add_argument("--config", default=CONFIG_FILE, help="Config file (default: config_indian.json)")
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    if args.command == "config":
        print(json.dumps(cfg, indent=2))
        return
    if args.state:
        with open(args.state, encoding="utf-8") as fh:
            state = json.load(fh)
    else:
        state = json.load(sys.stdin)
    try:
        result = {"signal": signal, "order": order, "manage": manage}[args.command](state, cfg)
    except (KeyError, ValueError, TypeError) as e:
        print(json.dumps({"action": "error", "reason": f"{type(e).__name__}: {e}"}))
        sys.exit(2)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
