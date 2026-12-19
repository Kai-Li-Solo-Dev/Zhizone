# Unit Spec: `env_core`

- **Unit**: `env_core` (Zone 1 — Core Unit #4 in DAG)
- **Target Module**: `zhizone/core/env_core.py`
- **Language**: Python 3.12+ (pure stdlib only, zero I/O, zero `ast`/`os`/`pathlib`/`subprocess`)
- **Dependencies**: `in_core` (`zhizone.core.in_core`), `link_core` (`zhizone.core.link_core`)
- **Complexity Ceiling**: `CC <= 6`, `nesting <= 3`, `non-empty lines <= 25` per function

## Goal
Reconcile Supply-extracted external `Signal` records (`required` vs `provided` vs `dynamic`), enforce fail-closed zero-secret-value retention, and filter runtime environment key reads against repository-relevant keys to eliminate volatile OS noise.

## Numbered Requirements

- **SPEC-ENV-01 (Signal Validation & Zero-Secret Enforcement)**: Validate a single raw signal dict with `kind` in `SIGNAL_KINDS = ("required", "provided", "dynamic")` and `source` (normalized via `in_core.normalize_rel_path`).
  - **Zero-secret fail-closed rule**: If `"value"` or `"secret"` appears as a key in the raw signal dict, MUST raise `ValueError` (Supply Units must never pass raw secret values into Core).
  - When `kind` is `"required"` or `"provided"`, `"key"` must be a non-empty trimmed string; return `{"kind": kind, "key": trimmed_key, "source": norm_source}`.
  - When `kind` is `"dynamic"`, return `{"kind": "dynamic", "source": norm_source}` (no `"key"` required).
  - Any non-dict or invalid field MUST raise `ValueError`.
- **SPEC-ENV-02 (Signal Reconciliation)**: Given `(link_graph, raw_signals)`:
  - Validate `link_graph` is a `dict` containing `list`s under `"edges"` and `"opaque_edges"`, and `raw_signals` is a `list` (else `ValueError`).
  - Validate every signal via SPEC-ENV-01.
  - Collect sorted unique `required_keys`, sorted unique `provided_keys`, and `dynamic_env_count` (count of `"dynamic"` signals).
  - When `provided_keys` is non-empty, compute sorted `missing_keys` (`required - provided`) and sorted `unused_keys` (`provided - required`); when `provided_keys` is empty, both `missing_keys` and `unused_keys` are `[]`.
  - Return plain JSON-serializable dict: `{"required_keys": [...], "provided_keys": [...], "missing_keys": [...], "unused_keys": [...], "dynamic_env_count": int}`.
- **SPEC-ENV-03 (Runtime Env Noise Filter)**: Given `(runtime_keys, env_report)`:
  - Validate `runtime_keys` is a `list` of strings and `env_report` is a `dict` containing a `list` of strings under `"required_keys"` (else `ValueError`).
  - Return a sorted, deduplicated `list[str]` containing only keys from `runtime_keys` (trimmed) that are present in `env_report["required_keys"]`, stripping all unrelated OS env noise.

## Boundaries & Non-Goals
- Zero I/O, zero `os`/`pathlib`/`ast`/`subprocess`, never imports System or Supply modules.
- Never parses `.env` files, YAML, or Python ASTs (belongs to `py_env` / Supply Units).
- Never stores, logs, or accepts raw secret values.
- All public functions return plain JSON-serializable dicts/lists/primitives (never Python tuples).
