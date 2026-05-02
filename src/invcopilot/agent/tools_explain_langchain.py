"""LangChain Tool for Data-Driven Explanation."""
from typing import Dict, Any
from langchain_core.tools import tool

from invcopilot.logging import get_logger
from invcopilot.agent.tool_audit import ToolAuditLogger
from invcopilot.alpha.explain_grounded import explain_selection_grounded
from invcopilot.agent.tools_alpha_langchain import _audit_tool

logger = get_logger(__name__)

@tool
@_audit_tool
def alpha_explain_selection(
    run_id: str,
    top_k: int = 10
) -> Dict[str, Any]:
    """
    Generate a GROUNDED AI explanation for a specific Alpha Selector run.
    Uses strict evidence pack (scores, metrics) to explain the selection.
    Args:
        run_id: The unique ID associated with the pipeline run.
        top_k: Number of top stocks to include (default 10).
    """
    res = explain_selection_grounded(run_id, top_k)
    
    if not res["ok"]:
        return res
        
    return {
        "ok": True,
        "preview_md": res["explanation_md"], # Full MD as preview for the Agent
        "data": {
             "highlights": res.get("highlights", {}),
             "data_coverage": res.get("data_coverage", {})
        }
    }
