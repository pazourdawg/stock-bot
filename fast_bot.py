"""Fast bot (experiment): short-term momentum, checked about every 15 minutes.
PRACTICE MONEY ONLY, in its own separate Alpaca paper account.

Each check:
  - Each buy comes with two standing orders at Alpaca: sell if the price falls
    1% (stop loss) or rises 2% (take profit). Alpaca watches the price every
    second, so these don't depend on GitHub running on time.
  - If it still owns a stock within 75 minutes of the close, it sells (GitHub often skips checks, so it leaves room).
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
CLOSE_OUT_MINUTES = 75  # GitHub often skips checks, so sell well before the close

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
    budget = min(cash, equity * MAX_SHARE)  # never borrow
    price = snaps[sym].latest_trade.price
    qty = int(budget // price)
    if qty < 1:
        log.info("Not enough cash to buy a whole share of %s.", sym)
        return
    trading.submit_order(MarketOrderRequest(
        symbol=sym, qty=qty, side=OrderSide.BUY, time_in_force=TimeInForce.DAY,
        order_class=OrderClass.BRACKET,
        take_profit=TakeProfitRequest(limit_price=round(price * (1 + TAKE_PROFIT), 2)),
        stop_loss=StopLossRequest(stop_price=round(price * (1 - STOP_LOSS), 2))))
    log.info("BUY %d shares of %s at about $%.2f ($%.2f): up %+.1f%% since this morning, the strongest "
             "on the list. Auto-sell set at $%.2f (-1%%) or $%.2f (+2%%)", qty, sym, price, qty * price,
             gain * 100, price * (1 - STOP_LOSS), price * (1 + TAKE_PROFIT))


if __name__ == "__main__":
    main()
