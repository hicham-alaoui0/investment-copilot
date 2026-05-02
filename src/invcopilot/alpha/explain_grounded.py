"""
Grounded Explanation Generator.
Orchestrates the LLM call using the Evidence Pack.
"""
import json
import duckdb
from datetime import datetime
from typing import Dict, Any

from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage

from invcopilot.config import settings
from invcopilot.logging import get_logger
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.alpha.evidence_pack import build_evidence_pack
from invcopilot.alpha.explain_prompt_v2 import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE

logger = get_logger(__name__)

def explain_selection_grounded(run_id: str, top_k: int = 10, force_refresh: bool = False, only_from_cache: bool = False) -> Dict[str, Any]:
    """
    Generate an evidence-based explanation for a portfolio run.
    """
    conn = duckdb.connect(DB_PATH)
    try:
        # 1. Check Cache
        if not force_refresh:
            row = conn.execute(
                "SELECT explanation_md, highlights_json, data_coverage_json FROM alpha_explanations WHERE run_id = ?", 
                (run_id,)
            ).fetchone()
            
            if row:
                return {
                    "ok": True,
                    "explanation_md": row[0],
                    "highlights_json": json.loads(row[1]) if row[1] else {},
                    "data_coverage_json": json.loads(row[2]) if row[2] else {},
                    "source": "cache"
                }

        if only_from_cache:
            return {"ok": False, "error": "Explanation not in cache and only_from_cache=True"}

        # 2. Build Evidence
        logger.info(f"Building evidence pack for {run_id}...")
        pack = build_evidence_pack(run_id, top_k)
        
        # 3. Call LLM
        model = settings.OLLAMA_MODEL
        llm = ChatOllama(
            base_url=settings.OLLAMA_BASE_URL,
            model=model,
            temperature=0.0, # Strict
            format="json" # Force JSON mode if supported, or rely on prompt
        )
        
        # Format Prompt
        pack_json_str = json.dumps(pack, indent=2)
        user_msg = USER_PROMPT_TEMPLATE.replace("{{EVIDENCE_PACK_JSON}}", pack_json_str)
        
        logger.info(f"Generating explanation with {model}...")
        
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_msg)
        ]
        
        resp = llm.invoke(messages)
        content = resp.content
        
        # 4. Parse & Validate
        try:
            # Clean fences if present
            clean_content = content.replace("```json", "").replace("```", "").strip()
            result = json.loads(clean_content)
        except json.JSONDecodeError:
            logger.error("Failed to parse LLM JSON", content=content)
            return {"ok": False, "error": "LLM returned invalid JSON"}

        # 5. Persist
        expl_md = result.get("explanation_md", "")
        hl_json = json.dumps(result.get("highlights_json", {}))
        cov_json = json.dumps(result.get("data_coverage_json", {}))
        
        conn.execute(
            """
            INSERT OR REPLACE INTO alpha_explanations 
            (run_id, created_at_utc, model, prompt_version, explanation_md, highlights_json, data_coverage_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, datetime.utcnow(), model, "v2", expl_md, hl_json, cov_json)
        )
        
        return {
            "ok": True,
            "explanation_md": expl_md,
            "highlights": result.get("highlights_json"),
            "data_coverage": result.get("data_coverage_json"),
            "source": "generated"
        }
        
    except Exception as e:
        logger.error("Explanation generation failed", error=str(e))
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()
