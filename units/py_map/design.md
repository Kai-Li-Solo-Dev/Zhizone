# Design: `py_map` (Revised after KP3 failure)

- **Unit**: `py_map`
- **Target Module**: `zhizone/supply/python/py_map.py`
- **Dependencies**: `from zhizone.core import in_core`
- **Stdlib only**: `ast`, `hashlib` (no filesystem/network/subprocess I/O; no `zhizone.system` imports)
- **Complexity ceiling**: every function `CC <= 5`, `nesting <= 2`, `non-empty lines <= 20`

## Constants

```python
WANTED_PATTERNS: tuple[str, ...] = ()
CONTROL_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.Return,
    ast.Raise,
    ast.Match,
)
```

## CRITICAL: EXACT `raw_nodes` 5-key dict schemas

Every node appended to `raw_nodes` MUST use exactly these 5 keys and no others.

- **Module node**:
  `{"node_id": f"{rel_path}::<module>", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::<module>#top": top_hash}}`
- **Class node**:
  `{"node_id": f"{rel_path}::{cls.name}", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::{cls.name}#class": cls_hash}}`
- **Function/Method node**:
  `{"node_id": fid, "file": rel_path, "is_test": is_test, "zoom": 3, "spots": spots}`
  where `fid = f"{rel_path}::{qual}"` and `spots = {f"{fid}#entry": _hash_function(fn), **control_spots}`.

## Function Implementations

### `hash_ast_text(text: str) -> str`

Reject non-`str` with `ValueError`. Return deterministic 12-char lowercase SHA-256 hex digest of UTF-8 text.

```python
def hash_ast_text(text):
    if not isinstance(text, str):
        raise ValueError("text must be str")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
```

### `_strip_docstring(body)`

Return `body[1:]` when the first statement is a string-literal `ast.Expr`; otherwise return `body`.

```python
def _strip_docstring(body):
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        return body[1:]
    return body
```

### `_hash_function(fn)`

Exact formula: temporarily replace `fn.body` with non-control statements `[s for s in _strip_docstring(original) if not isinstance(s, CONTROL_NODES)]`, then hash `ast.dump(fn, include_attributes=False)` via `hash_ast_text`, restoring `fn.body` in `finally`. This partitions `#entry` (signature, defaults, annotations, returns, decorators, and non-control statements) cleanly from `#kind_n` control spots so editing an unexecuted DARK control branch does not invalidate `#entry`.

```python
def _hash_function(fn):
    original = fn.body
    fn.body = [s for s in _strip_docstring(original) if not isinstance(s, CONTROL_NODES)]
    try:
        return hash_ast_text(ast.dump(fn, include_attributes=False))
    finally:
        fn.body = original
```

### `_hash_class(cls)`

Exact formula: temporarily replace `cls.body` with non-method statements from `_strip_docstring(cls.body)`, then hash `ast.dump(cls, include_attributes=False)` via `hash_ast_text`, restoring `cls.body` in `finally`.

```python
def _hash_class(cls):
    original = cls.body
    cls.body = [s for s in _strip_docstring(original) if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
    try:
        return hash_ast_text(ast.dump(cls, include_attributes=False))
    finally:
        cls.body = original
```

### `_collect_control_spots(fn, fid, rel_path, line_index)`

Iteratively walk `fn.body` using a stack. Skip nested `FunctionDef`/`AsyncFunctionDef`/`ClassDef` entirely. For each node in `CONTROL_NODES`, compute `kind = type(node).__name__.lower()`, increment per-kind counter starting at 1, create `spot_id = f"{fid}#{kind}_{n}"`, store `spots[spot_id] = hash_ast_text(ast.dump(node, include_attributes=False))`, and map node lines to `spot_id` via `_map_node_lines`. Return `spots`.

