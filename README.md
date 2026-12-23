# Generic SQL Analytics Pipeline

A lightweight, reusable Python pipeline for loading structured data into a relational database, executing SQL analytics, and returning results as pandas DataFrames for further analysis, visualization, and machine learning.

## Overview

The goal of this project is to simplify common data engineering and SQL analytics workflows while keeping database operations and business logic separate from Python application code.

The initial implementation used Python's built-in SQLite3 library for schema validation, staging, data ingestion, and auditing. The streamlined version uses pandas and SQLAlchemy to reduce code complexity and make analytical workflows easier to reuse.

## Current approach

- **Data ingestion:** Load CSV files with pandas.
- **Database storage:** Use SQLite for lightweight local analytics, with support for in-memory or persistent file-based databases.
- **SQL execution:** Use SQLAlchemy to connect to the database and execute external SQL files.
- **Results:** Convert query results to pandas DataFrames for downstream analysis.
- **Reusable SQL:** Keep analytical queries in separate files, allowing business logic to change without rewriting the Python pipeline.

Example analytical queries include product rankings by region, revenue aggregation, and monthly revenue trends. These demonstrate SQL common table expressions (CTEs), aggregations, grouping, and window functions.

## Quick start

Install the Python dependencies:

```bash
python -m pip install pandas sqlalchemy
```

Run the following example from the repository root:

```python
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

project_dir = Path.cwd()

# Load a CSV dataset into a persistent SQLite database.
df = pd.read_csv(project_dir / "data/orders.csv")
engine = create_engine(
    f"sqlite:///{(project_dir / 'database.db').resolve()}"
)

# Replace the local example table on each run.
df.to_sql("orders", engine, if_exists="replace", index=False)

# Discover and execute analytical SQL files.
queries = {
    path.stem: path.read_text(encoding="utf-8")
    for path in sorted((project_dir / "sql").glob("*.sql"))
}

with engine.connect() as conn:
    results = {
        name: pd.read_sql(text(query), conn)
        for name, query in queries.items()
    }

print(results["product_rank"])

engine.dispose()
```

Use `sqlite://` instead of the file-based connection string for temporary, in-memory analysis. The example assumes the SQL directory contains read-only analytical queries. The `replace` ingestion mode is intended for local demonstrations; it replaces existing table data and definitions.

## Project design

```text
CSV / structured data
        |
        v
Data ingestion (pandas / SQLite3)
        |
        v
SQLite database (persistent or in-memory)
        |
        v
SQLAlchemy + external SQL queries
        |
        v
Pandas DataFrames
        |
        v
Analysis / visualization / machine learning
```

## Future development

The following enhancements are planned or under consideration:

- **Configuration-driven ingestion:** Define datasets, database connections, SQL directories, and validation rules in a configuration file.
- **Data quality and reliability:** Preserve or integrate schema validation, primary-key checks, staging tables, rejected-record tracking, and execution history from the initial implementation.
- **Memory-efficient processing:** Use chunked ingestion and query retrieval for larger datasets.
- **PostgreSQL backend:** Use `asyncpg` and PostgreSQL's native COPY operations for high-throughput writes, while retaining SQLAlchemy and pandas for analytical queries.
- **Incremental ingestion:** Implement append and upsert workflows to avoid unnecessarily replacing entire tables.
- **Performance benchmarking:** Compare ingestion throughput, query execution times, and peak memory consumption across database backends, including indexed and non-indexed queries.
- **Automation:** Add logging, parameterized SQL, data profiling, automatic result exports, and automated tests.

The intended PostgreSQL design is to optimize the ingestion layer without requiring the entire application to become asynchronous. Performance improvements will be measured against equivalent workloads rather than assumed from the choice of library.

## Technology stack

- Python
- pandas
- SQLite / SQLite3
- SQLAlchemy
- SQL
- PostgreSQL and asyncpg (planned)

This project is intended as a general-purpose foundation that can be adapted to different datasets, industries, and analytical use cases.
