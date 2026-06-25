from __future__ import annotations

import json
import ast
from typing import Any

DEFAULT_ERROR_MARKERS = [
    "Traceback",
    "Error:",
    "Exception",
    "command not found",
    "Permission denied",
    "permission denied",
]


def _summary(value: Any, limit: int = 500) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "..."


def _maybe_parse_text(value: str) -> Any:
    text = value.strip()
    if not text or text[0] not in "[{":
        return value
    try:
        return json.loads(text)
    except Exception:
        try:
            return ast.literal_eval(text)
        except Exception:
            return value


def _message_content(message: Any) -> str:
    if isinstance(message, dict):
        content = message.get("content") or message.get("text") or message.get("message")
        return _summary(content, limit=1600)
    return _summary(message, limit=1600)


def _extract_role_text(value: Any, role: str) -> str:
    if isinstance(value, str):
        value = _maybe_parse_text(value)
    if isinstance(value, list):
        for message in reversed(value):
            if isinstance(message, dict) and str(message.get("role") or "").lower() == role:
                text = _message_content(message).strip()
                if text:
                    return text
    if isinstance(value, dict):
        if str(value.get("role") or "").lower() == role:
            return _message_content(value).strip()
        for key in ("messages", "conversation", "input", "prompt"):
            if key in value:
                text = _extract_role_text(value[key], role)
                if text:
                    return text
    return ""


def _clean_business_text(value: Any, *, preferred_role: str | None = None, limit: int = 1200) -> str:
    if value is None:
        return ""
    if preferred_role:
        role_text = _extract_role_text(value, preferred_role)
        if role_text:
            return _summary(role_text, limit=limit)
    if isinstance(value, str):
        value = _maybe_parse_text(value)
    if isinstance(value, dict):
        for key in ("content", "text", "message", "output", "result", "answer"):
            if value.get(key):
                return _summary(value[key], limit=limit)
    if isinstance(value, list):
        for role in ("user", "assistant"):
            role_text = _extract_role_text(value, role)
            if role_text:
                return _summary(role_text, limit=limit)
    return _summary(value, limit=limit)


def _trace_io_role_text(trace_io_items: list[dict[str, Any]], field: str, role: str) -> str:
    for item in trace_io_items:
        text = _extract_role_text(item.get(field), role)
        if text:
            return text
    return ""


def _looks_like_truncated_messages(text: str) -> bool:
    lowered = text.lower()
    return text.startswith(("[{'role':", '[{"role":')) and "role': 'user" not in lowered and '"role": "user' not in lowered


def _usage(payload: dict[str, Any]) -> tuple[int, int, int]:
    usage = payload.get("usage") or payload.get("usageDetails") or payload.get("usage_metadata") or {}
    prompt = usage.get("input") or usage.get("promptTokens") or usage.get("prompt_tokens") or 0
    completion = usage.get("output") or usage.get("completionTokens") or usage.get("completion_tokens") or 0
    total = usage.get("total") or usage.get("totalTokens") or usage.get("total_tokens") or (prompt + completion)
    return int(prompt or 0), int(completion or 0), int(total or 0)


def _status_and_error(text: str) -> tuple[str, str | None]:
    for marker in DEFAULT_ERROR_MARKERS:
        if marker in text:
            return "error", text[:1000]
    return "success", None


def _category(tool_name: str, input_text: str) -> str:
    if tool_name == "__text__":
        return "output"
    lowered = f"{tool_name} {input_text}".lower()
    if "dpaas-query" in lowered or "query" in lowered:
        return "execute"
    if any(name in lowered for name in ("read", "list", "search", "grep")):
        return "explore"
    return "execute"


def _duration_ms(payload: dict[str, Any]) -> int | None:
    for key in ("duration_ms", "durationMs"):
        if payload.get(key) is not None:
            return int(payload[key])
    latency = payload.get("latency")
    if latency is not None:
        return int(float(latency) * 1000)
    return None


