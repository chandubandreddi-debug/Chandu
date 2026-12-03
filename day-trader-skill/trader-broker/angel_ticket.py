#!/usr/bin/env python3
"""Angel One SmartAPI Broker Execution & Order Generator. Standard library only (+ smartapi).

Replaces US Alpaca broker connector with Angel One SmartAPI:
  - Supports NIFTY, BANK NIFTY, SENSEX Options and Equity intraday.
  - Automatically manages dynamic TOTP generation.
  - Generates official Angel One placeOrder JSON payloads:
      variety: "NORMAL"
      tradingsymbol: e.g. "NIFTY24OCT2424500CE"
      symboltoken: token from scrip master
      transactiontype: "BUY" or "SELL"
      exchange: "NFO" (for Options) / "NSE" (for Stocks)
      ordertype: "MARKET" or "LIMIT"
      producttype: "INTRADAY" (or "CARRYFORWARD")
      duration: "DAY"
      price: limit price on the ₹0.05 tick (buy rounded down, sell up) or "0" for market
      quantity: integer multiple of index lot size
"""

import argparse
import json
import os
import sys
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

def load_settings():
    settings_file = os.path.join(os.path.dirname(__file__), "..", "settings.json")
    if os.path.exists(settings_file):
        with open(settings_file, "r") as f:
            return json.load(f)
    return {}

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

INDEX_LOTS = {
    "NIFTY": 65,
    "BANKNIFTY": 30,
    "SENSEX": 20
}

def create_order_payload(symbol, token, side, lots, order_type="MARKET", price=0, product="INTRADAY", exchange="NFO",
                         tick=DEFAULT_TICK):
    """Builds Angel One compatible order structure"""
    clean_sym = symbol.upper()
    lot_size = 1
    # Longest name first, matched at the start, so BANKNIFTY is not read as NIFTY.
    for key, size in sorted(INDEX_LOTS.items(), key=lambda kv: -len(kv[0])):
        if clean_sym.startswith(key):
            lot_size = size
            break

    total_qty = lots * lot_size

    if order_type.upper() == "LIMIT":
        # Never pay more (buy) or accept less (sell) than the price asked for.
        price = round_to_tick(price, tick, "down" if side.upper() == "BUY" else "up")
        if price <= 0:
            raise ValueError("limit price must be at least one tick")

    payload = {
        "variety": "NORMAL",
        "tradingsymbol": symbol,
        "symboltoken": str(token),
        "transactiontype": side.upper(),
        "exchange": exchange,
        "ordertype": order_type.upper(),
        "producttype": product.upper(),
        "duration": "DAY",
        "price": f"{price:.2f}" if order_type.upper() == "LIMIT" else "0",
        "quantity": str(total_qty)
    }
    return payload

def main():
    parser = argparse.ArgumentParser(description="Angel One SmartAPI Ticket Generator")
    parser.add_argument("--symbol", default="NIFTY", help="Trading Symbol (e.g. NIFTY or NIFTY24OCT2424500CE)")
    parser.add_argument("--token", default="99926000", help="Scrip Master Symbol Token")
    parser.add_argument("--side", choices=["BUY", "SELL"], default="BUY", help="Order Side")
    parser.add_argument("--lots", type=int, default=1, help="Number of lots")
    parser.add_argument("--limit-price", type=float, default=0, help="Limit price (0 for MARKET)")
    parser.add_argument("--product", default="INTRADAY", choices=["INTRADAY", "CARRYFORWARD"])
    parser.add_argument("--exchange", default="NFO", choices=["NFO", "NSE", "BSE", "BFO"])
    parser.add_argument("--tick", type=float, default=DEFAULT_TICK, help="Price tick in ₹ (default 0.05)")
    args = parser.parse_args()

    order_type = "LIMIT" if args.limit_price > 0 else "MARKET"
    try:
        payload = create_order_payload(
            symbol=args.symbol,
            token=args.token,
            side=args.side,
            lots=args.lots,
            order_type=order_type,
            price=args.limit_price,
            product=args.product,
            exchange=args.exchange,
            tick=args.tick
        )
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)

    print("=" * 60)
    print("📋 ANGEL ONE SMARTAPI ORDER TICKET")
    print("=" * 60)
    print(f"Action:       {payload['transactiontype']} {payload['quantity']} Qty ({args.lots} lot(s)) of {payload['tradingsymbol']}")
    print(f"Exchange:     {payload['exchange']}")
    print(f"Order Type:   {payload['ordertype']} {f'@ ₹{payload["price"]}' if args.limit_price > 0 else ''}")
    print(f"Product:      {payload['producttype']}")
    print("\n[Payload JSON for SmartAPI placeOrder]:")
    print(json.dumps(payload, indent=2))

if __name__ == "__main__":
    main()
