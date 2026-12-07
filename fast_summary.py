"""Plain-English summary of the fast bot for the GitHub run page."""
import os
import re

START = 100_000.0


def main():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fast_bot.log")
    lines = open(path, encoding="utf-8").read().splitlines() if os.path.exists(path) else []
    trades = [l for l in lines if " INFO BUY " in l or " INFO SELL " in l]
    checks = [l for l in lines if " INFO Check: account $" in l]
    value = float(re.search(r"account \$([\d.]+)", checks[-1]).group(1)) if checks else START
    out = ["# Fast bot (experiment, practice money only)", "",
           f"**Pretend account:** ${value:,.2f}, {'up' if value >= START else 'down'} "
           f"${abs(value-START):,.2f} from the $100,000 start.",
           f"**Trades so far:** {len(trades)}", "", "**Latest actions:**", ""]
    out += [f"- {l[:19]}: {l.split(' INFO ', 1)[1]}" for l in (trades[-10:] or lines[-3:])]
    with open(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull), "a", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
