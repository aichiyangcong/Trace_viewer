import unittest

from app.parser import parse_raw_records


class ParserTest(unittest.TestCase):
    def test_parses_text_observation_as_output_step(self):
        steps = parse_raw_records([
            {
                "raw_id": 10,
                "raw_type": "observation",
                "payload": {
                    "id": "obs-1",
                    "type": "GENERATION",
                    "output": "Final answer",
                    "usage": {"input": 3, "output": 4, "total": 7},
                },
            }
        ])

        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["tool_name"], "__text__")
        self.assertEqual(steps[0]["category"], "output")
        self.assertEqual(steps[0]["status"], "success")
        self.assertEqual(steps[0]["output_summary"], "Final answer")
        self.assertEqual(steps[0]["raw_output_id"], 10)
        self.assertEqual(steps[0]["total_tokens"], 7)

    def test_parses_tool_observation_and_detects_error(self):
        steps = parse_raw_records([
            {
                "raw_id": 11,
                "raw_type": "observation",
                "payload": {
                    "id": "obs-2",
                    "type": "TOOL",
                    "name": "dpaas-query",
                    "input": {"query": "select 1"},
                    "output": "Error: permission denied",
                    "latency": 1.5,
                },
            }
        ])

        self.assertEqual(steps[0]["tool_name"], "dpaas-query")
        self.assertEqual(steps[0]["category"], "execute")
        self.assertEqual(steps[0]["status"], "error")
        self.assertIn("permission", steps[0]["error_message"])
        self.assertEqual(steps[0]["duration_ms"], 1500)


if __name__ == "__main__":
    unittest.main()
