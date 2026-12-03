"""Tests for the Indian-market (NSE/BSE) scripts.

No network: every HTTP call is replaced with a canned response, and the clock is
pinned wherever a script reads the time.
"""

import datetime
import io
import json
import os
import random
import sys
import tempfile
import unittest
import urllib.parse
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock

from _load import load, ROOT

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

cal = load(".", "market_calendar_indian")
size = load("trader-budget", "size_indian")
risk = load("trader-risk", "check_indian")
ticket = load("trader-broker", "angel_ticket")
alerts = load("trader-alerts", "alerts_indian")
entry = load("trader-entry", "entry_indian")
exitp = load("trader-exit", "exit_indian")
tm = load("trader-timemachine", "timemachine_indian")
news = load("trader-news", "news_indian")
scan = load("trader-scanner", "scan_indian")
universe = load("trader-scanner", "universe_indian")
fii = load("trader-pelosi", "fii_dii")
notifier = load("telegram_bot", "notifier")
cron = load("telegram_bot", "cron_runner")

D = datetime.datetime
CURRENT_LOTS = {"NIFTY": 65, "BANKNIFTY": 30, "SENSEX": 20}


class FakeResp:
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else body.encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def serve(body):
    """Patch urlopen to return body; the mock records the requests made."""
    return mock.patch("urllib.request.urlopen", return_value=FakeResp(body))


def fail():
    return mock.patch("urllib.request.urlopen", side_effect=OSError("network down"))


def run_main(mod, *argv):
    out = io.StringIO()
    with mock.patch.object(sys, "argv", ["prog", *argv]), redirect_stdout(out):
        mod.main()
    return out.getvalue()


# --------------------------------------------------------------------------- calendar


class Calendar(unittest.TestCase):
    def test_utc_to_ist_is_plus_5_30(self):
        self.assertEqual(cal.to_ist(D(2026, 12, 3, 3, 45)), D(2026, 12, 3, 9, 15))
        self.assertEqual(cal.to_ist(D(2026, 12, 3, 20, 0)), D(2026, 12, 4, 1, 30))

    def test_aware_utc_input_gives_naive_ist(self):
        got = cal.to_ist(D(2026, 12, 3, 3, 45, tzinfo=datetime.timezone.utc))
        self.assertEqual(got, D(2026, 12, 3, 9, 15))
        self.assertIsNone(got.tzinfo)

    def test_now_is_ist(self):
        before = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        got = cal.to_ist()
        self.assertIsNone(got.tzinfo)
        self.assertLess(abs((got - before) - datetime.timedelta(hours=5, minutes=30)), datetime.timedelta(seconds=5))

    def test_session_edges(self):
        thu = D(2026, 12, 3)
        self.assertFalse(cal.is_market_open(thu.replace(hour=9, minute=14))[0])
        self.assertTrue(cal.is_market_open(thu.replace(hour=9, minute=15))[0])
        self.assertTrue(cal.is_market_open(thu.replace(hour=15, minute=29))[0])
        ok, msg = cal.is_market_open(thu.replace(hour=15, minute=30))
        self.assertFalse(ok)
        self.assertIn("Post-market", msg)
        self.assertIn("Pre-market", cal.is_market_open(thu.replace(hour=8, minute=0))[1])

    def test_weekend_and_holiday(self):
        ok, msg = cal.is_market_open(D(2026, 12, 5, 11, 0))  # Saturday
        self.assertFalse(ok)
        self.assertIn("Weekend", msg)
        ok, msg = cal.is_market_open(D(2026, 12, 25, 11, 0))  # Friday, Christmas
        self.assertFalse(ok)
        self.assertIn("Christmas", msg)

    def test_holiday_dates_are_valid_and_in_their_year(self):
        for year, table in ((2026, cal.NSE_HOLIDAYS_2026), (2027, cal.NSE_HOLIDAYS_2027)):
            for day in table:
                self.assertEqual(datetime.date.fromisoformat(day).year, year, day)
        self.assertEqual(len(cal.NSE_HOLIDAYS), len(cal.NSE_HOLIDAYS_2026) + len(cal.NSE_HOLIDAYS_2027))

    def test_2027_holidays(self):
        for day, name in ((D(2027, 1, 26, 11), "Republic Day"), (D(2027, 3, 26, 11), "Good Friday"),
                          (D(2027, 4, 14, 11), "Ambedkar")):
            ok, msg = cal.is_market_open(day)
            self.assertFalse(ok)
            self.assertIn(name, msg)
        self.assertTrue(cal.is_market_open(D(2027, 1, 27, 11))[0])
        # Thursday 25 March 2027 evening: skips Good Friday and the weekend
        self.assertEqual(cal.next_market_open(D(2027, 3, 25, 16, 0)), D(2027, 3, 29, 9, 15))
        # Monday 25 January 2027 evening: skips Republic Day
        self.assertEqual(cal.next_market_open(D(2027, 1, 25, 16, 0)), D(2027, 1, 27, 9, 15))

    def test_incomplete_holiday_lists_warn(self):
        self.assertIsNone(cal.holiday_list_warning(D(2026, 12, 3)))
        self.assertIn("incomplete", cal.holiday_list_warning(D(2027, 1, 4)))
        self.assertIn("No NSE holiday list for 2028", cal.holiday_list_warning(D(2028, 1, 3)))

    def test_next_open(self):
        # before the open on a trading day: today at 09:15
        self.assertEqual(cal.next_market_open(D(2026, 12, 3, 8, 0)), D(2026, 12, 3, 9, 15))
        # after the close on Thursday: Friday
        self.assertEqual(cal.next_market_open(D(2026, 12, 3, 16, 0)), D(2026, 12, 4, 9, 15))
        # Friday evening: skips the weekend
        self.assertEqual(cal.next_market_open(D(2026, 12, 4, 16, 0)), D(2026, 12, 7, 9, 15))
        # Thursday 24 Dec evening: skips Christmas and the weekend
        self.assertEqual(cal.next_market_open(D(2026, 12, 24, 16, 0)), D(2026, 12, 28, 9, 15))
        # during the session: tomorrow, not today
        self.assertEqual(cal.next_market_open(D(2026, 12, 3, 11, 0)), D(2026, 12, 4, 9, 15))
        # early on a holiday: the next trading day
        self.assertEqual(cal.next_market_open(D(2026, 10, 2, 8, 0)), D(2026, 10, 5, 9, 15))


