"""
Unified Report Context Builder.
Serves as the Single Source of Truth for PDF and Email reports.
"""
import pandas as pd
import duckdb
from datetime import datetime
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.logging import get_logger

logger = get_logger(__name__)

def build_alpha_report_context(run_id: str, df: pd.DataFrame = None, meta: dict = None) -> dict:
    """
    Builds a complete, specific dictionary for template rendering.
    Enforces data consistency, refdata fallbacks, and metric formatting.
    
    Args:
        run_id: The run ID to fetch execution details for.
        df: Optional pre-loaded dataframe (e.g. from session state). If None, fetched from DB.
        meta: Optional pre-loaded meta dict. If None, fetched from DB.
        
    Returns:
        dict: Context ready for Jinja2 or ReportLab.
    """
    conn = duckdb.connect(DB_PATH)
    try:
        # 1. Fetch Run Metadata if missing
        # 1. Fetch Run Metadata
        if not meta:
            try:
                # Try structured alpha_runs first
                run_row = conn.execute(
                    """SELECT 
                        as_of, benchmark_index, method, max_weight, universe_size, provider, params_json 
                       FROM alpha_runs WHERE run_id = ?""",
                    (run_id,)
                ).fetchone()
                
                if run_row:
                    as_of, bench, method, max_w, univ, prov, params_str = run_row
                    import json
                    meta = json.loads(params_str) if params_str else {}
                    
                    # Override/Ensure keys exist
                    meta["as_of"] = as_of
                    meta["index_code"] = bench
                    meta["method"] = method
                    meta["max_weight"] = max_w
                    meta["universe_size"] = univ
                    meta["provider"] = prov
                else:
                    # Fallback to legacy alpha_pipeline_runs
                    run_row_legacy = conn.execute(
                        "SELECT timestamp_utc, parameters_json, metrics_json FROM alpha_pipeline_runs WHERE run_id = ?",
                        (run_id,)
                    ).fetchone()
                    
                    if run_row_legacy:
                        import json
                        ts_l, params_str_l, _ = run_row_legacy
                        meta = json.loads(params_str_l) if params_str_l else {}
                        meta["timestamp"] = ts_l
                    else:
                        meta = {}
            except Exception as e:
                logger.warning(f"Could not fetch run metadata from DB: {e}")
                meta = {}
        
        # 2. Fetch Holdings / DF if missing
        if df is None or df.empty:
            # Try to fetch from alpha_portfolio_holdings
            try:
                df = conn.execute(
                    "SELECT * FROM alpha_portfolio_holdings WHERE run_id = ?",
                    (run_id,)
                ).fetch_df()
            except Exception:
                pass
                
        if df is None or df.empty:
            logger.error(f"No holdings data found for run {run_id}")
            return _empty_context(run_id)

        # 3. Augment Header Data (Defaults)
        # Ensure we fallback to 'N/A' but try hard to find logic
        as_of = meta.get("as_of") or meta.get("timestamp")
        if isinstance(as_of, datetime):
            as_of = as_of.strftime("%Y-%m-%d")
        
        # 4. RefData Enrichment (Fallbacks)
        # We need Name and Sector.
        # Check what columns we have
        cols = [c.upper() for c in df.columns]
        
        # Map existing columns to standard names
        # Standard: TICKER, SECURITY_NAME, GICS_SECTOR_NAME, COMPOSITE_SCORE, WEIGHT_PCT
        
        # Join with Universe/RefData if name/sector missing
        # We assume there is a 'prices' or 'universe' table with metadata?
        # Or 'dataset_registry' might track where we can get it.
        # Let's try to join with the most recent 'universe' snapshot if possible, or just used cached data.
        # Simpler: If columns missing, try to lookup in 'instrument_ref_data' if it existed, or just use 'ticker'
        
        # Let's standardize columns first
        df_std = df.copy()
        df_std.columns = [c.upper() for c in df_std.columns]
        
        # Name Fallbacks
        name_cols = ["SECURITY_NAME", "NAME", "LONG_COMP_NAME", "SHORT_NAME"]
        found_name = next((c for c in name_cols if c in df_std.columns), None)
        if found_name:
            df_std["SECURITY_NAME"] = df_std[found_name].fillna("N/A")
        else:
            # Try lookup? For now default to Ticker
            df_std["SECURITY_NAME"] = df_std["TICKER"]

        # Sector Fallbacks
        sector_cols = ["GICS_SECTOR_NAME", "BICS_SECTOR_NAME", "INDUSTRY_SECTOR", "SECTOR", "INDUSTRY_GROUP"]
        found_sector = next((c for c in sector_cols if c in df_std.columns), None)
        if found_sector:
            df_std["GICS_SECTOR_NAME"] = df_std[found_sector].fillna("N/A")
        else:
            df_std["GICS_SECTOR_NAME"] = "N/A"
            
        # Score Fallbacks
        if "COMPOSITE_SCORE" not in df_std.columns:
            df_std["COMPOSITE_SCORE"] = 0.0
            
        # Weight Fallbacks (Ensure 0-100 scale for display)
        if "WEIGHT_PCT" not in df_std.columns and "WEIGHT" in df_std.columns:
             # Check magnitude. If sum approx 1, multiply by 100. If sum approx 100, keep.
             w_sum = df_std["WEIGHT"].sum()
             if w_sum <= 1.5:
                 df_std["WEIGHT_PCT"] = df_std["WEIGHT"] * 100
             else:
                 df_std["WEIGHT_PCT"] = df_std["WEIGHT"]
        elif "WEIGHT_PCT" not in df_std.columns:
             df_std["WEIGHT_PCT"] = 0.0

        # 5. Metrics Calculation
        metrics = _compute_metrics(df_std["WEIGHT_PCT"])
        
        # 6. Format Holdings List
        holdings_list = []
        for _, row in df_std.iterrows():
            holdings_list.append({
                "ticker": str(row.get("TICKER", "N/A")),
                "security_name": str(row.get("SECURITY_NAME", "N/A")),
                "gics_sector_name": str(row.get("GICS_SECTOR_NAME", "N/A")),
                "composite_score": f"{float(row.get('COMPOSITE_SCORE', 0)):.4f}",
                "score_display": f"{float(row.get('COMPOSITE_SCORE', 0)):.2f}",
                "weight_pct": f"{float(row.get('WEIGHT_PCT', 0)):.2f}"
            })

        # 7. Coverage Stats
        missing_names = sum(1 for h in holdings_list if h["security_name"] in ("N/A", h["ticker"]))
        missing_sectors = sum(1 for h in holdings_list if h["gics_sector_name"] == "N/A")

        # 8. Build Context
        context = {
            "as_of": as_of or "N/A",
            "run_id": run_id,
            "run_id_short": run_id[:8],
            "benchmark_index": meta.get("index_code", meta.get("benchmark", "N/A")),
            "method": meta.get("method", "N/A"),
            "universe_size": meta.get("universe_size", "N/A"),
            "holdings_count": len(holdings_list),
            "top1_pct": metrics["top1"],
            "top5_pct": metrics["top5"],
            "hhi": metrics["hhi"],
            "rationale_md": meta.get("rationale_md", None),
            "holdings": holdings_list,
            "run_details": [
                {"label": "Universe Size", "value": str(meta.get("universe_size", "N/A"))},
                {"label": "Provider", "value": meta.get("provider", "N/A")},
                {"label": "Method", "value": meta.get("method", "N/A")},
                {"label": "Max Weight", "value": f"{meta.get('max_weight', 0):.0%}" if meta.get('max_weight') else "N/A"},
                {"label": "Missing Names", "value": str(missing_names)},
                {"label": "Missing Sectors", "value": str(missing_sectors)}
            ],
            # Helper links (placeholders)
            "app_url": None,
            "pdf_url": None
        }
        
        return context
        
    finally:
        conn.close()

