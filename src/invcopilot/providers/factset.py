"""FactSet provider implementation (Upload/Local DB based)."""
import os
import duckdb
import pandas as pd
from datetime import date
from typing import Optional, List, Any

from invcopilot.providers.base import MarketDataProvider, ProviderResult, ProviderError
from invcopilot.config import settings, ProviderType
from invcopilot.logging import get_logger
from invcopilot.storage.duckdb_cache import DB_PATH

logger = get_logger(__name__)

class FactSetUploadProvider(MarketDataProvider):
    """
    FactSet provider that reads from local uploaded datasets in DuckDB.
    Expected tables: fs_universe, fs_prices
    """

    def __init__(self) -> None:
        self.upload_dir = settings.FACTSET_UPLOAD_DIR
        self.provider_name = ProviderType.FACTSET.value
        self.db_path = DB_PATH

    def _get_conn(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(self.db_path)

    def ping(self) -> tuple[bool, Optional[ProviderError]]:
        """
        Check if upload directory exists and datasets are registered.
        """
        # 1. Check Upload Directory
        if not os.path.exists(self.upload_dir):
            return False, ProviderError(
                provider=self.provider_name,
                operation="ping",
                message="Upload directory missing",
                details=f"Directory '{self.upload_dir}' does not exist."
            )

        conn = self._get_conn()
        try:
            # 2. Check Registry Table
            # simple check if table exists
            tables = conn.execute("SHOW TABLES").fetchall()
            table_names = [t[0] for t in tables]
            
            if "dataset_registry" not in table_names:
                 return False, ProviderError(
                    provider=self.provider_name,
                    operation="ping",
                    message="Registry not initialized",
                    details="dataset_registry table is missing in DuckDB."
                )

            # 3. Check for Registered Datasets
            # We need at least ONE dataset to consider this 'Online' / useful
            count = conn.execute("SELECT COUNT(*) FROM dataset_registry").fetchone()[0]
            if count == 0:
                return False, ProviderError(
                    provider=self.provider_name,
                    operation="ping",
                    message="No uploaded datasets yet",
                    details="Please upload FactSet files via the Admin/Upload interface."
                )
                
            return True, None
            
        except Exception as e:
            return False, ProviderError(
                provider=self.provider_name,
                operation="ping",
                message="Database error",
                details=str(e)
            )
        finally:
            conn.close()

    def get_universe(
        self, 
        index_code: str, 
        as_of: date, 
        min_price: Optional[float] = None, 
        min_adv_usd: Optional[float] = None
    ) -> ProviderResult[List[str]]:
        """
        Fetch universe from 'fs_universe' table.
        """
        is_ok, error = self.ping()
        if not is_ok:
             return ProviderResult(ok=False, error=error)
        
        conn = self._get_conn()
        try:
            # Check table existence
            tables = [t[0] for t in conn.execute("SHOW TABLES").fetchall()]
            if "fs_universe" not in tables:
                return ProviderResult(
                    ok=False,
                    error=ProviderError(
                        provider=self.provider_name,
                        operation="get_universe",
                        message="Universe table missing",
                        details="Table 'fs_universe' not found. Please upload universe data."
                    )
                )

            # Build Query
            query = "SELECT ticker FROM fs_universe WHERE index_code = ? AND as_of = ?"
            params = [index_code, as_of]

            # Check optional columns if filters applied
            # We can inspect columns first
            columns = [c[0] for c in conn.execute("DESCRIBE fs_universe").fetchall()]
            
            if min_price is not None:
                if "price" not in columns:
                    return ProviderResult(
                        ok=False,
                        error=ProviderError(
                            provider=self.provider_name,
                            operation="get_universe",
                            message="Filter unavailable",
                            details="Cannot filter by 'min_price'; 'price' column missing in fs_universe."
                        )
                    )
                query += " AND price >= ?"
                params.append(min_price)

            if min_adv_usd is not None:
                 if "adv_usd" not in columns:
                    return ProviderResult(
                        ok=False,
                        error=ProviderError(
                            provider=self.provider_name,
                            operation="get_universe",
                            message="Filter unavailable",
                            details="Cannot filter by 'min_adv_usd'; 'adv_usd' column missing in fs_universe."
                        )
                    )
                 query += " AND adv_usd >= ?"
                 params.append(min_adv_usd)
            
            # Execute
            df = conn.execute(query, params).fetch_df()
            
            return ProviderResult(
                ok=True,
                data=df["ticker"].tolist(),
                meta={"source": "DUCKDB_UPLOAD"}
            )
            
        except Exception as e:
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider=self.provider_name,
                    operation="get_universe",
                    message="Query failed",
                    details=str(e)
                )
            )
        finally:
            conn.close()

    def get_history_px(
        self, 
        tickers: List[str], 
        field: str, 
        start: date, 
        end: date,
        interval: str = "1d"
    ) -> ProviderResult[pd.DataFrame]:
        """
        Fetch prices from 'fs_prices' table.
        """
        if interval != "1d":
            return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider=self.provider_name,
                    operation="get_history_px",
                    message="Unsupported interval",
                    details=f"FactSet Upload provider only supports Daily (1d). Requested: {interval}"
                )
            )

        is_ok, error = self.ping()
        if not is_ok:
             return ProviderResult(ok=False, error=error)
             
        conn = self._get_conn()
        try:
            # Check table existence
            tables = [t[0] for t in conn.execute("SHOW TABLES").fetchall()]
            if "fs_prices" not in tables:
                return ProviderResult(
                    ok=False,
                    error=ProviderError(
                        provider=self.provider_name,
                        operation="get_history_px",
                        message="Prices table missing",
                        details="Table 'fs_prices' not found. Please upload price data."
                    )
                )
            
            # Query
            query = """
                SELECT date, ticker, value
                FROM fs_prices
                WHERE field = ?
                  AND date BETWEEN ? AND ?
                  AND ticker IN (SELECT unnest(?))
                ORDER BY date
            """
            
            df_long = conn.execute(query, [field, start, end, tickers]).fetch_df()

            if df_long.empty:
                # If no data at all, return empty (or error? Prompt says "If some tickers have no data -> return error")
                # But wait, fail hard.
                return ProviderResult(
                    ok=False,
                    error=ProviderError(
                        provider=self.provider_name,
                        operation="get_history_px",
                        message="No data found",
                        details="No matching records in fs_prices for range/tickers."
                    )
                )

            # Check coverage
            found_tickers = set(df_long["ticker"].unique())
            missing = set(tickers) - found_tickers
            
            if missing:
                return ProviderResult(
                    ok=False,
                    error=ProviderError(
                        provider=self.provider_name,
                        operation="get_history_px",
                        message="Incomplete data",
                        details=f"Missing data for tickers: {', '.join(missing)}"
                    )
                )
            
            # Pivot
            df_wide = df_long.pivot(index="date", columns="ticker", values="value")
            df_wide.index = pd.to_datetime(df_wide.index)
            
            return ProviderResult(
                ok=True,
                data=df_wide,
                meta={"source": "DUCKDB_UPLOAD"}
            )

        except Exception as e:
             return ProviderResult(
                ok=False,
                error=ProviderError(
                    provider=self.provider_name,
                    operation="get_history_px",
                    message="Query failed",
                    details=str(e)
                )
            )
        finally:
            conn.close()

    def get_ref_data(self, tickers: List[str], fields: List[str]) -> ProviderResult[pd.DataFrame]:
        return ProviderResult(
            ok=False,
            error=ProviderError(
                provider=self.provider_name,
                operation="get_ref_data",
                message="Not implemented",
                details="FactSet Upload Provider does not support reference data yet."
            )
        )
