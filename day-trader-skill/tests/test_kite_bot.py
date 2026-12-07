"""Tests for trader-kite/orb_bot.py, the ORB bot's decision engine. Offline."""

import copy
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from _load import load, ROOT

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

bot = load("trader-kite", "orb_bot")

DAY = "2026-12-03"  # a Thursday


def bar(hhmm, o, h, l, c):
    return {"date": f"{DAY}T{hhmm}:00+05:30", "open": o, "high": h, "low": l, "close": c, "volume": 0, "oi": 0}


# The real NIFTY 50 5-minute bars of 3 Dec 2026 (Kite historical data)
REAL = [
    bar("09:15", 25779.85, 25820, 25754.65, 25776.55),
    bar("09:20", 25778.75, 25791.95, 25723.1, 25727.05),
    bar("09:25", 25729.65, 25764.95, 25726.5, 25764.4),
    bar("09:30", 25766.65, 25785.1, 25751.6, 25753.9),
    bar("09:35", 25756, 25760.45, 25711.95, 25717.4),
]
# range 25723.10 - 25820.00, middle 25771.55
RANGE = REAL[:3]
EXPIRIES = ["2026-12-08", "2026-12-15", "2026-12-22", "2026-12-29", "2027-01-05"]


def cfg(**over):
    c = bot.load_config(os.path.join(ROOT, "config_indian.json"))
    c.update(over)
    return c


def state(now="09:41", candles=None, orders=(), positions=(), **extra):
    s = {"now": f"{DAY}T{now}:00+05:30", "underlying": "NIFTY",
         "candles": {"data": list(REAL if candles is None else candles)},
         "expiries": EXPIRIES, "orders": {"data": list(orders)}, "positions": {"data": list(positions)}}
    s.update(extra)
    return s


def entry_order(sym="NIFTY26D0825700PE", status="COMPLETE", tag="ORBBOT", **kw):
    o = {"order_id": "E1", "tradingsymbol": sym, "exchange": "NFO", "transaction_type": "BUY", "status": status,
         "order_type": "LIMIT", "product": "MIS", "quantity": 65, "tag": tag, "variety": "regular"}
    o.update(kw)
    return o


class Helpers(unittest.TestCase):
    def test_option_symbols_match_kite(self):
        import datetime as dt
        d8, d29 = dt.date(2026, 12, 8), dt.date(2026, 12, 29)
        # both confirmed against Kite's instrument master
        self.assertEqual(bot.option_symbol("NIFTY", d8, 25700, "PE", False), "NIFTY26D0825700PE")
        self.assertEqual(bot.option_symbol("NIFTY", d29, 25700, "PE", True), "NIFTY26DEC25700PE")
        self.assertEqual(bot.option_symbol("NIFTY", dt.date(2027, 1, 5), 26000, "CE", False), "NIFTY2710526000CE")
        self.assertEqual(bot.option_symbol("NIFTY", dt.date(2026, 10, 6), 26000, "CE", False), "NIFTY26O0626000CE")
        self.assertEqual(bot.option_symbol("SENSEX", dt.date(2026, 11, 5), 85000, "CE", False), "SENSEX26N0585000CE")

    def test_monthly_expiry_is_the_last_of_its_month(self):
        import datetime as dt
        exps = [dt.date.fromisoformat(e) for e in EXPIRIES]
        self.assertFalse(bot.is_monthly_expiry(dt.date(2026, 12, 22), exps))
        self.assertTrue(bot.is_monthly_expiry(dt.date(2026, 12, 29), exps))
        self.assertTrue(bot.is_monthly_expiry(dt.date(2027, 1, 5), exps))  # only January expiry listed

    def test_pick_expiry(self):
        import datetime as dt
        exps = [dt.date(2026, 12, 3), dt.date(2026, 12, 8)]
        self.assertEqual(bot.pick_expiry(exps, dt.date(2026, 12, 3), True), dt.date(2026, 12, 8))
        self.assertEqual(bot.pick_expiry(exps, dt.date(2026, 12, 3), False), dt.date(2026, 12, 3))
        self.assertIsNone(bot.pick_expiry(exps, dt.date(2026, 12, 9)))

    def test_atm_strike(self):
        self.assertEqual(bot.atm_strike(25717.4, 50), 25700)
        self.assertEqual(bot.atm_strike(25725.0, 50), 25700)  # banker's rounding at the exact midpoint
        self.assertEqual(bot.atm_strike(25726, 50), 25750)
        self.assertEqual(bot.atm_strike(85149, 100), 85100)

    def test_timestamps_become_ist(self):
        import datetime as dt
        self.assertEqual(bot.parse_ist("2026-12-03T04:00:00Z"), dt.datetime(2026, 12, 3, 9, 30))
        self.assertEqual(bot.parse_ist("2026-12-03T09:30:00+05:30"), dt.datetime(2026, 12, 3, 9, 30))
        self.assertEqual(bot.parse_ist("2026-12-03T09:30:00"), dt.datetime(2026, 12, 3, 9, 30))

    def test_the_shipped_config_matches_the_defaults(self):
        with open(os.path.join(ROOT, "config_indian.json")) as fh:
            shipped = json.load(fh)["kite_bot"]
        self.assertEqual(set(shipped), set(bot.DEFAULTS))
        self.assertEqual(shipped["mode"], "approve")


