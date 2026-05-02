"""
Evidence Pack Generator.
Builds a data-rich JSON object to support grounded explanations.
"""
import json
import duckdb
import pandas as pd
import numpy as np
from typing import Dict, Any, List
from datetime import datetime

from invcopilot.logging import get_logger
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.alpha import features

logger = get_logger(__name__)

def build_evidence_pack(run_id: str, top_k: int = 10) -> Dict[str, Any]:
    """
    Assemble all evidence needed to justify the selection.
    
    1. Check if exists in alpha_evidence_pack.
    2. If not, load from alpha_pipeline_runs.
    3. Compute portfolio stats, per-holding evidence, and counterfactuals.
    4. Store in alpha_evidence_pack.
    """
    conn = duckdb.connect(DB_PATH)
    try:
        # 1. Check cache
        # Using string interpolation for table check safety or try/except
        try:
            row = conn.execute("SELECT payload_json FROM alpha_evidence_pack WHERE run_id = ?", (run_id,)).fetchone()
            if row:
                return json.loads(row[0])
        except Exception:
            # Table might not exist yet if not init
            pass

        # 2. Load Pipeline Run
        res = conn.execute(
            "SELECT top_data_json, panel_data_json, meta_json FROM alpha_pipeline_runs WHERE run_id = ?", 
            (run_id,)
        ).fetchone()
        
        if not res:
            raise ValueError(f"Run ID {run_id} not found in alpha_pipeline_runs")
            
        top_data = json.loads(res[0])
        panel_data = json.loads(res[1])
        meta = json.loads(res[2])
        
        # Convert to DataFrames
        df_top = pd.DataFrame(top_data)
        df_panel = pd.DataFrame(panel_data)
        
        # Ensure ticker index
        if "ticker" in df_top.columns:
            df_top.set_index("ticker", inplace=True)
        if "ticker" in df_panel.columns:
            df_panel.set_index("ticker", inplace=True)
            
        # 3. Build Evidence
        pack = _construct_pack(run_id, df_top, df_panel, meta, top_k)
        
        # 4. Save
        payload = json.dumps(pack, default=str)
        conn.execute(
            "INSERT OR REPLACE INTO alpha_evidence_pack (run_id, created_at_utc, payload_json) VALUES (?, ?, ?)",
            (run_id, datetime.utcnow(), payload)
        )
        
        return pack
        
    finally:
        conn.close()

