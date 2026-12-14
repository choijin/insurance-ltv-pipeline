"""Optional local integration test. The workspace supplies its own Spark session."""

import os
import sys
from pathlib import Path

import pytest

from insurance_ltv.source import PORTFOLIO
from insurance_ltv.spark import run_checks, volume_file


def test_explicit_private_volume_name():
    path = f"/Volumes/learning/jin_ltv/input/{PORTFOLIO}"
    assert volume_file(path) == path
    for invalid in (
        "",
        "data/" + PORTFOLIO,
        path.replace("jin_ltv", "default"),
        path.replace("input", ".."),
        path.replace("learning", "*"),
    ):
        with pytest.raises(ValueError):
            volume_file(invalid)


def test_local_spark_on_verified_source(monkeypatch, tmp_path):
    pytest.importorskip("pyspark")
    path = (Path("data") / PORTFOLIO).resolve()
    if not path.is_file():
        pytest.skip("The local Spark check requires the V2 portfolio")
    if not os.environ.get("JAVA_HOME"):
        import jdk4py

        monkeypatch.setenv("JAVA_HOME", str(jdk4py.JAVA_HOME))
    from pyspark.sql import SparkSession

    monkeypatch.setenv("SPARK_LOCAL_IP", "127.0.0.1")
    monkeypatch.setenv("PYSPARK_PYTHON", sys.executable)
    spark = (
        SparkSession.builder.master("local[2]")
        .appName("ltv-parity")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.warehouse.dir", str(tmp_path))
        .getOrCreate()
    )
    try:
        results = run_checks(spark, str(path))
        assert results["rows"] == results["matched_cohort_rows"] == 105555
    finally:
        spark.stop()
