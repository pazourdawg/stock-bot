"""Compare ideas for the bot over long stretches of history (research only;
the live bot is not changed by this).

Prices come from Yahoo Finance (adjusted for dividends), back to 2003.
Ideas, each starting with $10,000 unless noted:
  hold      Buy SPY once and never sell.
  current   Today's rule: daily check, 200-day average, 1% buffer.
  monthly   "Wait before selling": same 200-day average, but only checked on
            the last trading day of each month (a well-known version).
  rotation  Monthly rotation ("dual momentum", a published rule): if US stocks
            beat cash over the past 12 months, hold whichever of US (SPY) or
            international (EFA) stocks rose more; otherwise hold bonds (AGG).
  regular   $50 every week into SPY, no timing (money added over time).
When out of stocks, money sits in short-term Treasuries (SHY), close to cash.
"""
import sys

import pandas as pd

TICKERS = ["SPY", "EFA", "AGG", "SHY"]
WINDOWS = [("2004-01-01", "Since 2004 (includes 2008, 2020, 2022)"),
           ("2016-01-01", "Since 2016 (last 10 years)"),
           ("2026-01-01", "This year (2026)")]


def load_prices():
    import yfinance as yf
    df = yf.download(TICKERS, start="2002-06-01", auto_adjust=True, progress=False)["Close"]
    return df.dropna()


def run_signals(px, in_stocks_daily):
    """in_stocks_daily: Series of the asset to hold each day (decided at that close)."""
    rets = px.pct_change()
    held = in_stocks_daily.shift(1)  # decided at today's close, earns from tomorrow
    daily = pd.Series(0.0, index=px.index)
    for t in TICKERS:
        daily[held == t] = rets[t][held == t]
    trades = int((in_stocks_daily != in_stocks_daily.shift(1)).sum()) - 1
    return daily, trades


def current_rule(px, buffer=0.01):
    spy, avg = px["SPY"], px["SPY"].rolling(200).mean()
    out, invested = [], False
    for p, a in zip(spy, avg):
        if pd.notna(a):
            if invested and p < a * (1 - buffer):
                invested = False
            elif not invested and p > a * (1 + buffer):
                invested = True
        out.append("SPY" if invested else "SHY")
    return pd.Series(out, index=px.index)


def month_ends(idx):
    s = pd.Series(idx, index=idx)
    return set(s.groupby([idx.year, idx.month]).max())


def monthly_rule(px):
    spy, avg = px["SPY"], px["SPY"].rolling(200).mean()
    ends, out, cur = month_ends(px.index), [], "SHY"
    for d in px.index:
        if d in ends and pd.notna(avg[d]):
            cur = "SPY" if spy[d] > avg[d] else "SHY"
        out.append(cur)
    return pd.Series(out, index=px.index)


def rotation_rule(px):
    r12 = px / px.shift(252) - 1
    ends, out, cur = month_ends(px.index), [], "SHY"
    for d in px.index:
        if d in ends and pd.notna(r12.loc[d, "SPY"]):
            if r12.loc[d, "SPY"] > r12.loc[d, "SHY"]:
                cur = "SPY" if r12.loc[d, "SPY"] >= r12.loc[d, "EFA"] else "EFA"
            else:
                cur = "AGG"
        out.append(cur)
    return pd.Series(out, index=px.index)


def hybrid_rule(px, emergency=0.03, rotate=False):
    """Hybrid: decide at each month end (trend up -> stocks, down -> out). Between month
    ends, check daily and only bail out early in an emergency: SPY closes more than
    `emergency` below its 200-day average. Re-entry waits for the next month end.
    rotate=True: when stocks are in favor, hold whichever of SPY / EFA rose more over
    12 months; when out, hold bonds (AGG) instead of cash."""
    spy, avg = px["SPY"], px["SPY"].rolling(200).mean()
    r12 = px / px.shift(252) - 1
    ends, out, cur = month_ends(px.index), [], "SHY"
    for d in px.index:
        if pd.isna(avg[d]):
            out.append(cur)
            continue
        if d in ends:
            if spy[d] > avg[d]:
                if rotate and pd.notna(r12.loc[d, "EFA"]) and r12.loc[d, "EFA"] > r12.loc[d, "SPY"]:
                    cur = "EFA"
                else:
                    cur = "SPY"
            else:
                cur = "AGG" if rotate else "SHY"
        elif cur in ("SPY", "EFA") and spy[d] < avg[d] * (1 - emergency):
            cur = "AGG" if rotate else "SHY"
        out.append(cur)
    return pd.Series(out, index=px.index)


