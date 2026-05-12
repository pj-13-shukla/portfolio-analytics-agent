"""
evaluator.py
------------
Agent Evaluator — runs the ground truth dataset through the agent
and reports pass/fail accuracy.

Usage:
    python evaluator.py
    python evaluator.py --verbose
    python evaluator.py --output results.json
"""

import os
import json
import time
import argparse
import logging
from datetime import datetime
from google import genai
from dotenv import load_dotenv

from agent import PortfolioAgent

load_dotenv()
logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

MODEL = "gemini-2.5-flash"
GROUND_TRUTH_PATH = "ground_truth_dataset.json"

# Free tier = 5 requests/min → wait 13s between each question
DELAY_BETWEEN_QUESTIONS = 13
MAX_RETRIES = 3
RETRY_WAIT = 25  # seconds to wait on 429

JUDGE_PROMPT = """You are an expert evaluator for a financial portfolio analytics AI system.

Compare the AI agent's answer with the expected answer type and determine if it is CORRECT.

Question: {question}
Question Type: {q_type}
Expected Result Type: {expected_type}
Expected SQL (if applicable): {expected_sql}

Agent Answer:
{agent_answer}

Judge if the answer is correct. For sql_tool questions:
- Check if the answer contains reasonable data (numbers, names, table)
- Formatting differences are OK
- The answer should reflect correct query logic

For exposure_calculator questions:
- Check if sector percentages are shown
- Bonds should be excluded
- Percentages should sum to ~100%

Respond ONLY with JSON (no markdown):
{{"verdict": "PASS", "confidence": "high", "reason": "one line explanation"}}
"""


def call_with_retry(fn, *args, **kwargs):
    """Call a function with retry logic on 429 errors."""
    for attempt in range(MAX_RETRIES):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            if "429" in str(e) and attempt < MAX_RETRIES - 1:
                wait = RETRY_WAIT * (attempt + 1)
                print(f"       Rate limited. Waiting {wait}s before retry {attempt + 1}/{MAX_RETRIES}...")
                time.sleep(wait)
            else:
                raise e


