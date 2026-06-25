import tempfile
import unittest
from pathlib import Path

from app.config import load_config


class ConfigTest(unittest.TestCase):
    def test_loads_scan_limits_from_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text(
                """scan:
  max_projects: 19
  max_sessions_per_project: 7
  max_observations_per_session: 88
  retention_days: 45
  vacuum_after_cleanup: true
""",
                encoding="utf-8",
            )

            config = load_config(path)

            self.assertEqual(config.scan.max_projects, 19)
            self.assertEqual(config.scan.max_sessions_per_project, 7)
            self.assertEqual(config.scan.max_observations_per_session, 88)
            self.assertEqual(config.scan.retention_days, 45)
            self.assertTrue(config.scan.vacuum_after_cleanup)


if __name__ == "__main__":
    unittest.main()
