import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import json
import pandas as pd
import altair as alt
import asyncio

# --- Asyncio Fix for Streamlit ---
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from invcopilot.agent.langchain_runtime import AgentRuntime
from invcopilot.chat.render_spec import fetch_chart_data

st.set_page_config(page_title="Agent Chat - Investment Copilot", layout="wide")
st.title("Investment Agent 🤖")

# --- CSS Styles ---
st.markdown("""
<style>
div[data-testid="stExpander"] details summary p{
    font-size: 0.9rem;
    font-weight: 600;
}
.warning-box {
    padding: 1rem;
    background-color: #ffdce0;
    border-radius: 0.5rem;
    color: #8c1b1b;
    margin-bottom: 1rem;
}
</style>
""", unsafe_allow_html=True)

# --- State ---
if "agent_messages" not in st.session_state:
    st.session_state.agent_messages = []
    # Intro
    st.session_state.agent_messages.append({
        "role": "assistant",
        "structured": {
            "ok": True,
            "title": "Welcome",
            "summary_md": "Hello! I am your Investment Copilot. I can search tickers, fetch prices, and analyze market data. How can I help?",
            "tables": [],
            "charts": [],
            "tool_trace": [],
            "meta": {}
        }
    })

# --- Sidebar ---
st.sidebar.header("Settings")
show_trace = st.sidebar.toggle("Show Tool Trace", value=True)
if st.sidebar.button("Clear History"):
    st.session_state.agent_messages = []
    st.rerun()

# --- Helpers ---
@st.cache_resource
def get_agent():
    return AgentRuntime()

agent = get_agent()

def render_response(resp: dict):
    """Render a structured response."""
    # 1. Summary
    st.markdown(resp.get("summary_md", ""))
    
    # 2. Warnings
    if resp.get("warnings"):
        for w in resp["warnings"]:
            st.markdown(f"<div class='warning-box'>⚠️ {w}</div>", unsafe_allow_html=True)
            
    # 3. Tables
    tables = resp.get("tables", [])
    for tbl in tables:
        with st.container(border=True):
            st.subheader(tbl.get("title", "Table"))
            if tbl.get("description"):
                st.caption(tbl["description"])
                
            # Prefer data_ref (DuckDB) if rows empty or huge, else use rows
            # Currently prompt says rows or data_ref.
            # If data_ref provided, we could use render_spec to fetch?
            # Prompt says "TableBlock: ... rows: list[dict]". 
            # If rows present, use them.
            rows = tbl.get("rows", [])
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
            elif tbl.get("data_ref"):
                # Fetch from DB
                df = fetch_chart_data(tbl["data_ref"], limit=1000)
                st.dataframe(df, use_container_width=True)
                
    # 4. Charts - Optimized
    charts = resp.get("charts", [])
    if charts:
        # Layout strategy: 
        # If 1 chart -> Full width
        # If >1 charts -> 2 Columns
        
        # We process charts in batches of 2
        for i in range(0, len(charts), 2):
            cols = st.columns(2) if (i + 1 < len(charts)) else [st.container()]
            
            # Left Chart
            c1 = charts[i]
            with cols[0]:
                with st.container(border=True):
                    _render_single_chart(c1)
                    
            # Right Chart (if exists)
            if i + 1 < len(charts):
                c2 = charts[i+1]
                with cols[1]:
                     with st.container(border=True):
                        _render_single_chart(c2)

    # 5. Trace
    trace = resp.get("tool_trace", [])
    if show_trace and trace:
        with st.expander(f"Tool Trace ({len(trace)})"):
            for i, step in enumerate(trace):
                st.markdown(f"**{i+1}. {step.get('tool')}**")
                st.caption(f"Args: {step.get('args')}")
                out = step.get("output", {})
                if isinstance(out, dict):
                     if out.get("ok"):
                         st.success("OK")
                         if out.get("preview_md"): st.markdown(out["preview_md"])
                     else:
                         st.error(out.get("error", "Failed"))
                else:
                    st.text(str(out))

def _render_single_chart(ch: dict):
    from invcopilot.viz.charts import load_chart_df, render_line_chart, render_bar_chart
    
    title = ch.get("title", "Chart")
    data_ref = ch.get("data_ref")
    
    if data_ref:
        # Load cached DF
        df = load_chart_df(data_ref)
        
        if not df.empty:
            kind = ch.get("kind", "line")
            x_col = ch.get("x")
            y_col = ch.get("y")
            series_col = ch.get("series")
            
            if kind == "line":
                render_line_chart(df, x_col, y_col, series_col, title=title)
            elif kind == "bar":
                render_bar_chart(df, x_col, y_col, series_col, title=title)
            elif kind == "area":
                 # Fallback to line for area for now, or implement area in viz if needed
                 render_line_chart(df, x_col, y_col, series_col, title=title)
        else:
            st.warning(f"No data for: {title}")




def run_query(query_text):
    # Add User Msg
    st.session_state.agent_messages.append({
        "role": "user",
        "content": query_text
    })
    
    with st.chat_message("user"):
        st.write(query_text)

    # Run Agent
    with st.chat_message("assistant"):
        message_placeholder = st.empty()
        with st.spinner("Thinking..."):
            # Construct history (simplistic text content)
            history = []
            for m in st.session_state.agent_messages[:-1]:
                content = m.get("content")
                if not content and m.get("structured"):
                    content = m["structured"].get("summary_md", "")
                history.append({"role": m["role"], "content": content or ""})
            
            # RUN
            result_json = agent.run(query_text, history)
            
            # Display immediately
            render_response(result_json)
            
            # Save Assistant Msg
            st.session_state.agent_messages.append({
                "role": "assistant",
                "structured": result_json
            })

# --- Chat Display Loop ---
for msg in st.session_state.agent_messages:
    with st.chat_message(msg["role"]):
        if msg["role"] == "user":
            st.write(msg.get("content"))
        else:
            # Assistant
            if "structured" in msg:
                render_response(msg["structured"])
            else:
                # Fallback for old history
                st.markdown(msg.get("content", ""))

# --- Input Area ---
col1, col2, col3, col4 = st.columns(4)
q1 = col1.button("Score 1 Stock")
q2 = col2.button("Rank My List")
q3 = col3.button("Top 20 SPX")
q4 = col4.button("Compare Top 5")

prompt = st.chat_input("Ask about markets...")

if prompt:
    run_query(prompt)
elif q1:
    run_query("Score AAPL and show its price chart")
elif q2:
    run_query("Rank these stocks: [AAPL, MSFT, NVDA, GOOG, AMZN]")
elif q3:
    run_query("Rank the top 20 stocks in the SPX Index")
elif q4:
    run_query("Compare the top 5 SPX stocks side-by-side")
