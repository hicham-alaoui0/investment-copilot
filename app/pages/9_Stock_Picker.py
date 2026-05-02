import streamlit as st
import pandas as pd
import json
from datetime import date
import asyncio
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from invcopilot.agent.tools_alpha_langchain import alpha_recommend_top_stocks

st.set_page_config(page_title="Stock Picker - Investment Copilot", layout="wide")

# --- Security ---
from invcopilot.security.session import init_security, require_login
init_security()
user = require_login()
# ----------------

st.title("Alpha Stock Picker 🎯")

st.markdown("""
    Build a portfolio by ranking stocks on **Value**, **Quality**, **Momentum**, and **Volatility**.
""")

# --- Sidebar Inputs ---
with st.sidebar:
    st.header("Universe")
    
    univ_source = st.radio("Universe Source", ["Index Member", "EQS Screen"], horizontal=True)
    
    explicit_tickers = None
    
    if univ_source == "Index Member":
        index_code = st.text_input("Index Ticker", value="SPX Index")
    else:
        # EQS Inputs
        eqs_name = st.text_input("Screen Name", placeholder="MyScreen")
        eqs_type = st.selectbox("Type", ["PRIVATE", "GLOBAL"])
        eqs_group = st.text_input("Group (Optional)", placeholder="Folder Name") 
        eqs_pit = st.text_input("PiT Date (YYYYMMDD)", placeholder="Optional")
        
        if st.button("Load EQS Universe"):
            if not eqs_name:
                st.error("Enter Screen Name")
            else:
                with st.spinner("Running Bloomberg EQS..."):
                    from invcopilot.agent.tools_bloomberg_langchain import alpha_eqs_screen
                    # Invoke tool
                    res = alpha_eqs_screen.invoke({
                        "screen_name": eqs_name,
                        "screen_type": eqs_type,
                        "group": eqs_group if eqs_group else None,
                        "pit_date": eqs_pit if eqs_pit else None
                    })
                    
                    if res.get("ok"):
                        st.session_state["eqs_universe_result"] = res
                        st.success(f"Loaded {res.get('row_count')} tickers!")
                    else:
                        st.error(f"EQS Failed: {res.get('error')}")

        # Check loaded universe in session state
        if "eqs_universe_result" in st.session_state:
            eqs_res = st.session_state["eqs_universe_result"]
            st.caption(f"Loaded: {eqs_res.get('row_count')} stocks ({eqs_res.get('col_count')} cols)")
            with st.expander("View EQS Preview"):
                st.dataframe(pd.DataFrame(eqs_res.get("table_preview")))
                
            # Set tickers for generation
            # Note: We need to ensure these persist when "Generate" is clicked.
            # Logic below will pull from session state if source is EQS.
    
    # --- Strategy Advisor ---
    with st.sidebar.expander("🧭 Strategy Advisor", expanded=False):
        adv_horizon = st.radio("Horizon", ["Short-term", "Medium-term", "Long-term"], index=1)
        adv_risk = st.select_slider("Risk Tolerance", ["Low", "Medium", "High"], value="Medium")
        adv_obj = st.selectbox("Objective", ["Balanced", "Defensive", "Trend", "Deep value"])
        
        if st.button("Recommend Settings"):
            from invcopilot.alpha.strategy_advisor import recommend_strategy
            
            # Try to get stats from existing results if available
            cov_stats = {}
            uni_size = 500 # Default assumption
            
            if "stock_picker_result" in st.session_state and st.session_state["stock_picker_result"]:
                try:
                    res_data = st.session_state["stock_picker_result"].get("data", [])
                    meta = st.session_state["stock_picker_result"].get("meta", {})
                    uni_size = meta.get("universe_size", 500)
                except:
                    pass
            
            rec = recommend_strategy(adv_horizon, adv_risk, adv_obj, universe_size=uni_size, coverage_stats=cov_stats)
            st.session_state["advisor_rec"] = rec
            
        if "advisor_rec" in st.session_state:
            rec = st.session_state["advisor_rec"]
            st.info("Recommendation: " + ", ".join(rec["rationale_bullets"][:2]))
            
            # Display proposed weights
            rw = rec["weights"]
            st.caption(f"Weights: Val {rw['value']:.2f}, Qual {rw['quality']:.2f}, Mom {rw['momentum']:.2f}, Vol {rw['low_vol']:.2f}")
            st.caption(f"Method: {rec['construction']}, TopN: {rec['top_n']}, MaxW: {rec['max_weight']}%")
            
            if rec["warnings"]:
                st.warning("\n".join(rec["warnings"]))
                
            if st.button("Apply Recommended Settings"):
                st.session_state["w_val"] = rw["value"]
                st.session_state["w_qual"] = rw["quality"]
                st.session_state["w_mom"] = rw["momentum"]
                st.session_state["w_vol"] = rw["low_vol"]
                
                # Apply construction settings
                st.session_state["sb_method"] = rec["construction"]
                st.session_state["sb_top_n"] = rec["top_n"]
                st.session_state["sb_max_weight"] = rec["max_weight"] / 100.0
                
                st.success("Settings applied! Review below.")
                st.rerun()

    st.sidebar.header("1. Strategy Weights")
    w_value = st.sidebar.slider("Value", 0.0, 1.0, 0.25, 0.05, key="w_val")
    w_quality = st.sidebar.slider("Quality", 0.0, 1.0, 0.25, 0.05, key="w_qual")
    w_momentum = st.sidebar.slider("Momentum", 0.0, 1.0, 0.25, 0.05, key="w_mom")
    w_vol = st.sidebar.slider("Low Volatility", 0.0, 1.0, 0.25, 0.05, key="w_vol")
    
    st.sidebar.header("2. Construction")
    method = st.sidebar.selectbox("Weighting Method", ["risk_parity", "equal_weight", "mean_variance"], key="sb_method")
    top_n = st.sidebar.number_input("Top N Stocks", 5, 100, 20, key="sb_top_n")
    # For Max Weight, user requested slider default 10%
    # Existing code might just use a hardcoded value or input. Let's make it consistent.
    # If previously missing, we add it.
    max_weight = st.sidebar.slider("Max Weight per Stock", 0.05, 0.50, 0.15, 0.01, format="%.2f", key="sb_max_weight")
    
    st.divider()
    btn_generate = st.button("Generate Picks", type="primary")

