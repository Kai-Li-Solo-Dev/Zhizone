# Design: py_env

## Non-Goals
- No filesystem, network, subprocess, or `os`/`pathlib` I/O (HD-02).
- Never store or return `"value"` or `"secret"` keys.
- No `zhizone.system` imports.
- No parsing of `.env` right-hand values beyond discarding them.

## File Scope
- `zhizone/supply/python/py_env.py` only.
- Imports allowed: `ast`, `re`, `typing` (stdlib), `from zhizone.core import in_core`, `from zhizone.supply.python import py_map`.

## Constants
- `WANTED_PATTERNS: tuple[str, ...] = (".env", ".env.example", ".env.*")`
- `_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")` (private)

## Function List Lock

### `extract_python_env(ast_cache: dict[str, ast.Module], meta_files: list[dict]) -> list[dict]`
- Validate: if `not isinstance(ast_cache, dict)` raise `ValueError("ast_cache must be a dict")`.
- Validate: if `not isinstance(meta_files, list)` raise `ValueError("meta_files must be a list")`.
- Compute `signals = _collect_ast_signals(ast_cache) + _collect_meta_signals(meta_files)`.
- Return `_dedupe_and_sort(signals)`.
- Output dicts contain ONLY `"kind"`, `"source"`, and (for `"required"`/`"provided"`) `"key"`.

### `extract_python_env_from_sources(code_files: list[dict], meta_files: list[dict]) -> list[dict]`
- Validate: if `not isinstance(code_files, list)` raise `ValueError("code_files must be a list")`.
- Validate: if `not isinstance(meta_files, list)` raise `ValueError("meta_files must be a list")`.
- Call `ast_cache = py_map.extract_python_map(code_files)["ast_cache"]`.
- Return `extract_python_env(ast_cache, meta_files)`.

### `_collect_ast_signals(ast_cache: dict[str, ast.Module]) -> list[dict]`
- `signals: list[dict] = []`.
- Iterate `for rel_path, tree in sorted(_valid_ast_items(ast_cache), key=lambda kv: kv[0])`.
- For each `node in ast.walk(tree)`: call `sig = _node_signal(node, rel_path)`; if `sig is not None`, `signals.append(sig)`.
- Return `signals`.

### `_valid_ast_items(ast_cache: dict) -> list[tuple[str, ast.AST]]`
- Return `[(k, v) for k, v in ast_cache.items() if isinstance(k, str) and isinstance(v, ast.AST)]`.

### `_node_signal(node: ast.AST, rel_path: str) -> dict | None`
- If `isinstance(node, ast.Call) and _is_env_call(node)`: return `_extract_call_signal(node, rel_path)`.
- If `_is_environ_subscript(node)`: return `_extract_subscript_signal(node, rel_path)`.
- Return `None`.

### `_is_env_call(node: ast.Call) -> bool`
- `func = node.func`.
- If `not isinstance(func, ast.Attribute)`: return `False`.
- If `func.attr == "getenv"`: return `_is_os_name(func.value)`.
- If `func.attr in ("get", "pop")`: return `_is_os_environ(func.value)`.
- Return `False`.

### `_is_os_environ(node: ast.AST) -> bool`
- If `not isinstance(node, ast.Attribute)`: return `False`.
- If `node.attr != "environ"`: return `False`.
- Return `_is_os_name(node.value)`.

### `_is_os_name(node: ast.AST) -> bool`
- Return `isinstance(node, ast.Name) and node.id == "os"`.

### `_is_environ_subscript(node: ast.AST) -> bool`
- If `not isinstance(node, ast.Subscript)`: return `False`.
- If `not isinstance(node.ctx, ast.Load)`: return `False`.
- Return `_is_os_environ(node.value)`.

### `_extract_call_signal(node: ast.Call, rel_path: str) -> dict`
- If `node.args`:
  - `first = node.args[0]`.
  - If `isinstance(first, ast.Constant) and isinstance(first.value, str)`:
    - `key = first.value.strip()`.
    - If `key`: return `{"kind": "required", "key": key, "source": rel_path}`.
- Return `{"kind": "dynamic", "source": rel_path}`.

### `_extract_subscript_signal(node: ast.Subscript, rel_path: str) -> dict`
- `sl = node.slice`.
- If `isinstance(sl, ast.Constant) and isinstance(sl.value, str)`:
  - `key = sl.value.strip()`.
  - If `key`: return `{"kind": "required", "key": key, "source": rel_path}`.
- Return `{"kind": "dynamic", "source": rel_path}`.

### `_collect_meta_signals(meta_files: list[dict]) -> list[dict]`
- `signals: list[dict] = []`.
- For `item in meta_files`: `signals.extend(_meta_item_signals(item))`.
- Return `signals`.

### `_meta_item_signals(item: dict) -> list[dict]`
- If `not isinstance(item, dict)`: return `[]`.
- `rel_path = item.get("rel_path", "")`.
- `text = item.get("text", "")`.
- If `not isinstance(rel_path, str) or not isinstance(text, str)`: return `[]`.
- If `not _is_env_file(rel_path)`: return `[]`.
- `source = in_core.normalize_rel_path(rel_path)`.
- `signals: list[dict] = []`.
- For `line in text.splitlines()`:
  - `key = _parse_env_line(line)`.
  - If `key is not None`: `signals.append({"kind": "provided", "key": key, "source": source})`.
- Return `signals`.

### `_is_env_file(rel_path: str) -> bool`
- `base = rel_path.rsplit("/", 1)[-1]`.
- Return `base == ".env" or base.startswith(".env.")`.

### `_parse_env_line(line: str) -> str | None`
- `stripped = line.strip()`.
- If `not stripped or stripped.startswith("#")`: return `None`.
- If `stripped.startswith("export ")`: `stripped = stripped[len("export "):]`.
- If `"=" not in stripped`: return `None`.
- `key = stripped.split("=", 1)[0].strip()`.
- If `not _ENV_KEY_RE.match(key)`: return `None`.
- Return `key`.

### `_dedupe_and_sort(signals: list[dict]) -> list[dict]`
- `seen: set[tuple] = set()`.
- `result: list[dict] = []`.
- For `sig in signals`:
  - `key = (sig["kind"], sig.get("key", ""), sig["source"])`.
  - If `key in seen`: `continue`.
  - `seen.add(key)`.
  - `result.append(sig)`.
- `result.sort(key=lambda s: (s["kind"], s.get("key", ""), s["source"]))`.
- Return `result`.

## Error Handling
- `extract_python_env`: raises `ValueError` if `ast_cache` is not `dict` or `meta_files` is not `list`.
- `extract_python_env_from_sources`: raises `ValueError` if `code_files` is not `list` or `meta_files` is not `list`.
- Non-dict items in `meta_files` are skipped silently.
- Non-str keys or non-`ast.AST` values in `ast_cache` are skipped silently.
- Malformed `.env` lines (empty, comment, no `=`, invalid key) are skipped silently.
