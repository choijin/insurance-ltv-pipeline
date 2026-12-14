# Insurance LTV pipeline

Private, noncommercial study of contract renewals and underwriting value. The [data contract](docs/data_contract.md), [cohort waterfall](docs/cohort_waterfall.md) and [target decision](docs/label_decision.md) document the 105,555-row V2 study. Model fitting remains on hold pending reliable coverage, exposure and outcome maturity.

## Milestone 2 · Bronze

The [Bronze lesson](docs/milestone_2.md) explains the Delta transaction log, merge key and retry test. After verifying the original data, run the following command twice. The second run checks the existing snapshot without rewriting it.

    uv run --locked --group spark insurance-ltv ingest --local

The [ingestion package](src/insurance_ltv/ingestion) preserves the 30 original string fields with source metadata under the Git-ignored `artifacts/warehouse/bronze_portfolio/` directory. The first run requires access to Maven for Delta jars.

## What belongs where

All executable pipeline logic lives in [src/insurance_ltv](src/insurance_ltv). The CLI and Python callers use the same functions. The package imports without PySpark and needs a Spark session only for the distributed checks.

| Module | Responsibility |
| --- | --- |
| [fetch](src/insurance_ltv/fetch.py) and [source](src/insurance_ltv/source.py) | Verify original bytes, parse the source schema and check term keys. |
| [audit](src/insurance_ltv/audit.py) and [profile](src/insurance_ltv/profile.py) | Produce baseline controls and retrospective diagnostics. |
| [targets](src/insurance_ltv/targets.py) | Align terms within ID, assess coverage evidence, build risk intervals and screen exposure. |
| [investigate](src/insurance_ltv/investigate.py) | Reuse aligned histories across scenarios, reconcile totals and write aggregate reports. |
| [ltv](src/insurance_ltv/ltv.py) | Discount explicit valuation scenarios. |
| [spark](src/insurance_ltv/spark.py) | Run read-only Spark SQL and cohort comparisons. |
| [cli](src/insurance_ltv/cli.py) | Parse arguments and call the relevant module. |

The original root scripts are compatibility entry points. New code imports the package. The [portfolio notebook](notebooks/01_portfolio_eda.py) and [sensitivity notebook](notebooks/02_renewal_sensitivity.py) explore existing aggregate CSVs. Set `profiles_dir` to their directory. Running either notebook is optional. Keep all reusable logic and automated checks in the package and tests.

## Run locally

Use Python 3.12 and uv from the project root.

    uv sync --locked
    uv run --locked insurance-ltv audit
    uv run --locked insurance-ltv investigate
    uv run --locked python -m pytest -q

The default input is `data/`. The commands verify the [V2 source manifest](src/insurance_ltv/resources/sources.json) and fetch missing originals. An existing checksum mismatch stops the run. Keep raw data and credentials out of Git. The audit writes `audit.txt`. The investigation writes the waterfall and aggregate reports under `docs/`. The real-data test checks byte-for-byte regeneration.

For local Spark parity, use the optional dependency group. The test runs locally and uses the bundled Java runtime when `JAVA_HOME` is unset.

    uv run --locked --group spark python -m pytest -q

To inspect candidate datasets in memory, import the same modules used by the CLI.

```python
from insurance_ltv.source import parse_portfolio, read_raw
from insurance_ltv.targets import adjudicate, pp_scenario, survival_intervals

terms = adjudicate(parse_portfolio(read_raw()))
intervals = survival_intervals(terms)
scenario = pp_scenario(terms, assume_full_terms=True)
```

The loss scenario assumes one policy-year per supported complete annual span. Keep row-level results private.

## Leakage at renewal

The proposed decision date is 30 days before renewal. In 5,194 rows the stored termination is even later than the upcoming renewal. Historical claim counts and ratios stay constant within IDs despite annual claim activity. These fields can reveal outcomes or incorporate facts unavailable at scoring time. Use termination dates only to study outcomes and rebuild any history from dated information available by the decision. See the [evidence and exclusions](docs/data_contract.md#leakage-and-economics).

## Install independently

    uv build --wheel
    uv pip install dist/insurance_ltv_pipeline-0.1.0-py3-none-any.whl

In an environment containing the wheel, the CLI accepts explicit paths from any directory.

    insurance-ltv audit --data-dir /path/to/data --output /path/to/audit.txt
    insurance-ltv investigate --data-dir /path/to/data --output-dir /path/to/reports

The wheel includes [SQL](src/insurance_ltv/resources/audit.sql), source hashes and [reference cohort counts](src/insurance_ltv/resources/expected_cohorts.csv). The reference is a reviewed baseline. Regenerating reports never updates it. Tests compare it to [the computed counts](docs/profiles/parity.csv). No notebook, repository checkout or source data is bundled.

## Databricks Free Edition

Use a private catalog, schema and volume. Upload the unmodified portfolio CSV only. Install the wheel in the Spark environment. The entry point `insurance-ltv` accepts the following arguments for the read-only check.

    spark-check --csv-path "/Volumes/<private_catalog>/<private_schema>/<volume>/Motor vehicle insurance data.csv"

The CLI checks the path structure. Verify access permissions in the workspace. The [Spark module](src/insurance_ltv/spark.py) verifies the file hash, checks adjacent dates with SQL and processes complete ID histories in batches. Only aggregate counts return to the driver.

For a workspace write, the following wheel arguments target an existing private schema matching the volume. This creates or verifies its `bronze_portfolio` Delta table. Only local Spark and Delta have been tested. Workspace execution and MLflow remain pending.

    ingest --catalog <private_catalog> --schema <private_schema> --csv-path "/Volumes/<private_catalog>/<private_schema>/<volume>/Motor vehicle insurance data.csv"

## Source and license
Lledó, Josep and Pavía, Jose M. (2024). Dataset of an actual motor vehicle insurance portfolio. Mendeley Data, V2. https://doi.org/10.17632/5cxyb5fp4f.2
https://data.mendeley.com/datasets/5cxyb5fp4f/2
Original files unmodified, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ . Audit and derived counts are project work. Research article https://doi.org/10.1007/s13385-024-00398-0
Extension guide https://docs.databricks.com/aws/en/dev-tools/vscode-ext/configure
Free limits https://docs.databricks.com/aws/en/getting-started/free-edition-limitations
