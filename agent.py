"""
agent.py
--------
Portfolio Analytics Agent — main CLI interface.
Uses Gemini 2.5 Flash to decide which tool to invoke, then runs it.

Usage:
    python agent.py
    python agent.py --question "How many portfolios do we have?"
"""

import os
import re
import logging
import argparse
import json
from google import genai
from dotenv import load_dotenv

from tools.sql_tool import SQLTool
from tools.exposure_calculator import ExposureCalculatorTool

load_dotenv()
logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s [%(name)s]: %(message)s"
)
logger = logging.getLogger(__name__)

DB_PATH = "portfolio.db"
MODEL = "gemini-2.5-flash"

ROUTER_PROMPT = """You are a routing assistant for a portfolio analytics system.
You have exactly two tools:

1. sql_tool - database queries (counting, listing, filtering, aggregations, JOINs)
2. exposure_calculator - sector exposure/breakdown for a specific portfolio

Respond with ONLY valid JSON, no explanation, no markdown:
{"tool": "sql_tool", "portfolio_name": null, "reasoning": "why"}
OR
{"tool": "exposure_calculator", "portfolio_name": "Portfolio Name Here", "reasoning": "why"}

User question: {question}

JSON:"""

# Keywords that always map to exposure_calculator
EXPOSURE_KEYWORDS = [
    "exposure", "sector exposure", "sector breakdown",
    "sector allocation", "sector breakdown", "calculate the sector"
]


def extract_json(text: str) -> str:
    """Extract first JSON object from text, handles thinking tokens."""
    # Remove markdown code blocks
    text = re.sub(r"```json\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"```\s*", "", text)
    text = text.strip()

    # Find first { ... } block
    match = re.search(r'\{[^{}]*\}', text, re.DOTALL)
    if match:
        return match.group(0).strip()
    return text


def call_gemini(client: genai.Client, prompt: str) -> str:
    """Call Gemini and return clean text response."""
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt
    )
    return response.text.strip()


class PortfolioAgent:
    def __init__(self):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise EnvironmentError(
                "GEMINI_API_KEY not set. Add it to your .env file."
            )

        self.client = genai.Client(api_key=api_key)
        self.sql_tool = SQLTool(DB_PATH, self.client)
        self.exposure_tool = ExposureCalculatorTool(DB_PATH)

        print("Portfolio Analytics Agent initialized.")
        print(f"   Database : {DB_PATH}")
        print(f"   Model    : {MODEL}")
        print()

    def _keyword_route(self, question: str) -> dict | None:
        """Fast keyword-based routing before calling LLM."""
        q_lower = question.lower()

        # Exposure keywords → exposure_calculator
        if any(kw in q_lower for kw in EXPOSURE_KEYWORDS):
            return {
                "tool": "exposure_calculator",
                "portfolio_name": None,
                "reasoning": "keyword match: exposure question"
            }
        return None

    def _llm_route(self, question: str) -> dict:
        """Use Gemini to route the question to the correct tool."""
        prompt = ROUTER_PROMPT.format(question=question)
        raw = call_gemini(self.client, prompt)

        # Extract clean JSON
        clean = extract_json(raw)

        try:
            result = json.loads(clean)
            return result
        except json.JSONDecodeError:
            logger.warning(f"Could not parse routing JSON: '{clean}'")
            return {"tool": "sql_tool", "portfolio_name": None, "reasoning": "parse fallback"}

    def _route_question(self, question: str) -> dict:
        """Route question: keyword check first, then LLM."""
        # 1. Try keyword routing (fast, free)
        keyword_result = self._keyword_route(question)
        if keyword_result:
            return keyword_result

        # 2. Fall back to LLM routing
        return self._llm_route(question)

    def answer_question(self, question: str) -> str:
        """Main method: route question → run tool → return answer."""
        print(f"\nQuestion: {question}")
        print("-" * 60)

        # Route
        try:
            routing = self._route_question(question)
            tool_name = routing.get("tool", "sql_tool")
            reasoning = routing.get("reasoning", "")
            print(f"Routing to : {tool_name}")
            print(f"Reason     : {reasoning}")
        except Exception as e:
            logger.error(f"Routing failed: {e}")
            tool_name = "sql_tool"
            routing = {}

        print("Processing...\n")

        # Run tool
        if tool_name == "exposure_calculator":
            portfolio_name = (
                routing.get("portfolio_name")
                or self._extract_portfolio_name(question)
            )
            print(f"Portfolio  : {portfolio_name}")
            result = self.exposure_tool.run(portfolio_name)
        else:
            result = self.sql_tool.run(question)

        # Return answer
        if result.get("success"):
            if tool_name == "sql_tool" and "sql" in result:
                print(f"SQL        : {result['sql'].splitlines()[0]}...")
            return result.get("answer", "No answer generated.")
        else:
            return result.get("answer", f"Error: {result.get('error', 'Unknown')}")

    def _extract_portfolio_name(self, question: str) -> str:
        """Extract portfolio name from question using Gemini."""
        prompt = (
            "Extract the portfolio name from this question. "
            "Return ONLY the portfolio name, nothing else.\n"
            f"Question: {question}"
        )
        return call_gemini(self.client, prompt)

    def run_cli(self):
        """Interactive command-line loop."""
        print("=" * 60)
        print("   Portfolio Analytics Agent")
        print("   Type 'exit' or 'quit' to stop")
        print("=" * 60)

        while True:
            try:
                question = input("\nYour question: ").strip()
                if not question:
                    continue
                if question.lower() in ("exit", "quit", "q"):
                    print("\nGoodbye!")
                    break

                answer = self.answer_question(question)
                print(f"\nAnswer:\n{answer}")

            except KeyboardInterrupt:
                print("\n\nInterrupted. Goodbye!")
                break
            except Exception as e:
                print(f"\nError: {e}")
                logger.exception(e)


def main():
    parser = argparse.ArgumentParser(description="Portfolio Analytics Agent")
    parser.add_argument("--question", "-q", type=str, default=None,
                        help="Ask a single question and exit")
    args = parser.parse_args()

    agent = PortfolioAgent()

    if args.question:
        answer = agent.answer_question(args.question)
        print(f"\nAnswer:\n{answer}")
    else:
        agent.run_cli()


if __name__ == "__main__":
    main()