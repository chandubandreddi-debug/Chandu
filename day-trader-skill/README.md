# 🇮🇳 Indian Market Day Trader Skill

An open-source, AI-powered day trading and index options suite built for the **Indian Stock Market (NSE & BSE)**. 

Supports **NIFTY 50**, **BANK NIFTY**, and **SENSEX** options and equities, integrated directly with **Angel One SmartAPI**.

Works out-of-the-box with **Google Antigravity AI** (no paid subscription needed) and **Claude Code** (via skill standards).

---

## ✨ Features

- **Voice & Chat Native**: Look up spot prices, ATM strikes, and Call/Put option premiums in plain English.
- **Automated 2FA (TOTP)**: No more waiting for SMS OTPs — generates rolling TOTP codes automatically using `pyotp`.
- **Chart Breakout Scanner**: Identifies 20-day high breakouts, 20-DMA reclaims, and Opening Range Breakouts (ORB) on 5-minute candles.
- **Index Options Lot Sizer**: Sizes orders strictly by exchange lot rules:
  - **NIFTY 50**: 65 qty / lot
  - **BANK NIFTY**: 30 qty / lot
  - **SENSEX**: 20 qty / lot (BSE raises this to 25 for contracts expiring January 2027 onward)
  - Exchanges revise lot sizes about every six months, so check NSE/BSE before trading and update `config_indian.json`.
- **Time Machine (Monte Carlo)**: Replays 5,000+ intraday simulations calibrated for the **75-bar** Indian market session (09:15 to 15:30 IST).
- **Mandatory Risk Gatekeeper**: Enforces max daily loss, trade loss caps, and a hard square-off cutoff at **15:15 IST**.
- **Real-Time News**: Scrapes live financial headlines and F&O reports directly from **Moneycontrol** and **The Economic Times**.
- **FII / DII Flow Tracker**: Monitors institutional capital flows in cash and derivatives.
- **SmartAPI Order Ticket Generator**: Builds valid Angel One `placeOrder` JSON tickets ready for execution.

---

## 🕒 Market Specifications

| Parameter | Indian Market Rule |
| :--- | :--- |
| **Timezone** | `Asia/Kolkata` (IST, UTC+5:30) |
| **Trading Hours** | `09:15 AM` to `03:30 PM IST` |
| **Intraday Square-Off** | `15:15 IST` (enforced across all exit tools) |
| **Bars per Session** | **75 bars** (5-minute intervals) |
| **Currency** | Indian Rupee (`₹` / INR) |

---

## 🚀 Quick Setup Guide

### 1. Clone the Repository
```bash
git clone https://github.com/your-username/day-trader-skill.git
cd day-trader-skill
```

### 2. Install Dependencies
Requires Python 3.10+ (Standard library + SmartAPI packages):
```bash
pip install smartapi-python pyotp requests pandas logzero websocket-client
```

### 3. Add Your Angel One Credentials
Copy `settings.example.json` to `settings.json`:
```bash
cp settings.example.json settings.json
```
Edit `settings.json`:
```json
{
  "api_key": "YOUR_SMARTAPI_KEY",
  "client_id": "YOUR_CLIENT_ID",
  "pin": "YOUR_4_DIGIT_MPIN",
  "totp_secret": "YOUR_BASE32_TOTP_SECRET"
}
```
*(Your `settings.json` is automatically ignored by `.gitignore` so your private keys are never exposed on GitHub).*

---

## 🧪 Testing Your Connection

Verify your Angel One connection and live quotes with one command:
```bash
python test_angel_one.py
```
Expected output:
```text
Connecting to Angel One SmartAPI with Client ID: ...
Generated dynamic TOTP: 123456
✅ Login Successful!

--- Live Index Quotes ---
📈 NIFTY 50 (NSE):   ₹22,600.00
📈 BANK NIFTY (NSE): ₹54,287.35
📈 SENSEX (BSE):     ₹73,123.83
```

---

## 🛠️ Tool Suite & CLI Commands

You can run any tool individually from your terminal or ask your AI assistant:

### 1. Market Clock & Status
```bash
python trader-alerts/alerts_indian.py clock
```
*Displays whether NSE/BSE is open, current IST time, and countdown to next session.*

### 2. Chart Breakout Scanner
```bash
python trader-scanner/scan_indian.py
```
*Scans Nifty, Bank Nifty, and top F&O heavyweights for daily breakout setups.*

### 3. Option Lot & Risk Sizer
```bash
python trader-budget/size_indian.py --symbol NIFTY --entry 125 --stop 95 --budget 50000 --max-loss 2000
```
*Calculates exact lot size rounded down to exchange multiples.*

