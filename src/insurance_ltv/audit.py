"""Local V2 controls and the human-readable baseline audit."""

from pathlib import Path

import pandas as pd

from .source import parse_portfolio, read_raw, validate_portfolio_size


def audit_report(portfolio: pd.DataFrame) -> str:
    """Summarize a typed portfolio sorted by ID and term start."""
    start = portfolio.Date_last_renewal
    due = portfolio.Date_next_renewal
    termination = portfolio.Date_lapse
    next_start = portfolio.groupby("ID").Date_last_renewal.shift(-1)
    checks = {
        "rows": len(portfolio),
        "fields": len(portfolio.columns),
        "IDs": portfolio.ID.nunique(),
        "duplicate ID and term start": portfolio.duplicated(
            ["ID", "Date_last_renewal"]
        ).sum(),
        "null ID": portfolio.ID.isna().sum(),
        "nonpositive premium": portfolio.Premium.le(0).sum(),
        "negative claims": portfolio.Cost_claims_year.lt(0).sum(),
        "Lapse above one": portfolio.Lapse.gt(1).sum(),
        "zero Lapse with date": (portfolio.Lapse.eq(0) & termination.notna()).sum(),
        "lapse before start": termination.lt(start).sum(),
        "lapse at start": termination.eq(start).sum(),
        "lapse at start with positive claims": (
            termination.eq(start) & portfolio.Cost_claims_year.gt(0)
        ).sum(),
        "lapse after scheduled end": termination.gt(due).sum(),
        "lapse at end with following record": (
            termination.eq(due) & next_start.eq(due)
        ).sum(),
    }
    counts = pd.crosstab(portfolio.Lapse, termination.notna())
    lines = [f"{name}: {value}" for name, value in checks.items()]
    # Pandas pads the table headers to the width of the final column.
    lines.extend(line.rstrip() for line in counts.to_string().splitlines())
    return "\n".join(lines) + "\n"


def audit(data_dir: Path = Path("data"), output: Path = Path("audit.txt")) -> None:
    portfolio = parse_portfolio(read_raw(data_dir))
    validate_portfolio_size(portfolio)
    report = audit_report(portfolio)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8")
    print(report, end="")
