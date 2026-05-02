"""IBKR Client Wrapper."""
import asyncio
# Fix for Streamlit/Threaded environments where no event loop exists by default
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

import pandas as pd
from typing import Dict, Any, List, Optional
from ib_insync import IB, util
from invcopilot.config import settings
from invcopilot.logging import get_logger
from invcopilot.utils.errors import ProviderError
from invcopilot.providers.base import ProviderResult

logger = get_logger(__name__)

class IBClient:
    """Wrapper for ib_insync.IB to handle connection and data fetching safely."""
    

    def __init__(self):
        # STREAMLIT FIX: Ensure event loop exists in this thread
        try:
            asyncio.get_event_loop()
        except RuntimeError:
            asyncio.set_event_loop(asyncio.new_event_loop())
            
        self.ib = IB()
        self.host = settings.IBKR_HOST
        self.port = settings.IBKR_PORT
        self.client_id = settings.IBKR_CLIENT_ID
        self.connected = False

    def _connect(self) -> ProviderResult:
        """Establish connection if not connected."""
        if self.ib.isConnected():
             return ProviderResult(ok=True)
             
        try:
            logger.info("Connecting to IBKR", host=self.host, port=self.port, clientId=self.client_id)
            self.ib.connect(self.host, self.port, clientId=self.client_id, timeout=5)
            self.connected = True
            return ProviderResult(ok=True)
        except Exception as e:
            logger.error("IBKR Connection Failed", error=str(e))
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider="ibkr",
                    operation="connect",
                    message="Failed to connect to IB Gateway/TWS",
                    details=str(e)
                )
            )

    def _disconnect(self):
        """Disconnect safely."""
        try:
            if self.ib.isConnected():
                self.ib.disconnect()
            self.connected = False
        except:
            pass

    def ping(self) -> ProviderResult:
        """Check connection health."""
        # Clean connect
        # If we just want to verify connectivity:
        # We can try to connect, get current time, and return.
        # We SHOULD disconnect after a simple ping check if we treat this as stateless, 
        # BUT for a trading app, we likely want to keep connection alive?
        # Requirement: "try connect + reqCurrentTime + disconnect".
        # Let's follow requirement for strictness on "ping".
        
        # Disconnect any existing first to be sure
        self._disconnect()
        
        res = self._connect()
        if not res.ok:
            return res
            
        try:
            t = self.ib.reqCurrentTime()
            self._disconnect()
            return ProviderResult(
                ok=True, 
                meta={"server_time": str(t)}
            )
        except Exception as e:
            self._disconnect()
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider="ibkr",
                    operation="ping",
                    message="Ping failed",
                    details=str(e)
                )
            )

    def get_account_summary(self) -> ProviderResult:
        """Fetch account summary."""
        res = self._connect()
        if not res.ok: return res
        
        try:
            # group="All", tags="$LEDGER:ALL" or specific tags?
            # Default summary
            summary = self.ib.accountSummary()
            if not summary:
                 return ProviderResult(ok=True, data=pd.DataFrame())
                 
            df = util.df(summary)
            # Typically columns: account, tag, value, currency, modelCode
            return ProviderResult(ok=True, data=df)
        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError("ibkr", "account_summary", str(e))
            )

    def get_positions(self) -> ProviderResult:
        """Fetch current positions."""
        res = self._connect()
        if not res.ok: return res
        
        try:
            positions = self.ib.positions()
            if not positions:
                 return ProviderResult(ok=True, data=pd.DataFrame())
                 
            # Custom parsing to flat DataFrame
            # Position object has account, contract, position, avgCost
            data = []
            for p in positions:
                data.append({
                    "account": p.account,
                    "symbol": p.contract.symbol,
                    "secType": p.contract.secType,
                    "conId": p.contract.conId,
                    "position": p.position,
                    "avgCost": p.avgCost
                })
            return ProviderResult(ok=True, data=pd.DataFrame(data))
        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError("ibkr", "positions", str(e))
            )

    def get_open_orders(self) -> ProviderResult:
        """Fetch open orders."""
        res = self._connect()
        if not res.ok: return res
        
        try:
            orders = self.ib.reqOpenOrders()
            if not orders:
                 return ProviderResult(ok=True, data=pd.DataFrame())
            
            # util.df(orders) might be complex structure
            # Simplify
            data = []
            for o in orders:
                # o is Trade object? or Order?
                # reqOpenOrders returns list of *Order* objects in native API, 
                # but ib_insync usually wraps them.
                # Actually ib_insync.reqOpenOrders returns list of Order.
                # BUT better to use ib.orders() or ib.openOrders() which returns internal list?
                # ib.reqOpenOrders refresh the list.
                
                # Let's inspect format. 
                # Common fields: orderId, action, totalQuantity, lmtPrice, status
                data.append({
                    "orderId": o.orderId,
                    "action": o.action,
                    "totalQuantity": o.totalQuantity,
                    "orderType": o.orderType,
                    "lmtPrice": o.lmtPrice,
                    "status": o.orderStatus.status if hasattr(o, 'orderStatus') else "Unknown" # Order object might not have status attached immediately if not a Trade object
                })
                
            return ProviderResult(ok=True, data=pd.DataFrame(data))
        except Exception as e:
             return ProviderResult(
                ok=False,
                error=ProviderError("ibkr", "open_orders", str(e))
            )

def get_ib_client() -> IBClient:
    """Factory to get the IBClient instance."""
    return IBClient()
