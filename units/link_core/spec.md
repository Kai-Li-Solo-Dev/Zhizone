# Unit Spec: `link_core`

- **Unit**: `link_core` (Zone 1 — Core Unit #3 in DAG)
- **Target Module**: `zhizone/core/link_core.py`
- **Language**: Python 3.12+ (pure stdlib only, zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`)
- **Dependencies**: `in_core` (`zhizone.core.in_core`), `map_core` (`zhizone.core.map_core`)
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Goal
Build the canonical `LinkGraph` from `RepoMap` and Supply-extracted `raw_edges`, separate resolved edges (`direct`, `cli`, `spec`) from static `opaque` edges, and detect spec/contract drift against `RepoMap` without performing any I/O or language parsing.

## Numbered Requirements

- **SPEC-LINK-01 (Edge Validation)**: Validate a single raw edge dict `{"from": str, "to": str, "kind": str}` where `from` and `to` are non-empty trimmed strings and `kind` is one of `EDGE_KINDS = ("direct", "opaque", "cli", "spec")`. Return a normalized edge dict `{"from": trimmed_from, "to": trimmed_to, "kind": kind}`. Reject non-dict or invalid values with `ValueError`.
- **SPEC-LINK-02 (Build Canonical LinkGraph)**: Given `(repo_map, raw_edges)`:
  - Validate `repo_map` is a `dict` containing a `dict` under `"nodes"`, and `raw_edges` is a `list` (else `ValueError`).
  - Validate every edge via SPEC-LINK-01 and deduplicate identical `(from, to, kind)` triples while sorting deterministically by `(from, to, kind)`.
  - Partition into `edges` (`kind != "opaque"`) and `opaque_edges` (`kind == "opaque"`).
  - Return plain JSON-serializable dict: `{"edges": [...], "opaque_edges": [...], "direct_count": int, "opaque_count": int, "edge_count": int}`.
- **SPEC-LINK-03 (Spec / Contract Drift Detection)**: Given `(repo_map, declared_files)`:
  - Validate `repo_map` is a `dict` with `"nodes"` (`dict` keyed by `node_id`, e.g. `"src/a.py::f"`, where each value is a `map_core` node dict containing `"file": str` and `"is_test": bool`) and `declared_files` is a `list` of relative paths (each normalized via `in_core.normalize_rel_path`, deduplicated, sorted). Reject invalid types/paths with `ValueError`.
  - Collect all non-test production file paths from `node["file"]` (normalized via `in_core.normalize_rel_path`) for every node in `repo_map["nodes"].values()` where `node["is_test"] is False` (NEVER use the outer `node_id` key as a file path!).
  - If `declared_files` is empty, return `{"has_drift": False, "missing_files": [], "unregistered_files": []}` (no spec declared -> no drift).
  - Otherwise compute sorted `missing_files` (in `declared_files` but absent from prod files) and sorted `unregistered_files` (in prod files but absent from `declared_files`), returning `{"has_drift": bool(missing_files or unregistered_files), "missing_files": missing_files, "unregistered_files": unregistered_files}`.

## Boundaries & Non-Goals
- Zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`, never imports System or Supply modules.
- All public functions return plain JSON-serializable dicts/lists/primitives (never Python tuples).
- Does NOT parse Python imports or Markdown specs (belongs to `py_link`).