class Signal(unittest.TestCase):
    def sig(self, **kw):
        c = kw.pop("config", None) or cfg()
        return bot.signal(state(**kw), c)

    def test_the_real_3_dec_breakdown(self):
        s = self.sig()
        self.assertEqual(s["action"], "lookup")
        self.assertEqual((s["side"], s["signal_bar"], s["strike"], s["expiry"]), ("PE", "09:35", 25700, "2026-12-08"))
        self.assertEqual((s["tradingsymbol"], s["id"]), ("NIFTY26D0825700PE", "NFO:NIFTY26D0825700PE"))
        self.assertEqual((s["or_high"], s["or_low"]), (25820.0, 25723.1))

    def test_spot_ltp_sets_the_strike(self):
        self.assertEqual(self.sig(spot_ltp=25690)["strike"], 25700)
        self.assertEqual(self.sig(spot_ltp=25660)["strike"], 25650)

    def test_breakout_above_buys_a_call(self):
        candles = RANGE + [bar("09:30", 25800, 25840, 25795, 25835)]
        s = self.sig(candles=candles, now="09:36")
        self.assertEqual((s["side"], s["tradingsymbol"]), ("CE", "NIFTY26D0825850CE"))

    def test_a_bar_still_forming_does_not_count(self):
        # the 09:35 bar only closes at 09:40
        self.assertEqual(self.sig(now="09:39")["action"], "none")
        self.assertIn("no close outside", self.sig(now="09:39")["reason"])

    def test_range_still_forming(self):
        self.assertIn("still forming", self.sig(candles=REAL[:2], now="09:26")["reason"])

    def test_wick_outside_is_not_a_breakout(self):
        candles = RANGE + [bar("09:30", 25800, 25900, 25700, 25800)]
        self.assertIn("no close outside", self.sig(candles=candles, now="09:36")["reason"])

    def test_first_breakout_decides_the_day(self):
        # broke down at 09:35, then up at 09:40: the day is a PE day, and price is no longer below the range
        candles = REAL + [bar("09:40", 25720, 25830, 25715, 25825)]
        s = self.sig(candles=candles, now="09:46")
        self.assertEqual(s["action"], "none")
        self.assertIn("back inside", s["reason"])

    def test_disabled_direction(self):
        s = self.sig(config=cfg(directions=["CE"]))
        self.assertIn("not in kite_bot.directions", s["reason"])

    def test_stale_signal(self):
        candles = REAL + [bar(f"{9 + (40 + 5 * i) // 60:02d}:{(40 + 5 * i) % 60:02d}", 25710, 25715, 25700, 25705)
                          for i in range(12)]
        s = self.sig(candles=candles, now="10:26")
        self.assertIn("min old", s["reason"])

    def test_late_breakout_after_entry_end(self):
        candles = RANGE + [bar(f"{h:02d}:{m:02d}", 25760, 25780, 25740, 25760)
                           for h in range(9, 14) for m in range(0, 60, 5) if (h, m) >= (9, 30)]
        candles += [bar("14:00", 25760, 25900, 25755, 25890)]
        s = self.sig(candles=candles, now="14:06", config=cfg(max_signal_age_minutes=600))
        self.assertIn("entry cut-off", s["reason"])

    def test_market_closed(self):
        s = bot.signal(dict(state(), now="2026-12-05T10:00:00+05:30"), cfg())
        self.assertIn("Weekend", s["reason"])
        s = bot.signal(dict(state(), now="2026-12-25T10:00:00+05:30"), cfg())
        self.assertIn("Christmas", s["reason"])

    def test_one_trade_per_underlying_per_day(self):
        self.assertIn("already traded", self.sig(orders=[entry_order()])["reason"])
        # a cancelled or rejected entry (e.g. an IOC that did not fill) does not count
        self.assertEqual(self.sig(orders=[entry_order(status="CANCELLED")])["action"], "lookup")
        self.assertEqual(self.sig(orders=[entry_order(status="REJECTED")])["action"], "lookup")
        # someone else's order (no bot tag) does not count
        self.assertEqual(self.sig(orders=[entry_order(tag="")])["action"], "lookup")

    def test_max_trades_per_day(self):
        others = [entry_order(sym=f"SENSEX26D{i}CE", order_id=str(i)) for i in range(3)]
        self.assertIn("max_trades_per_day", self.sig(orders=others)["reason"])

    def test_daily_loss_limit(self):
        losing = [{"tradingsymbol": "X", "exchange": "NFO", "pnl": -5000}]
        self.assertIn("daily loss", self.sig(positions=losing)["reason"])
        equity = [{"tradingsymbol": "INFY", "exchange": "NSE", "pnl": -9000}]
        self.assertEqual(self.sig(positions=equity)["action"], "lookup")

    def test_disabled(self):
        self.assertIn("disabled", self.sig(config=cfg(enabled=False))["reason"])

    def test_expiry_day_uses_the_next_expiry(self):
        s = bot.signal(dict(state(), expiries=["2026-12-03", "2026-12-08"]), cfg())
        self.assertEqual(s["expiry"], "2026-12-08")
        s = bot.signal(dict(state(), expiries=["2026-12-03", "2026-12-08"]), cfg(skip_expiry_day=False))
        self.assertEqual((s["expiry"], s["tradingsymbol"]), ("2026-12-03", "NIFTY26D0325700PE"))


