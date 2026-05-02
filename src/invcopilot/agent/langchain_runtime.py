"""LangChain Agent Runtime using Ollama and LangGraph."""
import json
from typing import List, Dict, Any, Optional

from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, BaseMessage, ToolMessage
from langgraph.prebuilt import create_react_agent
from langgraph.graph import MessagesState

from invcopilot.config import settings
from invcopilot.logging import get_logger
from invcopilot.agent.prompts import ROUTER_PROMPT, AGENT_SYSTEM_PROMPT
from invcopilot.agent.tools_langchain import (
    bbg_instrument_search,
    bbg_field_search,
    bbg_refdata,
    bbg_history,
    bbg_intraday_bars,
    bbg_intraday_ticks
)
from invcopilot.agent.policy import draft_order
from invcopilot.agent.tools_alpha_langchain import (
    alpha_build_universe,
    alpha_recommend_top_stocks,
)
from invcopilot.agent.tools_ibkr_langchain import (
    ibkr_ping,
    ibkr_account_summary,
    ibkr_positions,
    ib_create_draft_order,
    ib_approve_draft,
    ib_submit_order,
    ibkr_cancel_order
)
from invcopilot.agent.tools_ibkr_monitor_langchain import (
    ibkr_check_orders,
    ibkr_check_fills,
    ibkr_get_positions,
    ibkr_get_performance
)
from invcopilot.agent.tools_decision_langchain import (
    decision_rank_universe,
    decision_score_stock,
    decision_compare_stocks
)

logger = get_logger(__name__)

