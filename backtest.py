"""Replay the rule over past SPY prices and compare it with just holding SPY.

Uses your Alpaca paper keys to download daily prices (from 2016, the earliest
Alpaca offers). Usage:  python backtest.py
"""
import datetime as dt
import json
import os

from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

import strategy

HERE = os.path.dirname(os.path.abspath(__file__))


def run(closes, cash_yield_per_year=0.0):
    """Return (strategy growth, buy-and-hold growth, max drawdowns, trade count)."""
    n = strategy.LOOKBACK_DAYS
    invested, value, peak, worst, trades = False, 1.0, 1.0, 0.0, 0
    hold, hpeak, hworst = 1.0, 1.0, 0.0
    for i in range(n, len(closes)):
        daily = closes[i] / closes[i - 1]
        value *= daily if invested else (1 + cash_yield_per_year) ** (1 / 252)
        hold *= daily
        peak, hpeak = max(peak, value), max(hpeak, hold)
        worst, hworst = min(worst, value / peak - 1), min(hworst, hold / hpeak - 1)
        avg = sum(closes[i - n + 1:i + 1]) / n
        new = strategy.decide(closes[i], avg, invested) == "hold_spy"
        trades += new != invested
        invested = new
    return value, hold, worst, hworst, trades


def main():
    with open(os.path.join(HERE, "settings.json")) as f:
        s = json.load(f)
    data = StockHistoricalDataClient(s["api_key"], s["secret_key"])
    bars = data.get_stock_bars(StockBarsRequest(
        symbol_or_symbols="SPY", timeframe=TimeFrame.Day,
        start=dt.datetime(2016, 1, 1), end=dt.datetime.now() - dt.timedelta(days=1),
        adjustment=Adjustment.ALL, feed=DataFeed.IEX))["SPY"]
    closes = [b.close for b in bars]
    v, h, w, hw, t = run(closes, cash_yield_per_year=0.02)  # GUESS: ~2%/yr average on cash
    years = (len(closes) - strategy.LOOKBACK_DAYS) / 252
    print(f"Period: {bars[strategy.LOOKBACK_DAYS].timestamp:%Y-%m-%d} to {bars[-1].timestamp:%Y-%m-%d} ({years:.1f} years)")
    print(f"Trend bot:    ${10000*v:,.0f} from $10,000, worst drop {w:.0%}, {t} trades")
    print(f"Just holding: ${10000*h:,.0f} from $10,000, worst drop {hw:.0%}")


if __name__ == "__main__":
    main()
