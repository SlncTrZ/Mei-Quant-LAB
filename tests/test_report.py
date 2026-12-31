import json
import random

import pytest

from lab.report import build_report, monte_carlo

START = "2025-12-01T00:00:00Z"
END = "2026-03-01T00:00:00Z"


def trade(at, r, side="BUY", risk=10, cost=1):
    net = r * risk if r is not None else None
    return {
        "side": side,
        "entry_time": at,
        "exit_time": at,
        "net_r": r,
        "net_pnl": net,
        "gross_pnl": None if net is None else net + cost,
        "costs": cost,
        "risk_cash": risk,
        "cost_breakdown": {"commission": cost, "spread": 0.5},
    }


def report(rows, **changes):
    kwargs = {
        "start": START,
        "end": END,
        "provenance": {"source": "SYNTHETIC", "data_coverage": "PARTIAL_FIXTURE"},
        "seed": 19,
    }
    return build_report(rows, **(kwargs | changes))


def test_account_money_and_original_r_have_distinct_profit_factors_and_dd():
    rows = [
        trade("2026-02-02T06:15:00Z", -1, "SELL", 20, 2),
        trade("2025-12-31T23:30:00Z", 2, risk=10),
        trade("2026-02-01T14:20:00Z", 0, risk=2),
        trade("2026-02-04T06:15:00Z", -0.5, risk=40),
    ]
    result = report(rows)
    assert [
        {k: m[k] for k in ("month", "trades", "opened_trades", "net_r")}
        for m in result["monthly"]
    ] == [
        {"month": "2025-12", "trades": 1, "opened_trades": 1, "net_r": 2},
        {"month": "2026-01", "trades": 0, "opened_trades": 0, "net_r": 0},
        {"month": "2026-02", "trades": 3, "opened_trades": 3, "net_r": -1.5},
    ]
    s = result["summary"]
    assert (
        s["trades"] == 4
        and s["wins"] == 1
        and s["losses"] == 2
        and s["breakevens"] == 1
    )
    assert s["net_r"] == 0.5 and s["expectancy_r"] == 0.125
    assert s["net_r_per_month"] == pytest.approx(0.5 / 3)
    assert s["profit_factor"] == 0.5 and s["profit_factor_r"] == pytest.approx(2 / 1.5)
    assert s["win_rate"] == 0.25 and s["reward_risk"] == pytest.approx(2 / 0.75)
    assert s["win_rate_iid_wilson95"][0] < 0.25 < s["win_rate_iid_wilson95"][1]
    assert (
        s["max_drawdown_closed_r"] == 1.5 and s["max_drawdown_floating_equity"] is None
    )
    assert s["costs"] == 5 and s["gross_pnl"] - s["costs"] == s["net_pnl"] == -20
    assert s["cost_breakdown"] == {"commission": 5, "spread": 2}
    assert (
        result["by_side"]["SELL"]["trades"] == 1
        and result["by_side"]["BUY"]["net_r"] == 1.5
    )
    assert result["provenance"]["data_coverage"] == "PARTIAL_FIXTURE"
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_months_follow_utc_exit_not_entry_or_display_timezone():
    row = trade("2026-02-01T01:00:00+02:00", 1)
    row["entry_time"] = "2025-12-01T00:00:00Z"
    result = report([row], start="2025-12-31T12:00:00Z", end="2026-02-01T00:00:00Z")
    assert [x["trades"] for x in result["monthly"]] == [0, 1]
    assert [x["month"] for x in result["monthly"]] == ["2025-12", "2026-01"]


def test_same_realization_clock_is_not_an_artificial_drawdown():
    at = "2026-01-11T00:00:00Z"
    assert (
        report([trade(at, -2), trade(at, 2)])["summary"]["max_drawdown_closed_r"] == 0
    )
    assert (
        report([trade(at, 2), trade(at, -2)])["summary"]["max_drawdown_closed_r"] == 0
    )


