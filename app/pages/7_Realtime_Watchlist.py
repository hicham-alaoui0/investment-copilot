import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
import time
from invcopilot.bloomberg.realtime import RealtimeStreamer

st.set_page_config(page_title="Watchlist - Investment Copilot")
st.title("Realtime Watchlist")

# Singleton Access via Cache Resource? 
# Streamlit re-runs script. We need a persistent handle.
# Classes with __new__ singleton pattern work even with reload if import is cached, 
# but Streamlit's class reloading might break it.
# Ideally use st.cache_resource

@st.cache_resource
def get_streamer():
    return RealtimeStreamer()

streamer = get_streamer()

# Setup
default_tickers = ["SPX Index", "EURUSD Curncy", "CL1 Comdty", "AAPL US Equity"]
tickers = st.multiselect("Tickers", default_tickers + ["MSFT US Equity", "BTCUSD Curncy"], default=default_tickers)
fields = st.multiselect("Fields", ["LAST_PRICE", "BID", "ASK", "PCT_CHG_1D_RT"], default=["LAST_PRICE", "PCT_CHG_1D_RT"])

col1, col2, col3 = st.columns(3)

with col1:
    if st.button("Start Streaming"):
        subs = {t: fields for t in tickers}
        err = streamer.start_stream(subs)
        if err:
            st.error(f"Start Failed: {err.message}")
        else:
            st.success("Streaming Started")

with col2:
    if st.button("Stop Streaming"):
        streamer.stop_stream()
        st.warning("Streaming Stopped")

with col3:
    if st.button("Force Snapshot"):
        pass

# Auto Refresh Loop
if st.toggle("Auto-Refresh (1s)", value=True):
    time.sleep(1)
    st.rerun()

# Display
df = streamer.get_snapshot()
if not df.empty:
    # Ensure all requested fields are columns
    for f in fields:
        if f not in df.columns:
            df[f] = None
            
    # Display logic
    # Highlight changes? 
    # For now just simple table
    
    # Sort by ticker
    df = df.sort_index()
    
    st.dataframe(
        df[["_last_update"] + fields],
        use_container_width=True,
        column_config={
            "_last_update": st.column_config.DatetimeColumn("Last Update", format="HH:mm:ss.SS")
        }
    )
else:
    st.info("No data yet. Press 'Start Streaming'.")
