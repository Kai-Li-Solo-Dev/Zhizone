# Design: line_core

## Non-Goals
- No filesystem I/O, no `lock.json` reads/writes, and no atomic-write implementation; `line_core` returns pure JSON-serializable dicts/lists/primitives for `cli`/`repo_io`.
- No test execution, no `pytest`/`unittest`/`subprocess`, and no `ast`/`os`/`pathlib` imports.
- No System/Supply module imports and no new runtime dependencies beyond `zhizone.core.env_core` and `zhizone.core.map_core`.
- No changes to existing public signatures or existing behavior except the required fail-closed additions for `load_errors` and missing previously broken tests.
- No partial lock emission on timeout, missing runner, probe error, gate-blocked chain, removed spot, or missing old broken test.

## File Scope
- Target module: `zhizone/core/line_core.py`.
- Runtime imports: `zhizone.core.env_core`, `zhizone.core.map_core`.
- Data-contract dependency: `link_graph` dict passed through validation only.
- All functions remain within `CC <= 6`, `nesting <= 3`, and `non-empty lines <= 25`.
- Existing functions are preserved; two helpers are added: `_probe_failure_kind` and `_has_missing_broken`.

## Function List Lock

### `_require_dict(value: Any, name: str) -> dict[str, Any]`
Validates that a value is a dict, raising `ValueError` otherwise.

### `_require_nonempty_str(value: Any, name: str) -> str`
Validates that a value is a non-empty string, raising `ValueError` otherwise.

### `_require_int_list(value: Any, name: str) -> list[int]`
Validates a list of non-bool integers, raising `ValueError` otherwise.

### `_validate_repo_map(repo_map: Any) -> dict[str, str]`
Validates `repo_map` and returns its `spot_table` dict.

### `_validate_env_report(env_report: Any) -> dict[str, Any]`
Validates `env_report` and its `required_keys` list.

### `_validate_probe_result(probe_result: Any) -> dict[str, Any]`
Validates that `probe_result` is a dict.

### `_validate_lock(lock: Any) -> dict[str, Any]`
Validates lock shape with `spots` list and `chains` dict.

### `_validate_link_graph(link_graph: Any) -> dict[str, Any]`
Validates that `link_graph` is a dict.

### `_has_missing_runner(probe_result: dict[str, Any]) -> bool`
Returns true when `missing_runner` is a non-empty string.

### `_get_traces(probe_result: dict[str, Any]) -> list[Any]`
Returns `probe_result.traces` as a list or raises `ValueError`.

### `_extract_runner(probe_result: dict[str, Any], fallback: Any = "") -> str`
Extracts a non-empty runner string or returns the string fallback.

### `_filter_valid_hits(spots_hit: Any, spot_table: dict[str, str]) -> list[str]`
Filters trace hits to known spot IDs, preserving order and deduplicating.

### `_classify_trace(trace: dict[str, Any], valid_hits: list[str]) -> str`
Classifies a trace as `MOCK_CUT`, `FAILED_AT_LOCK`, `UNLINKED`, or `SEALED`.

### `_trace_to_chain(raw_trace: Any, spot_table: dict[str, str], spot_index: dict[str, int], env_report: dict[str, Any]) -> tuple[str, dict[str, Any]]`
Converts one raw trace into `(test_id, chain)` with filtered env keys and sorted spot indices.

### `_count_statuses(chains: dict[str, dict[str, Any]]) -> dict[str, int]`
Counts chain statuses for summary output.

### `_summarize(spots: list[list[Any]], chains: dict[str, dict[str, Any]]) -> dict[str, int]`
Builds the compact lock summary counts.

### `_has_gate_block(chains: dict[str, dict[str, Any]]) -> bool`
Returns true if any chain status is `FAILED_AT_LOCK` or `MOCK_CUT`.

### `_classify_chain(chain: Any, changed_idxs: set[int]) -> str`
Classifies a lock chain as `unlinked`, `broken`, or `sealed` against changed spot indices.

### `_check_status(broken: list[str], dark_modified: list[str]) -> str`
Applies strict status priority: `BROKEN_LINE` > `DARK_MODIFIED` > `CLEAN`.

