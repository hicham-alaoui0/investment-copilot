"""IBKR Execution Monitoring."""
import duckdb
import pandas as pd
from datetime import datetime
from ib_insync import IB, Order, Trade, Fill, Execution
from typing import Tuple, Dict, Any, List

from invcopilot.logging import get_logger
from invcopilot.brokers.ibkr.client import IBClient
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.providers.base import ProviderResult, ProviderError

logger = get_logger(__name__)

class IBMonitor:
    """Monitors IBKR state and persists to DuckDB."""
    
    def __init__(self, client: IBClient = None):
        if client:
            self.client = client
        else:
             self.client = IBClient()
             
    def _link_orders_to_drafts(self, orders_df: pd.DataFrame) -> pd.DataFrame:
        """Enrich orders with draft_id and run_id from local DB if known."""
        if orders_df.empty: return orders_df
        
        try:
            conn = duckdb.connect(DB_PATH)
            # ibkr_orders has mapping draft_id <-> order_id
            # order_drafts has run_id? Wait, order_drafts schema doesn't have run_id officially in create stmt yet?
            # Let's check schema. We missed adding run_id to order_drafts in previous tasks?
            # Actually we just persist payload.
            # But we can link order_id -> draft_id via ibkr_orders table.
            
            mapping_df = conn.execute("""
                SELECT CAST(order_id AS INTEGER) as order_id, draft_id 
                FROM ibkr_orders 
                WHERE order_id IS NOT NULL
            """).fetch_df()
            
            conn.close()
            
            if not mapping_df.empty:
                orders_df = orders_df.merge(mapping_df, on="order_id", how="left")
            else:
                orders_df["draft_id"] = None
                
            orders_df["run_id"] = None # Placeholder until we persist run_id in drafts
            return orders_df
            
        except Exception as e:
            logger.error("Failed to link drafts", error=str(e))
            orders_df["draft_id"] = None
            orders_df["run_id"] = None
            return orders_df

    def fetch_open_orders(self) -> ProviderResult:
        """Fetch open orders, persist status snapshot."""
        # Connect
        res = self.client._connect()
        if not res.ok: return res
        
        try:
            orders = self.client.ib.reqOpenOrders()
            # Also get trades for status? ib.openTrades() might be better suited if available?
            # ib.reqOpenOrders() returns list of Order.
            # To get Status, we need the Trade object usually, or OrderStatus.
            # ib.openTrades() returns list of Trade objects which contain order + status.
            trades = self.client.ib.openTrades()
            
            data = []
            ts = datetime.utcnow()
            
            for t in trades:
                o = t.order
                s = t.orderStatus
                c = t.contract
                
                data.append({
                    "ts_utc": ts,
                    "order_id": o.orderId,
                    "perm_id": o.permId,
                    "client_id": o.clientId,
                    "symbol": c.symbol,
                    "action": o.action,
                    "order_type": o.orderType,
                    "lmt_price": o.lmtPrice,
                    "total_qty": o.totalQuantity,
                    "filled_qty": s.filled,
                    "remaining_qty": s.remaining,
                    "avg_fill_price": s.avgFillPrice,
                    "status": s.status,
                    "last_error": t.log[-1].message if t.log else ""
                })
            
            df = pd.DataFrame(data)
            df = self._link_orders_to_drafts(df)
            
            if not df.empty:
                # Upsert to ibkr_order_status
                # We log EVERY snapshot to see history of changes? Key is (order_id, ts)
                # Yes, persist.
                conn = duckdb.connect(DB_PATH)
                conn.register("df_status", df)
                # Ensure missing cols exist
                if "draft_id" not in df.columns: df["draft_id"] = None
                if "run_id" not in df.columns: df["run_id"] = None
                
                conn.execute("""
                    INSERT INTO ibkr_order_status 
                    SELECT ts_utc, order_id, perm_id, client_id, symbol, action, order_type, 
                           lmt_price, total_qty, filled_qty, remaining_qty, avg_fill_price, 
                           status, last_error, draft_id, run_id 
                    FROM df_status
                """)
                conn.close()
                
            return ProviderResult(ok=True, data=df)
            
        except Exception as e:
            msg = f"Fetch Open Orders failed: {e}"
            logger.error(msg)
            return ProviderResult(ok=False, error=ProviderError(provider="ibkr", operation="monitor_orders", message=msg))

    def fetch_trades_and_fills(self) -> ProviderResult:
        """Fetch all fills for the day."""
        res = self.client._connect()
        if not res.ok: return res
        
        try:
            # ib.fills() returns list of Fill derived from execDetails
            fills = self.client.ib.fills()
            # or reqExecutions? reqExecutions(ExecutionFilter())
            # ib.fills() contains all fills for the session/reconnect?
            # Better to explicitly reqExecutions to be sure?
            # ib.reqExecutions() returns list of (Execution, Contract) tuple?
            # Wait, reqExecutions is async/event based usually.
            # ib.reqExecutions returns nothing, but populates 'executions' list or emits events.
            # ib_insync wrapper: ib.reqExecutions(ExecutionFilter()) returns list of Execution (Execution object?)
            # Actually returns list of `Fill` objects (contract, execution, commissionReport, time).
            
            fills_list = self.client.ib.reqExecutions() 
            
            data = []
            ts = datetime.utcnow()
            
            for f in fills_list:
                exc = f.execution
                ctr = f.contract
                
                data.append({
                    "ts_utc": exc.time, # Execution time
                    "exec_id": exc.execId,
                    "order_id": exc.orderId,
                    "perm_id": exc.permId,
                    "symbol": ctr.symbol,
                    "side": exc.side,
                    "qty": exc.shares,
                    "price": exc.price,
                    "commission": f.commissionReport.commission if f.commissionReport else 0.0,
                    "currency": ctr.currency,
                    "exchange": exc.exchange,
                    "acct": exc.acctNumber
                })
                
            df = pd.DataFrame(data)
            df = self._link_orders_to_drafts(df)
            
            if not df.empty:
                # Upsert to ibkr_fills (unique by exec_id)
                conn = duckdb.connect(DB_PATH)
                conn.register("df_fills", df)
                if "draft_id" not in df.columns: df["draft_id"] = None
                if "run_id" not in df.columns: df["run_id"] = None
                
                # Use ON CONFLICT DO NOTHING
                conn.execute("""
                    INSERT INTO ibkr_fills 
                    SELECT CAST(ts_utc AS TIMESTAMP), exec_id, order_id, perm_id, symbol, side, qty, price, commission, currency, exchange, acct, draft_id, run_id
                    FROM df_fills
                    ON CONFLICT (exec_id) DO NOTHING
                """)
                conn.close()
                
            return ProviderResult(ok=True, data=df)
            
        except Exception as e:
            return ProviderResult(ok=False, error=ProviderError(provider="ibkr", operation="monitor_fills", message=str(e)))

    def fetch_positions(self) -> ProviderResult:
        """Snapshot current positions."""
        res = self.client.get_positions()
        if not res.ok: return res
        
        data = res.data
        if data.empty: return res
        
        try:
            # Data cols: account, symbol, secType, conId, position, avgCost
            # We want to enrich with market price if possible?
            # get_positions usually doesn't have market price/PnL unless we subscribe.
            # get_account_summary MIGHT have PnL per account but not per pos.
            # ib.portfolio() returns 'PortfolioItem' which has marketPrice, marketValue, averageCost, unrealizedPNL, realizedPNL.
            # Let's switch to using ib.portfolio() instead of positions() for richer data.
            
            # Re-fetch using portfolio
            pf_items = self.client.ib.portfolio()
            
            pf_data = []
            ts = datetime.utcnow()
            
            for p in pf_items:
                pf_data.append({
                    "ts_utc": ts,
                    "acct": p.account,
                    "symbol": p.contract.symbol,
                    "position": p.position,
                    "avg_cost": p.averageCost,
                    "market_price": p.marketPrice,
                    "market_value": p.marketValue,
                    "unrealized_pnl": p.unrealizedPNL,
                    "realized_pnl": p.realizedPNL,
                    "currency": p.contract.currency
                })
                
            df = pd.DataFrame(pf_data)
            if not df.empty:
                conn = duckdb.connect(DB_PATH)
                conn.register("df_pf", df)
                conn.execute("INSERT INTO ibkr_positions_snapshots SELECT * FROM df_pf")
                conn.close()
                
            return ProviderResult(ok=True, data=df)
            
        except Exception as e:
            return ProviderResult(ok=False, error=ProviderError(provider="ibkr", operation="monitor_pos", message=str(e)))
