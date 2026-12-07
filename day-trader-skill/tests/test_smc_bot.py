"""Tests for trader-kite/smc_bot.py, the SMC 5-step bot's decision engine. Offline.

The fixture is the real NIFTY 50 5-minute data of 30 Nov - 4 Dec 2026 from Kite.
On 3 Dec the rules find one long setup:
  11:55 POI    the low trades through the previous day's low (25,536.80)
  12:35 sweep  wick to 25,506.05 below the 12:05 swing low 25,517.10, close back above
  13:05 displacement, closing above the last swing high
  13:10 FVG    25,539.45 - 25,552.55 (13:00 high to 13:10 low): entry 25,552.55
  13:15 fill   (low 25,544.50); the index trade is still open at the square-off
"""

import copy
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

from _load import load, ROOT, FIX

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

smc = load("trader-kite", "smc_bot")
orb = load("trader-kite", "orb_bot")

with open(os.path.join(FIX, "trader-kite", "nifty_5m_2026-11-30_to_12-04.json")) as fh:
    WEEK = json.load(fh)["data"]
with open(os.path.join(FIX, "trader-kite", "nifty_5m_2026-12-07.json")) as fh:
    DEC7 = WEEK + json.load(fh)["data"]   # Monday 7 Dec 2026: a short setup that failed within 10 minutes
EXPIRIES = ["2026-12-08", "2026-12-15", "2026-12-22", "2026-12-29", "2027-01-05"]
DAY = "2026-12-03"


def cfg(**over):
    c = smc.load_config(os.path.join(ROOT, "config_indian.json"))
    c["mode"] = "approve"   # the tests check the orders it would propose
    c.update(over)
    return c


def at(hhmm, day=DAY):
    return f"{day}T{hhmm}:00+05:30"


def upto(hhmm, day=DAY, candles=WEEK):
    """Candles that had started by hhmm (what Kite returns at that moment)."""
    return [c for c in candles if c["date"] < at(hhmm, day)]


def state(now="13:25", candles=None, orders=(), positions=(), **extra):
    s = {"now": at(now), "underlying": "NIFTY", "candles": {"data": upto(now) if candles is None else candles},
         "expiries": EXPIRIES, "orders": {"data": list(orders)}, "positions": {"data": list(positions)}}
    s.update(extra)
    return s


def mirror(candles, pivot=51000.0):
    """The same week upside down: every long setup becomes a short one."""
    out = []
    for c in candles:
        out.append({"date": c["date"], "open": pivot - c["open"], "high": pivot - c["low"],
                    "low": pivot - c["high"], "close": pivot - c["close"]})
    return out


def entry(sym="NIFTY26D0825550CE", tag="SMCBOT", status="COMPLETE"):
    return {"order_id": "E1", "tradingsymbol": sym, "exchange": "NFO", "transaction_type": "BUY",
            "status": status, "order_type": "LIMIT", "product": "MIS", "quantity": 65, "tag": tag,
            "variety": "regular"}


class Config(unittest.TestCase):
    def test_shipped_section_matches_the_defaults(self):
        with open(os.path.join(ROOT, "config_indian.json")) as fh:
            shipped = json.load(fh)["smc_bot"]
        self.assertEqual(set(shipped), set(smc.SMC_DEFAULTS))
        # paper until it shows an edge: 1 win in 6 fills on NIFTY, Sep - Dec 2026
        self.assertEqual(shipped["mode"], "paper")

    def test_inherits_sizing_and_underlyings_from_the_orb_bot(self):
        c = cfg()
        self.assertEqual(c["tag"], "SMCBOT")
        self.assertIn("NIFTY", c["underlyings"])
        self.assertEqual(c["stop_pct"], 25)
        self.assertEqual(c["count_tags"], ["ORBBOT", "SMCBOT"])
        self.assertEqual(orb.load_config(os.path.join(ROOT, "config_indian.json"))["count_tags"],
                         ["ORBBOT", "SMCBOT"])


