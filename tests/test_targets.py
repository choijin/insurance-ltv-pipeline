import numpy as np
import pandas as pd
import pytest

from insurance_ltv.targets import (
    Rules,
    adjudicate,
    adjudicate_history,
    pp_scenario,
    prepare_history,
    survival_intervals,
    tweedie_target,
)


def history(*starts, stop=None, costs=None):
    """Tiny hand-specified records for dates around an anniversary."""
    starts = pd.to_datetime(list(starts))
    costs = costs if costs is not None else [0.0] * len(starts)
    return pd.DataFrame(
        {
            "ID": 1,
            "Date_start_contract": starts.min(),
            "Date_last_renewal": starts,
            "Date_next_renewal": starts + pd.DateOffset(years=1),
            "Date_lapse": pd.Timestamp(stop) if stop else pd.NaT,
            "Cost_claims_year": costs,
            "N_claims_year": np.array(costs) > 0,
            "Lapse": 0,
        }
    )


START = "2016-01-01"
DUE = "2017-01-01"
NEXT = "2018-01-01"


def test_undated_row_needs_evidence_even_with_cost_or_customer_lapse():
    data = history(START, DUE, costs=[0, 300])
    data["Lapse"] = 7
    assert adjudicate(data).renewal_target.isna().all()
    assert adjudicate(data).iloc[0].reason == "unverified_successor"
    assert (
        adjudicate(data, Rules(cutoff="2017-12-31")).iloc[0].state == "right_censored"
    )
    assert (
        adjudicate(data, Rules(proof="scheduled_span")).iloc[0].reason == "assumed_span"
    )
    assert adjudicate(data.iloc[:1]).iloc[0].reason == "no_successor_or_exit"


def test_two_contiguous_anniversaries_support_zero_claims():
    data = history(START, DUE, NEXT).iloc[::-1]
    base = adjudicate(data)
    assert base.iloc[0].reason == "linked_anniversaries"
    assert adjudicate(data, Rules(proof="dated_only")).iloc[0].state == "ambiguous"
    assert not survival_intervals(base).event.any()
    pd.testing.assert_frame_equal(base, adjudicate(data.assign(Lapse=2)))


def test_retrospective_aggregates_do_not_change_risk_intervals():
    portfolio = history(START, DUE, NEXT, costs=[0, 0, 120])
    baseline = survival_intervals(adjudicate(portfolio))
    retrospective = portfolio.assign(
        N_claims_history=8,
        R_Claims_history=2.5,
        Max_products=3,
        Max_policies=5,
        Seniority=12,
        Value_vehicle=10000,
    )
    pd.testing.assert_frame_equal(
        baseline, survival_intervals(adjudicate(retrospective))
    )


def test_reusing_history_does_not_leak_future_stops_between_cutoffs():
    portfolio = history(START, DUE, NEXT, stop=NEXT)
    aligned = prepare_history(portfolio)
    later = adjudicate_history(aligned, Rules(cutoff=NEXT))
    earlier = adjudicate_history(aligned, Rules(cutoff="2017-12-31"))
    assert later.iloc[0].reason == "dated_successor"
    assert earlier.termination.isna().all()
    pd.testing.assert_frame_equal(
        earlier, adjudicate(portfolio, Rules(cutoff="2017-12-31"))
    )


def test_exact_boundary_clean_stub_is_exit_and_never_reenters():
    data = history(START, DUE, stop=DUE, costs=[123, 0])
    terms = adjudicate(data)
    assert terms.reason.tolist() == ["nonrenewal_stub", "zero_days"]
    assert terms.observed_days.tolist() == [366, 0]
    rows = survival_intervals(terms)
    assert rows.phase.tolist() == ["early", "lead", "renewal"]
    assert rows.event.tolist() == [0, 0, 1]
    assert rows.iloc[-1].as_of == pd.Timestamp("2016-12-02")
    assert rows.iloc[-1].tenure_years == 0
    assert not {"loss", "termination", "Lapse", "claims"}.intersection(rows.columns)


def test_terminal_boundary_and_equal_followup():
    data = history(START, stop=DUE)
    immature = adjudicate(data, Rules(cutoff="2017-12-31"))
    assert immature.iloc[0].state == "right_censored"
    assert survival_intervals(immature).empty
    assert adjudicate(data, Rules(cutoff=NEXT)).iloc[0].reason == "nonrenewal_terminal"
    assert adjudicate(data, Rules(require_exit_stub=True)).iloc[0].state == "ambiguous"


def test_claim_on_zero_days_quarantines_both_sides():
    data = history(START, DUE, stop=DUE, costs=[10, 100])
    terms = adjudicate(data)
    assert terms.reason.tolist() == ["conflicting_boundary", "zero_days_with_activity"]
    assert pp_scenario(terms, assume_full_terms=True).empty
    assert survival_intervals(terms).empty


