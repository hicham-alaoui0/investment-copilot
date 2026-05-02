"""LangChain Tools for Grounded AI Decisions."""
import json
import duckdb
from typing import Dict, Any, List, Optional
from datetime import datetime
from langchain_core.tools import tool

from invcopilot.logging import get_logger
from invcopilot.agent.tool_audit import ToolAuditLogger
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.alpha.ai.decision_policy import apply_decision_policy
from invcopilot.alpha.ai.prompt_explain_v1 import prompt_explain_v1
from invcopilot.agent.tools_langchain import get_llm # Assuming robust LLM getter

logger = get_logger(__name__)
audit_logger = ToolAuditLogger()

import functools

def _audit_tool(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        name = func.__name__
        try:
            call_args = {"args": args, "kwargs": kwargs}
            res = func(*args, **kwargs)
            audit_logger.log(name, call_args, res)
            return res
        except Exception as e:
            err = {"ok": False, "error": str(e)}
            audit_logger.log(name, call_args, err)
            return err
    return wrapper

@tool
@_audit_tool
def alpha_ai_make_decision(
    run_id: str,
    top_k: int = 10,
    model: Optional[str] = None
) -> Dict[str, Any]:
    """
    Generate a grounded Decision Sheet for a given Alpha Run.
    Steps:
    1. Loads holdings from 'alpha_holdings' (explicit source).
    2. Loads scores/metrics from 'alpha_evidence_pack'.
    3. Applies deterministic policy (BUY/WATCH/AVOID).
    4. Calls LLM to generate narrative explanation.
    """
    conn = duckdb.connect(DB_PATH)
    try:
        # 1. Load Holdings (Explicit Source)
        # We join with evidence pack data later, but strictly sizing comes from here
        query_holdings = """
            SELECT ticker, weight_pct, composite_score 
            FROM alpha_holdings 
            WHERE run_id = ? 
            ORDER BY weight_pct DESC 
            LIMIT ?
        """
        holdings = conn.execute(query_holdings, [run_id, top_k]).fetchall()
        
        if not holdings:
             return {"ok": False, "error": f"No holdings found for run_id {run_id} in alpha_holdings table."}
             
        # 2. Load Evidence (for context/scores)
        # Using alpha_evidence_pack payload
        # Ensure evidence pack exists (it should have been created during run or by UI button click before this?)
        # If not, we might fail or try to build it? 
        # Requirement: "alpha_ai_make_decision must load ... from alpha_evidence". 
        # Assumes it exists. If not, we call build_evidence_pack.
        
        from invcopilot.alpha.evidence_pack import build_evidence_pack
        pack = build_evidence_pack(run_id, top_k=top_k)
        
        # Map evidence by ticker
        ev_map = {item["ticker"]: item for item in pack.get("holdings_evidence", [])}
        
        # 3. Apply Policy & Prepare Context
        policy_results = []
        run_warnings = []
        
        # Run-level check: Estimates Coverage
        total_holdings = len(holdings)
        missing_estimates_count = 0
        
        for h in holdings:
            ticker, w_pct, comp = h
            ev_item = ev_map.get(ticker, {})
            
            # Construct row for policy
            # Policy needs 'scores' dict and 'raw' dict potentially
            # ev_item has "scores" and "raw"
            
            # Merge context
            row_ctx = {
                "composite_score": comp,
                "scores": ev_item.get("scores", {}),
                "raw": ev_item.get("raw", {}),
                "missing_fields": ev_item.get("missing_fields", [])
            }
            
            # Check estimates for run-level warning
            # Assuming ESTIMATES_SCORE or similar in scores
            if row_ctx["scores"].get("ESTIMATES") is None:
                missing_estimates_count += 1
                
            # Apply Policy
            res = apply_decision_policy(row_ctx)
            
            # Augment result
            res["ticker"] = ticker
            res["weight_pct"] = w_pct
            res["name"] = ev_item.get("name", "Unknown")
            res["sector"] = ev_item.get("sector", "Unknown")
            
            policy_results.append(res)
            
        if total_holdings > 0 and (missing_estimates_count / total_holdings > 0.5):
            run_warnings.append(f"CRITICAL: Estimates missing for {missing_estimates_count}/{total_holdings} stocks.")

        # --- Trust Enhancement: Sizing & Diagnostics ---
        
        # Determine Max Weight for Caps (Default 1.0 or 100% if not found, usually ~10-20% in practice)
        # We try to get it from meta if available, else standard 15%
        constraints = pack.get("meta", {}).get("params", {}).get("constraints", {})
        max_weight = float(constraints.get("max_weight", 15.0)) # Default 15% cap
        
        # 1. Apply Sizing Logic
        policy_results, watchlist_ticker_list = _apply_trust_sizing(policy_results, max_weight=max_weight, watchlist_mode=True)
            
        # 2. Compute Enhanced Diagnostics
        diagnostics = _compute_diagnostics_v2(policy_results, pack.get("meta", {}))

        # 4. LLM Generation
        llm = get_llm(model_name=model, structured=True) 
        
        # Prepare Prompt Input
        # Restructured Input for Institutional Output
        input_data = {
           "summary": diagnostics,
           "rows": policy_results,
           "watchlist": watchlist_ticker_list
        }
        
        # We serialize specific parts for the prompt string to avoid token overload if needed,
        # but passing the whole structure as JSON is cleanest for the new prompt.
        
        holdings_json_str = json.dumps(input_data, indent=2)
        warnings_str = "\n".join(run_warnings) if run_warnings else "None"


        
        chain = prompt_explain_v1 | llm
        
        try:
            
            # Use json.dumps for diagnostics too? prompt expects simple placeholder
            # actually prompt placeholders are strings usually or safe objects.
            # Let's pass diagnostics as formatted JSON string for clarity in prompt
            diag_json = json.dumps(diagnostics, indent=2)
            warning_str = "\n".join(run_warnings) if run_warnings else "None"
            
            ai_res = chain.invoke({
                "run_id": run_id, 
                "portfolio_diagnostics": diag_json,
                "holdings_json": holdings_json_str,
                "warnings": warning_str
            })
            
            # Helper to extract content and parse
            content = ai_res
            if hasattr(ai_res, "content"):
                content = ai_res.content
            elif isinstance(ai_res, dict) and "content" in ai_res:
                content = ai_res["content"]
            
            # If it's a string (from content or direct), try to parse
            if isinstance(content, str):
                try:
                    # Naive JSON cleanup (find first { and last })
                    first = content.find("{")
                    last = content.rfind("}")
                    if first != -1 and last != -1:
                        json_str = content[first:last+1]
                        ai_res = json.loads(json_str)
                    else:
                         ai_res = json.loads(content)
                except Exception as parse_e:
                     # Attempt to check if it's already dict
                     logger.warning(f"JSON Parse Failed: {parse_e}. Content: {content[:100]}...")
                     # If parsing failed, ai_res remains what it was (likely string or object)
                     # We will hit validation below.
                     pass
            elif isinstance(content, dict):
                ai_res = content
                     
            if not isinstance(ai_res, dict) or ("rows" not in ai_res and "recommendations" not in ai_res):
                raise ValueError("Invalid LLM JSON structure (missing 'rows')")
                
            # Inject computed diagnostics to ensure UI has structured data even if LLM simplified summary
            ai_res["portfolio_diagnostics"] = diagnostics
                
            final_decision = ai_res
            source = "LLM_GROUNDED"
            
        except Exception as e:
            logger.error("AI Generation Failed", error=str(e))
            run_warnings.append(f"AI Generation Failed: {str(e)}")
            
            # Fallback: Deterministic Only
            # Convert policy_results to expected schema
            fallback_recs = []
            for p in policy_results:
                fallback_recs.append({
                    "ticker": p["ticker"],
                    "action": p["action"],
                    "confidence": p["confidence"],
                    "size_pct": p.get("suggested_weight_pct", 0), # Use suggested
                    "model_weight_pct": p.get("model_weight_pct", 0),
                    "numeric_reasons": p["reasons"],
                    "numeric_risks": p["risk_flags"],
                    "missing": p["missing_fields"]
                })
            
            # Fallback output structure
            final_decision = {
                "run_summary": "Auto-generated based on deterministic policy due to AI error.",
                "portfolio_diagnostics": diagnostics, 
                "rows": fallback_recs,
                "watchlist": watchlist_ticker_list,
                "warnings": run_warnings
            }
            source = "DETERMINISTIC_FALLBACK"

        # 5. Store
        ts = datetime.utcnow()
        decision_json_str = json.dumps(final_decision)
        warnings_json_str = json.dumps(run_warnings)
        
        # We also create a simple MD representation for quick view if needed, 
        # but the schema asks for decision_md. We can build it or let UI build it.
        # Let's generate a basic MD.
        md_lines = [f"# Decision Sheet ({source})"]
        md_lines.append(f"**Summary**: {final_decision.get('run_summary', '')}")
        if run_warnings:
             md_lines.append(f"**WARNINGS**: {', '.join(run_warnings)}")
        
        conn.execute("""
            INSERT INTO alpha_ai_decisions 
            (run_id, created_at_utc, model_name, decision_json, decision_md, warnings_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (run_id, model_name) DO UPDATE SET
                created_at_utc = EXCLUDED.created_at_utc,
                decision_json = EXCLUDED.decision_json,
                decision_md = EXCLUDED.decision_md,
                warnings_json = EXCLUDED.warnings_json
        """, [run_id, ts, source, decision_json_str, "\n".join(md_lines), warnings_json_str])
        
        # Return merged view for UI
        return {
            "ok": True,
            "source": source,
            "data": final_decision,
            "policy_raw": policy_results, # For debug/comparison
            "warnings": run_warnings
        }

    except Exception as e:
        logger.error("Tool execution failed", error=str(e))
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

def _apply_trust_sizing(policy_results, max_weight=15.0, watchlist_mode=True):
    """
    Applies constraints, multipliers, and normalization.
    Returns (updated_results, watchlist_tickers).
    """
    total_suggested_w = 0.0
    watchlist = []
    active_results = []
    
    for p in policy_results:
        w_model = p["weight_pct"]
        action = p["action"]
        conf = p["confidence"]
        
        multiplier = 1.0
        if action == "WATCH":
            if conf == "LOW":
                multiplier = 0.3
            elif conf == "MED":
                multiplier = 0.8 # Raised from 0.6 per new spec
            else:
                multiplier = 0.8
        elif action == "BUY":
            multiplier = 1.2
        elif action == "AVOID":
            multiplier = 0.0
            
        # Watchlist Mode: WATCH+LOW -> 0%
        if watchlist_mode and action == "WATCH" and conf == "LOW":
            multiplier = 0.0
            
        suggested = w_model * multiplier
        
        # Cap
        cap_hit = False
        if suggested > max_weight:
            suggested = max_weight
            cap_hit = True
            
        p["model_weight_pct"] = w_model
        p["suggested_weight_pct"] = suggested
        p["applied_multiplier"] = multiplier
        p["cap_hit"] = cap_hit
        
        if suggested > 0:
            total_suggested_w += suggested
            active_results.append(p)
        else:
            # If 0 weight (AVOID or WATCH+LOW), add to watchlist/excluded?
            if action == "WATCH":
                watchlist.append(p["ticker"])
            active_results.append(p)

    # --- Patch: "No BUY day" rule ---
    buy_count = sum(1 for p in policy_results if p["action"] == "BUY")
    if buy_count == 0:
        # If no BUYs, we cannot output an active investment portfolio.
        # Move ALL to watchlist and return empty/cash?
        # User said: "Output recommendations.active = [] ... watchlist = all WATCH names"
        # Let's ensure non-zero weights are cleared.
        for p in active_results:
            # Move to watchlist if not already
            if p["ticker"] not in watchlist:
                watchlist.append(p["ticker"])
            p["suggested_weight_pct"] = 0.0
            
        # Clear active results for display? 
        # The prompt uses 'rows' for decision table. We can leave them but with 0% weight, 
        # OR remove them. "active = []" implies remove.
        # But for UI transparency, maybe better to show them as 0%?
        # Re-reading: "Output recommendations.active = []" implies strictly empty list.
        # But prompt uses 'rows'.
        # Let's keep them in 'rows' but with 0% weight and "Multiplier: 0.0 (No BUYs)"
        active_results = [p for p in active_results if p["suggested_weight_pct"] > 0] 
        # Since we zeroed them above, this will be empty.
        
        # We need to return the CASH row later?
        # If active_results is empty, total_suggested_w will be 0.
        pass

    # --- Patch: Sector Risk Control (Cap 35%) ---
    SECTOR_CAP = 35.0
    # Group by sector
    sec_map = {}
    for p in active_results:
        sec = p["sector"]
        if sec not in sec_map: sec_map[sec] = []
        sec_map[sec].append(p)
        
    for sec, items in sec_map.items():
        sec_total = sum(i["suggested_weight_pct"] for i in items)
        if sec_total > SECTOR_CAP:
            factor = SECTOR_CAP / sec_total
            for i in items:
                i["suggested_weight_pct"] *= factor
                i["applied_multiplier"] *= factor # Update multiplier to reflect sector cap

    # --- Patch: CASH Residual (No Renormalization) ---
    # Re-sum after sector caps
    final_equity_w = sum(p["suggested_weight_pct"] for p in active_results)
    cash_w = 100.0 - final_equity_w
    
    if cash_w > 0.01: # Epsilon
        # Add synthetic CASH row
        cash_row = {
            "ticker": "CASH",
            "action": "HOLD",
            "confidence": "N/A",
            "weight_pct": 0.0,      # Model weight 0
            "suggested_weight_pct": round(cash_w, 2),
            "applied_multiplier": 1.0,
            "reasons": ["Residual Cash (Risk Control)"], 
            "risk_flags": [],
            "missing_fields": [],
            "sector": "Cash",
            "name": "Cash & Equivalents",
            "model_weight_pct": 0.0,
            "cap_hit": False
        }
        active_results.append(cash_row)
    
    return active_results, watchlist

def _compute_diagnostics_v2(results, meta):
    """
    HHI dual scales, Missing Critical/Optional/Systematic.
    """
    # Sector Weights
    sector_weights = {}
    for p in results:
        if p["suggested_weight_pct"] > 0:
            sec = p["sector"]
            sector_weights[sec] = sector_weights.get(sec, 0.0) + p["suggested_weight_pct"]
            
    # Concentration
    s_weights = [p["suggested_weight_pct"] for p in results if p["suggested_weight_pct"] > 0]
    s_weights.sort(reverse=True)
    top1 = s_weights[0] if s_weights else 0
    top5 = sum(s_weights[:5])
    
    # HHI Scales
    hhi_10000 = sum([w*w for w in s_weights])
    hhi_01 = sum([(w/100.0)**2 for w in s_weights])
    
    # Effective Holdings
    # n_eff = 1 / hhi_01
    n_eff = 1.0 / hhi_01 if hhi_01 > 0 else 0.0
    
    # Missing Data Analysis
    missing_counts = {}
    total_uni = len(results)
    
    for p in results:
        for f in p["missing_fields"]:
            missing_counts[f] = missing_counts.get(f, 0) + 1
            
    # Classify
    missing_classified = {
        "critical": {},
        "optional": {},
        "systematic": {}
    }
    
    CRITICAL_KEYWORDS = ["COMPOSITE", "SCORE", "WEIGHT", "SECTOR"]
    
    for f, count in missing_counts.items():
        pct = count / total_uni if total_uni > 0 else 0
        info = f"{count}/{total_uni} ({int(pct*100)}%)"
        
        if pct > 0.8:
            missing_classified["systematic"][f] = info
        elif any(k in f for k in CRITICAL_KEYWORDS):
            missing_classified["critical"][f] = info
        else:
            missing_classified["optional"][f] = info
            
    return {
        "sector_allocation": dict(sorted(sector_weights.items(), key=lambda x: x[1], reverse=True)),
        "concentration": {
            "top1_pct": top1,
            "top5_pct": top5,
            "hhi_10000": round(hhi_10000, 1),
            "hhi_01": round(hhi_01, 4),
            "n_eff": round(n_eff, 1)
        },
        "missing": missing_classified
    }
