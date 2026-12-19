# Design: py_link

## Non-Goals
- No runtime import resolution, module path resolution, or package `__init__` inference.
- No type inference, call-graph resolution, or alias tracking beyond syntactic edges.
- No parsing of non-Python files; only `meta_files` text is scanned for backtick `.py` paths.
- No deduplication across different `kind` values; dedupe key is exactly `(from, to, kind)`.
- No normalization of `raw_edges` targets; only `declared_files` are normalized via `in_core.normalize_rel_path`.

## File Scope
- `zhizone/supply/python/py_link.py` (new module).
- Imports: `ast`, `re`, `in_core` (for `normalize_rel_path`), `py_map` (for `extract_python_map`).

## Constants
- `WANTED_PATTERNS = ("structure_map.md", "units/*/spec.md")` — informational; actual matching is done by `_is_spec_file`.
- `_BACKTICK_RE = re.compile(r"`([^`]+)`")` — matches backtick-enclosed spans.
- `_INVALID_PATH_CHARS = (" ", "*", "<", ">")` — characters forbidden in declared `.py` paths.
- `_DYNAMIC_TARGET = "<dynamic>"` — target for non-Name/non-Attribute callables.
- `_EXPR_OWNER = "<expr>"` — owner placeholder for non-Name attribute receivers.
- `_MODULE_QUAL = "<module>"` — qualname placeholder for module-level calls.

## Function List Lock

### `extract_python_links(ast_cache, meta_files) -> dict`
- Inputs:
  - `ast_cache`: `dict[str, ast.AST]` mapping `rel_path` (str) to parsed AST.
  - `meta_files`: `list[dict]` where each item is `{"rel_path": str, "text": str}`.
- Validation:
  - If `not isinstance(ast_cache, dict)` -> `raise ValueError("ast_cache must be a dict")`.
  - If `not isinstance(meta_files, list)` -> `raise ValueError("meta_files must be a list")`.
- Behavior:
  - `raw_edges = []`
  - For each `rel_path, tree` in `ast_cache.items()`:
    - `raw_edges.extend(_import_edges(rel_path, tree))`
    - `raw_edges.extend(_walk_calls(rel_path, tree))`
  - `spec_edges, declared = _spec_edges(meta_files)`
  - `raw_edges.extend(spec_edges)`
  - Return `_dedupe_and_sort(raw_edges, declared)`.
- Output: `{"raw_edges": list[dict], "declared_files": list[str]}`.

### `extract_python_links_from_sources(code_files, meta_files) -> dict`
- Inputs:
  - `code_files`: `list[dict]` where each item is `{"rel_path": str, "ext": str, "text": str}`.
  - `meta_files`: `list[dict]` where each item is `{"rel_path": str, "text": str}`.
- Validation:
  - If `not isinstance(code_files, list)` -> `raise ValueError("code_files must be a list")`.
  - If `not isinstance(meta_files, list)` -> `raise ValueError("meta_files must be a list")`.
- Behavior:
  - `ast_cache = py_map.extract_python_map(code_files)["ast_cache"]`
  - Return `extract_python_links(ast_cache, meta_files)`.
- Output: same shape as `extract_python_links`.

### `_import_edges(rel_path, tree) -> list[dict]`
- Inputs: `rel_path: str`, `tree: ast.AST`.
- Behavior:
  - `edges = []`
  - For each `node` in `ast.walk(tree)`:
    - `edges.extend(_import_node_edges(rel_path, node))`
  - Return `edges`.
- Output: `list[dict]` with keys `"from"`, `"to"`, `"kind"`.

### `_import_node_edges(rel_path, node) -> list[dict]`
- Inputs: `rel_path: str`, `node: ast.AST`.
- Behavior:
  - If `isinstance(node, ast.Import)`:
    - Return `[{"from": rel_path, "to": alias.name, "kind": "direct"} for alias in node.names]`.
  - If `isinstance(node, ast.ImportFrom)`:
    - Return `[{"from": rel_path, "to": node.module or ".", "kind": "direct"}]`.
    - NOTE: target is `node.module or "."` — do NOT use `"." * node.level + ...`.
  - Otherwise return `[]`.
- Output: `list[dict]`.

### `_walk_calls(rel_path, tree) -> list[dict]`
- Inputs: `rel_path: str`, `tree: ast.AST`.
- Behavior:
  - `edges = []`
  - `_walk_calls_rec(rel_path, tree, [], edges)`
  - Return `edges`.
- Output: `list[dict]`.

### `_walk_calls_rec(rel_path, node, qual_stack, edges) -> None`
- Inputs: `rel_path: str`, `node: ast.AST`, `qual_stack: list[str]`, `edges: list[dict]` (mutated in place).
- Behavior:
  - If `isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))`:
    - `qual_stack.append(node.name)`
    - For each `child` in `ast.iter_child_nodes(node)`:
      - `_walk_calls_rec(rel_path, child, qual_stack, edges)`
    - `qual_stack.pop()`
    - `return`
  - If `isinstance(node, ast.Call)`:
    - `qual = ".".join(qual_stack)`
    - `src_id = f"{rel_path}::{qual}" if qual else f"{rel_path}::<module>"`
    - `edges.extend(_call_edges(src_id, rel_path, node))`
  - For each `child` in `ast.iter_child_nodes(node)`:
    - `_walk_calls_rec(rel_path, child, qual_stack, edges)`
- Output: `None` (mutates `edges`).

### `_call_edges(src_id, rel_path, node) -> list[dict]`
- Inputs: `src_id: str`, `rel_path: str`, `node: ast.Call`.
- Behavior (3 branches verbatim):
  - `func = node.func`
  - If `isinstance(func, ast.Name)`:
    - Return `[{"from": src_id, "to": func.id, "kind": "direct"}]`.
  - If `isinstance(func, ast.Attribute)`:
    - Return `_attribute_edges(src_id, rel_path, node)`.
  - Otherwise:
    - Return `[{"from": src_id, "to": "<dynamic>", "kind": "opaque"}]`.
- Output: `list[dict]`.

### `_attribute_edges(src_id, rel_path, node) -> list[dict]`
- Inputs: `src_id: str`, `rel_path: str`, `node: ast.Call` (with `node.func` an `ast.Attribute`).
- Behavior (verbatim):
  - `func = node.func`
  - `owner = func.value.id if isinstance(func.value, ast.Name) else "<expr>"`
  - `edges = [{"from": src_id, "to": f"{owner}.{func.attr}", "kind": "opaque"}]`
  - If `func.attr == "add_parser"` and `node.args` and `isinstance(node.args[0], ast.Constant)` and `isinstance(node.args[0].value, str)`:
    - `edges.append({"from": rel_path, "to": f"cli:{node.args[0].value}", "kind": "cli"})`
    - NOTE: `"from"` is `rel_path`, NOT `src_id`.
  - Return `edges`.
- Output: `list[dict]`.

### `_is_spec_file(rel_path) -> bool`
- Inputs: `rel_path: str`.
- Behavior:
  - If `rel_path == "structure_map.md"`: return `True`.
  - `parts = rel_path.split("/")`
  - Return `len(parts) == 3 and parts[0] == "units" and parts[2] == "spec.md"`.
- Output: `bool`.

### `_extract_backtick_py_paths(text) -> list[str]`
- Inputs: `text: str`.
- Behavior:
  - `results = []`
  - For each `match` in `_BACKTICK_RE.finditer(text)`:
    - `path = match.group(1)`
    - If `_is_valid_py_path(path)`:
      - `results.append(path)`
  - Return `results`.
- Output: `list[str]` (raw, un-normalized paths).

### `_is_valid_py_path(path) -> bool`
- Inputs: `path: str`.
- Behavior:
  - If `not path.endswith(".py")`: return `False`.
  - If `path.startswith("/")`: return `False`.
  - If `".." in path`: return `False`.
  - For each `ch` in `(" ", "*", "<", ">")`:
    - If `ch in path`: return `False`.
  - Return `True`.
- Output: `bool`.

### `_spec_edges(meta_files) -> tuple[list[dict], list[str]]`
- Inputs: `meta_files: list[dict]` where each item is `{"rel_path": str, "text": str}`.
- Behavior:
  - `edges = []`
  - `declared = []`
  - For each `mf` in `meta_files`:
    - `rel_path = mf["rel_path"]`
    - If `not _is_spec_file(rel_path)`: `continue`
    - For each `raw_path` in `_extract_backtick_py_paths(mf["text"])`:
      - `norm = in_core.normalize_rel_path(raw_path)`
      - `declared.append(norm)`
      - `edges.append({"from": rel_path, "to": norm, "kind": "spec"})`
  - Return `(edges, declared)`.
- Output: `tuple[list[dict], list[str]]`.

### `_dedupe_and_sort(raw_edges, declared_files) -> dict`
- Inputs: `raw_edges: list[dict]`, `declared_files: list[str]`.
- Behavior:
  - `seen = set()`
  - `unique_edges = []`
  - For each `e` in `raw_edges`:
    - `key = (e["from"], e["to"], e["kind"])`
    - If `key not in seen`:
      - `seen.add(key)`
      - `unique_edges.append(e)`
  - `unique_edges.sort(key=lambda e: (e["from"], e["to"], e["kind"]))`
  - `unique_declared = sorted(set(declared_files))`
  - Return `{"raw_edges": unique_edges, "declared_files": unique_declared}`.
- Output: `{"raw_edges": list[dict], "declared_files": list[str]}`.

## Error Handling
- `extract_python_links`: raises `ValueError` if `ast_cache` is not a `dict` or `meta_files` is not a `list`.
- `extract_python_links_from_sources`: raises `ValueError` if `code_files` is not a `list` or `meta_files` is not a `list`.
- All other helpers assume validated inputs and do not raise.
- `_spec_edges` assumes each `meta_files` item has `"rel_path"` and `"text"` keys; missing keys propagate `KeyError`.
- `_dedupe_and_sort` assumes each edge dict has `"from"`, `"to"`, `"kind"` keys.