@pytest.mark.parametrize(
    ("stop", "risk", "events"),
    [
        ("2016-12-02", "early_exit", [1]),
        ("2016-12-03", "lead_exit", [0, 1]),
        ("2016-12-31", "lead_exit", [0, 1]),
        (DUE, "at_boundary", [0, 0, 1]),
    ],
)
def test_last_month_risk_set(stop, risk, events):
    terms = adjudicate(history(START, stop=stop))
    assert terms.iloc[0].risk_reason == risk
    assert survival_intervals(terms).event.tolist() == events


def test_midterm_versus_next_day_and_prestart():
    assert adjudicate(history(START, stop="2016-04-01")).iloc[0].reason == "midterm"
    conflict = adjudicate(history(START, DUE, stop="2016-04-01"))
    assert conflict.reason.tolist() == ["row_after_midterm", "pre_start"]
    relaxed = adjudicate(
        history(START, DUE, stop="2016-04-01"), Rules(allow_midterm_stub=True)
    )
    assert relaxed.reason.tolist() == ["midterm", "pre_start"]
    assert relaxed.renewal_target.isna().all()
    renewal = adjudicate(history(START, DUE, stop="2017-01-02"))
    assert renewal.reason.tolist() == ["dated_successor", "midterm"]
    assert renewal.observed_days.tolist() == [366, 1]
    assert renewal.iloc[1].pp_reason == "partial"


def test_as_of_masking_and_symmetric_maturity():
    data = history(START, DUE, NEXT, stop=NEXT)
    masked = adjudicate(data, Rules(cutoff="2017-12-31"))
    original = adjudicate(history(START, DUE), Rules(cutoff="2017-12-31"))
    pd.testing.assert_frame_equal(masked.iloc[:2], original)
    assert masked.iloc[2].reason == "starts_after_cutoff"
    assert masked.iloc[0].reason == "successor_followup"
    assert adjudicate(data, Rules(cutoff=NEXT)).iloc[0].reason == "dated_successor"
    early = adjudicate(
        history(START, DUE, stop="2017-03-01"), Rules(cutoff="2017-05-01")
    )
    assert early.iloc[0].state == "confirmed_renewal"
    assert survival_intervals(early).empty


@pytest.mark.parametrize("off_cycle", ["2016-12-31", "2017-01-02"])
def test_gap_and_overlap(off_cycle):
    rows = adjudicate(history(START, off_cycle))
    assert rows.reason.eq("broken_history").all()
    assert rows.pp_reason.eq("broken_history").all()


def test_conflicting_dates_and_keys():
    data = history(START, DUE, stop=DUE)
    data.loc[1, "Date_lapse"] = pd.Timestamp("2017-03-01")
    assert adjudicate(data).state.eq("ambiguous").all()
    with pytest.raises(ValueError, match="Duplicate"):
        adjudicate(history(START, START))
    data.loc[0, "Date_next_renewal"] = pd.Timestamp("2016-06-01")
    assert adjudicate(data).iloc[0].reason == "invalid_schedule"


def test_no_cross_id_followup():
    a = history(START)
    b = history(DUE, NEXT).assign(ID=2)
    assert adjudicate(pd.concat([b, a])).iloc[0].reason == "no_successor_or_exit"


def test_loss_requires_explicit_scenario_and_lag():
    data = history(START, DUE, costs=[10, 0])
    terms = adjudicate(data, Rules(cutoff="2017-04-01"))
    with pytest.raises(ValueError, match="unverified"):
        pp_scenario(terms)
    result = pp_scenario(terms, assume_full_terms=True)
    assert result.pp.tolist() == [10]
    assert result.weight.tolist() == [1]
    assert (
        adjudicate(data, Rules(cutoff="2017-03-31")).iloc[0].pp_reason == "loss_delay"
    )
    data.loc[0, "Cost_claims_year"] = -20
    assert adjudicate(data).iloc[0].pp_reason == "invalid_loss"


def test_tweedie_conserves_aggregate_loss():
    loss = pd.Series([0, 100, 50])
    years = pd.Series([0.25, 1, 0.5])
    target = tweedie_target(loss, years)
    assert target.pp.tolist() == [0, 100, 100]
    assert (target.pp * target.weight).sum() == loss.sum()
    with pytest.raises(ValueError, match="keys"):
        tweedie_target(loss, years[::-1])


@pytest.mark.parametrize(
    ("loss", "years"), [(1, 0), (0, -1), (-1, 1), (float("nan"), 1), (1, float("inf"))]
)
def test_invalid_pp_denominators_and_reversals(loss, years):
    with pytest.raises(ValueError):
        tweedie_target(pd.Series([loss]), pd.Series([years]))