# --- Main Area ---

# Initialize Session State
if "stock_picker_result" not in st.session_state:
    st.session_state["stock_picker_result"] = None

# Logic: If button clicked, compute and update state.
if btn_generate:
    with st.spinner("Fetching Data, Scoring, and Optimizing... (This calls Bloomberg Realtime)"):
        
        # Prepare params
        target_tickers = None
        target_index = None
        
        if univ_source == "EQS Screen":
             if "eqs_universe_result" not in st.session_state:
                 st.error("Please LOAD the EQS Universe first.")
                 st.stop()
             else:
                 target_tickers = st.session_state["eqs_universe_result"].get("universe")
                 # Ensure not empty
                 if not target_tickers:
                     st.error("Loaded EQS universe is empty.")
                     st.stop()
        else:
             target_index = index_code

        # Construct Pillar Weights map
        # "PE_RATIO": 0.25 etc. 
        # The tool now accepts 'pillar_weights' {VALUE: 0.2, ...}
        
        pillar_map = {
            "VALUE": w_value,
            "QUALITY": w_quality,
            "MOMENTUM": w_momentum,
            "OVERLAY": w_vol # Mapping 'Low Vol' slider to Overlay/Risk pillar
        }
        
        # Normalize to sum to 1.0 (Scoring engine does handle unnormalized, but better to normalize)
        total_w = sum(pillar_map.values())
        if total_w > 0:
            pillar_map = {k: v/total_w for k, v in pillar_map.items()}
            
        result = alpha_recommend_top_stocks.invoke({
            "index_code": target_index if target_index else "N/A", # Ignored if explicit_tickers sent
            "explicit_tickers": target_tickers,
            "as_of": None,
            "top_n": top_n,
            "max_weight": max_weight,
            "method": method,
            "pillar_weights": pillar_map
        })
        
        st.session_state["stock_picker_result"] = result

# Render Result (from State)
result = st.session_state["stock_picker_result"]

