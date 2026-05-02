import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
from datetime import date

from invcopilot.reports.daily_brief import generate_daily_brief

st.set_page_config(page_title="Daily Brief - Investment Copilot", layout="wide")
st.title("Daily Market Brief")

# --- Inputs ---
with st.sidebar:
    st.header("Configuration")
    index_code = st.text_input("Index Code", "SPX Index")
    as_of = st.date_input("As Of Date", date.today())
    top_n = st.number_input("Top N items", min_value=5, max_value=50, value=15)
    
    generate_btn = st.button("Generate Brief", type="primary")

# --- Main ---
if generate_btn:
    with st.spinner("Generating Daily Brief..."):
        result = generate_daily_brief(index_code, as_of, top_n=top_n)
        
    if not result.ok:
        st.error(f"Failed to generate brief: {result.error}")
    else:            
        # 1. Summary
        st.markdown(result.summary_markdown)
        
        # 2. Warnings / Meta
        if result.meta.get("warnings"):
            for w in result.meta["warnings"]:
                st.warning(f"⚠️ {w}")
                
        with st.expander("Diagnostics & Data Quality", expanded=False):
            st.json(result.meta)

        # 3. Top Movers Tabs
        tab1, tab2, tab3, tab4 = st.tabs(["Top Gainers (1D)", "Top Losers (1D)", "Top Gainers (5D)", "Sector Summary"])
        
        # Helper to format
        def show_table(df):
            if df is None or df.empty:
                st.info("No data available.")
                return
            
            # Format columns
            cols_to_format = ["Last_Px", "Return_1D", "Return_5D", "CUR_MKT_CAP"]
            style_dict = {
                "Return_1D": "{:.2%}",
                "Return_5D": "{:.2%}",
                "Last_Px": "{:.2f}",
                "CUR_MKT_CAP": "{:,.0f}"
            }
            # Only apply if col exists
            final_style = {k: v for k, v in style_dict.items() if k in df.columns}
            
            st.dataframe(df.style.format(final_style), use_container_width=True)

        with tab1:
            show_table(result.top_gainers_1d)
            
        with tab2:
            show_table(result.top_losers_1d)
            
        with tab3:
            show_table(result.top_movers_5d)
            
        with tab4:
            if result.sector_summary is not None:
                st.dataframe(
                    result.sector_summary.style.format({
                        "Avg_1D_Ret": "{:.2%}", 
                        "Total_Count": "{:.0f}"
                    }), 
                    use_container_width=True
                )
            else:
                st.info("Sector data unavailable.")

        # 4. Export (Optional simple text download)
        st.download_button(
            "Download Brief (Markdown)",
            data=result.summary_markdown,
            file_name=f"DailyBrief_{index_code}_{as_of}.md",
            mime="text/markdown"
        )
