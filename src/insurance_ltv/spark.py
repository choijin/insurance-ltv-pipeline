"""Read-only Spark checks. No workspace configuration or Spark session at import."""

import csv
import re
from importlib.resources import files

from .fetch import source_hashes
from .source import COLUMNS, EXPECTED_IDS, EXPECTED_ROWS, PORTFOLIO
from .targets import TERM_COLUMNS, adjudicate

RESOURCES = files("insurance_ltv").joinpath("resources")
PARITY_KEYS = ["due_year", "state", "reason", "risk_reason", "pp_reason"]


def volume_file(csv_path: str) -> str:
    """Require the explicit catalog/schema/volume/file form. No path globs."""
    match = re.fullmatch(
        r"/Volumes/([\w-]+)/([\w-]+)/([\w-]+)/" + re.escape(PORTFOLIO), csv_path
    )
    if (
        not match
        or match[1].lower() in {"samples", "system"}
        or match[2].lower() in {"default", "information_schema"}
    ):
        raise ValueError(
            "Select the original portfolio in a private /Volumes/catalog/schema/volume/ path"
        )
    return csv_path


def read_verified(spark, path: str):
    """Verify original bytes inside Spark before parsing any rows."""
    expected = source_hashes()[PORTFOLIO]
    hashes = (
        spark.read.format("binaryFile")
        .load(path)
        .selectExpr("sha2(content, 256) AS digest")
        .collect()
    )
    if len(hashes) != 1 or hashes[0].digest != expected:
        raise ValueError("Expected one unmodified V2 portfolio")
    raw = spark.read.options(
        header=True, sep=";", mode="FAILFAST", inferSchema=False
    ).csv(path)
    if raw.columns != COLUMNS:
        raise ValueError("Unexpected portfolio header")
    return raw.selectExpr(
        "cast(ID as bigint) AS ID",
        *[
            f"to_date(nullif({column}, 'NA'), 'dd/MM/yyyy') AS {column}"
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
