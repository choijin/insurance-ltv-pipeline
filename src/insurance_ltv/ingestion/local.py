"""Local Spark and Delta for the learning project. Never configure a workspace session."""

import os
import sys
from pathlib import Path


def local_session(warehouse: Path):
    """Use the optional uv spark group and bind the JVM to loopback."""
    from delta import configure_spark_with_delta_pip
    from pyspark.sql import SparkSession

    if not os.environ.get("JAVA_HOME"):
        import jdk4py

        os.environ["JAVA_HOME"] = str(jdk4py.JAVA_HOME)
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    os.environ["PYSPARK_PYTHON"] = sys.executable
    builder = (
        SparkSession.builder.master("local[2]")
        .appName("insurance-ltv-local")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.warehouse.dir", str(warehouse.resolve()))
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.databricks.delta.snapshotPartitions", "2")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .config("spark.jars.repositories", "https://repo.maven.apache.org/maven2")
    )
    return configure_spark_with_delta_pip(builder).getOrCreate()
