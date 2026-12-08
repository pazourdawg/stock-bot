"""Fair test of many well-known strategies (research only; live bots unchanged).

To avoid fooling ourselves ("overfitting"), every rule uses standard settings
fixed in advance, and we:
  1. rank the strategies using ONLY 2006-2015 prices ("practice period"),
  2. then check how the top picks did on 2016-now, prices they never saw.
Score = yearly growth divided by the worst drop (more growth per unit of pain).
Costs: 0.05% per trade. Leveraged = 2x SPY built from daily SPY returns,
minus borrowing cost and a 0.9%/yr fund fee (like the real SSO fund).
"""
import numpy as np
import pandas as pd

SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
TICKERS = ["SPY", "QQQ", "EFA", "EEM", "AGG", "TLT", "GLD", "SHY"] + SECTORS
IN_SAMPLE = ("2006-01-01", "2015-12-31")
OUT_SAMPLE = ("2016-01-01", None)
COST = 0.0005


def load_prices():
    import yfinance as yf
    cols = {}
    for t in TICKERS:  # one at a time; parallel downloads can fail
        for _ in range(3):
            d = yf.download(t, start="2004-12-01", auto_adjust=True, progress=False, threads=False)
            if len(d):
                cols[t] = d["Close"].squeeze()
                break
    missing = [t for t in TICKERS if t not in cols]
    if missing:
        raise SystemExit(f"Could not download: {missing}")
    return pd.DataFrame(cols).dropna()


def month_end_mask(idx):
    s = pd.Series(idx, index=idx)
    ends = set(s.groupby([idx.year, idx.month]).max())
    return pd.Series([d in ends for d in idx], index=idx)


def monthly(px, fn):
    """fn(date) -> dict of weights, evaluated at month ends, held until next month end."""
    me = month_end_mask(px.index)
    rows, cur = [], {"SHY": 1.0}
    for d in px.index:
        if me[d]:
            w = fn(d)
            if w is not None:
                cur = w
        rows.append(cur)
    return pd.DataFrame(rows, index=px.index).fillna(0.0)


def build(px):
    rets = px.pct_change().fillna(0.0)
    sma = px.rolling(200).mean()
    m12 = px / px.shift(252) - 1
    m6 = px / px.shift(126) - 1
    vol20 = rets["SPY"].rolling(20).std() * np.sqrt(252)
    up = lambda d, t="SPY": pd.notna(sma.loc[d, t]) and px.loc[d, t] > sma.loc[d, t]
    # synthetic 2x SPY
    rets["SPYx2"] = 2 * rets["SPY"] - rets["SHY"] - 0.009 / 252
    S = {}
    S["Hold SPY"] = monthly(px, lambda d: {"SPY": 1.0})
    S["Hold QQQ (tech-heavy)"] = monthly(px, lambda d: {"QQQ": 1.0})
    S["60% stocks / 40% bonds"] = monthly(px, lambda d: {"SPY": 0.6, "AGG": 0.4})
    S["Monthly trend check (SPY)"] = monthly(px, lambda d: {"SPY": 1.0} if up(d) else {"SHY": 1.0})
    S["Monthly trend check (QQQ)"] = monthly(px, lambda d: {"QQQ": 1.0} if up(d, "QQQ") else {"SHY": 1.0})

    def gem(d):
        if pd.isna(m12.loc[d, "SPY"]):
            return None
        if m12.loc[d, "SPY"] > m12.loc[d, "SHY"]:
            return {"SPY" if m12.loc[d, "SPY"] >= m12.loc[d, "EFA"] else "EFA": 1.0}
        return {"AGG": 1.0}
    S["Dual momentum (US/intl/bonds)"] = monthly(px, gem)

    def multi(d):
        pool = ["SPY", "QQQ", "EFA", "EEM", "GLD", "TLT"]
        if pd.isna(m6.loc[d, pool]).any():
            return None
        best = m6.loc[d, pool].sort_values(ascending=False).index[:2]
        return {t: 0.5 if m6.loc[d, t] > m6.loc[d, "SHY"] else 0.0 for t in best} | \
               {"SHY": sum(0.5 for t in best if m6.loc[d, t] <= m6.loc[d, "SHY"])}
    S["Top 2 of 6 funds (stocks, gold, bonds)"] = monthly(px, multi)

    def sectors(d, trend):
        if pd.isna(m6.loc[d, SECTORS]).any():
            return None
        if trend and not up(d):
            return {"SHY": 1.0}
        best = m6.loc[d, SECTORS].sort_values(ascending=False).index[:3]
        return {t: 1 / 3 for t in best}
    S["Top 3 sectors"] = monthly(px, lambda d: sectors(d, False))
    S["Top 3 sectors + trend check"] = monthly(px, lambda d: sectors(d, True))

    # volatility targeting (weekly-ish: daily weights, smoothed)
    w = (0.15 / vol20).clip(upper=1.0).fillna(0)
    S["Steady-risk SPY (vol target 15%)"] = pd.DataFrame({"SPY": w, "SHY": 1 - w})
    trend = monthly(px, lambda d: {"SPY": 1.0} if up(d) else {"SHY": 1.0})["SPY"]
    S["Trend check + steady-risk"] = pd.DataFrame({"SPY": w * trend, "SHY": 1 - w * trend})

    S["2x leveraged SPY, always"] = monthly(px, lambda d: {"SPYx2": 1.0})
    S["2x leveraged SPY + trend check"] = monthly(px, lambda d: {"SPYx2": 1.0} if up(d) else {"SHY": 1.0})
    return S, rets


