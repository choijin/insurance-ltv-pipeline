"""CLI for the portfolio study, Bronze ingestion and Spark checks."""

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
    ingest = commands.add_parser(
        "ingest", help="Ingest the verified V2 file into Bronze Delta"
    )
    source = ingest.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--local", action="store_true", help="Use data/ and artifacts/ on this machine"
    )
    source.add_argument(
        "--csv-path", help="Full /Volumes/catalog/schema/volume/file path"
    )
    ingest.add_argument(
        "--catalog", help="Private destination catalog in the workspace"
    )
    ingest.add_argument("--schema", help="Private destination schema in the workspace")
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
    elif args.command == "ingest" and args.local:
        from .ingestion.bronze import ingest_local
        from .ingestion.local import local_session

        if args.catalog or args.schema:
            parser.error("--local uses its own isolated catalog and schema")
        warehouse = Path("artifacts/warehouse")
        session = local_session(warehouse)
        try:
            summary = ingest_local(session, Path("data"), warehouse)
        finally:
            session.stop()
        print(json.dumps(summary, sort_keys=True))
    else:
        from .ingestion.bronze import ingest_portfolio
        from .spark import run_checks, volume_file

        if args.command == "ingest" and not (args.catalog and args.schema):
            parser.error("Workspace ingestion requires --catalog and --schema")
        csv_path = volume_file(args.csv_path)
        from pyspark.sql import SparkSession

        session = SparkSession.builder.getOrCreate()
        if args.command == "ingest":
            summary = ingest_portfolio(
                session, csv_path, catalog=args.catalog, schema=args.schema
            )
        else:
            summary = run_checks(session, csv_path)
        print(json.dumps(summary, sort_keys=True))
