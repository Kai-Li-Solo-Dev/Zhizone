# Unit Design: `link_core`

- **Unit**: `link_core` (Zone 1 — Core Unit #3 in DAG)
- **Target Module**: `zhizone/core/link_core.py`
- **Language**: Python 3.12+ (pure stdlib only: `typing`)
- **Runtime Imports**: `typing.Any`, `zhizone.core.in_core.normalize_rel_path`
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Non-Goals
- No filesystem, network, environment, or subprocess I/O (`os`, `pathlib`, `subprocess`, `sys`, `io` are forbidden).
- No Python AST or Markdown/spec parsing (belongs to Supply unit `py_link`).
- No imports from System or Supply modules; runtime dependency is strictly `zhizone.core.in_core`.
- No graph reachability/zone traversal, test-runner orchestration, or lockfile status logic (belongs to downstream Core/System units).
- No Python tuples in any public return value; all public functions return plain JSON-serializable `dict`, `list`, or primitive values.

## File Scope
- **Allowed write target**: `zhizone/core/link_core.py` (only)
- **Read-only upstream dependency**: `zhizone/core/in_core.py` (`normalize_rel_path`)

## Module Constants
- `EDGE_KINDS: tuple[str, ...] = ("direct", "opaque", "cli", "spec")`

## Function List Lock

### Private Helpers

1. `_require_non_empty_str(value: Any, field: str) -> str`
   - **Limits**: `CC <= 3`, `nesting <= 1`, `lines <= 6`
   - **Contract**: Validates `isinstance(value, str)` and `bool(value.strip())`. Returns `value.strip()`; otherwise raises `ValueError`.

2. `_validate_repo_map_nodes(repo_map: Any) -> dict[str, Any]`
   - **Limits**: `CC <= 3`, `nesting <= 1`, `lines <= 8`
   - **Contract**: Validates `isinstance(repo_map, dict)` and `isinstance(repo_map.get("nodes"), dict)`. Returns `repo_map["nodes"]`; otherwise raises `ValueError`.

3. `_dedupe_sort_edges(raw_edges: list[Any]) -> list[dict[str, str]]`
   - **Limits**: `CC <= 3`, `nesting <= 1`, `lines <= 8`
   - **Contract**: Validates each element via `validate_edge`, deduplicates identical `(from, to, kind)` triples, and returns the unique edge dicts sorted deterministically by `(from, to, kind)`.

4. `_normalize_declared_files(declared_files: Any) -> list[str]`
   - **Limits**: `CC <= 3`, `nesting <= 1`, `lines <= 6`
   - **Contract**: Validates `isinstance(declared_files, list)`, normalizes every entry via `in_core.normalize_rel_path` (propagating `ValueError` on invalid type/path), deduplicates, and returns a sorted `list[str]`.

5. `_collect_prod_files(nodes: dict[str, Any]) -> set[str]`
   - **Limits**: `CC <= 4`, `nesting <= 2`, `lines <= 8`
   - **Contract**: Iterates over `nodes.values()`; for each `dict` node with `node.get("is_test") is False`, extracts `node.get("file")` and normalizes it via `in_core.normalize_rel_path` (never using the outer `node_id` key as a file path), raising `ValueError` if a non-test node is missing a valid `"file"` string. Returns the deduplicated `set[str]` of normalized production file paths.

### Public API

6. `validate_edge(edge: Any) -> dict[str, str]` — **SPEC-LINK-01**
   - **Limits**: `CC <= 4`, `nesting <= 1`, `lines <= 12`
   - **Contract**:
     - Rejects non-dict `edge` with `ValueError`.
     - Validates `"from"` and `"to"` via `_require_non_empty_str`.
     - Validates `"kind"` is a `str` and an exact member of `EDGE_KINDS`; otherwise raises `ValueError`.
     - Returns `{"from": trimmed_from, "to": trimmed_to, "kind": kind}`.

7. `build_link_graph(repo_map: Any, raw_edges: Any) -> dict[str, Any]` — **SPEC-LINK-02**
   - **Limits**: `CC <= 4`, `nesting <= 2`, `lines <= 20`
   - **Contract**:
     - Validates `repo_map` via `_validate_repo_map_nodes` and `isinstance(raw_edges, list)` (else `ValueError`).
     - Validates, deduplicates, and deterministically sorts edges via `_dedupe_sort_edges`.
     - Partitions into `edges` (`kind != "opaque"`, i.e., `direct`, `cli`, `spec`) and `opaque_edges` (`kind == "opaque"`).
     - Returns plain JSON-serializable dict:
       ```json
       {
         "edges": [...],
         "opaque_edges": [...],
         "direct_count": 0,
         "opaque_count": 0,
         "edge_count": 0
       }
       ```
       where `direct_count == len(edges)`, `opaque_count == len(opaque_edges)`, and `edge_count == len(edges) + len(opaque_edges)`.

8. `detect_spec_drift(repo_map: Any, declared_files: Any) -> dict[str, Any]` — **SPEC-LINK-03**
   - **Limits**: `CC <= 4`, `nesting <= 1`, `lines <= 22`
   - **Contract**:
     - Validates `repo_map` via `_validate_repo_map_nodes` and `declared_files` via `_normalize_declared_files` (else `ValueError`).
     - If normalized `declared_files` is empty, returns `{"has_drift": False, "missing_files": [], "unregistered_files": []}`.
     - Otherwise collects production files via `_collect_prod_files(nodes)` (reading normalized `node["file"]` from `nodes.values()` for non-test nodes where `is_test is False`, ignoring test nodes).
     - Computes sorted `missing_files` (`declared - prod`) and sorted `unregistered_files` (`prod - declared`).
     - Returns `{"has_drift": bool(missing_files or unregistered_files), "missing_files": missing_files, "unregistered_files": unregistered_files}`.

## Error Handling
- Fail-closed on all invalid inputs by raising `ValueError`:
  - Non-dict `edge`, missing/non-string/whitespace-only `"from"` or `"to"`, or `"kind"` not in `EDGE_KINDS`.
  - Non-dict `repo_map` or missing/non-dict `repo_map["nodes"]`.
  - Non-list `raw_edges` or any invalid edge within `raw_edges`.
  - Non-list `declared_files` or any entry rejected by `in_core.normalize_rel_path`.
  - Any non-test node in `repo_map["nodes"].values()` missing a valid `"file"` string (rejected by `in_core.normalize_rel_path`).
