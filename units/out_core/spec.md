# Unit Spec: `out_core`

- **Unit**: `out_core` (Zone 1 — Core Unit #6 in DAG)
- **Target Module**: `zhizone/core/out_core.py`
- **Language**: Python 3.12+ (pure stdlib only, zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`)
- **Dependencies**: `in_core` (conceptual schema DAG dependency; runtime requires only stdlib `typing`)
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Goal
Build the deterministic `FactEnvelope` JSON output (`source="zhizone"`, `schema_version="1.0.0"`), map verdicts/presets/`MISSING_RUNNER`/`TIMEOUT` to standard exit codes (`0/1/2/3`, signed `HD-03`, `HD-04`, `HD-05`, `HD-06`), and render a concise 3–5 line human summary.

## Numbered Requirements

- **SPEC-OUT-01 (Exit Code & Status Mapping — `HD-03`, `HD-05`, `HD-06`)**: Given `(payload, preset="guided")`:
  - Validate `payload` is a `dict` and `preset` is `"guided"` or `"strict"` (else `ValueError`).
  - Determine `(exit_code, env_status)` strictly in priority order:
    1. `payload.get("error_kind") in ("TIMEOUT", "MISSING_RUNNER", "PROBE_ERROR", "SYSTEM_ERROR")` or `payload.get("status") in ("TIMEOUT", "MISSING_RUNNER", "PROBE_ERROR", "SYSTEM_ERROR")` -> `{"exit_code": 3, "status": "system_error"}` (always `3` in both `guided` and `strict`).
    2. `payload.get("status") in ("NO_LOCK", "USAGE_ERROR")` -> `{"exit_code": 2, "status": "usage_error"}`.
    3. `payload.get("has_gate_block") is True` or `payload.get("status") in ("BROKEN_LINE", "FAILED_AT_LOCK", "MOCK_CUT")` or `bool(payload.get("broken"))` -> `{"exit_code": 1, "status": "gate_block"}`.
    4. `payload.get("status") == "DARK_MODIFIED"` or `bool(payload.get("dark_modified"))` -> `{"exit_code": 1, "status": "gate_block"}` if `preset == "strict"` else `{"exit_code": 0, "status": "clean"}`.
    5. Otherwise -> `{"exit_code": 0, "status": "clean"}`.
- **SPEC-OUT-02 (Build FactEnvelope)**: Given `(command, payload, preset="guided")`:
  - Validate `command` is a non-empty trimmed `str` (`"lock"`, `"check"`, `"status"`), `payload` is a `dict`, and `preset` in `("guided", "strict")` (else `ValueError`).
  - Compute `{"exit_code", "status"}` via SPEC-OUT-01.
  - Return plain JSON-serializable dict: `{"source": "zhizone", "schema_version": "1.0.0", "command": command, "preset": preset, "status": env_status, "exit_code": exit_code, "data": payload}`.
- **SPEC-OUT-03 (Render Concise Human Summary)**: Given an `envelope` dict produced by SPEC-OUT-02:
  - Validate `envelope` is a `dict` with `"command"`, `"status"`, `"exit_code"`, and `"data"` (`dict`) (else `ValueError`).
  - Render a concise human-readable summary pointing directly to what broke and where to inspect in `lock.json`:
    - Line 1: `[<TAG>] <summary>` (e.g. `[CLEAN] clean`, `[BROKEN_LINE] broken line`, `[DARK_MODIFIED] dark modified`, `[NO_LOCK] no lock`, `[TIMEOUT] timeout`, `[MISSING_RUNNER] missing runner`, `[PROBE_ERROR] probe error`, `[SYSTEM_ERROR] system error`).
    - When `broken` is non-empty:
      - If `broken_chains` dict is present with details for a broken test, show up to 3 lines `  <test_id> <- <spot_id or reason>` (otherwise fallback `  broken: <first up to 3 items>`).
      - If `lock_path` is a non-empty `str`, append `  lock: <lock_path>` (and when first broken item has a `lock_ref`, append ` (<lock_ref>` plus first changed spot's `lock_ref` if any, e.g. `  lock: .zhizone/lock.json (#/chains/t1, #/spots/0)`).
      - Append `  next: zhizone check --run`.
    - When `broken` is empty and `lock_path` is a non-empty `str`: append `  lock: <lock_path>`.
    - When `tag == "NO_LOCK"`: append `  next: zhizone lock`.
    - When `unlinked` is non-empty: include `  unlinked: <count> test(s)`.
    - When `dark_modified` is non-empty: include `  dark_modified: <count> spot(s)` (plus first spot ID when `broken` is empty, e.g. `  dark_modified: 1 spot(s) (app/pay.py::calc#return_2)`).

## Boundaries & Non-Goals
- Zero I/O, never prints to stdout/stderr or reads/writes files (returns pure dicts/strings to `cli`).
- All public functions return plain JSON-serializable dicts/lists/primitives (never Python tuples).
