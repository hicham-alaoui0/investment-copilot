"""LangChain tools for IBKR Execution Monitoring."""
import duckdb
import pandas as pd
from typing import Dict, Any, Optional
from langchain_core.tools import tool

from invcopilot.logging import get_logger
from invcopilot.config import settings
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.brokers.ibkr.client import IBClient
from invcopilot.brokers.ibkr.monitor import IBMonitor
from invcopilot.brokers.ibkr.performance import PerformanceAnalyzer
from invcopilot.agent.tools_alpha_langchain import _audit_tool

logger = get_logger(__name__)

@tool
@_audit_tool
def ibkr_check_orders(run_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Check the status of active and recent orders.
    Refreshes data from IBKR before answering.
    """
    if settings.IBKR_MODE.lower() != "paper":
        return {"ok": False, "error": "Restricted to PAPER mode."}
        
    client = IBClient()
    monitor = IBMonitor(client)
    
    # 1. Sync
    res = monitor.fetch_open_orders()
    if not res.ok:
        return {"ok": False, "error": f"Failed to sync orders: {res.error}"}
        
    # 2. Query Summary
    try:
        conn = duckdb.connect(DB_PATH)
        query = "SELECT * FROM ibkr_order_status ORDER BY ts_utc DESC LIMIT 50"
        
        # If run_id needed, filter?
        # Note: run_id might be null in DB if not linked.
        if run_id:
            query = f"SELECT * FROM ibkr_order_status WHERE run_id = '{run_id}' ORDER BY ts_utc DESC LIMIT 50"
            
        df = conn.execute(query).fetch_df()
        conn.close()
        
        if df.empty:
            return {"ok": True, "summary": "No orders found.", "data": []}
            
        # Summarize status counts
        status_counts = df['status'].value_counts().to_dict()
        
        # Preview latest 5
        preview = f"### Order Status Summary\nCounts: {status_counts}\n\nLatest Updates:\n"
        preview += df.head(5)[['symbol', 'action', 'status', 'filled_qty', 'total_qty']].to_markdown(index=False)
        
        return {
            "ok": True,
            "summary": str(status_counts),
            "data": df.to_dict(orient="records"),
            "preview_md": preview
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

@tool
@_audit_tool
def ibkr_check_fills(run_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Check for executed trades (fills).
    Refreshes data from IBKR before answering.
    """
    if settings.IBKR_MODE.lower() != "paper":
        return {"ok": False, "error": "Restricted to PAPER mode."}
        
    client = IBClient()
    monitor = IBMonitor(client)
    
    # 1. Sync
    res = monitor.fetch_trades_and_fills()
    if not res.ok:
        return {"ok": False, "error": f"Failed to sync fills: {res.error}"}
        
    # 2. Query
    try:
        conn = duckdb.connect(DB_PATH)
        query = "SELECT * FROM ibkr_fills ORDER BY ts_utc DESC LIMIT 50"
        if run_id:
             query = f"SELECT * FROM ibkr_fills WHERE run_id = '{run_id}' ORDER BY ts_utc DESC LIMIT 50"
             
        df = conn.execute(query).fetch_df()
        conn.close()
        
        if df.empty:
             return {"ok": True, "summary": "No fills found.", "data": []}
             
        total_comm = df['commission'].sum()
        total_shares = df['qty'].sum()
        
        preview = f"### Fills Summary\nTotal Volume: {total_shares}\nTotal Comm: ${total_comm:.2f}\n\nLatest Trades:\n"
        preview += df.head(5)[['symbol', 'side', 'qty', 'price', 'ts_utc']].to_markdown(index=False)
        
        return {
            "ok": True,
            "summary": f"Executed {len(df)} trades.",
            "data": df.to_dict(orient="records"),
            "preview_md": preview
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

@tool
@_audit_tool
def ibkr_get_positions() -> Dict[str, Any]:
    """
    Get current portfolio positions and PnL Snapshot.
    """
    if settings.IBKR_MODE.lower() != "paper":
        return {"ok": False, "error": "Restricted to PAPER mode."}
        
    client = IBClient()
    monitor = IBMonitor(client)
    
    res = monitor.fetch_positions()
    if not res.ok:
         return {"ok": False, "error": str(res.error)}
         
    df = res.data
    if df.empty:
         return {"ok": True, "data": [], "preview_md": "No active positions."}
         
    total_unrealized = df['unrealized_pnl'].sum() if 'unrealized_pnl' in df.columns else 0.0
    
    preview = f"### Portfolio Snapshot\nTotal Unrealized PnL: ${total_unrealized:,.2f}\n\nPositions:\n"
    preview += df[['symbol', 'position', 'market_value', 'unrealized_pnl']].to_markdown(index=False)
    
    return {
        "ok": True,
        "data": df.to_dict(orient="records"),
        "preview_md": preview
    }

@tool
@_audit_tool
def ibkr_get_performance(window_hours: int = 24) -> Dict[str, Any]:
    """
    Get NAV and PnL performance history.
    """
    if settings.IBKR_MODE.lower() != "paper":
        return {"ok": False, "error": "Restricted to PAPER mode."}
        
    client = IBClient()
    perf = PerformanceAnalyzer(client)
    
    # Sync current state first
    perf.capture_nav_snapshot()
    perf.capture_live_pnl()
    
    try:
        conn = duckdb.connect(DB_PATH)
        # Get start time
        start_ts = pd.Timestamp.now() - pd.Timedelta(hours=window_hours)
        
        nav_df = conn.execute("""
            SELECT ts_utc, net_liquidation 
            FROM ibkr_nav_snapshots 
            WHERE ts_utc >= ? 
            ORDER BY ts_utc ASC
        """, (start_ts,)).fetch_df()
        
        conn.close()
        
        if nav_df.empty:
            return {"ok": False, "error": "No NAV history available."}
            
        start_nav = nav_df.iloc[0]['net_liquidation']
        end_nav = nav_df.iloc[-1]['net_liquidation']
        chg = end_nav - start_nav
        pct = (chg / start_nav) * 100 if start_nav != 0 else 0.0
        
        preview = f"### Performance (Last {window_hours}h)\nStart NAV: ${start_nav:,.2f}\nEnd NAV: ${end_nav:,.2f}\nChange: ${chg:,.2f} ({pct:.2f}%)"
        
        return {
            "ok": True,
            "nav_history_count": len(nav_df),
            "start_nav": start_nav,
            "end_nav": end_nav,
            "perf_formatted": f"{pct:.2f}%",
            "preview_md": preview
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
