"""Fast bot (experiment): short-term momentum, checked every 30 minutes.
PRACTICE MONEY ONLY, in its own separate Alpaca paper account.

Each check:
  - If it owns a stock: sell if it fell 1% from the buy price (stop loss),
    rose 2% (take profit), or the market closes within 35 minutes.
    It never holds anything overnight.
  - If it owns nothing: buy the watchlist stock that has gained the most since
    this morning's open, if that gain is at least 0.5%.
No borrowing, no short selling, one stock at a time.
GUESSES (not tuned): the watchlist, the 1% / 2% / 0.5% numbers, 30 minutes.
"""
import datetime as dt
import logging
import os
import sys

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockSnapshotRequest
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest

WATCHLIST = ["SPY", "QQQ", "IWM", "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "TSLA", "AMD"]
STOP_LOSS = 0.01
TAKE_PROFIT = 0.02
MIN_GAIN = 0.005
MAX_SHARE = 0.90
CLOSE_OUT_MINUTES = 35

HERE = os.path.dirname(os.path.abspath(__file__))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler(os.path.join(HERE, "fast_bot.log")),
                              logging.StreamHandler(sys.stdout)])
log = logging.getLogger("fast")


def pick(snapshots):
    """Return (symbol, gain since open) of the strongest riser, or None."""
    best = None
    for sym, snap in snapshots.items():
        if not snap or not snap.daily_bar or not snap.latest_trade:
            continue
        gain = snap.latest_trade.price / snap.daily_bar.open - 1
        if best is None or gain > best[1]:
            best = (sym, gain)
    return best if best and best[1] >= MIN_GAIN else None


def should_sell(price, entry, minutes_to_close):
    change = price / entry - 1
    if change <= -STOP_LOSS:
        return f"stop loss ({change:+.1%})"
    if change >= TAKE_PROFIT:
        return f"take profit ({change:+.1%})"
    if minutes_to_close <= CLOSE_OUT_MINUTES:
        return "market closes soon, no overnight holding"
    return None


def main():
    key, secret = os.environ.get("FAST_ALPACA_API_KEY"), os.environ.get("FAST_ALPACA_SECRET_KEY")
    if not key or not secret:
        log.info("Fast bot keys not set up yet (FAST_ALPACA_API_KEY / FAST_ALPACA_SECRET_KEY). Skipping.")
        return
    trading = TradingClient(key, secret, paper=True)  # paper only, always
    data = StockHistoricalDataClient(key, secret)

    clock = trading.get_clock()
    if not clock.is_open:
        log.info("Market is closed. Nothing to do.")
        return
    minutes_to_close = (clock.next_close - clock.timestamp).total_seconds() / 60

    if trading.get_orders():
        log.warning("Open orders exist. Stopping to be safe.")
        return

    account = trading.get_account()
    equity, cash = float(account.equity), float(account.cash)
    positions = trading.get_all_positions()
    log.info("Check: account $%.2f, cash $%.2f, %d min to close", equity, cash, minutes_to_close)

    if positions:
        p = positions[0]
        price, entry = float(p.current_price), float(p.avg_entry_price)
        reason = should_sell(price, entry, minutes_to_close)
        if reason:
            trading.close_position(p.symbol)
            log.info("SELL %s at about $%.2f (bought $%.2f): %s", p.symbol, price, entry, reason)
        else:
            log.info("HOLD %s: $%.2f vs bought $%.2f (%+.1f%%)", p.symbol, price, entry,
                     (price / entry - 1) * 100)
        return

    if minutes_to_close <= CLOSE_OUT_MINUTES + 10:
        log.info("Too close to the market close to start a new trade.")
        return
    snaps = data.get_stock_snapshot(StockSnapshotRequest(symbol_or_symbols=WATCHLIST, feed=DataFeed.IEX))
    choice = pick(snaps)
    if not choice:
        log.info("No stock is up at least %.1f%% today. Waiting.", MIN_GAIN * 100)
        return
    sym, gain = choice
    notional = round(min(cash, equity * MAX_SHARE), 2)  # never borrow
    if notional < 1:
        log.info("Not enough cash to buy.")
        return
    trading.submit_order(MarketOrderRequest(symbol=sym, notional=notional, side=OrderSide.BUY,
                                            time_in_force=TimeInForce.DAY))
    log.info("BUY $%.2f of %s: up %+.1f%% since this morning, the strongest on the list",
             notional, sym, gain * 100)


if __name__ == "__main__":
    main()
