from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api_key_loader import load_api_keys
from app.config import AppConfig, load_config
from app.db import init_db
from app.langfuse_client import LangfuseClient
from app.parser import build_session_analysis_input, generate_template_analysis_report, normalize_trace_io, parse_raw_records
from app.repositories import TraceRepository
from app.scanner import LangfuseLikeClient, run_once, run_projects, run_recent_days


def create_app(
    *,
    db_path: str | Path = "../data/trace_viewer.sqlite",
    api_key_path: str | Path | None = "../APIkey.md",
    client: LangfuseLikeClient | None = None,
    frontend_dist: str | Path | None = "../frontend/dist",
    config_path: str | Path | None = "../config.yaml",
) -> FastAPI:
    app = FastAPI(title="Local Trace Viewer", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    repo = TraceRepository(init_db(Path(db_path)))
    app_config: AppConfig = load_config(config_path)
    app.state.repo = repo
    app.state.config = app_config
    app.state.langfuse_client = client or LangfuseClient()
    app.state.job_threads = {}

    def reload_keys_from_disk() -> int:
        if not api_key_path:
            return 0
        loaded = load_api_keys(api_key_path, include_disabled=True)
        for project in loaded:
            repo.upsert_project(project.name, project.host, project.public_key, project.secret_key, project.enabled)
        return len(loaded)

    def run_scan_with_config(projects: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        scan = app_config.scan
        selected_projects = projects
        if selected_projects is None:
            selected_projects = repo.list_projects_for_scan(limit=scan.max_projects)
        return run_projects(
            repo,
            app.state.langfuse_client,
            selected_projects,
            max_sessions_per_project=scan.max_sessions_per_project,
            max_observations_per_session=scan.max_observations_per_session,
        )

    def start_scan_job(scan_type: str, action: Callable[[], dict[str, Any]], project_id: str | None = None) -> dict[str, Any]:
        job_id = repo.create_scan_job(project_id=project_id, scan_type=scan_type)

        def worker() -> None:
            repo.start_scan_job(job_id)
            try:
                result = action()
            except Exception as exc:  # pragma: no cover - defensive guard around background work.
                repo.fail_scan_job(job_id, str(exc))
            else:
                status = "partial" if result.get("failed_sessions") else "success"
                repo.finish_scan_job(job_id, result, status=status)

        thread = threading.Thread(target=worker, name=f"trace-scan-{job_id[:8]}", daemon=True)
        app.state.job_threads[job_id] = thread
        thread.start()
        job = repo.get_scan_job(job_id) or {"id": job_id, "status": "pending"}
        return {"job_id": job_id, "status": job["status"], "job": job}

    reload_keys_from_disk()

    @app.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/projects")
    def projects() -> dict[str, Any]:
        return {"items": repo.list_projects()}

    @app.post("/api/projects/reload-keys")
    def reload_projects() -> dict[str, Any]:
        count = reload_keys_from_disk()
        return {"loaded_projects": count, "items": repo.list_projects()}

    @app.put("/api/projects/{project_id}/enabled")
    async def set_project_enabled(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        project = repo.set_project_enabled(project_id, bool(payload.get("enabled")))
        if not project:
            raise HTTPException(status_code=404, detail="project not found")
        return project

    @app.post("/api/scan/run-once")
    def scan_once(wait: bool = False) -> dict[str, Any]:
        if wait:
            scan = app_config.scan
            return run_once(
                repo,
                app.state.langfuse_client,
                max_projects=scan.max_projects or 2,
                max_sessions_per_project=scan.max_sessions_per_project,
                max_observations_per_session=scan.max_observations_per_session,
            )
        return start_scan_job("manual-once", lambda: run_once(repo, app.state.langfuse_client), None)

    @app.post("/api/scan/run-all")
    def scan_all(wait: bool = False) -> dict[str, Any]:
        if wait:
            return run_scan_with_config()
        return start_scan_job("manual-all", lambda: run_scan_with_config())

    @app.post("/api/scan/projects/{project_id}/run")
    def scan_project(project_id: str, wait: bool = False) -> dict[str, Any]:
        project = repo.get_project_for_scan(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="project not found")
        if wait:
            return run_scan_with_config([project])
        return start_scan_job("manual-project", lambda: run_scan_with_config([project]), project_id=project_id)


    @app.post("/api/scan/run-7d")
    def scan_recent_7d(wait: bool = False) -> dict[str, Any]:
        if wait:
            return run_recent_days(
                repo,
                app.state.langfuse_client,
                days=7,
                page_limit=50,
                max_pages_per_project=100,
                max_observations_per_session=app_config.scan.max_observations_per_session,
            )
        return start_scan_job(
            "manual-7d",
            lambda: run_recent_days(
                repo,
                app.state.langfuse_client,
                days=7,
                page_limit=50,
                max_pages_per_project=100,
                max_observations_per_session=app_config.scan.max_observations_per_session,
            ),
        )

    @app.get("/api/scan/jobs")
    def scan_jobs(limit: int = 20) -> dict[str, Any]:
        return {"items": repo.list_scan_jobs(limit=limit)}

    @app.get("/api/scan/jobs/{job_id}")
    def scan_job(job_id: str) -> dict[str, Any]:
        job = repo.get_scan_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="scan job not found")
        return job

    @app.get("/api/sessions")
    def sessions(
        project_id: str | None = None,
        label: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
        page: int = 1,
        size: int = 50,
    ) -> dict[str, Any]:
        return {
            "items": repo.list_sessions(
                project_id=project_id,
                label=label,
                status=status,
                keyword=keyword,
                page=page,
                size=size,
            ),
            "total": repo.count_sessions(project_id=project_id, label=label, status=status, keyword=keyword),
            "page": page,
            "size": size,
        }

    @app.get("/api/sessions/{session_id}")
    def session_detail(session_id: str) -> dict[str, Any]:
        detail = repo.get_session_detail(session_id)
        if not detail:
            raise HTTPException(status_code=404, detail="session not found")
        annotation = repo.get_annotation(session_id)
        if annotation:
            detail["annotation"] = annotation
        return detail

    @app.get("/api/sessions/{session_id}/steps/{step_id}/raw")
    def step_raw(session_id: str, step_id: int) -> Any:
        detail = repo.get_session_detail(session_id)
        if not detail:
            raise HTTPException(status_code=404, detail="session not found")
        step = next((item for item in detail["steps"] if int(item["id"]) == int(step_id)), None)
        if not step:
            raise HTTPException(status_code=404, detail="step not found")
        raw_id = step.get("raw_output_id") or step.get("raw_input_id")
        payload = repo.get_raw_payload(int(raw_id)) if raw_id else None
        if payload is None:
            raise HTTPException(status_code=404, detail="raw not found")
        return payload

    @app.get("/api/sessions/{session_id}/conversation")
    def session_conversation(session_id: str) -> dict[str, Any]:
        if not repo.get_session_detail(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        items = repo.list_trace_io(session_id)
        if not items:
            repo.replace_trace_io(session_id, normalize_trace_io(repo.list_raw_records(session_id)), parser_version="v2")
            items = repo.list_trace_io(session_id)

        input_messages: list[dict[str, Any]] = []
        output_messages: list[dict[str, Any]] = []
        seen_keys: set[str] = set()

        for item in items:
            input_json = item.get("input_json")
            output_json = item.get("output_json")

            if isinstance(input_json, list):
                for msg in input_json:
                    if not isinstance(msg, dict):
                        continue
                    role = str(msg.get("role") or "").lower()
                    if role not in ("system", "user", "tool"):
                        continue
                    content = msg.get("content") or ""
                    tool_call_id = str(msg.get("tool_call_id") or "")
                    key = f"{role}:{tool_call_id}:{str(content)[:300]}"
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    input_messages.append({
                        "role": role,
                        "content": content,
                        "tool_call_id": tool_call_id or None,
                        "name": msg.get("name"),
                    })

            if output_json is not None:
                out: dict[str, Any] = {
                    "tool_calls": [],
                    "reasoning_content": None,
                    "content": "",
                    "observation_id": item.get("observation_id"),
                    "step_name": item.get("name"),
                }
                if isinstance(output_json, dict):
                    out["content"] = output_json.get("content") or ""
                    raw_tool_calls = output_json.get("tool_calls") or []
                    if isinstance(raw_tool_calls, list):
                        for tc in raw_tool_calls:
                            if isinstance(tc, dict):
                                out["tool_calls"].append({
                                    "name": tc.get("name"),
                                    "args": tc.get("args") or {},
                                    "id": tc.get("id"),
                                })
                    additional_kwargs = output_json.get("additional_kwargs") or {}
                    out["reasoning_content"] = additional_kwargs.get("reasoning_content")
                if out["tool_calls"] or out["reasoning_content"] or out["content"]:
                    output_messages.append(out)

        return {"input_messages": input_messages, "output_messages": output_messages}

    @app.get("/api/sessions/{session_id}/trace-io")
    def session_trace_io(session_id: str) -> dict[str, Any]:
        if not repo.get_session_detail(session_id):
            raise HTTPException(status_code=404, detail="session not found")
        items = repo.list_trace_io(session_id)
        if not items:
            repo.replace_trace_io(session_id, normalize_trace_io(repo.list_raw_records(session_id)), parser_version="v2")
            items = repo.list_trace_io(session_id)
        return {"items": items}

    @app.post("/api/sessions/{session_id}/reparse")
    def reparse_session(session_id: str) -> dict[str, Any]:
        detail = repo.get_session_detail(session_id)
        if not detail:
            raise HTTPException(status_code=404, detail="session not found")
        raw_records = repo.list_raw_records(session_id)
        steps = parse_raw_records(raw_records)
        repo.replace_steps(session_id, steps, parser_version="v1")
        repo.replace_trace_io(session_id, normalize_trace_io(raw_records), parser_version="v2")
        updated = repo.get_session_detail(session_id)
        return {
            "session_id": session_id,
            "parser_version": updated["parser_version"] if updated else "v1",
            "total_steps": updated["total_steps"] if updated else len(steps),
            "error_steps": updated["error_steps"] if updated else 0,
        }

    @app.get("/api/sessions/{session_id}/analysis")
    def get_analysis(session_id: str) -> dict[str, Any]:
        analysis = repo.get_session_analysis(session_id)
        if not analysis:
            raise HTTPException(status_code=404, detail="analysis not found")
        return analysis

    @app.post("/api/sessions/{session_id}/analysis/generate")
    def generate_analysis(session_id: str) -> dict[str, Any]:
        detail = repo.get_session_detail(session_id)
        if not detail:
            raise HTTPException(status_code=404, detail="session not found")
        trace_io = repo.list_trace_io(session_id)
        if not trace_io:
            raw_records = repo.list_raw_records(session_id)
            trace_io = normalize_trace_io(raw_records)
            repo.replace_trace_io(session_id, trace_io, parser_version="v2")
            trace_io = repo.list_trace_io(session_id)
        analysis_input = build_session_analysis_input(detail, trace_io)
        markdown = generate_template_analysis_report(analysis_input)
        repo.save_session_analysis(
            session_id,
            markdown_report=markdown,
            analysis_input=analysis_input,
            parser_version=detail.get("parser_version") or "v1",
            analysis_version="template-v1",
            model_name="local-template",
            status="success",
        )
        return repo.get_session_analysis(session_id) or {}

    @app.put("/api/sessions/{session_id}/annotation")
    async def save_annotation(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        repo.save_annotation(
            session_id,
            payload.get("label") or "pending",
            payload.get("tags") or [],
            payload.get("note") or "",
            payload.get("annotator_name") or "local",
        )
        return repo.get_annotation(session_id) or {}

    @app.get("/api/sessions/{session_id}/annotation-history")
    def annotation_history(session_id: str) -> dict[str, Any]:
        return {"items": repo.list_annotation_history(session_id)}

    @app.get("/api/tags")
    def tags(keyword: str | None = None, limit: int = 20) -> dict[str, Any]:
        return {"items": repo.list_tags(keyword=keyword, limit=limit)}

    @app.post("/api/maintenance/cleanup")
    async def cleanup(payload: dict[str, Any] | None = None) -> dict[str, int]:
        payload = payload or {}
        deleted = repo.cleanup_old_data(
            int(payload.get("retention_days") or app_config.scan.retention_days),
            bool(payload.get("vacuum_after_cleanup") or app_config.scan.vacuum_after_cleanup),
        )
        return {"deleted_sessions": deleted}

    dist = Path(frontend_dist) if frontend_dist else None
    if dist and dist.exists():
        assets = dist / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{full_path:path}")
        def spa(full_path: str):
            index = dist / "index.html"
            if index.exists():
                return FileResponse(
                    str(index),
                    headers={
                        "Cache-Control": "no-store, no-cache, must-revalidate",
                        "Pragma": "no-cache",
                    },
                )
            raise HTTPException(status_code=404, detail="frontend not built")

    return app


app = create_app()