# --------------------------------------------------------------------------- lot sizes


class LotSizes(unittest.TestCase):
    def test_every_copy_of_the_lot_table_agrees(self):
        with open(os.path.join(ROOT, "config_indian.json")) as fh:
            config = {k: v["lot_size"] for k, v in json.load(fh)["indices"].items()}
        self.assertEqual(config, CURRENT_LOTS)
        self.assertEqual(size.INDEX_LOTS, CURRENT_LOTS)
        self.assertEqual(ticket.INDEX_LOTS, CURRENT_LOTS)
        self.assertEqual({k: v["lot_size"] for k, v in cron.INDICES.items()}, CURRENT_LOTS)
        with mock.patch.object(risk, "CONFIG_FILE", "/nonexistent/config.json"):
            fallback = risk.load_config()["indices"]
        self.assertEqual({k: v["lot_size"] for k, v in fallback.items()}, CURRENT_LOTS)


# --------------------------------------------------------------------------- budget


class Budget(unittest.TestCase):
    def test_nifty_rounds_down_to_whole_lots(self):
        r = size.calculate_option_lots("NIFTY", 50000, 125, 95, 2000)
        # 2000 / 30 = 66.7 units -> one lot of 65
        self.assertEqual((r["lot_size"], r["lots"], r["total_qty"]), (65, 1, 65))
        self.assertEqual(r["capital_used_inr"], 8125.0)
        self.assertEqual(r["max_risk_inr"], 1950.0)
        self.assertEqual(r["status"], "APPROVED")

    def test_banknifty_is_not_sized_as_nifty(self):
        for sym in ("BANKNIFTY", "banknifty", "Bank Nifty", "BANKNIFTY26DEC54000CE"):
            self.assertEqual(size.calculate_option_lots(sym, 50000, 300, 250, 2000)["lot_size"], 30, sym)

    def test_sensex(self):
        r = size.calculate_option_lots("SENSEX", 50000, 200, 150, 2000)
        self.assertEqual((r["lot_size"], r["lots"], r["total_qty"]), (20, 2, 40))

    def test_budget_can_be_the_binding_limit(self):
        # risk allows 2000 units but 10,000 / 125 = 80 units -> one lot
        r = size.calculate_option_lots("NIFTY", 10000, 125, 124, 2000)
        self.assertEqual(r["lots"], 1)
        r = size.calculate_option_lots("NIFTY", 8000, 125, 124, 2000)
        self.assertEqual(r["lots"], 0)
        self.assertTrue(r["status"].startswith("REJECTED"))

    def test_too_little_risk_for_one_lot_is_rejected(self):
        r = size.calculate_option_lots("NIFTY", 50000, 125, 95, 1000)
        self.assertEqual((r["lots"], r["total_qty"]), (0, 0))
        self.assertTrue(r["status"].startswith("REJECTED"))

    def test_unknown_symbol_sizes_in_single_units(self):
        r = size.calculate_option_lots("RELIANCE", 50000, 100, 90, 2000)
        self.assertEqual((r["lot_size"], r["total_qty"]), (1, 200))

    def test_stop_at_or_above_entry_uses_the_minimum_risk(self):
        r = size.calculate_option_lots("NIFTY", 1_000_000, 100, 100, 2000)
        self.assertEqual(r["risk_per_unit"], 0.05)

    def test_cli(self):
        out = run_main(size, "--symbol", "BANKNIFTY", "--entry", "300", "--stop", "250")
        self.assertIn("lot_size            : 30", out)
        self.assertIn("APPROVED", out)


# --------------------------------------------------------------------------- risk