class FiveSteps(unittest.TestCase):
    def test_the_real_3_dec_long_setup(self):
        setups, stages = smc.find_setups(smc.candles_of(WEEK), smc.parse_ist(at("15:30", "2026-12-04")), cfg())
        self.assertEqual(len(setups), 1)
        s = setups[0]
        self.assertEqual((s["side"], s["poi_bar"], s["sweep_bar"], s["displacement_bar"], s["setup_bar"]),
                         ("CE", "2026-12-03 11:55", "2026-12-03 12:35", "2026-12-03 13:05", "2026-12-03 13:10"))
        self.assertEqual(s["swept_level"], 25517.1)
        self.assertEqual(s["sweep"], 25480.75)          # the lowest wick before the displacement
        self.assertEqual((s["fvg_bottom"], s["fvg_top"], s["entry"]), (25539.45, 25552.55, 25552.55))
        self.assertEqual(s["stop"], 25480.25)           # 0.50 below the sweep
        self.assertEqual(s["target"], 25697.15)         # 2R on the index
        self.assertEqual((s["status"], s["fill_bar"], s["result"]), ("filled", "2026-12-03 13:15", "square-off"))
        self.assertEqual(stages, {"long": "idle", "short": "idle"})

    def test_the_mirror_image_is_a_short_setup(self):
        setups, _ = smc.find_setups(smc.candles_of(mirror(WEEK)), smc.parse_ist(at("15:30", "2026-12-04")), cfg())
        self.assertEqual(len(setups), 1)
        s = setups[0]
        self.assertEqual((s["side"], s["setup_bar"], s["fill_bar"]), ("PE", "2026-12-03 13:10", "2026-12-03 13:15"))
        self.assertAlmostEqual(s["entry"], 51000 - 25552.55, places=2)
        self.assertAlmostEqual(s["stop"], 51000 - 25480.25, places=2)
        self.assertAlmostEqual(s["target"], 51000 - 25697.15, places=2)

    def test_a_bar_still_forming_is_ignored(self):
        # at 13:14 the 13:10 bar has not closed: no gap yet
        setups, stages = smc.find_setups(smc.candles_of(upto("13:15")), smc.parse_ist(at("13:14")), cfg())
        self.assertEqual(setups, [])
        self.assertEqual(stages["long"], "displacement printed")

    def test_without_the_poi_there_is_no_setup(self):
        setups, _ = smc.find_setups(smc.candles_of(WEEK), smc.parse_ist(at("15:30", "2026-12-04")),
                                    cfg(use_prev_day=False))
        self.assertEqual([s for s in setups if s["setup_bar"].startswith(DAY)], [])

    def test_a_stricter_displacement_rule_finds_nothing(self):
        setups, _ = smc.find_setups(smc.candles_of(WEEK), smc.parse_ist(at("15:30", "2026-12-04")),
                                    cfg(disp_atr_mult=3))
        self.assertEqual(setups, [])

    def test_entry_at_the_middle_of_the_gap(self):
        setups, _ = smc.find_setups(smc.candles_of(WEEK), smc.parse_ist(at("15:30", "2026-12-04")),
                                    cfg(entry_at="middle"))
        self.assertEqual(setups[0]["entry"], 25546.0)

    def test_index_stop_and_target(self):
        c = upto("13:25")
        c.append({"date": at("13:25"), "open": 25558, "high": 25560, "low": 25470, "close": 25475})
        s = smc.find_setups(smc.candles_of(c), smc.parse_ist(at("13:31")), cfg())[0][0]
        self.assertEqual((s["result"], s["exit_bar"]), ("stop", "2026-12-03 13:25"))
        c[-1] = {"date": at("13:25"), "open": 25558, "high": 25700, "low": 25555, "close": 25690}
        s = smc.find_setups(smc.candles_of(c), smc.parse_ist(at("13:31")), cfg())[0][0]
        self.assertEqual(s["result"], "target")

    def test_atr_matches_wilder(self):
        bars = [{"high": 10 + i, "low": 9 + i, "close": 9.5 + i} for i in range(16)]
        a = smc.atr_series(bars, 14)
        self.assertIsNone(a[12])
        self.assertAlmostEqual(a[13], (1 + 13 * 1.5) / 14)
        self.assertAlmostEqual(a[14], (a[13] * 13 + 1.5) / 14)


