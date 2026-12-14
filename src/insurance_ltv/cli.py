"""Command-line entry point for the local study and read-only Spark checks."""

import argparse
import json
from pathlib import Path

from .audit import audit
from .fetch import verify
from .investigate import run as investigate


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="insurance-ltv")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser(
        "fetch", help="Verify V2 sources and fetch missing files"
    )
    audit_command = commands.add_parser(
        "audit", help="Write the baseline portfolio audit"
    )
    study = commands.add_parser(
        "investigate", help="Generate aggregate cohort and sensitivity reports"
    )
    for command in (fetch, audit_command, study):
        command.add_argument("--data-dir", type=Path, default=Path("data"))
    audit_command.add_argument("--output", type=Path, default=Path("audit.txt"))
    study.add_argument("--output-dir", type=Path, default=Path("docs"))
    spark_check = commands.add_parser(
        "spark-check", help="Check V2 in a private Unity Catalog volume"
    )
    spark_check.add_argument("--csv-path", required=True)
    args = parser.parse_args(argv)

    if args.command == "fetch":
        verify(args.data_dir)
        print("Verified all three source files.")
    elif args.command == "audit":
        audit(args.data_dir, args.output)
    elif args.command == "investigate":
        investigate(args.output_dir, data_dir=args.data_dir)
    elif args.command == "spark-check":
        from .spark import run_checks, volume_file

        csv_path = volume_file(args.csv_path)
        from pyspark.sql import SparkSession

        session = SparkSession.builder.getOrCreate()
        print(json.dumps(run_checks(session, csv_path), sort_keys=True))
