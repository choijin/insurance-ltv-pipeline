"""Retrospective outcomes for complete contract histories. Never use evidence as features."""

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Rules:
    cutoff: str = "2018-10-31"
    proof: Literal["corroborated", "dated_only", "scheduled_span"] = "corroborated"
    require_exit_stub: bool = False
    allow_midterm_stub: bool = False
    lead_days: int = 30
    loss_delay_days: int = 90

    def __post_init__(self):
        if self.proof not in {"corroborated", "dated_only", "scheduled_span"}:
            raise ValueError("Unknown evidence rule")
        if not 0 < self.lead_days < 365 or self.loss_delay_days < 0:
            raise ValueError("Invalid decision lead or loss delay")


TERM_COLUMNS = {
    "ID": "ID",
    "Date_start_contract": "inception",
    "Date_last_renewal": "start",
    "Date_next_renewal": "due",
    "Date_lapse": "termination",
    "N_claims_year": "claims",
    "Cost_claims_year": "loss",
}
STATES = ["confirmed_renewal", "confirmed_exit", "right_censored", "ambiguous"]


def prepare_history(portfolio: pd.DataFrame) -> pd.DataFrame:
    """Sort and align adjacent terms once, before varying study assumptions."""
    terms = portfolio[list(TERM_COLUMNS)].rename(columns=TERM_COLUMNS).copy()
    for column in ["inception", "start", "due", "termination"]:
        # Arrow date objects and all-NaT columns can infer different units.
        terms[column] = pd.to_datetime(terms[column], errors="raise").astype(
            "datetime64[ns]"
        )
    if terms[["ID", "inception", "start", "due"]].isna().any().any():
        raise ValueError("Missing ID or required dates")
    if terms.duplicated(["ID", "start"]).any():
        raise ValueError("Duplicate ID and term start")

    terms = terms.sort_values(["ID", "start"], ignore_index=True)
    one_year = pd.DateOffset(years=1)
    terms["annual"] = terms.due.eq(terms.start + one_year)
    terms["no_claim_activity"] = terms.loss.eq(0) & terms.claims.eq(0)
    terms["matures"] = terms.due + one_year
    terms["termination"] = terms.termination.where(terms.termination.le(terms.matures))

    by_contract = terms.groupby("ID", sort=False)
    previous = by_contract[["due", "inception", "termination"]].shift(1)
    adjacent_columns = [
        "start",
        "inception",
        "termination",
        "annual",
        "no_claim_activity",
    ]
    successor = by_contract[[*adjacent_columns, "due"]].shift(-1)
    second = by_contract[adjacent_columns].shift(-2)
    return pd.concat(
        [
            terms,
            previous.add_prefix("previous_"),
            successor.add_prefix("next_"),
            second.add_prefix("second_"),
        ],
        axis=1,
    )