def stats(daily, start, money=1_000.0):
    r = daily[daily.index >= start]
    growth = (1 + r).cumprod()
    value = money * growth.iloc[-1]
    years = (r.index[-1] - r.index[0]).days / 365.25
    yearly = growth.iloc[-1] ** (1 / years) - 1 if years >= 1 else None
    worst = (growth / growth.cummax() - 1).min()
    return value, yearly, worst


def regular(px, start, weekly=5.0):
    spy = px["SPY"][px.index >= start]
    shares, put_in, peak_gap = 0.0, 0.0, 0.0
    last_week = None
    worst = 0.0
    for d, p in spy.items():
        wk = d.isocalendar()[:2]
        if wk != last_week:
            shares += weekly / p
            put_in += weekly
            last_week = wk
        worst = min(worst, shares * p / put_in - 1)
    return put_in, shares * spy.iloc[-1], worst


def main():
    px = load_prices()
    plans = {"hold": pd.Series("SPY", index=px.index), "current": current_rule(px),
             "monthly": monthly_rule(px), "rotation": rotation_rule(px),
             "hybrid": hybrid_rule(px), "hybrid_rot": hybrid_rule(px, rotate=True)}
    results = {k: run_signals(px, v) for k, v in plans.items()}
    names = {"hold": "Just hold SPY", "current": "Current rule (daily check)",
             "monthly": "Idea 1: wait, check monthly", "rotation": "Idea 3: monthly rotation",
             "hybrid": "Hybrid A: monthly + emergency exit", "hybrid_rot": "Hybrid B: A + rotation"}
    lines = [f"Prices through {px.index[-1].date()}. Starting money $1,000.", ""]
    for start, label in WINDOWS:
        lines.append(f"== {label} ==")
        lines.append(f"{"Plan":36} {'Ends with':>12} {'Per year':>9} {'Worst drop':>11} {'Trades':>7}")
        for k in plans:
            daily, _ = results[k]
            sig = plans[k][plans[k].index >= start]
            n = int((sig != sig.shift(1)).sum()) - 1 if k != "hold" else 0
            v, y, w = stats(daily, start)
            ys = f"{y*100:+.1f}%" if y is not None else "-"
            lines.append(f"{names[k]:36} {'$'+format(v, ',.2f'):>12} {ys:>9} {w*100:>10.0f}% {n:>7}")
        put_in, end, worst = regular(px, start)
        lines.append(f"{"Idea 2: $5 every week":36} {'$'+format(end, ',.0f'):>12} "
                     f"(put in ${put_in:,.0f}; worst point {worst*100:.0f}% vs money put in)")
        lines.append("")
    # robustness: does Hybrid A depend on the exact 3% emergency line?
    lines.append("Hybrid A with other emergency lines (since 2004 / since 2016):")
    for e in (0.02, 0.03, 0.05, 0.08):
        d, _ = run_signals(px, hybrid_rule(px, emergency=e))
        a, b = stats(d, "2004-01-01"), stats(d, "2016-01-01")
        lines.append(f"  {e:.0%}: ${a[0]:,.2f} (worst {a[2]*100:.0f}%) / ${b[0]:,.2f} (worst {b[2]*100:.0f}%)")
    lines.append("")
    # what each plan holds now
    lines.append("Holding right now: " + ", ".join(f"{names[k]}: {plans[k].iloc[-1]}" for k in plans if k != "hold"))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
