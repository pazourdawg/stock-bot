# Stock bot (practice money only)

This bot trades **pretend money** in an Alpaca paper account. GitHub runs it
every weekday afternoon. Real-money trading is switched off in the code.

**The rule:** own SPY (one investment holding the 500 biggest US companies)
while its price is more than 1% above its usual level (its average over the
last 200 trading days, about 10 months). Hold cash once it drops more than 1%
below. In between, do nothing.

## Where to see what it did
Open the **Actions** tab, then click the newest "Daily paper trade" run. The
summary at the top explains what happened in plain English. For charts, scroll
down to **Artifacts** and download **dashboard**.

## Files
- `strategy.py`: the rule
- `bot.py`: checks the rule and places a pretend-money order if needed
- `dashboard.py`: builds the dashboard page
- `backtest.py`: tests the rule on past prices
- `.github/workflows/daily.yml`: the weekday schedule
- `bot.log`: the bot's diary, updated after every run

## Keys
Your Alpaca paper keys live in Settings, then Secrets and variables, then
Actions, as `ALPACA_API_KEY` and `ALPACA_SECRET_KEY`. Never put them in a file here.