@pytest.mark.parametrize(
    ("rows", "pf_status"),
    [
        ([], "NO_CLOSED_TRADES"),
        ([trade(START, 1)], "NO_LOSSES"),
        ([trade(START, 0)], "NO_LOSSES"),
    ],
)
def test_profit_factor_undefined_is_null_not_infinity_or_99(rows, pf_status):
    s = report(rows)["summary"]
    assert s["profit_factor"] is None and s["profit_factor_status"] == pf_status
    assert s["reward_risk"] is None


def test_empty_window_preserves_all_zero_count_months_no_economic_claims():
    r = report([], simulations=100)
    assert len(r["monthly"]) == 3 and all(x["trades"] == 0 for x in r["monthly"])
    assert r["summary"]["net_r"] == 0 and r["summary"]["expectancy_r"] is None
    assert r["summary"]["max_drawdown_closed_r"] is None
    assert r["summary"]["win_rate_iid_wilson95"] is None
    assert (
        r["monte_carlo"]["status"] == "NO_CLOSED_TRADES"
        and not r["monte_carlo"]["simulations_run"]
    )


def test_missing_cost_or_outcome_is_not_zero_or_a_win():
    a = trade("2025-12-01T01:00:00Z", 1)
    b = trade("2026-02-01T01:00:00Z", None)
    b.update(costs=None, cost_breakdown={}, gross_pnl=None)
    r = report([a, b], simulations=20)
    s = r["summary"]
    assert s["trades"] == 2 and s["missing_net_r"] == 1
    assert s["profit_factor_status"] == "INCOMPLETE_NET_PNL"
    assert s["costs"] is None and s["cost_breakdown"]["commission"] is None
    assert (
        s["expectancy_r"] is None
        and s["win_rate"] is None
        and s["max_drawdown_closed_r"] is None
    )
    assert r["monthly"][-1]["trades"] == 1 and r["monthly"][-1]["net_r"] is None
    assert r["monte_carlo"]["status"] == "INCOMPLETE_NET_R"


def test_funding_credit_does_not_double_charge_spread():
    row = trade(START, 1.1, risk=10, cost=-1)
    row["cost_breakdown"] = {
        "financing": -1,
        "commission": 0,
        "spread": 2,
        "slippage": 0.2,
    }
    s = report([row])["summary"]
    assert s["net_pnl"] == 11 and s["gross_pnl"] == 10 and s["costs"] == -1


@pytest.mark.parametrize("at", [END, "2025-11-30T23:59:59Z", "2026-01-01T00:00:00"])
def test_rejects_out_of_window_or_naive_exit(at):
    with pytest.raises(ValueError):
        report([trade(at, 2)])


@pytest.mark.parametrize(
    "updates",
    [
        {"side": "WAIT"},
        {"net_r": float("nan")},
        {"net_r": True},
        {"net_pnl": -100},
        {"net_r": 200},
        {"risk_cash": 0},
        {"entry_time": "2027-01-01T00:00:00Z"},
        {"costs": float("inf")},
        {"cost_breakdown": {"commission": False}},
        {"cost_breakdown": {"rollover_units": 3}},
    ],
)
def test_rejects_ambiguous_ledger_or_invalid_numeric_fields(updates):
    row = trade(START, 1)
    row.update(updates)
    with pytest.raises(ValueError):
        report([row])


def test_seeded_permutations_use_only_closed_sequence_never_global_rng():
    observed = [-1, 2, -1, -1, 2, 2]
    state = random.getstate()
    a = monte_carlo(observed, seed=0, simulations=100)
    b = monte_carlo(observed, seed=0, simulations=100)
    assert a == b and observed == [-1, 2, -1, -1, 2, 2] and random.getstate() == state
    assert a["simulations_run"] == 100 and a["sample_size"] == 6
    assert a["max_drawdown_r"]["p95"] == a["max_drawdown_r"]["max"] == 3
    assert 1 <= a["max_drawdown_r"]["p50"] <= 3 and "portfolio" in a["interpretation"]
    assert report([], simulations=0)["monte_carlo"]["status"] == "NOT_RUN"


