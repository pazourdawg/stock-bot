"""Stock bot v1: SPY trend follower. PAPER TRADING ONLY by default.

Run once a day, about 20 minutes before the market closes
(2:40 PM Central). Usage:
    python bot.py            # dry run: prints what it would do, places nothing
    python bot.py --trade    # places paper orders
"""
import argparse
import datetime as dt
import json
import logging
import os
import sys

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestTradeRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest

import strategy

SYMBOL = "SPY"
MAX_INVESTED_SHARE = 0.95  # keep at least 5% in cash
HERE = os.path.dirname(os.path.abspath(__file__))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(os.path.join(HERE, "bot.log")),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("bot")


def load_settings():
    """Keys come from settings.json on a PC, or from GitHub secrets online."""
    if os.environ.get("ALPACA_API_KEY"):
        s = {"api_key": os.environ["ALPACA_API_KEY"], "secret_key": os.environ["ALPACA_SECRET_KEY"]}
        return s
    path = os.path.join(HERE, "settings.json")
    if not os.path.exists(path):
        sys.exit("Missing settings.json. Copy settings.example.json and add your PAPER keys.")
    with open(path) as f:
        s = json.load(f)
    if s.get("live_trading_i_understand_the_risk") is True:
        sys.exit("Live trading is disabled in this version. Ask before enabling it.")
    return s


def daily_closes(data, days_needed):
    start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=int(days_needed * 1.6) + 10)
    bars = data.get_stock_bars(StockBarsRequest(
        symbol_or_symbols=SYMBOL, timeframe=TimeFrame.Day, start=start,
        feed=DataFeed.IEX,  # GUESS: IEX feed is free on every Alpaca account
    ))[SYMBOL]
    today = dt.datetime.now(dt.timezone.utc).date()
    return [b.close for b in bars if b.timestamp.date() < today]  # completed days only


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--trade", action="store_true", help="place paper orders (default: dry run)")
    args = p.parse_args()

    s = load_settings()
    trading = TradingClient(s["api_key"], s["secret_key"], paper=True)
    data = StockHistoricalDataClient(s["api_key"], s["secret_key"])

    clock = trading.get_clock()
    if not clock.is_open and args.trade:
        log.info("Market is closed. Nothing to do.")
        return

    closes = daily_closes(data, strategy.LOOKBACK_DAYS)
    average = strategy.moving_average(closes)
    price = data.get_stock_latest_trade(
        StockLatestTradeRequest(symbol_or_symbols=SYMBOL, feed=DataFeed.IEX))[SYMBOL].price

    account = trading.get_account()
    equity = float(account.equity)
    positions = {pos.symbol: pos for pos in trading.get_all_positions()}
    invested = SYMBOL in positions
    choice = strategy.decide(price, average, invested)

    log.info("SPY price %.2f, 200-day average %.2f (%+.1f%%). Holding SPY now: %s. Decision: %s",
             price, average, (price / average - 1) * 100, invested, choice)

    if trading.get_orders():
        log.warning("There are open orders already. Stopping to be safe.")
        return

    if choice == "hold_spy" and not invested:
        notional = round(min(float(account.cash), equity * MAX_INVESTED_SHARE), 2)
        action = ("BUY", MarketOrderRequest(symbol=SYMBOL, notional=notional,
                                            side=OrderSide.BUY, time_in_force=TimeInForce.DAY))
        log.info("Plan: buy $%.2f of SPY", notional)
    elif choice == "hold_cash" and invested:
        action = ("SELL", None)
        log.info("Plan: sell all %s shares of SPY", positions[SYMBOL].qty)
    else:
        log.info("Plan: no change.")
        return

    if not args.trade:
        log.info("Dry run: no order placed. Re-run with --trade to place it on the PAPER account.")
        return

    if action[0] == "BUY":
        order = trading.submit_order(action[1])
    else:
        order = trading.close_position(SYMBOL)
    log.info("Paper order sent: %s %s (id %s)", action[0], SYMBOL, order.id)


if __name__ == "__main__":
    main()