```python
def _collect_control_spots(fn, fid, rel_path, line_index):
    spots = {}
    counts = {}
    stack = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, CONTROL_NODES):
            kind = type(node).__name__.lower()
            counts[kind] = counts.get(kind, 0) + 1
            spot_id = f"{fid}#{kind}_{counts[kind]}"
            spots[spot_id] = hash_ast_text(ast.dump(node, include_attributes=False))
            _map_node_lines(line_index, rel_path, spot_id, node)
        stack.extend(ast.iter_child_nodes(node))
    return spots
```

### `_parse_py_file(file_info)`

Return `(rel_path, tree)` for valid `.py` dict entries; otherwise return `None`. Check `isinstance(file_info, dict)`, `file_info.get("ext") == ".py"`, `rel_path` and `text` are `str`, and catch `SyntaxError` from `ast.parse(text)`.

```python
def _parse_py_file(file_info):
    if not isinstance(file_info, dict):
        return None
    if file_info.get("ext") != ".py":
        return None
    rel_path = file_info.get("rel_path")
    text = file_info.get("text")
    if not isinstance(rel_path, str) or not isinstance(text, str):
        return None
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    return (rel_path, tree)
```

### `_map_node_lines(line_index, rel_path, spot_id, node)`

Map every line from `node.lineno` through `node.end_lineno` (or `start` when `end_lineno` is missing) to `spot_id` using key `f"{rel_path}:{ln}"`.

```python
def _map_node_lines(line_index, rel_path, spot_id, node):
    start = getattr(node, "lineno", None)
    if start is None:
        return
    end = getattr(node, "end_lineno", None) or start
    for ln in range(start, end + 1):
        line_index[f"{rel_path}:{ln}"] = spot_id
```

### `_emit_module_top(rel_path, is_test, body, raw_nodes, line_index)`

`top = [s for s in body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]` — this INCLUDES `Import` and `ImportFrom`. If `top` is non-empty, compute `top_hash = hash_ast_text(ast.dump(ast.Module(body=top, type_ignores=[]), include_attributes=False))`, append the exact module node schema, and map each `stmt` in `top` to `f"{rel_path}::<module>#top"`.

**Exact module node schema (verbatim):**
`{"node_id": f"{rel_path}::<module>", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::<module>#top": top_hash}}`

```python
def _emit_module_top(rel_path, is_test, body, raw_nodes, line_index):
    top = [s for s in body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if not top:
        return
    top_hash = hash_ast_text(ast.dump(ast.Module(body=top, type_ignores=[]), include_attributes=False))
    raw_nodes.append({"node_id": f"{rel_path}::<module>", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::<module>#top": top_hash}})
    for stmt in top:
        _map_node_lines(line_index, rel_path, f"{rel_path}::<module>#top", stmt)
```

### `_emit_class_node(rel_path, is_test, cls, raw_nodes, line_index)`

Compute `cls_hash = _hash_class(cls)`. Append the exact class node schema. Map `cls.lineno` to `f"{rel_path}::{cls.name}#class"`. For each non-method statement in `_strip_docstring(cls.body)`, call `_map_node_lines` to the class spot. Then for each direct method `(ast.FunctionDef, ast.AsyncFunctionDef)` in `cls.body`, call `_emit_function_node(rel_path, is_test, f"{cls.name}.{child.name}", child, raw_nodes, line_index)`.

**Exact class node schema (verbatim):**
`{"node_id": f"{rel_path}::{cls.name}", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::{cls.name}#class": cls_hash}}`

```python
def _emit_class_node(rel_path, is_test, cls, raw_nodes, line_index):
    cls_hash = _hash_class(cls)
    class_spot_id = f"{rel_path}::{cls.name}#class"
    raw_nodes.append({"node_id": f"{rel_path}::{cls.name}", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::{cls.name}#class": cls_hash}})
    line_index[f"{rel_path}:{cls.lineno}"] = class_spot_id
    for stmt in _strip_docstring(cls.body):
        if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _map_node_lines(line_index, rel_path, class_spot_id, stmt)
    for child in cls.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _emit_function_node(rel_path, is_test, f"{cls.name}.{child.name}", child, raw_nodes, line_index)
```

