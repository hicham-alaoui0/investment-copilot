"""Bloomberg Field Search Service."""
import pandas as pd
from typing import Optional, List, Any, Dict
from invcopilot.logging import get_logger
from invcopilot.providers.base import ProviderResult, ProviderError
from invcopilot.bloomberg.session import BlpSessionManager

logger = get_logger(__name__)

class FieldSearch:
    """Service to search for Bloomberg API Fields."""

    def __init__(self, session_manager: BlpSessionManager):
        self._manager = session_manager
        self._service_name = "//blp/apiflds"

    def search(self, query: str, max_results: int = 50) -> ProviderResult[pd.DataFrame]:
        """
        Search for fields using //blp/apiflds service.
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
                    error=ProviderError("BLOOMBERG_FIELDS", "search", "Service not available")
                )

            request = service.createRequest("FieldSearchRequest")
            request.set("searchSpec", query)
            # Some versions use 'searchSpec', checking standard schema.
            # If standard apiflds schema:
            # request: FieldSearchRequest
            #   searchSpec: string
            #   exclude: string (optional)
            
            logger.info(f"Searching for Field '{query}'")
            
            events, req_err = self._manager.send_request(request)
            if req_err:
                return ProviderResult(ok=False, error=req_err)

            data = self._parse_search_results(events)
            
            if not data:
                return ProviderResult(
                    ok=False,
                    error=ProviderError("BLOOMBERG_FIELDS", "search", "No results found")
                )
                
            df = pd.DataFrame(data)
            return ProviderResult(ok=True, data=df)

        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider="BLOOMBERG_FIELDS",
                    operation="search",
                    message="Search exception",
                    details=str(e)
                )
            )

    def _parse_search_results(self, events: List[Any]) -> List[Dict]:
        """Parse FieldSearchResponse."""
        results = []
        for ev in events:
            for msg in ev:
                # FieldSearchResponse contains 'fieldData' array
                if msg.asElement().hasElement("fieldData"):
                    field_array = msg.getElement("fieldData")
                    for i in range(field_array.numValues()):
                        item = field_array.getValue(i)
                        
                        row = {}
                        if item.hasElement("id"):
                            row["fieldId"] = item.getElementAsString("id")
                        if item.hasElement("mnemonic"):
                            row["mnemonic"] = item.getElementAsString("mnemonic")
                        if item.hasElement("description"):
                            row["description"] = item.getElementAsString("description")
                        if item.hasElement("datatype"):
                            row["datatype"] = item.getElementAsString("datatype")
                            
                        results.append(row)
        return results