class Risk(unittest.TestCase):
    OPEN = D(2026, 12, 3, 10, 30)  # Thursday, mid-session

    def check(self, now=None, **kw):
        args = dict(symbol="NIFTY", qty=65, entry=125, stop=100)
        args.update(kw)
        with mock.patch.object(risk, "to_ist", return_value=now or self.OPEN):
            return risk.check_order_risk(**args)

    def codes(self, res):
        return [r.split(":")[0] for r in res["reasons"]]

    def test_a_clean_order_passes(self):
        res = self.check()
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["potential_loss_inr"], 1625.0)
        self.assertEqual(res["reasons"], ["All risk parameters passed successfully."])

    def test_market_closed(self):
        res = self.check(now=D(2026, 12, 5, 10, 30))
        self.assertEqual(res["status"], "BLOCK")
        self.assertIn("MARKET_CLOSED", self.codes(res))

    def test_no_new_entries_from_15_00(self):
        self.assertEqual(self.check(now=D(2026, 12, 3, 14, 59))["status"], "PASS")
        res = self.check(now=D(2026, 12, 3, 15, 0))
        self.assertEqual(self.codes(res), ["TIME_LIMIT"])

    def test_trade_count_limit(self):
        self.assertEqual(self.check(trades_today=2)["status"], "PASS")
        self.assertEqual(self.codes(self.check(trades_today=3)), ["TRADES_LIMIT"])

    def test_daily_loss_limit(self):
        self.assertEqual(self.check(realized_loss_today=4999)["status"], "PASS")
        self.assertEqual(self.codes(self.check(realized_loss_today=5000)), ["DAILY_LOSS_LIMIT"])

    def test_per_trade_loss_cap(self):
        # 65 x 30 = 1950 is under the 2000 cap; 65 x 31 = 2015 is over
        self.assertEqual(self.check(stop=95)["status"], "PASS")
        self.assertEqual(self.codes(self.check(stop=94)), ["TRADE_LOSS_LIMIT"])

    def test_short_risk_counts_too(self):
        self.assertEqual(self.codes(self.check(entry=100, stop=140)), ["TRADE_LOSS_LIMIT"])

    def test_lot_multiples(self):
        self.assertIn("LOT_SIZE_ERROR", self.codes(self.check(qty=50, stop=120)))
        self.assertEqual(self.check(qty=130, stop=115)["status"], "PASS")

    def test_banknifty_uses_its_own_lot(self):
        self.assertEqual(self.check(symbol="BANKNIFTY", qty=60, stop=110)["status"], "PASS")
        self.assertEqual(self.check(symbol="BANKNIFTY26DEC54000CE", qty=30, stop=100)["status"], "PASS")
        self.assertIn("LOT_SIZE_ERROR", self.codes(self.check(symbol="BANKNIFTY", qty=65, stop=120)))
        self.assertEqual(self.check(symbol="SENSEX", qty=40, stop=100)["status"], "PASS")

    def test_stocks_have_no_lot_rule(self):
        self.assertEqual(self.check(symbol="RELIANCE", qty=7, stop=100)["status"], "PASS")

    def test_every_failed_rule_is_reported(self):
        res = self.check(now=D(2026, 12, 3, 15, 20), qty=50, stop=50, trades_today=5, realized_loss_today=9000)
        self.assertEqual(set(self.codes(res)),
                         {"TIME_LIMIT", "TRADES_LIMIT", "DAILY_LOSS_LIMIT", "TRADE_LOSS_LIMIT", "LOT_SIZE_ERROR"})

    def test_cli(self):
        with mock.patch.object(risk, "to_ist", return_value=self.OPEN):
            out = run_main(risk, "--qty", "65", "--entry", "125", "--stop", "100")
        self.assertIn("PASS", out)
        self.assertIn("₹1,625.00", out)


# --------------------------------------------------------------------------- broker ticket


class Ticket(unittest.TestCase):
    def test_market_order(self):
        p = ticket.create_order_payload("NIFTY26DEC24500CE", 12345, "buy", 2)
        self.assertEqual(p, {
            "variety": "NORMAL", "tradingsymbol": "NIFTY26DEC24500CE", "symboltoken": "12345",
            "transactiontype": "BUY", "exchange": "NFO", "ordertype": "MARKET", "producttype": "INTRADAY",
            "duration": "DAY", "price": "0", "quantity": "130",
        })

    def test_limit_order_keeps_its_price(self):
        p = ticket.create_order_payload("SENSEX26DEC80000PE", "1", "SELL", 3, order_type="limit", price=210.5,
                                        exchange="BFO", product="carryforward")
        self.assertEqual((p["ordertype"], p["price"], p["quantity"]), ("LIMIT", "210.50", "60"))
        self.assertEqual((p["exchange"], p["producttype"]), ("BFO", "CARRYFORWARD"))

    def test_market_order_ignores_a_price(self):
        self.assertEqual(ticket.create_order_payload("NIFTY", "1", "BUY", 1, price=99)["price"], "0")

    def test_banknifty_quantity(self):
        self.assertEqual(ticket.create_order_payload("BANKNIFTY26DEC54000CE", "1", "BUY", 2)["quantity"], "60")

    def test_stock_lots_are_shares(self):
        self.assertEqual(ticket.create_order_payload("RELIANCE-EQ", "2885", "BUY", 5, exchange="NSE")["quantity"], "5")

    def test_cli_prints_valid_json(self):
        out = run_main(ticket, "--symbol", "NIFTY26DEC24500CE", "--lots", "2", "--limit-price", "120")
        payload = json.loads(out[out.index("{"):])
        self.assertEqual((payload["quantity"], payload["ordertype"], payload["price"]), ("130", "LIMIT", "120.00"))

    def test_limit_prices_snap_to_the_tick_in_the_traders_favour(self):
        def price(side, p, **kw):
            return ticket.create_order_payload("NIFTY26DEC24500CE", "1", side, 1, order_type="LIMIT", price=p, **kw)["price"]
        self.assertEqual(price("BUY", 120.07), "120.05")   # never pay more than asked
        self.assertEqual(price("SELL", 120.01), "120.05")  # never sell for less
        self.assertEqual(price("BUY", 120.05), "120.05")   # on the tick: unchanged
        self.assertEqual(price("SELL", 0.3), "0.30")
        self.assertEqual(price("BUY", 120.07, tick=0.01), "120.07")
        with self.assertRaisesRegex(ValueError, "at least one tick"):
            price("BUY", 0.04)

    def test_round_to_tick(self):
        for mod in (ticket, exitp):
            self.assertEqual(mod.round_to_tick(26040.175, direction="down"), 26040.15)
            self.assertEqual(mod.round_to_tick(26040.175, direction="up"), 26040.2)
            self.assertEqual(mod.round_to_tick(26040.174), 26040.15)
            self.assertEqual(mod.round_to_tick(26040.175), 26040.2)
            self.assertEqual(mod.round_to_tick(0.15, direction="down"), 0.15)  # no float drift to 0.1
            with self.assertRaises(ValueError):
                mod.round_to_tick(1, tick=0)

    def test_cli_refuses_a_sub_tick_limit(self):
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
            run_main(ticket, "--limit-price", "0.04")
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("at least one tick", err.getvalue())


# --------------------------------------------------------------------------- alerts


YAHOO_META = json.dumps({"chart": {"result": [{"meta": {
    "regularMarketPrice": 26100.5, "previousClose": 26000.0, "exchangeName": "NSI", "regularMarketTime": 1764750000,
}}]}})