class AgentRuntime:
    """Manages the lifecycle of the AI Agent."""

    def __init__(self):
        self.llm = ChatOllama(
            base_url=settings.OLLAMA_BASE_URL,
            model=settings.OLLAMA_MODEL,
            temperature=settings.OLLAMA_TEMPERATURE,
        )
        
        self.tools = [
            bbg_instrument_search,
            bbg_field_search,
            bbg_refdata,
            bbg_history,
            bbg_intraday_bars,
            bbg_intraday_ticks,
            draft_order,
            alpha_build_universe,
            alpha_recommend_top_stocks,
            ibkr_ping,
            ibkr_account_summary,
            ibkr_positions,
            ib_create_draft_order,
            ib_approve_draft,
            ib_submit_order,
            ibkr_cancel_order,
            ibkr_check_orders,
            ibkr_check_fills,
            ibkr_get_positions,
            ibkr_get_performance,
            decision_rank_universe,
            decision_score_stock,
            decision_compare_stocks
        ]
        
        # Create Graph-based Agent
        # Note: ChatOllama models need to support tool calling for create_react_agent to work natively.
        # Llama 3.1/3.2 supports tool calling.
        self.agent_graph = create_react_agent(self.llm, self.tools)

    def run(self, user_text: str, chat_history: List[Dict[str, str]] = []) -> Dict[str, Any]:
        """
        Main execution point.
        Returns a dictionary matching ChatResponse schema + final_state info.
        """
        # 1. Tool Gating (Optional High-Speed Check)
        if settings.AGENT_TOOL_GATE:
            gate_decision = self._run_gate(user_text)
            if not gate_decision.get("use_tools", False):
                # Fast path: Chat only
                response = self.llm.invoke([
                    SystemMessage(content="You are a helpful assistant. Answer the user directly without tools."),
                    HumanMessage(content=user_text)
                ])
                # Wrap in simple response
                return {
                   "ok": True,
                   "title": "Assistant Response",
                   "summary_md": response.content,
                   "tables": [],
                   "charts": [],
                   "tool_trace": [],
                   "meta": {"final_state": "chat_only"}
                }

        # 2. Agent Execution
        # Inject Schema Instructions
        schema_instructions = """
        IMPORTANT: Your final response MUST be a valid JSON object matching this schema:
        {
            "ok": bool,
            "title": str,
            "summary_md": "Markdown summary of the answer",
            "warnings": [str],
            "tables": [{ "title": str, "columns": [str], "rows": [{col: val}], "data_ref": "table_name_if_persisted" }],
            "charts": [{ "title": str, "kind": "line"|"bar"|"area", "x": str, "y": str, "data_ref": "duckdb_table_or_query" }]
        }
        If you created data in DuckDB (e.g. ibkr_orders, ibkr_fills, prices), use "data_ref" to point to it for charts.
        Do not wrap the JSON in markdown blocks. Output raw JSON.
        """
        
        messages = [SystemMessage(content=AGENT_SYSTEM_PROMPT + "\n" + schema_instructions)]
        
        # Add history
        for msg in chat_history:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            else:
                # We assume history content is just the string summary for context
                messages.append(AIMessage(content=msg["content"]))
                
        messages.append(HumanMessage(content=user_text))
        
        # Invoke Graph
        try:
            result = self.agent_graph.invoke(
                {"messages": messages}, 
                config={"recursion_limit": settings.AGENT_MAX_TOOL_CALLS * 2 + 2}
            )
            
            final_messages = result["messages"]
            last_msg = final_messages[-1]
            
            # --- Extract Trace ---
            tool_calls_map = {}
            trace = []
            
            for msg in final_messages:
                # 1. Capture Tool Calls requested by AI
                if isinstance(msg, AIMessage) and hasattr(msg, "tool_calls") and msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_calls_map[tc["id"]] = {
                            "tool": tc["name"],
                            "args": tc["args"]
                        }
                
                # 2. Capture Tool Outputs
                if isinstance(msg, ToolMessage):
                    call_id = msg.tool_call_id
                    if call_id in tool_calls_map:
                        rec = tool_calls_map[call_id]
                        try:
                            parsed_content = json.loads(msg.content)
                        except:
                            parsed_content = msg.content
                            
                        trace.append({
                            "tool": rec["tool"],
                            "args": rec["args"],
                            "output": parsed_content
                        })

            # --- Parse Final Response ---
            def parse_response(text: str) -> Optional[Dict]:
                """Attempt to parse JSON from text."""
                text = text.strip()
                if text.startswith("```json"):
                     text = text[7:]
                if text.startswith("```"):
                     text = text[3:]
                if text.endswith("```"):
                     text = text[:-3]
                text = text.strip()
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return None

            final_json = parse_response(last_msg.content)
            
            # --- JSON Repair Step ---
            if not final_json:
                logger.warning("Agent returned invalid JSON, attempting repair.")
                repair_prompt = [
                    SystemMessage(content="Your last response was not valid JSON. Please fix formatting and output ONLY the JSON object matching the schema."),
                    AIMessage(content=last_msg.content)
                ]
                repair_resp = self.llm.invoke(repair_prompt)
                final_json = parse_response(repair_resp.content)
            
            # --- Finalize ---
            if final_json:
                # Ensure fields exist
                if "ok" not in final_json: final_json["ok"] = True
                if "summary_md" not in final_json: 
                    final_json["summary_md"] = str(final_json)
                
                # Check for tool outputs (Charts/Tables) mapping?
                # The agent should have populated them.
                # We append the trace.
                final_json["tool_trace"] = trace
                final_json["meta"] = {"final_state": "agent_complete"}
                return final_json
            else:
                # Final Fallback
                return {
                    "ok": False,
                    "title": "Error",
                    "summary_md": "I failed to generate a structured response. Here is the raw output:\n\n" + last_msg.content,
                    "tables": [],
                    "charts": [],
                    "tool_trace": trace,
                    "warnings": ["JSON Parsing Failed"],
                    "meta": {"final_state": "fallback_error"}
                }
            
        except Exception as e:
            logger.error("Agent execution failed", error=str(e))
            return {
                "ok": False,
                "title": "Error",
                "summary_md": f"I encountered an error executing the request: {str(e)}",
                "tables": [],
                "charts": [],
                "tool_trace": [],
                "meta": {"final_state": "error"}
            }

    def _run_gate(self, user_text: str) -> Dict[str, Any]:
        """Ask LLM if we need tools."""
        try:
            # Using JSON mode if available or just parsing text
            prompt = [
                SystemMessage(content=ROUTER_PROMPT),
                HumanMessage(content=user_text)
            ]
            response = self.llm.invoke(prompt)
            content = response.content.replace("```json", "").replace("```", "").strip()
            return json.loads(content)
        except Exception as e:
            logger.warning("Gate failed, defaulting to tools", error=str(e))
            return {"use_tools": True}
