from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class ScanConfig:
    max_projects: int | None = None
    max_sessions_per_project: int = 5
    max_observations_per_session: int = 100
    retention_days: int = 30
    vacuum_after_cleanup: bool = False


@dataclass(frozen=True)
class AppConfig:
    scan: ScanConfig = field(default_factory=ScanConfig)


def load_config(path: str | Path | None = None) -> AppConfig:
    if not path:
        return AppConfig()
    config_path = Path(path)
    if not config_path.exists():
        return AppConfig()
    data: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    scan = data.get("scan") or {}
    max_projects = scan.get("max_projects")
    return AppConfig(
        scan=ScanConfig(
            max_projects=int(max_projects) if max_projects not in (None, "") else None,
            max_sessions_per_project=int(scan.get("max_sessions_per_project") or 5),
            max_observations_per_session=int(scan.get("max_observations_per_session") or 100),
            retention_days=int(scan.get("retention_days") or 30),
            vacuum_after_cleanup=bool(scan.get("vacuum_after_cleanup") or False),
        )
    )
