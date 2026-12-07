#!/usr/bin/env python3
"""Indian Market Exit & Trade Plan Generator for trader-exit. Standard library only.

Plans stop-loss, take-profit, and intraday flat-by time for Indian trades, long or short:
  - Default Stop: Opening Range Midpoint, or 0.5% from the entry when no range is given.
    A long's stop sits below the entry; a short's above it.
  - Default Target: 1.5R (Reward-to-Risk), in the trade's direction.
  - Square-off time: 15:15 IST (Enforced before market close at 15:30 IST).
A stop on the wrong side of the entry is refused, not silently accepted.
Prices are rounded to the exchange tick (default ₹0.05): the stop away from the
entry, so it stays beyond its level, and the target toward the entry.
"""

import argparse
import sys
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DEFAULT_STOP_PCT = 0.5
DEFAULT_TICK = 0.05  # NSE/BSE F&O tick size (₹)


def round_to_tick(price, tick=DEFAULT_TICK, direction="nearest"):
    """Round a price to the exchange tick: direction is "down", "up" or "nearest".

    Uses Decimal so that, for example, 26040.15 stays 26040.15 instead of
    drifting to 26040.149999.
    """
    if tick <= 0:
        raise ValueError("tick must be above zero")
    steps = Decimal(str(price)) / Decimal(str(tick))
    mode = {"down": ROUND_FLOOR, "up": ROUND_CEILING, "nearest": ROUND_HALF_UP}[direction]
    return float(steps.to_integral_value(rounding=mode) * Decimal(str(tick)))


def plan_exit(symbol, entry, or_high=None, or_low=None, risk_reward=1.5, side="long", tick=DEFAULT_TICK):
    side = side.lower()
    if side not in ("long", "short"):
        raise ValueError(f"side must be long or short, got {side!r}")
    if entry <= 0:
        raise ValueError("entry must be above zero")
    if risk_reward <= 0:
        raise ValueError("reward-to-risk must be above zero")
    is_long = side == "long"
    away = "down" if is_long else "up"     # stop: beyond its level
    toward = "up" if not is_long else "down"  # target: no further than planned

    if or_high is not None and or_low is not None:
        if or_high < or_low:
            raise ValueError(f"opening range high {or_high} is below its low {or_low}")
        stop = round_to_tick((or_high + or_low) / 2.0, tick, away)
        if is_long and stop >= entry:
            raise ValueError(f"long stop {stop:.2f} (range midpoint) is not below the entry {entry:.2f}")
        if not is_long and stop <= entry:
            raise ValueError(f"short stop {stop:.2f} (range midpoint) is not above the entry {entry:.2f}")
    elif or_high is not None or or_low is not None:
        raise ValueError("give both the opening range high and low, or neither")
    else:
        # Default 0.5% stop if range not specified
        factor = 1 - DEFAULT_STOP_PCT / 100 if is_long else 1 + DEFAULT_STOP_PCT / 100
        stop = round_to_tick(entry * factor, tick, away)

    risk_per_share = round(abs(entry - stop), 2)
    reward = risk_per_share * risk_reward
    target = round_to_tick(entry + reward if is_long else entry - reward, tick, toward)
    if target <= 0:
        raise ValueError(f"short target {target:.2f} is at or below zero")

    plan = {
        "symbol": symbol,
        "side": side,
        "entry": entry,
        "stop_loss": stop,
        "target": target,
        "risk_per_share": risk_per_share,
        "reward_per_share": round(abs(target - entry), 2),
        "reward_to_risk": f"{risk_reward}:1",
        "tick": tick,
        "flat_by_time": "15:15 IST",
        "market_close": "15:30 IST"
    }
    return plan

def main():
    parser = argparse.ArgumentParser(description="Indian Market Exit & Target Planner")
    parser.add_argument("--symbol", default="NIFTY", help="Symbol")
    parser.add_argument("--entry", type=float, required=True, help="Entry price (₹)")
    parser.add_argument("--side", choices=["long", "short"], default="long", help="Trade direction (default long)")
    parser.add_argument("--or-high", type=float, help="Opening range high (₹)")
    parser.add_argument("--or-low", type=float, help="Opening range low (₹)")
    parser.add_argument("--rr", type=float, default=1.5, help="Reward-to-risk ratio (default 1.5)")
    parser.add_argument("--tick", type=float, default=DEFAULT_TICK, help="Price tick in ₹ (default 0.05)")
    args = parser.parse_args()

    try:
        plan = plan_exit(args.symbol, args.entry, args.or_high, args.or_low, args.rr, side=args.side, tick=args.tick)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)

    print("=" * 60)
    print("🎯 INDIAN MARKET TRADE EXIT & BRACKET PLAN")
    print("=" * 60)
    print(f"Symbol:           {plan['symbol']} ({plan['side']})")
    print(f"Entry Price:      ₹{plan['entry']:,.2f}")
    print(f"Stop Loss:        ₹{plan['stop_loss']:,.2f} (Risk: ₹{plan['risk_per_share']:,.2f})")
    print(f"Take Profit:      ₹{plan['target']:,.2f} (Reward: ₹{plan['reward_per_share']:,.2f})")
    print(f"Reward : Risk:    {plan['reward_to_risk']}")
    print(f"Intraday Flat By: {plan['flat_by_time']} (Market close: {plan['market_close']})")

if __name__ == "__main__":
    main()
