# Unit Spec: `in_core`

- **Unit**: `in_core` (Zone 1 — Core Unit #1 in DAG)
- **Target Module**: `zhizone/core/in_core.py`
- **Language**: Python 3.12+ (pure stdlib only, zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`)
- **Dependencies**: None
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Goal
Provide the canonical input port for `zhizone`: normalize relative paths, enforce Product Source Scope filtering on `code_files`, validate Supply-declared `meta_files` generically without hardcoding filenames (`HD-01`), validate incoming `LockFile` schemas fail-closed, and expose canonical enum constants (`LOCK_STATUSES`, `CHECK_STATUSES`, `DEFAULT_SKIP_DIRS`).

## Numbered Requirements

- **SPEC-IN-01 (Canonical Path Normalization)**: Normalize a relative file path string by converting `\` to `/`, stripping leading `./`, and rejecting empty strings, non-strings, absolute paths (starting with `/` or Windows drive letters like `C:`), or parent traversal segments (`..`) with `ValueError`.
- **SPEC-IN-02 (Product Source Scope Filter)**: Given a normalized relative path and optional `skip_dirs` (defaulting to `DEFAULT_SKIP_DIRS`: `.git`, `__pycache__`, `.venv`, `venv`, `dist`, `build`, `.pytest_cache`, `prototype`, `.zhiyi`, `.zhizone`, `units`, `examples`, `benchmarks`, `node_modules`, `target`), return `True` if and only if no directory segment is in `skip_dirs` and no path segment starts with `.`.
- **SPEC-IN-03 (Test Path Classifier)**: Given a normalized relative path, return `True` if its first segment is `"tests"` or its basename starts with `"test_"` (or ends with `"_test.py"`), else `False`.
- **SPEC-IN-04 (File Record Validation)**: Validate a raw file record dict `{"rel_path": str, "ext": str, "text": str}` (normalizing `rel_path` via SPEC-IN-01, lowercasing `ext`, verifying `text` is a `str`). Reject non-dict records or invalid field types with `ValueError`.
- **SPEC-IN-05 (LockFile Schema Validation)**: Validate an optional `old_lock` dict fail-closed. Return a plain JSON-serializable dict `{"lock": dict | None, "error": str | None}` (never a tuple). If `old_lock is None`, return `{"lock": None, "error": None}`. If non-dict or `schema_version != "1.0.0"` or `spots` is not a `list` of `[str, str, bool]` triples or `chains` is not a `dict` whose values have valid `status` in `{"SEALED", "UNLINKED", "FAILED_AT_LOCK", "MOCK_CUT"}` and non-negative integer `spot_idxs` list (excluding `bool`), return `{"lock": None, "error": "<error reason>"}` without raising. Otherwise return `{"lock": old_lock, "error": None}`.
- **SPEC-IN-06 (Declarative Intake Normalization, `HD-01`)**: Given `(code_files, meta_files, old_lock=None, skip_dirs=None, read_errors=None)`:
  - Validate and filter `code_files` through SPEC-IN-04 and SPEC-IN-02, counting dropped out-of-scope paths in `dropped_code_count`.
  - Validate Supply-declared `meta_files` through SPEC-IN-04 WITHOUT hardcoding any filename whitelist (preserving all valid declared `meta_files`).
  - Validate `old_lock` via SPEC-IN-05 (`lock` + `lock_error`).
  - Preserve any `read_errors` (list of non-empty strings, defaulting to `[]`) honestly in `skipped_or_missing`.
  - Return canonical `Intake` dict: `{"code_files": [...], "meta_files": [...], "dropped_code_count": int, "skipped_or_missing": [...], "lock": dict | None, "lock_error": str | None}`.

## Boundaries & Non-Goals
- Zero filesystem, network, or subprocess I/O; never imports `os`, `pathlib`, `ast`, `subprocess`, or any System/Supply module.
- Never hardcodes `.env`, `spec.md`, or `cases.json` (those are declared by Supply Units per `HD-01`).
- Does NOT compute hashes or parse ASTs (belongs to `map_core` / `py_map`).
