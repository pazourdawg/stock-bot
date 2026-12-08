"""Fast bot (experiment): short-term momentum, checked about every 10 minutes.
PRACTICE MONEY ONLY, in its own separate Alpaca paper account.

Each check:
  - At each check, if it owns a stock: sell if it fell 1% from the buy price
    (stop loss) or rose 2% (take profit). It buys parts of shares, so even a
    $1,000 account can use its whole budget.
  - If it still owns a stock within 20 minutes of the close, it sells. Nothing is held overnight.
    It never holds anything overnight.
  - If it owns nothing: buy the watchlist stock that has gained the most since
    this morning's open, if that gain is at least 0.5%.
No borrowing, no short selling, one stock at a time.
GUESSES (not tuned): the watchlist, the 1% / 2% / 0.5% numbers, the timing.
"""
import datetime as dt
import logging
import os
import sys

from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockSnapshotRequest
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderClass, OrderSide, QueryOrderStatus, TimeInForce
from alpaca.trading.requests import (GetOrdersRequest, MarketOrderRequest, StopLossRequest,
                                     TakeProfitRequest)

WATCHLIST = ["SPY", "QQQ", "IWM", "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "TSLA", "AMD"]
STOP_LOSS = 0.01
TAKE_PROFIT = 0.02
MIN_GAIN = 0.005
MAX_SHARE = 0.90
CLOSE_OUT_MINUTES = 20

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


def report_auto_sells(trading, now):
    """Log sells Alpaca made on its own (stop loss / take profit legs) that aren't logged yet."""
    path = os.path.join(HERE, "fast_bot.log")
    logged = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    since = now - dt.timedelta(days=4)
    for o in trading.get_orders(GetOrdersRequest(status=QueryOrderStatus.CLOSED, after=since, nested=True)):
        for leg in o.legs or []:
            tag = f"order {str(leg.id)[:8]}"
            if not leg.filled_at or tag in logged:
                continue
            kind = "take profit (+2%)" if "limit" in str(leg.order_type).lower() else "stop loss (-1%)"
            log.info("SELL %s at $%.2f, done automatically by Alpaca: %s (%s)", leg.symbol,
                     float(leg.filled_avg_price), kind, tag)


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

    report_auto_sells(trading, clock.timestamp)
    positions = trading.get_all_positions()
    open_orders = trading.get_orders()
    if open_orders and not positions:
        log.warning("Open orders but nothing owned. Cancelling them to be safe.")
        trading.cancel_orders()
        return

    account = trading.get_account()
    equity, cash = float(account.equity), float(account.cash)
    log.info("Check: account $%.2f, cash $%.2f, %d min to close", equity, cash, minutes_to_close)

    if positions:
        p = positions[0]
        price, entry = float(p.current_price), float(p.avg_entry_price)
        reason = should_sell(price, entry, minutes_to_close)
        if reason:
            if open_orders:
                trading.cancel_orders()  # remove the standing stop/target orders first
                import time
                time.sleep(2)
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
    budget = round(min(cash, equity * MAX_SHARE), 2)  # never borrow
    if budget < 1:
        log.info("Not enough cash to buy.")
        return
    trading.submit_order(MarketOrderRequest(symbol=sym, notional=budget, side=OrderSide.BUY,
                                            time_in_force=TimeInForce.DAY))
    log.info("BUY $%.2f of %s (part shares are fine): up %+.1f%% since this morning, the strongest "
             "on the list. It will sell at -1%% or +2%%, or before the close", budget, sym, gain * 100)


if __name__ == "__main__":
    main()
