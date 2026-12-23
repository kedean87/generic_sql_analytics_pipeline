import sqlite3
import pandas as pd

from pathlib import Path
from sqlalchemy import create_engine, text

# Project configuration
project_dir = Path(
    "workspace/GithubScripts/generic-sql-analytics-pipeline"
)

db_path = project_dir / "database.db"
csv_path = project_dir / "data/orders.csv"
sql_path = project_dir / "sql" / "orders"

def load_data(filepath):

    readers = {
        ".csv": pd.read_csv,
        ".json": pd.read_json,
        ".parquet": pd.read_parquet,
        ".xlsx": pd.read_excel,
        ".pkl": pd.read_pickle
    }

    extension = Path(filepath).suffix.lower()

    if extension not in readers:
        raise ValueError(
            f"Unsupported format: {extension}"
        )

    return readers[extension](filepath)

# -------------------------------------------------
# 1. Load CSV data
# -------------------------------------------------

df = load_data(csv_path)

# -------------------------------------------------
# 2. Create persistent database using SQLite3
# -------------------------------------------------

conn = sqlite3.connect(db_path)

try:

    df.to_sql(
        name="orders",
        con=conn,
        if_exists="replace",
        index=False
    )

    conn.commit()

finally:

    conn.close()

# -------------------------------------------------
# 3. Connect to existing database using SQLAlchemy
# -------------------------------------------------

engine = create_engine(
    f"sqlite:///{db_path.resolve()}",
    echo=False
)

# -------------------------------------------------
# 4. Read SQL queries
# -------------------------------------------------

queries = {
    filepath.stem: filepath.read_text(encoding="utf-8")
    for filepath in sorted(sql_path.glob("*.sql"))
}

# -------------------------------------------------
# 5. Execute SQL queries
# -------------------------------------------------

results = {}

with engine.connect() as conn:

    for name, query in queries.items():

        result = conn.execute(text(query))

        results[name] = pd.DataFrame(
            result.fetchall(),
            columns=result.keys()
        )

# -------------------------------------------------
# 6. Display results
# -------------------------------------------------

for name, result in results.items():

    print(f"\n{name}:")
    print(result)
