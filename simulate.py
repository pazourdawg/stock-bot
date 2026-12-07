"""Replay the bot day by day over a date range with $100,000 of pretend money,
and compare with simply buying SPY on the first day.

Usage:  python simulate.py 2026-10-01 [starting money, default 100000]
"""
import datetime as dt
import os
import sys

from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

import strategy
from bot import MAX_INVESTED_SHARE, load_settings



def main():
    start = dt.date.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else "2026-10-01")
    START_MONEY = float(sys.argv[2].replace(",", "").replace("$", "")) if len(sys.argv) > 2 else 100_000.0
    s = load_settings()
    data = StockHistoricalDataClient(s["api_key"], s["secret_key"])
    bars = data.get_stock_bars(StockBarsRequest(
        symbol_or_symbols="SPY", timeframe=TimeFrame.Day,
        start=dt.datetime.combine(start - dt.timedelta(days=420), dt.time()),
        adjustment=Adjustment.ALL, feed=DataFeed.IEX))["SPY"]
    days = [(b.timestamp.date(), b.close) for b in bars]
    closes = [c for _, c in days]
    first = next(i for i, (d, _) in enumerate(days) if d >= start)

    cash, shares, invested = START_MONEY, 0.0, False
    hold_shares = START_MONEY / days[first][1]
    lines = []
    for i in range(first, len(days)):
        d, price = days[i]
        avg = strategy.moving_average(closes[:i + 1])
        choice = strategy.decide(price, avg, invested)
        gap = (price / avg - 1) * 100
        if choice == "hold_spy" and not invested:
            spend = (cash + shares * price) * MAX_INVESTED_SHARE
            shares, cash, invested = spend / price, cash - spend, True
            lines.append(f"{d}: BUY {shares:.2f} shares at ${price:,.2f} (price {gap:+.1f}% vs usual level)")
        elif choice == "hold_cash" and invested:
            cash, shares, invested = cash + shares * price, 0.0, False
            lines.append(f"{d}: SELL all at ${price:,.2f} (price {gap:+.1f}% vs usual level)")
    d, price = days[-1]
    bot_value = cash + shares * price
    hold_value = hold_shares * price
    avg = strategy.moving_average(closes)
    out = [f"Simulation {days[first][0]} to {d}, starting with ${START_MONEY:,.0f}",
           f"SPY on {days[first][0]}: ${days[first][1]:,.2f}; on {d}: ${price:,.2f} "
           f"(usual level ${avg:,.2f}, {(price/avg-1)*100:+.1f}%)",
           "Trades:" if lines else "Trades: none"] + ["  " + l for l in lines] + [
           f"Bot ends with: ${bot_value:,.2f} ({'invested' if invested else 'in cash'})",
           f"Just holding SPY ends with: ${hold_value:,.2f}"]
    print("\n".join(out))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("```\n" + "\n".join(out) + "\n```\n")


if __name__ == "__main__":
    main()
