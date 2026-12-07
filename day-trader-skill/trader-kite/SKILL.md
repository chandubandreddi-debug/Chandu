---
name: trader-kite
description: Kite ORB + SMC Bot. Runs two strategies on NIFTY weekly options through the Kite (Zerodha) connector, with the account holder approving every order in Kite. The opening-range breakout (orb_bot.py) and the SMC 5-step setup (smc_bot.py, the rules of pine/smc_5step_strategy.pine: HTF POI, liquidity sweep, displacement, FVG, entry at the gap). Each run reads the 5-minute index candles, today's orders and positions, lets trader-kite/orb_bot.py decide, and then requests approval for exactly the orders it proposes: an IOC limit buy of the ATM call or put after a close outside the 09:15-09:30 range, an SL stop once filled, and an exit on the target, on a close back through the middle of the range, or at the 14:55 square-off. The SMC bot buys the ATM call or put once the index trades back into the gap, and exits on the premium stop or target, when the index reaches the setup's own stop or target, or at the square-off. Use when a scheduled bot run fires, or when the user says "run the ORB bot", "run the SMC bot", "check for a breakout", "any SMC setup", "manage my bot trade", "square off the bot".
---

# Kite ORB + SMC Bot

You run one pass of both bots. Two engines decide, each for its own trades:

| Engine | Strategy | Order tag | Config section |
| --- | --- | --- | --- |
| `trader-kite/orb_bot.py` | opening-range breakout | `ORBBOT` | `kite_bot` |
| `trader-kite/smc_bot.py` | SMC 5-step: HTF POI, sweep, displacement, FVG, entry | `SMCBOT` | `smc_bot` |

They take the same state files and print the same kind of output. You fetch the
data they need through the Kite connector and request approval for the orders they
print, exactly as printed. Each manages only positions opened by its own tagged
orders, `max_trades_per_day` counts both together, and the SMC bot never adds to an
underlying that already has an open position. The rules here are not negotiable:

- **Never place, modify or cancel an order that `orb_bot.py` or `smc_bot.py` did not print in this run.**
  Copy its `call` object field for field into the Kite `orders` tool. Do not round,
  resize, re-price or "improve" anything.
- **Every order needs the account holder's approval.** Call `orders` with
  `approval_method: "browser"`. If it returns `approval_required`, report the
  `approval_url` (see Reporting) and do **not** repeat the call. Never open or
  approve the link yourself. Never turn on, or ask for, future-order permission.
- **If anything is unexpected, stop and report.** That includes an `error` action, a
  Kite error, a missing instrument, an expired Kite session, or a position the bot
  did not open. Do not work around it.
- `mode: "paper"` (in `kite_bot` for the ORB bot, `smc_bot` for the SMC bot) means:
  report what that bot would do, and call no order tool for it. `enabled: false` means:
  skip that bot.

This is a tool, not financial advice. Options can lose their whole premium,
and an order is real money only once the account holder says yes in Kite.

Run everything from the `day-trader-skill/` folder. Write state files to a
scratch directory, never into the repository.

## Passes

The routine's prompt ends with the pass to run:

- `Pass: entry and manage.` Both bots: steps 1 to 5.
- `Pass: SMC only.` Every 10 minutes between the full runs: steps 1 to 5, with
  BOTH bots' `manage` in step 3 (so a filled entry gets its stop order within about
  10 minutes, whichever bot opened it), but only `smc_bot.py` in step 4. Skip step 4
  after `smc_bot.entry_end`.
- `Pass: square-off only.` Both bots' step 3 only; no entries.

## 1. Check the session

Call `session` with `mode: "status"`. If it is not authenticated or the Kite
session has expired, stop: report that the Kite connector needs signing in again.

## 2. Gather the state

`NOW` is the current time in IST as `YYYY-MM-DDTHH:MM:SS+05:30`. For each
underlying in `kite_bot.underlyings` (run `python3 trader-kite/orb_bot.py config`
to see them; NIFTY by default):

1. Candles: `market` with `mode: "historical"`, `instrument_token: <spot_token>`,
   `interval: "5minute"`, `from_date: "<7 days ago> 09:15:00"`, `to_date: "<today> 15:30:00"`.
   The SMC bot needs the earlier days for the 60-minute gaps, the previous day's
   high and low, the swings and the ATR; the ORB bot uses today's bars only.
2. Expiries: `market` with `mode: "option_chain"`, `underlying: <name>`,
   `exchange: <exchange>`, `limit: 1`. Keep `data.expiries`.
3. Spot: `market` with `mode: "ltp"`, `instruments: [<spot_id>]`.

Once per run:

4. Orders: `orders` with `mode: "list"`, `limit: 500`.
5. Positions: `portfolio` with `mode: "positions"`, `limit: 500`.

## 3. Manage what is open (always first)

Write `manage.json`:

