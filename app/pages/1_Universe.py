import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
from datetime import date
from invcopilot.data.universe import fetch_universe
from invcopilot.utils.time import now_utc

st.set_page_config(page_title="Universe - Investment Copilot")
st.title("Investment Universe")

# --- Inputs ---
st.sidebar.header("Screening Criteria")
as_of_input = st.sidebar.date_input("As Of Date", value=now_utc().date())
index_code = st.sidebar.text_input("Index Code", value="SPX Index")
# min_price = st.sidebar.number_input("Min Price ($)", min_value=0.0, value=0.0, step=1.0)
# min_adv = st.sidebar.number_input("Min ADV ($M)", min_value=0.0, value=0.0, step=1.0)

st.info("Note: Price/ADV filters currently disabled until data layer update.")

if st.button("Load Universe"):
    with st.spinner("Fetching universe (Priority: BBG -> FS)..."):
        result = fetch_universe(
            index_code=index_code,
            as_of=as_of_input
        )
        
        if result.ok and result.data:
            tickers = result.data
            st.success(f"Loaded {len(tickers)} tickers from {result.meta.get('provider', 'Unknown')}.")
            
            # Allow selection
            selected_tickers = st.multiselect("Select Tickers for Analysis", tickers, default=tickers[:5] if len(tickers)>5 else tickers)
            
            # Store in session state for Prices page
            st.session_state["universe"] = selected_tickers
            st.dataframe(pd.DataFrame(tickers, columns=["Ticker"]))
            
        else:
            err = result.error
            if err:
                st.error(f"Error ({err.provider}): {err.message}")
                if err.details:
                    st.info(f"Details: {err.details}")
            else:
                st.error("Unknown error occurred")
