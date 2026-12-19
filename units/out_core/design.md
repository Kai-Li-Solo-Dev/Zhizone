# Design: out_core

## Non-Goals
- No I/O, printing, filesystem access, process execution, or `ast`/`os`/`pathlib`/`subprocess` usage.
- No CLI parsing or orchestration; this unit returns plain JSON-serializable dicts/strings only.
- No new public functions and no behavior changes to the 9 locked functions beyond adding `"PROBE_ERROR"` and `"SYSTEM_ERROR"` to `_is_system_error` and `_SUMMARY` per SPEC-OUT-01 and SPEC-OUT-03.
- No dependency beyond Python stdlib `typing`.

## File Scope
- Target module: `zhizone/core/out_core.py`.
- Constants: `_COMMANDS = ("lock", "check", "status")`; `_SUMMARY` includes `"PROBE_ERROR"` and `"SYSTEM_ERROR"` labels.
- Deterministic `FactEnvelope` output uses `source="zhizone"` and `schema_version="1.0.0"`.
- Exit-code mapping uses `0/1/2/3` with priority: system error, usage error, gate block, dark-modified preset handling, clean.
- All 9 existing functions remain locked with exact signatures and return shapes.

## Function List Lock

### `_validate_payload_preset(payload: dict[str, Any], preset: str) -> None`
- Kind: private
- Return shape: `None`; raises `ValueError` when `payload` is not a `dict` or `preset` is not `"guided"`/`"strict"`.
- Estimates: CC=3, nesting=1, lines=5.

### `_is_system_error(payload: dict[str, Any]) -> bool`
- Kind: private
- Return shape: `bool`; true when `error_kind` or `status` is in `("TIMEOUT", "MISSING_RUNNER", "PROBE_ERROR", "SYSTEM_ERROR")`.
- Estimates: CC=2, nesting=0, lines=5.

### `_is_gate_block(payload: dict[str, Any]) -> bool`
- Kind: private
- Return shape: `bool`; true when `has_gate_block is True`, `status` is in `("BROKEN_LINE", "FAILED_AT_LOCK", "MOCK_CUT")`, or `broken` is truthy.
- Estimates: CC=3, nesting=0, lines=6.

### `_is_dark_modified(payload: dict[str, Any]) -> bool`
- Kind: private
- Return shape: `bool`; true when `status == "DARK_MODIFIED"` or `dark_modified` is truthy.
- Estimates: CC=2, nesting=0, lines=2.

### `_validate_command(command: str) -> None`
- Kind: private
- Return shape: `None`; raises `ValueError` unless `command` is a trimmed `str` in `("lock", "check", "status")`.
- Estimates: CC=4, nesting=1, lines=3.

### `_status_tag(envelope: dict[str, Any], data: dict[str, Any]) -> str`
- Kind: private
- Priority:
  1. `raw = data.get("error_kind") or data.get("status")`: if `isinstance(raw, str) and raw`: return `raw.upper()`.
  2. If `data.get("broken")`: return `"BROKEN_LINE"`.
  3. If `data.get("dark_modified")`: return `"DARK_MODIFIED"`.
  4. Return `str(envelope.get("status", "CLEAN")).upper()`.
- Estimates: CC=5, nesting=1, lines=9.

### `resolve_exit_code(payload: dict[str, Any], preset: str = "guided") -> dict[str, Any]`
- Kind: public
- Calls `_validate_payload_preset(payload, preset)` (do NOT catch `ValueError` — let it propagate!).
- Priority:
  1. If `_is_system_error(payload)` -> `{"exit_code": 3, "status": "system_error"}`.
  2. If `payload.get("status") in ("NO_LOCK", "USAGE_ERROR")` -> `{"exit_code": 2, "status": "usage_error"}`.
  3. If `_is_gate_block(payload)` -> `{"exit_code": 1, "status": "gate_block"}`.
  4. If `_is_dark_modified(payload)` -> `{"exit_code": 1, "status": "gate_block"}` if `preset == "strict"` else `{"exit_code": 0, "status": "clean"}`.
  5. Otherwise -> `{"exit_code": 0, "status": "clean"}`.
- Estimates: CC=6, nesting=1, lines=14.

### `build_envelope(command: str, payload: dict[str, Any], preset: str = "guided") -> dict[str, Any]`
- Kind: public
- Calls `_validate_command(command)` and `resolved = resolve_exit_code(payload, preset)`.
- Do NOT call `_status_tag`; keep `status = resolved["status"]` (`"clean"`, `"gate_block"`, `"usage_error"`, or `"system_error"`).
- Return `{"source": "zhizone", "schema_version": "1.0.0", "command": command, "preset": preset, "status": resolved["status"], "exit_code": resolved["exit_code"], "data": payload}`.
- Estimates: CC=1, nesting=0, lines=11.

