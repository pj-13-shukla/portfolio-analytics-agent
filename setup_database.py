"""
setup_database.py
-----------------
Creates and populates the SQLite database from schema + CSV files.
Run this ONCE before starting the agent.
"""

import sqlite3
import pandas as pd
import os
import logging

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

DB_PATH = "portfolio.db"
SCHEMA_PATH = "database_schema.sql"
DATA_DIR = "data"

# CSV file → table name mapping (order matters for foreign keys)
CSV_TABLE_MAP = [
    ("sectors.csv",              "sectors"),
    ("securities.csv",           "securities"),
    ("benchmarks.csv",           "benchmarks"),
    ("portfolios.csv",           "portfolios"),
    ("holdings.csv",             "holdings"),
    ("transactions.csv",         "transactions"),
    ("historical_prices.csv",    "historical_prices"),
    ("portfolio_performance.csv","portfolio_performance"),
    ("risk_metrics.csv",         "risk_metrics"),
]


def create_database():
    """Create fresh SQLite DB from schema file."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        logger.info(f"Removed existing {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")

    with open(SCHEMA_PATH, "r") as f:
        schema_sql = f.read()

    conn.executescript(schema_sql)
    conn.commit()
    logger.info("Schema created successfully.")
    return conn


def load_csv_data(conn: sqlite3.Connection):
    """Load each CSV into its corresponding table."""
    for csv_file, table_name in CSV_TABLE_MAP:
        csv_path = os.path.join(DATA_DIR, csv_file)
        if not os.path.exists(csv_path):
            logger.warning(f"CSV not found: {csv_path}, skipping.")
            continue

        df = pd.read_csv(csv_path)

        # Clean: replace NaN with None for proper NULL handling
        df = df.where(pd.notnull(df), None)

        try:
            df.to_sql(table_name, conn, if_exists="append", index=False)
            logger.info(f"Loaded {len(df)} rows into '{table_name}'")
        except Exception as e:
            logger.error(f"Error loading {table_name}: {e}")

    conn.commit()


def verify_database(conn: sqlite3.Connection):
    """Quick sanity check on loaded data."""
    tables = [t[1] for t in CSV_TABLE_MAP]
    print("\n📊 Database Summary:")
    print("-" * 35)
    for table in tables:
        try:
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"  {table:<30} {count:>4} rows")
        except Exception as e:
            print(f"  {table:<30} ERROR: {e}")
    print("-" * 35)


if __name__ == "__main__":
    logger.info("Setting up portfolio database...")
    conn = create_database()
    load_csv_data(conn)
    verify_database(conn)
    conn.close()
    logger.info(f"\n✅ Database ready: {DB_PATH}")
