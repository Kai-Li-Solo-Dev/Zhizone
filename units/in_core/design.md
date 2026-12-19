# Unit Design: `in_core`

- **Unit**: `in_core` (Zone 1 — Core Unit #1 in DAG)
- **Target Module**: `zhizone/core/in_core.py`
- **Language**: Python 3.12+ (pure stdlib only; `from collections.abc import Iterable` and `from typing import Any` only)
- **Complexity Ceilings**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function
- **Related Decisions**: `HD-01` (generic Supply-declared `meta_files`, no hardcoded filenames), `HD-05` (canonical `CHECK_STATUSES` priority order), `HD-06` (`FAILED_AT_LOCK` and `MOCK_CUT` in `LOCK_STATUSES`)

---

## File Scope

- **Allowed**: `zhizone/core/in_core.py`
- **Forbidden**: Any other file in `src/`, `tests/`, or other `units/`.

---

## Non-Goals

- Zero filesystem, network, environment, or subprocess I/O. Never import `os`, `pathlib`, `ast`, `subprocess`, `json`, or any System/Supply module.
- Never hardcode `.env`, `spec.md`, `cases.json`, or any other filename whitelist for `meta_files` (`HD-01`).
- Does not compute content hashes, parse Python ASTs, or resolve call graphs (belongs to `map_core` / `py_map`).
- Does not execute tests or mutate `lock.json` on disk (belongs to `py_probe` / `repo_io` / `cli`).

---

## Module-Level Constants

```python
LOCK_SCHEMA_VERSION: str = "1.0.0"

LOCK_STATUSES: tuple[str, ...] = (
    "SEALED",
    "UNLINKED",
    "FAILED_AT_LOCK",
    "MOCK_CUT",
)

CHECK_STATUSES: tuple[str, ...] = (
    "NO_LOCK",
    "BROKEN_LINE",
    "DARK_MODIFIED",
    "CLEAN",
)

DEFAULT_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "dist",
        "build",
        ".pytest_cache",
        "prototype",
        ".zhiyi",
        ".zhizone",
        "units",
        "examples",
        "benchmarks",
        "node_modules",
        "target",
    }
)
```

---

## Function List Lock

### Public Functions (6)

1. **`normalize_rel_path(path: str) -> str`** (`SPEC-IN-01`)
   - **Behavior**: Reject non-`str`, empty/whitespace-only strings, POSIX absolute paths (leading `/`), Windows drive-prefixed paths (`<alpha>:`), dot-only paths (e.g. `.` / `./`), and any `..` segment. Converts `\` to `/`, strips leading `./`, collapses redundant `/` and `.` segments, and returns the canonical `/`-joined relative path.
   - **Errors**: Raises `ValueError` on any invalid input.
   - **Budget**: `CC <= 4`, `nesting <= 1`, `lines <= 15`.

2. **`is_in_product_scope(rel_path: str, skip_dirs: Iterable[str] | None = None) -> bool`** (`SPEC-IN-02`)
   - **Behavior**: Normalizes `rel_path` via `normalize_rel_path`. Uses `DEFAULT_SKIP_DIRS` when `skip_dirs is None`, otherwise `set(skip_dirs)`. Returns `True` iff no path segment starts with `.` and no directory segment (`parts[:-1]`) is in the skip set.
   - **Errors**: Raises `ValueError` if `rel_path` is invalid (propagated from `normalize_rel_path`).
   - **Budget**: `CC <= 5`, `nesting <= 1`, `lines <= 12`.

3. **`is_test_path(rel_path: str) -> bool`** (`SPEC-IN-03`)
   - **Behavior**: Normalizes `rel_path` via `normalize_rel_path`. Returns `True` iff `parts[0] == "tests"` or basename (`parts[-1]`) starts with `"test_"` or ends with `"_test.py"`, else `False`.
   - **Errors**: Raises `ValueError` if `rel_path` is invalid.
   - **Budget**: `CC <= 3`, `nesting <= 0`, `lines <= 12`.

4. **`validate_file_record(record: Any) -> dict[str, str]`** (`SPEC-IN-04`)
   - **Behavior**: Verifies `record` is a `dict`, normalizes `record.get("rel_path")` via `normalize_rel_path`, verifies `ext` and `text` are `str`, lowercases `ext`, and returns a fresh canonical dict `{"rel_path": str, "ext": str, "text": str}` (dropping any extra keys without mutating the input).
   - **Errors**: Raises `ValueError` on non-dict or invalid field types/values.
   - **Budget**: `CC <= 4`, `nesting <= 1`, `lines <= 15`.

5. **`validate_lock_schema(old_lock: Any) -> dict[str, Any]`** (`SPEC-IN-05`)
   - **Behavior**: Fail-closed schema validation for an optional `LockFile`, returning a plain JSON-serializable dict `{"lock": dict | None, "error": str | None}`.
     - If `old_lock is None`: returns `{"lock": None, "error": None}`.
     - If not a `dict`: returns `{"lock": None, "error": "lock must be a dict"}`.
     - If `old_lock.get("schema_version") != "1.0.0"`: returns `{"lock": None, "error": "unsupported or missing lock schema_version"}`.
     - Validates `spots` (`list` of `[str, str, bool]` triples; `isinstance(item[2], bool)`) and `chains` (`dict[str, dict]` where each entry has `status in LOCK_STATUSES` and `spot_idxs` is a `list` of non-negative `int`s excluding `bool`).
     - On valid lock: returns `{"lock": old_lock, "error": None}`.
   - **Errors**: Never raises; always returns `{"lock": None, "error": "<error reason>"}` on invalid input.
   - **Deterministic Error Reasons**:
     - `"lock must be a dict"`
     - `"unsupported or missing lock schema_version"`
     - `"lock 'spots' must be a list"`
     - `"each spot must be [str, str, bool]"`
     - `"lock 'chains' must be a dict"`
     - `"invalid chain entry in lock 'chains'"`
   - **Budget**: `CC <= 6`, `nesting <= 1`, `lines <= 18`.

6. **`normalize_intake(code_files: list[dict[str, Any]], meta_files: list[dict[str, Any]], old_lock: Any = None, skip_dirs: Iterable[str] | None = None, read_errors: list[str] | None = None) -> dict[str, Any]`** (`SPEC-IN-06`, `HD-01`)
   - **Behavior**:
     - Validates each record in `code_files` via `validate_file_record` and filters by `is_in_product_scope(..., skip_dirs)`; counts dropped out-of-scope records in `dropped_code_count`.
     - Validates each record in `meta_files` via `validate_file_record` only (no filename whitelist and no Product Source Scope filtering, per `HD-01`).
     - Validates `old_lock` via `res = validate_lock_schema(old_lock)` and maps `res["lock"]` -> `"lock"` and `res["error"]` -> `"lock_error"`.
     - Preserves `read_errors` (defaulting to `[]` if `None`; rejecting non-list or empty/non-string items with `ValueError`) in `skipped_or_missing`.
     - Returns canonical `Intake` dict:
       ```python
       {
           "code_files": list[dict[str, str]],
           "meta_files": list[dict[str, str]],
           "dropped_code_count": int,
           "skipped_or_missing": list[str],
           "lock": dict[str, Any] | None,
           "lock_error": str | None,
       }
       ```
   - **Errors**: Raises `ValueError` for invalid `code_files`, `meta_files`, or `read_errors` structure/records. Never raises for invalid `old_lock` (fail-closed via `lock_error`).
   - **Budget**: `CC <= 1`, `nesting <= 0`, `lines <= 22`.

### Private Helpers (10)

7. **`_is_invalid_raw_path(cleaned: str) -> bool`**: Returns `True` if `cleaned` is whitespace-empty, starts with `/`, or starts with a Windows drive prefix `<alpha>:`. (`CC <= 5`, `nesting <= 1`, `lines <= 6`)
8. **`_split_rel_parts(cleaned: str) -> list[str]`**: Splits `cleaned` on `/`, raising `ValueError` on `".."` and dropping `""` and `"."`. (`CC <= 5`, `nesting <= 2`, `lines <= 10`)
9. **`_is_valid_spot(item: Any) -> bool`**: Checks `item` is a 3-element `list` `[str, str, bool]`. (`CC <= 5`, `nesting <= 1`, `lines <= 10`)
10. **`_validate_spots(spots: Any) -> str | None`**: Validates `spots` list and returns an error string or `None`. (`CC <= 4`, `nesting <= 2`, `lines <= 9`)
11. **`_is_valid_spot_idxs(idxs: Any) -> bool`**: Checks `idxs` is a `list` of non-negative `int`s (excluding `bool`). (`CC <= 6`, `nesting <= 2`, `lines <= 9`)
12. **`_is_valid_chain_entry(entry: Any) -> bool`**: Checks a chain dict has valid `status` in `LOCK_STATUSES` and valid `spot_idxs`. (`CC <= 3`, `nesting <= 1`, `lines <= 8`)
13. **`_validate_chains(chains: Any) -> str | None`**: Validates `chains` dict (`str` keys and valid chain entries) and returns an error string or `None`. (`CC <= 5`, `nesting <= 2`, `lines <= 9`)
14. **`_normalize_code_files(code_files: Any, skip_dirs: Iterable[str] | None) -> tuple[list[dict[str, str]], int]`**: Validates and filters `code_files`, returning `(kept, dropped_count)`. (`CC <= 4`, `nesting <= 2`, `lines <= 18`)
15. **`_normalize_meta_files(meta_files: Any) -> list[dict[str, str]]`**: Validates `meta_files` list without filename filtering (`HD-01`). (`CC <= 3`, `nesting <= 1`, `lines <= 6`)
16. **`_normalize_read_errors(read_errors: Any) -> list[str]`**: Validates optional `read_errors` list of non-empty strings. (`CC <= 6`, `nesting <= 2`, `lines <= 12`)