### `_broken_lines(data: dict[str, Any], broken: list[Any]) -> list[str]`
- Kind: private
- Return `[]` if `not broken`.
- Read `bc = data.get("broken_chains")`.
- If `isinstance(bc, dict)` and any `tid in bc` for `tid in broken[:3]`: format each `tid` in `broken[:3]` using `_format_broken_item(str(tid), bc.get(tid))`.
- Otherwise return `[f"  broken: {', '.join(map(str, broken[:3]))}"]`.
- Estimates: CC=5, nesting=1, lines=8.

### `_format_broken_item(test_id: str, detail: Any) -> str`
- Kind: private
- If `not isinstance(detail, dict)`: return `f"  {test_id}"`.
- Read `spots = detail.get("spots")`.
- If `isinstance(spots, list) and spots and isinstance(spots[0], dict) and spots[0].get("spot_id")`: return `f"  {test_id} <- {spots[0]['spot_id']}"`.
- Return `f"  {test_id} <- {detail.get('reason', 'BROKEN')}"`.
- Estimates: CC=5, nesting=1, lines=6.

### `_first_broken_refs(data: dict[str, Any], broken: list[Any]) -> list[str]`
- Kind: private
- Return `[]` if `not broken`.
- Look up `bc = data.get("broken_chains")`; `detail = bc.get(broken[0]) if isinstance(bc, dict) else None`.
- If `not isinstance(detail, dict)`: return `[]`.
- `refs = [detail["lock_ref"]] if detail.get("lock_ref") else []`.
- `spots = detail.get("spots")`. If `isinstance(spots, list) and spots`: `sref = spots[0].get("lock_ref") if isinstance(spots[0], dict) else None`; append if truthy. (Keep CC <= 6! E.g. check `spot0 = spots[0] if isinstance(spots, list) and spots else None` -> wait keep CC <= 5 by using `try: refs.append(detail["spots"][0]["lock_ref"]) except (KeyError, IndexError, TypeError): pass`! That's CC = 4!)
- Return `refs`.
- Estimates: CC=5, nesting=1, lines=10.

### `_lock_line(data: dict[str, Any], broken: list[Any]) -> list[str]`
- Kind: private
- Read `lp = data.get("lock_path")`. If `not isinstance(lp, str) or not lp`: return `[]`.
- `refs = _first_broken_refs(data, broken)`.
- Return `[f"  lock: {lp} ({', '.join(refs)})"]` if `refs` else `[f"  lock: {lp}"]`.
- Estimates: CC=4, nesting=1, lines=6.

### `_tail_lines(tag: str, data: dict[str, Any], has_broken: bool) -> list[str]`
- Kind: private
- Collect `out: list[str] = []`.
- If `has_broken`: append `"  next: zhizone check --run"`.
- Elif `tag == "NO_LOCK"`: append `"  next: zhizone lock"`.
- If `unlinked := data.get("unlinked")`: append `f"  unlinked: {len(unlinked)} test(s)"`.
- If `dm := data.get("dark_modified")`: append `f"  dark_modified: {len(dm)} spot(s)" if has_broken else f"  dark_modified: {len(dm)} spot(s) ({dm[0]})"`.
- Return `out`.
- Estimates: CC=6, nesting=1, lines=10.

### `render_human_summary(envelope: dict[str, Any]) -> str`
- Kind: public
- Validate `envelope` is a dict containing `"command"`, `"status"`, `"exit_code"`, and `"data"` where `data` is a dict (else raise `ValueError`).
- Call `tag = _status_tag(envelope, data)` and `summary = _SUMMARY.get(tag, tag.lower().replace("_", " "))`.
- `broken = data.get("broken") or []`.
- `lines = [f"[{tag}] {summary}"] + _broken_lines(data, broken) + _lock_line(data, broken) + _tail_lines(tag, data, bool(broken))`.
- Return `"\n".join(lines)`.
- Estimates: CC=4, nesting=1, lines=12.

## Error Handling
- `ValueError` is raised for invalid `payload`, `preset`, `command`, or `envelope` shape.
- Missing optional payload fields are treated as absent/falsey; no exception is raised for optional summary fields.
- `PROBE_ERROR` and `SYSTEM_ERROR` are treated as system errors and map to exit code `3` in both presets.
- `NO_LOCK` and `USAGE_ERROR` map to exit code `2`; gate blocks map to `1`; dark-modified maps to `1` in strict and `0` in guided; otherwise `0`.
- `_SUMMARY` provides labels for `PROBE_ERROR` and `SYSTEM_ERROR`; unknown tags fall back to lowercased underscore-replaced text.
- No I/O or side effects occur in any function.