class Alerts(unittest.TestCase):
    def test_index_names_map_to_yahoo_symbols(self):
        with serve(YAHOO_META) as uo:
            q = alerts.get_quote_yahoo("banknifty")
        self.assertIn("/chart/%5ENSEBANK?", urllib.parse.quote(uo.call_args[0][0].full_url, safe="/:?=&"))
        self.assertEqual((q["symbol"], q["price"], q["prev_close"]), ("BANKNIFTY", 26100.5, 26000.0))

    def test_stocks_get_the_nse_suffix(self):
        for given, want in (("reliance", "RELIANCE.NS"), ("TCS.BO", "TCS.BO"), ("INFY.NS", "INFY.NS")):
            with serve(YAHOO_META) as uo:
                alerts.get_quote_yahoo(given)
            self.assertIn(f"/chart/{want}?", uo.call_args[0][0].full_url)

    def test_a_network_error_is_returned_not_raised(self):
        with fail():
            q = alerts.get_quote_yahoo("NIFTY")
        self.assertIn("network down", q["error"])

    def test_quote_cli(self):
        with serve(YAHOO_META):
            out = run_main(alerts, "quote", "NIFTY")
        self.assertIn("₹26,100.50 (+100.50, +0.39%)", out)

    def test_clock_when_closed(self):
        with mock.patch.object(alerts, "to_ist", return_value=D(2026, 12, 4, 18, 0)):
            out = run_main(alerts, "clock")
        self.assertIn("CLOSED", out)
        self.assertIn("Next Market Open:   07-Dec-2026 09:15 IST", out)
        self.assertNotIn("Warning", out)

    def test_clock_warns_when_the_next_open_is_in_an_incomplete_year(self):
        with mock.patch.object(alerts, "to_ist", return_value=D(2026, 12, 31, 18, 0)):
            out = run_main(alerts, "clock")
        self.assertIn("01-Jan-2027 09:15 IST", out)
        self.assertIn("holiday list for 2027 is incomplete", out)

    def test_clock_when_open(self):
        with mock.patch.object(alerts, "to_ist", return_value=D(2026, 12, 3, 10, 0)):
            out = run_main(alerts)
        self.assertIn("OPEN", out)
        self.assertNotIn("Next Market Open", out)


# --------------------------------------------------------------------------- entry


def yahoo_5m(bars, start_utc=D(2026, 12, 3, 3, 45)):
    """bars: list of (o, h, l, c); timestamps run every 5 minutes from 09:15 IST."""
    epoch = D(1970, 1, 1)
    ts = [int((start_utc + datetime.timedelta(minutes=5 * i) - epoch).total_seconds()) for i in range(len(bars))]
    cols = list(zip(*bars)) if bars else [[], [], [], []]
    return json.dumps({"chart": {"result": [{
        "timestamp": ts,
        "indicators": {"quote": [{"open": list(cols[0]), "high": list(cols[1]), "low": list(cols[2]),
                                  "close": list(cols[3]), "volume": [1000] * len(bars)}]},
    }]}})


RANGE = [(100, 105, 99, 104), (104, 106, 101, 102), (102, 104, 98, 103)]  # range 98 - 106


class Entry(unittest.TestCase):
    OPEN = D(2026, 12, 3, 10, 0)

    def evaluate(self, bars, now=None):
        with mock.patch.object(entry, "to_ist", return_value=now or self.OPEN), serve(yahoo_5m(bars)):
            return entry.evaluate_orb_entry("^NSEI")

    def test_bars_are_stamped_in_ist(self):
        with serve(yahoo_5m(RANGE)):
            bars = entry.fetch_5m_bars("^NSEI")
        self.assertEqual([b["time"] for b in bars], ["09:15", "09:20", "09:25"])

    def test_bars_missing_a_price_are_dropped(self):
        with serve(yahoo_5m(RANGE + [(103, None, 102, 103)])):
            self.assertEqual(len(entry.fetch_5m_bars("^NSEI")), 3)

    def test_a_failed_fetch_gives_no_bars(self):
        with fail():
            self.assertEqual(entry.fetch_5m_bars("^NSEI"), [])

    def test_market_closed(self):
        self.assertEqual(self.evaluate(RANGE, now=D(2026, 12, 5, 10, 0))["status"], "MARKET_CLOSED")

    def test_range_still_forming(self):
        self.assertEqual(self.evaluate(RANGE[:2])["status"], "WAITING")

    def test_inside_the_range(self):
        res = self.evaluate(RANGE + [(103, 105.5, 102, 105)])
        self.assertEqual((res["status"], res["or_high"], res["or_low"], res["last_price"]), ("WAITING", 106, 98, 105))

    def test_a_wick_above_is_not_a_breakout(self):
        self.assertEqual(self.evaluate(RANGE + [(105, 108, 104, 105.9)])["status"], "WAITING")

    def test_first_close_above_the_range_triggers(self):
        res = self.evaluate(RANGE + [(104, 105, 103, 104), (104, 108, 104, 107), (107, 110, 106, 109)])
        self.assertEqual((res["status"], res["bar_time"], res["trigger_price"]), ("TRIGGERED", "09:35", 107))

    def test_cli(self):
        with mock.patch.object(entry, "to_ist", return_value=self.OPEN), serve(yahoo_5m(RANGE + [(104, 108, 104, 107)])):
            out = run_main(entry, "^NSEI")
        self.assertIn("Status: TRIGGERED", out)
        self.assertIn("15m Opening Range: ₹98.00 - ₹106.00", out)


# --------------------------------------------------------------------------- exit


