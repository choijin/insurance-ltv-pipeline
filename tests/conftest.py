"""Shared Spark lifetime so tests always load the Delta extensions before Spark starts."""

import pytest


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    pytest.importorskip("pyspark")
    pytest.importorskip("delta")
    from insurance_ltv.ingestion.local import local_session

    session = local_session(tmp_path_factory.mktemp("spark-warehouse"))
    try:
        yield session
    finally:
        session.stop()
