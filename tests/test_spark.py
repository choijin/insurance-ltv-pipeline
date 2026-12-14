"""Optional local integration test. The workspace supplies its own Spark session."""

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


def test_local_spark_on_verified_source(spark):
    path = (Path("data") / PORTFOLIO).resolve()
    if not path.is_file():
        pytest.skip("The local Spark check requires the V2 portfolio")
    results = run_checks(spark, str(path))
    assert results["rows"] == results["matched_cohort_rows"] == 105555