class Exit(unittest.TestCase):
    def test_long_stop_at_the_range_midpoint(self):
        p = exitp.plan_exit("NIFTY", 26100, or_high=26080, or_low=26000, risk_reward=2)
        self.assertEqual((p["side"], p["stop_loss"], p["risk_per_share"], p["target"]), ("long", 26040.0, 60.0, 26220.0))
        self.assertEqual((p["reward_to_risk"], p["flat_by_time"]), ("2:1", "15:15 IST"))

    def test_long_default_half_percent_stop(self):
        p = exitp.plan_exit("NIFTY", 20000)
        self.assertEqual((p["stop_loss"], p["risk_per_share"], p["target"]), (19900.0, 100.0, 20150.0))
        self.assertEqual(p["reward_per_share"], 150.0)

    def test_short_stop_at_the_range_midpoint(self):
        p = exitp.plan_exit("NIFTY", 25980, or_high=26080, or_low=26000, risk_reward=2, side="short")
        self.assertEqual((p["side"], p["stop_loss"], p["risk_per_share"], p["target"]), ("short", 26040.0, 60.0, 25860.0))
        self.assertEqual(p["reward_per_share"], 120.0)

    def test_short_default_stop_is_above_the_entry(self):
        p = exitp.plan_exit("NIFTY", 20000, side="SHORT")
        self.assertEqual((p["stop_loss"], p["risk_per_share"], p["target"]), (20100.0, 100.0, 19850.0))

    def test_prices_land_on_the_tick(self):
        # midpoint 26040.175: a long stop goes down to 26040.15, a short stop up to 26040.20
        p = exitp.plan_exit("NIFTY", 26100.3, or_high=26080.15, or_low=26000.2, risk_reward=2)
        self.assertEqual((p["stop_loss"], p["risk_per_share"], p["target"]), (26040.15, 60.15, 26220.6))
        p = exitp.plan_exit("NIFTY", 25980.3, or_high=26080.15, or_low=26000.2, risk_reward=2, side="short")
        self.assertEqual((p["stop_loss"], p["risk_per_share"], p["target"]), (26040.2, 59.9, 25860.5))
        for side, entry_ in (("long", 123.45), ("short", 123.45), ("long", 26111.11), ("short", 999.99)):
            for rr in (1, 1.5, 2, 3.3):
                p = exitp.plan_exit("X", entry_, risk_reward=rr, side=side)
                for key in ("stop_loss", "target"):
                    self.assertAlmostEqual(p[key] / 0.05, round(p[key] / 0.05), places=6, msg=(side, entry_, rr, key))

    def test_target_rounds_toward_the_entry(self):
        # long: 100 + 0.5 x 1.3 = 100.65 exactly; 100 + 0.5 x 1.33 = 100.665 -> 100.65, not 100.70
        self.assertEqual(exitp.plan_exit("X", 100, risk_reward=1.33)["target"], 100.65)
        # short: 100 - 0.5 x 1.33 = 99.335 -> 99.35, not 99.30
        self.assertEqual(exitp.plan_exit("X", 100, risk_reward=1.33, side="short")["target"], 99.35)

    def test_a_custom_tick(self):
        p = exitp.plan_exit("RELIANCE", 1234.56, tick=0.01)
        self.assertEqual(p["stop_loss"], 1228.38)  # 1234.56 x 0.995 = 1228.3872, down to the paisa

    def test_a_stop_on_the_wrong_side_is_refused(self):
        # long entry inside the range: the midpoint is above the entry
        with self.assertRaisesRegex(ValueError, "not below the entry"):
            exitp.plan_exit("NIFTY", 26030, or_high=26080, or_low=26000)
        # short entry above the midpoint
        with self.assertRaisesRegex(ValueError, "not above the entry"):
            exitp.plan_exit("NIFTY", 26100, or_high=26080, or_low=26000, side="short")
        # entry exactly at the midpoint: zero risk is no plan
        with self.assertRaises(ValueError):
            exitp.plan_exit("NIFTY", 26040, or_high=26080, or_low=26000)

    def test_bad_inputs(self):
        for kwargs in ({"side": "sideways"}, {"or_high": 26000}, {"or_high": 25900, "or_low": 26000},
                       {"risk_reward": 0}):
            with self.assertRaises(ValueError, msg=kwargs):
                exitp.plan_exit("NIFTY", 26100, **kwargs)
        with self.assertRaises(ValueError):
            exitp.plan_exit("NIFTY", 0)
        with self.assertRaisesRegex(ValueError, "at or below zero"):
            exitp.plan_exit("X", 10, or_high=16, or_low=14, risk_reward=3, side="short")

    def test_cli(self):
        out = run_main(exitp, "--entry", "20000", "--rr", "1")
        self.assertIn("Take Profit:      ₹20,100.00", out)
        out = run_main(exitp, "--entry", "20000", "--rr", "1", "--side", "short")
        self.assertIn("(short)", out)
        self.assertIn("Take Profit:      ₹19,900.00", out)

    def test_cli_refusal_is_one_line_and_exit_2(self):
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
            run_main(exitp, "--entry", "26030", "--or-high", "26080", "--or-low", "26000")
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(len(err.getvalue().strip().splitlines()), 1)
        self.assertIn("not below the entry", err.getvalue())


# --------------------------------------------------------------------------- time machine


