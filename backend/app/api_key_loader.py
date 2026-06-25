from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProjectKey:
    name: str
    host: str
    public_key: str
    secret_key: str
    enabled: bool = True


def _parse_bool(value: str) -> bool:
    return value.strip().strip("\'").strip('"').lower() not in {"false", "0", "no", "off"}


def _clean_value(value: str) -> str:
    cleaned = value.strip().strip("\'").strip('"').strip()
    return cleaned.replace("https: //", "https://").replace("http: //", "http://")


def _normalize_key(key: str) -> str:
    mapping = {
        "LANGFUSE_BASE_URL": "host",
        "LANGFUSE_PUBLIC_KEY": "public_key",
        "LANGFUSE_SECRET_KEY": "secret_key",
    }
    return mapping.get(key.strip(), key.strip())


def load_api_keys(
    path: str | Path = "APIkey.md",
    limit: int | None = None,
    *,
    include_disabled: bool = False,
) -> list[ProjectKey]:
    key_path = Path(path)
    if not key_path.exists():
        return []

    projects: list[ProjectKey] = []
    current_name: str | None = None
    current: dict[str, str] = {}

    def flush() -> None:
        nonlocal current_name, current
        if not current_name:
            return
        missing = [field for field in ("host", "public_key", "secret_key") if not current.get(field)]
        if missing:
            raise ValueError(f"Project {current_name!r} missing required field: {missing[0]}")
        enabled = _parse_bool(current.get("enabled", "true"))
        if enabled or include_disabled:
            projects.append(
                ProjectKey(
                    name=current_name,
                    host=current["host"].rstrip("/"),
                    public_key=current["public_key"],
                    secret_key=current["secret_key"],
                    enabled=enabled,
                )
            )
        current_name = None
        current = {}

    for raw_line in key_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("# "):
            continue
        if line.startswith("## "):
            flush()
            current_name = line[3:].strip()
            current = {}
            continue
        if (":" in line or "=" in line) and current_name:
            sep = "=" if "=" in line and (":" not in line or line.index("=") < line.index(":")) else ":"
            key, value = line.split(sep, 1)
            current[_normalize_key(key)] = _clean_value(value)

    flush()
    return projects[:limit] if limit is not None else projects
