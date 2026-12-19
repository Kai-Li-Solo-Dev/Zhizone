# Unit Spec: `py_env`

- **Zone**: Zone 3 — Python Supply Unit (`zhizone/supply/python/py_env.py`)
- **Dependencies**: Python stdlib (`ast`, `re`, `typing`), `zhizone.core.in_core`, `zhizone.supply.python.py_map`
- **Forbidden**: No `zhizone.system` imports, no filesystem/network/subprocess/`os`/`pathlib` I/O (`HD-02`), NEVER retain or return secret/env values.

## Public Contract

### `WANTED_PATTERNS: tuple[str, ...]`
- **SPEC-PYENV-01**: Exact value `(".env", ".env.example", ".env.*")` so `cli` / `repo_io` fetch `.env` files declaratively (`HD-01`).

### `extract_python_env(ast_cache: dict[str, ast.Module], meta_files: list[dict]) -> list[dict]`
- **SPEC-PYENV-02**: Validate inputs: raise `ValueError` if `ast_cache` is not a `dict` or `meta_files` is not a `list`.
- **SPEC-PYENV-03**: For each `(rel_path, tree)` in sorted `ast_cache` items (skipping non-`str` keys or non-`ast.AST` values):
  - Detect `ast.Call` matching `os.getenv(...)`, `os.environ.get(...)`, or `os.environ.pop(...)`:
    - If `args` is non-empty and `args[0]` is a non-empty stripped string `ast.Constant`: emit `{"kind": "required", "key": key, "source": rel_path}`.
    - Otherwise (missing/non-constant/empty arg): emit `{"kind": "dynamic", "source": rel_path}`.
  - Detect `ast.Subscript` with `isinstance(node.ctx, ast.Load)` whose `value` is `os.environ`:
    - If `node.slice` is a non-empty stripped string `ast.Constant`: emit `{"kind": "required", "key": key, "source": rel_path}`.
    - Otherwise: emit `{"kind": "dynamic", "source": rel_path}`.
- **SPEC-PYENV-04**: For each item in `meta_files` (dict with `rel_path` and `text` strings) whose filename (last path segment after `/`) is `".env"` or starts with `".env."`:
  - For each line in `text.splitlines()`, strip whitespace, skip empty lines or lines starting with `"#"`.
  - Strip optional leading `"export "` prefix; if `"="` is present, take stripped left side as `key` (discard right-hand value completely — NEVER store `"value"` or `"secret"`).
  - If `key` matches `^[A-Za-z_][A-Za-z0-9_]*$`, emit `{"kind": "provided", "key": key, "source": norm_rel_path}` (where `norm_rel_path = in_core.normalize_rel_path(rel_path)`).
- **SPEC-PYENV-05**: Deduplicate and deterministically sort signals by `(s["kind"], s.get("key", ""), s["source"])`. Returned dicts MUST contain ONLY `"kind"`, `"source"`, and (for `"required"`/`"provided"`) `"key"` — never `"value"` or `"secret"`.

### `extract_python_env_from_sources(code_files: list[dict], meta_files: list[dict]) -> list[dict]`
- **SPEC-PYENV-06**: JSON-serializable helper for blind testing: validate `code_files` and `meta_files` are `list`s (else raise `ValueError`), call `py_map.extract_python_map(code_files)["ast_cache"]`, and return `extract_python_env(ast_cache, meta_files)`.
