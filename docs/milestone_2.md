# Milestone 2 · From a CSV to an auditable Delta table

## Lesson 1 · Bronze ingestion

**Goal** — If a job succeeds and the caller loses the response, running the job again must leave the same data behind. This property is called idempotency.

A CSV gives us the original values. Keeping its checksum lets us verify the exact bytes. A Delta table stores records in data files and maintains a transaction log describing which files belong to each committed version. That lets a reader see a consistent version while a writer prepares another. A successful append repeated twice can still double the data. The pipeline must supply the identity and retry rules.

### Follow one term

Imagine contract 42 has terms starting on 01/04/2016 and 01/04/2017. Those are two observations. A retry of the same file should still leave two. This miniature example illustrates the key. The integration tests use the real portfolio.

| Field | Why keep it |
| --- | --- |
| `source_sha256` | Distinguishes exact input bytes, even when a filename is reused. |
| `ID` | Identifies the policyholder–product history within this release. |
| `Date_last_renewal` | Distinguishes terms within that history. |

Together these form the Bronze merge key. Keep `ingested_at` out of the key because a retry starts at a different time. `source_version` identifies the publisher's V2 release. The Delta table version counts storage commits. The two version numbers describe different things.

### Trace the code

1. [Read the original](../src/insurance_ltv/ingestion/portfolio.py). Verify one file against the packaged SHA-256, then check the 30-field header. Preserve strings, including `NA` and empty fields. Treat the input as immutable throughout the read. The original file remains the byte-level source of truth.
2. [Check the keys](../src/insurance_ltv/ingestion/bronze.py). Reject blank or repeated keys before writing. The V2 controls require 105,555 rows and 53,502 IDs. A merge alone cannot remove duplicates already present in an incoming batch.
3. Add the original filename, hash, release and ingestion timestamp. Create or verify the append-only Delta table. An [insert-only MERGE](https://docs.databricks.com/aws/en/delta/merge) adds previously unseen terms. Matched records keep their original values.
4. A previously seen file skips the write. Compare the row count and all 30 source fields with `exceptAll`, which preserves duplicate counts. Verify that the file has a single ingestion timestamp. A changed or incomplete snapshot raises an error. Reconciliation detects a mismatch after a commit and does not roll that commit back.

This small demo assumes one writer. Schedule serial runs. A different checksum fails until a new source version is explicitly reviewed. Additional releases would also require a review of the key and control totals.

### Try it locally

From the project root, use Python 3.12 and the pinned optional Spark dependencies. The first local run resolves the [compatible Delta and Spark libraries](https://docs.delta.io/releases/) and JVM jars. Run `fetch` only if the original files are missing.

```sh
uv run --locked insurance-ltv fetch
uv run --locked --group spark insurance-ltv ingest --local
uv run --locked --group spark insurance-ltv ingest --local
uv run --locked --group spark python -m pytest -q tests/test_bronze.py
```

Check that both summaries show 105,555 rows, the same SHA-256 and the same timestamp. Inspect the filenames under `artifacts/warehouse/bronze_portfolio/_delta_log/` to see the committed versions. The [integration test](../tests/test_bronze.py) also reads the original Delta version and compares the replay against it. Do not edit transaction files or commit the warehouse.

**Check your understanding.** What would happen if we keyed the merge on ID alone? Different anniversaries would compete for the same record. What if we included ingestion time? Every retry could look like a new batch.

### Next lessons

| Layer | Build | Acceptance check |
| --- | --- | --- |
| Bronze | One immutable snapshot of the original portfolio | Correct inputs, original fields and identical retries |
| Silver | Typed contract terms, eligibility, outcomes and quarantine reasons | Reconcile the [Milestone 1 waterfall](cohort_waterfall.md), including the 57 zero-day rows with positive cost |
| Gold | Feature snapshots at the decision date and a separate outcome table | Changes to future observations must leave earlier features unchanged |

Keep the claim-type sample separate. Scoring and model monitoring come later, after validation of the targets.

## How the project should grow

Keep executable code in `src/insurance_ltv/`. The package CLI owns argument parsing. A notebook can explore a report, and no job needs to run a notebook.

- `ingestion/` owns the Spark reader, Bronze writer and optional local runtime. Local execution uses an isolated catalog namespace. Workspace execution uses an explicit private catalog and schema.
- Keep contract and target rules separate from model features. Move related modules into `contracts/` as Silver takes shape. Create `features/` when there are decision-time features to build.
- Add `training/`, `inference/` and `monitoring/` when those stages exist. The small valuation function can stay in `ltv.py` until it needs companion modules.
- Put Databricks job definitions in root-level `resources/` alongside `databricks.yml` when deploying a job. The existing package-level `resources/` ships SQL and pinned inputs for validation inside the wheel. Use one CLI instead of duplicating each stage in `scripts/`.