class Signal(unittest.TestCase):
    def test_entry_after_the_fill(self):
        s = smc.signal(state("13:25"), cfg())
        self.assertEqual(s["action"], "lookup")
        self.assertEqual((s["side"], s["strike"], s["tradingsymbol"]), ("CE", 25550, "NIFTY26D0825550CE"))
        self.assertIn("SMC long", s["why"])
        self.assertIn("filled at 13:15", s["why"])

    def test_waiting_while_the_order_is_armed(self):
        s = smc.signal(state("13:15"), cfg())
        self.assertEqual(s["action"], "none")
        self.assertIn("waiting for the index to trade back to 25,552.55", s["reason"])

    def test_no_setup_yet(self):
        s = smc.signal(state("12:40"), cfg())
        self.assertEqual(s["action"], "none")
        self.assertIn("long search: liquidity swept", s["reason"])

    def test_stale_fill(self):
        s = smc.signal(state("14:00"), cfg())
        self.assertEqual(s["action"], "none")
        self.assertIn("min ago", s["reason"])
        self.assertEqual(smc.signal(state("14:00"), cfg(max_signal_age_minutes=60))["action"], "lookup")

    def test_index_trade_already_over(self):
        c = upto("13:25")
        c.append({"date": at("13:25"), "open": 25558, "high": 25560, "low": 25470, "close": 25475})
        s = smc.signal(state("13:31", candles=c), cfg())
        self.assertIn("already ended (stop)", s["reason"])

    def test_spot_already_past_the_stop_refuses_the_entry(self):
        s = smc.signal(state(spot_ltp=25480.0), cfg())
        self.assertEqual(s["action"], "none")
        self.assertIn("at or past the setup's stop 25,480.25", s["reason"])
        s = smc.signal(state(spot_ltp=25700.0), cfg())
        self.assertIn("at or past the setup's target 25,697.15", s["reason"])
        self.assertEqual(smc.signal(state(spot_ltp=25560.0), cfg())["strike"], 25550)

    def test_7_dec_short_refused_once_the_index_is_back_at_the_stop(self):
        # the 12:25 fill; at 12:36 the 12:35 bar (still forming) traded up to 25,775.80
        def run(spot):
            now = at("12:36", "2026-12-07")
            st = {"now": now, "underlying": "NIFTY", "candles": {"data": [c for c in DEC7 if c["date"] < now]},
                  "expiries": EXPIRIES, "orders": {"data": []}, "positions": {"data": []}, "spot_ltp": spot}
            return smc.signal(st, cfg())
        ok = run(25762.1)
        self.assertEqual((ok["action"], ok["tradingsymbol"]), ("lookup", "NIFTY26D0825750PE"))
        self.assertEqual(ok["setup"]["stop"], 25771.5)
        refused = run(25775.8)
        self.assertEqual(refused["action"], "none")
        self.assertIn("past the setup's stop 25,771.50", refused["reason"])

    def test_one_smc_trade_per_underlying(self):
        s = smc.signal(state(orders=[entry()]), cfg())
        self.assertIn("one SMC trade per underlying", s["reason"])

    def test_max_trades_counts_both_bots(self):
        orders = [entry("BANKNIFTY26DEC59000CE", tag="ORBBOT"), entry("SENSEX26D0385000CE", tag="ORBBOT"),
                  entry("FINNIFTY26DEC27000CE", tag="SMCBOT")]
        self.assertIn("both bots together", smc.signal(state(orders=orders), cfg())["reason"])
        # and the ORB bot counts the SMC bot's entries too
        ocfg = orb.load_config(os.path.join(ROOT, "config_indian.json"))
        self.assertEqual(len(orb.entries_today({"data": orders}, ocfg)), 3)

    def test_does_not_stack_on_an_open_position(self):
        pos = {"tradingsymbol": "NIFTY26D0825700PE", "exchange": "NFO", "product": "MIS", "quantity": 65, "pnl": 0}
        self.assertIn("does not stack", smc.signal(state(positions=[pos]), cfg())["reason"])

    def test_direction_filter_and_disabled(self):
        self.assertIn("not in kite_bot.directions", smc.signal(state(), cfg(directions=["PE"]))["reason"])
        self.assertIn("disabled", smc.signal(state(), cfg(enabled=False))["reason"])

    def test_market_closed(self):
        s = smc.signal(state("13:25") | {"now": at("13:25", "2026-12-05")}, cfg())
        self.assertEqual(s["action"], "none")