class AgentEvaluator:
    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        api_key = os.getenv("GEMINI_API_KEY_2")
        if not api_key:
            raise EnvironmentError("GEMINI_API_KEY not set.")

        self.client = genai.Client(api_key=api_key)
        self.agent = PortfolioAgent()
        self.results = []

    def _load_ground_truth(self) -> list[dict]:
        with open(GROUND_TRUTH_PATH, "r") as f:
            data = json.load(f)
        return data["questions"]

    def _judge_answer(self, question: dict, agent_answer: str) -> dict:
        gt = question["ground_truth"]
        prompt = JUDGE_PROMPT.format(
            question=question["question"],
            q_type=question["type"],
            expected_type=gt.get("expected_result_type", "unknown"),
            expected_sql=gt.get("sql_query", "N/A"),
            agent_answer=agent_answer
        )

        def _call():
            response = self.client.models.generate_content(
                model=MODEL,
                contents=prompt
            )
            raw = response.text.strip()
            raw = raw.replace("```json", "").replace("```", "").strip()
            # Extract JSON
            import re
            match = re.search(r'\{[^{}]*\}', raw, re.DOTALL)
            if match:
                raw = match.group(0)
            return json.loads(raw)

        try:
            return call_with_retry(_call)
        except Exception as e:
            logger.error(f"Judge error: {e}")
            return {"verdict": "FAIL", "confidence": "low", "reason": f"Judge error: {e}"}

    def _rule_based_check(self, question: dict, agent_answer: str) -> dict | None:
        """Fast rule-based check — no API call needed."""
        if not agent_answer or "error" in agent_answer.lower():
            return {"verdict": "FAIL", "confidence": "high", "reason": "Agent returned error"}

        q_type = question["type"]

        # Exposure calculator checks
        if q_type == "exposure_calculator":
            has_pct = "%" in agent_answer
            has_sector = any(s in agent_answer for s in [
                "Technology", "Financials", "Healthcare", "Energy",
                "Automotive", "Consumer", "Sector Exposure"
            ])
            if has_pct and has_sector:
                return {"verdict": "PASS", "confidence": "high", "reason": "Contains sector percentages"}

        # SQL checks
        if q_type == "text2sql":
            q_lower = question["question"].lower()

            # Count questions
            if "how many" in q_lower:
                import re
                numbers = re.findall(r"\b\d+\b", agent_answer)
                if numbers:
                    return {"verdict": "PASS", "confidence": "high", "reason": f"Returned count: {numbers[0]}"}

            # List questions
            if "names of all" in q_lower or "list" in q_lower:
                if len(agent_answer) > 20 and "|" in agent_answer:
                    return {"verdict": "PASS", "confidence": "high", "reason": "Returned list of results"}

            # Table results
            if "|" in agent_answer and "+" in agent_answer:
                return {"verdict": "PASS", "confidence": "medium", "reason": "Returned table of results"}

            # Single numeric value
            import re
            if re.match(r"^\d+(\.\d+)?$", agent_answer.strip()):
                return {"verdict": "PASS", "confidence": "high", "reason": f"Returned numeric value: {agent_answer.strip()}"}

        return None  # Use LLM judge

    def evaluate_all(self) -> dict:
        questions = self._load_ground_truth()
        total = len(questions)

        print(f"\n{'='*65}")
        print(f"  Portfolio Agent Evaluator")
        print(f"  Questions : {total}")
        print(f"  Started   : {datetime.now().strftime('%H:%M:%S')}")
        print(f"  Delay     : {DELAY_BETWEEN_QUESTIONS}s between questions (rate limit)")
        print(f"{'='*65}\n")

        passed = 0
        failed = 0
        errors = 0

        for i, q in enumerate(questions, 1):
            qid = q["id"]
            difficulty = q["difficulty"]
            q_type = q["type"]
            question_text = q["question"]

            diff_label = {"easy": "[EASY]", "medium": "[MED] ", "hard": "[HARD]"}.get(difficulty, "[?]")
            print(f"[{i:02d}/{total}] {diff_label} Q{qid}: {question_text[:55]}...")

            start_time = time.time()

            try:
                # Run agent with retry
                def _run_agent():
                    return self.agent.answer_question(question_text)

                agent_answer = call_with_retry(_run_agent)
                elapsed = time.time() - start_time

                # Evaluate — rule-based first (saves API calls)
                verdict_dict = self._rule_based_check(q, agent_answer)
                if verdict_dict is None:
                    verdict_dict = self._judge_answer(q, agent_answer)

                verdict = verdict_dict.get("verdict", "FAIL")
                reason = verdict_dict.get("reason", "")

                self.results.append({
                    "id": qid,
                    "question": question_text,
                    "type": q_type,
                    "difficulty": difficulty,
                    "verdict": verdict,
                    "reason": reason,
                    "agent_answer": agent_answer,
                    "elapsed_seconds": round(elapsed, 2)
                })

                if verdict == "PASS":
                    passed += 1
                else:
                    failed += 1

                print(f"       {verdict} | {elapsed:.1f}s | {reason}")

                if self.verbose:
                    print(f"\n       Answer:\n{agent_answer}\n")

            except Exception as e:
                errors += 1
                elapsed = time.time() - start_time
                print(f"       ERROR: {e}")
                self.results.append({
                    "id": qid, "question": question_text,
                    "type": q_type, "difficulty": difficulty,
                    "verdict": "ERROR", "reason": str(e),
                    "elapsed_seconds": round(elapsed, 2)
                })

            # Wait between questions to respect rate limit
            if i < total:
                print(f"       Waiting {DELAY_BETWEEN_QUESTIONS}s...")
                time.sleep(DELAY_BETWEEN_QUESTIONS)

        accuracy = (passed / total * 100) if total > 0 else 0
        summary = {
            "total": total, "passed": passed, "failed": failed,
            "errors": errors, "accuracy_pct": round(accuracy, 1),
            "results": self.results,
            "evaluated_at": datetime.now().isoformat()
        }

        self._print_summary(summary)
        return summary

    def _print_summary(self, summary: dict):
        print(f"\n{'='*65}")
        print(f"  EVALUATION SUMMARY")
        print(f"{'='*65}")
        print(f"  Total     : {summary['total']}")
        print(f"  Passed    : {summary['passed']}")
        print(f"  Failed    : {summary['failed']}")
        print(f"  Errors    : {summary['errors']}")
        print(f"  Accuracy  : {summary['accuracy_pct']}%")

        print(f"\n  By Difficulty:")
        for diff in ["easy", "medium", "hard"]:
            subset = [r for r in summary["results"] if r.get("difficulty") == diff]
            if subset:
                p = sum(1 for r in subset if r["verdict"] == "PASS")
                print(f"    {diff.capitalize():<10}: {p}/{len(subset)} passed")

        print(f"\n  By Type:")
        for t in ["text2sql", "exposure_calculator"]:
            subset = [r for r in summary["results"] if r.get("type") == t]
            if subset:
                p = sum(1 for r in subset if r["verdict"] == "PASS")
                print(f"    {t:<25}: {p}/{len(subset)} passed")

        print(f"{'='*65}\n")


def main():
    parser = argparse.ArgumentParser(description="Portfolio Agent Evaluator")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Show agent answers during evaluation")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Save results to JSON file")
    args = parser.parse_args()

    evaluator = AgentEvaluator(verbose=args.verbose)
    summary = evaluator.evaluate_all()

    if args.output:
        with open(args.output, "w") as f:
            json.dump(summary, f, indent=2)
        print(f"Results saved to: {args.output}")


if __name__ == "__main__":
    main()