### `_emit_function_node(rel_path, is_test, qual, fn, raw_nodes, line_index)`

Set `fid = f"{rel_path}::{qual}"` and `entry_id = f"{fid}#entry"`. Map `fn` lines to `entry_id` first. Then collect control spots via `_collect_control_spots(fn, fid, rel_path, line_index)` (which overwrites control lines with control spot ids). Build `spots = {f"{fid}#entry": _hash_function(fn), **control_spots}`. Append the exact function node schema.

**Exact function/method node schema (verbatim):**
`{"node_id": fid, "file": rel_path, "is_test": is_test, "zoom": 3, "spots": spots}`

```python
def _emit_function_node(rel_path, is_test, qual, fn, raw_nodes, line_index):
    fid = f"{rel_path}::{qual}"
    entry_id = f"{fid}#entry"
    _map_node_lines(line_index, rel_path, entry_id, fn)
    control_spots = _collect_control_spots(fn, fid, rel_path, line_index)
    spots = {f"{fid}#entry": _hash_function(fn), **control_spots}
    raw_nodes.append({"node_id": fid, "file": rel_path, "is_test": is_test, "zoom": 3, "spots": spots})
```

### `_emit_file_nodes(rel_path, tree, raw_nodes, line_index)`

Set `is_test = in_core.is_test_path(rel_path)`, `body = _strip_docstring(tree.body)`, call `_emit_module_top(rel_path, is_test, body, raw_nodes, line_index)`, then loop `tree.body`: call `_emit_class_node` for `ast.ClassDef`, and `_emit_function_node(rel_path, is_test, node.name, node, raw_nodes, line_index)` for top-level `ast.FunctionDef`/`ast.AsyncFunctionDef`.

```python
def _emit_file_nodes(rel_path, tree, raw_nodes, line_index):
    is_test = in_core.is_test_path(rel_path)
    body = _strip_docstring(tree.body)
    _emit_module_top(rel_path, is_test, body, raw_nodes, line_index)
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            _emit_class_node(rel_path, is_test, node, raw_nodes, line_index)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _emit_function_node(rel_path, is_test, node.name, node, raw_nodes, line_index)
```

### `extract_python_map(code_files: list[dict]) -> dict`

Reject non-list `code_files` with `ValueError`. For each `file_info`, call `_parse_py_file`; skip `None`. Store `ast_cache[rel_path] = tree` and call `_emit_file_nodes`. Return `{"raw_nodes": raw_nodes, "line_index": line_index, "ast_cache": ast_cache}`.

```python
def extract_python_map(code_files):
    if not isinstance(code_files, list):
        raise ValueError("code_files must be list")
    raw_nodes = []
    line_index = {}
    ast_cache = {}
    for file_info in code_files:
        parsed = _parse_py_file(file_info)
        if parsed is None:
            continue
        rel_path, tree = parsed
        ast_cache[rel_path] = tree
        _emit_file_nodes(rel_path, tree, raw_nodes, line_index)
    return {"raw_nodes": raw_nodes, "line_index": line_index, "ast_cache": ast_cache}
```

### `extract_python_nodes_only(code_files: list[dict]) -> dict`

Call `extract_python_map(code_files)` and return strictly JSON-serializable `{"raw_nodes": raw_nodes, "line_index": line_index, "parsed_files": sorted(ast_cache.keys())}`.

```python
def extract_python_nodes_only(code_files):
    result = extract_python_map(code_files)
    return {"raw_nodes": result["raw_nodes"], "line_index": result["line_index"], "parsed_files": sorted(result["ast_cache"].keys())}
```

## Boundaries

- Zero filesystem I/O, zero `os`/`pathlib`/`subprocess`, zero `zhizone.system` imports.
- Does NOT compute Zoom-0 hashes for non-Python files.
- Do not add extra keys to any `raw_nodes` dict.
- Do not emit nested functions/classes as separate nodes; `_collect_control_spots` skips nested definitions.
