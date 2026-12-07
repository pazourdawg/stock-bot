"""The trading rule, kept separate so it can be tested and backtested.

Rule: hold SPY while its price is above its 200-day average, hold cash while
below. Only switch when the price is at least BUFFER past the average, to
avoid flip-flopping around the line.
"""

LOOKBACK_DAYS = 200   # GUESS: common default, not tuned
BUFFER = 0.01         # GUESS: 1% band around the average


def moving_average(closes, days=LOOKBACK_DAYS):
    if len(closes) < days:
        raise ValueError(f"Need {days} daily closes, got {len(closes)}")
    return sum(closes[-days:]) / days


def decide(price, average, currently_invested, buffer=BUFFER):
    """Return 'hold_spy' or 'hold_cash'."""
    if currently_invested:
        return "hold_cash" if price < average * (1 - buffer) else "hold_spy"
    return "hold_spy" if price > average * (1 + buffer) else "hold_cash"
