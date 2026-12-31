# Mei-Quant-LAB

**Reproducible reporting for isolated quantitative research.** This public edition exposes the generic ledger-reporting module of Mei-Quant-LAB, a component of FX-Suite. The private research engine and execution system are not part of this distribution.

## Explore the demo

Open [the offline synthetic dashboard](demo/index.html) in any browser. It is generated from four fictitious positions and includes an empty month, separate cash and risk-normalized profit factors, explicit costs, and BUY/SELL outcomes. No network connection or market account is needed.

## What is included

- Python `lab.report.build_report`: JSON-ready monthly, weekly and side-level economics for one closed-position ledger.
- `lab.report.monte_carlo`: seeded realized-R permutation and IID bootstrap.
- A deterministic example and synthetic regression tests.

## Quick start

Requires Python 3.12 or newer. The reporting module and example use only the standard library.

```sh
python -m examples.report_demo
python -m examples.report_demo --html demo/index.html
```

To run the included regression tests, install pytest in an isolated environment:

```sh
python -m pip install pytest
python -m pytest -q
```

## Metric definitions

- Net R = net account-currency P&L divided by original planned cash risk for each closed position. Explicit costs reconcile gross and net P&L.
- Cash profit factor and profit factor in R use different units. Profit factors without losses are undefined, not infinite. Win rate includes breakevens.
- Closed drawdown is maximum peak-to-trough cumulative realized net R, in R units. Floating equity drawdown is a separate fraction, unavailable when an observed equity summary is not supplied.
- Monthly closes use UTC exit timestamps; opens use entries. Zero-count months and weeks remain visible. Missing values stay unknown, not zero.
- Resampling is descriptive and does not model market paths, liquidity, or portfolio risk.

All demo values are synthetic and do not represent trading returns. This module performs no broker calls, order execution or data acquisition.

## Related public showcases

- [FX-AI](https://github.com/SlncTrZ/FX-AI): trading platform.
- [FX-News](https://github.com/SlncTrZ/FX-News): market-news processing.

## Scope and license

The selected public source, demo, tests and documentation are provided under the [MIT License](LICENSE). This license does not extend to other FX-Suite code, strategy packages, internal documentation, research datasets or results, credentials, infrastructure or configuration, which are not present here.