### `_old_spot_ids(old_spots: list[Any]) -> list[str]`
Extracts and validates old lock spot IDs in index order.

### `_remap_old_chain(chain: Any, old_ids: list[str], new_index: dict[str, int]) -> dict[str, Any] | None`
Remaps an untouched old chain to current spot indices, returning `None` if a spot was removed.

### `_merge_chains(old_chains: dict[str, Any], old_ids: list[str], rerun_chains: dict[str, dict[str, Any]], new_index: dict[str, int]) -> tuple[dict[str, dict[str, Any]], bool]`
Merges rerun chains over old chains and reports whether any old chain referenced a removed spot.

### `_lit_ids_from_chains(chains: dict[str, dict[str, Any]], spot_ids: list[str]) -> set[str]`
Computes lit spot IDs from all chain spot indices.

### `_compose_lock(repo_name: Any, runner: str, spot_table: dict[str, str], lit_ids: set[str], chains: dict[str, dict[str, Any]]) -> dict[str, Any]`
Builds the compact sorted lock dict with spot hashes and lit flags.

### `_probe_failure_kind(probe: dict[str, Any]) -> str | None`
- If `probe.get("timed_out") is True`, return `"TIMEOUT"`.
- If `_has_missing_runner(probe)`, return `"MISSING_RUNNER"`.
- Let `errs = probe.get("load_errors")`. If `isinstance(errs, list) and len(errs) > 0`, return `"PROBE_ERROR"`.
- Otherwise return `None`.

### `_has_missing_broken(old_broken: list[str], rerun_chains: dict[str, dict[str, Any]]) -> bool`
- Return `any(test_id not in rerun_chains for test_id in old_broken)`.

### `seal_lock(repo_name: str, repo_map: dict[str, Any], link_graph: dict[str, Any], env_report: dict[str, Any], probe_result: dict[str, Any]) -> dict[str, Any]`
- Validate: `_require_nonempty_str(repo_name, "repo_name")`, `spot_table = _validate_repo_map(repo_map)`, `_validate_link_graph(link_graph)`, `_validate_env_report(env_report)`, `probe = _validate_probe_result(probe_result)`.
- `err = _probe_failure_kind(probe)`. If `err is not None`: return `{"sealed_ok": False, "error_kind": err, "has_gate_block": False, "lock": None, "summary": {}}`.
- `spot_ids = sorted(spot_table)` and `spot_index = dict(zip(spot_ids, range(len(spot_ids))))`.
- Build `chains: dict[str, dict[str, Any]] = {}` iterating `for raw_trace in _get_traces(probe): test_id, chain = _trace_to_chain(raw_trace, spot_table, spot_index, env_report); chains[test_id] = chain`.
- `lit_ids = _lit_ids_from_chains(chains, spot_ids)`.
- `lock = _compose_lock(repo_name, _extract_runner(probe), spot_table, lit_ids, chains)`.
- Return `{"sealed_ok": True, "error_kind": None, "has_gate_block": _has_gate_block(chains), "lock": lock, "summary": _summarize(lock["spots"], chains)}`.

### `_broken_chain_detail(test_id: str, chain: dict[str, Any], old_ids: list[str], changed_idxs: set[int]) -> dict[str, Any]`
- Build the exact RFC 6901 lock-pointer record for one broken chain (`CC <= 6`, `lines <= 13`):
  - `ptr = test_id.replace("~", "~0").replace("/", "~1")`
  - `status = chain.get("status")`
  - If `status in GATE_BLOCK_STATUSES`: return `{"reason": status, "lock_ref": f"#/chains/{ptr}", "spots": []}`.
  - Otherwise find `hit = sorted(idx for idx in chain.get("spot_idxs", []) if idx in changed_idxs)`.
  - `spots = [{"idx": idx, "spot_id": old_ids[idx], "lock_ref": f"#/spots/{idx}"} for idx in hit if 0 <= idx < len(old_ids)]`.
  - Return `{"reason": "SPOT_CHANGED", "lock_ref": f"#/chains/{ptr}", "spots": spots}`.

