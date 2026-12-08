"""Make dashboard.html: what the bot did, why, and how it compares with just
holding SPY. Reads bot.log and your PAPER account. Keys never leave this PC.

Usage:  python dashboard.py      (then it opens dashboard.html in your browser)
"""
import datetime as dt
import html
import json
import os
import re
import sys
import webbrowser

import strategy

HERE = os.path.dirname(os.path.abspath(__file__))
START_BALANCE = 1_000  # each pretend account starts with $1,000
BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#8a8a8a"

LINE = re.compile(
    r"^(\d{4}-\d\d-\d\d) [\d:,]+ INFO SPY price ([\d.]+), 200-day average ([\d.]+) "
    r"\(([+-][\d.]+)%\)\. Holding SPY now: (True|False)\. Decision: (\w+)")
PLAN = re.compile(r"^(\d{4}-\d\d-\d\d) [\d:,]+ INFO (Plan: .*|Paper order sent: .*|Dry run: .*)")


def read_log(path):
    """One row per day (last check of the day wins)."""
    days = {}
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = LINE.match(line)
            if m:
                d, price, avg, pct, held, choice = m.groups()
                days[d] = {"date": d, "price": float(price), "avg": float(avg), "pct": float(pct),
                           "held": held == "True", "choice": choice, "did": "No change"}
                continue
            m = PLAN.match(line)
            if m and m.group(1) in days:
                text = m.group(2)
                if text.startswith("Paper order sent"):
                    days[m.group(1)]["did"] = "Bought SPY" if "BUY" in text else "Sold SPY"
                elif text.startswith("Dry run"):
                    days[m.group(1)]["did"] = "Practice only (no order)"
    return sorted(days.values(), key=lambda r: r["date"], reverse=True)


def explain(row):
    word = "above" if row["pct"] >= 0 else "below"
    if row["choice"] == "hold_spy":
        meaning = ("That means prices have been climbing, so the bot wants to stay invested "
                   "and ride the rise.")
    else:
        meaning = ("That means prices have been slipping, so the bot wants to stay out and keep "
                   "your money safe in cash until things start climbing again.")
    return (f"On {row['date']}, one share of SPY cost ${row['price']:,.2f}. Over the last 10 months "
            f"it cost ${row['avg']:,.2f} on average. So that price is {abs(row['pct']):.1f}% {word} "
            f"its usual level. {meaning}")


def summary(row, owns_now):
    if row is None:
        return "The bot hasn't checked the market yet. Once it runs, this box will say what it's doing and why."
    if row["choice"] == "hold_spy":
        return ("Your bot is invested. Stock prices have been going up, so it's holding on. "
                "It will sell if prices drop clearly below their usual level.")
    return ("Your bot is sitting on the sidelines, holding cash. Stock prices have dipped a little "
            "below their usual level, so it's waiting until they climb back up before buying. "
            "Nothing has been bought or sold yet." if not owns_now else
            "Your bot is holding cash because prices have been slipping. It will buy back in once "
            "they climb clearly above their usual level.")


