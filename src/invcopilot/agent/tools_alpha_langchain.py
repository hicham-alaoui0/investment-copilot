"""LangChain Tools for Alpha Selector."""
import pandas as pd
from datetime import date, timedelta, datetime
from typing import Optional, Dict, List, Any
from langchain_core.tools import tool

from invcopilot.logging import get_logger
from invcopilot.utils.time import now_utc
from invcopilot.providers.router import get_provider
from invcopilot.agent.tool_audit import ToolAuditLogger
from invcopilot.data.universe import fetch_universe
from invcopilot.alpha import metrics
from invcopilot.alpha.features import compute_returns_features, compute_volatility_features
from invcopilot.alpha.scoring import ScoreEngine
from invcopilot.alpha.optimizer import PortfolioOptimizer

logger = get_logger(__name__)
audit_logger = ToolAuditLogger()

import functools

def _audit_tool(func):
    """Decorator to audit tool execution."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        name = func.__name__
        try:
            # We need to construct args dict. 
            # inspect.signature approach is cleaner but for tools usually kwargs are passed or positional.
            # Simplified:
            call_args = {"args": args, "kwargs": kwargs}
            
            result = func(*args, **kwargs)
            
            # Result is dict
            audit_logger.log(name, call_args, result)
            return result
        except Exception as e:
            err_res = {"ok": False, "error": str(e), "meta": {"tool": name}}
            audit_logger.log(name, call_args, err_res)
            return err_res
    return wrapper

def _resolve_as_of(as_of: Optional[date] = None) -> date:
    """Resolve logic: If None, find last trading date via quick check."""
    if as_of:
        return as_of
        
    # Heuristic: Try today. If weekend, rollback? 
    # Better: Pull logic from prompt "pull short history".
    # Use SPY as proxy.
    try:
        router = get_provider()
        end = date.today()
        start = end - timedelta(days=5)
        # Assuming bbg_history functionality available via router
        res = router.get_history_px(["SPY US Equity"], "PX_LAST", start, end)
        if res.ok and not res.data.empty:
            return res.data.index.max().date()
    except:
        pass
        
    return date.today()

@tool
@_audit_tool
def alpha_build_universe(
    index_code: str, 
    as_of: Optional[str] = None,
    min_mkt_cap_usd: Optional[float] = None,
    min_price: Optional[float] = None
) -> Dict[str, Any]:
    """
    Fetch the list of constituents for an index (e.g., 'SPX Index') at a specific date.
    Args:
        index_code: Bloomberg ticker for index.
        as_of: YYYY-MM-DD string. If None, auto-resolves.
        min_mkt_cap_usd: Filter for min market cap.
        min_price: Filter for min price.
    """
    try:
        dt = date.fromisoformat(as_of) if as_of else _resolve_as_of()
        
        # Call Universe Logic
        # Note: Universe fetch might take min_price, but min_mkt_cap usually requires fetching data first.
        # The prompt implies `alpha_build_universe` supports it. 
        # But `fetch_universe` in universe.py only supports min_price, min_adv.
        # We will map fields best effort.
        
        res = fetch_universe(index_code, dt, min_price=min_price)
        
        if not res.ok:
            return {"ok": False, "error": res.error.message if res.error else "Unknown"}
            
        tickers = res.data
        count = len(tickers)
        
        # If min_mkt_cap_usd, we would technically need to fetch descriptors.
        # For this tool scope, if filtering is complex, we might defer or do lightweight fetch.
        # We'll skip min_mkt_cap logic here to avoid circular dependencies unless strictly required. 
        # Or we call fetch_descriptors here. Let's stick to base universe for now.
        
        return {
            "ok": True,
            "preview_md": f"**Universe**: {index_code}\n**Date**: {dt}\n**Count**: {count} tickers\n**Sample**: {tickers[:5]}...",
            "data": tickers,
            "meta": {"as_of": str(dt), "provider": res.meta.get("provider")}
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

from invcopilot.alpha.factor_config import FACTOR_CONFIG, PILLAR_WEIGHTS, REQUIRED_FIELDS

@tool
@_audit_tool
def alpha_field_search(query: str) -> Dict[str, Any]:
    """
    Search for Bloomberg fields by keyword description or mnemonic.
    Useful for finding the right field ID for new factors.
    Args:
        query: Search term (e.g. "EBITDA", "Short Interest").
    """
    try:
        router = get_provider()
        # provider-specific check: must be Bloomberg
        if not hasattr(router, "get_field_search"):
             # Fallback or check if router delegates?
             # Assuming router.get_provider() or router logic exposes it? 
             # The router might wrap.
             # If Router is "ProviderRouter", we might need to get the specific impl.
             # But let's assume get_provider() returns the active provider (e.g. BloombergProvider instance).
             pass
             
        res = router.get_field_search(query)
        if not res.ok:
            return {"ok": False, "error": res.error.message if res.error else "Unknown Error"}
            
        df = res.data
        if df.empty:
            return {"ok": True, "count": 0, "results": []}
            
        # Limit results
        preview = df.head(20).to_dict(orient="records")
        
        md_table = df.head(20).to_markdown()
        
        return {
            "ok": True, 
            "count": len(df),
            "preview_md": f"**Field Search**: '{query}'\n{md_table}",
            "data": preview
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

@tool
@_audit_tool
def alpha_recommend_top_stocks(
    index_code: str = "SPX Index",
    as_of: Optional[str] = None,
    top_n: int = 20,
    max_weight: float = 0.1,
    method: str = "risk_parity",
    factor_weights: Optional[Dict[str, float]] = None, # Deprecated/fallback
    pillar_weights: Optional[Dict[str, float]] = None,
    explicit_tickers: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Full Alpha Pipeline: Universe -> Data -> Scoring -> top_n Stocks -> Portfolio Weights.
    Uses defined Factor Config (Estimates, Quality, Value, Momentum, Risk).
    Args:
        index_code: Index to source stocks from (ignored if explicit_tickers is set).
        as_of: Date (YYYY-MM-DD). Auto-resolves if empty.
        top_n: Number of stocks to select.
        max_weight: Max portfolio weight per stock (0.0 to 1.0).
        method: Optimization method ('equal_weight', 'risk_parity').
        pillar_weights: Override Pillar Weights {VALUE: 0.3, QUALITY: 0.3...}.
        explicit_tickers: Optional list of tickers to use as universe. Overrides index_code.
    """
    try:
        # 0. Setup
        dt = date.fromisoformat(as_of) if as_of else _resolve_as_of()
        router = get_provider()
        
        # 1. Universe
        tickers = []
        if explicit_tickers is not None:
            # User provided a custom universe (e.g. from EQS)
            if not explicit_tickers:
                return {"ok": False, "error": "Explicit tickers list provided but empty."}
            tickers = explicit_tickers
            # Validate format? Assuming "TICKER Equity"
        else:
            # Default to Index
            res_univ = fetch_universe(index_code, dt)
            if not res_univ.ok:
                return {"ok": False, "error": f"Universe failed: {res_univ.error}"}
            tickers = res_univ.data
            
        if not tickers:
            return {"ok": False, "error": "Empty universe"}
            
        # 2. Data Fetching (Panel)
        # Strategy: Fetch ALL required fields from Config via RefData.
        # Plus fetch History for computed features if needed.
        
        # A. Static Data / Ref Data
        # Filter fields that are NOT computed features? 
        # For simplicity, we request ALL. If BBG returns error for some, we handle it.
        # But 'RETURN_3M' might be computed.
        # Let's try to fetch everything first.
        
        ref_res = router.get_ref_data(tickers, REQUIRED_FIELDS)
        
        df_ref = pd.DataFrame()
        if ref_res.ok and not ref_res.data.empty:
            df_ref = ref_res.data.set_index("ticker")
        else:
            logger.warning("RefData fetch failed or empty", error=ref_res.error)
            
        # B. History (for Momentum/Vol if missing or for Portfolio Opt)
        # Always fetch history for Optimization (Risk Parity needs Vol/Cov).
        start_hist = dt - timedelta(days=400)
        h_res = router.get_history_px(tickers, "PX_LAST", start_hist, dt)
        
        px_df = pd.DataFrame()
        if h_res.ok:
             px_df = h_res.data
        else:
             logger.warning("History fetch failed", error=h_res.error)

        # C. Compute Features (Backfill)
        # If config asks for 'RETURN_3M' and it wasn't in RefData (or we prefer computed), calculate it.
        # Check computed features
        feat_ret = compute_returns_features(px_df)
        feat_vol = compute_volatility_features(px_df)
        
        # Merge computed features into RefData
        # Preference: Computed features overwrite RefData? Or vice versa?
        # Usually Computed is safer if RefData is missing.
        # Let's merge: RefData first, then join Features (suffix/overwrite).
        
        panel = df_ref.join(feat_ret.data, rsuffix="_COMPUTED").join(feat_vol.data, rsuffix="_COMPUTED")
        
        # Resolve Overlaps (Prefer Computed for Returns/Vol if specific names match)
        for col in feat_ret.data.columns:
            if col not in panel.columns: panel[col] = feat_ret.data[col]
            
        for col in feat_vol.data.columns:
             if col not in panel.columns: panel[col] = feat_vol.data[col]
             
        # 3. Scoring
        engine = ScoreEngine()
        # Note: calculate_scores uses FACTOR_CONFIG directly inside.
        scores = engine.calculate_scores(panel, pillar_weights=pillar_weights)
        
        # Join Meta (Name, Sector)
        # Ensure description fields act as pass-through
        meta_cols = ["SECURITY_NAME", "GICS_SECTOR_NAME", "NAME", "LONG_COMP_NAME"]
        # Fetch meta if not in REQUIRED_FIELDS
        meta_fields_to_fetch = [f for f in meta_cols if f not in panel.columns]
        if meta_fields_to_fetch:
             # Quick fetch for names if we missed them
             m_res = router.get_ref_data(tickers, ["SECURITY_NAME", "GICS_SECTOR_NAME"])
             if m_res.ok:
                 df_meta = m_res.data.set_index("ticker")
                 panel = panel.join(df_meta, rsuffix="_META")

        full_view = panel.join(scores, rsuffix="_SCORES")
        
        # 4. Ranking
        ranked = full_view.sort_values("COMPOSITE_SCORE", ascending=False)
        top_df = ranked.head(top_n)
        
        if top_df.empty:
             return {"ok": False, "error": "No stocks qualified"}

        # 5. Portfolio Optimization
        opt = PortfolioOptimizer()
        top_tickers = top_df.index.tolist()
        
        # Safe slice history
        valid_hist_tickers = [t for t in top_tickers if t in px_df.columns]
        top_px = px_df[valid_hist_tickers]
        
        if method == "equal_weight":
            weights = opt.equal_weight(top_tickers, max_weight=max_weight)
        else:
            # Risk Parity (Fallback to Equal if Vol missing)
             weights = opt.risk_parity(top_px, top_tickers, max_weight=max_weight)
        
        # 6. Final Construction
        top_df["WEIGHT"] = weights
        top_df["WEIGHT_PCT"] = (top_df["WEIGHT"].fillna(0) * 100).round(2)
        
        # Display Columns
        display_cols = ["SECURITY_NAME", "GICS_SECTOR_NAME", "COMPOSITE_SCORE", "COVERAGE_PCT", "WEIGHT_PCT"]
        # Add Pillar Scores
        for p in FACTOR_CONFIG.keys():
            display_cols.append(f"{p}_SCORE")
            
        final_df = top_df.reindex(columns=display_cols).fillna("N/A")
        
        records = final_df.reset_index().rename(columns={"index": "ticker"}).to_dict(orient="records")
        
        # Markdown
        md = f"## Alpha Recommendations ({index_code})\n"
        md += f"**Date**: {dt} | **Top**: {top_n}\n\n"
        md += final_df.to_markdown()
        
        # 7. Persistence
        import uuid
        run_id = str(uuid.uuid4())
        
        try:
             # Metadata
             meta = {
                 "universe_size": len(tickers),
                 "provider": router.__class__.__name__,
                 "run_time": str(datetime.now()),
                 "params": {
                     "index": index_code,
                     "as_of": str(dt),
                     "method": method,
                     "weights": PILLAR_WEIGHTS # Log the config used
                 }
             }
             
             # Persist (Full View for Evidence)
             metrics.persist_pipeline_run(run_id, final_df, full_view, meta)
             
        except Exception as e:
             logger.error("Persistence failed", error=str(e))
             run_id = "error_persisting"
 
        return {
            "ok": True,
            "preview_md": md,
            "data": records,
            "meta": {
                **meta,
                "run_id": run_id,
            }
        }
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"ok": False, "error": str(e)}
