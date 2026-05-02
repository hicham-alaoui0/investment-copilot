import unittest
from invcopilot.alpha.ai.decision_policy import apply_decision_policy

class TestDecisionPolicyDirty(unittest.TestCase):
    
    def test_dirty_strings_in_policy(self):
        # Scenario: Data comes in as strings (e.g. from JSON or CSV without casting)
        row = {
            "scores": {
                "composite": "75.0",  # String
                "coverage": "85",     # String
                "VALUE": "80",        # String
                "QUALITY": "80",
                "MOMENTUM": "30",     # String, < 40 check should fail if not cast
                "OVERLAY": "50",
                "ESTIMATES": "50"
            }
        }
        print("Testing dirty string inputs in policy...")
        try:
            res = apply_decision_policy(row)
            print("Success!")
            # Should be WATCH due to momentum < 40
            self.assertEqual(res["action"], "WATCH")
        except TypeError as e:
            print(f"Caught expected TypeError: {e}")
            raise e

if __name__ == "__main__":
    unittest.main()