def _construct_pack(run_id: str, df_top: pd.DataFrame, df_panel: pd.DataFrame, meta: dict, top_k: int) -> Dict[str, Any]:
    """
    Internal builder logic.
    Dynamically extracts evidence based on FACTOR_CONFIG.
    """
    from invcopilot.alpha.factor_config import FACTOR_CONFIG, PILLAR_WEIGHTS

    # Filter Top K
    if "WEIGHT" in df_top.columns:
        df_sel = df_top.sort_values("WEIGHT", ascending=False).head(top_k)
    else:
        df_sel = df_top.head(top_k)
        
    # Ensure Numeric Weights
    if "WEIGHT" in df_sel.columns:
        df_sel["WEIGHT"] = pd.to_numeric(df_sel["WEIGHT"], errors='coerce').fillna(0.0)
    if "WEIGHT_PCT" in df_sel.columns:
        df_sel["WEIGHT_PCT"] = pd.to_numeric(df_sel["WEIGHT_PCT"], errors='coerce').fillna(0.0)
        
    # --- A. Portfolio Summary ---
    sector_weights = {}
    if "GICS_SECTOR_NAME" in df_sel.columns and "WEIGHT" in df_sel.columns:
        sector_weights = df_sel.groupby("GICS_SECTOR_NAME")["WEIGHT"].sum().sort_values(ascending=False).to_dict()
    
    # Concentration
    if "WEIGHT" in df_sel.columns:
        weights = pd.to_numeric(df_sel["WEIGHT"], errors='coerce').fillna(0.0).values
    else:
        weights = []
    conc = {
        "top1_pct": float(weights[0] * 100) if len(weights) > 0 else 0,
        "top5_pct": float(np.sum(weights[:5]) * 100) if len(weights) >= 5 else 0,
        "hhi": float(np.sum(np.square(weights))) if len(weights) > 0 else 0
    }
    
    # Factor Exposure (Weighted Average of Pillar Scores)
    factor_exposure = {}
    
    # Determine Weights Vector for exposure calc
    if "WEIGHT" in df_sel.columns:
        w_vec = df_sel["WEIGHT"].fillna(0).values
    elif "WEIGHT_PCT" in df_sel.columns:
         w_vec = df_sel["WEIGHT_PCT"].fillna(0).values / 100.0
    else:
         w_vec = np.full(len(df_sel), 1.0/len(df_sel)) if len(df_sel) > 0 else []

    for pillar in FACTOR_CONFIG.keys():
        col_name = f"{pillar}_SCORE"
        if col_name in df_sel.columns:
            vals = pd.to_numeric(df_sel[col_name], errors='coerce').fillna(0) # Ensure numeric
            
            # Check dimensions match
            if len(vals) == len(w_vec) and len(w_vec) > 0:
                exposure = np.average(vals, weights=w_vec)
                factor_exposure[pillar] = float(exposure)

    # --- B. Per-Holding Evidence ---
    holdings_evidence = []
    
    params = meta.get("params", {})
    
    for ticker, row in df_sel.iterrows():
        # Panel Row (Full Context)
        try:
            panel_row = df_panel.loc[ticker]
        except KeyError:
            panel_row = row 
            
        def get_val(r, c):
             v = r.get(c)
             if isinstance(v, pd.Series): v = v.iloc[0]
             return v if pd.notna(v) else None

        # 1. Scores (Dynamic Pillars)
        scores = {}
        for pillar in FACTOR_CONFIG.keys():
            s_col = f"{pillar}_SCORE"
            scores[pillar] = get_val(row, s_col)
            
        scores["composite"] = get_val(row, "COMPOSITE_SCORE")
        scores["coverage"] = get_val(row, "COVERAGE_PCT")

        # 2. Raw Metrics (Dynamic Fields)
        raw = {}
        # Collect all fields from config
        all_fields = []
        for p in FACTOR_CONFIG.values():
            for f in p["fields"]:
                all_fields.append(f["field"])
        
        for f in all_fields:
            raw[f] = get_val(panel_row, f)
            
        # 3. Ranks/Percentile Context
        # Compute dynamic percentiles for all Pillars within the Universe (Panel)
        ranks = {}
        for pillar in FACTOR_CONFIG.keys():
            s_col = f"{pillar}_SCORE"
            if s_col in df_panel.columns:
                series = pd.to_numeric(df_panel[s_col], errors='coerce').dropna()
                val = pd.to_numeric(scores.get(pillar), errors='coerce') # Ensure val is numeric too
                
                # Check if val is NaN (meaning coercion failed or it was None)
                # comparing float vs NaN is always False usually, but let's be safe.
                # if pd.isna(val): check...
                
                if val is not None and not pd.isna(val) and not series.empty:
                    pct = (series < val).mean() * 100
                    ranks[f"{pillar}_pct"] = float(round(pct, 1))

        # 4. Missing Fields Transparency
        missing = []
        for f in all_fields:
            if raw.get(f) is None:
                missing.append(f)

        # Add to list
        holdings_evidence.append({
            "ticker": ticker,
            "name": get_val(row, "SECURITY_NAME"),
            "sector": get_val(row, "GICS_SECTOR_NAME"),
            "weight_pct": float(round(get_val(row, "WEIGHT_PCT"), 2)) if get_val(row, "WEIGHT_PCT") else None,
            "scores": scores,
            "raw": raw, # Full raw data map
            "ranks": ranks,
            "missing_fields": missing
        })

    return {
        "run_id": run_id,
        "generated_at": str(datetime.utcnow()),
        "meta": meta,
        "portfolio_summary": {
            "sector_weights": sector_weights,
            "concentration": conc,
            "factor_exposure": factor_exposure
        },
        "holdings_evidence": holdings_evidence,
        "data_coverage": {
            "global_missing": [] 
        }
    }