def parse_raw_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for record in records:
        payload = record.get("payload") or {}
        raw_id = record.get("raw_id")
        observation_type = str(payload.get("type") or payload.get("observationType") or "").upper()
        tool_name = payload.get("name") or payload.get("tool") or payload.get("toolName")
        input_value = payload.get("input") or payload.get("prompt")
        output_value = payload.get("output") or payload.get("completion") or payload.get("response")

        if not tool_name:
            tool_name = "__text__"
        if observation_type == "TOOL" and payload.get("name"):
            tool_name = payload["name"]

        input_summary = _summary(input_value)
        output_summary = _summary(output_value)
        status, error_message = _status_and_error(output_summary)
        prompt_tokens, completion_tokens, total_tokens = _usage(payload)
        category = _category(tool_name, input_summary)

        steps.append(
            {
                "step_index": len(steps) + 1,
                "external_observation_id": payload.get("id"),
                "tool_call_id": payload.get("toolCallId") or payload.get("tool_call_id"),
                "tool_name": tool_name,
                "description": payload.get("name") or output_summary[:120],
                "input_summary": input_summary,
                "output_summary": output_summary,
                "status": status,
                "category": category,
                "error_message": error_message,
                "duration_ms": _duration_ms(payload),
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "raw_input_id": raw_id if input_value is not None else None,
                "raw_output_id": raw_id if output_value is not None else None,
            }
        )
    return steps


