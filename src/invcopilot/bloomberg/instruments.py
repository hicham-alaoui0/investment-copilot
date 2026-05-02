"""Bloomberg Instrument Lookup Service."""
import pandas as pd
from typing import Optional, List, Any, Dict
from invcopilot.logging import get_logger
from invcopilot.providers.base import ProviderResult, ProviderError
from invcopilot.bloomberg.session import BlpSessionManager

logger = get_logger(__name__)

class InstrumentLookup:
    """Service to search for Bloomberg instruments."""

    def __init__(self, session_manager: BlpSessionManager):
        self._manager = session_manager
        self._service_name = "//blp/instruments"

    def search(self, query: str, max_results: int = 20) -> ProviderResult[pd.DataFrame]:
        """
        Search for instruments using //blp/instruments service.
        """
        if not query:
            return ProviderResult(ok=True, data=pd.DataFrame())

        # Ensure session is started and service is open
        ok, err = self._manager.open_service(self._service_name)
        if not ok:
            return ProviderResult(ok=False, error=err)

        try:
            service = self._manager.get_service(self._service_name)
            if not service:
                 return ProviderResult(
                    ok=False, 
                    error=ProviderError("BLOOMBERG_INSTRUMENTS", "search", "Service not available")
                )

            request = service.createRequest("instrumentListRequest")
            request.set("query", query)
            request.set("maxResults", max_results)
            # resultLimit is deprecated or alias? maxResults is standard.
            
            logger.info(f"Searching for '{query}' (max={max_results})")
            
            events, req_err = self._manager.send_request(request)
            if req_err:
                return ProviderResult(ok=False, error=req_err)

            data = self._parse_search_results(events)
            
            if not data:
                return ProviderResult(
                    ok=False,
                    error=ProviderError("BLOOMBERG_INSTRUMENTS", "search", "No results found")
                )
                
            df = pd.DataFrame(data)
            return ProviderResult(ok=True, data=df)

        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider="BLOOMBERG_INSTRUMENTS",
                    operation="search",
                    message="Search exception",
                    details=str(e)
                )
            )

    def _parse_search_results(self, events: List[Any]) -> List[Dict]:
        """Parse instrumentListResponse."""
        results = []
        for ev in events:
            for msg in ev:
                if msg.asElement().hasElement("results"):
                    res_array = msg.getElement("results")
                    for i in range(res_array.numValues()):
                        item = res_array.getValue(i)
                        
                        row = {}
                        if item.hasElement("security"):
                            row["security"] = item.getElementAsString("security")
                        if item.hasElement("description"):
                            row["description"] = item.getElementAsString("description")
                        
                        # exact structure depends on BLP response schema, 
                        # usually security and description are main ones.
                        results.append(row)
        return results
