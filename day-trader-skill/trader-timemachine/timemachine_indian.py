#!/usr/bin/env python3
"""Indian Market Time Machine (Monte Carlo 5-Minute Replay). Standard library only.

Adapted for Indian Market trading hours:
  - Session runs from 09:15 to 15:30 IST (375 minutes = 75 five-minute bars per day)
  - Intraday square-off at 15:15 IST (the start of bar 72)
Replays the rest of the session after the entry, from the entry time to the 15:15
square-off, as a random walk of 5-minute returns. Each replay ends at the target,
the stop, or the square-off, whichever comes first.
"""

import argparse
import datetime
import json
import math
import random
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Indian market has 75 five-minute bars per normal trading session (09:15 to 15:30)
SESSION_BARS = 75
SQUARE_OFF_BAR = 72  # 15:15 IST
SESSION_OPEN = datetime.time(9, 15)
SQUARE_OFF = datetime.time(15, 15)
DEFAULT_ENTRY_TIME = "09:30"  # first bar after the 15-minute opening range


def bars_until_square_off(entry_time=DEFAULT_ENTRY_TIME):
    """Number of whole 5-minute bars from the entry until the 15:15 IST square-off.

    An entry during a bar counts from the next bar, since the bar in progress
    has already partly happened. Raises ValueError outside 09:15 to 15:15.
    """
    if isinstance(entry_time, str):
        try:
            entry_time = datetime.datetime.strptime(entry_time, "%H:%M").time()
        except ValueError:
            raise ValueError(f"entry time must be HH:MM, got {entry_time!r}")
    if not (SESSION_OPEN <= entry_time < SQUARE_OFF):
        raise ValueError(f"entry time {entry_time.strftime('%H:%M')} is outside 09:15 to 15:15 IST")
    minutes_in = (entry_time.hour * 60 + entry_time.minute) - (SESSION_OPEN.hour * 60 + SESSION_OPEN.minute)
    first_bar = math.ceil(minutes_in / 5)
    return SQUARE_OFF_BAR - first_bar


def simulate_trade(entry_price, stop_price, target_price, volatility_pct=0.003, iterations=5000,
                   entry_time=DEFAULT_ENTRY_TIME, seed=None):
    """
    Runs Monte Carlo simulation for Indian intraday setups.

    A long has its target above the entry and its stop below; a short the reverse.
    """
    is_long = target_price > entry_price
    if target_price == entry_price:
        raise ValueError("target must differ from the entry")
    if is_long and not stop_price < entry_price:
        raise ValueError("long trade: the stop must be below the entry")
    if not is_long and not stop_price > entry_price:
        raise ValueError("short trade: the stop must be above the entry")
    if iterations < 1:
        raise ValueError("iterations must be at least 1")

    bars = bars_until_square_off(entry_time)
    rng = random.Random(seed) if seed is not None else random

    hits_target = 0
    hits_stop = 0
    closed_at_square_off = 0

    target_dist = abs(target_price - entry_price)
    stop_dist = abs(entry_price - stop_price)

    for _ in range(iterations):
        price = entry_price
        resolved = False

        for _bar in range(bars):
            # 5-minute bar random walk based on typical Indian index volatility
            ret = rng.gauss(0, volatility_pct)
            price = price * (1 + ret)

            if is_long:
                if price >= target_price:
                    hits_target += 1
                    resolved = True
                    break
                elif price <= stop_price:
                    hits_stop += 1
                    resolved = True
                    break
            else:
                if price <= target_price:
                    hits_target += 1
                    resolved = True
                    break
                elif price >= stop_price:
                    hits_stop += 1
                    resolved = True
                    break

        if not resolved:
            closed_at_square_off += 1

    return {
        "iterations": iterations,
        "side": "long" if is_long else "short",
        "entry_time": entry_time if isinstance(entry_time, str) else entry_time.strftime("%H:%M"),
        "bars_to_square_off": bars,
        "session_bars": SESSION_BARS,
        "target_rate_pct": round((hits_target / iterations) * 100, 2),
        "stop_rate_pct": round((hits_stop / iterations) * 100, 2),
        "market_close_pct": round((closed_at_square_off / iterations) * 100, 2),
        "reward_to_risk": round(target_dist / stop_dist, 2)
    }

def main():
    parser = argparse.ArgumentParser(description="Indian Market Intraday Time Machine")
    parser.add_argument("--entry", type=float, required=True, help="Entry price (₹)")
    parser.add_argument("--stop", type=float, required=True, help="Stop loss price (₹)")
    parser.add_argument("--target", type=float, required=True, help="Target price (₹)")
    parser.add_argument("--entry-time", default=DEFAULT_ENTRY_TIME,
                        help="Entry time in IST, HH:MM (default 09:30, after the opening range)")
    parser.add_argument("--runs", type=int, default=5000, help="Number of Monte Carlo replays")
    parser.add_argument("--seed", type=int, help="Random seed, to repeat a run exactly")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    args = parser.parse_args()

    try:
        res = simulate_trade(args.entry, args.stop, args.target, iterations=args.runs,
                             entry_time=args.entry_time, seed=args.seed)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)

    if args.json:
        print(json.dumps(res, indent=2))
        return

    print("=" * 60)
    print("⏳ INDIAN INTRADAY TIME MACHINE REPLAY")
    print("=" * 60)
    print(f"{res['side'].title()} | Entry: ₹{args.entry} | Stop: ₹{args.stop} | Target: ₹{args.target}")
    print(f"Entry at {res['entry_time']} IST: {res['bars_to_square_off']} five-minute bars to the 15:15 square-off")
    print(f"Reward : Risk ratio: {res['reward_to_risk']}:1")
    print(f"\nSimulated Results over {args.runs:,} intraday runs:")
    print(f"  🎯 Target Hit:        {res['target_rate_pct']}%")
    print(f"  🛑 Stop Hit:          {res['stop_rate_pct']}%")
    print(f"  ⏰ Flat by 15:15 IST: {res['market_close_pct']}%")

if __name__ == "__main__":
    main()