### 4. Live Financial News
```bash
python trader-news/news_indian.py --keywords nifty "bank nifty"
```
*Fetches top headlines from Moneycontrol and The Economic Times.*

### 5. Time Machine Replay
```bash
python trader-timemachine/timemachine_indian.py --entry 22600 --stop 22520 --target 22760 --entry-time 09:30 --runs 5000
```
*Simulates 5,000 outcomes over the five-minute bars left between the entry time and the 15:15 IST square-off. A target below the entry is simulated as a short. Add `--seed` to repeat a run exactly.*

### 5b. Exit Planner
```bash
python trader-exit/exit_indian.py --entry 26100 --or-high 26080 --or-low 26000 --rr 2 --side long
```
*Sets the stop at the opening-range midpoint (or 0.5% away) and the target at the chosen reward:risk, for long or short trades. A stop on the wrong side of the entry is refused.*

### 6. Risk Check & Gatekeeper
```bash
python trader-risk/check_indian.py --symbol NIFTY --qty 65 --entry 125 --stop 95
```
*Validates that the trade complies with daily loss limits and market trading hours.*

### 7. Angel One Order Ticket
```bash
python trader-broker/angel_ticket.py --symbol NIFTY24OCT2424500CE --token 99926000 --side BUY --lots 2
```
*Generates the JSON payload for SmartAPI order execution.*

---

## 🔁 Automated ORB Trading on Kite (you approve every order)

`trader-kite/` runs the opening-range breakout on NIFTY weekly options through Zerodha's Kite connector:

- **Entry:** after the first 5-minute close outside the 09:15-09:30 range, buy the ATM call (upside) or put (downside), as an IOC limit order sized to `max_loss_per_trade_inr`.
- **Exits:** an SL stop once filled; exit at the target, on a close back through the middle of the range, or at the 14:55 square-off.
- **Approval:** nothing is placed without your approval in Kite. Each order comes as an approval link.

How it runs:
- `trader-kite/orb_bot.py` decides (offline, tested); `trader-kite/SKILL.md` is the playbook a scheduled Claude run follows to fetch Kite data and request approval.
- `trader-kite/smc_bot.py` runs the SMC 5-step strategy (the rules of `pine/smc_5step_strategy.pine`) in the same runs: once the index trades back into the fair value gap it buys the ATM call or put, and it exits on the premium stop or target, on the setup's own index stop or target, or at the square-off. Its settings are under `smc_bot` in `config_indian.json`; `python3 trader-kite/smc_bot.py scan` lists the setups it found, step by step.
- Settings live under `kite_bot` in `config_indian.json`. Set `"mode": "paper"` to see what it would do without proposing orders, or `"enabled": false` to stop it.
- Kite Connect API orders need a registered static IP (from 1 April 2026), which is why orders go through the Kite connector rather than a GitHub Actions script.

## 📈 TradingView Pine Script

`pine/orb_strategy.pine` is the same strategy as a TradingView strategy for a 5-minute chart of NIFTY 50, NIFTY BANK or SENSEX. Open the Pine Editor, paste the file, then "Add to chart" to backtest. The backtest trades the index itself, so its profit is not option profit.

`pine/smc_5step_strategy.pine` is a Smart Money Concepts strategy in five steps: a higher-timeframe point of interest (an unfilled 1-hour fair value gap or the previous day's high / low), a liquidity sweep of the last swing, a displacement candle that breaks structure, the fair value gap it leaves, and a limit entry at that gap with the stop beyond the sweep and a 2R target. Use it on a 5-minute chart the same way.

## 🤖 Using with AI Assistants

### With Google Antigravity AI (Free / Default)
1. Open this repository in Google Antigravity.
2. The skills are automatically discovered under `trader-*`.
3. Simply talk to the assistant:
   - *"Scan today's Indian market breakouts"*
   - *"Size an ATM Call on Bank Nifty with ₹2,000 risk"*
   - *"What's the latest Nifty news?"*

### With Claude Code
Install the skills folder into your `.claude/skills/` directory:
```bash
mkdir -p ~/.claude/skills
cp -r trader-* ~/.claude/skills/
```
In Claude Code, you can trigger them via slash commands:
`/trader-scanner`, `/trader-news`, `/trader-budget`, `/trader-risk`, `/trader-broker`.

---

## 🔒 Security & Privacy Notice

- **Safety First**: This project never places real orders automatically without explicit user confirmation.
- **Credentials Protection**: Never commit your `settings.json`, API keys, or TOTP secrets to any public repository.
- **Paper Trading**: Test all strategies and sizing algorithms using paper trading before putting real capital at risk.

---

## 📄 License

This project is licensed under the **MIT License** — you are free to modify, distribute, and use it in commercial or personal projects. See [LICENSE](LICENSE) for details.
