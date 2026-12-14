"""Full-extract diagnostics. These aggregates include future information."""

import numpy as np
import pandas as pd


def _field_profile(raw: pd.DataFrame, portfolio: pd.DataFrame) -> pd.DataFrame:
    varying_ids = portfolio.groupby("ID").nunique(dropna=False).gt(1).sum()
    varying_ids["ID"] = 0
    return (
        pd.DataFrame(
            {
                "blank": raw.eq("").sum(),
                "literal_NA": raw.eq("NA").sum(),
                "typed_null": portfolio.isna().sum(),
                "distinct_nonnull": portfolio.nunique(),
                "IDs_varying": varying_ids,
            }
        )
        .rename_axis("field")
        .reset_index()
    )


def _history_profile(portfolio: pd.DataFrame) -> pd.DataFrame:
    by_contract = portfolio.groupby("ID")
    first_start = by_contract.Date_last_renewal.min()
    dated_rows = by_contract.Date_lapse.count()
    distinct_stops = by_contract.Date_lapse.nunique()
    contract_size = by_contract.size()
    histories = pd.DataFrame(
        {
            "first_start_year": first_start.dt.year,
            "any_cost": by_contract.Cost_claims_year.max().gt(0),
            "rows": contract_size,
            "multi_row": contract_size.gt(1),
            "varied_inception": by_contract.Date_start_contract.nunique().gt(1),
            "varied_risk": by_contract.Type_risk.nunique().gt(1),
            "multi_policy": by_contract.Policies_in_force.max().gt(1),
            "dated": dated_rows.gt(0),
            "repeated_stop": dated_rows.gt(distinct_stops),
            "conflicting_stops": distinct_stops.gt(1),
            "mixed_missing_stops": dated_rows.gt(0) & dated_rows.lt(contract_size),
            "history_below_sum": by_contract.N_claims_history.last().lt(
                by_contract.N_claims_year.sum()
            ),
            "left_truncated": by_contract.Date_start_contract.first().lt(first_start),
            "IDs": 1,
        }
    )
    return histories.groupby(["first_start_year", "any_cost"], as_index=False).sum()


def _quality_by_year(portfolio: pd.DataFrame, links: pd.DataFrame) -> pd.DataFrame:
    start = portfolio.Date_last_renewal
    due = portfolio.Date_next_renewal
    termination = portfolio.Date_lapse
    cost = portfolio.Cost_claims_year
    claim_count = portfolio.N_claims_year
    by_contract = portfolio.groupby("ID")
    annual_counts = by_contract.N_claims_year
    later_claim = annual_counts.transform("sum").gt(annual_counts.cumsum())
    days = (due - start).dt.days
    gap = (links.next_start - due).dt.days
    checks = pd.DataFrame(
        {
            "start_year": start.dt.year,
            "rows": 1,
            "days_365": days.eq(365),
            "days_366": days.eq(366),
            "non_anniversary": due.ne(start + pd.DateOffset(years=1)),
            "before_inception": portfolio.Date_start_contract.gt(start),
            "contiguous": links.on_due,
            "gap": gap.gt(0),
            "overlap": gap.lt(0),
            "positive_cost": cost.gt(0),
            "negative_cost": cost.lt(0),
            "negative_count": claim_count.lt(0),
            "history_decrease": by_contract.N_claims_history.diff().lt(0),
            "history_above_first_year_with_later_claim": (
                portfolio.Date_start_contract.eq(start)
                & portfolio.N_claims_history.gt(claim_count)
                & later_claim
            ),
            "positive_cost_zero_count": cost.gt(0) & claim_count.eq(0),
            "zero_cost_nonzero_count": cost.eq(0) & claim_count.ne(0),
            "positive_history_zero_current_later_claim": (
                portfolio.N_claims_history.gt(0) & claim_count.eq(0) & later_claim
            ),
            "no_fuel": portfolio.Type_fuel.isna(),
            "no_length": portfolio.Length.isna(),
            "nonpositive_premium": portfolio.Premium.le(0),
            "lapse_gt_one": portfolio.Lapse.gt(1),
            "lapse_no_date": portfolio.Lapse.gt(0) & termination.isna(),
            "date_zero_lapse": termination.notna() & portfolio.Lapse.eq(0),
            "termination_after_due": termination.gt(due),
            "termination_after_start": termination.gt(start),
            "later_starts_on_termination": links.later_at_stop,
            "later_cost_on_termination": links.cost_at_stop,
        }
    )
    return checks.groupby("start_year", as_index=False).sum()