class OrderAndManage(unittest.TestCase):
    def test_paper_mode_proposes_nothing(self):
        sig = smc.signal(state(), cfg())
        r = smc.order({"signal": sig, "quote": {"last_price": 80, "lot_size": 65, "tick_size": 0.05}},
                      cfg(mode="paper"))
        self.assertEqual(r["action"], "paper")
        self.assertNotIn("call", r)

    def test_order_is_tagged_and_explained(self):
        sig = smc.signal(state(), cfg())
        r = smc.order({"signal": sig, "quote": {"last_price": 80, "lot_size": 65, "tick_size": 0.05}}, cfg())
        self.assertEqual(r["action"], "place")
        self.assertEqual(r["call"]["tag"], "SMCBOT")
        self.assertEqual(r["call"]["tradingsymbol"], "NIFTY26D0825550CE")
        self.assertTrue(r["why"].startswith("NIFTY SMC long"))
        self.assertIn("buy 1 lot(s)", r["why"])

    def mng(self, now, candles):
        sym = "NIFTY26D0825550CE"
        s = {"now": at(now), "orders": {"data": [entry()]},
             "positions": {"data": [{"tradingsymbol": sym, "exchange": "NFO", "product": "MIS", "quantity": 65,
                                     "average_price": 80.8, "last_price": 85, "pnl": 0}]},
             "candles": {"NIFTY": {"data": candles}}, "quotes": {sym: 85}, "ticks": {sym: 0.05}}
        return smc.manage(s, cfg())

    def test_places_the_stop_while_the_setup_holds(self):
        r = self.mng("13:31", upto("13:31"))
        self.assertEqual([a["kind"] for a in r["actions"]], ["stop"])
        self.assertEqual(r["actions"][0]["call"]["tag"], "SMCBOT")

    def test_exits_when_the_index_hits_the_setup_stop(self):
        c = upto("13:25")
        c.append({"date": at("13:25"), "open": 25558, "high": 25560, "low": 25470, "close": 25475})
        r = self.mng("13:31", c)
        self.assertEqual(r["actions"][0]["kind"], "exit")
        self.assertIn("hit the setup's stop 25,480.25", r["actions"][0]["why"])

    def test_exits_on_the_live_index_price_before_the_bar_closes(self):
        r = self.mng("13:31", upto("13:31"))
        self.assertEqual(r["actions"][0]["kind"], "stop")
        sym = "NIFTY26D0825550CE"
        s = {"now": at("13:31"), "orders": {"data": [entry()]},
             "positions": {"data": [{"tradingsymbol": sym, "exchange": "NFO", "product": "MIS", "quantity": 65,
                                     "average_price": 80.8, "last_price": 85}]},
             "candles": {"NIFTY": {"data": upto("13:31")}}, "quotes": {sym: 85}, "ticks": {sym: 0.05},
             "spots": {"NIFTY": 25479.0}}
        r = smc.manage(s, cfg())
        self.assertEqual(r["actions"][0]["kind"], "exit")
        self.assertIn("NIFTY is now 25,479.00, at or past the setup's stop", r["actions"][0]["why"])

    def test_leaves_the_orb_bots_positions_alone(self):
        s = {"now": at("13:31"), "orders": {"data": [entry(tag="ORBBOT")]},
             "positions": {"data": [{"tradingsymbol": "NIFTY26D0825550CE", "exchange": "NFO", "product": "MIS",
                                     "quantity": 65, "average_price": 80.8, "last_price": 85}]},
             "candles": {"NIFTY": {"data": upto("13:31")}}}
        self.assertEqual(smc.manage(s, cfg())["actions"], [])


class Cli(unittest.TestCase):
    def run_cli(self, *argv, stdin=None):
        out, old = io.StringIO(), sys.stdin
        try:
            if stdin is not None:
                sys.stdin = io.StringIO(stdin)
            with redirect_stdout(out):
                smc.main(list(argv))
        finally:
            sys.stdin = old
        return json.loads(out.getvalue())

    def test_scan_signal_config(self):
        self.assertEqual(len(self.run_cli("scan", stdin=json.dumps(state("15:30")))["setups"]), 1)
        self.assertEqual(self.run_cli("signal", stdin=json.dumps(state()))["side"], "CE")
        self.assertEqual(self.run_cli("config")["tag"], "SMCBOT")

    def test_bad_state_is_an_error_line(self):
        out, old = io.StringIO(), sys.stdin
        try:
            sys.stdin = io.StringIO("{}")
            with redirect_stdout(out), self.assertRaises(SystemExit) as cm:
                smc.main(["signal"])
        finally:
            sys.stdin = old
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(json.loads(out.getvalue())["action"], "error")


if __name__ == "__main__":
    unittest.main()
