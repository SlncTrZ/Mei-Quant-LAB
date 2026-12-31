"""Render a reproducible, synthetic reporting demo without network access."""
import argparse
import json
from html import escape
from pathlib import Path

from lab.report import build_report


def synthetic_report():
    trades = []
    for at, side, net_r, risk, cost in (
        ("2024-01-05T12:00:00Z", "BUY", 2.0, 100, 4),
        ("2024-01-18T12:00:00Z", "SELL", -1.0, 50, 3),
        ("2024-03-07T12:00:00Z", "SELL", 0.5, 75, 2),
        ("2024-03-20T12:00:00Z", "BUY", -0.25, 100, 1),
    ):
        net = net_r * risk
        trades.append(dict(side=side, entry_time=at, exit_time=at,
                           net_r=net_r, risk_cash=risk, net_pnl=net,
                           gross_pnl=net + cost, costs=cost,
                           cost_breakdown={"fee": cost}))
    return build_report(
        trades, start="2024-01-01T00:00:00Z", end="2024-04-01T00:00:00Z",
        provenance={"source": "SYNTHETIC", "currency": "USD"},
        seed=17, simulations=100,
    )


def number(value, *, suffix=""):
    return "—" if value is None else f"{value:,.2f}{suffix}"


def render(report):
    s = report["summary"]
    cards = [
        ("Net R", number(s["net_r"], suffix=" R"), "Closed outcomes"),
        ("Net P&L", number(s["net_pnl"], suffix=" USD"), "After explicit costs"),
        ("Profit factor", number(s["profit_factor"]), "Cash P&L basis"),
        ("Profit factor (R)", number(s["profit_factor_r"]), "Risk-normalized basis"),
        ("Closed drawdown", number(s["max_drawdown_closed_r"], suffix=" R"), "Not equity %"),
        ("Win rate", number(s["win_rate"] * 100, suffix="%"), "All closes"),
    ]
    panel = "".join(
        f'<article><span>{escape(label)}</span><strong>{escape(value)}</strong>'
        f'<small>{escape(note)}</small></article>'
        for label, value, note in cards
    )
    months = "".join(
        f'<tr><th>{escape(m["month"])}</th><td>{m["opened_trades"]}</td>'
        f'<td>{m["trades"]}</td><td>{number(m["net_r"])}</td>'
        f'<td>{number(m["net_pnl"])}</td><td>{number(m["costs"])}</td>'
        f'<td>{number(m["profit_factor"])}</td></tr>' for m in report["monthly"]
    )
    sides = "".join(
        f'<tr><th>{side}</th><td>{row["trades"]}</td><td>{number(row["net_r"])}</td>'
        f'<td>{number(row["net_pnl"])}</td></tr>'
        for side, row in report["by_side"].items()
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mei-Quant-LAB — Synthetic reporting demo</title>
<style>
:root{{color-scheme:dark;--bg:#101724;--panel:#182435;--line:#34445a;--text:#f0f5fb;--muted:#b7c8db;--accent:#74e1cd}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.6 system-ui,sans-serif}}
main{{max-width:1060px;padding:32px 20px;margin:auto}}
header{{border-bottom:1px solid var(--line);padding-bottom:20px}}h1{{margin:8px 0;font-size:clamp(28px,5vw,42px);letter-spacing:-.04em}}p{{color:var(--muted);margin:8px 0}}
.badge{{background:#273b43;color:var(--accent);padding:4px 10px;border-radius:6px;font-weight:bold;font-size:12px;letter-spacing:.09em}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px;margin:24px 0}}
article,section{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px}}
article span,article small{{display:block;color:var(--muted)}}article strong{{font-size:26px;color:var(--accent);font-variant-numeric:tabular-nums;display:block;margin:5px 0}}
section{{margin:18px 0}}h2{{margin:0 0 10px;font-size:20px}}.scroll{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap}}
th,td{{padding:10px;text-align:right;border-bottom:1px solid var(--line)}}th:first-child{{text-align:left}}thead{{color:var(--muted)}}tfoot{{font-weight:bold}}footer{{color:var(--muted);font-size:13px}}
</style></head><body><main>
<header><span class="badge">SYNTHETIC · OFFLINE DEMO</span><h1>Mei-Quant-LAB</h1>
<p>Reporting module • Jan–Mar 2024 • USD • fictitious closed positions only</p>
<p>This is a deterministic software example, not backtest results, investment advice, or live performance.</p></header>
<div class="grid">{panel}</div>
<section><h2>Monthly economics</h2><p>UTC exit month for closes; entry month for opens. Empty months remain visible.</p>
<div class="scroll"><table><thead><tr><th>UTC month</th><th>Opened</th><th>Closed</th><th>Net R</th><th>Net USD</th><th>Cost USD</th><th>Cash PF</th></tr></thead><tbody>{months}</tbody>
<tfoot><tr><th>Total</th><td>{s["opened_trades"]}</td><td>{s["trades"]}</td><td>{number(s["net_r"])}</td><td>{number(s["net_pnl"])}</td><td>{number(s["costs"])}</td><td>{number(s["profit_factor"])}</td></tr></tfoot></table></div></section>
<section><h2>BUY / SELL</h2><div class="scroll"><table><thead><tr><th>Side</th><th>Closes</th><th>Net R</th><th>Net USD</th></tr></thead><tbody>{sides}</tbody></table></div></section>
<section><h2>Interpretation and limits</h2>
<p>Gross P&amp;L: {number(s["gross_pnl"],suffix=" USD")} · Explicit costs: {number(s["costs"],suffix=" USD")} · Net P&amp;L: {number(s["net_pnl"],suffix=" USD")}. Net R per month: {number(s["net_r_per_month"],suffix=" R")}; expectancy: {number(s["expectancy_r"],suffix=" R per close")}.</p>
<p>Cash profit factor uses cash gains divided by absolute cash losses. Risk-normalized profit factor uses net R. Closed drawdown is a realized peak-to-trough change in cumulative R, not an equity percentage. Floating equity drawdown: unavailable (no observed equity series). Undefined metrics shown as —.</p>
<p>Seeded permutation and IID trade bootstrap describe sensitivity to resampled realized R; they are not independent market replay or portfolio tail-risk estimates.</p></section>
<footer>Generated from the public Python reporting module. No JavaScript, external assets, market feed, or real account data.</footer>
</main></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, help="Write offline HTML; otherwise print JSON")
    args = parser.parse_args()
    report = synthetic_report()
    if args.html:
        args.html.write_text(render(report), encoding="utf-8")
    else:
        print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
