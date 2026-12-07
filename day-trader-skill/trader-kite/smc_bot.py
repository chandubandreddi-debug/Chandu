#!/usr/bin/env python3
"""SMC 5-step bot for NIFTY / BANK NIFTY / SENSEX options on Kite. Standard library only.

The same rules as pine/smc_5step_strategy.pine, replayed bar by bar on the index's
5-minute candles, long and short mirrored:

  1. HTF POI       Price trades into an unfilled higher-timeframe (60-minute) fair value
                   gap, or through the previous day's low (longs) / high (shorts).
  2. Liquidity     Within poi_window bars, a candle wicks past the last swing low and
     sweep         closes back above it (shorts: past the swing high, closes back below).
  3. Displacement  Within sweep_window bars, a strong candle in the trade's direction:
                   body >= disp_atr_mult x ATR(14) and >= disp_body_pct of its range, and
                   (require_mss) a close beyond the last swing on the other side.
  4. FVG           The displacement candle leaves a fair value gap (the next candle's low
                   above the high two bars back; shorts mirrored).
  5. Entry         The index trades back into the gap, to its edge (or middle), within
                   entry_window bars, without first closing through the gap's far side.

When step 5 fills on the index, the bot buys the ATM call (long) or put (short),
using the ORB bot's order and sizing rules (IOC limit, stop at stop_pct below the
premium, reward_risk target, sized to max_loss_per_trade_inr). It exits on the
premium stop or target, when the index reaches the setup's own stop (beyond the
sweep wick) or its reward:risk target, and always at the square-off.

Like orb_bot.py, this file only DECIDES: it reads a state file of Kite data and
prints the Kite order calls to make. It never places anything.

Commands (each reads --state FILE, or JSON on stdin):
  scan     -> every setup the rules found, step by step (for checking against TradingView)
  signal   -> is there an entry? which contract to look up?
  order    -> the entry order and its stop / target, once the contract is quoted
  manage   -> stop orders to place and exits to make for open SMC bot positions
"""

import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import orb_bot  # noqa: E402
from orb_bot import (BAR, CONFIG_FILE, SESSION_OPEN, bot_entries, candles_of, completed, day_pnl,  # noqa: E402
                     hhmm, holiday_list_warning, is_market_open, none, parse_ist, unwrap)

SMC_DEFAULTS = {
    "enabled": True,
    "mode": "approve",
    "tag": "SMCBOT",
    # 1. HTF POI
    "htf_minutes": 60,
    "use_prev_day": True,
    "poi_window": 24,
    # 2. Liquidity sweep
    "swing_len": 3,
    "sweep_window": 12,
    # 3. Displacement
    "disp_atr_mult": 1.2,
    "disp_body_pct": 60,
    "require_mss": True,
    # 4./5. FVG and entry
    "entry_at": "edge",             # "edge" or "middle" of the gap
    "entry_window": 10,
    "index_reward_risk": 2,         # the setup's own target on the index, as in the Pine strategy
    "stop_buffer_points": 0.5,      # beyond the sweep wick (10 ticks of 0.05)
    # session
    "session_start": "09:20",
    "entry_end": "14:30",
    "squareoff": "14:55",
    "max_signal_age_minutes": 12,   # runs every 10 minutes (SCHEDULE.md): act only on a fresh fill
}


def load_config(path=CONFIG_FILE):
    """The ORB bot's settings (underlyings, sizing, risk limits) with the "smc_bot" section over SMC_DEFAULTS."""
    cfg = orb_bot.load_config(path)
    raw = {}
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    cfg.update(SMC_DEFAULTS)
    cfg.update(raw.get("smc_bot", {}))
    cfg["count_tags"] = [raw.get("kite_bot", {}).get("tag", orb_bot.DEFAULTS["tag"]), cfg["tag"]]
    return cfg


# --------------------------------------------------------------------------- the five steps