def _term_links(portfolio: pd.DataFrame) -> pd.DataFrame:
    """Compare both the immediate successor and any later start on a stop date."""
    start = portfolio.Date_last_renewal
    due = portfolio.Date_next_renewal
    termination = portfolio.Date_lapse
    by_contract = portfolio.groupby("ID")
    next_start = by_contract.Date_last_renewal.shift(-1)
    start_keys = pd.MultiIndex.from_arrays([portfolio.ID, start])
    stop_keys = pd.MultiIndex.from_arrays([portfolio.ID, termination])
    starts_with_cost = start_keys[portfolio.Cost_claims_year.gt(0)]
    timing = np.select(
        [
            termination.isna(),
            termination.lt(start),
            termination.eq(start),
            termination.lt(due),
            termination.eq(due),
        ],
        ["undated", "pre_start", "at_start", "midterm", "at_due"],
        default="after_due",
    )
    return pd.DataFrame(
        {
            "timing": timing,
            "next_start": next_start,
            "next_cost": by_contract.Cost_claims_year.shift(-1),
            "on_due": next_start.eq(due),
            "later_at_stop": termination.gt(start) & stop_keys.isin(start_keys),
            "cost_at_stop": termination.gt(start) & stop_keys.isin(starts_with_cost),
        }
    )


def _transitions(portfolio: pd.DataFrame, links: pd.DataFrame) -> pd.DataFrame:
    next_at_stop = links.next_start.eq(portfolio.Date_lapse)
    transitions = pd.DataFrame(
        {
            "due_year": portfolio.Date_next_renewal.dt.year,
            "timing": links.timing,
            "any_cost_in_ID": portfolio.groupby("ID")
            .Cost_claims_year.transform("max")
            .gt(0),
            "rows": 1,
            "current_positive_cost": portfolio.Cost_claims_year.gt(0),
            "lapse_count_positive": portfolio.Lapse.gt(0),
            "next_row": links.next_start.notna(),
            "starts_on_due": links.on_due,
            "next_starts_on_stop": next_at_stop,
            "next_starts_on_stop_with_cost": next_at_stop & links.next_cost.gt(0),
            "any_later_starts_on_stop": links.later_at_stop,
            "positive_cost_on_later_stop_row": links.cost_at_stop,
        }
    )
    return transitions.groupby(
        ["due_year", "timing", "any_cost_in_ID"], as_index=False
    ).sum()


def _premium_by_duration(portfolio: pd.DataFrame, timing: pd.Series) -> pd.DataFrame:
    """Compare each amount to its prior term within ID, split by payment frequency."""
    duration = (portfolio.Date_lapse - portfolio.Date_last_renewal).dt.days
    duration_band = pd.cut(
        duration,
        [0, 30, 90, 180, 270, 366],
        labels=["01-30", "031-090", "091-180", "181-270", "271-366"],
    )
    premiums = pd.DataFrame(
        {
            "start_year": portfolio.Date_last_renewal.dt.year,
            "payment": portfolio.Payment,
            "timing": timing.where(
                timing.ne("midterm"), "mid_" + duration_band.astype(str)
            ),
            "amount": portfolio.Premium,
            "relative": portfolio.Premium / portfolio.groupby("ID").Premium.shift(),
        }
    )
    return premiums.groupby(["start_year", "payment", "timing"], as_index=False).agg(
        rows=("amount", "size"),
        median_eur=("amount", "median"),
        paired=("relative", "count"),
        median_ratio_to_prior=("relative", "median"),
    )


def _calendar(portfolio: pd.DataFrame, on_due: pd.Series) -> pd.DataFrame:
    start = portfolio.Date_last_renewal
    due = portfolio.Date_next_renewal
    termination = portfolio.Date_lapse
    months = pd.period_range(start.min(), max(due.max(), termination.max()), freq="M")
    events = {
        "starts": start,
        "starts_with_cost": start[portfolio.Cost_claims_year.gt(0)],
        "starts_on_termination": start[start.eq(termination)],
        "due": due,
        "due_with_next_row": due[on_due],
        "due_with_stop_row": due[on_due & termination.eq(due)],
        "termination_rows": termination,
        "distinct_ID_stop_pairs": termination[
            ~portfolio.duplicated(["ID", "Date_lapse"])
        ],
    }
    counts = {
        name: dates.dt.to_period("M").value_counts().reindex(months, fill_value=0)
        for name, dates in events.items()
    }
    return pd.DataFrame(counts).rename_axis("month").reset_index()


def profile(raw: pd.DataFrame, portfolio: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Produce aggregate diagnostics from raw strings and the sorted, typed portfolio."""
    links = _term_links(portfolio)
    return {
        "fields": _field_profile(raw, portfolio),
        "history": _history_profile(portfolio),
        "quality": _quality_by_year(portfolio, links),
        "transitions": _transitions(portfolio, links),
        "premium": _premium_by_duration(portfolio, links.timing),
        "calendar": _calendar(portfolio, links.on_due),
    }
