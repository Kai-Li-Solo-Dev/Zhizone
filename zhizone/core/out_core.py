from typing import Any

_COMMANDS: tuple[str, ...] = ("lock", "check", "status")
_SUMMARY: dict[str, str] = {
    "CLEAN": "clean",
    "BROKEN_LINE": "broken line",
    "DARK_MODIFIED": "dark modified",
    "TIMEOUT": "timeout",
    "MISSING_RUNNER": "missing runner",
    "PROBE_ERROR": "probe error",
    "SYSTEM_ERROR": "system error",
    "NO_LOCK": "no lock",
    "USAGE_ERROR": "usage error",
    "FAILED_AT_LOCK": "failed at lock",
    "MOCK_CUT": "mock cut",
}


def _validate_payload_preset(payload: dict[str, Any], preset: str) -> None:
    if not isinstance(payload, dict):
        raise ValueError("payload must be a dict")
    if preset not in ("guided", "strict"):
        raise ValueError("preset must be 'guided' or 'strict'")


def _is_system_error(payload: dict[str, Any]) -> bool:
    return payload.get("error_kind") in ("TIMEOUT", "MISSING_RUNNER", "PROBE_ERROR", "SYSTEM_ERROR") or payload.get("status") in ("TIMEOUT", "MISSING_RUNNER", "PROBE_ERROR", "SYSTEM_ERROR")


def _is_gate_block(payload: dict[str, Any]) -> bool:
    if payload.get("has_gate_block") is True:
        return True
    if payload.get("status") in ("BROKEN_LINE", "FAILED_AT_LOCK", "MOCK_CUT"):
        return True
    return bool(payload.get("broken"))


def _is_dark_modified(payload: dict[str, Any]) -> bool:
    return payload.get("status") == "DARK_MODIFIED" or bool(payload.get("dark_modified"))


def _validate_command(command: str) -> None:
    if not isinstance(command, str):
        raise ValueError("invalid command")
    if command != command.strip() or command not in _COMMANDS:
        raise ValueError("invalid command")


def _status_tag(envelope: dict[str, object], data: dict[str, object]) -> str:
    raw = data.get("error_kind") or data.get("status")
    if isinstance(raw, str) and raw:
        return raw.upper()
    if data.get("broken"):
        return "BROKEN_LINE"
    if data.get("dark_modified"):
        return "DARK_MODIFIED"
    return str(envelope.get("status", "CLEAN")).upper()


def resolve_exit_code(payload: dict[str, Any], preset: str = "guided") -> dict[str, Any]:
    _validate_payload_preset(payload, preset)
    if _is_system_error(payload):
        return {"exit_code": 3, "status": "system_error"}
    if payload.get("status") in ("NO_LOCK", "USAGE_ERROR"):
        return {"exit_code": 2, "status": "usage_error"}
    if _is_gate_block(payload):
        return {"exit_code": 1, "status": "gate_block"}
    if _is_dark_modified(payload):
        if preset == "strict":
            return {"exit_code": 1, "status": "gate_block"}
        return {"exit_code": 0, "status": "clean"}
    return {"exit_code": 0, "status": "clean"}


def build_envelope(command: str, payload: dict[str, Any], preset: str = "guided") -> dict[str, Any]:
    _validate_command(command)
    resolved = resolve_exit_code(payload, preset)
    return {
        "source": "zhizone",
        "schema_version": "1.0.0",
        "command": command,
        "preset": preset,
        "status": resolved["status"],
        "exit_code": resolved["exit_code"],
        "data": payload,
    }


def _format_broken_item(test_id: str, detail: Any) -> str:
    if not isinstance(detail, dict):
        return f"  {test_id}"
    spots = detail.get("spots")
    if isinstance(spots, list) and spots and isinstance(spots[0], dict) and spots[0].get("spot_id"):
        return f"  {test_id} <- {spots[0]['spot_id']}"
    return f"  {test_id} <- {detail.get('reason', 'BROKEN')}"


def _broken_lines(data: dict[str, Any], broken: list[Any]) -> list[str]:
    if not broken:
        return []
    bc = data.get("broken_chains")
    if isinstance(bc, dict) and any(tid in bc for tid in broken[:3]):
        return [_format_broken_item(str(tid), bc.get(tid)) for tid in broken[:3]]
    return [f"  broken: {', '.join(map(str, broken[:3]))}"]


def _first_broken_refs(data: dict[str, Any], broken: list[Any]) -> list[str]:
    if not broken:
        return []
    bc = data.get("broken_chains")
    detail = bc.get(broken[0]) if isinstance(bc, dict) else None
    if not isinstance(detail, dict):
        return []
    refs = [detail["lock_ref"]] if detail.get("lock_ref") else []
    try:
        refs.extend(filter(None, [detail["spots"][0]["lock_ref"]]))
    except (KeyError, IndexError, TypeError):
        pass
    return refs


def _lock_line(data: dict[str, Any], broken: list[Any]) -> list[str]:
    lp = data.get("lock_path")
    if not isinstance(lp, str) or not lp:
        return []
    refs = _first_broken_refs(data, broken)
    if refs:
        return [f"  lock: {lp} ({', '.join(refs)})"]
    return [f"  lock: {lp}"]


def _tail_lines(tag: str, data: dict[str, Any], has_broken: bool) -> list[str]:
    out: list[str] = []
    if has_broken:
        out.append("  next: zhizone check --run")
    elif tag == "NO_LOCK":
        out.append("  next: zhizone lock")
    if unlinked := data.get("unlinked"):
        out.append(f"  unlinked: {len(unlinked)} test(s)")
    if dm := data.get("dark_modified"):
        out.append(f"  dark_modified: {len(dm)} spot(s)" if has_broken else f"  dark_modified: {len(dm)} spot(s) ({dm[0]})")
    return out


def render_human_summary(envelope: dict[str, Any]) -> str:
    if not isinstance(envelope, dict) or not {"command", "status", "exit_code", "data"} <= envelope.keys() or not isinstance(envelope.get("data"), dict):
        raise ValueError("invalid envelope")
    data = envelope["data"]
    tag = _status_tag(envelope, data)
    summary = _SUMMARY.get(tag, tag.lower().replace("_", " "))
    broken = data.get("broken") or []
    lines = [f"[{tag}] {summary}"] + _broken_lines(data, broken) + _lock_line(data, broken) + _tail_lines(tag, data, bool(broken))
    return "\n".join(lines)
