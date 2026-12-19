# Unit Spec: `py_map`

- **Unit**: `py_map` (Zone 3 — Python Supply Unit #1, #9 in `structure_map.md`)
- **Target Module**: `zhizone/supply/python/py_map.py`
- **Language**: Python 3.12+ (pure stdlib: `ast`, `hashlib`, `typing`; zero filesystem/network/subprocess I/O; zero System imports per `HD-02`)
- **Dependencies**: `in_core` (`zhizone.core.in_core`)
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Goal
Provide the Python-only Map Supply sensor: parse each `.py` file in `code_files` **once** via `ast.parse` (sharing `ast_cache` for `py_link` and `py_env`), extract normalized module-level and function/control-flow `Spot`s (ignoring comments, whitespace, docstrings, and raw line numbers), and build the `(rel_path, lineno) -> spot_id` line index for `py_probe`.

## Numbered Requirements

- **SPEC-PYMAP-01 (Declarative Metadata Contract, `HD-01`)**: Expose `WANTED_PATTERNS: tuple[str, ...] = ()` (no extra meta files needed by `py_map`) and `CONTROL_NODES` covering `If`, `For`, `AsyncFor`, `While`, `Try`, `Return`, `Raise`, `Match`.
- **SPEC-PYMAP-02 (Normalized AST Hashing)**:
  - `hash_ast_text(text: str) -> str`: return deterministic 12-char lowercase SHA-256 hex digest of UTF-8 `text` (reject non-`str` with `ValueError`).
  - Function `#entry` hashing MUST hash the function header (`FunctionDef`/`AsyncFunctionDef` including name, args, default values, type annotations, return annotation, `decorator_list`) plus non-control-flow docstring-stripped top-level statements in `fn.body` (excluding `CONTROL_NODES`, which are hashed in their own `#kind_n` control spots) via `ast.dump(..., include_attributes=False)`. This partitions each function cleanly with zero blind spots (editing defaults/signatures/decorators changes `#entry`) and zero overlap (editing an unexecuted `DARK` control branch does not invalidate `#entry`), while comments, blank lines, docstrings, and line numbers produce the exact same hash.
- **SPEC-PYMAP-03 (Single-Pass Python Map Extraction)**: `extract_python_map(code_files: list[dict]) -> dict`:
  - Reject non-list `code_files` with `ValueError`.
  - Skip any file whose `"ext"` is not `".py"` (Zoom-0 fallback for non-Python files belongs strictly to `map_core`, NOT `py_map`).
  - Parse each `.py` file's `"text"` **once** with `ast.parse`; if `SyntaxError`, skip cleanly without crashing (allowing `map_core` Zoom-0 fallback to cover it).
  - For each parsed `.py` file:
    - Store the `ast.Module` in `ast_cache[rel_path]`.
    - Classify `is_test = in_core.is_test_path(rel_path)`.
    - If there are top-level statements outside `FunctionDef`/`AsyncFunctionDef`/`ClassDef` (INCLUDING `Import` and `ImportFrom`, excluding a leading module docstring), emit a module-level node `{"node_id": f"{rel_path}::<module>", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::<module>#top": hash}}` and map its lines in `line_index`.
    - For every top-level `ClassDef`, emit a class node `{"node_id": f"{rel_path}::{cls.name}", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::{cls.name}#class": cls_hash}}` hashing the `ClassDef` with bases, keywords, `decorator_list`, and non-method docstring-stripped body statements (so editing class bases, decorators, or class attributes changes the hash), mapping its header & non-method lines in `line_index`.
    - For every `FunctionDef` / `AsyncFunctionDef` (including methods inside classes with qualified name `Class.method`), emit a node `{"node_id": f"{rel_path}::{qual}", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{fid}#entry": fn_hash, ...}}` plus one control-flow Spot per control statement (`f"{fid}#{kind}_{n}"`), mapping line ranges in `line_index` (`line_index[f"{rel_path}:{lineno}"] = spot_id`).
  - Return plain JSON-friendly dict (except `ast_cache` which holds `ast.Module` objects for downstream Python Supply): `{"raw_nodes": list[dict], "line_index": dict[str, str], "ast_cache": dict[str, ast.Module]}`.
- **SPEC-PYMAP-04 (JSON-Testable Summary Helper)**: `extract_python_nodes_only(code_files: list[dict]) -> dict`:
  - Calls `extract_python_map(code_files)` and returns strictly JSON-serializable `{"raw_nodes": raw_nodes, "line_index": line_index, "parsed_files": sorted(ast_cache.keys())}` (so black-box `cases.json` can verify all outputs deterministically!).

## Boundaries & Non-Goals
- Zero filesystem I/O, zero `os`/`pathlib`/`subprocess`, zero imports from `zhizone.system` (`HD-02`).
- Does NOT compute Zoom-0 hashes for non-Python files (belongs to universal `map_core`).
- Keep function count concise (~8–10 small functions, `CC <= 6`, `<= 25` lines/fn) so local E4B can implement cleanly.
