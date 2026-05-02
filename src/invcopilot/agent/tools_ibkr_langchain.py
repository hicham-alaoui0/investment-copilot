"""LangChain tools for IBKR Safe Trading."""
import uuid
import json
import duckdb
import os
from datetime import datetime
from typing import Dict, Any, Optional, Literal
from langchain_core.tools import tool
from ib_insync import Stock, Order, MarketOrder, LimitOrder

from invcopilot.logging import get_logger
from invcopilot.config import settings
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.brokers.ibkr.client import get_ib_client, IBClient
from invcopilot.security.context import get_execution_context
from invcopilot.security.rbac import require_permission, PERM_CREATE_DRAFT, PERM_APPROVE_DRAFT, PERM_SUBMIT_ORDER
from invcopilot.security.audit import log_action

logger = get_logger(__name__)

@tool
def ib_create_draft_order(
    ticker: str,
    action: str,
    quantity: int,
    order_type: str = "LMT",
    lmt_price: Optional[float] = None,
    account: Optional[str] = None
) -> Dict[str, Any]:
    """
    Creates a order DRAFT for human/admin review. Does NOT place the order.
    Recommended for all agents before submission.
    """
    ctx = get_execution_context()
    try:
        require_permission(ctx, PERM_CREATE_DRAFT)
    except Exception as e:
        return {"ok": False, "error": f"Permission Denied: {str(e)}"}

    draft_id = str(uuid.uuid4())[:8]
    if not account:
        account = os.environ.get("IBKR_ACCOUNT", "PAPER")
    
    # Store user info if available
    user_id = ctx.user_id if ctx else None
    username = ctx.username if ctx else "system"

    # Persist draft
    conn = duckdb.connect(DB_PATH)
    try:
        # We use explicit columns to match our new schema
        # Col names: draft_id, created_at_utc, symbol, action, quantity, order_type, limit_price, account, ...
        # Note: 'limit_price' (schema) vs 'lmt_price' (argument)
        conn.execute(
            """INSERT INTO order_drafts (
                draft_id, created_at_utc, symbol, action, quantity, order_type, limit_price, account, 
                created_by_user_id, created_by_username, status
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                draft_id, datetime.utcnow(), ticker.upper(), action.upper(), quantity, order_type.upper(), lmt_price, account,
                user_id, username, 'DRAFT'
            )
        )
        log_action(ctx, "create_draft", draft_id, True, {"ticker": ticker, "qty": quantity})
        return {
            "ok": True,
            "draft_id": draft_id,
            "message": f"DRAFT Created. ID: {draft_id}. Ask Admin to APPROVE."
        }
    except Exception as e:
        log_action(ctx, "create_draft", "new", False, {"error": str(e)})
        return {"ok": False, "error": f"System Error saving draft: {str(e)}"}
    finally:
        conn.close()

@tool
def ib_approve_draft(draft_id: str, approved: bool, reason: str = None) -> str:
    """
    [ADMIN ONLY] Approves or Rejects a draft order.
    """
    ctx = get_execution_context()
    try:
        require_permission(ctx, PERM_APPROVE_DRAFT)
    except Exception as e:
        return f"Permission Denied: {str(e)}"
    
    conn = duckdb.connect(DB_PATH)
    try:
        row = conn.execute("SELECT status FROM order_drafts WHERE draft_id = ?", (draft_id,)).fetchone()
        if not row:
            return f"Draft {draft_id} not found."
            
        current_status = row[0]
        if current_status != 'DRAFT':
            return f"Draft {draft_id} is already {current_status}. Cannot change."
            
        new_status = 'APPROVED' if approved else 'REJECTED'
        
        conn.execute("""
            UPDATE order_drafts 
            SET status = ?, 
                approved_by_user_id = ?, 
                approved_at_utc = ?, 
                reject_reason = ?
            WHERE draft_id = ?
        """, (new_status, ctx.user_id, datetime.utcnow(), reason, draft_id))
        
        log_action(ctx, "approve_draft", draft_id, True, {"status": new_status})
        return f"Draft {draft_id} is now {new_status}."
    finally:
        conn.close()

@tool
def ib_submit_order(draft_id: str = None, confirmation: str = None) -> str:
    """
    [ADMIN ONLY] Submits an APPROVED draft order to IBKR.
    Requires 'confirmation' string exactly matching 'CONFIRM <draft_id>'.
    """
    ctx = get_execution_context()
    try:
        require_permission(ctx, PERM_SUBMIT_ORDER)
    except Exception as e:
        return f"Permission Denied: {str(e)}"

    if not draft_id:
        return "Error: draft_id is required."
    
    expected = f"CONFIRM {draft_id}"
    if confirmation != expected:
        return f"Error: confirmation must be '{expected}'"

    conn = duckdb.connect(DB_PATH)
    try:
        row = conn.execute(
            "SELECT symbol, action, quantity, order_type, lmt_price, account, status FROM order_drafts WHERE draft_id = ?", 
            (draft_id,)
        ).fetchone()
        
        if not row:
            return f"Draft {draft_id} not found."
            
        symbol, action, quantity, order_type, lmt_price, account, status = row
        
        if status != 'APPROVED':
            return f"Error: Draft {draft_id} is {status}. Must be APPROVED by Admin."

        # Execute
        client = get_ib_client()
        contract = Stock(symbol, 'SMART', 'USD')
        
        if order_type == "MKT":
            order = MarketOrder(action, quantity)
        else:
            price = lmt_price if lmt_price else 0.0
            order = LimitOrder(action, quantity, price)
            
        order.account = account
        order.transmit = True 
        
        trade = client.ib.placeOrder(contract, order)
        client.ib.sleep(1.0) 
        
        conn.execute("UPDATE order_drafts SET status = 'SUBMITTED' WHERE draft_id = ?", (draft_id,))
        
        log_action(ctx, "submit_order", draft_id, True, {"ib_id": trade.order.orderId})
        
        return f"Order SUBMITTED. IB Order ID: {trade.order.orderId}"

    except Exception as e:
        log_action(ctx, "submit_order", draft_id, False, {"error": str(e)})
        return f"Execution Error: {str(e)}"
    finally:
        conn.close()

@tool
def ibkr_account_summary() -> Dict[str, Any]:
    """Fetch IBKR account summary."""
    # Read-only tool, might restrict to VIEW_DATA but usually safe for all users
    ctx = get_execution_context() # Only log usage
    
    # ... implementation (same as before but cleaner) ...
    client = IBClient()
    res = client.get_account_summary()
    if not res.ok: return {"ok": False, "error": str(res.error)}
    
    df = res.data
    summary_dict = df.to_dict(orient="records") if not df.empty else []
    
    return {"ok": True, "data": summary_dict}

@tool
def ibkr_positions() -> Dict[str, Any]:
    """Fetch current positions."""
    client = IBClient()
    res = client.get_positions()
    if not res.ok: return {"ok": False, "error": str(res.error)}
    return {"ok": True, "data": res.data.to_dict(orient="records") if not res.data.empty else []}

@tool
def ibkr_ping() -> Dict[str, Any]:
    """Check connection."""
    client = IBClient()
    res = client.ping()
    return {"ok": res.ok, "status": "Connected" if res.ok else str(res.error)}

@tool
def ibkr_cancel_order(order_id: int) -> str:
    """
    [ADMIN ONLY] Cancel an active order by IBKR Order ID.
    """
    ctx = get_execution_context()
    try:
        require_permission(ctx, PERM_SUBMIT_ORDER) # Treat cancellation as execution
    except Exception as e:
        return f"Permission Denied: {str(e)}"
        
    client = get_ib_client()
    try:
        # We need to find the order first.
        # client.ib.cancelOrder expects an Order object but only needs orderId locally if managed?
        # Actually client.ib.cancelOrder(order)
        # We can construct a dummy order with the ID.
        order = Order(orderId=order_id)
        client.ib.cancelOrder(order)
        
        log_action(ctx, "cancel_order", str(order_id), True, {})
        return f"Cancellation sent for Order ID {order_id}."
    except Exception as e:
        log_action(ctx, "cancel_order", str(order_id), False, {"error": str(e)})
        return f"Error cancelling order: {str(e)}"