class TimeMachine(unittest.TestCase):
    def test_bars_until_square_off(self):
        self.assertEqual(tm.bars_until_square_off("09:15"), 72)
        self.assertEqual(tm.bars_until_square_off("09:30"), 69)
        self.assertEqual(tm.bars_until_square_off("09:31"), 68)  # mid-bar: counts from the next bar
        self.assertEqual(tm.bars_until_square_off("12:00"), 39)
        self.assertEqual(tm.bars_until_square_off("15:10"), 1)
        self.assertEqual(tm.bars_until_square_off(datetime.time(14, 15)), 12)
        for bad in ("09:14", "15:15", "16:00", "9.30", "noon"):
            with self.assertRaises(ValueError, msg=bad):
                tm.bars_until_square_off(bad)

    def test_rates_add_up_to_100(self):
        r = tm.simulate_trade(26000, 25950, 26100, iterations=500, seed=7)
        self.assertAlmostEqual(r["target_rate_pct"] + r["stop_rate_pct"] + r["market_close_pct"], 100, places=1)
        self.assertEqual((r["iterations"], r["side"], r["entry_time"], r["bars_to_square_off"], r["reward_to_risk"]),
                         (500, "long", "09:30", 69, 2.0))

    def test_same_seed_same_result(self):
        a = tm.simulate_trade(26000, 25950, 26100, iterations=300, seed=11)
        b = tm.simulate_trade(26000, 25950, 26100, iterations=300, seed=11)
        self.assertEqual(a, b)
        self.assertNotEqual(a, tm.simulate_trade(26000, 25950, 26100, iterations=300, seed=12))

    def test_a_late_entry_has_less_time_to_resolve(self):
        early = tm.simulate_trade(26000, 25800, 26200, iterations=2000, seed=1, entry_time="09:30")
        late = tm.simulate_trade(26000, 25800, 26200, iterations=2000, seed=1, entry_time="14:30")
        self.assertEqual(late["bars_to_square_off"], 9)
        self.assertGreater(late["market_close_pct"], early["market_close_pct"] + 30)

    def test_the_replay_stops_at_square_off(self):
        # count the random draws: one per bar, never past 15:15
        draws = []
        real = random.Random(3)
        class Counting:
            def gauss(self, mu, sigma):
                draws.append(1)
                return real.gauss(mu, sigma)
        with mock.patch.object(tm.random, "Random", return_value=Counting()):
            tm.simulate_trade(26000, 1, 10**9, iterations=4, seed=0, entry_time="15:00")
        self.assertEqual(len(draws), 4 * 3)

    def test_a_tight_stop_is_hit_more_than_a_far_target(self):
        r = tm.simulate_trade(26000, 25990, 26500, iterations=1000, seed=3)
        self.assertGreater(r["stop_rate_pct"], r["target_rate_pct"])

    def test_far_levels_reach_the_square_off(self):
        r = tm.simulate_trade(26000, 20000, 32000, iterations=200, seed=5)
        self.assertEqual(r["market_close_pct"], 100.0)

    def test_short_trades_mirror_longs(self):
        r = tm.simulate_trade(26000, 26010, 25500, iterations=1000, seed=9)
        self.assertEqual(r["side"], "short")
        self.assertGreater(r["stop_rate_pct"], r["target_rate_pct"])
        self.assertEqual(r["reward_to_risk"], 50.0)

    def test_inconsistent_plans_are_refused(self):
        for entry_, stop, target in ((100, 100, 110), (100, 105, 110), (100, 95, 90), (100, 95, 100)):
            with self.assertRaises(ValueError, msg=(entry_, stop, target)):
                tm.simulate_trade(entry_, stop, target, iterations=10)
        with self.assertRaises(ValueError):
            tm.simulate_trade(100, 95, 110, iterations=0)

    def test_cli(self):
        out = run_main(tm, "--entry", "26000", "--stop", "25950", "--target", "26100",
                       "--entry-time", "13:00", "--runs", "200", "--seed", "4")
        self.assertIn("Entry at 13:00 IST: 27 five-minute bars to the 15:15 square-off", out)
        res = json.loads(run_main(tm, "--entry", "26000", "--stop", "25950", "--target", "26100",
                                  "--runs", "200", "--seed", "4", "--json"))
        self.assertEqual(res, tm.simulate_trade(26000, 25950, 26100, iterations=200, seed=4))

    def test_cli_refusal(self):
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, redirect_stderr(err):
            run_main(tm, "--entry", "26000", "--stop", "26050", "--target", "26100")
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("stop must be below the entry", err.getvalue())


# --------------------------------------------------------------------------- news


RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Nifty ends at record high</title><link>https://example.com/a</link>
<pubDate>Thu, 03 Dec 2026 16:00:00 +0530</pubDate><description><![CDATA[<p>Index <b>gains</b> 1%</p>]]></description></item>
<item><title>Rupee steadies</title><link>https://example.com/b</link><description>Bank Nifty options active</description></item>
<item><title>Gold prices fall</title><link>https://example.com/c</link></item>
<item><title></title><link>https://example.com/d</link></item>
</channel></rss>"""


class News(unittest.TestCase):
    def items(self):
        with serve(RSS):
            return news.parse_items(news.fetch_feed("https://example.com/rss"), "test")

    def test_parse_skips_untitled_items_and_strips_html(self):
        items = self.items()
        self.assertEqual([i["title"] for i in items], ["Nifty ends at record high", "Rupee steadies", "Gold prices fall"])
        self.assertEqual(items[0]["summary"], "Index gains 1%")
        self.assertEqual(items[0]["source"], "test")

    def test_filter_matches_title_or_summary_case_insensitively(self):
        got = news.filter_news(self.items(), ["NIFTY"])
        self.assertEqual([i["title"] for i in got], ["Nifty ends at record high", "Rupee steadies"])
        self.assertEqual(len(news.filter_news(self.items(), [])), 3)

    def test_a_failed_feed_warns_and_yields_nothing(self):
        err = io.StringIO()
        with fail(), redirect_stderr(err):
            root = news.fetch_feed("https://example.com/rss")
        self.assertIsNone(root)
        self.assertEqual(news.parse_items(root, "x"), [])
        self.assertIn("network down", err.getvalue())

    def test_cli_dedupes_across_feeds(self):
        # every feed serves the same items: each headline must print once
        with serve(RSS):
            out = run_main(news, "--json", "--keywords", "nifty")
        self.assertEqual([i["title"] for i in json.loads(out)], ["Nifty ends at record high", "Rupee steadies"])


# --------------------------------------------------------------------------- scanner


def daily(closes):
    return json.dumps({"chart": {"result": [{
        "meta": {"regularMarketPrice": closes[-1]},
        "indicators": {"quote": [{"close": closes, "high": closes, "low": closes, "volume": [1] * len(closes)}]},
    }]}})


class Scanner(unittest.TestCase):
    def scan_with(self, closes_by_symbol):
        def fake(req, timeout=None):
            for sym, closes in closes_by_symbol.items():
                if f"/chart/{sym}?" in req.full_url:
                    return FakeResp(daily(closes))
            raise OSError("unknown symbol")
        with mock.patch("urllib.request.urlopen", side_effect=fake), redirect_stdout(io.StringIO()):
            return scan.scan_setups(list(closes_by_symbol))

    def test_20_day_breakout(self):
        hits = self.scan_with({"A.NS": [100 + i % 5 for i in range(25)] + [110]})
        self.assertEqual(hits, [{"symbol": "A.NS", "setup": "20D Breakout", "price": 110}])

    def test_reclaim_of_the_20_day_average(self):
        closes = [100] * 10 + [110] * 10 + [95, 106]  # average of the prior 20 is 105.5
        self.assertEqual(self.scan_with({"B.NS": closes})[0]["setup"], "Reclaim 20-DMA")

    def test_no_setup(self):
        self.assertEqual(self.scan_with({"C.NS": [100 - i * 0.1 for i in range(25)]}), [])

    def test_short_history_and_errors_are_skipped(self):
        self.assertEqual(self.scan_with({"D.NS": [100] * 10 + [200], "E.NS": None}), [])

    def test_missing_closes_are_dropped(self):
        with serve(daily([100, None, 101])):
            self.assertEqual(scan.fetch_chart("X.NS")["closes"], [100, 101])

    def test_universe_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "trader", "universe.txt")
            with redirect_stdout(io.StringIO()):
                universe.build_universe(path)
            with open(path, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        self.assertEqual(len(lines), len(universe.INDIAN_STOCKS))
        self.assertEqual(lines[0], "RELIANCE.NS|Reliance Industries Ltd")
        self.assertTrue(all(line.count("|") == 1 for line in lines))


# --------------------------------------------------------------------------- FII / DII


class FiiDii(unittest.TestCase):
    def test_picks_fii_dii_headlines(self):
        feed = ("<rss><item><title><![CDATA[FII sell Rs 1,200 cr, DII buy Rs 900 cr]]></title></item>"
                "<item><title>Sensex rises</title></item></rss>")
        with serve(feed):
            self.assertEqual(fii.get_fii_dii_summary(), ["FII sell Rs 1,200 cr, DII buy Rs 900 cr"])

    def test_nothing_found_or_offline(self):
        with serve("<rss><item><title>Sensex rises</title></item></rss>"):
            self.assertEqual(fii.get_fii_dii_summary(), [])
        with fail():
            self.assertEqual(fii.get_fii_dii_summary(), [])
        with fail():
            out = json.loads(run_main(fii, "--json"))
        self.assertEqual(len(out["latest_reports"]), 1)


# --------------------------------------------------------------------------- Telegram


class Telegram(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("TELEGRAM_", "ANGEL_"))}
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_no_credentials_sends_nothing(self):
        with mock.patch.object(notifier.os.path, "exists", return_value=False), \
                mock.patch("urllib.request.urlopen") as uo, redirect_stdout(io.StringIO()):
            self.assertFalse(notifier.send_telegram_message("hi"))
        uo.assert_not_called()

    def test_message_is_posted_to_the_bot(self):
        os.environ.update(TELEGRAM_BOT_TOKEN="TOKEN", TELEGRAM_CHAT_ID="42")
        with serve('{"ok": true}') as uo:
            self.assertTrue(notifier.send_morning_bell_alert(26100, 59000.5, 85000))
        req = uo.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.telegram.org/botTOKEN/sendMessage")
        body = urllib.parse.parse_qs(req.data.decode())
        self.assertEqual(body["chat_id"], ["42"])
        self.assertIn("₹59,000.50", body["text"][0])

    def test_orb_signal_reward_to_risk(self):
        os.environ.update(TELEGRAM_BOT_TOKEN="T", TELEGRAM_CHAT_ID="1")
        with serve('{"ok": true}') as uo:
            notifier.send_orb_signal("NIFTY", 26100, 26080, 26000, "NIFTY 26100 CE", 120, 100, 160, 1, 65)
        text = urllib.parse.parse_qs(uo.call_args[0][0].data.decode())["text"][0]
        self.assertIn("2.0:1 R:R", text)
        self.assertIn("1 Lot(s) (65 Qty)", text)

    def test_a_failed_send_returns_false(self):
        os.environ.update(TELEGRAM_BOT_TOKEN="T", TELEGRAM_CHAT_ID="1")
        with fail(), redirect_stderr(io.StringIO()):
            self.assertFalse(notifier.send_squareoff_reminder())

    def test_runner_does_nothing_when_closed(self):
        with mock.patch.object(cron, "to_ist", return_value=D(2026, 12, 5, 9, 16)), \
                mock.patch.object(cron, "fetch_quotes") as fq, redirect_stdout(io.StringIO()):
            cron.run_market_check()
        fq.assert_not_called()

    def test_runner_never_sends_made_up_prices(self):
        for quotes in ({}, {"NIFTY": 26100.0, "BANKNIFTY": 59000.0}):
            out = io.StringIO()
            with mock.patch.object(cron, "to_ist", return_value=D(2026, 12, 3, 9, 16)), \
                    mock.patch.object(cron, "fetch_quotes", return_value=quotes), \
                    mock.patch.object(cron, "send_morning_bell_alert") as bell, redirect_stdout(out):
                cron.run_market_check()
            bell.assert_not_called()
            self.assertIn("Skipping price alerts", out.getvalue())
            self.assertIn("SENSEX", out.getvalue())

    def test_square_off_reminder_needs_no_quotes(self):
        with mock.patch.object(cron, "to_ist", return_value=D(2026, 12, 3, 15, 11)), \
                mock.patch.object(cron, "fetch_quotes", return_value={}) as fq, \
                mock.patch.object(cron, "send_squareoff_reminder") as sq, redirect_stdout(io.StringIO()):
            cron.run_market_check()
        sq.assert_called_once_with(D(2026, 12, 3, 15, 11))
        fq.assert_not_called()

    def test_runner_sends_the_bell_and_the_square_off_reminder(self):
        with mock.patch.object(cron, "fetch_quotes", return_value={"NIFTY": 1.0, "BANKNIFTY": 2.0, "SENSEX": 3.0}), \
                mock.patch.object(cron, "send_morning_bell_alert") as bell, \
                mock.patch.object(cron, "send_squareoff_reminder") as sq, redirect_stdout(io.StringIO()):
            with mock.patch.object(cron, "to_ist", return_value=D(2026, 12, 3, 9, 16)):
                cron.run_market_check()
            with mock.patch.object(cron, "to_ist", return_value=D(2026, 12, 3, 15, 11)):
                cron.run_market_check()
            with mock.patch.object(cron, "to_ist", return_value=D(2026, 12, 3, 11, 0)):
                cron.run_market_check()
        bell.assert_called_once_with(1.0, 2.0, 3.0, as_of=D(2026, 12, 3, 9, 16))
        sq.assert_called_once_with(D(2026, 12, 3, 15, 11))

    def runs(self, now, task):
        out = io.StringIO()
        with mock.patch.object(cron, "to_ist", return_value=now), \
                mock.patch.object(cron, "fetch_quotes", return_value={"NIFTY": 1.0, "BANKNIFTY": 2.0, "SENSEX": 3.0}), \
                mock.patch.object(cron, "send_morning_bell_alert") as bell, \
                mock.patch.object(cron, "send_squareoff_reminder") as sq, redirect_stdout(out):
            cron.run_market_check(task)
        return bell, sq, out.getvalue()

    def test_a_late_scheduled_run_still_sends_its_alert(self):
        # the 09:15 bell run started 22 minutes late
        bell, sq, _ = self.runs(D(2026, 12, 3, 9, 37), "bell")
        bell.assert_called_once_with(1.0, 2.0, 3.0, as_of=D(2026, 12, 3, 9, 37))
        sq.assert_not_called()
        # the 14:55 square-off run started 18 minutes late
        bell, sq, _ = self.runs(D(2026, 12, 3, 15, 13), "squareoff")
        sq.assert_called_once_with(D(2026, 12, 3, 15, 13))
        bell.assert_not_called()

    def test_by_the_clock_a_late_run_sends_nothing(self):
        bell, sq, out = self.runs(D(2026, 12, 3, 15, 20), "auto")
        bell.assert_not_called()
        sq.assert_not_called()
        self.assertIn("No alert is due", out)

    def test_a_breakout_run_sends_no_bell(self):
        bell, sq, out = self.runs(D(2026, 12, 3, 9, 16), "breakout")
        bell.assert_not_called()
        sq.assert_not_called()
        self.assertIn("Evaluating NIFTY", out)

    def test_a_named_task_still_respects_the_market_hours(self):
        bell, sq, out = self.runs(D(2026, 12, 3, 15, 31), "squareoff")
        sq.assert_not_called()
        self.assertIn("Market is closed", out)

    def test_task_from_clock(self):
        for hhmm, want in (("09:15", "bell"), ("09:18", "bell"), ("09:19", None), ("09:30", "breakout"),
                           ("14:45", "breakout"), ("15:10", "squareoff"), ("15:14", None)):
            self.assertEqual(cron.task_from_clock(hhmm), want, hhmm)
        with self.assertRaises(ValueError):
            cron.run_market_check("lunch")

    def test_cli_task(self):
        with mock.patch.object(cron, "run_market_check") as run:
            cron.main(["--task", "squareoff"])
            cron.main([])
        self.assertEqual([c.args for c in run.call_args_list], [("squareoff",), ("auto",)])
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            cron.main(["--task", "lunch"])

    def test_messages_say_the_real_time(self):
        os.environ.update(TELEGRAM_BOT_TOKEN="T", TELEGRAM_CHAT_ID="1")
        def text(send, *a, **kw):
            with serve('{"ok": true}') as uo:
                send(*a, **kw)
            return urllib.parse.parse_qs(uo.call_args[0][0].data.decode())["text"][0]
        self.assertIn("prices at 09:37 IST", text(notifier.send_morning_bell_alert, 1, 2, 3, as_of=D(2026, 12, 3, 9, 37)))
        msg = text(notifier.send_squareoff_reminder, D(2026, 12, 3, 14, 58))
        self.assertIn("REMINDER (14:58 IST)", msg)
        self.assertIn("Square off by 15:15 IST: 17 min left.", msg)
        self.assertIn("Market closes in 32 minutes", msg)
        msg = text(notifier.send_squareoff_reminder, D(2026, 12, 3, 15, 14, 30))
        self.assertIn("1 min left", msg)  # rounded up, not "past the square-off"
        msg = text(notifier.send_squareoff_reminder, D(2026, 12, 3, 15, 20))
        self.assertIn("past the 15:15 IST square-off", msg)
        self.assertIn("Market closes in 10 minutes", msg)

    def test_the_workflow_maps_each_schedule_to_its_alert(self):
        import re
        path = os.path.join(ROOT, "..", ".github", "workflows", "trader_cron.yml")
        if not os.path.exists(path):
            self.skipTest("workflow lives outside this checkout")
        with open(path, encoding="utf-8") as fh:
            wf = fh.read()
        crons = set(re.findall(r"- cron: '([^']+)'", wf))
        mapped = dict((c, task) for c, task in re.findall(r"github\.event\.schedule == '([^']+)' && '(\w+)'", wf))
        self.assertEqual(mapped, {"45 3 * * 1-5": "bell", "25 9 * * 1-5": "squareoff"})
        self.assertTrue(set(mapped) <= crons, "every mapped schedule must be a real cron entry")
        self.assertIn('--task "$ALERT_TASK"', wf)
        for task in mapped.values():
            self.assertIn(task, cron.TASKS)

    def test_no_login_without_credentials(self):
        with mock.patch.object(cron.os.path, "exists", return_value=False):
            self.assertIsNone(cron.get_smartapi_client())
            self.assertEqual(cron.fetch_quotes(), {})


if __name__ == "__main__":
    unittest.main()
