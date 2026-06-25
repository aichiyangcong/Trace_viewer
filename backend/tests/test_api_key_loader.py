import tempfile
import unittest
from pathlib import Path

from app.api_key_loader import load_api_keys


class ApiKeyLoaderTest(unittest.TestCase):
    def test_loads_enabled_projects_and_skips_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "APIkey.md"
            key_file.write_text(
                """# Keys

## alpha
host: https://langfuse.example.com
public_key: pk-alpha
secret_key: sk-alpha
enabled: true

## beta
host: https://langfuse.example.com
public_key: pk-beta
secret_key: sk-beta
enabled: false
""",
                encoding="utf-8",
            )

            projects = load_api_keys(key_file, limit=2)

            self.assertEqual([p.name for p in projects], ["alpha"])
            self.assertEqual(projects[0].host, "https://langfuse.example.com")
            self.assertEqual(projects[0].public_key, "pk-alpha")
            self.assertEqual(projects[0].secret_key, "sk-alpha")

    def test_requires_project_key_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "APIkey.md"
            key_file.write_text(
                """# Keys

## broken
host: https://langfuse.example.com
public_key: pk-broken
""",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "secret_key"):
                load_api_keys(key_file)


if __name__ == "__main__":
    unittest.main()

class EnvStyleApiKeyLoaderTest(unittest.TestCase):
    def test_loads_langfuse_env_style_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "APIkey.md"
            key_file.write_text(
                """# Langfuse API Keys

## 铁仕
LANGFUSE_SECRET_KEY="sk-secret"
LANGFUSE_PUBLIC_KEY="pk-public"
LANGFUSE_BASE_URL="https: //example.langfuse.local"

## disabled
LANGFUSE_SECRET_KEY="sk-disabled"
LANGFUSE_PUBLIC_KEY="pk-disabled"
LANGFUSE_BASE_URL="https://example.langfuse.local"
enabled=false
""",
                encoding="utf-8",
            )

            projects = load_api_keys(key_file)

            self.assertEqual(len(projects), 1)
            self.assertEqual(projects[0].name, "铁仕")
            self.assertEqual(projects[0].host, "https://example.langfuse.local")
            self.assertEqual(projects[0].public_key, "pk-public")
            self.assertEqual(projects[0].secret_key, "sk-secret")