### `check_against_lock(repo_map: dict[str, Any], lock: dict[str, Any] | None) -> dict[str, Any]`
- Validate `spot_table = _validate_repo_map(repo_map)`.
- If `lock is None`: return `{"status": "NO_LOCK", "sealed": 0, "broken": [], "broken_chains": {}, "unlinked": [], "dark_modified": [], "added_spots": [], "removed_spots": []}`.
- `lock_data = _validate_lock(lock)`, `old_ids = _old_spot_ids(lock_data["spots"])`, `diff = map_core.diff_spot_tables(lock_data["spots"], spot_table)`, `changed_idxs = set(diff["changed_idxs"])`.
- Loop `(test_id, chain)` in `sorted(lock_data["chains"].items())`: classify via `_classify_chain(chain, changed_idxs)`. On `"broken"`, append `test_id` to `broken` AND set `broken_chains[test_id] = _broken_chain_detail(test_id, chain, old_ids, changed_idxs)`.
- Return `{"status": _check_status(broken, diff["dark_modified"]), "sealed": sealed, "broken": broken, "broken_chains": broken_chains, "unlinked": unlinked, "dark_modified": diff["dark_modified"], "added_spots": diff["added_spots"], "removed_spots": diff["removed_spots"]}`.

### `reseal_after_rerun(repo_map: dict[str, Any], old_lock: dict[str, Any], env_report: dict[str, Any], rerun_probe_result: dict[str, Any]) -> dict[str, Any]`
- Validate: `spot_table = _validate_repo_map(repo_map)` (keep `repo_map` intact!), `probe = _validate_probe_result(rerun_probe_result)`.
- `err = _probe_failure_kind(probe)`. If `err is not None`: return `{"resealed": False, "status": err, "lock": None}`.
- Validate `old_data = _validate_lock(old_lock)` and `_validate_env_report(env_report)`.
- Compute `old_broken = check_against_lock(repo_map, old_data)["broken"]`.
- `spot_ids = sorted(spot_table)` and `new_index = dict(zip(spot_ids, range(len(spot_ids))))`.
- Build `rerun_chains: dict[str, dict[str, Any]] = {}` iterating `for raw_trace in _get_traces(probe): test_id, chain = _trace_to_chain(raw_trace, spot_table, new_index, env_report); rerun_chains[test_id] = chain`.
- `merged, has_removed = _merge_chains(old_data["chains"], _old_spot_ids(old_data["spots"]), rerun_chains, new_index)`.
- If `any((has_removed, _has_gate_block(merged), _has_missing_broken(old_broken, rerun_chains)))`: return `{"resealed": False, "status": "BROKEN_LINE", "lock": None}`.
- `lit_ids = _lit_ids_from_chains(merged, spot_ids)`, `runner = _extract_runner(probe, old_data.get("runner", ""))`.
- `new_lock = _compose_lock(old_data.get("repo", ""), runner, spot_table, lit_ids, merged)`.
- Return `{"resealed": True, "status": "CLEAN", "lock": new_lock}`.

## Error Handling
- Invalid `repo_name`, `repo_map`, `link_graph`, `env_report`, `probe_result`, `lock`, trace shape, or chain shape raises `ValueError`.
- `seal_lock` fails closed with `sealed_ok=False` and `error_kind` in `TIMEOUT`, `MISSING_RUNNER`, or `PROBE_ERROR`; it never returns a partial lock.
- `reseal_after_rerun` fails closed with `resealed=False` and status in `TIMEOUT`, `MISSING_RUNNER`, `PROBE_ERROR`, or `BROKEN_LINE`; it never overwrites a lock on failure.
- `check_against_lock` returns `NO_LOCK` when `lock is None`; otherwise it always returns full `dark_modified`, `added_spots`, and `removed_spots` lists with strict status priority.
- Gate-blocked chains (`FAILED_AT_LOCK`, `MOCK_CUT`) and removed-spot references are treated as `BROKEN_LINE` during re-seal.
- Previously broken tests from `check_against_lock(repo_map, old_lock)["broken"]` must all appear in rerun chains; otherwise re-seal returns `BROKEN_LINE`.
