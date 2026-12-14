from importlib.resources import files
from pathlib import Path

import pandas as pd
import pytest

from insurance_ltv.cli import main
from insurance_ltv.fetch import source_hashes, verify
from insurance_ltv.investigate import SCENARIOS, run
from insurance_ltv.source import COLUMNS, parse_portfolio
from insurance_ltv.targets import STATES


def example():
    row = dict.fromkeys(COLUMNS, "1")
    row.update(
        Date_start_contract="04/11/2015",
        Date_last_renewal="04/11/2015",
        Date_next_renewal="04/11/2016",
        Date_lapse="",
        Date_birth="22/02/1980",
        Date_driving_licence="04/09/2001",
        Type_fuel="NA",
        Length="NA",
    )
    return pd.DataFrame([row])


def test_day_first_and_literal_missing_markers():
    raw = example()
    parsed = parse_portfolio(raw)
    assert parsed.loc[0, "Date_last_renewal"] == pd.Timestamp("2015-11-04")
    assert parsed[["Date_lapse", "Type_fuel", "Length"]].isna().all().all()
    assert raw.loc[0, "Length"] == "NA"


def test_bad_schema_date_or_key_rejected():
    raw = example()
    for frame in [
        raw.drop(columns="Lapse"),
        raw.assign(Date_lapse="31/02/2017"),
        raw.assign(Date_birth="02/3/2000"),
        raw.assign(ID="NA"),
        pd.concat([raw, raw]),
    ]:
        with pytest.raises(ValueError):
            parse_portfolio(frame)


def test_existing_checksum_mismatch_is_never_replaced(tmp_path):
    source_file = tmp_path / next(iter(source_hashes()))
    source_file.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        verify(tmp_path)
    assert source_file.read_bytes() == b"changed"


def test_audit_cli_accepts_explicit_paths_outside_the_project(tmp_path, monkeypatch):
    data_dir = Path("data").resolve()
    if not all((data_dir / name).is_file() for name in source_hashes()):
        pytest.skip("Local V2 source files required")
    expected = Path("audit.txt").read_bytes()
    monkeypatch.chdir(tmp_path)
    main(["audit", "--data-dir", str(data_dir), "--output", "reports/audit.txt"])
    assert (tmp_path / "reports/audit.txt").read_bytes() == expected
    assert not (tmp_path / "data").exists()


def test_pinned_portfolio_and_aggregate_reproducibility(tmp_path):
    if not all((Path("data") / name).is_file() for name in source_hashes()):
        pytest.skip("Run uv run --locked python fetch.py for the V2 integration test")
    run(tmp_path)
    profiles = tmp_path / "profiles"
    baseline = files("insurance_ltv").joinpath("resources", "expected_cohorts.csv")
    assert (profiles / "parity.csv").read_bytes() == baseline.read_bytes()
    summary = pd.read_csv(profiles / "sensitivity.csv")
    assert set(summary.scenario) == set(SCENARIOS)
    assert summary.groupby("scenario").rows.sum().eq(105555).all()
    assert summary[STATES].sum(axis=1).equals(summary.rows)
    assert (summary.midterm + summary.nonrenewal).equals(summary.confirmed_exit)
    assert (summary.at_boundary + summary.lead_exit).equals(summary.active_at_decision)
    assert (summary.renewal_events + summary.nonrenewal_events).equals(
        summary.at_boundary
    )
    history = pd.read_csv(profiles / "history.csv")
    transitions = pd.read_csv(profiles / "transitions.csv")
    calendar = pd.read_csv(profiles / "calendar.csv")
    assert history.IDs.sum() == 53502
    assert (
        history.rows.sum() == transitions.rows.sum() == calendar.starts.sum() == 105555
    )
    assert calendar.due.sum() == 105555
    assert (
        calendar.due_with_stop_row.sum()
        == transitions.next_starts_on_stop.sum()
        == 9455
    )
    assert calendar.starts_on_termination.sum() == 14432
    assert transitions.query("timing == 'at_start'").current_positive_cost.sum() == 57
    assert (
        summary.query("scenario == 'base' and due_year == 2019").at_boundary.sum() == 0
    )
    for generated in [tmp_path / "cohort_waterfall.md", *profiles.glob("*.csv")]:
        checked_in = Path("docs") / generated.relative_to(tmp_path)
        assert generated.read_bytes() == checked_in.read_bytes(), checked_in
