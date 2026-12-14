"""Insert-only Delta ingestion of the original V2 portfolio."""

import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from ..fetch import source_hashes
from ..source import COLUMNS, EXPECTED_IDS, EXPECTED_ROWS, PORTFOLIO
from .portfolio import read_raw_portfolio, volume_file

SOURCE_VERSION = "5cxyb5fp4f.2"
TABLE = "bronze_portfolio"


def destination(catalog: str, schema: str) -> str:
    """Build an explicit table name. Workspace permissions determine actual privacy."""
    if not all(
        re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", part) for part in (catalog, schema)
    ):
        raise ValueError("Use explicit catalog and schema identifiers")
    if catalog.lower() in {"system", "samples", "hive_metastore"} or schema.lower() in {
        "default",
        "information_schema",
    }:
        raise ValueError("Use a private catalog and schema")
    return f"`{catalog}`.`{schema}`.`{TABLE}`"


def validate_snapshot(rows) -> int:
    """Reject ambiguous keys before a merge can duplicate or silently discard records."""
    if rows.dtypes != [(name, "string") for name in COLUMNS]:
        raise ValueError("Expected the 30 V2 fields as strings")
    totals = rows.selectExpr(
        "count(*) AS records",
        "count(DISTINCT ID) AS ids",
        "count(DISTINCT ID, Date_last_renewal) AS term_keys",
        "count_if(trim(ID) IN ('', 'NA') OR trim(Date_last_renewal) IN ('', 'NA')) AS invalid",
    ).first()
    if totals.invalid or totals.term_keys != totals.records:
        raise ValueError("Missing or duplicate contract-term key")
    if totals.records != EXPECTED_ROWS or totals.ids != EXPECTED_IDS:
        raise ValueError("Unexpected V2 portfolio totals")
    return totals.records


def ingest_portfolio(spark, csv_path: str, *, catalog: str, schema: str) -> dict:
    """Ingest from the same private Unity Catalog namespace as the target table."""
    table = destination(catalog, schema)
    if volume_file(csv_path).split("/")[2:4] != [catalog, schema]:
        raise ValueError("Source volume and Bronze destination must share a namespace")
    return _ingest(spark, csv_path, table)


def ingest_local(spark, data_dir: Path, warehouse: Path) -> dict:
    """Register a persistent local Delta directory in the session's private test schema."""
    table = destination("spark_catalog", "insurance_ltv_local")
    spark.sql("CREATE SCHEMA IF NOT EXISTS spark_catalog.insurance_ltv_local")
    location = (warehouse / TABLE).resolve().as_uri()
    return _ingest(spark, str((data_dir / PORTFOLIO).resolve()), table, location)


def _ensure_table(spark, table: str, incoming, location: str | None) -> None:
    columns = ", ".join(f"`{name}` {kind}" for name, kind in incoming.dtypes)
    local_path = f"LOCATION '{location}'" if location else ""
    spark.sql(f"""
        CREATE TABLE IF NOT EXISTS {table} ({columns})
        USING DELTA {local_path}
        TBLPROPERTIES ('delta.appendOnly' = 'true')
    """)
    if spark.table(table).dtypes != incoming.dtypes:
        raise ValueError("Existing Bronze schema differs from the source contract")
    details = spark.sql(f"DESCRIBE DETAIL {table}").first()
    if (
        details.format != "delta"
        or details.properties.get("delta.appendOnly") != "true"
    ):
        raise ValueError("Bronze requires an append-only Delta table")
    if (
        location
        and Path(unquote(urlparse(details.location).path)).resolve().as_uri()
        != location
    ):
        raise ValueError("Local table already points to a different warehouse")


def _ingest(spark, csv_path: str, table: str, location: str | None = None) -> dict:
    from pyspark.sql import functions as F

    raw = read_raw_portfolio(spark, csv_path)
    row_count = validate_snapshot(raw)
    digest = source_hashes()[PORTFOLIO]
    incoming = raw.select(
        "*",
        F.lit(PORTFOLIO).alias("source_filename"),
        F.lit(digest).alias("source_sha256"),
        F.lit(SOURCE_VERSION).alias("source_version"),
        F.current_timestamp().alias("ingested_at"),
    )
    _ensure_table(spark, table, incoming, location)
    same_file = F.col("source_sha256") == digest
    existing = spark.table(table).where(same_file)
    if existing.isEmpty():
        _insert_new_terms(spark, table, incoming)

    # A pinned file is one complete snapshot. Fail closed on partial or changed data.
    snapshot = spark.table(table).where(same_file)
    stored = snapshot.select(*COLUMNS)
    if stored.count() != row_count or not stored.exceptAll(raw).isEmpty():
        raise ValueError("Bronze snapshot differs from the verified portfolio")
    metadata = (
        snapshot.selectExpr(
            "source_filename",
            "source_version",
            "unix_micros(ingested_at) AS timestamp_us",
        )
        .distinct()
        .take(2)
    )
    if (
        len(metadata) != 1
        or metadata[0].source_filename != PORTFOLIO
        or metadata[0].source_version != SOURCE_VERSION
        or metadata[0].timestamp_us is None
    ):
        raise ValueError("Inconsistent metadata for Bronze snapshot")
    ingested_at = datetime.fromtimestamp(metadata[0].timestamp_us / 1_000_000, UTC)
    return {
        "table": table,
        "source_sha256": digest,
        "source_version": SOURCE_VERSION,
        "rows": row_count,
        "ingested_at": ingested_at.isoformat(),
    }


def _insert_new_terms(spark, table: str, incoming) -> None:
    # No matched action. Replaying a file must preserve every original ingest timestamp.
    spark.sql(
        f"""
        MERGE INTO {table} AS stored
        USING {{batch}} AS incoming
        ON stored.source_sha256 = incoming.source_sha256
           AND stored.ID = incoming.ID
           AND stored.Date_last_renewal = incoming.Date_last_renewal
        WHEN NOT MATCHED THEN INSERT *
    """,
        batch=incoming,
    )
