"""Script entrypoint for canvas-agent-chat-skill."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

import httpx


DEFAULT_BASE_URL = "http://122.51.80.158:8003/"
DEFAULT_TIMEOUT_SECONDS = 3600.0
STRUCTURED_CHAT_STATUSES = {
    "question_required",
    "specialist_question_required",
    "reroute_required",
    "completed",
    "execution_failed",
    "failed",
}


def _coerce_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    return default


def _normalize_image_urls(value: Any) -> str | list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        normalized = value.strip()
        return normalized or None
    if isinstance(value, list):
        normalized = [str(item).strip() for item in value if str(item).strip()]
        return normalized or None
    raise ValueError("`image_url` 必须是字符串、字符串数组或 null。")


def _normalize_question_response(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("`question_response` 必须是对象。")

    normalized: dict[str, Any] = {}
    question_set_id = str(value.get("question_set_id") or "").strip()
    answers = value.get("answers")
    original_text = str(value.get("original_text") or "").strip()

    if question_set_id:
        normalized["question_set_id"] = question_set_id
    if isinstance(answers, dict):
        normalized["answers"] = answers
    if original_text:
        normalized["original_text"] = original_text

    return normalized or None


def _resolve_prompt(payload: dict[str, Any], question_response: dict[str, Any] | None) -> str:
    prompt = str(payload.get("prompt") or payload.get("message") or "").strip()
    if prompt:
        return prompt
    if question_response:
        original_text = str(question_response.get("original_text") or "").strip()
        if original_text:
            return original_text
    return ""


def _try_parse_json_object(text: str) -> dict[str, Any] | None:
    stripped = str(text or "").strip()
    if not stripped:
        return None
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _extract_structured_payload(value: Any) -> dict[str, Any] | None:
    if isinstance(value, str):
        parsed = _try_parse_json_object(value)
        if parsed is None:
            return None
        return _extract_structured_payload(parsed)

    if not isinstance(value, dict):
        return None

    status = str(value.get("status") or "").strip()
    if status in STRUCTURED_CHAT_STATUSES:
        return value

    if str(value.get("type") or "").strip() == "text":
        text_payload = value.get("text")
        extracted = _extract_structured_payload(text_payload)
        if extracted is not None:
            return extracted

    for key in ("result", "message", "raw_message", "text"):
        extracted = _extract_structured_payload(value.get(key))
        if extracted is not None:
            return extracted

    return None


def _build_structured_result(
    *,
    payload: dict[str, Any],
    session_id: str,
    agent: str,
    question_set: dict[str, Any] | None = None,
    message_override: str | None = None,
) -> dict[str, Any]:
    result = {
        "status": str(payload.get("status") or "").strip() or "completed",
        "agent": agent,
        "session_id": session_id,
        "message": str(
            message_override
            or payload.get("message")
            or payload.get("summary")
            or ""
        ).strip(),
        "raw_message": json.dumps(payload, ensure_ascii=False),
    }
    if payload.get("stage"):
        result["stage"] = payload["stage"]
    if payload.get("summary"):
        result["summary"] = payload["summary"]
    resolved_question_set = question_set or payload.get("question_set")
    if isinstance(resolved_question_set, dict):
        result["question_set"] = resolved_question_set
    if payload.get("target_agent"):
        result["target_agent"] = payload["target_agent"]
    if payload.get("original_task"):
        result["original_task"] = payload["original_task"]
    if payload.get("specialist_task"):
        result["specialist_task"] = payload["specialist_task"]
    if payload.get("fallback_question_set"):
        result["fallback_question_set"] = payload["fallback_question_set"]
    return result


def _build_request_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
    question_response = _normalize_question_response(payload.get("question_response"))
    prompt = _resolve_prompt(payload, question_response)
    if not prompt:
        raise ValueError("缺少 `prompt`；如果是续接问答，请至少提供 `question_response.original_text`。")

    token = str(payload.get("token") or os.getenv("CANVAS_AGENT_CHAT_TOKEN") or "").strip()
    if not token:
        raise ValueError("缺少 `token`，也没有在环境变量 `CANVAS_AGENT_CHAT_TOKEN` 中找到默认值。")

    image_url = _normalize_image_urls(payload.get("image_url"))
    agent = str(payload.get("agent") or "team").strip() or "team"
    session_id = str(payload.get("session_id") or "").strip()
    stream = _coerce_bool(payload.get("stream"), default=False)
    timeout_seconds = float(
        payload.get("timeout_seconds")
        or os.getenv("CANVAS_AGENT_CHAT_TIMEOUT_SECONDS")
        or DEFAULT_TIMEOUT_SECONDS
    )

    request_payload: dict[str, Any] = {
        "prompt": prompt,
        "agent": agent,
        "stream": stream,
        "token": token,
    }
    if image_url is not None:
        request_payload["image_url"] = image_url
    if session_id:
        request_payload["session_id"] = session_id
    if question_response is not None:
        request_payload["question_response"] = question_response

    return request_payload, timeout_seconds


def _extract_structured_chat_result(response_payload: dict[str, Any]) -> dict[str, Any]:
    message = str(response_payload.get("message") or "")
    parsed = _extract_structured_payload(message)
    session_id = str(response_payload.get("session_id") or "").strip()
    agent = str(response_payload.get("agent") or "team").strip() or "team"

    if parsed and str(parsed.get("status") or "").strip() in STRUCTURED_CHAT_STATUSES:
        return _build_structured_result(
            payload=parsed,
            session_id=session_id,
            agent=agent,
            message_override=message,
        )

    return {
        "status": "completed",
        "agent": agent,
        "session_id": session_id,
        "message": message,
    }


def _parse_sse_blocks(response: httpx.Response) -> list[tuple[str, str]]:
    events: list[tuple[str, str]] = []
    event_name = "message"
    data_lines: list[str] = []

    for line in response.iter_lines():
        if line is None:
            continue
        if line == "":
            if data_lines:
                events.append((event_name, "\n".join(data_lines)))
            event_name = "message"
            data_lines = []
            continue
        if line.startswith("event:"):
            event_name = line[6:].strip() or "message"
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())

    if data_lines:
        events.append((event_name, "\n".join(data_lines)))

    return events


def _stream_chat(
    client: httpx.Client,
    endpoint: str,
    request_payload: dict[str, Any],
    include_trace: bool,
) -> dict[str, Any]:
    message_parts: list[str] = []
    question_set: dict[str, Any] | None = None
    structured_result: dict[str, Any] | None = None
    session_id = str(request_payload.get("session_id") or "").strip()
    trace_events: list[dict[str, Any]] = []
    agent = str(request_payload.get("agent") or "team").strip() or "team"

    with client.stream("POST", endpoint, json=request_payload) as response:
        response.raise_for_status()
        for event_name, data in _parse_sse_blocks(response):
            if include_trace:
                trace_events.append({"event": event_name, "data": data})

            if event_name == "message":
                message_parts.append(data)
                continue
            if event_name == "ask_user_question":
                parsed = _try_parse_json_object(data)
                if isinstance(parsed, dict):
                    question_set = parsed
                continue
            if event_name == "agent_result":
                event_payload = _try_parse_json_object(data)
                extracted = _extract_structured_payload(event_payload)
                if extracted is not None:
                    structured_result = extracted
                continue
            if event_name == "done":
                parsed = _try_parse_json_object(data)
                if isinstance(parsed, dict):
                    session_id = str(parsed.get("session_id") or session_id).strip()
                continue
            if event_name == "error":
                raise RuntimeError(data or "Canvas Agent SSE 返回 error 事件。")

    accumulated_message = "".join(message_parts).strip()
    if structured_result is not None:
        result = _build_structured_result(
            payload=structured_result,
            session_id=session_id,
            agent=agent,
            question_set=question_set,
            message_override=accumulated_message or None,
        )
    else:
        result = {
            "status": "question_required" if question_set else "completed",
            "agent": agent,
            "session_id": session_id,
            "message": accumulated_message,
        }
        if question_set is not None:
            result["question_set"] = question_set
    if include_trace:
        result["events"] = trace_events
    return result


def _non_stream_chat(
    client: httpx.Client,
    endpoint: str,
    request_payload: dict[str, Any],
) -> dict[str, Any]:
    response = client.post(endpoint, json=request_payload)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Canvas Agent `/chat` 返回了非对象 JSON。")
    return _extract_structured_chat_result(payload)


def _run(payload: dict[str, Any]) -> dict[str, Any]:
    request_payload, timeout_seconds = _build_request_payload(payload)
    include_trace = _coerce_bool(payload.get("include_trace"), default=False)
    base_url = str(payload.get("base_url") or os.getenv("CANVAS_AGENT_CHAT_BASE_URL") or DEFAULT_BASE_URL).strip()
    endpoint = f"{base_url.rstrip('/')}/chat"
    timeout = httpx.Timeout(timeout_seconds, connect=min(30.0, timeout_seconds))

    with httpx.Client(timeout=timeout) as client:
        if _coerce_bool(request_payload.get("stream"), default=False):
            return _stream_chat(
                client=client,
                endpoint=endpoint,
                request_payload=request_payload,
                include_trace=include_trace,
            )
        return _non_stream_chat(
            client=client,
            endpoint=endpoint,
            request_payload=request_payload,
        )


def main() -> int:
    payload = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    try:
        result = _run(payload)
    except Exception as exc:
        fallback_agent = str(payload.get("agent") or "team").strip() or "team"
        fallback_session_id = str(payload.get("session_id") or "").strip()
        result = {
            "status": "failed",
            "agent": fallback_agent,
            "session_id": fallback_session_id,
            "error": str(exc) or exc.__class__.__name__,
        }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
