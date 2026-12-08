"""Read-only check: connect to both paper accounts and print balances. Never trades."""
import os
from alpaca.trading.client import TradingClient

for label, k, s in [("Main bot", "ALPACA_API_KEY", "ALPACA_SECRET_KEY"),
                    ("Fast bot", "FAST_ALPACA_API_KEY", "FAST_ALPACA_SECRET_KEY")]:
    try:
        c = TradingClient(os.environ[k], os.environ[s], paper=True)
        a = c.get_account()
        pos = c.get_all_positions()
        print(f"{label}: connected. Total ${float(a.equity):,.2f}, cash ${float(a.cash):,.2f}, holdings {len(pos)}")
    except Exception as e:
        print(f"{label}: FAILED ({type(e).__name__}: {e})")
