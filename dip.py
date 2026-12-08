"""'Buy the dip ladder' test (research only; live bots unchanged).

Assumptions (SPY almost never falls 10% in one day, so drops are measured
from SPY's highest closing price so far, not from that morning's open):
  - Start with $1,000 in cash. Spend it in fixed chunks.
  - Going down: buy one chunk each time SPY closes another 10% below its high
    (-10%, -20%, -30%, ...). Each level buys once per slide.
  - Coming back up after the lowest point: buy one chunk at every OTHER 10%
    level it climbs back through (for example, from -40%: at -20% and at 0%).
  - A new high starts a fresh round. Never sells. Stops when cash runs out.
  - Cash waiting to be used sits in short-term Treasuries (SHY, close to a
    savings account) or, in one version, in bonds (AGG).
"""
import pandas as pd

PERIODS = [("2004-01-01", None, "2004 to now"), ("2006-01-01", "2015-12-31", "2006-2015"),
           ("2016-01-01", None, "2016 to now")]


def load():
    import yfinance as yf
    cols = {}
    for t in ("SPY", "SHY", "AGG"):
        for _ in range(3):
            d = yf.download(t, start="2003-10-01", auto_adjust=True, progress=False, threads=False)
            if len(d):
                cols[t] = d["Close"].squeeze()
                break
    return pd.DataFrame(cols).dropna()


def ladder(px, chunk, park="SHY", money=1000.0):
    spy, park_px = px["SPY"], px[park]
    shares, park_units = 0.0, money / park_px.iloc[0]
    peak = spy.iloc[0]
    bought_down, low_level, up_count, buys = set(), 0, 0, 0
    values = []
    for d in px.index:
        p = spy[d]
        cash = park_units * park_px[d]
        if p >= peak:  # new high: start a fresh round
            peak, bought_down, low_level, up_count = p, set(), 0, 0
        lvl = -((-int((p / peak - 1) * 100)) // 10) * 10  # -23% -> -20 (levels crossed)
        amount = 0.0
        if lvl < low_level:  # new lower level(s) reached
            for L in range(low_level - 10, lvl - 1, -10):
                if L not in bought_down:
                    bought_down.add(L)
                    amount += chunk
            low_level, up_count = lvl, 0
        elif lvl > low_level + 10 * up_count and low_level < 0:
            # climbed back through new level(s) since the low
            while low_level + 10 * (up_count + 1) <= lvl:
                up_count += 1
                if up_count % 2 == 0:
                    amount += chunk
        amount = min(amount, cash)
        if amount > 0:
            shares += amount / p
            park_units -= amount / park_px[d]
            buys += amount > 0
        values.append(shares * p + park_units * park_px[d])
    v = pd.Series(values, index=px.index)
    return v, buys, park_units * park_px.iloc[-1]


def spread_in(px, money=1000.0, weeks=52):
    spy, shy = px["SPY"], px["SHY"]
    shares, cash_units, last, n = 0.0, money / shy.iloc[0], None, 0
    vals = []
    for d in px.index:
        wk = d.isocalendar()[:2]
        if wk != last and n < weeks:
            amt = money / weeks
            shares += amt / spy[d]
            cash_units -= amt / shy[d]
            last, n = wk, n + 1
        vals.append(shares * spy[d] + cash_units * shy[d])
    return pd.Series(vals, index=px.index)


def dd(v):
    return (v / v.cummax() - 1).min()


def main():
    allpx = load()
    out = []
    for start, end, label in PERIODS:
        px = allpx.loc[start:end] if end else allpx.loc[start:]
        hold = 1000 * px["SPY"] / px["SPY"].iloc[0]
        out.append(f"== {label} (${1000:,} start) ==")
        out.append(f"{'Plan':56}{'Ends with':>11}{'Worst drop':>12}{'Buys':>6}{'Still in cash':>15}")
        out.append(f"{'Just hold SPY (all in on day one)':56}{'$'+format(hold.iloc[-1], ',.0f'):>11}{dd(hold)*100:>11.0f}%{1:>6}{'$0':>15}")
        s = spread_in(px)
        out.append(f"{'Spread in: $19.23 a week for one year':56}{'$'+format(s.iloc[-1], ',.0f'):>11}{dd(s)*100:>11.0f}%{52:>6}{'$0':>15}")
        for chunk in (100, 250):
            for park in ("SHY", "AGG"):
                v, buys, left = ladder(px, chunk, park)
                name = f"Dip ladder, ${chunk} chunks, waiting cash in {'Treasuries' if park == 'SHY' else 'bonds'}"
                out.append(f"{name:56}{'$'+format(v.iloc[-1], ',.0f'):>11}{dd(v)*100:>11.0f}%{buys:>6}{'$'+format(left, ',.0f'):>15}")
        out.append("")
    print("\n".join(out))


if __name__ == "__main__":
    main()
