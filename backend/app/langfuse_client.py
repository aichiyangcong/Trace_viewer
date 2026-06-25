from __future__ import annotations

import base64
from typing import Any

import httpx


class LangfuseClient:
    def _headers(self, project: dict[str, Any]) -> dict[str, str]:
        token = base64.b64encode(f"{project['public_key']}:{project['secret_key']}".encode()).decode()
        return {"Authorization": f"Basic {token}"}

    def list_sessions(self, project: dict[str, Any], limit: int) -> list[dict[str, Any]]:
        # Langfuse deployments differ by version; try common public API shapes.
        base = project["host"].rstrip("/")
        with httpx.Client(timeout=20) as client:
            resp = client.get(f"{base}/api/public/sessions", headers=self._headers(project), params={"limit": limit})
            resp.raise_for_status()
            data = resp.json()
        if isinstance(data, list):
            return data
        return data.get("data") or data.get("sessions") or []

    def list_sessions_page(
        self,
        project: dict[str, Any],
        *,
        limit: int,
        page: int,
        from_timestamp: str | None = None,
    ) -> dict[str, Any]:
        base = project["host"].rstrip("/")
        params: dict[str, Any] = {"limit": limit, "page": page}
        if from_timestamp:
            params["fromTimestamp"] = from_timestamp
        with httpx.Client(timeout=20) as client:
            resp = client.get(f"{base}/api/public/sessions", headers=self._headers(project), params=params)
            resp.raise_for_status()
            data = resp.json()
        if isinstance(data, list):
            return {"items": data, "total_pages": 1}
        meta = data.get("meta") or {}
        return {
            "items": data.get("data") or data.get("sessions") or [],
            "total_pages": int(meta.get("totalPages") or meta.get("total_pages") or 1),
            "page": int(meta.get("page") or page),
        }

    def list_observations(self, project: dict[str, Any], session_id: str, limit: int) -> list[dict[str, Any]]:
        base = project["host"].rstrip("/")
        with httpx.Client(timeout=20) as client:
            resp = client.get(
                f"{base}/api/public/observations",
                headers=self._headers(project),
                params={"sessionId": session_id, "limit": limit},
            )
            resp.raise_for_status()
            data = resp.json()
        if isinstance(data, list):
            return data
        return data.get("data") or data.get("observations") or []
