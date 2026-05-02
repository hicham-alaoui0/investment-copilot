"""Execution Monitoring Dashboard."""
import streamlit as st
from invcopilot.security.session import init_security, require_login
init_security()
require_login()
import pandas as pd
import duckdb
import plotly.express as px
import time
from datetime import datetime

from invcopilot.config import settings

import asyncio
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from invcopilot.brokers.ibkr.client import IBClient
from invcopilot.brokers.ibkr.monitor import IBMonitor
from invcopilot.brokers.ibkr.performance import PerformanceAnalyzer
from invcopilot.storage.duckdb_cache import DB_PATH

st.set_page_config(page_title="Execution Monitor", layout="wide")

st.title("📡 Execution Monitor")

# Sidebar Controls
st.sidebar.header("Controls")
auto_refresh = st.sidebar.toggle("Auto-Capture & Refresh (60s)", value=False)
run_once = st.sidebar.button("Capture Snapshot Now")

if settings.IBKR_MODE != "paper":
    st.sidebar.warning("⚠️ Live Mode Active. Be watchful.")

# Logic: Capture Data
if run_once or (auto_refresh and "last_capture" not in st.session_state):
    with st.spinner("Capturing Snapshot..."):
        client = IBClient()
        monitor = IBMonitor(client)
        perf = PerformanceAnalyzer(client)
        
        try:
            # 1. Open Orders
            monitor.fetch_open_orders()
            # 2. Fills
            monitor.fetch_trades_and_fills()
            # 3. Positions
            monitor.fetch_positions()
            # 4. NAV/PnL
            perf.capture_nav_snapshot()
            perf.capture_live_pnl()
            
            st.session_state["last_capture"] = datetime.now()
            st.toast("Snapshot Captured!", icon="✅")
        except Exception as e:
            st.error(f"Capture Failed: {e}")

if auto_refresh:
    st.sidebar.info(f"Auto-refresh active. Last: {st.session_state.get('last_capture', 'Never').strftime('%H:%M:%S')}")
    time.sleep(60)
    st.rerun()

# --- tabs ---
tabs = st.tabs(["Orders", "Fills", "Positions", "Performance (NAV)"])

# 1. Orders
with tabs[0]:
    st.subheader("Order Status Stream")
    try:
        conn = duckdb.connect(DB_PATH)
        orders_df = conn.execute("""
            SELECT * FROM ibkr_order_status 
            ORDER BY ts_utc DESC 
            LIMIT 100
        """).fetch_df()
        conn.close()
        
        if not orders_df.empty:
            st.dataframe(orders_df, use_container_width=True)
        else:
            st.info("No order status history found.")
    except Exception as e:
        st.error(str(e))

# 2. Fills
with tabs[1]:
    st.subheader("Execution History (Fills)")
    try:
        conn = duckdb.connect(DB_PATH)
        fills_df = conn.execute("""
            SELECT * FROM ibkr_fills 
            ORDER BY ts_utc DESC 
            LIMIT 100
        """).fetch_df()
        conn.close()
        
        if not fills_df.empty:
            # Calculate implied PnL if possible?
            # Basic stats
            c1, c2, c3 = st.columns(3)
            c1.metric("Total Commisions", f"${fills_df['commission'].sum():.2f}")
            c2.metric("Volume Shares", f"{fills_df['qty'].sum():,.0f}")
            c3.metric("Trade Count", len(fills_df))
            
            st.dataframe(fills_df, use_container_width=True)
        else:
            st.info("No fills recorded.")
    except Exception as e:
        st.error(str(e))

# 3. Positions
with tabs[2]:
    st.subheader("Portfolio Composition")
    try:
        conn = duckdb.connect(DB_PATH)
        # Get latest snapshot per symbol
        # We need to find the latest ts_utc
        
        # Subquery for max ts
        pos_df = conn.execute("""
            WITH latest AS (
                SELECT MAX(ts_utc) as max_ts FROM ibkr_positions_snapshots
            )
            SELECT * FROM ibkr_positions_snapshots 
            WHERE ts_utc = (SELECT max_ts FROM latest)
            ORDER BY market_value DESC
        """).fetch_df()
        conn.close()
        
        if not pos_df.empty:
            ts = pos_df.iloc[0]['ts_utc']
            st.caption(f"Snapshot Time: {ts}")
            
            c1, c2, c3 = st.columns(3)
            total_mv = pos_df['market_value'].sum()
            total_unrealized = pos_df['unrealized_pnl'].sum()
            
            c1.metric("Total Market Value", f"${total_mv:,.2f}")
            c2.metric("Unrealized PnL", f"${total_unrealized:,.2f}")
            
            st.dataframe(pos_df, use_container_width=True)
            
            # Bar chart (Sorted by Weight)
            from invcopilot.viz.charts import render_bar_chart
            render_bar_chart(
                pos_df,
                x="symbol",
                y="market_value",
                title="Allocation by Market Value",
                height=350
            )
            
        else:
            st.info("No position snapshots found.")
            
    except Exception as e:
        st.error(str(e))

# 4. Performance
with tabs[3]:
    st.subheader("NAV Growth")
    try:
        conn = duckdb.connect(DB_PATH)
        nav_df = conn.execute("""
            SELECT ts_utc, net_liquidation, total_cash_value, gross_position_value 
            FROM ibkr_nav_snapshots 
            ORDER BY ts_utc ASC
        """).fetch_df()
        conn.close()
        
        if not nav_df.empty:
            # Line chart
            # Melt for multi-series
            nav_melt = nav_df.melt(id_vars='ts_utc', value_vars=['net_liquidation', 'gross_position_value'], var_name='Metric', value_name='Value')
            
            from invcopilot.viz.charts import render_line_chart
            render_line_chart(
                nav_melt,
                x='ts_utc',
                y='Value',
                series='Metric',
                title="Net Liquidation vs Gross Exposure",
                height=350
            )
            
            st.dataframe(nav_df.sort_values("ts_utc", ascending=False).head(50))
        else:
            st.info("No NAV history yet. Enable Auto-Capture to build history.")
            
    except Exception as e:
        st.error(str(e))
