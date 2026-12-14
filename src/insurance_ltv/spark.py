"""Read-only Spark checks. No workspace configuration or Spark session at import."""

import csv
from importlib.resources import files

from .ingestion.portfolio import read_raw_portfolio, volume_file
from .source import EXPECTED_IDS, EXPECTED_ROWS
from .targets import TERM_COLUMNS, adjudicate

__all__ = ["check_audit", "check_cohorts", "read_verified", "run_checks", "volume_file"]

RESOURCES = files("insurance_ltv").joinpath("resources")
PARITY_KEYS = ["due_year", "state", "reason", "risk_reason", "pp_reason"]


def read_verified(spark, path: str):
    """Project only the typed fields needed for the read-only checks."""
    raw = read_raw_portfolio(spark, path)
    return raw.selectExpr(
        "cast(ID as bigint) AS ID",
        *[
            f"to_date(nullif(nullif({column}, 'NA'), ''), 'dd/MM/yyyy') AS {column}"
            for column in TERM_COLUMNS
            if column.startswith("Date_")
        ],
        "cast(Lapse as int) AS Lapse",
        "cast(N_claims_year as int) AS N_claims_year",
        "cast(Cost_claims_year as double) AS Cost_claims_year",
        "cast(Premium as double) AS Premium",
    )


def check_audit(spark, portfolio):
    """Independent SQL window check of both current rows and their successors."""
    sql = RESOURCES.joinpath("audit.sql").read_text(encoding="utf-8")
    actual = spark.sql(sql, portfolio=portfolio).first().asDict()
    expected = {
        "rows": EXPECTED_ROWS,
        "ids": EXPECTED_IDS,
        "keys": EXPECTED_ROWS,
        "multiple": 1540,
        "zero_with_date": 15975,
        "pre_start": 404,
        "same_day": 14432,
        "same_day_cost": 57,
        "future_stop": 5194,
        "boundary_row": 9455,
        "nonpositive_premium": 0,
        "negative_loss": 0,
    }
    if actual != expected:
        raise ValueError(f"V2 audit failed {actual}")
    return actual


def _classify_group(frame):
    """A hash bucket contains whole IDs. Sort within each group in adjudicate."""
    outcomes = adjudicate(frame)
    outcomes["due_year"] = outcomes.due.dt.year
    return outcomes[PARITY_KEYS]


def check_cohorts(portfolio):
    from pyspark.sql import functions as F

    # Batch many short histories per Python call. Never split an ID across batches.
    buckets = portfolio.select(*TERM_COLUMNS).withColumn(
        "bucket", F.pmod(F.hash("ID"), F.lit(32))
    )
    outcomes = buckets.groupBy("bucket").applyInPandas(
        _classify_group,
        schema="due_year int, state string, reason string, risk_reason string, pp_reason string",
    )
    # Only aggregate counts cross the driver boundary.
    result = {}
    for row in outcomes.groupBy(*PARITY_KEYS).count().collect():
        result[tuple(str(row[key]) for key in PARITY_KEYS)] = row["count"]
    with RESOURCES.joinpath("expected_cohorts.csv").open(
        encoding="utf-8"
    ) as reference_file:
        reference = {
            tuple(row[key] for key in PARITY_KEYS): int(row["rows"])
            for row in csv.DictReader(reference_file)
        }
    if result != reference or sum(result.values()) != EXPECTED_ROWS:
        differences = set(result.items()) ^ set(reference.items())
        raise ValueError(
            f"Local and Spark cohort counts differ {sorted(differences)[:5]}"
        )
    return sum(result.values())


def run_checks(spark, csv_path: str) -> dict[str, int]:
    """Run read-only checks in the caller's Spark session on a single verified file."""
    portfolio = read_verified(spark, csv_path)
    audit = check_audit(spark, portfolio)
    return {**audit, "matched_cohort_rows": check_cohorts(portfolio)}