@pytest.mark.parametrize("seed,count", [(True, 2), (1, False), (2, -1), (2, 0.5)])
def test_mc_rejects_invalid_seeds_and_counts(seed, count):
    with pytest.raises(ValueError):
        monte_carlo([0], seed=seed, simulations=count)


def test_weekly_entry_frequency_counts_terminal_exposure_once_and_keeps_zero_weeks():
    row = trade("2026-02-01T01:00:00Z", 1)
    row.update(
        entry_time="2025-12-29T00:00:00Z",
        candidate_id="held",
        exit_legs=[{"lots": 0.01}, {"lots": 0.02}],
    )
    # Entry falls in previous UTC week despite Monday local timestamp.
    other = trade("2026-01-11T23:30:00Z", -0.5, "SELL")
    other["entry_time"] = "2026-01-12T01:30:00+02:00"
    before = trade("2026-01-01T00:00:00Z", 0.25)
    before["entry_time"] = "2025-12-27T00:00:00Z"
    terminal = {
        "candidate_id": "open",
        "entry_time": "2026-02-12T06:00:00Z",
        "side": "SELL",
        "partial_leg": {"lots": 0.01},
    }
    result = report(
        [row, other, before],
        start="2025-12-28T12:00:00Z",
        end="2026-02-15T12:00:00Z",
        open_positions=[terminal],
        equity_summary={"max_drawdown_floating_equity": 0.09, "final_equity": 1012.0},
    )
    s = result["summary"]
    assert s["trades"] == 3 and s["opened_trades"] == 3
    assert s["opened_trades_per_week"] == pytest.approx(3 / 7)
    assert s["median_opened_trades_per_week"] == 0
    assert s["zero_trade_weeks"] == 5
    assert [w["week_start"] for w in result["weekly"]] == [
        "2025-12-22",
        "2025-12-29",
        "2026-01-05",
        "2026-01-12",
        "2026-01-19",
        "2026-01-26",
        "2026-02-02",
        "2026-02-09",
    ]
    assert [w["opened_trades"] for w in result["weekly"]] == [0, 1, 1, 0, 0, 0, 0, 1]
    assert [m["opened_trades"] for m in result["monthly"]] == [1, 1, 1]
    assert [m["trades"] for m in result["monthly"]] == [0, 2, 1]
    assert s["net_r_per_month"] == pytest.approx(0.75 / 3)
    assert result["by_side"]["BUY"]["opened_trades"] == 1
    assert result["by_side"]["SELL"]["opened_trades"] == 2
    assert s["max_drawdown_floating_equity"] == 0.09
    assert result["by_side"]["BUY"]["max_drawdown_floating_equity"] is None
    assert result["equity_summary"]["final_equity"] == 1012.0


def test_exact_week_denominator_includes_partial_weeks_and_holidays():
    r = report(
        [trade("2026-01-03T00:00:00Z", 1)],
        start="2026-01-01T00:00:00Z",
        end="2026-01-11T12:00:00Z",
    )
    assert r["summary"]["opened_trades_per_week"] == pytest.approx(2 / 3)
    assert [w["opened_trades"] for w in r["weekly"]] == [1, 0]
    assert r["summary"]["median_opened_trades_per_week"] == 0.5
    assert r["summary"]["zero_trade_weeks"] == 1


def test_missing_entry_times_do_not_invent_frequency_but_keep_known_closed_economics():
    row = trade(START, 1)
    del row["entry_time"]
    r = report([row])
    assert r["summary"]["opened_trades"] is None
    assert r["summary"]["missing_entry_time"] == 1
    assert r["summary"]["opened_trades_per_week"] is None
    assert r["summary"]["zero_trade_weeks"] is None
    assert all(w["opened_trades"] is None for w in r["weekly"])
    assert all(m["opened_trades"] is None for m in r["monthly"])
    assert r["summary"]["net_r_per_month"] == pytest.approx(1 / 3)
    assert r["by_side"]["SELL"]["opened_trades"] == 0