def _coverage_evidence(history: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """Restrict each row's evidence to the cutoff and one year beyond its due date."""
    horizon = history.matures.clip(upper=cutoff)
    termination = history.termination.where(history.termination.le(horizon))
    previous_stop = history.previous_termination.where(
        history.previous_termination.le(cutoff)
    )
    next_stop = history.next_termination.where(history.next_termination.le(horizon))
    second_stop = history.second_termination.where(
        history.second_termination.le(horizon)
    )
    has_successor = history.next_start.le(horizon)
    has_second = history.second_start.le(horizon)
    contiguous = has_successor & history.next_start.eq(history.due)

    previous_conflict = history.previous_due.notna() & (
        history.previous_due.ne(history.start)
        | history.previous_inception.ne(history.inception)
        | (previous_stop.notna() & previous_stop.ne(termination))
    )
    successor_conflict = has_successor & (
        ~contiguous
        | ~history.next_annual.eq(True)
        | history.next_inception.ne(history.inception)
        | (next_stop.notna() & termination.notna() & next_stop.ne(termination))
    )
    # An administrative record may repeat a stop without adding any coverage.
    final_empty_row = contiguous & history.next_no_claim_activity.eq(True) & ~has_second
    positive_span = (
        contiguous
        & (next_stop.isna() | next_stop.gt(history.due))
        & (termination.isna() | termination.gt(history.due))
    )
    linked_anniversaries = (
        positive_span & has_second & history.second_start.eq(history.next_due)
    )
    second_conflict = has_second & (
        ~linked_anniversaries
        | history.second_inception.ne(history.inception)
        | ~history.second_annual.eq(True)
        | next_stop.lt(history.second_start)
        | second_stop.lt(history.second_start)
        | (next_stop.notna() & second_stop.ne(next_stop))
        | (
            second_stop.eq(history.second_start)
            & ~history.second_no_claim_activity.eq(True)
        )
    )
    return pd.DataFrame(
        {
            "termination": termination,
            "has_successor": has_successor,
            "broken_history": previous_conflict | successor_conflict,
            "exit_stub": final_empty_row & next_stop.eq(history.due),
            "midterm_stub": final_empty_row & next_stop.eq(termination),
            "midterm": termination.gt(history.start) & termination.lt(history.due),
            "at_due": termination.eq(history.due),
            "positive_span": positive_span,
            "dated_successor": positive_span
            & next_stop.gt(history.due)
            & next_stop.le(history.next_due),
            "linked_anniversaries": linked_anniversaries,
            "second_conflict": second_conflict,
        }
    )


def _classify_outcome(
    terms: pd.DataFrame, evidence: pd.DataFrame, rules: Rules
) -> None:
    """Apply mutually exclusive rules in priority order, keeping the first reason."""
    cutoff = pd.Timestamp(rules.cutoff)
    at_start = terms.termination.eq(terms.start)
    immature = terms.matures.gt(cutoff)
    unexplained_followup = evidence.has_successor & ~(
        rules.allow_midterm_stub & evidence.midterm_stub
    )
    cases = [
        (terms.start.gt(cutoff), "right_censored", "starts_after_cutoff"),
        (~terms.annual, "ambiguous", "invalid_schedule"),
        (terms.inception.gt(terms.start), "ambiguous", "before_inception"),
        (terms.termination.lt(terms.start), "ambiguous", "pre_start"),
        (at_start & ~terms.no_claim_activity, "ambiguous", "zero_days_with_activity"),
        (at_start, "ambiguous", "zero_days"),
        (evidence.broken_history, "ambiguous", "broken_history"),
        (evidence.midterm & unexplained_followup, "ambiguous", "row_after_midterm"),
        (evidence.midterm, "confirmed_exit", "midterm"),
        (terms.due.gt(cutoff), "right_censored", "due_after_cutoff"),
        (evidence.at_due & evidence.exit_stub, "confirmed_exit", "nonrenewal_stub"),
        (evidence.at_due & evidence.has_successor, "ambiguous", "conflicting_boundary"),
        (evidence.at_due & immature, "right_censored", "terminal_followup"),
        (evidence.at_due & rules.require_exit_stub, "ambiguous", "missing_exit_stub"),
        (evidence.at_due, "confirmed_exit", "nonrenewal_terminal"),
        (~evidence.has_successor, "ambiguous", "no_successor_or_exit"),
        (
            ~evidence.positive_span | evidence.second_conflict,
            "ambiguous",
            "conflicting_successor",
        ),
        (evidence.dated_successor, "confirmed_renewal", "dated_successor"),
        (
            evidence.linked_anniversaries & (rules.proof != "dated_only"),
            "confirmed_renewal",
            "linked_anniversaries",
        ),
        (
            evidence.positive_span & (rules.proof == "scheduled_span"),
            "confirmed_renewal",
            "assumed_span",
        ),
        (immature, "right_censored", "successor_followup"),
    ]
    conditions, states, reasons = zip(*cases)
    terms["state"] = np.select(conditions, states, default="ambiguous")
    terms["reason"] = np.select(conditions, reasons, default="unverified_successor")
    terms["midterm"] = terms.reason.eq("midterm")


def _assign_risk_set(terms: pd.DataFrame, cutoff: pd.Timestamp) -> None:
    """Stop at the first exit or unresolved boundary. Never restart at a stub."""
    stopped = terms.state.ne("confirmed_renewal")
    previous_stops = stopped.groupby(terms.ID).cumsum() - stopped.astype(int)
    cases = [
        (terms.state.eq("ambiguous"), "ambiguous"),
        (terms.matures.gt(cutoff), "immature"),
        (terms.state.eq("right_censored"), "censored"),
        (previous_stops.gt(0), "prior_stop"),
        (terms.midterm & terms.termination.le(terms.decision), "early_exit"),
        (terms.midterm, "lead_exit"),
    ]
    conditions, reasons = zip(*cases)
    terms["risk_reason"] = np.select(conditions, reasons, default="at_boundary")
    terms["renewal_target"] = (
        terms.state.eq("confirmed_renewal")
        .astype("Int8")
        .where(terms.risk_reason.eq("at_boundary"))
    )


def _screen_exposure(terms: pd.DataFrame, evidence: pd.DataFrame, rules: Rules) -> None:
    """Check the expiring span independently of the next term's renewal outcome."""
    cutoff = pd.Timestamp(rules.cutoff)
    observed_end = (
        terms.termination.fillna(terms.due).clip(upper=terms.due).clip(upper=cutoff)
    )
    terms["observed_days"] = (observed_end - terms.start).dt.days.clip(lower=0)
    terms["scheduled_days"] = (terms.due - terms.start).dt.days
    at_start = terms.termination.eq(terms.start)
    invalid_loss = (
        ~np.isfinite(terms.loss)
        | ~np.isfinite(terms.claims)
        | terms.loss.lt(0)
        | terms.claims.lt(0)
        | (terms.claims.eq(0) & terms.loss.gt(0))
    )
    supported_exit = evidence.at_due & (~evidence.has_successor | evidence.exit_stub)
    reporting_date = terms.due + pd.Timedelta(days=rules.loss_delay_days)
    cases = [
        (terms.start.gt(cutoff), "outside"),
        (terms.termination.lt(terms.start), "pre_start"),
        (at_start & ~terms.no_claim_activity, "zero_days_with_activity"),
        (at_start, "zero_days"),
        (
            ~terms.annual | terms.inception.gt(terms.start) | evidence.broken_history,
            "broken_history",
        ),
        (invalid_loss, "invalid_loss"),
        (evidence.midterm, "partial"),
        (terms.due.gt(cutoff), "open"),
        (~(evidence.positive_span | supported_exit), "unverified_end"),
        (reporting_date.gt(cutoff), "loss_delay"),
    ]
    conditions, reasons = zip(*cases)
    terms["pp_reason"] = np.select(conditions, reasons, default="full_term_scenario")


def adjudicate_history(history: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Apply one scenario to the aligned history without modifying it."""
    cutoff = pd.Timestamp(rules.cutoff)
    evidence = _coverage_evidence(history, cutoff)
    terms = history[[*TERM_COLUMNS.values(), "annual", "no_claim_activity"]].copy()
    terms["termination"] = evidence.termination
    terms["decision"] = terms.due - pd.Timedelta(days=rules.lead_days)
    terms["matures"] = history.matures
    _classify_outcome(terms, evidence, rules)
    _assign_risk_set(terms, cutoff)
    _screen_exposure(terms, evidence, rules)
    return terms.drop(columns=["annual", "no_claim_activity"])


def adjudicate(data: pd.DataFrame, rules: Rules = Rules()) -> pd.DataFrame:
    """Return one assessment per input term. Supply complete histories for each ID."""
    return adjudicate_history(prepare_history(data), rules)


def survival_intervals(terms: pd.DataFrame) -> pd.DataFrame:
    """Observed discrete hazards. An exit removes all later phases of that spell."""
    risk = terms.risk_reason
    at_boundary = risk.eq("at_boundary")
    in_lead = at_boundary | risk.eq("lead_exit")
    phases = [
        (
            "early",
            in_lead | risk.eq("early_exit"),
            "start",
            "decision",
            risk.eq("early_exit"),
        ),
        ("lead", in_lead, "decision", "due", risk.eq("lead_exit")),
        ("renewal", at_boundary, "decision", "due", terms.renewal_target.eq(0)),
    ]
    intervals = []
    for phase, included, score_date, end_date, exit_event in phases:
        interval = terms.loc[included, ["ID", "start", "due", "matures"]].copy()
        interval["phase"] = phase
        interval["as_of"] = terms.loc[included, score_date]
        interval["interval_start"] = (
            interval.due if phase == "renewal" else interval.as_of
        )
        interval["interval_end"] = terms.loc[included, end_date]
        interval["event"] = exit_event.loc[included].astype(int)
        inception = terms.loc[included, "inception"]
        before_anniversary = (interval.as_of.dt.month * 100 + interval.as_of.dt.day) < (
            inception.dt.month * 100 + inception.dt.day
        )
        interval["tenure_years"] = (
            interval.as_of.dt.year - inception.dt.year - before_anniversary.astype(int)
        )
        intervals.append(interval)
    return pd.concat(intervals, ignore_index=True)


def tweedie_target(loss: pd.Series, policy_years: pd.Series) -> pd.DataFrame:
    """Use only aligned, validated earned years or explicit scenario inputs."""
    if not loss.index.equals(policy_years.index) or not loss.index.is_unique:
        raise ValueError("Loss and exposure keys must match one-to-one")
    valid_loss = np.isfinite(loss) & loss.ge(0)
    valid_exposure = np.isfinite(policy_years) & policy_years.gt(0)
    if not (valid_loss & valid_exposure).fillna(False).all():
        raise ValueError("Expected nonnegative loss and strictly positive exposure")
    return pd.DataFrame({"pp": loss / policy_years, "weight": policy_years})


def pp_scenario(
    terms: pd.DataFrame, *, assume_full_terms: bool = False
) -> pd.DataFrame:
    """Hypothetical one policy-year per supported annual term. V2 lacks an earned ledger."""
    if not assume_full_terms:
        raise ValueError(
            "Earned exposure unverified. Set assume_full_terms=True for a scenario."
        )
    eligible = terms.loc[terms.pp_reason.eq("full_term_scenario")]
    full_year = eligible.scheduled_days.isin([365, 366]) & eligible.observed_days.eq(
        eligible.scheduled_days
    )
    if not full_year.all():
        raise ValueError("Expected complete annual spans")
    policy_years = eligible.observed_days / eligible.scheduled_days
    return eligible[["ID", "start", "due"]].join(
        tweedie_target(eligible.loss, policy_years)
    )