def _pick(payload: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in payload and payload.get(key) is not None:
            return payload.get(key)
    return None


def _looks_error(value: Any) -> str | None:
    text = _summary(value, limit=1200)
    status, error = _status_and_error(text)
    return error if status == "error" else None


def normalize_trace_io(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for record in records:
        payload = record.get("payload") or {}
        input_value = _pick(payload, "input", "prompt", "request")
        output_value = _pick(payload, "output", "completion", "response", "result")
        metadata = _pick(payload, "metadata", "meta", "tags")
        usage = _pick(payload, "usage", "usageDetails", "usage_metadata")
        error_message = _pick(payload, "error", "errorMessage", "statusMessage") or _looks_error(output_value)
        status = str(_pick(payload, "status", "level") or "").lower()
        if not status or status in {"default", "debug"}:
            status = "error" if error_message else "success"

        item = {
            "trace_id": _pick(payload, "traceId", "trace_id", "traceID"),
            "observation_id": _pick(payload, "id", "observationId", "observation_id"),
            "name": _pick(payload, "name", "tool", "toolName") or "未命名节点",
            "type": str(_pick(payload, "type", "observationType") or record.get("raw_type") or "unknown"),
            "status": status,
            "start_time": _pick(payload, "startTime", "start_time", "timestamp", "createdAt"),
            "end_time": _pick(payload, "endTime", "end_time", "updatedAt"),
            "input_json": input_value,
            "output_json": output_value,
            "metadata_json": metadata,
            "usage_json": usage,
            "error_message": _summary(error_message, limit=1200) if error_message else None,
            "raw_id": record.get("raw_id"),
        }
        if item["input_json"] is not None or item["output_json"] is not None or item["error_message"]:
            items.append(item)
    return items


def build_session_analysis_input(session_detail: dict[str, Any], trace_io_items: list[dict[str, Any]]) -> dict[str, Any]:
    steps = session_detail.get("steps") or []
    failures = []
    for step in steps:
        if step.get("status") == "error" or step.get("error_message"):
            failures.append(
                {
                    "type": "error_step",
                    "step_index": step.get("step_index"),
                    "tool_name": step.get("tool_name"),
                    "error_message": step.get("error_message") or step.get("output_summary"),
                }
            )
    for item in trace_io_items:
        if item.get("error_message"):
            failures.append(
                {
                    "type": "trace_io_error",
                    "trace_id": item.get("trace_id"),
                    "observation_id": item.get("observation_id"),
                    "name": item.get("name"),
                    "error_message": item.get("error_message"),
                }
            )

    user_goal = _clean_business_text(session_detail.get("user_query"), preferred_role="user", limit=1200)
    if not user_goal or _looks_like_truncated_messages(user_goal):
        user_goal = _summary(_trace_io_role_text(trace_io_items, "input_json", "user"), limit=1200) or user_goal
    final_output = _clean_business_text(session_detail.get("final_output"), preferred_role="assistant", limit=1200)
    if not final_output:
        final_output = _summary(_trace_io_role_text(trace_io_items, "output_json", "assistant"), limit=1200)

    return {
        "session_meta": {
            "session_id": session_detail.get("id"),
            "langfuse_session_id": session_detail.get("langfuse_session_id"),
            "project_name": session_detail.get("project_name"),
            "user_goal": user_goal,
            "original_request": user_goal,
            "final_output": final_output,
            "status": session_detail.get("status"),
            "parser_version": session_detail.get("parser_version"),
            "time_range": {
                "started_at": session_detail.get("session_started_at"),
                "imported_at": session_detail.get("imported_at"),
                "updated_at": session_detail.get("updated_at"),
            },
            "total_steps": session_detail.get("total_steps"),
            "error_steps": session_detail.get("error_steps"),
            "total_tokens": session_detail.get("total_tokens"),
        },
        "trace_io_list": [
            {
                "raw_id": item.get("raw_id"),
                "trace_id": item.get("trace_id"),
                "observation_id": item.get("observation_id"),
                "name": item.get("name"),
                "type": item.get("type"),
                "status": item.get("status"),
                "input_summary": _summary(item.get("input_json"), limit=800),
                "output_summary": _summary(item.get("output_json"), limit=1000),
                "error_message": item.get("error_message"),
                "usage": item.get("usage_json"),
            }
            for item in trace_io_items
        ],
        "execution_steps": [
            {
                "step_index": step.get("step_index"),
                "tool_name": step.get("tool_name"),
                "category": step.get("category"),
                "status": step.get("status"),
                "duration_ms": step.get("duration_ms"),
                "total_tokens": step.get("total_tokens"),
                "input_summary": step.get("input_summary"),
                "output_summary": step.get("output_summary"),
                "error_message": step.get("error_message"),
            }
            for step in steps
        ],
        "failure_patterns": failures,
        "evidence_refs": [
            {
                "raw_id": item.get("raw_id"),
                "trace_id": item.get("trace_id"),
                "observation_id": item.get("observation_id"),
            }
            for item in trace_io_items
        ],
    }


def generate_template_analysis_report(analysis_input: dict[str, Any]) -> str:
    meta = analysis_input["session_meta"]
    steps = analysis_input["execution_steps"]
    failures = analysis_input["failure_patterns"]
    trace_items = analysis_input["trace_io_list"]
    first_steps = steps[:12]

    status_icon = {"success": "✅", "completed": "✅", "error": "⚠️", "failed": "⚠️"}.get(str(meta.get("status") or "").lower(), "•")
    lines = [
        f"# {meta.get('langfuse_session_id') or meta.get('session_id')} Session Trace 分析报告",
        "",
        f"> 分析方式：本地模板分析（{analysis_input.get('analysis_version') or 'template-v1'}）",
        f"> 数据来源：Trace_viewer SQLite / Langfuse observations",
        "",
        "## Session 背景",
        "",
        f"- **项目**：{meta.get('project_name') or '未知'}",
        f"- **用户目标**：{meta.get('user_goal') or '未识别'}",
        f"- **原始请求**：`{_summary(meta.get('original_request'), limit=300) or '未识别'}`",
        f"- **执行状态**：{meta.get('status') or '未知'}",
        f"- **步骤数量**：{meta.get('total_steps') or 0}，错误步骤：{meta.get('error_steps') or 0}",
        f"- **Token 总量**：{meta.get('total_tokens') or 0}",
        "",
        "## 文件结构与 Segment 划分",
        "",
        "| Segment | Trace / Observation 数 | Assistant Steps | 说明 |",
        "|---|---:|---:|---|",
        f"| Segment 1 | {len(trace_items)} | {len(steps)} | Langfuse Session 导入后的统一视图 |",
        "",
        "当前本地版按 Langfuse session 聚合展示，暂未接入 compact 文件。若后续导入 Claude Code 原始会话文件，可在这里按 segment / compact 继续展开。",
        "",
        "## 逐步执行分析",
        "",
        "### Segment 1",
        "",
    ]
    for step in first_steps:
        step_status = str(step.get("status") or "unknown").lower()
        icon = "✅" if step_status in {"success", "completed"} else "⚠️" if step_status in {"error", "failed"} else "•"
        lines.extend(
            [
                f"#### {icon} Step {step.get('step_index')} — {step.get('tool_name') or '未知步骤'}",
                "",
                f"**工具/节点类型：** `{step.get('tool_name') or '未知'}` / {step.get('category') or '未知'}",
                "",
                f"**状态：** {step.get('status') or '未知'}；耗时：{step.get('duration_ms') or '-'} ms；Token：{step.get('total_tokens') or 0}",
                "",
                f"- **输入摘要**：{_summary(step.get('input_summary'), limit=260) or '无'}",
                f"- **输出摘要**：{_summary(step.get('output_summary'), limit=320) or '无'}",
            ]
        )
        if step.get("error_message"):
            lines.append(f"- **错误信息**：{_summary(step.get('error_message'), limit=320)}")
        lines.append("")

    lines.extend(["## 输入输出概览", ""])
    for item in trace_items[:12]:
        lines.extend(
            [
                f"- **{item.get('name')}**（{item.get('type')} / {item.get('status')}）：",
                f"  - 输入：{_summary(item.get('input_summary'), limit=220) or '无'}",
                f"  - 输出：{_summary(item.get('output_summary'), limit=260) or '无'}",
            ]
        )
        if item.get("error_message"):
            lines.append(f"  - 错误：{_summary(item.get('error_message'), limit=260)}")

    lines.extend(["", "## 反复出现的失败模式汇总", ""])
    if failures:
        for failure in failures[:10]:
            label = failure.get("tool_name") or failure.get("name") or failure.get("type")
            lines.append(f"- **{label}**：{_summary(failure.get('error_message'), limit=360)}")
    else:
        lines.append("- 未识别到明显失败模式。")

    lines.extend(
        [
            "",
            "## Compact 机制问题分析",
            "",
            "- 当前数据来自 Langfuse API，不包含 Claude Code compact 文件边界。",
            "- 若单个 session 的 observation 数量异常大，应优先检查是否存在循环调用、长上下文堆叠或重复检索。",
            "",
            "## 关键观察与问题分析",
            "",
        ]
    )
    if failures:
        for index, failure in enumerate(failures[:5], start=1):
            name = failure.get("tool_name") or failure.get("name") or failure.get("type") or "未知节点"
            lines.extend(
                [
                    f"### 问题 {index}：{name}",
                    "",
                    "| 项目 | 内容 |",
                    "|---|---|",
                    f"| **现象** | {_summary(failure.get('error_message'), limit=220)} |",
                    "| **可能原因** | 参数、权限、泳道/环境、接口返回结构或上游数据缺失需要进一步确认 |",
                    "| **影响** | 可能导致最终输出依赖推断而非完整真实数据 |",
                    "| **建议** | 回看对应输入输出 JSON，确认失败节点是否被用户可见结果明确披露 |",
                    "",
                ]
            )
    else:
        lines.append("- 未发现明确错误节点，可重点检查最终输出是否完整使用了关键输入数据。")

    lines.extend(
        [
            "",
            "## 改进需求提炼",
            "",
            "| # | 现象 | 需求方向 |",
            "|---|---|---|",
        ]
    )
    if failures:
        for index, failure in enumerate(failures[:5], start=1):
            name = failure.get("tool_name") or failure.get("name") or failure.get("type") or "失败节点"
            lines.append(
                f"| {index} | {name} 出现失败：{_summary(failure.get('error_message'), limit=120)} | 增强错误处理、重试策略和用户可见披露 |"
            )
    else:
        lines.append("| 1 | 暂未识别失败模式 | 后续接入 LLM 分析后补充业务语义层面的风险识别 |")

    lines.extend(
        [
            "",
            "- 对失败步骤优先检查参数、权限、泳道/环境和接口返回结构。",
            "- 若最终输出依赖失败步骤的推断，应在用户可见结果中明确说明数据来源不足。",
            "- 对高频失败工具调用沉淀为规则，后续自动识别并聚合。",
        ]
    )
    return "\n".join(lines)
