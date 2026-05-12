"""
tools/exposure_calculator.py
-----------------------------
Exposure Calculator Tool: Given a portfolio name, calculates
sector-wise percentage exposure using ONLY equity holdings (bonds excluded).
"""

import sqlite3
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


class ExposureCalculatorTool:
    """
    Calculates sector exposure breakdown for a given portfolio.

    Logic:
    1. Fetch all equity holdings for the portfolio (exclude bonds)
    2. Compute market value = quantity × current_price per holding
    3. Total equity market value = sum of all above
    4. Sector exposure % = (sum of market value per sector / total equity value) × 100
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        if not os.path.exists(db_path):
            raise FileNotFoundError(
                f"Database not found at '{db_path}'. "
                "Run setup_database.py first."
            )

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _resolve_portfolio_name(self, conn: sqlite3.Connection, portfolio_name: str) -> tuple[int, str] | None:
        """Find portfolio_id + exact name from partial/full name (case-insensitive)."""
        rows = conn.execute(
            "SELECT portfolio_id, portfolio_name FROM portfolios WHERE LOWER(portfolio_name) LIKE LOWER(?)",
            (f"%{portfolio_name}%",)
        ).fetchall()

        if not rows:
            return None
        if len(rows) == 1:
            return rows[0]["portfolio_id"], rows[0]["portfolio_name"]

        # Multiple matches → prefer exact match
        for row in rows:
            if row["portfolio_name"].lower() == portfolio_name.lower():
                return row["portfolio_id"], row["portfolio_name"]

        # Return first match
        return rows[0]["portfolio_id"], rows[0]["portfolio_name"]

    def _fetch_equity_holdings(self, conn: sqlite3.Connection, portfolio_id: int) -> list[dict]:
        """
        Fetch all equity (Stock) holdings with sector info.
        Bonds (asset_type = 'Bond') are excluded per assignment spec.
        """
        query = """
            SELECT
                s.symbol,
                s.company_name,
                s.asset_type,
                s.current_price,
                h.quantity,
                h.current_weight,
                sec.sector_name,
                (h.quantity * s.current_price) AS market_value
            FROM holdings h
            JOIN securities s  ON h.security_id  = s.security_id
            JOIN sectors   sec ON s.sector_id     = sec.sector_id
            WHERE h.portfolio_id = ?
              AND s.asset_type   = 'Stock'
            ORDER BY market_value DESC
        """
        rows = conn.execute(query, (portfolio_id,)).fetchall()
        return [dict(row) for row in rows]

    def _calculate_sector_exposures(self, holdings: list[dict]) -> dict[str, float]:
        """Aggregate market value by sector and convert to percentages."""
        sector_values: dict[str, float] = {}
        total_equity_value = 0.0

        for h in holdings:
            sector = h["sector_name"]
            mv = h["market_value"] or 0.0
            sector_values[sector] = sector_values.get(sector, 0.0) + mv
            total_equity_value += mv

        if total_equity_value == 0:
            return {}

        return {
            sector: round((value / total_equity_value) * 100, 2)
            for sector, value in sorted(
                sector_values.items(), key=lambda x: x[1], reverse=True
            )
        }

    def _format_output(
        self,
        portfolio_name: str,
        exposures: dict[str, float],
        holdings: list[dict],
        total_equity_value: float
    ) -> str:
        """Format exposure results as a readable table."""
        lines = [
            f"\n📊 Sector Exposure Breakdown: {portfolio_name}",
            f"   (Equity holdings only — bonds excluded)",
            f"   Total Equity AUM: ${total_equity_value:,.2f}",
            "",
            f"{'Sector':<30} {'Exposure':>10}  {'Bar'}",
            "-" * 60,
        ]

        for sector, pct in exposures.items():
            bar = "█" * int(pct / 2)
            lines.append(f"{sector:<30} {pct:>9.2f}%  {bar}")

        lines.append("-" * 60)
        lines.append(f"{'TOTAL':<30} {sum(exposures.values()):>9.2f}%")
        lines.append(f"\n  Holdings analyzed: {len(holdings)} equity positions")

        return "\n".join(lines)

    def run(self, portfolio_name: str) -> dict[str, Any]:
        """
        Main entry point.
        Returns dict with portfolio_name, exposures (dict), formatted answer.
        """
        conn = self._get_connection()
        try:
            # Resolve portfolio
            result = self._resolve_portfolio_name(conn, portfolio_name)
            if not result:
                return {
                    "success": False,
                    "error": f"Portfolio '{portfolio_name}' not found.",
                    "answer": f"❌ No portfolio found matching '{portfolio_name}'."
                }

            portfolio_id, exact_name = result

            # Fetch equity holdings
            holdings = self._fetch_equity_holdings(conn, portfolio_id)

            if not holdings:
                return {
                    "success": False,
                    "error": "No equity holdings found.",
                    "answer": f"⚠️ Portfolio '{exact_name}' has no equity holdings to analyze."
                }

            # Calculate exposures
            total_equity_value = sum(h["market_value"] for h in holdings)
            exposures = self._calculate_sector_exposures(holdings)

            formatted = self._format_output(exact_name, exposures, holdings, total_equity_value)

            return {
                "success": True,
                "portfolio_name": exact_name,
                "portfolio_id": portfolio_id,
                "exposures": exposures,
                "total_equity_value": total_equity_value,
                "holdings_count": len(holdings),
                "answer": formatted
            }

        except Exception as e:
            logger.error(f"Exposure calculator error: {e}")
            return {
                "success": False,
                "error": str(e),
                "answer": f"Error calculating exposures: {e}"
            }
        finally:
            conn.close()