def _compute_metrics(weights_series: pd.Series) -> dict:
    """Compute concentration metrics from percentage weights (0-100)."""
    try:
        w = weights_series.fillna(0).values
        if len(w) == 0 or w.sum() == 0:
             return {"top1": "N/A", "top5": "N/A", "hhi": "N/A"}
             
        # Normalize to 0-1 for HHI calc logic if desired, or keep as is? 
        # Requirement: "hhi = sum(w^2) with weights normalized to sum=1"
        # Since input is %, let's convert to decimal first
        w_dec = w / 100.0
        # Re-normalize to ensure sum is exactly 1.0 (handling rounding errors)
        total = w_dec.sum()
        if total > 0:
            w_norm = w_dec / total
        else:
            w_norm = w_dec
            
        w_sorted = sorted(w_norm, reverse=True)
        
        top1 = w_sorted[0]
        top5 = sum(w_sorted[:5])
        hhi = sum(x*x for x in w_norm)
        
        return {
            "top1": f"{top1:.1%}",
            "top5": f"{top5:.1%}",
            "hhi": f"{hhi:.4f}"
        }
    except Exception:
        return {"top1": "N/A", "top5": "N/A", "hhi": "N/A"}

def _empty_context(run_id: str) -> dict:
    """Return safe empty context."""
    return {
        "as_of": "N/A",
        "run_id": run_id,
        "run_id_short": run_id[:8],
        "benchmark_index": "N/A",
        "method": "N/A",
        "universe_size": "N/A",
        "holdings_count": 0,
        "top1_pct": "N/A",
        "top5_pct": "N/A",
        "hhi": "N/A",
        "holdings": [],
        "run_details": []
    }
