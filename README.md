# Portfolio Analytics Agent
**PL Capital · AI Engineer Take-Home Assignment**

---

## Overview

A command-line (+ optional Streamlit UI) AI agent that answers natural language questions
about portfolio data by routing to one of two specialized tools:

| Tool | Purpose |
|------|---------|
| **SQL Tool** | Converts questions to SQL using Gemini, executes on SQLite |
| **Exposure Calculator** | Computes sector-wise % exposure for a portfolio (equities only) |

---

## Architecture

```
User Question
     │
     ▼
PortfolioAgent  ──── Gemini Router (decides tool)
     │
     ├──► SQLTool
     │       ├── Gemini → generates SQL
     │       ├── Safety validator (SELECT only)
     │       └── SQLite execute → format results
     │
     └──► ExposureCalculatorTool
             ├── Resolve portfolio name
             ├── Fetch equity holdings (bonds excluded)
             ├── Compute sector market values
             └── Return % breakdown
```

---

## Project Structure

```
portfolio_agent/
├── setup_database.py       # One-time DB setup from CSVs
├── agent.py                # Main agent + CLI entry point
├── evaluator.py            # Ground truth evaluation script
├── app.py                  # Streamlit web UI
├── tools/
│   ├── sql_tool.py         # Text-to-SQL tool
│   └── exposure_calculator.py  # Sector exposure tool
├── data/                   # CSV source files
├── database_schema.sql     # SQLite schema
├── ground_truth_dataset.json
├── requirements.txt
└── .env                    # GEMINI_API_KEY goes here
```

---

## Setup & Running

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Set your Gemini API key
Create a `.env` file:
```
GEMINI_API_KEY=your_key_here
```
Get your key free at: https://ai.google.dev/gemini-api/docs

### 3. Initialize the database
```bash
python setup_database.py
```
This creates `portfolio.db` from the CSV files.

### 4. Run the agent (CLI)
```bash
# Interactive mode
python agent.py

# Single question mode
python agent.py --question "How many portfolios do we have?"
python agent.py -q "What are the sector exposures for the Tech Innovation Fund?"
```

### 5. Run the evaluator
```bash
# Standard evaluation
python evaluator.py

# Verbose (shows agent answers)
python evaluator.py --verbose

# Save results to JSON
python evaluator.py --output results.json
```

### 6. Run the Streamlit UI (optional)
```bash
streamlit run app.py
```

---

## Sample Questions

**SQL Tool:**
- "How many portfolios do we have in total?"
- "What are the names of all active portfolios?"
- "Which securities are in the Technology sector?"
- "What is the total AUM for high risk portfolios?"
- "Show me the top 5 holdings by cost basis in the Growth Equity Fund"

**Exposure Calculator:**
- "What are the sector exposures for the Tech Innovation Fund?"
- "Calculate sector breakdown for International Equity Fund"

---

## Design Decisions

1. **Gemini 2.0 Flash** — used for both SQL generation and tool routing (fast + cost-efficient)
2. **LLM-as-judge evaluation** — flexible evaluation that doesn't require exact string matching
3. **Rule-based pre-checks** — saves API calls for simple pass/fail cases
4. **Safety validation** — all SQL is checked for forbidden keywords before execution
5. **Partial name matching** — exposure calculator handles "International Equity" → "International Equity Fund"

---

## Evaluation Results

Run `python evaluator.py` to see live results. Targets:
- Easy questions: 100% accuracy
- Medium questions: ~80-90% accuracy
- Hard (CTE) questions: ~70-80% accuracy