# ---------- tiny SVG line chart ----------
def line_chart(series, title, money=True, height=260, width=760):
    """series: list of (name, color, [(date_str, value)], dashed)."""
    pts = [p for _, _, s, _ in series for p in s]
    if len(pts) < 2:
        return f"<p class='muted'>{html.escape(title)}: not enough data yet. Check back after a few trading days.</p>"
    dates = sorted({d for d, _ in pts})
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    pad = (hi - lo) * 0.08 or hi * 0.01
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 70, 120, 16, 30
    x = lambda d: L + (dates.index(d) / max(1, len(dates) - 1)) * (width - L - R)
    y = lambda v: T + (hi - v) / (hi - lo) * (height - T - B)
    fmt = (lambda v: f"${v:,.0f}") if money else (lambda v: f"{v:,.2f}")
    out = [f"<svg viewBox='0 0 {width} {height}' role='img' aria-label='{html.escape(title)}' class='chart'>"]
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        out.append(f"<line x1='{L}' x2='{width-R}' y1='{y(v):.1f}' y2='{y(v):.1f}' class='grid'/>"
                   f"<text x='{L-8}' y='{y(v)+4:.1f}' text-anchor='end' class='axis'>{fmt(v)}</text>")
    for d in (dates[0], dates[len(dates)//2], dates[-1]):
        out.append(f"<text x='{x(d):.1f}' y='{height-8}' text-anchor='middle' class='axis'>{d}</text>")
    for name, color, s, dashed in series:
        if not s:
            continue
        path = " ".join(f"{x(d):.1f},{y(v):.1f}" for d, v in s)
        dash = " stroke-dasharray='5 4'" if dashed else ""
        out.append(f"<polyline points='{path}' fill='none' stroke='{color}' stroke-width='2'{dash}/>")
        d, v = s[-1]
        out.append(f"<text x='{x(d)+6:.1f}' y='{y(v)+4:.1f}' class='label'>{html.escape(name)}</text>")
    # hover data for the crosshair
    table = {d: {} for d in dates}
    for name, _, s, _ in series:
        for d, v in s:
            table[d][name] = fmt(v)
    data = [{"x": round(x(d), 1), "d": d, "v": table[d]} for d in dates]
    out.append(f"<line class='cross' y1='{T}' y2='{height-B}' x1='-10' x2='-10'/>")
    out.append(f"<rect x='{L}' y='{T}' width='{width-L-R}' height='{height-T-B}' fill='transparent' "
               f"class='hit' data-points='{html.escape(json.dumps(data))}'/></svg>")
    legend = "".join(f"<span><i style='background:{c}'></i>{html.escape(n)}</span>" for n, c, s, _ in series if s)
    return f"<div class='legend'>{legend}</div>" + "".join(out)


CENTRAL = None


def central(t):
    global CENTRAL
    if CENTRAL is None:
        from zoneinfo import ZoneInfo
        CENTRAL = ZoneInfo("America/Chicago")
    return t.astimezone(CENTRAL)


def round_trips(fills):
    """fills: oldest first, dicts with time, symbol, side, qty, price. Pair each buy with the next sell."""
    open_buys, trips = {}, []
    for f in fills:
        if f["side"] == "Buy":
            open_buys[f["symbol"]] = f
        elif f["symbol"] in open_buys:
            b = open_buys.pop(f["symbol"])
            profit = (f["price"] - b["price"]) * f["qty"]
            trips.append({"symbol": f["symbol"], "bought": b, "sold": f, "profit": profit,
                          "pct": f["price"] / b["price"] - 1})
    return trips, open_buys


def build_fast_html(value, intraday, daily, fills, position, log_lines):
    if value is None:
        return ("<p class='muted'>The fast bot's numbers aren't available in this copy of the dashboard. "
                "Open the newest dashboard from GitHub to see this tab.</p>")
    gain = value - START_BALANCE
    trips, _ = round_trips(fills)
    wins = sum(1 for t in trips if t["profit"] > 0)
    if position:
        pnow = (f"It owns <b>{html.escape(position['symbol'])}</b>, bought at ${position['entry']:,.2f}. "
                f"It's now ${position['price']:,.2f} ({position['pct']:+.1%}). It sells if that reaches "
                f"-1% or +2%, or before the market closes.")
    else:
        pnow = "It owns nothing right now and is waiting for a stock that's clearly rising today."
    tiles = [("Fast bot's pretend account", f"${value:,.2f}",
              f"{'Up' if gain >= 0 else 'Down'} ${abs(gain):,.0f} from the ${START_BALANCE:,} start"),
             ("Finished trades", str(len(trips)),
              f"{wins} made money, {len(trips) - wins} lost money" if trips else "None finished yet")]
    tiles_html = "".join(f"<div class='tile'><div class='muted'>{a}</div><div class='big'>{b}</div>"
                         f"<div class='muted'>{c}</div></div>" for a, b, c in tiles)
    trows = "".join(
        f"<tr><td>{html.escape(t['symbol'])}</td><td>{t['bought']['time']}</td><td>${t['bought']['price']:,.2f}</td>"
        f"<td>{t['sold']['time']}</td><td>${t['sold']['price']:,.2f}</td>"
        f"<td>{'+' if t['profit'] >= 0 else '-'}${abs(t['profit']):,.2f} ({t['pct']:+.1%})</td></tr>"
        for t in reversed(trips[-40:])) or "<tr><td colspan='6' class='muted'>No finished trades yet.</td></tr>"
    lrows = "".join(f"<li>{html.escape(l)}</li>" for l in log_lines[-15:][::-1]) or "<li>No checks yet.</li>"
    today = line_chart([("Fast bot", ORANGE, intraday, False)], "Fast bot account today")
    days = line_chart([("Fast bot", ORANGE, daily, False)], "Fast bot account by day")
    return f"""<div class="now"><b>What the fast bot is doing</b><br>{pnow}</div>
<div class="tiles">{tiles_html}</div>
<h2>How the fast bot decides</h2>
<ul><li>About every 10 minutes while the market is open, it looks at 11 popular stocks and funds.</li>
<li>If it owns nothing, it buys the one that has gone up the most since the morning (if it's up at least 0.5%).</li>
<li>At every check, it sells if that stock has fallen 1% (to cut the loss) or risen 2% (to lock in a gain) since it bought.</li><li>Anything still owned is sold 20 minutes before the market closes, so nothing is held overnight.</li><li>It can buy part of a share, so the whole $1,000 gets used.</li></ul>
<h2>Today, check by check (Central time)</h2>
<div class="muted">Its pretend account value through the day. Hover to see exact numbers.</div>{today}
<h2>Day by day</h2>{days}
<h2>Finished trades (newest first)</h2>
<div class="muted">Each row is one buy and the sale that followed it, and how much it made or lost.</div>
<table><tr><th>Stock</th><th>Bought</th><th>Buy price</th><th>Sold</th><th>Sell price</th><th>Result</th></tr>{trows}</table>
<h2>What it said at each check</h2><ul class="log">{lrows}</ul>"""


def money(v, sign=False):
    return (("+" if v >= 0 else "-") if sign else ("-" if v < 0 else "")) + f"${abs(v):,.2f}"


def today_section(info):
    trips = info["today_trips"]
    change = info["value"] - info["start_of_day"]
    if trips:
        best = max(trips, key=lambda x: x["profit"])
        worst = min(trips, key=lambda x: x["profit"])
        bw = (f"<li>Best trade: {html.escape(best['symbol'])}, {money(best['profit'], True)} ({best['pct']:+.1%})</li>"
              f"<li>Worst trade: {html.escape(worst['symbol'])}, {money(worst['profit'], True)} ({worst['pct']:+.1%})</li>")
    else:
        bw = "<li>No trades finished today yet.</li>"
    log = "".join(f"<li>{html.escape(l)}</li>" for l in info["today_log"]) or "<li>No checks yet today.</li>"
    return (f"<h2>Today in detail</h2><ul><li>Change today: <b>{money(change, True)}</b> "
            f"(includes stocks it still owns, valued at today's price)</li>"
            f"<li>Finished trades today: {len(trips)}</li>{bw}</ul>"
            f"<h3 style='font-size:15px'>Everything it did today, in order</h3><ol class='log'>{log}</ol>")


def build_glance(now, main_info, fast_info, spy_today):
    def card(title, value, change, lines):
        pct = change / (value - change) if value - change else 0
        color = "#0a7d32" if change >= 0 else "#c0392b"
        body = "".join(f"<li>{x}</li>" for x in lines)
        return (f"<div class='card'><div class='muted'>{title}</div><div class='big'>${value:,.2f}</div>"
                f"<div style='color:{color};font-weight:600'>{money(change, True)} today ({pct:+.2%})</div>"
                f"<ul>{body}</ul></div>")
    cards = []
    total = total_change = 0.0
    if main_info:
        total += main_info["value"]
        total_change += main_info["value"] - main_info["start_of_day"]
        cards.append(card("Main bot (slow and steady)", main_info["value"],
                          main_info["value"] - main_info["start_of_day"], [main_info["stance"]]))
    if fast_info:
        total += fast_info["value"]
        ch = fast_info["value"] - fast_info["start_of_day"]
        total_change += ch
        trips = fast_info["today_trips"]
        wins = sum(1 for x in trips if x["profit"] > 0)
        p = fast_info["position"]
        lines = [f"Finished trades today: <b>{len(trips)}</b> ({wins} won, {len(trips) - wins} lost)",
                 (f"Holding <b>{html.escape(p['symbol'])}</b> now: {p['pct']:+.1%} since it bought" if p
                  else "Holding nothing right now")]
        cards.append(card("Fast bot (experiment)", fast_info["value"], ch, lines))
    if spy_today is not None:
        word = "up" if spy_today >= 0 else "down"
        market = (f"The overall market (SPY) is <b>{word} {abs(spy_today):.2%}</b> today. "
                  "Compare each bot's % with this: beating it means the bot did better than doing nothing.")
    else:
        market = ""
    color = "#0a7d32" if total_change >= 0 else "#c0392b"
    chart = (line_chart([("Fast bot", ORANGE, fast_info["intraday"], False)], "Fast bot today", height=180)
             if fast_info else "")
    return GLANCE.format(now=now, total=f"${total:,.2f}", change=money(total_change, True), color=color,
                         cards="".join(cards), market=market, chart=chart)


GLANCE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Today at a glance</title><meta http-equiv="refresh" content="300">
<style>
:root{{--bg:#fff;--card:#f6f6f4;--text:#191919;--muted:#666;--grid:#e4e4e0}}
@media (prefers-color-scheme:dark){{:root{{--bg:#191919;--card:#232322;--text:#efefef;--muted:#9c9c9c;--grid:#333}}}}
body{{font-family:Segoe UI,system-ui,sans-serif;background:var(--bg);color:var(--text);max-width:860px;margin:24px auto;padding:0 16px}}
h1{{font-size:22px;margin:0}} .muted{{color:var(--muted);font-size:13px}}
.hero{{margin:16px 0}} .hero .big{{font-size:40px;font-weight:700}}
.cards{{display:flex;gap:12px;flex-wrap:wrap}} .card{{background:var(--card);border-radius:12px;padding:16px;flex:1;min-width:260px}}
.card .big{{font-size:28px;font-weight:600;margin:4px 0}} .card ul{{padding-left:18px;margin:10px 0 0;line-height:1.6}}
.market{{background:#e8f1fc;color:#191919;border-left:4px solid #257de0;padding:10px 14px;border-radius:8px;margin:14px 0}}
.chart{{width:100%;height:auto}} .grid{{stroke:var(--grid)}} .axis{{fill:var(--muted);font-size:11px}} .label{{fill:var(--text);font-size:11px}}
.cross{{stroke:var(--muted)}} .legend{{display:none}} a{{color:#257de0}}
#tip{{position:fixed;pointer-events:none;background:var(--text);color:var(--bg);font-size:12px;padding:6px 8px;border-radius:6px;display:none}}
</style></head><body>
<h1>Today at a glance</h1>
<div class="muted">Updated {now}. Practice only: all money here is pretend.</div>
<div class="hero"><div class="muted">All your pretend money, both bots together</div>
<div class="big">{total}</div><div style="color:{color};font-weight:600;font-size:18px">{change} today</div></div>
<div class="market">{market}</div>
<div class="cards">{cards}</div>
<h2 style="font-size:16px;margin:22px 0 4px">Fast bot's money through today</h2>{chart}
<p>Want the details? <a href="report.html"><b>Open the detailed report</b></a> for every trade, why it happened, and charts. This page refreshes itself every 5 minutes.</p>
<div id="tip"></div>
<script>
const tip=document.getElementById('tip');
document.querySelectorAll('.hit').forEach(r=>{{const pts=JSON.parse(r.dataset.points);const svg=r.ownerSVGElement;const cross=svg.querySelector('.cross');
r.addEventListener('mousemove',e=>{{const pt=svg.createSVGPoint();pt.x=e.clientX;pt.y=e.clientY;const p=pt.matrixTransform(svg.getScreenCTM().inverse());
let best=pts[0];for(const q of pts)if(Math.abs(q.x-p.x)<Math.abs(best.x-p.x))best=q;cross.setAttribute('x1',best.x);cross.setAttribute('x2',best.x);
tip.innerHTML='<b>'+best.d+'</b><br>'+Object.entries(best.v).map(([k,v])=>k+': '+v).join('<br>');tip.style.display='block';tip.style.left=(e.clientX+14)+'px';tip.style.top=(e.clientY+14)+'px';}});
r.addEventListener('mouseleave',()=>{{tip.style.display='none';cross.setAttribute('x1',-10);cross.setAttribute('x2',-10);}});}});
</script></body></html>"""


def build_html(account_value, equity_hist, spy_closes, decisions, orders, now, fast_html=""):
    """equity_hist/spy_closes: [(date_str, value)] oldest first."""
    # "Just holding": put the starting balance into SPY on the bot's first day
    start_day = equity_hist[0][0] if equity_hist else None
    spy_by_day = dict(spy_closes)
    hold = []
    if start_day:
        base_day = next((d for d, _ in spy_closes if d >= start_day), None)
        if base_day:
            base_val = equity_hist[0][1]
            hold = [(d, base_val * v / spy_by_day[base_day]) for d, v in spy_closes if d >= base_day]
    hold_now = hold[-1][1] if hold else None

    # SPY vs its 200-day average, last ~12 months
    closes = [v for _, v in spy_closes]
    avg_series, price_series = [], []
    for i in range(strategy.LOOKBACK_DAYS - 1, len(closes)):
        d = spy_closes[i][0]
        avg_series.append((d, sum(closes[i - strategy.LOOKBACK_DAYS + 1:i + 1]) / strategy.LOOKBACK_DAYS))
        price_series.append((d, closes[i]))
    avg_series, price_series = avg_series[-252:], price_series[-252:]

    gain = account_value - START_BALANCE
    tiles = [("What your pretend account is worth", f"${account_value:,.2f}",
              f"{'Up' if gain >= 0 else 'Down'} ${abs(gain):,.0f} from the ${START_BALANCE:,} you started with")]
    if hold_now is not None:
        diff = account_value - hold_now
        tiles.append(("If you had simply bought SPY and never touched it", f"${hold_now:,.0f}",
                      ("The bot and the simple option are even so far" if abs(diff) < 1 else
                       f"The bot is {'doing better' if diff > 0 else 'doing worse'} by ${abs(diff):,.0f}")))
    if decisions:
        d0 = decisions[0]
        tiles.append(("What the bot is doing", "Invested in SPY" if d0["choice"] == "hold_spy" else "Waiting in cash",
                      f"Last checked {d0['date']}"))
    tiles_html = "".join(f"<div class='tile'><div class='muted'>{a}</div><div class='big'>{b}</div>"
                         f"<div class='muted'>{c}</div></div>" for a, b, c in tiles)

    why = (f"<p class='why'>{html.escape(explain(decisions[0]))}</p>" if decisions
           else "<p class='muted'>The bot hasn't logged a decision yet.</p>")
    now_box = html.escape(summary(decisions[0] if decisions else None, bool(orders)))

    rows = "".join(
        f"<tr><td>{r['date']}</td><td>${r['price']:,.2f}</td><td>${r['avg']:,.2f}</td>"
        f"<td>{r['pct']:+.1f}%</td><td>{'Be invested' if r['choice']=='hold_spy' else 'Wait in cash'}</td>"
        f"<td>{html.escape(r['did'])}</td></tr>" for r in decisions[:60]) or \
        "<tr><td colspan='6' class='muted'>No decisions logged yet.</td></tr>"
    orows = "".join(
        f"<tr><td>{html.escape(o['date'])}</td><td>{html.escape(o['side'])}</td><td>{html.escape(o['qty'])}</td>"
        f"<td>{html.escape(o['price'])}</td><td>{html.escape(o['status'])}</td></tr>" for o in orders) or \
        "<tr><td colspan='5' class='muted'>No trades yet. That's normal: this bot only buys or sells a few times a year.</td></tr>"

    eq_chart = line_chart([("Your bot", BLUE, equity_hist, False),
                           ("Simple option", ORANGE, hold, False)], "Account value vs just holding SPY")
    spy_chart = line_chart([("SPY price", BLUE, price_series, False),
                            ("Usual level", GRAY, avg_series, True)], "SPY price vs its 200-day average",
                           money=True)

    return TEMPLATE.format(now=now, now_box=now_box, tiles=tiles_html, why=why, eq_chart=eq_chart, spy_chart=spy_chart,
                           rows=rows, orows=orows, fast=fast_html or build_fast_html(None, [], [], [], None, []))


TEMPLATE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Stock bots: detailed report</title>
<style>
:root{{--bg:#fff;--card:#f6f6f4;--text:#191919;--muted:#666;--grid:#e4e4e0}}
@media (prefers-color-scheme:dark){{:root{{--bg:#191919;--card:#232322;--text:#efefef;--muted:#9c9c9c;--grid:#333}}}}
body{{font-family:Segoe UI,system-ui,sans-serif;background:var(--bg);color:var(--text);max-width:860px;margin:24px auto;padding:0 16px}}
h1{{font-size:24px;margin:0}} h2{{font-size:17px;margin:28px 0 6px}}
.muted{{color:var(--muted);font-size:13px}} .banner{{background:var(--card);padding:8px 12px;border-radius:8px;font-size:13px;margin:12px 0}}
.tiles{{display:flex;gap:12px;flex-wrap:wrap}} .tile{{background:var(--card);border-radius:10px;padding:14px;flex:1;min-width:200px}}
.big{{font-size:26px;font-weight:600;margin:4px 0}} .why{{background:var(--card);padding:12px;border-radius:8px}}
.chart{{width:100%;height:auto}} .grid{{stroke:var(--grid)}} .axis{{fill:var(--muted);font-size:11px}}
.label{{fill:var(--text);font-size:11px}} .cross{{stroke:var(--muted);stroke-width:1}}
.legend{{display:flex;gap:16px;font-size:13px;margin:6px 0}} .legend i{{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--grid)}}
.now{{background:#e8f1fc;color:#191919;border-left:4px solid #257de0;padding:12px 14px;border-radius:8px;margin:14px 0;font-size:15px;line-height:1.45}}
.term{{border-bottom:1px dotted currentColor;cursor:help}} p,li{{line-height:1.5}} dt{{font-weight:600;margin-top:10px}} dd{{margin:2px 0 0 0;color:var(--muted)}}
.tabs{{display:flex;gap:8px;margin:16px 0 4px;border-bottom:1px solid var(--grid)}}
.tabs button{{font:inherit;font-size:15px;padding:8px 14px;border:0;background:none;color:var(--muted);cursor:pointer;border-bottom:3px solid transparent}}
.tabs button.on{{color:var(--text);border-bottom-color:#257de0;font-weight:600}} .log li{{font-size:13px;margin:3px 0}}
#tip{{position:fixed;pointer-events:none;background:var(--text);color:var(--bg);font-size:12px;padding:6px 8px;border-radius:6px;display:none}}
</style></head><body>
<h1>Detailed report</h1>
<div class="muted">Updated {now}. This is practice only: all the money here is pretend.</div>
<div class="tabs"><button data-tab="main" class="on">Main bot</button><button data-tab="fast">Fast bot</button></div>
<div id="tab-fast" class="tab" hidden>{fast}</div>
<div id="tab-main" class="tab">
<div class="now"><b>What's happening right now</b><br>{now_box}</div>
<div class="tiles">{tiles}</div>
<h2>How the bot decides</h2>
<p>The bot watches one thing: the price of <span class="term" title="SPY is a single investment that holds the 500 biggest US companies, like Apple, Microsoft and Amazon. Buying one share of SPY is like buying a tiny slice of all of them at once.">SPY</span>.
Every weekday it compares today's price with SPY's <span class="term" title="The average price over the last 200 trading days, about 10 months. It smooths out daily ups and downs so you can see which way prices are generally heading. Experts call this the 200-day average.">usual level</span>.</p>
<ul>
<li>If today's price is clearly <b>above</b> the usual level (more than 1% higher), prices are rising, so the bot <b>buys and holds</b>.</li>
<li>If it's clearly <b>below</b> (more than 1% lower), prices are falling, so the bot <b>sells and waits in cash</b>.</li>
<li>In between, it does nothing, so it doesn't keep buying and selling over tiny wiggles.</li>
</ul>
<h2>Why the bot is doing what it's doing today</h2>{why}
<h2>Are prices going up or down?</h2>
<div class="muted">The blue line is SPY's price each day over the last year. The dashed gray line is its usual level. When blue is above gray, prices are rising and the bot wants to be invested. When blue dips below gray, the bot wants to be in cash. Hover over the chart to see exact numbers.</div>{spy_chart}
<h2>Is the bot doing better than the simple option?</h2>
<div class="muted">The simple option means putting the same money into SPY on day one and never touching it. Most experts say that is hard to beat, so it's the fair thing to compare the bot against. Blue is your bot; orange is the simple option.</div>{eq_chart}
<h2>Trades the bot has made</h2>
<div class="muted">A <span class="term" title="A share is one unit of ownership. The bot can buy part of a share, so you may see numbers like 127.5.">share</span> is one unit of SPY. The price is what the bot paid or got per share.</div>
<table><tr><th>When</th><th>Bought or sold</th><th>Shares</th><th>Price per share</th><th>Status</th></tr>{orows}</table>
<h2>The bot's daily checks</h2>
<div class="muted">Each row is one day the bot looked at the market. "Difference" is how far today's price was above (+) or below (-) the usual level.</div>
<table><tr><th>Date</th><th>SPY price</th><th>Usual level</th><th>Difference</th><th>Bot's call</th><th>What it did</th></tr>{rows}</table>
<h2>Words used here</h2>
<dl>
<dt>Pretend account (paper trading)</dt><dd>A practice account from Alpaca with $1,000 of fake money. It works like the real thing, but nothing you win or lose is real.</dd>
<dt>SPY</dt><dd>One investment that holds the 500 biggest US companies. When people say "the stock market went up," they usually mean this group.</dd>
<dt>Usual level (200-day average)</dt><dd>SPY's average price over roughly the last 10 months. It shows the general direction and ignores day-to-day noise.</dd>
<dt>Waiting in cash</dt><dd>The bot has sold, or hasn't bought, and the money just sits there. It can't lose value from price drops, but it also doesn't grow when prices rise.</dd>
<dt>Simple option</dt><dd>Buying SPY once and holding it no matter what. It's the benchmark: if the bot can't beat it, the simple option is better.</dd>
</dl>
</div>
<div id="tip"></div>
<script>
document.querySelectorAll('.tabs button').forEach(b=>b.addEventListener('click',()=>{{
document.querySelectorAll('.tabs button').forEach(x=>x.classList.toggle('on',x===b));
document.querySelectorAll('.tab').forEach(t=>t.hidden=t.id!=='tab-'+b.dataset.tab);location.hash=b.dataset.tab;}}));
if(location.hash==='#fast')document.querySelector('[data-tab=fast]').click();
const tip=document.getElementById('tip');
document.querySelectorAll('.hit').forEach(r=>{{const pts=JSON.parse(r.dataset.points);const svg=r.ownerSVGElement;const cross=svg.querySelector('.cross');
r.addEventListener('mousemove',e=>{{const pt=svg.createSVGPoint();pt.x=e.clientX;pt.y=e.clientY;const p=pt.matrixTransform(svg.getScreenCTM().inverse());
let best=pts[0];for(const q of pts)if(Math.abs(q.x-p.x)<Math.abs(best.x-p.x))best=q;cross.setAttribute('x1',best.x);cross.setAttribute('x2',best.x);
tip.innerHTML='<b>'+best.d+'</b><br>'+Object.entries(best.v).map(([k,v])=>k+': '+v).join('<br>');tip.style.display='block';tip.style.left=(e.clientX+14)+'px';tip.style.top=(e.clientY+14)+'px';}});
r.addEventListener('mouseleave',()=>{{tip.style.display='none';cross.setAttribute('x1',-10);cross.setAttribute('x2',-10);}});}});
</script></body></html>"""


def fast_tab(TradingClient, GetOrdersRequest, QueryOrderStatus, GetPortfolioHistoryRequest):
    key, secret = os.environ.get("FAST_ALPACA_API_KEY"), os.environ.get("FAST_ALPACA_SECRET_KEY")
    if not key or not secret:
        return "", None
    t = TradingClient(key, secret, paper=True)
    acct = t.get_account()
    value = float(acct.equity)
    h = t.get_portfolio_history(GetPortfolioHistoryRequest(period="1D", timeframe="5Min"))
    intraday = [(central(dt.datetime.fromtimestamp(ts, dt.timezone.utc)).strftime("%H:%M"), float(e))
                for ts, e in zip(h.timestamp, h.equity) if e]
    h = t.get_portfolio_history(GetPortfolioHistoryRequest(period="3M", timeframe="1D"))
    daily = [(dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat(), float(e))
             for ts, e in zip(h.timestamp, h.equity) if e]
    fills = []
    for o in t.get_orders(GetOrdersRequest(status=QueryOrderStatus.CLOSED, limit=500)):
        if o.filled_at and o.filled_avg_price and float(o.filled_qty or 0) > 0:
            fills.append({"when": o.filled_at, "time": central(o.filled_at).strftime("%b %d %I:%M %p"),
                          "symbol": o.symbol, "side": "Buy" if str(o.side).lower().endswith("buy") else "Sell",
                          "qty": float(o.filled_qty), "price": float(o.filled_avg_price)})
    fills.sort(key=lambda f: f["when"])
    position = None
    for p in t.get_all_positions():
        position = {"symbol": p.symbol, "entry": float(p.avg_entry_price), "price": float(p.current_price),
                    "pct": float(p.current_price) / float(p.avg_entry_price) - 1}
    log_lines = []
    path = os.path.join(HERE, "fast_bot.log")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8", errors="replace"):
            if " INFO " in line or " WARNING " in line:
                when, msg = line[:19], line.split(" INFO ", 1)[-1].split(" WARNING ", 1)[-1].strip()
                try:
                    when = central(dt.datetime.strptime(when, "%Y-%m-%d %H:%M:%S").replace(
                        tzinfo=dt.timezone.utc)).strftime("%b %d %I:%M %p")
                except ValueError:
                    pass
                log_lines.append(f"{when}: {msg}")
    today = central(dt.datetime.now(dt.timezone.utc)).date()
    trips, _ = round_trips(fills)
    today_trips = [x for x in trips if central(x["sold"]["when"]).date() == today]
    info = {"value": value, "start_of_day": float(acct.last_equity), "position": position,
            "today_trips": today_trips, "intraday": intraday,
            "today_log": [l for l in log_lines if l.startswith(central(dt.datetime.now(dt.timezone.utc)).strftime("%b %d"))]}
    return build_fast_html(value, intraday, daily, fills, position, log_lines), info


def main():
    from alpaca.data.enums import Adjustment, DataFeed
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame
    from alpaca.trading.client import TradingClient
    from alpaca.trading.enums import QueryOrderStatus
    from alpaca.trading.requests import GetOrdersRequest, GetPortfolioHistoryRequest

    from bot import load_settings
    s = load_settings()
    trading = TradingClient(s["api_key"], s["secret_key"], paper=True)
    data = StockHistoricalDataClient(s["api_key"], s["secret_key"])

    main_acct = trading.get_account()
    account_value = float(main_acct.equity)
    hist = trading.get_portfolio_history(GetPortfolioHistoryRequest(period="1A", timeframe="1D"))
    equity_hist = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat(), float(e))
                   for t, e in zip(hist.timestamp, hist.equity) if e]
    # drop days before the account had money in it
    equity_hist = [p for p in equity_hist if p[1] > 0]

    start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=560)
    bars = data.get_stock_bars(StockBarsRequest(symbol_or_symbols="SPY", timeframe=TimeFrame.Day,
                                                start=start, adjustment=Adjustment.ALL,
                                                feed=DataFeed.IEX))["SPY"]
    spy_closes = [(b.timestamp.date().isoformat(), b.close) for b in bars]

    orders = []
    for o in trading.get_orders(GetOrdersRequest(status=QueryOrderStatus.CLOSED, limit=50)):
        when = o.filled_at or o.submitted_at
        orders.append({"date": when.astimezone().strftime("%Y-%m-%d %I:%M %p") if when else "",
                       "side": "Buy" if str(o.side).lower().endswith("buy") else "Sell",
                       "qty": f"{float(o.filled_qty or 0):.4f}",
                       "price": f"${float(o.filled_avg_price):,.2f}" if o.filled_avg_price else "",
                       "status": str(o.status).split(".")[-1].replace("_", " ").title()})

    decisions = read_log(os.path.join(HERE, "bot.log"))
    fast_html, fast_info = fast_tab(TradingClient, GetOrdersRequest, QueryOrderStatus, GetPortfolioHistoryRequest)
    if fast_info:
        fast_html = today_section(fast_info) + fast_html
    now = central(dt.datetime.now(dt.timezone.utc)).strftime("%b %d, %Y %I:%M %p Central")
    report = os.path.join(HERE, "report.html")
    with open(report, "w", encoding="utf-8") as f:
        f.write(build_html(account_value, equity_hist, spy_closes, decisions, orders, now, fast_html))
    spy_today = None
    try:
        from alpaca.data.requests import StockSnapshotRequest
        snap = data.get_stock_snapshot(StockSnapshotRequest(symbol_or_symbols="SPY", feed=DataFeed.IEX))["SPY"]
        spy_today = snap.latest_trade.price / snap.previous_daily_bar.close - 1
    except Exception as e:  # the quick view still works without it
        print("SPY today unavailable:", e)
    d0 = decisions[0] if decisions else None
    stance = ("Invested in SPY" if d0 and d0["choice"] == "hold_spy" else "Waiting in cash") + \
        (f" (SPY is {d0['pct']:+.1f}% vs its usual level)" if d0 else "")
    main_info = {"value": account_value, "start_of_day": float(main_acct.last_equity), "stance": stance}
    out = os.path.join(HERE, "dashboard.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_glance(now, main_info, fast_info, spy_today))
    print("Wrote", out, "and", report)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path and "--summary" in sys.argv:  # online: show a plain-English summary on the run's page
        d0 = decisions[0] if decisions else None
        lines = ["# Your stock bot (practice money only)", "",
                 "**What's happening right now:** " + summary(d0, bool(orders)), "",
                 f"- What your pretend account is worth: **${account_value:,.0f}**"]
        if d0:
            lines += ["", "**Why:** " + explain(d0)]
        lines += ["", "For charts and the full history, scroll down to **Artifacts** and download **dashboard**, "
                  "then open the file inside."]
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    if "--no-open" not in sys.argv:
        webbrowser.open("file:///" + out.replace("\\", "/"))


if __name__ == "__main__":
    main()
