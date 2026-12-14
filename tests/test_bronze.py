"""Test the Bronze contract and replay against real local Delta storage."""

from pathlib import Path

import pytest

from insurance_ltv.fetch import source_hashes
from insurance_ltv.ingestion.bronze import (
    SOURCE_VERSION,
    TABLE,
    destination,
    ingest_local,
    ingest_portfolio,
    validate_snapshot,
)
from insurance_ltv.ingestion.portfolio import read_raw_portfolio
from insurance_ltv.source import COLUMNS, PORTFOLIO


@pytest.mark.parametrize(
    "catalog,schema",
    [
        ("", "private"),
        ("system", "private"),
        ("demo", "default"),
        ("demo", "other.table"),
        ("demo", "invalid`name"),
    ],
)
def test_unsafe_identifiers_rejected(catalog, schema):
    with pytest.raises(ValueError):
        destination(catalog, schema)


def test_refuse_cross_namespace_write_before_opening_source():
    with pytest.raises(ValueError, match="namespace"):
        ingest_portfolio(
            None,
            f"/Volumes/learning/other/raw/{PORTFOLIO}",
            catalog="learning",
            schema="private_ltv",
        )


def test_reject_wrong_checksum_before_delta_write(spark, tmp_path):
    (tmp_path / PORTFOLIO).write_text("modified")
    with pytest.raises(ValueError, match="unmodified"):
        ingest_local(spark, tmp_path, tmp_path / "warehouse")
    assert not (tmp_path / "warehouse" / TABLE).exists()


def test_reject_duplicate_and_missing_term_keys_and_schema_drift(spark):
    record = dict.fromkeys(COLUMNS, "1")
    record["Date_last_renewal"] = "01/01/2016"
    for records in ([record, record], [{**record, "ID": ""}]):
        with pytest.raises(ValueError, match="key"):
            validate_snapshot(spark.createDataFrame(records).select(*COLUMNS))
    with pytest.raises(ValueError, match="30 V2"):
        validate_snapshot(spark.createDataFrame([record]).drop("Premium"))


def test_delta_replay_preserves_every_field_and_first_timestamp(spark, tmp_path):
    data_dir = Path("data").resolve()
    path = data_dir / PORTFOLIO
    if not path.is_file():
        pytest.skip("Fetch the V2 portfolio for the Delta integration test")
    first = ingest_local(spark, data_dir, tmp_path)
    assert first["source_sha256"] == source_hashes()[PORTFOLIO]
    assert first["source_version"] == SOURCE_VERSION
    assert first["rows"] == 105555
    table = first["table"]
    first_version = spark.sql(f"DESCRIBE HISTORY {table} LIMIT 1").first().version
    original = (
        spark.read.format("delta")
        .option("versionAsOf", first_version)
        .load(str(tmp_path / TABLE))
    )

    replay = ingest_local(spark, data_dir, tmp_path)
    assert replay == first
    assert (
        spark.sql(f"DESCRIBE HISTORY {table} LIMIT 1").first().version == first_version
    )
    stored = spark.table(table)
    assert stored.count() == original.count() == 105555
    assert stored.exceptAll(original).isEmpty()
    assert (
        stored.select(*COLUMNS)
        .exceptAll(read_raw_portfolio(spark, str(path)))
        .isEmpty()
    )
    assert stored.where("Date_lapse = ''").count() == 70408
    assert stored.where("Type_fuel = 'NA'").count() == 1764
    assert stored.where("Length = 'NA'").count() == 10329
