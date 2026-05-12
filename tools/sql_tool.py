"""
tools/sql_tool.py
-----------------
SQL Query Tool: converts natural language questions into SQL,
executes them against the SQLite portfolio database, and returns results.
"""

import sqlite3
import logging
import os
import re
from typing import Any
from google import genai

logger = logging.getLogger(__name__)

MODEL = "gemini-2.5-flash"

DB_SCHEMA_CONTEXT = """
You are a SQL expert working with a financial portfolio SQLite database.

TABLES AND COLUMNS:

sectors(sector_id PK, sector_name, sector_description, industry_group)

securities(security_id PK, symbol, company_name, asset_type ['Stock'|'Bond'],
           sector_id FK->sectors, market_cap, current_price, currency, exchange,
           country, listing_date, maturity_date, coupon_rate)

benchmarks(benchmark_id PK, benchmark_name, benchmark_symbol, benchmark_type,
           description, inception_date)

portfolios(portfolio_id PK, portfolio_name, creation_date, target_risk_level,
           total_aum, strategy_type, benchmark_index, status)

holdings(holding_id PK, portfolio_id FK->portfolios, security_id FK->securities,
         quantity, purchase_price, purchase_date, current_weight, cost_basis)

transactions(transaction_id PK, portfolio_id FK->portfolios, security_id FK->securities,
             transaction_type ['BUY'|'SELL'], quantity, price, transaction_date,
             fees, settlement_date, notes)

historical_prices(price_id PK, security_id FK->securities, price_date,
                  open_price, high_price, low_price, close_price, volume, adjusted_close)

portfolio_performance(performance_id PK, portfolio_id FK->portfolios, performance_date,
                      nav, total_return_1m, total_return_3m, total_return_6m,
                      total_return_1y, volatility, sharpe_ratio, max_drawdown)

risk_metrics(risk_id PK, portfolio_id FK->portfolios, calculation_date,
             var_95, var_99, cvar_95, beta, correlation_sp500, tracking_error,
             information_ratio, sortino_ratio)

RULES:
- Use only SELECT statements. Never INSERT, UPDATE, DELETE, or DROP.
- Always use table aliases for clarity in JOINs.
- Return ONLY the raw SQL query, no explanation, no markdown, no backticks.
- Use ROUND() for decimal values where appropriate.
"""


class SQLTool:
    def __init__(self, db_path: str, client: genai.Client):
        self.db_path = db_path
        self.client = client
        self._validate_db()

    def _validate_db(self):
        if not os.path.exists(self.db_path):
            raise FileNotFoundError(
                f"Database not found at '{self.db_path}'. Run setup_database.py first."
            )

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _generate_sql(self, question: str) -> str:
        prompt = f"""{DB_SCHEMA_CONTEXT}

Convert this question to a SQL query:
Question: {question}

SQL Query:"""

        response = self.client.models.generate_content(
            model=MODEL,
            contents=prompt
        )
        raw = response.text.strip()
        raw = re.sub(r"```sql\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"```\s*", "", raw)
        raw = raw.strip().rstrip(";") + ";"

        logger.info(f"Generated SQL: {raw}")
        return raw

    def _validate_sql(self, sql: str) -> bool:
        cleaned = sql.strip().upper()
        forbidden = ["INSERT", "UPDATE", "DELETE", "DROP", "CREATE", "ALTER", "TRUNCATE", "REPLACE"]
        if not cleaned.startswith("SELECT") and not cleaned.startswith("WITH"):
            return False
        for keyword in forbidden:
            if re.search(rf"\b{keyword}\b", cleaned):
                return False
        return True

    def _execute_sql(self, sql: str) -> list[dict]:
        conn = self._get_connection()
        try:
            cursor = conn.execute(sql)
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        finally:
            conn.close()

    def _format_results(self, results: list[dict]) -> str:
        if not results:
            return "No results found."

        if len(results) == 1 and len(results[0]) == 1:
            value = list(results[0].values())[0]
            return str(value)

        headers = list(results[0].keys())
        col_widths = [
            max(len(str(h)), max((len(str(row.get(h, ""))) for row in results), default=0))
            for h in headers
        ]

        separator = "+-" + "-+-".join("-" * w for w in col_widths) + "-+"
        header_row = "| " + " | ".join(str(h).ljust(w) for h, w in zip(headers, col_widths)) + " |"

        lines = [separator, header_row, separator]
        for row in results:
            line = "| " + " | ".join(str(row.get(h, "")).ljust(w) for h, w in zip(headers, col_widths)) + " |"
            lines.append(line)
        lines.append(separator)

        if len(results) > 20:
            lines.append(f"... showing {len(results)} rows total")

        return "\n".join(lines)

    def run(self, question: str) -> dict[str, Any]:
        sql = None
        try:
            sql = self._generate_sql(question)

            if not self._validate_sql(sql):
                return {
                    "success": False,
                    "error": "Generated SQL failed safety validation.",
                    "sql": sql,
                    "answer": "Sorry, I could not safely process that query."
                }

            results = self._execute_sql(sql)
            formatted = self._format_results(results)

            return {
                "success": True,
                "sql": sql,
                "results": results,
                "answer": formatted,
                "row_count": len(results)
            }

        except sqlite3.Error as e:
            logger.error(f"SQL execution error: {e}")
            return {
                "success": False,
                "error": str(e),
                "sql": sql or "N/A",
                "answer": f"Database error: {e}"
            }
        except Exception as e:
            logger.error(f"Unexpected error in SQL tool: {e}")
            return {
                "success": False,
                "error": str(e),
                "answer": f"Unexpected error: {e}"
            }
