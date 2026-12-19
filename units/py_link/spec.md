# Unit Spec: `py_link`

- **Zone**: Zone 3 — Python Supply Unit (`zhizone/supply/python/py_link.py`)
- **Dependencies**: Python stdlib (`ast`, `re`, `typing`), `zhizone.core.in_core`, `zhizone.supply.python.py_map`
- **Forbidden**: No `zhizone.system` imports, no filesystem/network/subprocess/`os`/`pathlib` I/O (`HD-02`).

## Public Contract

### `WANTED_PATTERNS: tuple[str, ...]`
- **SPEC-PYLINK-01**: Exact value `("structure_map.md", "units/*/spec.md")` so `cli` / `repo_io` fetch spec files declaratively (`HD-01`).

### `extract_python_links(ast_cache: dict[str, ast.Module], meta_files: list[dict]) -> dict`
- **SPEC-PYLINK-02**: Validate inputs: raise `ValueError` if `ast_cache` is not a `dict` or `meta_files` is not a `list`.
- **SPEC-PYLINK-03**: For each `(rel_path, tree)` in sorted `ast_cache` items (skipping non-`str` keys or non-`ast.AST` values):
  - **Imports**: For each `ast.Import` emit `{"from": rel_path, "to": alias.name, "kind": "direct"}`. For each `ast.ImportFrom` emit `{"from": rel_path, "to": node.module or ".", "kind": "direct"}`.
  - **Calls**: For each `ast.Call` in module or top-level/class functions (using `src_id = f"{rel_path}::{qual}"` inside functions/methods, or `f"{rel_path}::<module>"` at module level):
    - `ast.Name` func -> `{"from": src_id, "to": func.id, "kind": "direct"}`
    - `ast.Attribute` func ->
      - If `func.attr == "add_parser"` and `node.args` starts with a string `ast.Constant`: also emit `{"from": rel_path, "to": f"cli:{node.args[0].value}", "kind": "cli"}`
      - Emit `{"from": src_id, "to": f"{owner}.{func.attr}", "kind": "opaque"}` where `owner` is `func.value.id` if `isinstance(func.value, ast.Name)` else `"<expr>"`.
    - Any other callable expression -> `{"from": src_id, "to": "<dynamic>", "kind": "opaque"}`.
- **SPEC-PYLINK-04**: For each item in `meta_files` (dict with `rel_path` and `text` strings) where `rel_path` is `"structure_map.md"` or matches `"units/<name>/spec.md"`:
  - Scan backtick-quoted spans `` `...` `` for relative `.py` file paths (ending in `.py`, containing `/` or bare `name.py`, no spaces, no `*`, no `<`/`>`, no `..`, not starting with `/`).
  - Normalize each matched path with `in_core.normalize_rel_path`, add to `declared_files`, and emit `{"from": rel_path, "to": norm_path, "kind": "spec"}`.
- **SPEC-PYLINK-05**: Deduplicate and deterministically sort `raw_edges` by `(edge["from"], edge["to"], edge["kind"])` and `declared_files` lexicographically. Return `{"raw_edges": raw_edges, "declared_files": declared_files}`.

### `extract_python_links_from_sources(code_files: list[dict], meta_files: list[dict]) -> dict`
- **SPEC-PYLINK-06**: JSON-serializable helper for blind testing: validate `code_files` is a `list` and `meta_files` is a `list` (else raise `ValueError`), call `py_map.extract_python_map(code_files)["ast_cache"]`, and return `extract_python_links(ast_cache, meta_files)`.
