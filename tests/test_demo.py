"""Public demo is generated from the reporting module, not hand-entered results."""

from pathlib import Path

from examples.report_demo import render, synthetic_report


def test_demo_monthly_and_accounting():
    report = synthetic_report()
    summary = report["summary"]
    assert summary["trades"] == 4
    assert summary["net_r"] == 1.25
    assert summary["gross_pnl"] - summary["costs"] == summary["net_pnl"] == 162.5
    assert summary["costs"] == 10
    assert summary["max_drawdown_closed_r"] == 1
    assert summary["max_drawdown_floating_equity"] is None
    assert [m["trades"] for m in report["monthly"]] == [2, 0, 2]
    assert summary["profit_factor"] != summary["profit_factor_r"]
    rendered = render(report)
    assert rendered == Path("demo/index.html").read_text(encoding="utf-8")
    assert "SYNTHETIC" in rendered and "2024-02" in rendered
    assert "Floating equity drawdown: unavailable" in rendered
    assert "http://" not in rendered and "https://" not in rendered
