"""
app.py
------
Streamlit UI for the Portfolio Analytics Agent.
Provides a chat interface + evaluation dashboard.

Usage:
    streamlit run app.py
"""

import os
import json
import time
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(
    page_title="Portfolio Analytics Agent",
    page_icon="💼",
    layout="wide"
)

# ── Styles ────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
.main-header {
    font-size: 2rem;
    font-weight: 700;
    color: #1f4e79;
    margin-bottom: 0.2rem;
}
.sub-header {
    font-size: 0.95rem;
    color: #666;
    margin-bottom: 1.5rem;
}
.tool-badge-sql {
    background: #d1ecf1;
    color: #0c5460;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 0.8rem;
    font-weight: 600;
}
.tool-badge-exp {
    background: #d4edda;
    color: #155724;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 0.8rem;
    font-weight: 600;
}
.metric-box {
    background: #f8f9fa;
    border-radius: 8px;
    padding: 1rem;
    text-align: center;
}
</style>
""", unsafe_allow_html=True)

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown('<div class="main-header">💼 Portfolio Analytics Agent</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">PL Capital · AI Engineer Take-Home Assignment</div>', unsafe_allow_html=True)

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️ Configuration")

    api_key = st.text_input(
        "Gemini API Key",
        value=os.getenv("GEMINI_API_KEY", ""),
        type="password",
        help="Get yours at https://ai.google.dev/gemini-api/docs"
    )
    if api_key:
        os.environ["GEMINI_API_KEY"] = api_key

    st.divider()
    st.header("📋 Sample Questions")
    sample_questions = [
        "How many portfolios do we have in total?",
        "What are the names of all active portfolios?",
        "Which securities are in the Technology sector?",
        "What is the total AUM for high risk portfolios?",
        "Show me the top 5 holdings by cost basis in the Growth Equity Fund",
        "What are the sector exposures for the Tech Innovation Fund?",
        "Calculate the sector exposure breakdown for International Equity Fund",
        "What is the average current price of securities in each sector?",
    ]
    for q in sample_questions:
        if st.button(q, use_container_width=True, key=f"sample_{q[:20]}"):
            st.session_state["prefill_question"] = q

    st.divider()
    st.caption("Built with Gemini 2.0 Flash · SQLite · Streamlit")


# ── Initialize Agent ──────────────────────────────────────────────────────────
@st.cache_resource
def load_agent():
    """Load agent once and cache it."""
    try:
        from agent import PortfolioAgent
        return PortfolioAgent(), None
    except Exception as e:
        return None, str(e)


# ── Main Tabs ─────────────────────────────────────────────────────────────────
tab_chat, tab_eval, tab_schema = st.tabs(["💬 Chat", "🧪 Evaluator", "🗄️ Schema"])

# ── Chat Tab ──────────────────────────────────────────────────────────────────
with tab_chat:
    if not api_key:
        st.warning("⚠️ Please enter your Gemini API Key in the sidebar.")
        st.stop()

    agent, agent_error = load_agent()
    if agent_error:
        st.error(f"❌ Failed to initialize agent: {agent_error}")
        st.info("Make sure you've run `python setup_database.py` first.")
        st.stop()

    # Initialize chat history
    if "messages" not in st.session_state:
        st.session_state.messages = []

    # Display chat history
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("sql"):
                with st.expander("📝 Generated SQL"):
                    st.code(msg["sql"], language="sql")
            if msg.get("tool"):
                badge = "tool-badge-sql" if msg["tool"] == "sql_tool" else "tool-badge-exp"
                label = "SQL Tool" if msg["tool"] == "sql_tool" else "Exposure Calculator"
                st.markdown(f'<span class="{badge}">{label}</span>', unsafe_allow_html=True)

    # Pre-fill from sidebar button
    prefill = st.session_state.pop("prefill_question", None)

    # Chat input
    user_input = st.chat_input("Ask about your portfolios...") or prefill

    if user_input:
        # Show user message
        with st.chat_message("user"):
            st.markdown(user_input)
        st.session_state.messages.append({"role": "user", "content": user_input})

        # Generate response
        with st.chat_message("assistant"):
            with st.spinner("Analyzing..."):
                try:
                    # Capture which tool was used
                    from tools.sql_tool import SQLTool
                    from tools.exposure_calculator import ExposureCalculatorTool
                    from google import genai as gai
                    import json as _json

                    client = gai.Client(api_key=api_key)

                    # Route
                    from agent import ROUTER_PROMPT
                    routing_resp = client.models.generate_content(
                        model="gemini-2.0-flash",
                        contents=ROUTER_PROMPT.format(question=user_input)
                    )
                    raw = routing_resp.text.strip().replace("```json", "").replace("```", "").strip()
                    routing = _json.loads(raw)

                    tool_used = routing.get("tool", "sql_tool")
                    sql_generated = None

                    if tool_used == "exposure_calculator":
                        portfolio_name = routing.get("portfolio_name") or agent._extract_portfolio_name(user_input)
                        result = agent.exposure_tool.run(portfolio_name)
                    else:
                        sql_tool = SQLTool("portfolio.db", client)
                        result = sql_tool.run(user_input)
                        sql_generated = result.get("sql")

                    answer = result.get("answer", "No answer generated.")
                    st.markdown(f"```\n{answer}\n```" if "\n" in answer else answer)

                    # Show tool badge
                    badge = "tool-badge-sql" if tool_used == "sql_tool" else "tool-badge-exp"
                    label = "SQL Tool" if tool_used == "sql_tool" else "Exposure Calculator"
                    st.markdown(f'<span class="{badge}">{label}</span>', unsafe_allow_html=True)

                    if sql_generated:
                        with st.expander("📝 Generated SQL"):
                            st.code(sql_generated, language="sql")

                    # Save to history
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": answer,
                        "sql": sql_generated,
                        "tool": tool_used
                    })

                except Exception as e:
                    err_msg = f"❌ Error: {e}"
                    st.error(err_msg)
                    st.session_state.messages.append({"role": "assistant", "content": err_msg})

    # Clear chat
    if st.session_state.messages:
        if st.button("🗑️ Clear Chat"):
            st.session_state.messages = []
            st.rerun()


# ── Evaluator Tab ─────────────────────────────────────────────────────────────
with tab_eval:
    st.header("🧪 Ground Truth Evaluation")
    st.caption("Runs all 10 ground truth questions through the agent and scores accuracy.")

    col1, col2 = st.columns([1, 2])
    with col1:
        run_eval = st.button("▶️ Run Evaluation", type="primary", use_container_width=True)
    with col2:
        st.info("This will make ~30 API calls to Gemini. Takes ~2-3 minutes.")

    if run_eval:
        if not api_key:
            st.error("Set your API key first.")
        else:
            from evaluator import AgentEvaluator

            progress_bar = st.progress(0)
            status_text = st.empty()
            results_container = st.container()

            try:
                evaluator = AgentEvaluator(verbose=False)
                questions = evaluator._load_ground_truth()
                total = len(questions)
                all_results = []

                for i, q in enumerate(questions):
                    status_text.text(f"Running Q{q['id']}: {q['question'][:50]}...")
                    progress_bar.progress((i) / total)

                    try:
                        agent_answer = evaluator.agent.answer_question(q["question"])
                        verdict_dict = evaluator._rule_based_check(q, agent_answer)
                        if verdict_dict is None:
                            verdict_dict = evaluator._judge_answer(q, agent_answer)
                    except Exception as e:
                        verdict_dict = {"verdict": "ERROR", "reason": str(e)}
                        agent_answer = f"Error: {e}"

                    all_results.append({
                        **q,
                        "verdict": verdict_dict.get("verdict", "FAIL"),
                        "reason": verdict_dict.get("reason", ""),
                        "agent_answer": agent_answer
                    })
                    time.sleep(0.3)

                progress_bar.progress(1.0)
                status_text.text("✅ Evaluation complete!")

                # Summary metrics
                passed = sum(1 for r in all_results if r["verdict"] == "PASS")
                accuracy = passed / total * 100

                st.divider()
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Total Questions", total)
                m2.metric("✅ Passed", passed)
                m3.metric("❌ Failed", total - passed)
                m4.metric("🎯 Accuracy", f"{accuracy:.0f}%")

                # Results table
                st.subheader("Detailed Results")
                for r in all_results:
                    diff_color = {"easy": "🟢", "medium": "🟡", "hard": "🔴"}.get(r["difficulty"], "⚪")
                    verdict_icon = "✅" if r["verdict"] == "PASS" else "❌"
                    with st.expander(f"{verdict_icon} Q{r['id']} [{r['difficulty']}] {r['question'][:55]}..."):
                        st.write(f"**Type:** {r['type']} | **Difficulty:** {diff_color} {r['difficulty']}")
                        st.write(f"**Verdict:** {r['verdict']} — {r['reason']}")
                        st.write("**Agent Answer:**")
                        st.code(r["agent_answer"])

            except Exception as e:
                st.error(f"Evaluation failed: {e}")


# ── Schema Tab ────────────────────────────────────────────────────────────────
with tab_schema:
    st.header("🗄️ Database Schema")

    schema_info = {
        "portfolios": ["portfolio_id", "portfolio_name", "creation_date", "target_risk_level",
                       "total_aum", "strategy_type", "benchmark_index", "status"],
        "securities": ["security_id", "symbol", "company_name", "asset_type", "sector_id",
                       "market_cap", "current_price", "currency", "exchange"],
        "sectors": ["sector_id", "sector_name", "sector_description", "industry_group"],
        "holdings": ["holding_id", "portfolio_id", "security_id", "quantity",
                     "purchase_price", "purchase_date", "current_weight", "cost_basis"],
        "transactions": ["transaction_id", "portfolio_id", "security_id", "transaction_type",
                         "quantity", "price", "transaction_date", "fees"],
        "historical_prices": ["price_id", "security_id", "price_date", "open_price",
                               "high_price", "low_price", "close_price", "volume"],
        "portfolio_performance": ["performance_id", "portfolio_id", "performance_date",
                                   "nav", "total_return_1y", "volatility", "sharpe_ratio"],
        "risk_metrics": ["risk_id", "portfolio_id", "calculation_date",
                          "var_95", "beta", "tracking_error", "sortino_ratio"],
    }

    cols = st.columns(2)
    for idx, (table, columns) in enumerate(schema_info.items()):
        with cols[idx % 2]:
            st.subheader(f"📋 {table}")
            for col in columns:
                pk_fk = ""
                if col.endswith("_id") and col == f"{table[:-1]}_id":
                    pk_fk = " 🔑"
                elif col.endswith("_id"):
                    pk_fk = " 🔗"
                st.markdown(f"  - `{col}`{pk_fk}")
