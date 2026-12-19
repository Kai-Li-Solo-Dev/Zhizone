# Unit Spec: `map_core`

- **Unit**: `map_core` (Zone 1 — Core Unit #2 in DAG)
- **Target Module**: `zhizone/core/map_core.py`
- **Language**: Python 3.12+ (pure stdlib only, zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`)
- **Dependencies**: `in_core` (`zhizone.core.in_core`)
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Goal
Build the canonical `RepoMap` and deduplicated production `spot_table` from normalized `code_files` and Supply-extracted `raw_nodes`, automatically supplying universal **Zoom-0 file-hash fallback** directly from `code_files[].text` for any unparsed file (e.g., Rust/TS/Go), and provide pure Spot table diffing for downstream `line_core`.

## Numbered Requirements

- **SPEC-MAP-01 (Zoom-0 Content Hash)**: Compute a deterministic 12-char lowercase SHA-256 hex digest of `text` after normalizing `\r\n` and `\r` to `\n`. Reject non-`str` `text` with `ValueError`.
- **SPEC-MAP-02 (Raw Node Validation)**: Validate a single raw node dict `{"node_id": str, "file": str, "is_test": bool, "zoom": int, "spots": dict[str, str]}`:
  - `node_id` must be a non-empty `str`; `file` normalized via `in_core.normalize_rel_path`.
  - `is_test` must be a `bool`; `zoom` must be an `int` (excluding `bool`) in `{0, 1, 2, 3}`.
  - `spots` must be a non-empty `dict` mapping non-empty `str` spot IDs to non-empty `str` hashes.
  - Any violation MUST raise `ValueError`.
- **SPEC-MAP-03 (Universal Zoom-0 Fallback Node)**: Given a validated file record `{"rel_path", "ext", "text"}` (via `in_core.validate_file_record`), build a Zoom-0 node dict: `{"node_id": f"{rel_path}::<file>", "file": rel_path, "is_test": in_core.is_test_path(rel_path), "zoom": 0, "spots": {f"{rel_path}::<file>#zoom0": zoom0_hash(text)}}`.
- **SPEC-MAP-04 (Build Canonical RepoMap)**: Given `(code_files, raw_nodes)`:
  - Both must be `list`s (else `ValueError`).
  - Validate every node in `raw_nodes` via SPEC-MAP-02, rejecting duplicate `node_id`s with `ValueError`.
  - Validate every file in `code_files` via `in_core.validate_file_record`. For each file whose `rel_path` is NOT covered by any node in `raw_nodes`, generate a universal Zoom-0 fallback node via SPEC-MAP-03.
  - Assemble `spot_table` containing `{spot_id: hash}` ONLY for nodes with `is_test == False`, rejecting duplicate `spot_id` with conflicting hashes via `ValueError`.
  - Return plain JSON-serializable dict: `{"nodes": dict[str, dict], "spot_table": dict[str, str], "prod_spot_count": int, "zoom0_count": int}`.
- **SPEC-MAP-05 (Pure Spot Table Diff)**: Given `(locked_spots, cur_spot_table)` where `locked_spots` is a `list` of `[spot_id, old_hash, is_lit]` triples (as stored in `LockFile`) and `cur_spot_table` is `dict[str, str]`, return plain JSON-serializable dict:
  `{"changed_idxs": list[int], "dark_modified": list[str], "added_spots": list[str], "removed_spots": list[str]}` (all lists sorted deterministically). Reject non-list `locked_spots` or non-dict `cur_spot_table` with `ValueError`.

## Boundaries & Non-Goals
- Zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`, never imports System or Supply modules.
- All public functions return plain JSON-serializable dicts/lists/primitives (never Python tuples).
- Does NOT parse Python ASTs (belongs to `py_map`) or resolve call edges (belongs to `link_core`).
