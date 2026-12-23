# Generic SQL Analytics and Data Engineering Pipeline

A configuration-driven, dependency-free Python and SQL reference project. Ingest structured data from CSV or JSON Lines, enforce a data contract, load a relational warehouse, run reusable SQL analytics, and export reports. Business-specific rules and queries live outside the engine.

## Architecture

```mermaid
flowchart TD
    A[CSV or JSONL source] --> B[Configuration and data validation]
    B -->|Accepted| C[Typed staging table]
    B -->|Rejected| D[Data quality audit]
    C --> E[Curated SQLite table]
    E --> F[SQL analytics views]
    F --> G[CSV reports / ML datasets]
    E --> H[Run history]
```

The staging table contains accepted, **normalized** records from the latest successful ingestion. The curated table is updated by primary key or replaced, depending on configuration. Audit tables record run outcomes and rejected records. The source file itself is the raw layer; there is no immutable raw archive in this MVP.

## Quick start (macOS, Linux, Windows)

Use Python 3.10+ with SQLite 3.25+ (the included examples were tested with Python 3.12). No third-party packages or server are required.

```bash
python3 -m pipeline run --config configs/orders.json
python3 -m pipeline run --config configs/sensors.json
python3 -m pipeline export --config configs/orders.json
python3 -m pipeline export --config configs/sensors.json
python3 -m pipeline history --config configs/orders.json
python3 -m unittest discover -s tests -v
```

Both configurations use `warehouse.sqlite`, creating separate tables in the same file. Four report CSVs appear under `reports/`. The order example includes an intentionally invalid negative quantity. Expect six accepted and one rejected; the sensor example has five accepted and zero rejected.

If the SQLite command-line utility is installed:

```bash
sqlite3 warehouse.sqlite
```

```sql
.tables
SELECT * FROM monthly_revenue;
SELECT * FROM sensor_rolling ORDER BY sensor_id, observed_at;
SELECT dataset, status, accepted_rows, rejected_rows FROM pipeline_runs;
SELECT run_id, source_record, reason FROM pipeline_rejects;
```

Alternatively use any SQLite GUI or Python's built-in sqlite3.

## Repository structure

```
pipeline/
  __main__.py           # CLI: run, export, history
  core.py               # ingestion, validation, warehouse, audit, SQL views
configs/
  orders.json           # retail example
  sensors.json          # IoT example
data/
  orders.csv            # synthetic data
  sensors.jsonl         # synthetic data
sql/
  monthly_revenue.sql   # CTE, aggregation, LAG
  product_rank.sql      # DENSE_RANK
  sensor_summary.sql    # descriptive statistics
  sensor_rolling.sql    # rolling windows and differences
tests/
  test_pipeline.py      # functional and transactional tests
.github/workflows/
  tests.yml             # automated CI on pushes and PRs
```

## Reuse for another project

1. Place a CSV or JSON Lines file under data/.
2. Copy an example config to configs/new_project.json.
3. Set the source, unique destination table, columns, types, primary key, quality threshold, and load mode.
4. Put each analytics query in a separate SQL file containing a single SELECT or WITH ... SELECT statement. Register it by view name in the config. Views are created in the order listed; define upstream views first. SQL files and configs are trusted developer-authored inputs.
5. Run and export using the new config. No engine changes are needed for a new schema.

Example: computer vision experiment metrics:

```json
{
  "database": "../warehouse.sqlite",
  "table": "model_metrics",
  "source": {"format": "csv", "path": "../data/metrics.csv"},
  "primary_key": ["run_id", "epoch"],
  "load_mode": "upsert",
  "max_reject_ratio": 0,
  "columns": [
    {"name": "run_id", "type": "text"},
    {"name": "epoch", "type": "integer", "min": 0},
    {"name": "loss", "type": "real", "nullable": false, "min": 0},
    {"name": "accuracy", "type": "real", "min": 0, "max": 1}
  ],
  "views": {"model_summary": "../sql/model_summary.sql"}
}
```

