"""Module for generating data-driven portfolio explanations."""
import json
import duckdb
import pandas as pd
from typing import Dict, Any, List
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_ollama import ChatOllama

from invcopilot.config import settings
from invcopilot.logging import get_logger
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.alpha.explain_prompt import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE

logger = get_logger(__name__)

def explain_run(run_id: str, top_k: int = 5) -> Dict[str, Any]:
    """
    Load run context from DuckDB and generate LLM explanation.
    """
    try:
        # 1. Load Data
        conn = duckdb.connect(DB_PATH)
        # Fetch JSON blobs
        res = conn.execute(
            "SELECT top_data_json, panel_data_json, meta_json FROM alpha_pipeline_runs WHERE run_id = ?",
            (run_id,)
        ).fetchone()
        conn.close()
        
        if not res:
            return {"ok": False, "error": f"Run ID {run_id} not found."}
            
        top_json_str, panel_json_str, meta_json_str = res
        
        # Parse
        top_data = json.loads(top_json_str)
        # panel_data = json.loads(panel_json_str) # potentially unused for simple explanation, but good for "deep dive" if we want raw metrics
        meta = json.loads(meta_json_str)
        
        # 2. Prepare Context for LLM
        # We need to construct a clean list of top stocks with their RELEVANT scores 
        # (Composite + Factor Scores + Raw Metrics if available)
        
        # Convert to DF for easier manipulation
        df_top = pd.DataFrame(top_data)
        
        # Limit to Top K for prompt context window
        df_head = df_top.head(top_k)
        
        # Select columns that are meaningful
        # We want: Ticker, Name, Sector, Weight%, Composite Score, and any columns starting with specific prefixes if possible
        # Or just dump the whole record if it's not too wide.
        # Let's exclude purely internal IDs if any.
        
        # Identify available factor columns dynamically
        # Usually headers like "PE_RATIO", "RETURN_12M", "SCORE_VALUE", etc.
        # We'll pass the whole record for the top K.
        
        top_stocks_list = df_head.to_dict(orient="records")
        
        # 3. Call LLM
        llm = ChatOllama(
            base_url=settings.OLLAMA_BASE_URL,
            model=settings.OLLAMA_MODEL,
            temperature=0.0
        )
        
        prompt = USER_PROMPT_TEMPLATE.format(
            meta=json.dumps(meta, indent=2),
            coverage="Full Panel" if panel_json_str else "Partial",
            top_stocks_json=json.dumps(top_stocks_list, indent=2),
            top_k=top_k
        )
        
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=prompt)
        ]
        
        logger.info("Invoking LLM for explanation", run_id=run_id)
        response = llm.invoke(messages)
        
        return {
            "ok": True,
            "explanation_md": response.content,
            "meta": {
                "run_id": run_id,
                "top_k_explained": top_k,
                "model": settings.OLLAMA_MODEL
            }
        }
        
    except Exception as e:
        logger.error("Explain run failed", error=str(e), run_id=run_id)
        return {"ok": False, "error": str(e)}
