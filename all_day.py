"""Run both bots all trading day in one GitHub job (public repos get unlimited
free minutes, and GitHub's own short schedules are often skipped).

  - Waits for the market to open if it starts a little early.
  - About every 10 minutes: runs the fast bot, rebuilds the dashboard and
    publishes it to the web page (docs/ folder, served by GitHub Pages).
  - Once a day, about 45 minutes before the close: runs the main bot.
  - Stops at the close, or before GitHub's 6-hour job limit (a later
    scheduled run then takes over).
"""
import datetime as dt
import os
import shutil
import subprocess
import sys
import time

from alpaca.trading.client import TradingClient

HERE = os.path.dirname(os.path.abspath(__file__))
EVERY = 10 * 60
BUDGET = 5 * 3600 + 40 * 60
MAIN_BOT_AT = 45  # minutes before the close


def sh(*args):
    print("+", " ".join(args), flush=True)
    return subprocess.run(args, cwd=HERE).returncode


def main_ran_today():
    path = os.path.join(HERE, "bot.log")
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    if not os.path.exists(path):
        return False
    return any(l.startswith(today) and "Decision:" in l for l in open(path, encoding="utf-8"))


def publish():
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    for src, dst in (("dashboard.html", "index.html"), ("report.html", "report.html")):
        if os.path.exists(os.path.join(HERE, src)):
            shutil.copy(os.path.join(HERE, src), os.path.join(HERE, "docs", dst))
    sh("git", "add", *[f for f in ("bot.log", "fast_bot.log", "docs") if os.path.exists(os.path.join(HERE, f))])
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=HERE).returncode:
        sh("git", "commit", "-q", "-m", f"Bot update {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC")
        for _ in range(3):
            if sh("git", "pull", "-q", "--rebase") != 0:
                # Another run changed the same files. Our copies already include
                # everything up to when we started, so put ours on top of theirs.
                sh("git", "rebase", "--abort")
                sh("git", "fetch", "-q", "origin", "main")
                sh("git", "reset", "--soft", "origin/main")
                sh("git", "commit", "-q", "-m", f"Bot update {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC")
            if sh("git", "push", "-q") == 0:
                break
            time.sleep(5)


def main():
    t = TradingClient(os.environ["FAST_ALPACA_API_KEY"], os.environ["FAST_ALPACA_SECRET_KEY"], paper=True)
    started = time.time()
    sh("git", "pull", "-q", "--rebase")  # start from the newest logs, not the ones from when this job was queued
    while time.time() - started < BUDGET:
        clock = t.get_clock()
        if not clock.is_open:
            wait = (clock.next_open - clock.timestamp).total_seconds()
            if 0 < wait < 80 * 60 and time.time() - started + wait < BUDGET:
                print(f"Market opens in {wait/60:.0f} minutes. Waiting.", flush=True)
                time.sleep(wait + 60)
                continue
            print("Market is closed. Done for today.", flush=True)
            break
        to_close = (clock.next_close - clock.timestamp).total_seconds() / 60
        sh(sys.executable, "fast_bot.py")
        if to_close <= MAIN_BOT_AT and not main_ran_today():
            sh(sys.executable, "bot.py", "--trade")
        sh(sys.executable, "dashboard.py", "--no-open")
        publish()
        time.sleep(min(EVERY, max(60, to_close * 60 - 30)))
    sh(sys.executable, "dashboard.py", "--no-open")
    publish()


if __name__ == "__main__":
    main()
