"""LangChain Tools for Bloomberg."""
from typing import Optional, Dict, List, Any
from langchain_core.tools import tool

from invcopilot.logging import get_logger
from invcopilot.agent.tool_audit import ToolAuditLogger
from invcopilot.data.bloomberg_eqs import bb_eqs_screen
import functools

logger = get_logger(__name__)
audit_logger = ToolAuditLogger()

def _audit_tool(func):
    """Decorator to audit tool execution."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        name = func.__name__
        try:
            call_args = {"args": args, "kwargs": kwargs}
            result = func(*args, **kwargs)
            audit_logger.log(name, call_args, result)
            return result
        except Exception as e:
            err_res = {"ok": False, "error": str(e), "meta": {"tool": name}}
            audit_logger.log(name, call_args, err_res)
            return err_res
    return wrapper

@tool
@_audit_tool
def alpha_eqs_screen(
    screen_name: str,
    screen_type: str = "PRIVATE",
    group: Optional[str] = None,
    pit_date: Optional[str] = None,
    # top_n: int = 20 # Not used by data fetcher but useful for slicing preview if needed? 
    # bb_eqs_screen returns full universe. Tool layer can slice if needed, 
    # but the preview in bb_eqs_screen is already sliced (head 50).
    # Let's support top_n argument for conformity with prompt, 
    # effectively it might control the preview size or be passed to data layer if extended
) -> Dict[str, Any]:
    """
    Expose usage of Bloomberg Equity Screening (EQS).
    Args:
        screen_name: Name of the screen.
        screen_type: "PRIVATE" or "GLOBAL".
        group: Optional folder/group name.
        pit_date: Optional YYYYMMDD override for point-in-time.
    """
    # Simply delegate to the data layer
    return bb_eqs_screen(
        screen_name=screen_name,
        screen_type=screen_type,
        group=group,
        pit_date=pit_date
    )