```json
{"now": NOW, "orders": <orders result>, "positions": <positions result>,
 "candles": {"NIFTY": <candles result>}, "spots": {"NIFTY": <spot last price>},
 "quotes": {"<tradingsymbol>": <last price>}, "ticks": {"<tradingsymbol>": <tick size>}}
```

For every position whose `tradingsymbol` matches one of the bot's tagged BUY
orders, fetch a fresh price (`market`, `mode: "quote"`, `instruments:
["NFO:<tradingsymbol>"]`) and put the last price and tick size in `quotes` and
`ticks`. Then run:

    python3 trader-kite/orb_bot.py manage --state manage.json
    python3 trader-kite/smc_bot.py manage --state manage.json

`spots` lets the SMC bot exit as soon as the index is past the setup's stop or
target, without waiting for the 5-minute bar to close.

A position with no stop order yet gets one here: this is why every pass, not only the
full runs, runs both bots' `manage`. An entry placed in this run is managed by the
next run, 10 minutes later at most.

For each entry in `actions` of each, in order (the ORB bot's first), make its `call` with the `orders` tool, adding
`approval_method: "browser"`. Exits come before anything else.

## 4. Look for an entry

Skip the ORB part if the time is at or after `kite_bot.entry_end`; skip the SMC part
at or after `smc_bot.entry_end`. For each underlying,
write `signal.json`:

```json
{"now": NOW, "underlying": "NIFTY", "candles": <candles result>,
 "expiries": <data.expiries>, "spot_ltp": <spot last price>,
 "orders": <orders result>, "positions": <positions result>}
```

    python3 trader-kite/orb_bot.py signal --state signal.json

If `action` is `none`, record the reason and move on.

Then run the SMC bot on the same file, with `orders` and `positions` fetched
again if the ORB bot just placed an order. Its entries are allowed until
`smc_bot.entry_end` (14:30), so run it even when the ORB step was skipped:

    python3 trader-kite/smc_bot.py signal --state signal.json

The SMC bot refuses an entry when `spot_ltp` is already at or past the setup's stop
or target, so always fill `spot_ltp` with a price fetched in this run. It acts only on
a fill up to `smc_bot.max_signal_age_minutes` (12) old, which assumes the 10-minute
schedule in SCHEDULE.md.

`smc_bot.py scan` lists every setup the rules found, step by step, to compare with
the TradingView strategy. If it is `lookup`:

1. Confirm the contract: `market` with `mode: "search"`, `search_mode: "get_by_id"`,
   `id: <id>`. If it is not found, stop and report. Do not guess another symbol.
2. Quote it: `market` with `mode: "quote"`, `instruments: [<id>]`.
3. Write `order.json`:
   `{"signal": <the signal output>, "quote": {"last_price": ..., "lot_size": ..., "tick_size": ...}}`
   using `lot_size` and `tick_size` from the instrument search, and run:

        python3 trader-kite/orb_bot.py order --state order.json

   (`smc_bot.py order` for an SMC signal.)

4. If `action` is `place`, make `call` with the `orders` tool and
   `approval_method: "browser"`. The entry is IOC: if it is approved late and the
   price has moved, it cancels itself, and the next run can signal again.

## 5. Reporting

End with a short report, newest first:

- **Approval needed:** for each order awaiting approval, one line with the `why`, then
  the `approval_url` on its own line. The account holder must approve it in Kite.
- **Done:** actions that were placed (with order IDs from `approval_status`, if you
  checked).
- **No action:** each underlying's `reason`, plus any `notes` and `warning`.

Keep it plain, so it reads well as a phone notification.

## Settings (config_indian.json)

Top level: `max_loss_per_trade_inr`, `max_daily_loss_inr`, `max_trades_per_day`.
`smc_bot`: `enabled`, `mode`, `htf_minutes`, `use_prev_day`, `poi_window`, `swing_len`,
`sweep_window`, `disp_atr_mult`, `disp_body_pct`, `require_mss`, `entry_at` (`edge` or
`middle`), `entry_window`, `index_reward_risk`, `stop_buffer_points`, `session_start`,
`entry_end`, `squareoff`, `max_signal_age_minutes`. It takes its underlyings, sizing and
premium limits from `kite_bot`.
`kite_bot`: `enabled`, `mode` (`approve` or `paper`), `underlyings`, `directions`
(`CE`, `PE`), `entry_end`, `squareoff`, `stop_pct`, `reward_risk`, `budget_inr`,
`min_premium`, `max_premium`, `max_signal_age_minutes`, `skip_expiry_day`.

To add BANK NIFTY (monthly expiries only) or SENSEX (BFO), add to `underlyings`, for example
`"SENSEX": {"spot_id": "BSE:SENSEX", "spot_token": 265, "exchange": "BFO", "strike_step": 100}`,
after confirming the token with a `market` search.
