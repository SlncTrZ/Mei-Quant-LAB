"""Economics of one replay window, one package, one account-currency model.

Input is one closed-position ledger, terminal open positions, and optionally
the replay's measured equity summary. Never pool independent or overlapping
stage runs in one call.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from itertools import groupby
from statistics import median
from typing import Any

Row = Mapping[str, Any]


def _utc(value: str | datetime) -> datetime:
    ts = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(ts, datetime) or ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError("Expected an offset-aware timestamp")
    return ts.astimezone(UTC)


def _num(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f"{field} must be a finite number or null")
    return float(value)


def _sum(values: Iterable[float | None]) -> float | None:
    known: list[float] = []
    for value in values:
        if value is None:
            return None
        known.append(value)
    return math.fsum(known)


def _dd(steps: Iterable[float]) -> float:
    """Positive absolute fall from prior peak of cumulative closed net R."""
    balance = peak = worst = 0.0
    for step in steps:
        balance += step
        peak = max(peak, balance)
        worst = max(worst, peak - balance)
    return worst


def _factor(values: list[float]) -> tuple[float | None, str]:
    if not values:
        return None, "NO_CLOSED_TRADES"
    gains = math.fsum(v for v in values if v > 0)
    losses = -math.fsum(v for v in values if v < 0)
    return (gains / losses, "DEFINED") if losses else (None, "NO_LOSSES")


def _wilson(wins: int, n: int) -> list[float]:
    # Descriptive interval under an IID Bernoulli model, not a profitability gate.
    z = 1.959963984540054
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return [max(0.0, centre - half), min(1.0, centre + half)]


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    outcomes: list[float] = [t["net_r"] for t in rows if t["net_r"] is not None]
    cash = [t["net_pnl"] for t in rows if t["net_pnl"] is not None]
    complete = len(outcomes) == n
    net_r = math.fsum(outcomes) if complete else None
    wins = [x for x in outcomes if x > 0]
    losses = [-x for x in outcomes if x < 0]
    pf, pf_reason = _factor(cash) if len(cash) == n else (None, "INCOMPLETE_NET_PNL")
    pf_r, pr_reason = _factor(outcomes) if complete else (None, "INCOMPLETE_NET_R")
    # Aggregate simultaneous realizations. Their arbitrary input ordering must not create DD.
    dd = None
    if n and complete:
        dd = _dd(
            math.fsum(x["net_r"] for x in group)
            for _, group in groupby(rows, key=lambda x: x["exit_time"])
        )
    return {
        "trades": n,
        "missing_net_r": n - len(outcomes),
        "net_r": net_r,
        "expectancy_r": net_r / n if n and net_r is not None else None,
        "wins": len(wins) if complete else None,
        "losses": len(losses) if complete else None,
        "breakevens": n - len(wins) - len(losses) if complete else None,
        "win_rate": len(wins) / n if n and complete else None,
        "win_rate_iid_wilson95": _wilson(len(wins), n) if n and complete else None,
        "reward_risk": (
            (math.fsum(wins) / len(wins)) / (math.fsum(losses) / len(losses))
            if complete and wins and losses
            else None
        ),
        "profit_factor": pf,
        "profit_factor_status": pf_reason,
        "profit_factor_r": pf_r,
        "profit_factor_r_status": pr_reason,
        "max_drawdown_closed_r": dd,
        "max_drawdown_floating_equity": None,
        "gross_pnl": _sum(t["gross_pnl"] for t in rows),
        "net_pnl": _sum(t["net_pnl"] for t in rows),
        "costs": _sum(t["costs"] for t in rows),
        "cost_breakdown": {
            k: _sum(t["cost_breakdown"].get(k) for t in rows)
            for k in sorted({k for t in rows for k in t["cost_breakdown"]})
        },
    }


def monte_carlo(
    net_r_values: Iterable[float | None], *, seed: int, simulations: int
) -> dict[str, Any]:
    """Permute and bootstrap observed realized net R; no market/portfolio model."""
    if type(seed) is not int or type(simulations) is not int or simulations < 0:
        raise ValueError(
            "seed must be an integer; simulations must be a nonnegative integer"
        )
    values = [_num(v, "net_r") for v in net_r_values]
    result: dict[str, Any] = {
        "method": "permutation_without_replacement",
        "seed": seed,
        "simulations_requested": simulations,
        "simulations_run": 0,
        "sample_size": len(values),
        "max_drawdown_r": None,
        "bootstrap": {
            "method": "iid_trade_bootstrap_with_replacement",
            "simulations_run": 0,
            "net_r": None,
            "expectancy_r": None,
            "profit_factor_r": None,
            "profit_factor_r_defined_draws": 0,
            "max_drawdown_r": None,
            "interpretation": "Empirical resampling of closed-trade R; IID assumption, not independent market replay or portfolio tail risk.",
        },
        "interpretation": "Realized-exit order sensitivity only; not an overlapping portfolio tail-risk model.",
    }
    if not simulations or not values or any(v is None for v in values):
        result["status"] = (
            "NOT_RUN"
            if not simulations
            else "NO_CLOSED_TRADES"
            if not values
            else "INCOMPLETE_NET_R"
        )
        return result
    rng = random.Random(seed)
    sequence = [v for v in values if v is not None]
    draws: list[float] = []
    for _ in range(simulations):
        rng.shuffle(sequence)
        draws.append(_dd(sequence))
    draws.sort()
    result.update(
        status="COMPUTED",
        simulations_run=simulations,
        max_drawdown_r={
            "p50": draws[math.ceil(0.50 * simulations) - 1],
            "p95": draws[math.ceil(0.95 * simulations) - 1],
            "max": draws[-1],
            "quantile_method": "empirical_nearest_rank",
        },
    )
    # Use a separate deterministic RNG so adding bootstrap does not alter the
    # original permutation sequence or its historical drawdown statistics.
    rng = random.Random(seed)
    sequence = [v for v in values if v is not None]
    bootstrap_r: list[float] = []
    bootstrap_pf: list[float] = []
    bootstrap_dd: list[float] = []
    n = len(sequence)
    for _ in range(simulations):
        sample = rng.choices(sequence, k=n)
        bootstrap_r.append(math.fsum(sample))
        pf, _ = _factor(sample)
        if pf is not None:
            bootstrap_pf.append(pf)
        bootstrap_dd.append(_dd(sample))

    def quantiles(values: list[float]) -> dict[str, float] | None:
        if not values:
            return None
        values.sort()
        return {
            label: values[math.ceil(q * len(values)) - 1]
            for label, q in (("p05", 0.05), ("p50", 0.50), ("p95", 0.95))
        }

    result["bootstrap"].update(
        simulations_run=simulations,
        net_r=quantiles(bootstrap_r),
        expectancy_r=quantiles([v / n for v in bootstrap_r]),
        profit_factor_r=quantiles(bootstrap_pf),
        profit_factor_r_defined_draws=len(bootstrap_pf),
        max_drawdown_r=quantiles(bootstrap_dd),
        quantile_method="empirical_nearest_rank",
        profit_factor_r_basis="Only draws with losses have defined PF; undefined draws excluded, count disclosed.",
    )
    return result


def build_report(
    trades: Iterable[Row],
    *,
    start: datetime | str,
    end: datetime | str,
    provenance: Row,
    seed: int,
    simulations: int = 0,
    open_positions: Iterable[Row] = (),
    equity_summary: Row | None = None,
) -> dict[str, Any]:
    """Create one JSON-ready report. Month = UTC exit month; interval is [start,end)."""
    left, right = _utc(start), _utc(end)
    if left >= right:
        raise ValueError("Report start must be earlier than end")
    if not isinstance(provenance, Mapping):
        raise TypeError("provenance must be a JSON object")
    rows: list[dict[str, Any]] = []
    entries: list[tuple[datetime, str]] = []
    missing_entries = {"BUY": 0, "SELL": 0}
    seen_positions: set[tuple[str, datetime]] = set()

    def record_entry(position: Row, side: str, until: datetime) -> None:
        entry = position.get("entry_time")
        if entry is None:
            missing_entries[side] += 1
            return
        opened = _utc(entry)
        if opened > until or opened >= right:
            raise ValueError("Entry cannot occur after exit or outside report end")
        if not left <= opened:
            # A pre-window position may be realized here but is not a new entry.
            return
        candidate_id = position.get("candidate_id")
        if isinstance(candidate_id, str) and candidate_id:
            key = (candidate_id, opened)
            if key in seen_positions:
                raise ValueError("Duplicate position in report ledger")
            seen_positions.add(key)
        entries.append((opened, side))

    for trade in trades:
        exited = _utc(trade["exit_time"])
        if not left <= exited < right:
            raise ValueError("Closed trade is outside the report window")
        side = trade["side"]
        if side not in ("BUY", "SELL"):
            raise ValueError("Closed trade side must be BUY or SELL")
        record_entry(trade, side, exited)
        numerics = {
            k: _num(trade.get(k), k) for k in ("gross_pnl", "net_pnl", "net_r", "costs")
        }
        gross, net, costs, net_r = (
            numerics[k] for k in ("gross_pnl", "net_pnl", "costs", "net_r")
        )
        if (
            gross is not None
            and net is not None
            and costs is not None
            and not math.isclose(gross - costs, net, rel_tol=1e-8, abs_tol=1e-8)
        ):
            raise ValueError("Gross minus explicit costs does not reconcile to net PnL")
        risk = _num(trade.get("risk_cash"), "risk_cash")
        if risk is not None:
            if risk <= 0:
                raise ValueError("Original cash risk must be positive")
            if (
                net is not None
                and net_r is not None
                and not math.isclose(net / risk, net_r, rel_tol=1e-8, abs_tol=1e-8)
            ):
                raise ValueError(
                    "Net PnL / original cash risk does not reconcile to net R"
                )
        detail = trade.get("cost_breakdown")
        if detail is None:
            detail = {}
        if not isinstance(detail, Mapping) or not all(
            isinstance(k, str) for k in detail
        ):
            raise ValueError(
                "cost_breakdown must contain named account-currency amounts"
            )
        if "rollover_units" in detail:
            raise ValueError("rollover_units is a count, not an account-currency cost")
        rows.append(
            {
                "exit_time": exited,
                "side": side,
                **numerics,
                "cost_breakdown": {k: _num(v, k) for k, v in detail.items()},
            }
        )
    for position in open_positions:
        side = position["side"]
        if side not in ("BUY", "SELL"):
            raise ValueError("Open position side must be BUY or SELL")
        record_entry(position, side, right)

    rows.sort(key=lambda t: t["exit_time"])
    by_month: dict[str, list[dict[str, Any]]] = {}
    for trade in rows:
        by_month.setdefault(trade["exit_time"].strftime("%Y-%m"), []).append(trade)

    def monday(stamp: datetime) -> datetime:
        return stamp.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
            days=stamp.weekday()
        )

    missing = sum(missing_entries.values())
    by_entry_month: dict[str, int] = {}
    by_entry_week: dict[datetime, int] = {}
    for opened, _ in entries:
        key = opened.strftime("%Y-%m")
        by_entry_month[key] = by_entry_month.get(key, 0) + 1
        week = monday(opened)
        by_entry_week[week] = by_entry_week.get(week, 0) + 1

    months: list[dict[str, Any]] = []
    month = left.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    while month < right:
        key = month.strftime("%Y-%m")
        group = by_month.get(key, [])
        monthly_summary = _summary(group)
        months.append(
            {
                "month": key,
                "trades": len(group),
                "opened_trades": None if missing else by_entry_month.get(key, 0),
                **{
                    k: monthly_summary[k]
                    for k in (
                        "net_r",
                        "profit_factor",
                        "profit_factor_status",
                        "profit_factor_r",
                        "profit_factor_r_status",
                        "win_rate",
                        "reward_risk",
                        "expectancy_r",
                        "net_pnl",
                        "costs",
                        "cost_breakdown",
                    )
                },
            }
        )
        if month.year == 9999 and month.month == 12:
            break
        month = month.replace(
            year=month.year + (month.month == 12), month=month.month % 12 + 1
        )
    weeks: list[dict[str, Any]] = []
    week = monday(left)
    while week < right:
        weeks.append(
            {
                "week_start": week.date().isoformat(),
                "opened_trades": None if missing else by_entry_week.get(week, 0),
            }
        )
        if (right - week) <= timedelta(days=7):
            break
        week += timedelta(days=7)
    elapsed_weeks = (right - left).total_seconds() / (7 * 24 * 60 * 60)
    week_counts = [int(w["opened_trades"]) for w in weeks] if not missing else []
    summary = _summary(rows)
    summary.update(
        opened_trades=None if missing else len(entries),
        missing_entry_time=missing,
        opened_trades_per_week=None if missing else len(entries) / elapsed_weeks,
        median_opened_trades_per_week=median(week_counts) if week_counts else None,
        zero_trade_weeks=week_counts.count(0) if not missing else None,
        net_r_per_month=(
            summary["net_r"] / len(months) if summary["net_r"] is not None else None
        ),
    )
    if equity_summary is not None:
        if not isinstance(equity_summary, Mapping):
            raise ValueError("equity_summary must be a mapping")
        dd_equity = _num(
            equity_summary.get("max_drawdown_floating_equity"),
            "max_drawdown_floating_equity",
        )
        if dd_equity is not None and dd_equity < 0:
            raise ValueError("Equity drawdown fraction cannot be negative")
        summary["max_drawdown_floating_equity"] = dd_equity

    side_summaries = {}
    for side in ("BUY", "SELL"):
        side_summary = _summary([t for t in rows if t["side"] == side])
        opened = sum(s == side for _, s in entries)
        side_summary.update(
            missing_entry_time=missing_entries[side],
            opened_trades=None if missing_entries[side] else opened,
            opened_trades_per_week=(
                None if missing_entries[side] else opened / elapsed_weeks
            ),
            net_r_per_month=(
                side_summary["net_r"] / len(months)
                if side_summary["net_r"] is not None
                else None
            ),
        )
        side_summaries[side] = side_summary

    report = {
        "schema_version": 1,
        "window": {"start": left.isoformat(), "end": right.isoformat()},
        "provenance": dict(provenance),
        "seed": seed,
        "basis": {
            "scope": "One isolated replay; closed-trade economics, opened-position frequency and observed equity (if supplied), not broker or portfolio performance.",
            "month": "UTC month; trades and net R use exits; opened_trades uses entries.",
            "frequency": "One actual opened position, including terminal open exposure; partial exits do not add entries. Excludes pre-window opens. All UTC Monday calendar weeks/months including zeros and partial boundary periods; no data coverage inference.",
            "opened_trades_per_week": "Opened positions divided by exact elapsed UTC seconds / 604800.",
            "net_r_per_month": "Total closed net R divided by number of UTC calendar months touched by report window.",
            "net_r": "Net PnL divided by original planned cash risk for each trade.",
            "profit_factor": "Positive net cash PnL / absolute negative net cash PnL; separate PF in R.",
            "reward_risk": "Mean winning net R / absolute mean losing net R; undefined without both.",
            "win_rate": "Fraction of all closes including breakevens; Wilson 95% assumes IID, not guaranteed.",
            "drawdown": "Peak-to-trough cumulative realized net R from zero at UTC exit times, not equity %.",
            "floating_drawdown": "Replay-measured peak-to-trough equity loss as a fraction of peak equity; null if unavailable, never inferred from closed R.",
            "costs": "Signed explicit costs. Spread/slippage embedded in fills must not be deducted twice.",
        },
        "summary": summary,
        "monthly": months,
        "weekly": weeks,
        "by_side": side_summaries,
        "equity_summary": dict(equity_summary) if equity_summary is not None else None,
        "monte_carlo": monte_carlo(
            (t["net_r"] for t in rows), seed=seed, simulations=simulations
        ),
    }
    stream = provenance.get("stream")
    delivered_ticks = (
        stream.get("ticks_delivered") if isinstance(stream, Mapping) else None
    )
    evaluation_status = provenance.get("replay_status")
    if evaluation_status == "INCOMPLETE_NO_TICKS" or delivered_ticks == 0:
        evaluation_status = "INCOMPLETE_NO_TICKS"
    data_status = (
        "NO_TICKS"
        if evaluation_status == "INCOMPLETE_NO_TICKS"
        else "TICKS_OBSERVED"
        if type(delivered_ticks) is int and delivered_ticks > 0
        else "NOT_ESTABLISHED"
    )
    if isinstance(evaluation_status, str):
        report["evaluation_status"] = evaluation_status
        report["data_status"] = data_status
        summary["evaluation_status"] = evaluation_status
        summary["data_status"] = data_status
        for side_summary in side_summaries.values():
            side_summary["evaluation_status"] = evaluation_status
            side_summary["data_status"] = data_status

    no_evaluation = isinstance(evaluation_status, str) and evaluation_status in {
        "INCOMPLETE_NO_ELIGIBLE_DECISION",
        "INCOMPLETE_INPUTS_NOT_READY",
    }
    if evaluation_status == "INCOMPLETE_NO_TICKS" or (
        no_evaluation and not rows and not entries and not missing
    ):
        # Missing evaluation evidence is not zero-trade performance. Keep
        # realized observations when present, labeled with the incomplete status.
        unavailable = {
            key: None
            for key in (
                "trades",
                "missing_net_r",
                "net_r",
                "expectancy_r",
                "wins",
                "losses",
                "breakevens",
                "win_rate",
                "win_rate_iid_wilson95",
                "reward_risk",
                "profit_factor",
                "profit_factor_status",
                "profit_factor_r",
                "profit_factor_r_status",
                "max_drawdown_closed_r",
                "max_drawdown_floating_equity",
                "gross_pnl",
                "net_pnl",
                "costs",
                "cost_breakdown",
                "opened_trades",
                "missing_entry_time",
                "opened_trades_per_week",
                "median_opened_trades_per_week",
                "zero_trade_weeks",
                "net_r_per_month",
            )
        }
        unavailable["evaluation_status"] = evaluation_status
        unavailable["data_status"] = data_status
        report["summary"] = dict(unavailable)
        report["monthly"] = []
        report["weekly"] = []
        report["by_side"] = {"BUY": dict(unavailable), "SELL": dict(unavailable)}
        report["monte_carlo"] = {
            "method": "permutation_without_replacement",
            "seed": seed,
            "simulations_requested": simulations,
            "simulations_run": 0,
            "sample_size": 0,
            "max_drawdown_r": None,
            "status": evaluation_status,
            "interpretation": (
                "No ticks delivered; zero trades would not be evidence."
                if evaluation_status == "INCOMPLETE_NO_TICKS"
                else "No observed eligible, ready evaluation; zero trades would not be evidence."
            ),
        }
    json.dumps(report, allow_nan=False)
    return report
