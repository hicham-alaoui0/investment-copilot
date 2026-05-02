"""Agent Policy Tools."""
from typing import Optional, Literal
from langchain_core.tools import tool
from invcopilot.logging import get_logger
from invcopilot.agent.tool_audit import ToolAuditLogger

logger = get_logger(__name__)
audit = ToolAuditLogger()

@tool
def draft_order(
    ticker: str, 
    side: Literal["BUY", "SELL"], 
    quantity: int, 
    price_limit: Optional[float] = None
) -> dict:
    """
    Draft an order for review. DOES NOT EXECUTE TRADES.
    Use this tool whenever a user asks to buy, sell, or trade.
    """
    args = {
        "ticker": ticker, 
        "side": side, 
        "quantity": quantity, 
        "price_limit": price_limit
    }
    
    # 1. Log the intent
    logger.info("Draft Order Request", **args)
    
    # 2. Construct Response
    details = {
        "ticker": ticker.upper(),
        "side": side.upper(),
        "quantity": quantity,
        "type": "LIMIT" if price_limit else "MARKET",
        "limit_price": price_limit
    }
    
    res = {
        "ok": True,
        "status": "DRAFT",
        "warning": "EXECUTION BLOCKED BY POLICY",
        "details": details,
        "preview_md": f"""
### 📝 Draft Order Created

| Side | Ticker | Qty | Type | Limit |
|---|---|---|---|---|
| **{details['side']}** | {details['ticker']} | {details['quantity']} | {details['type']} | {details['limit_price'] or 'MKT'} |

*This order has been saved as a draft. No trade was executed.*
"""
    }
    
    # 3. Audit
    audit.log("draft_order", args, res)
    
    return res
