# Scheduling the Kite ORB + SMC bot

The bots run as scheduled Claude routines on weekdays: full runs of both bots (the
opening-range breakout and the SMC 5-step setup) every 30 minutes, SMC-only runs in
between so the SMC bot checks every 10 minutes, and a square-off run. Create them on the
claude.ai routines page, so that you can attach your **Kite** connector (a routine
without it cannot read data or request approvals). For each routine:

- **Repository:** `chandubandreddi-debug/Chandu`
- **Connector:** Kite
- **Notifications:** push on (each approval link arrives as a phone notification)
- **Prompt:** the text below, with the last line set as shown for that routine

| Routine | Schedule (IST, Monday to Friday) | Cron (`CRON_TZ=Asia/Kolkata`) | Last line of the prompt |
| --- | --- | --- | --- |
| Kite bots: entry and manage (:36) | 09:36, 10:36, 11:36, 12:36, 13:36, 14:36 | `36 9-14 * * 1-5` | `Pass: entry and manage.` |
| Kite bots: entry and manage (:06) | 10:06, 11:06, 12:06, 13:06, 14:06 | `6 10-14 * * 1-5` | `Pass: entry and manage.` |
| Kite SMC bot (:16, :26, :46) | 09:16 to 14:46, at :16, :26 and :46 | `16,26,46 9-14 * * 1-5` | `Pass: SMC only.` |
| Kite SMC bot (:56) | 09:56, 10:56, 11:56, 12:56, 13:56 | `56 9-13 * * 1-5` | `Pass: SMC only.` |
| Kite bots: square-off | 14:56 | `56 14 * * 1-5` | `Pass: square-off only. Run the manage step; skip the entry step.` |

The two full runs check both bots every 30 minutes (ORB entries stop at 14:00). With the
SMC runs, the SMC bot checks at :06, :16, :26, :36, :46 and :56: an entry is proposed
at most about 10 minutes after the index fills the gap, and it acts only on a fill
up to 12 minutes old (`smc_bot.max_signal_age_minutes`), so a setup that has already
run away is not chased. Its entries stop at 14:30 (`smc_bot.entry_end`); later runs
only manage. The :56 SMC routine stops at 13:56 so it never runs next to the 14:56
square-off.

If the routines page refuses a cron with several minutes (some accounts allow at
most one run an hour per routine), make one routine per minute instead:
`16 9-14 * * 1-5`, `26 9-14 * * 1-5` and `46 9-14 * * 1-5`, each with
`Pass: SMC only.` Without the SMC routines the SMC bot sees a fill only when a full
run happens within 12 minutes of it; raise `smc_bot.max_signal_age_minutes` to 35
if you keep the 30-minute schedule alone.

Approve only the newest approval link for a position. An older link from a previous
run may no longer match it. On weekends and
NSE holidays the bot reports that the market is closed and does nothing.

## Prompt

```text
Run one pass of the Kite ORB + SMC bot for the account holder, who asked for this automation and approves every order in Kite.

Repository: chandubandreddi-debug/Chandu. The bot lives in day-trader-skill/trader-kite/. If that folder is missing on the checked-out branch, run `git fetch origin claude/day-trader-skill-setup-7r68hg && git checkout FETCH_HEAD` and use that.

Follow day-trader-skill/trader-kite/SKILL.md exactly, using the Kite connector: check the session, gather the state, run both bots' `manage` first, then `signal` / `order` for each bot whose entries are still allowed. Hard rules:
- Only make the Kite order calls that orb_bot.py or smc_bot.py printed in this run, copied field for field. Never invent, resize or re-price an order.
- Every orders call uses approval_method "browser". Never open or approve the approval link, never enable future-order permission, never repeat an order call that returned approval_required.
- If anything is unexpected (an error, an expired Kite session, an instrument not found, a position the bot did not open), stop and report it. If the Kite connector's tools are not available in this session, stop and report that.
- Write state files to a scratch directory only. Do not commit, push or change any file in the repository.

End with the short report from SKILL.md: approval links first (one line of why, then the link), then what was done, then the reasons for no action. This task already runs on a schedule; do not create, change or offer scheduled tasks.
Pass: entry and manage.
```

## Pausing and stopping

- Pause the routines on the routines page, or
- set `"enabled": false` under `kite_bot` in `config_indian.json` (the bot then does nothing), or
- set `"mode": "paper"` to keep the reports but propose no orders.

Disabling the bot does not close an open position: square it off in Kite yourself.

## Daily Kite login

Kite sessions end every morning at 06:00 IST. If a run reports that the Kite
session has expired, sign in to the Kite connector again before 09:30.