def htf_key(start, minutes):
    """Which higher-timeframe bar a 5-minute bar belongs to (bars start at 09:15, like Kite's)."""
    offset = (start - dt.datetime.combine(start.date(), SESSION_OPEN)).total_seconds() // 60
    return start.date(), int(offset // minutes)


def htf_bars(candles, minutes):
    bars = {}
    for c in candles:
        k = htf_key(c["start"], minutes)
        b = bars.get(k)
        if b is None:
            bars[k] = {"key": k, "high": c["high"], "low": c["low"]}
        else:
            b["high"] = max(b["high"], c["high"])
            b["low"] = min(b["low"], c["low"])
    return [bars[k] for k in sorted(bars)]


def atr_series(candles, length=14):
    """Wilder's ATR (TradingView's ta.atr)."""
    out, prev_close, avg = [], None, None
    trs = []
    for c in candles:
        tr = c["high"] - c["low"] if prev_close is None else max(
            c["high"] - c["low"], abs(c["high"] - prev_close), abs(c["low"] - prev_close))
        trs.append(tr)
        if len(trs) < length:
            avg = None
        elif len(trs) == length:
            avg = sum(trs) / length
        else:
            avg = (avg * (length - 1) + tr) / length
        out.append(avg)
        prev_close = c["close"]
    return out


def pivot(values, i, n, high):
    """The pivot confirmed at bar i: bar i-n is above (below) the n bars on each side."""
    j = i - n
    if j - n < 0:
        return None
    left, right = values[j - n:j], values[j + 1:i + 1]
    if high:
        ok = all(values[j] > v for v in left) and all(values[j] >= v for v in right)
    else:
        ok = all(values[j] < v for v in left) and all(values[j] <= v for v in right)
    return values[j] if ok else None


def find_setups(candles, now, cfg):
    """Replay the five steps over every completed bar. Returns (setups, stages):
    each setup is a dict with its steps' times and levels and what became of it
    ("armed", "filled", "expired", "invalidated", "session"); a filled one also has
    its index trade's "result" ("open", "stop", "target", "square-off").
    `stages` is where the long and short searches stand after the last bar."""
    bars = completed(candles, now)
    n = cfg["swing_len"]
    highs = [c["high"] for c in bars]
    lows = [c["low"] for c in bars]
    atrs = atr_series(bars)
    htf_min = int(cfg["htf_minutes"])
    hbars = htf_bars(bars, htf_min)
    hindex = {b["key"]: i for i, b in enumerate(hbars)}
    day_hl = {}
    for c in bars:
        d = c["start"].date()
        h, lo = day_hl.get(d, (c["high"], c["low"]))
        day_hl[d] = (max(h, c["high"]), min(lo, c["low"]))
    days = sorted(day_hl)
    tick_buf = float(cfg["stop_buffer_points"])
    sess_start, sess_end, sq = hhmm(cfg["session_start"]), hhmm(cfg["entry_end"]), hhmm(cfg["squareoff"])

    zones = {"bull": None, "bear": None}
    seen = {"bull": None, "bear": None}
    swing = {"high": None, "low": None}
    side = {s: {"st": 0, "bar": None, "sweep": None, "setup": None, "armed": False} for s in ("long", "short")}
    setups, trade = [], None
    prev_day = None

    def t(i):
        return bars[i]["start"].strftime("%Y-%m-%d %H:%M")

    for i, c in enumerate(bars):
        day = c["start"].date()
        start_t = c["start"].time()
        end_t = (c["start"] + BAR).time()
        in_session = sess_start <= start_t < sess_end
        past_sq = end_t >= sq

        if day != prev_day:
            for s in side.values():
                if s["st"] == 4 and s["setup"]["status"] == "armed":
                    s["setup"]["status"] = "expired"
                s["st"] = 0
            if trade is not None and trade["result"] == "open":
                trade["result"] = "square-off"
            trade = None
            prev_day = day

        # an armed entry fills on the first bar that trades back to it (before this bar's close is known)
        filled_now = None
        for name in ("long", "short"):
            s = side[name]
            if s["st"] != 4 or trade is not None or not s["armed"]:
                continue
            su = s["setup"]
            if (name == "long" and c["low"] <= su["entry"]) or (name == "short" and c["high"] >= su["entry"]):
                su["status"], su["fill_bar"], su["result"] = "filled", t(i), "open"
                trade, filled_now = su, name
                break

        # the index trade: stop, then target, from the bar after the fill
        if trade is not None and trade["result"] == "open" and filled_now is None:
            if trade["side"] == "CE":
                if c["low"] <= trade["stop"]:
                    trade["result"], trade["exit_bar"] = "stop", t(i)
                elif c["high"] >= trade["target"]:
                    trade["result"], trade["exit_bar"] = "target", t(i)
            else:
                if c["high"] >= trade["stop"]:
                    trade["result"], trade["exit_bar"] = "stop", t(i)
                elif c["low"] <= trade["target"]:
                    trade["result"], trade["exit_bar"] = "target", t(i)
            if trade["result"] == "open" and past_sq:
                trade["result"], trade["exit_bar"] = "square-off", t(i)
            if trade["result"] != "open":
                trade = None    # flat again: a later setup may fill

        # 1. the HTF gap from the last three COMPLETED higher-timeframe bars
        k = hindex[htf_key(c["start"], htf_min)]
        if k >= 3:
            a, b = hbars[k - 3], hbars[k - 1]
            if b["low"] > a["high"] and seen["bull"] != (b["low"], a["high"]):
                zones["bull"] = seen["bull"] = (b["low"], a["high"])
            if b["high"] < a["low"] and seen["bear"] != (a["low"], b["high"]):
                zones["bear"] = seen["bear"] = (a["low"], b["high"])
        if zones["bull"] and c["close"] < zones["bull"][1]:
            zones["bull"] = None
        if zones["bear"] and c["close"] > zones["bear"][0]:
            zones["bear"] = None
        di = days.index(day)
        pdh, pdl = day_hl[days[di - 1]] if di > 0 else (None, None)
        use_pd = cfg["use_prev_day"]
        bz, sz = zones["bull"], zones["bear"]
        tap_bull = (bz is not None and c["low"] <= bz[0] and c["high"] >= bz[1]) or \
                   (use_pd and pdl is not None and c["low"] <= pdl)
        tap_bear = (sz is not None and c["high"] >= sz[1] and c["low"] <= sz[0]) or \
                   (use_pd and pdh is not None and c["high"] >= pdh)

        ph, pl = pivot(highs, i, n, True), pivot(lows, i, n, False)
        if ph is not None:
            swing["high"] = ph
        if pl is not None:
            swing["low"] = pl
        atr = atrs[i]
        body, rng = abs(c["close"] - c["open"]), c["high"] - c["low"]
        big = atr is not None and rng > 0 and body >= cfg["disp_atr_mult"] * atr and \
            body >= cfg["disp_body_pct"] / 100 * rng

        for name in ("long", "short"):
            if not in_session:
                break
            s = side[name]
            long_ = name == "long"
            st = s["st"]
            if st == 0:
                if tap_bull if long_ else tap_bear:
                    s.update(st=1, bar=i, poi_bar=t(i))
            elif st == 1:
                lvl = swing["low"] if long_ else swing["high"]
                if i - s["bar"] > cfg["poi_window"]:
                    s["st"] = 0
                elif lvl is not None and ((long_ and c["low"] < lvl < c["close"])
                                          or (not long_ and c["high"] > lvl > c["close"])):
                    s.update(st=2, bar=i, sweep=c["low"] if long_ else c["high"], sweep_bar=t(i), swept=lvl)
            elif st == 2:
                s["sweep"] = min(s["sweep"], c["low"]) if long_ else max(s["sweep"], c["high"])
                other = swing["high"] if long_ else swing["low"]
                mss = not cfg["require_mss"] or (other is not None and
                                                 (c["close"] > other if long_ else c["close"] < other))
                if i - s["bar"] > cfg["sweep_window"]:
                    s["st"] = 0
                elif big and mss and (c["close"] > c["open"] if long_ else c["close"] < c["open"]):
                    s.update(st=3, disp_bar=t(i))
            elif st == 3:
                if long_ and c["low"] > highs[i - 2]:
                    top, bot = c["low"], highs[i - 2]
                elif not long_ and c["high"] < lows[i - 2]:
                    top, bot = lows[i - 2], c["high"]
                else:
                    s["st"] = 2    # no gap: wait for a displacement that leaves one
                    continue
                edge = top if long_ else bot
                entry = edge if cfg["entry_at"] == "edge" else (top + bot) / 2
                stop = s["sweep"] - tick_buf if long_ else s["sweep"] + tick_buf
                risk = entry - stop if long_ else stop - entry
                if risk <= 0:
                    s["st"] = 0
                    continue
                target = entry + cfg["index_reward_risk"] * risk if long_ else entry - cfg["index_reward_risk"] * risk
                su = {"side": "CE" if long_ else "PE", "poi_bar": s["poi_bar"], "sweep_bar": s["sweep_bar"],
                      "swept_level": s["swept"], "sweep": s["sweep"], "displacement_bar": s["disp_bar"],
                      "setup_bar": t(i), "fvg_top": round(top, 2), "fvg_bottom": round(bot, 2),
                      "entry": round(entry, 2), "stop": round(stop, 2), "target": round(target, 2),
                      "status": "armed", "_bar": i}
                setups.append(su)
                s.update(st=4, bar=i, setup=su)
            elif st == 4:
                su = s["setup"]
                if su["status"] != "armed":
                    continue
                if i - s["bar"] > cfg["entry_window"]:
                    su["status"], s["st"] = "expired", 0
                elif (long_ and c["close"] < su["fvg_bottom"]) or (not long_ and c["close"] > su["fvg_top"]):
                    su["status"], s["st"] = "invalidated", 0

        if not in_session:
            for s in side.values():
                if s["st"] == 4 and s["setup"]["status"] == "armed":
                    s["setup"]["status"] = "session"
                s["st"] = 0

        if filled_now is not None:
            # a fill cancels the other side, resets both searches and spends the zone it came from
            for name, s in side.items():
                if s["st"] == 4 and s["setup"]["status"] == "armed":
                    s["setup"]["status"] = "cancelled"
                s["st"] = 0
            zones["bull" if filled_now == "long" else "bear"] = None

        # an entry order is working on the next bar only while the session allows it
        for s in side.values():
            s["armed"] = s["st"] == 4 and in_session and not past_sq and trade is None

    for su in setups:
        su.pop("_bar", None)
    stages = {name: ["idle", "POI tapped", "liquidity swept", "displacement printed", "entry armed"][s["st"]]
              for name, s in side.items()}
    return setups, stages


# --------------------------------------------------------------------------- commands


def scan(state, cfg):
    now = parse_ist(state["now"])
    setups, stages = find_setups(candles_of(state.get("candles")), now, cfg)
    return {"action": "scan", "setups": setups, "stages": stages}


def signal(state, cfg):
    """An entry is due when today's latest setup has just filled on the index and is still open."""
    now = parse_ist(state["now"])
    underlying = state.get("underlying", "NIFTY")
    spec = cfg["underlyings"].get(underlying)
    if not cfg.get("enabled", True):
        return none("SMC bot disabled in config (smc_bot.enabled = false)")
    if spec is None:
        return none(f"{underlying} is not configured in kite_bot.underlyings")
    ok, why = is_market_open(now)
    if not ok:
        return none(why)
    warning = holiday_list_warning(now)

    orders, positions = state.get("orders", []), state.get("positions", [])
    if bot_entries(orders, cfg["tag"], underlying):
        return none(f"already traded {underlying} today (one SMC trade per underlying per day)")
    if len(orb_bot.entries_today(orders, cfg)) >= cfg["max_trades_per_day"]:
        return none(f"reached max_trades_per_day ({cfg['max_trades_per_day']}, both bots together)")
    for p in unwrap(positions):
        if int(p.get("quantity", 0) or 0) != 0 and str(p.get("tradingsymbol", "")).startswith(underlying) \
                and p.get("exchange") in ("NFO", "BFO"):
            return none(f"already holding {p.get('tradingsymbol')}; the SMC bot does not stack positions")
    pnl = day_pnl(positions)
    if pnl <= -cfg["max_daily_loss_inr"]:
        return none(f"daily loss ₹{-pnl:,.2f} has reached the ₹{cfg['max_daily_loss_inr']:,} limit")

    candles = candles_of(state.get("candles"))
    setups, stages = find_setups(candles, now, cfg)
    today = [s for s in setups if s["setup_bar"].startswith(now.date().isoformat())]
    filled = [s for s in today if s["status"] == "filled"]
    if not filled:
        armed = [s for s in today if s["status"] == "armed"]
        if armed:
            a = armed[-1]
            return none(f"{a['side']} setup armed: waiting for the index to trade back to {a['entry']:,.2f} "
                        f"(gap {a['fvg_bottom']:,.2f} - {a['fvg_top']:,.2f}, stop {a['stop']:,.2f})", setup=a)
        return none(f"no setup filled today; long search: {stages['long']}, short search: {stages['short']}",
                    stages=stages)
    su = filled[-1]
    info = {"side": su["side"], "setup": su, "signal_bar": su["fill_bar"][11:]}
    if su["result"] != "open":
        return none(f"the {su['side']} setup filled at {su['fill_bar'][11:]} and its index trade already "
                    f"ended ({su['result']})", **info)
    if su["side"] not in cfg["directions"]:
        return none(f"setup is {su['side']}, which is not in kite_bot.directions", **info)
    fill_close = dt.datetime.strptime(su["fill_bar"], "%Y-%m-%d %H:%M") + BAR
    if fill_close.time() > hhmm(cfg["entry_end"]):
        return none(f"filled after the {cfg['entry_end']} entry cut-off", **info)
    age = (now - fill_close).total_seconds() / 60
    if age > cfg["max_signal_age_minutes"]:
        return none(f"filled at {su['fill_bar'][11:]}, {age:.0f} min ago "
                    f"(limit {cfg['max_signal_age_minutes']})", **info)
    last = completed(candles, now)[-1]
    # the bar still forming may already have broken the setup: check the index's price right now
    spot = float(state.get("spot_ltp") or last["close"])
    beyond = past_levels(su, spot)
    if beyond:
        return none(f"the {su['side']} setup filled at {su['fill_bar'][11:]}, but NIFTY is now {spot:,.2f}, "
                    f"{beyond}", spot=spot, **info)
    info["why"] = (f"{underlying} SMC {'long' if su['side'] == 'CE' else 'short'}: POI {su['poi_bar'][11:]}, "
                   f"sweep {su['sweep']:,.2f} at {su['sweep_bar'][11:]}, displacement {su['displacement_bar'][11:]}, "
                   f"gap {su['fvg_bottom']:,.2f} - {su['fvg_top']:,.2f} filled at {su['fill_bar'][11:]}")
    return orb_bot.lookup(state, underlying, spec, su["side"], spot, now, cfg, info, warning)


def past_levels(su, price):
    """Why `price` is already at or beyond the setup's index stop or target, or None."""
    long_ = su["side"] == "CE"
    if (price <= su["stop"]) if long_ else (price >= su["stop"]):
        return f"at or past the setup's stop {su['stop']:,.2f}"
    if (price >= su["target"]) if long_ else (price <= su["target"]):
        return f"at or past the setup's target {su['target']:,.2f}"
    return None


def order(state, cfg):
    return orb_bot.order(state, cfg)


def invalidated(state, cfg, sym, now):
    """Exit when the index reaches the setup's own stop or target."""
    for underlying in cfg["underlyings"]:
        if not sym.startswith(underlying):
            continue
        if any(sym.startswith(u) and len(u) > len(underlying) for u in cfg["underlyings"]):
            continue
        raw = state.get("candles", {}).get(underlying) if isinstance(state.get("candles"), dict) else None
        setups, _ = find_setups(candles_of(raw), now, cfg)
        kind = sym[-2:]
        mine = [s for s in setups if s["status"] == "filled" and s["side"] == kind
                and s["fill_bar"].startswith(now.date().isoformat())]
        if not mine:
            return None
        su = mine[-1]
        if su["result"] == "stop":
            return f"{underlying} hit the setup's stop {su['stop']:,.2f} at {su['exit_bar'][11:]}"
        if su["result"] == "target":
            return f"{underlying} reached the setup's target {su['target']:,.2f} at {su['exit_bar'][11:]}"
        spot = (state.get("spots") or {}).get(underlying)
        if su["result"] == "open" and spot:
            beyond = past_levels(su, float(spot))
            if beyond:
                return f"{underlying} is now {float(spot):,.2f}, {beyond}"
    return None


def manage(state, cfg):
    return orb_bot.manage(state, cfg, invalidate=invalidated)


# --------------------------------------------------------------------------- CLI


def main(argv=None):
    parser = argparse.ArgumentParser(description="SMC 5-step bot engine for Kite (decides only; never places orders)")
    parser.add_argument("command", choices=["scan", "signal", "order", "manage", "config"])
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
        result = {"scan": scan, "signal": signal, "order": order, "manage": manage}[args.command](state, cfg)
    except (KeyError, ValueError, TypeError, IndexError) as e:
        print(json.dumps({"action": "error", "reason": f"{type(e).__name__}: {e}"}))
        sys.exit(2)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
