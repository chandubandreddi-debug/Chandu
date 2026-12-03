---
name: trader-kite
description: Kite ORB Bot. Runs the opening-range breakout strategy on NIFTY weekly options through the Kite (Zerodha) connector, with the account holder approving every order in Kite. Each run reads the 5-minute index candles, today's orders and positions, lets trader-kite/orb_bot.py decide, and then requests approval for exactly the orders it proposes: an IOC limit buy of the ATM call or put after a close outside the 09:15-09:30 range, an SL stop once filled, and an exit on the target, on a close back through the middle of the range, or at the 14:55 square-off. Use when a scheduled ORB bot run fires, or when the user says "run the ORB bot", "check for a breakout", "manage my bot trade", "square off the bot".
---

# Kite ORB Bot

You run one pass of the bot. `orb_bot.py` decides; you fetch the data it needs
through the Kite connector and request approval for the orders it prints, exactly
as printed. The rules here are not negotiable:

- **Never place, modify or cancel an order `orb_bot.py` did not print in this run.**
  Copy its `call` object field for field into the Kite `orders` tool. Do not round,
  resize, re-price or "improve" anything.
- **Every order needs the account holder's approval.** Call `orders` with
  `approval_method: "browser"`. If it returns `approval_required`, report the
  `approval_url` (see Reporting) and do **not** repeat the call. Never open or
  approve the link yourself. Never turn on, or ask for, future-order permission.
- **If anything is unexpected, stop and report.** That includes an `error` action, a
  Kite error, a missing instrument, an expired Kite session, or a position the bot
  did not open. Do not work around it.
- `kite_bot.mode: "paper"` in `config_indian.json` means: report what the bot
  would do, and call no order tool at all. `kite_bot.enabled: false` means: do nothing.

This is a tool, not financial advice. Options can lose their whole premium,
and an order is real money only once the account holder says yes in Kite.

Run everything from the `day-trader-skill/` folder. Write state files to a
scratch directory, never into the repository.

## 1. Check the session

Call `session` with `mode: "status"`. If it is not authenticated or the Kite
session has expired, stop: report that the Kite connector needs signing in again.

## 2. Gather the state

`NOW` is the current time in IST as `YYYY-MM-DDTHH:MM:SS+05:30`. For each
underlying in `kite_bot.underlyings` (run `python3 trader-kite/orb_bot.py config`
to see them; NIFTY by default):

1. Candles: `market` with `mode: "historical"`, `instrument_token: <spot_token>`,
   `interval: "5minute"`, `from_date: "<today> 09:15:00"`, `to_date: "<today> 15:30:00"`.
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
 "candles": {"NIFTY": <candles result>},
 "quotes": {"<tradingsymbol>": <last price>}, "ticks": {"<tradingsymbol>": <tick size>}}
```

For every position whose `tradingsymbol` matches one of the bot's tagged BUY
orders, fetch a fresh price (`market`, `mode: "quote"`, `instruments:
["NFO:<tradingsymbol>"]`) and put the last price and tick size in `quotes` and
`ticks`. Then run:

    python3 trader-kite/orb_bot.py manage --state manage.json

For each entry in `actions`, in order, make its `call` with the `orders` tool, adding
`approval_method: "browser"`. Exits come before anything else.

## 4. Look for an entry

Skip this step if the time is at or after `kite_bot.entry_end`. For each underlying,
write `signal.json`:

```json
{"now": NOW, "underlying": "NIFTY", "candles": <candles result>,
 "expiries": <data.expiries>, "spot_ltp": <spot last price>,
 "orders": <orders result>, "positions": <positions result>}
```

    python3 trader-kite/orb_bot.py signal --state signal.json

If `action` is `none`, record the reason and move on. If it is `lookup`:

1. Confirm the contract: `market` with `mode: "search"`, `search_mode: "get_by_id"`,
   `id: <id>`. If it is not found, stop and report. Do not guess another symbol.
2. Quote it: `market` with `mode: "quote"`, `instruments: [<id>]`.
3. Write `order.json`:
   `{"signal": <the signal output>, "quote": {"last_price": ..., "lot_size": ..., "tick_size": ...}}`
   using `lot_size` and `tick_size` from the instrument search, and run:

        python3 trader-kite/orb_bot.py order --state order.json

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
`kite_bot`: `enabled`, `mode` (`approve` or `paper`), `underlyings`, `directions`
(`CE`, `PE`), `entry_end`, `squareoff`, `stop_pct`, `reward_risk`, `budget_inr`,
`min_premium`, `max_premium`, `max_signal_age_minutes`, `skip_expiry_day`.

To add BANK NIFTY (monthly expiries only) or SENSEX (BFO), add to `underlyings`, for example
`"SENSEX": {"spot_id": "BSE:SENSEX", "spot_token": 265, "exchange": "BFO", "strike_step": 100}`,
after confirming the token with a `market` search.
