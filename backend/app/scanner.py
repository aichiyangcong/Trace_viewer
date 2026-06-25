from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from app.parser import normalize_trace_io, parse_raw_records
from app.repositories import TraceRepository


class LangfuseLikeClient(Protocol):
    def list_sessions(self, project: dict[str, Any], limit: int) -> list[dict[str, Any]]: ...
    def list_observations(self, project: dict[str, Any], session_id: str, limit: int) -> list[dict[str, Any]]: ...


def _session_external_id(payload: dict[str, Any]) -> str:
    for key in ("id", "sessionId", "session_id"):
        if payload.get(key):
            return str(payload[key])
    raise ValueError("Langfuse session payload missing id")


def _first_text(observations: list[dict[str, Any]], field: str) -> str | None:
    for obs in observations:
        value = obs.get(field)
        if isinstance(value, str) and value.strip():
            return value[:1000]
        if value is not None:
            return str(value)[:1000]
    return None


def _import_session(
    repo: TraceRepository,
    client: LangfuseLikeClient,
    project: dict[str, Any],
    session_payload: dict[str, Any],
    *,
    max_observations_per_session: int,
) -> str:
    external_id = _session_external_id(session_payload)
    observation_limit = min(int(max_observations_per_session), 100)
    observations = client.list_observations(project, external_id, limit=observation_limit)
    session_id = repo.upsert_session(
        project_id=project["id"],
        langfuse_session_id=external_id,
        user_query=_first_text(observations, "input"),
        final_output=_first_text(list(reversed(observations)), "output"),
        model_name=session_payload.get("model") or session_payload.get("modelName"),
        status=session_payload.get("status") or "unknown",
        session_started_at=session_payload.get("createdAt") or session_payload.get("timestamp"),
    )
    repo.clear_imported_raw(session_id)
    raw_records = []
    for obs in observations[:max_observations_per_session]:
        raw_id = repo.insert_raw(
            session_id,
            "observation",
            obs,
            external_observation_id=obs.get("id"),
            external_trace_id=obs.get("traceId") or obs.get("trace_id"),
        )
        raw_records.append({"raw_id": raw_id, "raw_type": "observation", "payload": obs})
    repo.replace_steps(session_id, parse_raw_records(raw_records), parser_version="v0")
    repo.replace_trace_io(session_id, normalize_trace_io(raw_records), parser_version="v2")
    return session_id


def run_once(
    repo: TraceRepository,
    client: LangfuseLikeClient,
    *,
    max_projects: int = 2,
    max_sessions_per_project: int = 5,
    max_observations_per_session: int = 500,
) -> dict[str, Any]:
    return run_projects(
        repo,
        client,
        repo.list_projects_for_scan(limit=max_projects),
        max_sessions_per_project=max_sessions_per_project,
        max_observations_per_session=max_observations_per_session,
    )


def run_projects(
    repo: TraceRepository,
    client: LangfuseLikeClient,
    projects: list[dict[str, Any]],
    *,
    max_sessions_per_project: int = 5,
    max_observations_per_session: int = 500,
) -> dict[str, Any]:
    scanned_sessions = 0
    imported_sessions = 0
    failed_sessions = 0
    errors = []

    for project in projects:
        try:
            sessions = client.list_sessions(project, limit=max_sessions_per_project)
        except Exception as exc:
            errors.append({"project": project.get("name"), "stage": "list_sessions", "error": str(exc)[:300]})
            continue

        for session_payload in sessions[:max_sessions_per_project]:
            scanned_sessions += 1
            try:
                _import_session(repo, client, project, session_payload, max_observations_per_session=max_observations_per_session)
                imported_sessions += 1
            except Exception as exc:
                failed_sessions += 1
                errors.append({"project": project.get("name"), "session": session_payload.get("id") or session_payload.get("sessionId"), "stage": "import_session", "error": str(exc)[:300]})

        if imported_sessions or scanned_sessions:
            repo.mark_project_scanned(project["id"])

    return {"scanned_sessions": scanned_sessions, "imported_sessions": imported_sessions, "failed_sessions": failed_sessions, "errors": errors[:20]}


def _from_timestamp(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat().replace("+00:00", "Z")


def run_recent_days(
    repo: TraceRepository,
    client: LangfuseLikeClient,
    *,
    days: int = 7,
    page_limit: int = 50,
    max_pages_per_project: int = 100,
    max_observations_per_session: int = 500,
) -> dict[str, Any]:
    scanned_sessions = 0
    imported_sessions = 0
    failed_sessions = 0
    errors = []
    from_timestamp = _from_timestamp(days)

    for project in repo.list_projects_for_scan(limit=None):
        page = 1
        while page <= max_pages_per_project:
            try:
                if hasattr(client, "list_sessions_page"):
                    page_data = client.list_sessions_page(project, limit=page_limit, page=page, from_timestamp=from_timestamp)
                    sessions = page_data.get("items") or []
                    total_pages = int(page_data.get("total_pages") or page)
                else:
                    sessions = client.list_sessions(project, limit=page_limit)
                    total_pages = 1
            except Exception as exc:
                errors.append({"project": project.get("name"), "stage": "list_sessions_page", "page": page, "error": str(exc)[:300]})
                break

            if not sessions:
                break
            for session_payload in sessions:
                scanned_sessions += 1
                try:
                    _import_session(repo, client, project, session_payload, max_observations_per_session=max_observations_per_session)
                    imported_sessions += 1
                except Exception as exc:
                    failed_sessions += 1
                    errors.append({"project": project.get("name"), "session": session_payload.get("id") or session_payload.get("sessionId"), "stage": "import_session", "error": str(exc)[:300]})
            if page >= total_pages:
                break
            page += 1
        repo.mark_project_scanned(project["id"])

    return {
        "scanned_sessions": scanned_sessions,
        "imported_sessions": imported_sessions,
        "failed_sessions": failed_sessions,
        "from_timestamp": from_timestamp,
        "errors": errors[:50],
    }
