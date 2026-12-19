# Unit Design: `env_core`

- **Unit**: `env_core` (Zone 1 — Core Unit #4 in DAG)
- **File Scope**: `zhizone/core/env_core.py` (single file; no other files created or modified)
- **Language & Runtime**: Python 3.12+ (pure stdlib `typing` only; zero I/O)
- **Imports**: `from typing import Any` and `from zhizone.core.in_core import normalize_rel_path` (no `zhizone.core.link_core` import needed because `link_graph` structural validation is self-contained)
- **Complexity & Line Bounds**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Non-Goals

- Zero filesystem, environment, or subprocess I/O (`os`, `pathlib`, `ast`, `subprocess` are strictly forbidden).
- Never imports System (`zhizone.system.*`) or Supply (`zhizone.supply.*`) modules.
- Never parses `.env` files, YAML/TOML configs, or Python ASTs (delegated to Supply Units such as `py_env`).
- Never stores, logs, returns, or accepts raw secret values (`"value"` or `"secret"` keys fail closed with `ValueError`).
- Never returns Python tuples from any public function; all public return values are plain JSON-serializable `dict`/`list`/primitives.

## Module Constants

- `SIGNAL_KINDS: tuple[str, ...] = ("required", "provided", "dynamic")`
- `FORBIDDEN_SIGNAL_KEYS: frozenset[str] = frozenset({"value", "secret"})`

## Function List Lock

1. `_extract_nonempty_key(raw_signal: dict[str, Any]) -> str` (`private`)
   - Bounds: `CC <= 3`, `nesting <= 1`, `lines <= 5`
   - Contract: Reads `raw_signal.get("key")`; raises `ValueError` if not a `str` or if `key.strip()` is empty; returns `key.strip()`.

2. `validate_signal(raw_signal: Any) -> dict[str, str]` (`public`, `SPEC-ENV-01`)
   - Bounds: `CC <= 5`, `nesting <= 1`, `lines <= 15`
   - Contract:
     - Validates `raw_signal` is a `dict`; otherwise raises `ValueError`.
     - Zero-secret fail-closed guard: raises `ValueError` if `FORBIDDEN_SIGNAL_KEYS` intersects `raw_signal` keys (`"value"` or `"secret"` present, regardless of value).
     - Validates `kind = raw_signal.get("kind")` is in `SIGNAL_KINDS`; otherwise raises `ValueError`.
     - Normalizes `source = normalize_rel_path(raw_signal.get("source"))` (propagates `ValueError` on invalid paths).
     - If `kind == "dynamic"`, returns `{"kind": "dynamic", "source": norm_source}`.
     - Otherwise (`"required"` or `"provided"`), returns `{"kind": str(kind), "key": _extract_nonempty_key(raw_signal), "source": norm_source}`.

3. `_validate_link_graph(link_graph: Any) -> None` (`private`)
   - Bounds: `CC <= 4`, `nesting <= 1`, `lines <= 7`
   - Contract: Validates `link_graph` is a `dict` with `list` values under `"edges"` and `"opaque_edges"`; otherwise raises `ValueError`.

4. `_collect_signals(raw_signals: list[Any]) -> tuple[set[str], set[str], int]` (`private`)
   - Bounds: `CC <= 4`, `nesting <= 2`, `lines <= 13`
   - Contract: Validates each element via `validate_signal`; partitions `"required"` keys into a `set[str]`, `"provided"` keys into a `set[str]`, and counts `"dynamic"` signals.

5. `reconcile_env_signals(link_graph: Any, raw_signals: Any) -> dict[str, Any]` (`public`, `SPEC-ENV-02`)
   - Bounds: `CC <= 4`, `nesting <= 1`, `lines <= 14`
   - Contract:
     - Calls `_validate_link_graph(link_graph)` and validates `isinstance(raw_signals, list)` (else `ValueError`).
     - Calls `_collect_signals(raw_signals)` to obtain `(required, provided, dynamic_count)`.
     - Computes `missing = sorted(required - provided) if provided else []` and `unused = sorted(provided - required) if provided else []`.
     - Returns plain JSON-serializable dict:
       `{"required_keys": sorted(required), "provided_keys": sorted(provided), "missing_keys": missing, "unused_keys": unused, "dynamic_env_count": dynamic_count}`.

6. `_validate_str_list(items: Any, field_name: str) -> list[str]` (`private`)
   - Bounds: `CC <= 4`, `nesting <= 2`, `lines <= 7`
   - Contract: Validates `items` is a `list` and every element is a `str`; otherwise raises `ValueError`.

7. `filter_runtime_env_keys(runtime_keys: Any, env_report: Any) -> list[str]` (`public`, `SPEC-ENV-03`)
   - Bounds: `CC <= 4`, `nesting <= 1`, `lines <= 7`
   - Contract:
     - Validates `runtime_keys` via `_validate_str_list(runtime_keys, "runtime_keys")`.
     - Validates `isinstance(env_report, dict)` (else `ValueError`) and validates `env_report.get("required_keys")` via `_validate_str_list(..., "required_keys")`.
     - Strips each key in `runtime_keys`, retains only those present in `set(env_report["required_keys"])`, deduplicates, and returns `sorted(matched)` as `list[str]`.
