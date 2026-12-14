"""The V2 Spark reader is shared by Bronze ingestion and the read-only audit."""

import re

from ..fetch import source_hashes
from ..source import COLUMNS, PORTFOLIO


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


def read_raw_portfolio(spark, path: str):
    """Verify original bytes inside Spark before parsing any rows."""
    from pyspark.sql import functions as F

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
    # Spark reads empty CSV cells as nulls. V2 distinguishes blanks from literal NA.
    return raw.select(
        *[F.coalesce(F.col(name), F.lit("")).alias(name) for name in COLUMNS]
    )
