"""Convert Alpha Run to IBKR Order Drafts."""
import duckdb
import pandas as pd
import json
from typing import Dict, Any, List, Optional
from datetime import datetime

from invcopilot.logging import get_logger
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.agent.tools_ibkr_langchain import ib_create_draft_order
from invcopilot.providers.router import ProviderRouter
from invcopilot.providers.base import ProviderResult, ProviderError

logger = get_logger(__name__)

def create_drafts_from_run(
    run_id: str,
    total_notional_usd: float,
    price_buffer_bps: int = 10,
    order_type: str = "LMT"
) -> Dict[str, Any]:
    """
    Generate order drafts for a historical alpha run.
    1. Load weights from run_id.
    2. Fetch live prices efficiently.
    3. Calc shares.
    4. Create drafts.
    """
    logger.info("Generating drafts", run_id=run_id, notional=total_notional_usd)
    
    # 1. Load Run Data
    try:
        conn = duckdb.connect(DB_PATH)
        res = conn.execute(
            "SELECT top_data_json FROM alpha_pipeline_runs WHERE run_id = ?", 
            (run_id,)
        ).fetchone()
        conn.close()
        
        if not res:
            return {"ok": False, "error": f"Run ID {run_id} not found."}
            
        top_data = json.loads(res[0])
        # top_data is list of dicts: ticker, weight, score...
        # Ensure we have weights
        df = pd.DataFrame(top_data)
        if "weight" not in df.columns and "WEIGHT_PCT" in df.columns:
             # Normalize WEIGHT_PCT (0-100) to 0-1
             df["weight"] = df["WEIGHT_PCT"] / 100.0
             
        if "weight" not in df.columns:
            logger.warning("No 'weight' column found in run data. Assuming Equal Weight.")
            df["weight"] = 1.0 / len(df)
            
        # Map Ticker
        if "ticker" not in df.columns:
            if "index" in df.columns:
                df["ticker"] = df["index"]
            else:
                 return {"ok": False, "error": f"Could not identify ticker column. Keys: {df.columns.tolist()}"}
            
    except Exception as e:
        return {"ok": False, "error": f"Failed to load run data: {e}"}

    # 2. Fetch Live Prices (Bloomberg)
    tickers = df["ticker"].tolist()
    router = ProviderRouter()
    
    # We need "PX_LAST" or "LAST_PRICE"
    # Using 'get_ref_data' or 'get_intraday'? Ref data usually ok for snapshot.
    # But usually creating orders wants REALTIME.
    # Let's use get_ref_data(["PX_LAST"]) if available.
    # Note: Router signature get_ref_data(tickers, fields)
    
    # Check if we should use Bbg Intraday Ticks or Ref?
    # RefData is safest "Last Closing or Last Trade" via BBG API usually.
    price_result = router.get_ref_data(tickers, ["PX_LAST"])
    
    if not price_result.ok:
          return {"ok": False, "error": f"Price Fetch Failed: {price_result.error}"}
          
    prices_df = price_result.data
    # Expect columns: ticker, PX_LAST or similar.
    # Provider might normalize or not. BbgProvider likely returns "PX_LAST".
    
    if prices_df.empty:
        return {"ok": False, "error": "No price data returned."}
        
    # Map prices
    # Ensure 'ticker' col match
    # Merge
    # prices_df might be indexed by something else? BbgProvider returns index=ticker usually?
    # Let's check router/provider behavior logic.
    # Usually returning DataFrame.
    # Let's try to normalize.
    
    if "PX_LAST" not in prices_df.columns and "value" in prices_df.columns:
         # If single field returned as 'value'?
         prices_df = prices_df.rename(columns={"value": "PX_LAST"})
         
    if "PX_LAST" not in prices_df.columns:
        # Maybe lower case?
        cols = {c.upper(): c for c in prices_df.columns}
        if "PX_LAST" in cols:
             prices_df = prices_df.rename(columns={cols["PX_LAST"]: "PX_LAST"})
        else:
             return {"ok": False, "error": f"Could not find PX_LAST in price response: {prices_df.columns}"}

    # Merge weights and prices
    # If prices_df index is ticker
    if "ticker" not in prices_df.columns and prices_df.index.name != "ticker":
         # Maybe index IS the ticker?
         prices_df["ticker"] = prices_df.index
         
    if "ticker" in prices_df.columns:
         msg_df = df.merge(prices_df[["ticker", "PX_LAST"]], on="ticker", how="left")
    else:
         # index join
         msg_df = df.set_index("ticker").join(prices_df[["PX_LAST"]]).reset_index()

    # Check for missing prices
    missing = msg_df[msg_df["PX_LAST"].isna()]
    if not missing.empty:
        return {"ok": False, "error": f"Missing prices for: {missing['ticker'].tolist()}"}

    # 3. Operations
    drafts_created = []
    errors = []
    
    for _, row in msg_df.iterrows():
        ticker = row["ticker"]
        weight = row["weight"]
        price = row["PX_LAST"]
        
        # Target Notional
        target_amt = total_notional_usd * weight
        
        # Shares
        if price <= 0:
            errors.append(f"{ticker}: Price non-positive")
            continue
            
        shares = int(target_amt / price)
        if shares < 1:
            # Skip or warn?
            # Warn
            errors.append(f"{ticker}: Notional {target_amt:.2f} too small for price {price:.2f}")
            continue
            
        # Limit Price logic
        # If BUY, Limit = Price * (1 + buffer)
        # If SELL (not handled here, logic assumes Long Only for alpha selection?)
        # Alpha pipeline usually returns Long selection.
        action = "BUY"
        # Buffer
        limit_px = 0.0
        if order_type == "LMT":
            limit_px = round(price * (1 + price_buffer_bps/10000.0), 2)
            
        # Create Draft
        # call tool function directly? Or invoke logic?
        # Tool is wrapped. invoke() returns dict.
        res = ib_create_draft_order.invoke({
            "ticker": ticker,
            "action": action,
            "quantity": shares,
            "order_type": order_type,
            "lmt_price": limit_px
        })
        
        if res.get("ok"):
            drafts_created.append({
                "ticker": ticker,
                "shares": shares,
                "draft_id": res.get("draft_id")
            })
        else:
            errors.append(f"{ticker}: Draft failed - {res.get('error')}")

    return {
        "ok": True,
        "drafts": drafts_created,
        "errors": errors,
        "count": len(drafts_created)
    }
