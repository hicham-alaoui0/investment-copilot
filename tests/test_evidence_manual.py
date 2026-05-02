import unittest
from unittest.mock import MagicMock, patch
import pandas as pd
import json
import os
import sys

# Add src to path
sys.path.append(os.path.join(os.getcwd(), "src"))

from invcopilot.alpha.evidence_pack import build_evidence_pack

class TestEvidencePack(unittest.TestCase):
    
    @patch("invcopilot.alpha.evidence_pack.duckdb")
    def test_dirty_data_resilience(self, mock_duckdb):
        # Simulate DB returning a pipeline run with "Dirty" data (Strings instead of floats)
        
        # Mock connection
        mock_conn = MagicMock()
        mock_duckdb.connect.return_value = mock_conn
        
        # 1. First call (check cache) -> None
        # 2. Second call (load pipeline run) -> Returns valid JSON structure but invalid types
        
        run_id = "test_run_bad_types"
        
        # top_data: Strings explicitly
        top_data = [
            {"ticker": "A", "WEIGHT": "0.5", "WEIGHT_PCT": "50.0", "COMPOSITE_SCORE": "90.0", "VALUE_SCORE": "80"},
            {"ticker": "B", "WEIGHT": "0.5", "WEIGHT_PCT": "50.0", "COMPOSITE_SCORE": 85.0} # Mixed types
        ]
        
        # panel_data
        panel_data = [
            {"ticker": "A", "PE_RATIO": "20.5x", "VALUE_SCORE": "80.0", "QUALITY_SCORE": 80}, # String score
            {"ticker": "B", "PE_RATIO": 15.0, "VALUE_SCORE": 70.0, "QUALITY_SCORE": "70"}   # String score
        ]
        
        meta = {"params": {"index": "SPX"}}
        
        # Mock fetches
        # fetchone for cache -> None
        # fetchone for pipeline -> (top_json, panel_json, meta_json)
        
        def side_effect_execute(query, params=None):
            m = MagicMock()
            if "FROM alpha_evidence_pack" in query:
                m.fetchone.return_value = None
            elif "FROM alpha_pipeline_runs" in query:
                m.fetchone.return_value = (
                    json.dumps(top_data),
                    json.dumps(panel_data),
                    json.dumps(meta)
                )
            return m
            
        mock_conn.execute.side_effect = side_effect_execute
        
        print(">>> Attempting build_evidence_pack with dirty string data...")
        try:
            pack = build_evidence_pack(run_id, top_k=10)
            print(">>> Success!")
            
            # Verify conversions
            # Weight should be float
            self.assertIsInstance(pack["portfolio_summary"]["concentration"]["top1_pct"], float)
            
            # Exposure should handle the scores
            # If VALUE_SCORE was string "80", it should be handled or ignored?
            # It should ideally be cast to float.
            
        except Exception as e:
            print(f">>> FAILED with {type(e).__name__}: {e}")
            raise e

if __name__ == "__main__":
    unittest.main()