def run(weights, rets):
    w = weights.reindex(columns=rets.columns, fill_value=0.0)
    held = w.shift(1).fillna(0.0)
    turnover = (w - w.shift(1)).abs().sum(axis=1).fillna(0.0)
    daily = (held * rets).sum(axis=1) - turnover.shift(1).fillna(0.0) * COST
    trades = int((turnover > 0.05).sum())
    return daily, turnover


def score(daily, start, end, money=1000.0):
    r = daily.loc[start:end] if end else daily.loc[start:]
    g = (1 + r).cumprod()
    years = (r.index[-1] - r.index[0]).days / 365.25
    cagr = g.iloc[-1] ** (1 / years) - 1
    dd = (g / g.cummax() - 1).min()
    return money * g.iloc[-1], cagr, dd, cagr / abs(dd) if dd else 0


def main():
    px = load_prices()
    strategies, rets = build(px)
    res = {}
    for name, w in strategies.items():
        daily, turn = run(w, rets)
        ins = score(daily, *IN_SAMPLE)
        oos = score(daily, *OUT_SAMPLE)
        tpy = (turn.loc[OUT_SAMPLE[0]:] > 0.05).sum() / ((px.index[-1] - pd.Timestamp(OUT_SAMPLE[0])).days / 365.25)
        res[name] = (ins, oos, tpy)
    ranked = sorted(res, key=lambda k: res[k][0][3], reverse=True)
    out = [f"Prices {px.index[0].date()} to {px.index[-1].date()}. $1,000 in each period.", "",
           "STEP 1 - practice period 2006-2015, ranked by growth per unit of worst drop:",
           f"{'Strategy':42}{'Ends':>10}{'Per yr':>8}{'Worst':>7}{'Score':>7}"]
    for k in ranked:
        v, c, d, s = res[k][0]
        out.append(f"{k:42}{'$'+format(v, ',.0f'):>10}{c*100:>7.1f}%{d*100:>6.0f}%{s:>7.2f}")
    out += ["", "STEP 2 - the same strategies on 2016-now (unseen), in the step-1 order:",
            f"{'Strategy':42}{'Ends':>10}{'Per yr':>8}{'Worst':>7}{'Score':>7}{'Trades/yr':>10}"]
    for k in ranked:
        v, c, d, s = res[k][1]
        out.append(f"{k:42}{'$'+format(v, ',.0f'):>10}{c*100:>7.1f}%{d*100:>6.0f}%{s:>7.2f}{res[k][2]:>10.1f}")
    print("\n".join(out))


if __name__ == "__main__":
    main()