class Order(unittest.TestCase):
    def order(self, ltp, lot=65, **over):
        sig = bot.signal(state(), cfg())
        return bot.order({"signal": sig, "quote": {"last_price": ltp, "lot_size": lot, "tick_size": 0.05}},
                         cfg(**over))

    def test_entry_order(self):
        r = self.order(110)
        self.assertEqual(r["action"], "place")
        self.assertEqual(r["call"], {
            "mode": "place", "variety": "regular", "exchange": "NFO", "tradingsymbol": "NIFTY26D0825700PE",
            "transaction_type": "BUY", "quantity": 65, "product": "MIS", "order_type": "LIMIT",
            "price": 111.1, "validity": "IOC", "tag": "ORBBOT"})
        p = r["plan"]
        self.assertEqual((p["stop"], p["target"], p["risk_per_unit"], p["max_loss_inr"]), (83.3, 166.7, 27.8, 1807.0))

    def test_prices_are_on_the_tick(self):
        for ltp in (57.33, 101.01, 123.45, 199.99):
            r = self.order(ltp, max_loss_per_trade_inr=10_000)
            for v in (r["plan"]["entry_limit"], r["plan"]["stop"], r["plan"]["target"]):
                self.assertAlmostEqual(v / 0.05, round(v / 0.05), places=6, msg=(ltp, v))

    def test_one_lot_too_risky_is_refused(self):
        r = self.order(176.65)
        self.assertEqual(r["action"], "none")
        self.assertIn("does not fit max loss", r["reason"])

    def test_more_room_buys_more_lots(self):
        r = self.order(60, max_loss_per_trade_inr=5000)
        # entry 60.60, stop 45.45, risk 15.15: 5000 / 15.15 = 330 units -> 5 lots of 65
        self.assertEqual((r["plan"]["lots"], r["call"]["quantity"]), (5, 325))

    def test_budget_caps_the_size(self):
        r = self.order(60, max_loss_per_trade_inr=100_000, budget_inr=10_000)
        self.assertEqual(r["plan"]["lots"], 2)  # 10,000 / 60.60 = 165 units

    def test_premium_limits(self):
        self.assertIn("outside", self.order(5)["reason"])
        self.assertIn("outside", self.order(900, max_loss_per_trade_inr=10**6, budget_inr=10**7)["reason"])

    def test_bad_quote(self):
        self.assertIn("no usable quote", self.order(0)["reason"])
        self.assertIn("no usable quote", self.order(100, lot=0)["reason"])

    def test_paper_mode_places_nothing(self):
        r = self.order(110, mode="paper")
        self.assertEqual(r["action"], "paper")
        self.assertNotIn("call", r)
        self.assertEqual(r["would_place"]["quantity"], 65)

    def test_no_signal(self):
        self.assertEqual(bot.order({"signal": {"action": "none"}, "quote": {}}, cfg())["action"], "none")


