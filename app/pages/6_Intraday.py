import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
from datetime import datetime, timedelta, time
import altair as alt
from invcopilot.bloomberg.session import BlpSessionManager
from invcopilot.bloomberg.intraday import IntradayService
from invcopilot.utils.time import now_utc

st.set_page_config(page_title="Intraday - Investment Copilot")
st.title("Intraday Analysis")

col1, col2 = st.columns(2)
with col1:
    ticker = st.text_input("Ticker", "SPX Index")
    event_type = st.selectbox("Event Type", ["TRADE", "BID", "ASK"], index=0)

with col2:
    interval = st.number_input("Interval (Minutes)", min_value=1, max_value=240, value=60)
    
# Date selection
today = now_utc().date()
search_date = st.date_input("Date", today)

# Time Range
time_col1, time_col2 = st.columns(2)
with time_col1:
    start_time = st.time_input("Start Time (Local)", time(9, 30))
with time_col2:
    end_time = st.time_input("End Time (Local)", time(16, 0))

if st.button("Fetch Bars"):
    with st.spinner("Fetching Intraday Bars..."):
        session = BlpSessionManager()
        svc = IntradayService(session)
        
        # Combine Date + Time
        # Note: This constructs naive datetime, need more rigorous TZ handling for production
        # Assuming user inputs Local time and machine is local to Bloomberg terminal
        start_dt = datetime.combine(search_date, start_time)
        end_dt = datetime.combine(search_date, end_time)
        
        result = svc.get_intraday_bars(
            security=ticker,
            event_type=event_type,
            interval_min=interval,
            start_dt_utc=start_dt, # Passing as is, assuming Session handles TZ or treats as local
            end_dt_utc=end_dt
        )
        
        if result.ok:
            df = result.data
            st.success(f"Fetched {len(df)} bars")
            
            # Chart
            if not df.empty:
                chart_df = df.reset_index()
                base = alt.Chart(chart_df).encode(x='time:T')
                
                line = base.mark_line().encode(
                    y=alt.Y('close:Q', scale=alt.Scale(zero=False))
                )
                
                # Volume bar?
                
                st.altair_chart(line.interactive(), use_container_width=True)
                st.dataframe(df)
        else:
            st.error("Fetch Failed")
            st.write(result.error)
            
st.markdown("---")
st.subheader("Raw Ticks (Last 5 Minutes)")
if st.button("Fetch Recent Ticks"):
     with st.spinner("Fetching Ticks..."):
        session = BlpSessionManager()
        svc = IntradayService(session)
        
        end_dt = datetime.now()
        start_dt = end_dt - timedelta(minutes=5)
        
        result = svc.get_intraday_ticks(
            security=ticker,
            event_types=["TRADE", "BEST_BID", "BEST_ASK"],
            start_dt_utc=start_dt,
            end_dt_utc=end_dt
        )
        
        if result.ok:
             st.dataframe(result.data, use_container_width=True)
        else:
             st.write(result.error)
