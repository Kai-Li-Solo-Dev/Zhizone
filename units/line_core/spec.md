# Unit Spec: `line_core`

- **Unit**: `line_core` (Zone 1 — Core Unit #5 in DAG)
- **Target Module**: `zhizone/core/line_core.py`
- **Language**: Python 3.12+ (pure stdlib only, zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`)
- **Dependencies**: `in_core`, `map_core`, `link_core` (data-contract DAG dependency via `link_graph` dict; runtime imports only `zhizone.core.in_core`, `zhizone.core.map_core`, `zhizone.core.env_core`), `env_core`
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Goal
Seal Start-to-End runtime `Trace` records into a compact, deduplicated `LockFile` (`SEALED`/`UNLINKED`/`FAILED_AT_LOCK`/`MOCK_CUT` + spot-level `is_lit`/`DARK`), run pure static `check` diffs against `LockFile` (`NO_LOCK > BROKEN_LINE > DARK_MODIFIED > CLEAN` per `HD-05`, `HD-06`), and compute atomic partial re-seal updates for `check --run` (`HD-04`) — returning pure dicts with zero filesystem I/O.

## Numbered Requirements

- **SPEC-LINE-01 (Seal Compact LockFile)**: Given `(repo_name, repo_map, link_graph, env_report, probe_result)`:
  - Validate `repo_name` (non-empty `str`), `repo_map` (`dict` with `"spot_table"` `dict`), `link_graph` (`dict`), `env_report` (`dict` with `"required_keys"` `list`), `probe_result` (`dict`) — else `ValueError`.
  - If `probe_result.get("timed_out") is True`, return `{"sealed_ok": False, "error_kind": "TIMEOUT", "has_gate_block": False, "lock": None, "summary": {}}` (never write partial lock on timeout).
  - If `probe_result.get("missing_runner")` is a non-empty `str`, return `{"sealed_ok": False, "error_kind": "MISSING_RUNNER", "has_gate_block": False, "lock": None, "summary": {}}`.
  - If `probe_result.get("load_errors")` is a non-empty `list`, fail closed and return `{"sealed_ok": False, "error_kind": "PROBE_ERROR", "has_gate_block": False, "lock": None, "summary": {}}` (never write a 0-chain or partial lock when probe crashed or failed collection).
  - For each trace in `probe_result.get("traces", [])`: filter `spots_hit` to IDs present in `repo_map["spot_table"]` (preserving order, deduplicated), filter `env_read` via `env_core.filter_runtime_env_keys`, and classify status:
    - `mock_cut is True` -> `"MOCK_CUT"`
    - `outcome != "PASS"` -> `"FAILED_AT_LOCK"`
    - `len(valid_hits) == 0` -> `"UNLINKED"` (never falsely `SEALED`)
    - else -> `"SEALED"`
  - Build compact deduplicated `spots` list `[[spot_id, hash, is_lit], ...]` sorted by `spot_id`, and store sorted unique integer `spot_idxs` per chain.
  - Set `has_gate_block = True` if any chain has status `"FAILED_AT_LOCK"` or `"MOCK_CUT"` (`HD-06`), else `False`.
  - Return `{"sealed_ok": True, "error_kind": None, "has_gate_block": bool, "lock": {"schema_version": "1.0.0", "repo": repo_name, "runner": str, "spots": [...], "chains": {...}}, "summary": {"prod_spots": int, "lit_spots": int, "dark_spots": int, "tests": int, "sealed": int, "unlinked": int, "failed": int, "mock_cut": int}}`.
- **SPEC-LINE-02 (Static Check Diff — `HD-05`, `HD-06`)**: Given `(repo_map, lock)`:
  - Validate `repo_map` is a `dict` with `"spot_table"` (`dict`), else `ValueError`.
  - If `lock is None`, return `{"status": "NO_LOCK", "sealed": 0, "broken": [], "broken_chains": {}, "unlinked": [], "dark_modified": [], "added_spots": [], "removed_spots": []}`.
  - Compute spot diff via `map_core.diff_spot_tables(lock["spots"], repo_map["spot_table"])`.
  - For each `(test_id, chain)` in sorted `lock["chains"].items()`:
    - `status == "UNLINKED"` -> add `test_id` to `unlinked`
    - `status in ("FAILED_AT_LOCK", "MOCK_CUT")` -> add `test_id` to `broken` (`HD-06`), and record `broken_chains[test_id] = {"reason": status, "lock_ref": f"#/chains/{ptr}", "spots": []}` where `ptr = test_id.replace("~", "~0").replace("/", "~1")` (RFC 6901 JSON Pointer escaping)
    - any `idx` in `chain["spot_idxs"]` is in `changed_idxs` -> add `test_id` to `broken`, and record `broken_chains[test_id] = {"reason": "SPOT_CHANGED", "lock_ref": f"#/chains/{ptr}", "spots": [{"idx": idx, "spot_id": old_ids[idx], "lock_ref": f"#/spots/{idx}"} for idx in sorted_hit_changed_idxs]}` where `ptr = test_id.replace("~", "~0").replace("/", "~1")`
    - else -> increment `sealed`
  - Strict status priority (`HD-05`): `"BROKEN_LINE"` if `broken` else (`"DARK_MODIFIED"` if `dark_modified` else `"CLEAN"`), always returning full `broken_chains`, `dark_modified`, `added_spots`, `removed_spots`.
- **SPEC-LINE-03 (Atomic Partial Re-Seal for `check --run` — `HD-04`)**: Given `(repo_map, old_lock, env_report, rerun_probe_result)`:
  - If `rerun_probe_result.get("timed_out") is True`, return `{"resealed": False, "status": "TIMEOUT", "lock": None}`.
  - If `rerun_probe_result.get("missing_runner")` is a non-empty `str`, return `{"resealed": False, "status": "MISSING_RUNNER", "lock": None}`.
  - If `rerun_probe_result.get("load_errors")` is a non-empty `list`, fail closed and return `{"resealed": False, "status": "PROBE_ERROR", "lock": None}` (never overwrite lock on probe crash/collection error).
  - Compute previously broken tests via `check_against_lock(repo_map, old_lock)["broken"]`. If ANY test ID in `old_broken` is absent from `rerun_chains`, fail closed and return `{"resealed": False, "status": "BROKEN_LINE", "lock": None}` (never silently preserve an old `SEALED` status for a broken test that failed to run).
  - Merge `rerun_probe_result["traces"]` onto `old_lock["chains"]` (re-indexing against current `repo_map["spot_table"]` and preserving untouched sealed chains' spot IDs mapped to new indices).
  - If any chain in the merged lock has status `"FAILED_AT_LOCK"` or `"MOCK_CUT"` (or still references a removed spot), return `{"resealed": False, "status": "BROKEN_LINE", "lock": None}` (never write a partially failed lock).
  - Otherwise return `{"resealed": True, "status": "CLEAN", "lock": new_lock}` for `cli -> repo_io` to write atomically.

## Boundaries & Non-Goals
- Zero I/O, never reads/writes `lock.json` directly (returns pure dicts to `cli`/`repo_io`).
- Never runs `pytest`/`unittest`/`subprocess` or imports System/Supply modules.
- All public functions return plain JSON-serializable dicts/lists/primitives (never Python tuples).
