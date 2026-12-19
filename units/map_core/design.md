# Unit Design: `map_core`

- **Unit**: `map_core` (Zone 1 — Core Unit #2 in DAG)
- **Target Module**: `zhizone/core/map_core.py`
- **Language**: Python 3.12+ (pure stdlib: `hashlib`, `typing` only)
- **Dependencies**: `zhizone.core.in_core` only
- **Complexity Ceilings**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## File Scope
- **Allowed write**: `zhizone/core/map_core.py`
- **Allowed imports**: `hashlib`, `typing.Any`, `zhizone.core.in_core`
- **Forbidden imports**: `ast`, `os`, `pathlib`, `subprocess`, `json`, `sys`, or any Supply/System module.

## Non-Goals
- Does **not** perform filesystem I/O, environment reads, or subprocess calls.
- Does **not** parse Python ASTs or extract language-specific symbols (belongs to `py_map` / Supply units).
- Does **not** resolve call edges, trace execution, or build chains (belongs to `link_core` / `line_core`).
- Does **not** return Python tuples from any public function; all public return values are plain JSON-serializable dicts, lists, or primitives.

## Constants
- `VALID_ZOOMS: frozenset[int] = frozenset({0, 1, 2, 3})`

## Function List Lock

### Public Functions (5)
1. **`zoom0_hash(text: str) -> str`** (`SPEC-MAP-01`)
   - Rejects non-`str` `text` with `ValueError`.
   - Normalizes `\r\n` and `\r` to `\n`, encodes as UTF-8, and returns the first 12 lowercase hex chars of SHA-256.
   - Bounds: `CC <= 2`, `nesting <= 1`, `lines <= 5`.

2. **`validate_raw_node(node: Any) -> dict[str, Any]`** (`SPEC-MAP-02`)
   - Validates `node` is a `dict` with:
     - `node_id`: non-empty, non-whitespace `str`.
     - `file`: normalized via `in_core.normalize_rel_path`.
     - `is_test`: `bool`.
     - `zoom`: `int` (excluding `bool`) in `{0, 1, 2, 3}` via `_validate_zoom`.
     - `spots`: non-empty `dict[str, str]` with non-empty, non-whitespace keys and values via `_validate_node_spots`.
   - Raises `ValueError` on any violation.
   - Returns a fresh canonical dict `{"node_id", "file", "is_test", "zoom", "spots"}`.
   - Bounds: `CC <= 5`, `nesting <= 1`, `lines <= 17`.

3. **`build_zoom0_node(file_record: Any) -> dict[str, Any]`** (`SPEC-MAP-03`)
   - Validates `file_record` via `in_core.validate_file_record`.
   - Returns `{"node_id": f"{rel_path}::<file>", "file": rel_path, "is_test": in_core.is_test_path(rel_path), "zoom": 0, "spots": {f"{rel_path}::<file>#zoom0": zoom0_hash(text)}}`.
   - Raises `ValueError` on invalid `file_record`.
   - Bounds: `CC <= 1`, `nesting <= 0`, `lines <= 12`.

4. **`build_repo_map(code_files: list[dict[str, Any]], raw_nodes: list[dict[str, Any]]) -> dict[str, Any]`** (`SPEC-MAP-04`)
   - Validates `raw_nodes` and `code_files` are `list`s (else `ValueError`).
   - Indexes validated `raw_nodes` via `_index_raw_nodes`, rejecting duplicate `node_id`s with `ValueError`.
   - Adds universal Zoom-0 fallback nodes via `_add_zoom0_fallbacks` for every validated `code_files` entry whose `rel_path` is not covered by any raw node (rejecting duplicate fallback `node_id`s with `ValueError`).
   - Builds deduplicated production `spot_table` via `_build_spot_table` from nodes with `is_test == False`, rejecting duplicate `spot_id`s with conflicting hashes via `ValueError` (identical duplicate hashes are deduplicated).
   - Returns deterministically key-sorted plain dict:
     `{"nodes": dict[str, dict], "spot_table": dict[str, str], "prod_spot_count": int, "zoom0_count": int}` where `zoom0_count` counts all nodes in `nodes` with `zoom == 0`.
   - Bounds: `CC <= 4`, `nesting <= 1`, `lines <= 15`.

5. **`diff_spot_tables(locked_spots: list[list[Any]], cur_spot_table: dict[str, str]) -> dict[str, Any]`** (`SPEC-MAP-05`)
   - Rejects non-`list` `locked_spots` or non-`dict` `cur_spot_table` with `ValueError`.
   - Validates every entry in `cur_spot_table` (`str -> str`, non-empty) and every entry in `locked_spots` (`[spot_id, old_hash, is_lit]` where `spot_id` and `old_hash` are non-empty `str` and `is_lit` is `bool`).
   - Classification rules for each `(idx, [spot_id, old_hash, is_lit])`:
     - If `spot_id not in cur_spot_table`: append `idx` to `changed_idxs` and `spot_id` to `removed_spots` (not `dark_modified`).
     - Else if `cur_spot_table[spot_id] != old_hash`: append `idx` to `changed_idxs`; if `not is_lit`, also append `spot_id` to `dark_modified`.
   - `added_spots`: sorted list of keys in `cur_spot_table` absent from `locked_spots`.
   - Returns deterministically sorted plain dict:
     `{"changed_idxs": list[int], "dark_modified": list[str], "added_spots": list[str], "removed_spots": list[str]}`.
   - Bounds: `CC <= 5`, `nesting <= 1`, `lines <= 20`.

### Private Helpers (10)
6. `_validate_zoom(zoom: Any) -> int` — rejects `bool`, non-`int`, or values outside `VALID_ZOOMS` with `ValueError`. (`CC <= 4`, `nesting <= 1`, `lines <= 4`)
7. `_validate_spot_entry(spot_id: Any, digest: Any) -> None` — rejects non-`str` or blank `spot_id`/`digest` with `ValueError`. (`CC <= 5`, `nesting <= 1`, `lines <= 5`)
8. `_validate_node_spots(spots: Any) -> dict[str, str]` — rejects non-`dict` or empty `spots`, validates all entries via `_validate_spot_entry`. (`CC <= 4`, `nesting <= 1`, `lines <= 8`)
9. `_index_raw_nodes(raw_nodes: Any) -> tuple[dict[str, dict[str, Any]], set[str]]` — validates `raw_nodes` list, deduplicates `node_id`, collects covered file paths. (`CC <= 4`, `nesting <= 2`, `lines <= 12`)
10. `_add_zoom0_fallbacks(code_files: Any, nodes: dict[str, dict[str, Any]], covered: set[str]) -> None` — validates `code_files` list and inserts Zoom-0 fallback nodes for uncovered files. (`CC <= 5`, `nesting <= 2`, `lines <= 15`)
11. `_merge_node_spots(spot_table: dict[str, str], spots: dict[str, str]) -> None` — merges spots into `spot_table`, raising `ValueError` on conflicting hash for an existing `spot_id`. (`CC <= 4`, `nesting <= 2`, `lines <= 6`)
12. `_build_spot_table(nodes: dict[str, dict[str, Any]]) -> dict[str, str]` — aggregates production (`is_test == False`) spots into a key-sorted dict. (`CC <= 4`, `nesting <= 2`, `lines <= 7`)
13. `_validate_locked_entry(entry: Any) -> tuple[str, str, bool]` — validates one `[spot_id, old_hash, is_lit]` entry. (`CC <= 4`, `nesting <= 1`, `lines <= 8`)
14. `_validate_cur_spot_table(cur_spot_table: Any) -> None` — validates `cur_spot_table` dict and all entries. (`CC <= 3`, `nesting <= 1`, `lines <= 5`)
15. `_classify_locked_spot(idx: int, entry: tuple[str, str, bool], cur_spot_table: dict[str, str], diff: dict[str, list[Any]]) -> None` — classifies one locked spot into `changed_idxs`, `dark_modified`, and `removed_spots`. (`CC <= 4`, `nesting <= 2`, `lines <= 14`)