if result:
    if result.get("ok"):
        data = result["data"]
        df = pd.DataFrame(data)
        meta = result["meta"]
        
        # Top Summary
        c1, c2, c3 = st.columns(3)
        c1.metric("Universe Size", meta.get("universe_size", "N/A"))
        c2.metric("Selected", len(df))
        c3.metric("Provider", meta.get("provider", "N/A"))
        
        # Charts
        # Charts
        from invcopilot.viz.charts import render_bar_chart
        st.subheader("Portfolio Allocation")
        # Ensure df is sorted by weight
        df = df.sort_values("WEIGHT_PCT", ascending=False)
        render_bar_chart(
             df,
             x="ticker",
             y="WEIGHT_PCT",
             title=f"Top {len(df)} Allocation ({meta.get('method')})",
             height=300
        )
        
        # Detailed Table
        st.subheader("Ranked Selection")
        
        # Format columns
        st.dataframe(
            df.style.background_gradient(subset=["COMPOSITE_SCORE"], cmap="Greens"),
            use_container_width=True
        )
        
        # Download CSV
        csv = df.to_csv(index=False).encode('utf-8')
        
        c_dl1, c_dl2 = st.columns(2)
        c_dl1.download_button(
            "Download CSV",
            csv,
            "alpha_picks.csv",
            "text/csv",
            key='download-csv'
        )
        
        # Download PDF
        from invcopilot.reports.pdf_report import AlphaReportGenerator
        pdf_bytes = AlphaReportGenerator().generate(meta.get("run_id") or "temp", df, meta)
        
        if pdf_bytes:
            c_dl2.download_button(
                "Download Summary (No AI)",
                pdf_bytes,
                "alpha_report_summary.pdf",
                "application/pdf",
                key='download-pdf'
            )
        else:
            c_dl2.error("PDF Generation Failed")
        
        with st.expander("Debugging Trace"):
            st.json(result)
            
        st.divider()
        st.header("📧 Email Report")
        
        c_email, c_send = st.columns([3, 1])
        recipient = c_email.text_input("Recipient Email", placeholder="boss@hedgefund.com")
        
        if c_send.button("Send Report"):
            if not recipient:
                st.error("Please enter an email address.")
            else:
                from invcopilot.utils.email_service import EmailService
                svc = EmailService()
                
                # Check if we have pdf_bytes (summary) or if we want to try to get full report?
                # For now, use the summary PDF generated above (variable 'pdf_bytes')
                # We need to make sure pdf_bytes is available in this scope. It is (defined at line 140).
                
                success = svc.send_portfolio_report(
                    recipient, 
                    df, 
                    meta,
                    pdf_bytes=pdf_bytes,
                    pdf_filename=f"AlphaReport_{meta.get('run_id')[:8]}.pdf"
                )
                
                if success:
                    st.success(f"Report sent to {recipient}!")
                    if svc.mock_mode:
                        st.info("ℹ️ System is in MOCK MODE. Email was logged to System Logs instead of sent via SMTP.")
                else:
                    st.error("Failed to send email. Check System Logs.")
        
        st.divider()
        st.header("🧠 Decision Sheet (Grounded AI)")
        
        with st.expander("Generate Decision Sheet", expanded=True):
            run_id = meta.get("run_id")
            if not run_id:
                st.warning("No Run ID available. Please regenerate picks.")
            else:
                if st.button("Generate Decision Sheet", key="btn_decision"):
                    with st.spinner("Analyzing with Deterministic Policy & Grounded LLM..."):
                         from invcopilot.agent.tools_alpha_ai import alpha_ai_make_decision
                         
                         res = alpha_ai_make_decision.invoke({"run_id": run_id, "top_k": top_n})
                         st.session_state["decision_sheet_result"] = res
                         
                if "decision_sheet_result" in st.session_state and st.session_state["decision_sheet_result"].get("ok"):
                    res = st.session_state["decision_sheet_result"]
                    data = res.get("data", {})
                    recs = data.get("recommendations", [])
                    
                    st.success(f"Generated Decision Sheet ({res.get('source', 'Unknown')})")
                    if res.get("warnings"):
                        st.error("Warnings: " + "; ".join(res.get("warnings")))
                        
                    st.markdown(f"**Summary**: {data.get('run_summary', 'N/A')}")
                    
                    # Diagnostics Display
                    diag = data.get("portfolio_diagnostics", {})
                    if diag:
                        d_c1, d_c2, d_c3 = st.columns(3)
                        
                        conc = diag.get("concentration", {})
                        d_c1.metric("HHI (0-10,000)", conc.get("hhi_10000", "N/A"), help="Herfindahl-Hirschman Index (Scale 0-10000)")
                        d_c1.caption(f"HHI (0-1): {conc.get('hhi_01', 'N/A')}")
                        
                        d_c2.metric("Top 1 %", f"{conc.get('top1_pct', 0):.1f}%")
                        d_c3.metric("Top 5 %", f"{conc.get('top5_pct', 0):.1f}%")
                        
                        # Missing Data
                        miss = diag.get("missing", {})
                        if miss:
                             with st.expander("missing data details"):
                                 if miss.get("systematic"):
                                     st.error(f"Systematic (>80%): {', '.join(miss['systematic'].keys())}")
                                 if miss.get("critical"):
                                     st.warning(f"Critical: {', '.join(miss['critical'].keys())}")
                                 if miss.get("optional"):
                                     st.info(f"Optional: {', '.join(miss['optional'].keys())}")
                    
                    # Main Decision Table
                    # Data now in "rows"
                    rows = data.get("rows", [])
                    # Support legacy recommendations key if rows missing
                    if not rows and "recommendations" in data:
                        rows = data.get("recommendations")
                        
                    table_rows = []
                    for r in rows:
                        mod_w = r.get("model_weight_pct", 0.0)
                        sug_w = r.get("suggested_weight_pct", r.get("size_pct", 0.0))
                        mult = r.get("applied_multiplier", 1.0)
                        
                        # Format reasons lists for table
                        reasons_str = ", ".join(r.get("reasons", []) if isinstance(r.get("reasons"), list) else [str(r.get("reasons"))])
                        # Truncate if too long?
                        
                        table_rows.append({
                            "Ticker": r.get("ticker"),
                            "Action": r.get("action"),
                            "Suggested %": f"{sug_w:.1f}%",
                            "Model %": f"{mod_w:.1f}%",
                            "Mult": f"x{mult:.1f}",
                            "Confidence": r.get("confidence"),
                            "Reasons / Margins": reasons_str,
                            "Risks": ", ".join(r.get("risks", []) or [])
                        })
                        
                    if table_rows:
                        st.write("### Active Recommendations")
                        st.dataframe(pd.DataFrame(table_rows), use_container_width=True)
                        
                    # Watchlist
                    watchlist = data.get("watchlist", [])
                    if watchlist:
                        st.write("### Watchlist (0% Allocation)")
                        st.info(f"The following tickers were moved to watchlist due to LOW confidence or policy rules: {', '.join(watchlist)}")
                elif "decision_sheet_result" in st.session_state:
                     st.error(f"Failed: {st.session_state['decision_sheet_result'].get('error')}")

        st.divider()
        st.header("⚡ Execution")
        with st.expander("Create IBKR Draft Orders", expanded=True):
             run_id = meta.get("run_id")
             if not run_id:
                 st.warning("No Run ID available. Please regenerate picks.")
             else:
                 c_exec1, c_exec2, c_exec3 = st.columns(3)
                 notional = c_exec1.number_input("Total Notional (USD)", min_value=1000.0, value=100000.0, step=1000.0)
                 order_type = c_exec2.selectbox("Order Type", ["LMT", "MKT"])
                 buffer_bps = c_exec3.number_input("Limit Buffer (bps)", value=10)
                 
                 if st.button("Generate IBKR Drafts"):
                     with st.spinner("Fetching Live Prices & Generating Drafts..."):
                         from invcopilot.execution.alpha_to_drafts import create_drafts_from_run
                         
                         exec_res = create_drafts_from_run(
                             run_id=run_id,
                             total_notional_usd=notional,
                             price_buffer_bps=buffer_bps,
                             order_type=order_type
                         )
                         
                         if exec_res.get("ok"):
                             st.success(f"Generated {exec_res.get('count')} Drafts!")
                             st.dataframe(exec_res.get("drafts"))
                             
                             if exec_res.get("errors"):
                                 with st.expander("Skipped Items / Errors", expanded=True):
                                     st.warning("Some items were skipped:")
                                     for err in exec_res.get("errors"):
                                         st.write(f"- {err}")
                                         
                             st.info("Go to **Paper Trading Manager** tab to review and submit.")
                         else:
                             st.error(f"Execution Generation Failed: {exec_res.get('error')}")
                             if exec_res.get("errors"):
                                 st.error(exec_res.get("errors"))

    else:
        st.error(f"Generation Failed: {result.get('error')}")
        if "meta" in result:
            st.write(result["meta"])
else:
    st.info("Adjust settings in the sidebar and click **Generate Picks** to run the Alpha Pipeline.")
