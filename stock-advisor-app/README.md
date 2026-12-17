# StockSense NSE — stock analysis app (Android & iOS)

Type any NSE stock and get, in one screen:

- **Overall verdict** — STRONG BUY / BUY / HOLD / SELL / STRONG SELL with a confidence %
- **Four strategies**, each with entry, stop loss, targets, risk:reward, holding period, rules and the reasons behind it
  - 🏦 **Long term** (1–3 yrs): buy / accumulate / hold / avoid, tranche entry levels
  - 📈 **Short term / swing** (1–4 weeks): ATR-based stops, support/resistance targets, position size
  - ⚡ **Intraday**: CPR, floor pivots, VWAP and 15-min opening-range triggers for long and short
  - 🤖 **StockSense strategy**: regime-adaptive (trend-pullback in trends, mean-reversion in ranges)
- **Predictions** for next day, 1 week, 1 month, 3 months and 1 year — expected price, likely range, chance of rise
- **Why** — every factor that pushed the decision up or down, plus a score card and risk list
- **Key values** — price, day/52-week range, P/E vs sector P/E, market cap, volume vs average, delivery %, VWAP, returns, volatility, beta, drawdown
- **News** — worldwide headlines (India + global editions) with sentiment, and NSE corporate filings
- Live auto-refresh, watchlist, search, share, dark/light mode, position sizing from your capital and risk %

## Data (no Kite / no broker login)

| What | Source |
|------|--------|
| Live quote, P/E, sector P/E, delivery %, circuit limits, VWAP | `nseindia.com/api/quote-equity` |
| Intraday chart | `nseindia.com/api/chart-databyindex` |
| 15 months daily history | `nseindia.com/api/historical/cm/equity` (newer `historicalOR` endpoint as backup) |
| NIFTY 50 history (beta, relative strength) | `nseindia.com/api/historical/indicesHistory` |
| Corporate announcements | `nseindia.com/api/corporate-announcements` |
| Indices & market status | `nseindia.com/api/allIndices`, `/api/marketStatus` |
| News | Google News RSS (aggregates Reuters, ET, Mint, Moneycontrol, BS, CNBC, …) |

The phone talks to NSE directly. NSE needs session cookies, so the app loads the NSE home page first
(see `src/api/nse.ts`). If NSE refuses the connection (its firewall sometimes blocks networks), the app
falls back to a backup feed of the same NSE prices and **labels it as "Backup feed"** in the UI.

## How the decision is made (`src/analysis/engine.ts`)

| Factor | Weight | Inputs |
|--------|-------:|--------|
| Trend | 30% | 20/50/200 SMA, 60-day log-regression slope × R², ADX/DMI |
| Momentum | 25% | RSI, MACD crossover, Stochastic, 1-month return, 3-month relative strength vs NIFTY |
| News sentiment | 20% | Recency-weighted (3-day half-life) finance-lexicon score of headlines + NSE filings |
| Valuation | 15% | P/E vs sector P/E, distance from 52-week high/low, loss-making flag |
| Volume | 10% | OBV slope, MFI, volume surge vs 20-day average, delivery % |

Predictions blend a short-term drift (20-day trend + momentum, fading after ~10 sessions) with a long-term
drift (shrunk 1-year trend + 11%/yr Indian market prior + score tilt). Ranges are ±1σ of the stock's
own volatility (≈68% probability).

## Project layout

```
src/app/            screens (Expo Router): home, stock/[symbol], settings
src/api/            nse.ts (NSE client), news.ts, fallback.ts, stock.ts (loads everything + runs engine)
src/analysis/       indicators.ts, sentiment.ts, engine.ts, types.ts
src/components/     chart, strategy/prediction cards, UI kit
scripts/            engine-check.ts (runs the engine on real prices), make-icons.py
store/              store listing text and privacy policy
```

## Run it on your phone

```bash
cd stock-advisor-app
npm install
npx expo start          # scan the QR code with the Expo Go app (Android/iOS)
```

Checks: `npx tsc --noEmit`, `npx expo lint`, `npx expo-doctor`, `npm run test:engine -- RELIANCE INFY`.

## Publish to Play Store and App Store

You need: an [Expo account](https://expo.dev) (free), a **Google Play Console** account ($25 once) and an
**Apple Developer Program** membership ($99/yr). No Mac or Android Studio is needed — EAS builds in the cloud.

```bash
npm i -g eas-cli
eas login
eas init                                     # links the project to your Expo account

# Android test APK you can install directly
eas build -p android --profile preview

# Store builds
eas build -p android --profile production    # .aab for Play Store
eas build -p ios --profile production        # .ipa for App Store
eas submit -p android                        # upload to Play Console
eas submit -p ios                            # upload to App Store Connect / TestFlight
```

Before submitting, change `ios.bundleIdentifier` and `android.package` in `app.json`
(currently `com.chandu.stocksense`) if you want a different ID — it can't be changed after the first release.
Store text, screenshot plan and privacy policy are in [`store/`](store/).

## ⚠️ Read before you publish

1. **SEBI rules.** Publishing buy/sell calls, targets and stop losses to the public can count as
   "research analyst" or "investment adviser" activity under SEBI regulations. The app shows a disclaimer
   on first launch and on every screen, but a disclaimer is not a licence. Talk to a SEBI-registered RA or a
   lawyer before a public launch, or position the app strictly as an educational/technical-analysis tool.
2. **NSE data terms.** `nseindia.com` website data is meant for personal viewing. For a commercial app with
   many users, NSE expects a data licence (NSE Data & Analytics, or an authorised vendor such as TrueData or
   Global Datafeeds). All data access is in `src/api/` so you can swap in a licensed feed without touching the
   screens or the engine. NSE can also block or change these endpoints at any time.
3. **Store review.** Google Play and Apple review finance apps closely. Keep the disclaimer, the privacy
   policy URL and the "educational" positioning in your listing.
