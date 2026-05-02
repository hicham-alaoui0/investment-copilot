import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
from datetime import date, timedelta
from invcopilot.data.prices import fetch_prices
from invcopilot.utils.time import now_utc

st.set_page_config(page_title="Prices - Investment Copilot")
st.title("Market Prices")

# --- Inputs ---
st.sidebar.header("Parameters")
start_date = st.sidebar.date_input("Start Date", value=now_utc().date() - timedelta(days=365))
end_date = st.sidebar.date_input("End Date", value=now_utc().date())
field = st.sidebar.text_input("Field", "PX_LAST")
interval = st.sidebar.selectbox("Interval", ["1d", "1h", "5m", "1m"], index=0)

# Ticker Selection
# Use session state from Universe if available
default_tickers = st.session_state.get("universe", ["AAPL US Equity", "MSFT US Equity"])
# Extract ticker strings if defaults are not strings (sanity check)
if default_tickers and isinstance(default_tickers[0], list): 
    # Just in case
    pass

tickers_input = st.multiselect(
    "Select Tickers",
    options=default_tickers + ["GOOG US Equity", "AMZN US Equity"], # Add some commons
    default=default_tickers
)

if st.button("Fetch Prices"):
    if not tickers_input:
        st.warning("Please select at least one ticker.")
    else:
        with st.spinner(f"Fetching prices ({interval})..."):
            result = fetch_prices(
                tickers=tickers_input,
                field=field,
                start=start_date,
                end=end_date,
                interval=interval
            )
            
            if result.ok and result.data is not None:
                df = result.data
                source = result.meta.get("source", "Unknown")
                provider = result.meta.get("provider", "Unknown")
                
                st.success(f"Data Loaded via {source} ({provider})")
                
                # Validation check for 'no synthetic data' -> if df is empty or all NaNs
                if df.empty or df.isna().all().all():
                     st.warning("Data returned was empty.")
                else:
                    tab1, tab2 = st.tabs(["Chart", "Data"])
                    
                    with tab1:
                        # Use Altair for dynamic Y-axis scaling
                        import altair as alt
                        
                        # Convert to Long Format for Altair
                        # Index is Date -> Reset Index
                        df_chart = df.reset_index().melt('index', var_name='Ticker', value_name='Price')
                        
                        chart = alt.Chart(df_chart).mark_line().encode(
                            x=alt.X('index:T', title='Date'),
                            y=alt.Y('Price:Q', scale=alt.Scale(zero=False), title='Price'),
                            color='Ticker:N',
                            tooltip=['index', 'Ticker', 'Price']
                        ).interactive()
                        
                        st.altair_chart(chart, use_container_width=True)
                    
                    with tab2:
                        st.dataframe(df)
            else:
                err = result.error
                st.error("Data not available")
                if err:
                    with st.expander("Error Details"):
                        st.write(f"**Provider**: {err.provider}")
                        st.write(f"**Message**: {err.message}")
                        st.write(f"**Details**: {err.details}")