def test_empty_frequency_keeps_zeros_but_not_unknown_drawdown():
    r = report([])
    assert r["summary"]["opened_trades_per_week"] == 0
    assert r["summary"]["zero_trade_weeks"] == len(r["weekly"])
    assert r["summary"]["net_r_per_month"] == 0
    assert r["summary"]["max_drawdown_floating_equity"] is None


def test_reject_duplicate_position_or_open_outside_end():
    row = trade(START, 1)
    row["candidate_id"] = "position"
    with pytest.raises(ValueError, match="Duplicate position"):
        report([row], open_positions=[row])
    with pytest.raises(ValueError, match="outside report end"):
        report([], open_positions=[{"entry_time": END, "side": "BUY"}])


@pytest.mark.parametrize("dd", [-0.01, float("nan"), True])
def test_reject_invalid_floating_drawdown(dd):
    with pytest.raises(ValueError):
        report([], equity_summary={"max_drawdown_floating_equity": dd})


def test_floating_drawdown_can_exceed_one_if_equity_goes_negative():
    r = report([], equity_summary={"max_drawdown_floating_equity": 1.2})
    assert r["summary"]["max_drawdown_floating_equity"] == 1.2


def test_monthly_metrics_use_closed_economics_after_costs_and_zero_months():
    rows = [
        trade("2025-12-01T09:00:00Z", 2, risk=10, cost=2),
        trade("2025-12-02T09:00:00Z", -1, risk=10, cost=1),
        trade("2026-02-01T09:00:00Z", 2, risk=20, cost=3),
        trade("2026-02-02T09:00:00Z", None, risk=10, cost=1),
    ]
    r = report(rows)
    dec, jan, feb = r["monthly"]
    assert dec["profit_factor"] == 2
    assert dec["profit_factor_r"] == 2
    assert dec["win_rate"] == 0.5
    assert dec["reward_risk"] == 2
    assert dec["expectancy_r"] == 0.5
    assert dec["net_pnl"] == 10 and dec["costs"] == 3
    assert dec["cost_breakdown"]["commission"] == 3
    assert (
        jan["profit_factor"] is None
        and jan["profit_factor_status"] == "NO_CLOSED_TRADES"
    )
    assert jan["win_rate"] is None and jan["costs"] == 0
    assert feb["profit_factor_status"] == "INCOMPLETE_NET_PNL"
    assert feb["net_r"] is None and feb["win_rate"] is None
    assert r["summary"]["net_r_per_month"] is None


def test_bootstrap_replacement_changes_total_r_and_preserves_rng_and_permutation():
    state = random.getstate()
    a = monte_carlo([-1, 1], seed=3, simulations=100)
    assert a == monte_carlo([-1, 1], seed=3, simulations=100)
    assert random.getstate() == state
    assert a["max_drawdown_r"]["max"] == 1  # old permutation method unchanged
    b = a["bootstrap"]
    assert b["method"] == "iid_trade_bootstrap_with_replacement"
    assert b["simulations_run"] == 100
    assert b["net_r"]["p05"] == -2 and b["net_r"]["p95"] == 2
    assert b["expectancy_r"]["p05"] == -1 and b["expectancy_r"]["p95"] == 1
    assert b["max_drawdown_r"]["p95"] == 2
    assert 0 < b["profit_factor_r_defined_draws"] < 100
    assert b["profit_factor_r"]["p05"] == 0


def test_bootstrap_reports_null_for_no_losses_and_missing_outcomes():
    a = monte_carlo([1, 2], seed=4, simulations=50)["bootstrap"]
    assert a["profit_factor_r"] is None and a["profit_factor_r_defined_draws"] == 0
    assert a["net_r"]["p05"] == 2 and a["net_r"]["p95"] == 4
    for inputs in ([], [1, None]):
        b = monte_carlo(inputs, seed=4, simulations=50)["bootstrap"]
        assert b["simulations_run"] == 0 and b["net_r"] is None