class Manage(unittest.TestCase):
    SYM = "NIFTY26D0825700PE"

    def position(self, qty=65, avg=111.1, ltp=120.0, sym=SYM):
        return {"tradingsymbol": sym, "exchange": "NFO", "product": "MIS", "quantity": qty,
                "average_price": avg, "last_price": ltp, "pnl": 0}

    def stop(self, status="TRIGGER PENDING"):
        return {"order_id": "S1", "tradingsymbol": self.SYM, "exchange": "NFO", "transaction_type": "SELL",
                "status": status, "order_type": "SL", "product": "MIS", "quantity": 65, "trigger_price": 83.3,
                "tag": "ORBBOT", "variety": "regular"}

    def mng(self, now="10:00", ltp=120.0, orders=None, positions=None, candles=REAL, **over):
        s = {"now": f"{DAY}T{now}:00+05:30",
             "orders": {"data": orders if orders is not None else [entry_order()]},
             "positions": {"data": positions if positions is not None else [self.position(ltp=ltp)]},
             "candles": {"NIFTY": {"data": list(candles)}},
             "quotes": {self.SYM: ltp}, "ticks": {self.SYM: 0.05}}
        return bot.manage(s, cfg(**over))

    def test_places_the_stop_after_the_fill(self):
        r = self.mng()
        self.assertEqual(r["action"], "act")
        (a,) = r["actions"]
        self.assertEqual(a["kind"], "stop")
        self.assertEqual(a["call"], {
            "mode": "place", "variety": "regular", "exchange": "NFO", "tradingsymbol": self.SYM,
            "transaction_type": "SELL", "quantity": 65, "product": "MIS", "order_type": "SL",
            "trigger_price": 83.3, "price": 81.6, "validity": "DAY", "tag": "ORBBOT"})

    def test_holds_when_the_stop_is_in(self):
        r = self.mng(orders=[entry_order(), self.stop()])
        self.assertEqual(r["action"], "none")
        self.assertIn("holding 65", r["notes"][0])

    def test_target_exit_converts_the_stop_order(self):
        r = self.mng(ltp=170.0, orders=[entry_order(), self.stop()])
        (a,) = r["actions"]
        self.assertEqual(a["kind"], "exit")
        self.assertIn("target", a["why"])
        self.assertEqual(a["call"], {"mode": "modify", "variety": "regular", "order_id": "S1",
                                     "order_type": "LIMIT", "price": 166.6, "quantity": 65})

    def test_exit_without_a_stop_order_is_a_limit_sell(self):
        r = self.mng(ltp=170.0)
        (a,) = r["actions"]
        self.assertEqual((a["call"]["mode"], a["call"]["order_type"], a["call"]["transaction_type"]),
                         ("place", "LIMIT", "SELL"))

    def test_already_below_the_stop_sells_now_instead_of_placing_an_unfillable_stop(self):
        r = self.mng(ltp=70.0)   # stop 83.3: an SL sell with a limit of 81.65 would never fill
        self.assertEqual([a["kind"] for a in r["actions"]], ["exit"])
        call = r["actions"][0]["call"]
        self.assertEqual((call["order_type"], call["price"]), ("LIMIT", 68.6))
        self.assertIn("at or below the stop ₹83.3", r["actions"][0]["why"])

    def test_a_stop_order_the_price_fell_through_is_turned_into_a_market_limit(self):
        r = self.mng(ltp=70.0, orders=[entry_order(), self.stop(status="OPEN")])
        self.assertEqual(r["actions"][0]["call"]["mode"], "modify")
        self.assertEqual(r["actions"][0]["call"]["price"], 68.6)

    def test_square_off(self):
        r = self.mng(now="14:55", orders=[entry_order(), self.stop()])
        self.assertIn("square-off", r["actions"][0]["why"])
        self.assertEqual(self.mng(now="14:54", orders=[entry_order(), self.stop()])["action"], "none")

    def test_exit_when_the_index_reclaims_the_range_middle(self):
        # a PE trade: NIFTY closes back above the middle (25771.55)
        candles = REAL + [bar("09:40", 25720, 25790, 25715, 25780)]
        r = self.mng(now="09:46", candles=candles, orders=[entry_order(), self.stop()])
        (a,) = r["actions"]
        self.assertEqual(a["kind"], "exit")
        self.assertIn("back above the range middle", a["why"])
        # a CE trade is invalidated by a close below the middle
        ce = "NIFTY26D0825850CE"
        r = bot.manage({"now": f"{DAY}T09:41:00+05:30", "orders": {"data": [entry_order(sym=ce)]},
                        "positions": {"data": [self.position(sym=ce)]},
                        "candles": {"NIFTY": {"data": REAL}}, "quotes": {ce: 120}}, cfg())
        self.assertIn("back below the range middle", r["actions"][0]["why"])

    def test_cancels_a_leftover_stop_after_the_position_closed(self):
        r = self.mng(positions=[self.position(qty=0)], orders=[entry_order(), self.stop()])
        (a,) = r["actions"]
        self.assertEqual(a["call"], {"mode": "cancel", "variety": "regular", "order_id": "S1"})
        # a stop that already triggered and filled is left alone
        self.assertEqual(self.mng(positions=[self.position(qty=0)],
                                  orders=[entry_order(), self.stop(status="COMPLETE")])["action"], "none")

    def test_leaves_positions_it_did_not_open(self):
        r = self.mng(orders=[entry_order(tag="")])
        self.assertEqual(r["action"], "none")
        r = self.mng(positions=[dict(self.position(), product="NRML")])
        self.assertEqual(r["action"], "none")

    def test_flags_a_short_position(self):
        r = self.mng(positions=[self.position(qty=-65)])
        self.assertEqual(r["action"], "none")
        self.assertIn("SHORT", r["notes"][0])

    def test_no_price_no_exit_order(self):
        s = {"now": f"{DAY}T14:56:00+05:30", "orders": {"data": [entry_order()]},
             "positions": {"data": [self.position(ltp=0)]}, "candles": {}, "quotes": {}}
        r = bot.manage(s, cfg())
        self.assertEqual(r["actions"], [])
        self.assertIn("no last price", r["notes"][0])

    def test_paper_mode(self):
        r = self.mng(ltp=170.0, mode="paper")
        self.assertEqual(r["action"], "paper")
        self.assertEqual(r["would_do"][0]["kind"], "exit")


class Cli(unittest.TestCase):
    def run_cli(self, *argv, stdin=None):
        out = io.StringIO()
        old = sys.stdin
        try:
            if stdin is not None:
                sys.stdin = io.StringIO(stdin)
            with redirect_stdout(out):
                bot.main(list(argv))
        finally:
            sys.stdin = old
        return json.loads(out.getvalue())

    def test_signal_from_a_file_and_from_stdin(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.json")
            with open(path, "w") as fh:
                json.dump(state(), fh)
            self.assertEqual(self.run_cli("signal", "--state", path)["tradingsymbol"], "NIFTY26D0825700PE")
        self.assertEqual(self.run_cli("signal", stdin=json.dumps(state()))["side"], "PE")

    def test_bad_state_is_an_error_line(self):
        out = io.StringIO()
        old = sys.stdin
        try:
            sys.stdin = io.StringIO("{}")
            with redirect_stdout(out), self.assertRaises(SystemExit) as cm:
                bot.main(["signal"])
        finally:
            sys.stdin = old
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(json.loads(out.getvalue())["action"], "error")

    def test_config(self):
        self.assertEqual(self.run_cli("config")["tag"], "ORBBOT")


if __name__ == "__main__":
    unittest.main()