```sql
SELECT run_id, MIN(loss) AS best_loss, MAX(accuracy) AS best_accuracy
FROM model_metrics
GROUP BY run_id
```

Paths are relative to the configuration file. The sample above is illustrative; create metrics.csv and model_summary.sql before running it.

### Configuration contract

| Setting | Description |
|---|---|
| database | SQLite file path |
| table | Unique curated table name; staging adds __staging |
| source | Object with format (csv/jsonl) and path |
| primary_key | One or more column names; non-null, unique |
| columns | Ordered definitions: name, type, nullable (default true), optional min, max, allowed |
| load_mode | upsert (default), or replace |
| strict_columns | Reject extra input keys; default true |
| max_reject_ratio | Maximum fraction of rejected source records; default 0 |
| allow_empty | Permit a load with zero accepted records; default false |
| store_rejected_payload | Store raw rejected values in database; default false |
| views | Map unique view names to SQL file paths |

Types: text, integer (signed 64-bit), real (finite), boolean, date (ISO format), datetime (ISO format, timezone required; converted to UTC). Blank values become NULL unless required. Booleans become 0/1; date and datetime values become canonical text. Bounds and allowed lists apply after conversion.

### Loading and reliability

- Upsert uses the configured primary key and updates non-key fields, so reprocessing the same input does not duplicate warehouse records. It does not remove absent records.
- Replace removes all existing destination rows and loads accepted source rows. Use only with a complete source snapshot and appropriate quality limits.
- Duplicate keys within an input are rejected after the first valid occurrence. Audit counts refer to source records, not the number of inserted vs updated rows.
- A rejected row is omitted from the staging table. When the rejection threshold is exceeded, the quality gate rolls back the entire transaction.
- Staging, warehouse updates, analytics views, and the successful audit outcome commit together. Errors roll back data changes and record failed run details and rejection reasons in a separate transaction.
- Schema drift is detected using physical column names, storage types, nullability and primary-key position. Logical type changes sharing the same SQLite storage type or changes to validation rules are not automatically migrated.
- SQL values are bound as parameters; identifiers are validated. Configs and SQL models must be controlled by trusted developers.
- Raw rejected payloads are not stored by default; reasons can still contain database or conversion details, so protect audit data.
- Export is a separate read-only operation and writes one CSV per configured view. Report rows have no guaranteed order unless explicitly queried with ORDER BY. Exports are intended for data analysis; sanitize untrusted text before opening it in spreadsheet software.

## Engineering roadmap

This is a local reference implementation, not a production-ready distributed platform. Limitations: SQLite's single-writer model, in-memory rejected-row collection, full source replay instead of watermarks/CDC, no API/database source adapters yet, no orchestration, no file-level checksums, no immutable raw storage, no schema migrations or separate staging/curated database schemas. A process kill can leave an audit run marked running; recover explicitly. Use distinct table and view names across configs sharing a warehouse, and do not configure them to overlap another dataset's staging table.

Possible extensions:
- PostgreSQL warehouse adapter (parameter binding and upsert dialect, migrations, connection pooling).
- Source plugins for PostgreSQL, HTTP APIs, Parquet, object storage and Kafka.
- Dimension/fact modeling, foreign keys, dbt transformations and schema tests.
- Watermark-based ingestion and change data capture.
- Prefect or Airflow scheduling, retries, dependency graph, run monitoring.
- Docker Compose, secrets management, and deployment.
- Benchmark large inputs with batched inserts; stream rejected records to durable quarantine.
- Analytics dashboard and Pandas/scikit-learn feature datasets; avoid temporal leakage in model features.
- C++ high-volume ingestion or preprocessing module only after measuring a real bottleneck.

## Portfolio value

Demonstrates Python, SQL, ETL, data modeling, quality rules, transactions, window functions, incremental upserts, reproducible reports, testing, CI, and configuration-driven software design. The two sample domains deliberately share the same pipeline implementation.
