# Zhizone v0.1.0 Structure Map (6 Core + 2 System + 4 Python Supply)

## 0. Usage

- **Who**:
  1. **External Python developers (Mode 1 — Retrofit)**: Existing Python repos with `pytest` or `unittest` who want fast incremental checks without rewriting tests.
  2. **Zhiyi users / Maintainers (Mode 2 — Native)**: Repos using `structure_map.md`, `units/*/spec.md`, and `cases.json` that want one unified deterministic engine (`source="zhizone"`, `schema_version="1.0.0"`, exit codes `0/1/2/3`) replacing four disconnected tools (`map`, `link`, `env`, `line`).
- **When / Why (3-Command Simple UX)**:
  - `zhizone lock`: Run tests **once** to observe Start-to-End chains and seal `.zhizone/lock.json`.
  - `zhizone check`: Fast static structural gate (`0` test runs) reporting exact `BROKEN_LINE`, `UNLINKED`, and `DARK_MODIFIED` items. Add `--run` (`zhizone check --run`) to re-run **only** `broken + unlinked` tests via `cli -> py_probe` and auto-reseal `lock.json` returning exit `0` if all pass (`HD-04`). Optional `--only map|link|env` inspects a single stage.
  - `zhizone status`: Concise 3–5 line human summary (or `--json`) of sealed, dark, unlinked, and env status.
- **Scale & Bounds**:
  - Single-machine local/CI repos (~1–500 source files, ~1–1,000 tests).
  - Static `check` target `< 1s` per repo; probe `--timeout` is user-adjustable (default `120s`, never hardcoded `25s`).
  - Zero third-party runtime dependencies (`Python >= 3.12` stdlib only); all 6 Core units obey `CC <= 6`, `nesting <= 3`, `<= 25` non-empty lines/fn, zero I/O.
- **Ranked Values**: (1) Human & AI simplicity & maintainability (preset stable Core + System, 3-command CLI), (2) Honesty / fail-closed (no fake greens, no silent drops), (3) Speed (`0` test runs on clean edits), (4) Adjustability outside Core (swappable Supply Units & optional `zhizone.toml` / CLI overrides).
- **Out of Scope (v0.1.0)**: Web framework route extractors (`FastAPI`/`Django`/`Flask`), `pydantic-settings`, `Celery`, non-Python AST readers (`Rust`/`TS`/`Go` use universal Zoom-0 file-hash fallback in `map_core`), grandchild-process `sys.monitoring` injection (tracing subprocesses spawned *inside* user tests), auto-editing user code.

---

## 1. Reference Structure

Concept-level reference (chosen for "preset stable Core/System + adjustable external Supply + content-addressed incremental locking"):
1. **LLVM (Multi-Frontend → Single Stable IR → Linear Passes)**: Isolates all language/tool syntax in outer Frontends (`Supply Units`); middle-end passes (`6 Core`) operate only on one tiny plain-dict IR. *Rejected*: SSA registers, dynamic pass managers, 50 optimization passes.
2. **Bazel / Salsa (Content-Addressed Incremental Cache)**: Locks normalized content hashes (not line numbers/timestamps), skipping execution when hashes match and re-running only affected targets on change. *Rejected*: Starlark `BUILD` file maintenance tax.
3. **Hexagonal Architecture (Fixed Port, Swappable Adapter)**: Locks pure domain Core + explicit Port schemas (`in_core` / `out_core`); outer System (OS/IO) and Supply (language translators) are swappable without modifying Core. *Rejected*: deep OOP interface/factory hierarchies.

---

## 2. Current Structure

- **Prior state**: Four separate standalone repos (`zhiyimap`, `zhiyilink` in Rust, `zhiyienv`, `zhiyiline`), each with its own filesystem walker, AST scanner, env handler, CLI, and Zhiyi bridge — causing duplicated I/O, split languages, and disconnected signals.
- **Step 0 Disposable Prototype (`prototype/v3/`, discarded from production)**: Validated the 3-zone split (`6 Core` ~200 LOC zero-I/O + `2 System` + `4 Python Supply`) across **12 local repos** (`zhiyimap`: 370 `pytest` tests, 369 `SEALED`, 1 `UNLINKED`, 245 KB lock, 578 ms check; `zunenv`: comment edit 0 false breaks, `DARK` edit caught `dark_modified`, 1 `LIT` branch edit skipped 87% tests; `zunftlink` Rust: 88 Zoom-0 spots; `zhiyiline`: 32 nested-subprocess E2E tests took 29.37s natively, proving `--timeout` must be adjustable).

---

## 3. Target Structure

Three strictly separated zones with strict one-way dependencies (`System -> Supply -> Core`, plus `System -> Core`; Supply NEVER imports System — signed `HD-02`):

```text
[System Units (2 — Universal OS/IO, Preset Stable)]
  repo_io (disk walk for code_files + declared meta_files, atomic lock.json, adjustable --timeout + process-group reap)
  cli     (3-command CLI: lock | check [--run] | status; optional zhizone.toml; injects subprocess runner into py_probe)
      │
      ├──► [Supply Units (4 per language; v0.1.0 Python Pack — Adjustable)]
      │      Each Supply Unit declares `wanted_patterns` (HD-01) so Core/System never hardcode filenames.
      │      py_map   (single shared ast.parse per .py -> module+imports, class header/attrs, def signature+decorators+body & control Spots)
      │      py_link  (reuses AST + meta_files specs -> imports, direct/OPAQUE calls, CLI, Zhiyi spec)
      │      py_env   (reuses AST + meta_files .env* -> Signal keys/presence only, zero secret values)
      │      py_probe (receives injected subprocess runner, --python, --timeout -> pytest/unittest Trace via stdin cfg)
      │           │
      │           ▼ (plain JSON-serializable dicts)
      └──► [Core Units (6 — Universal, Zero-I/O, Preset Stable Forever)]
             1. in_core -> 2. map_core -> 3. link_core -> 4. env_core -> 5. line_core -> 6. out_core
```

### Canonical Enums, Priority & Exit Code Contract (Signed `HD-03`, `HD-04`, `HD-05`, `HD-06`)
- **Shared `code_files` / `meta_files` IR shape**: `[{"rel_path": str, "ext": str, "text": str}]` (read once by `repo_io` so zero-I/O `map_core` computes Zoom-0 hashes directly from `text`).
- **LockFile chain status enum**: `SEALED` | `UNLINKED` | `FAILED_AT_LOCK` | `MOCK_CUT` (plus spot-level `is_lit: bool`, where `is_lit == false` is `DARK`).
- **`check` verdict status enum & strict priority (`HD-05`)**: `NO_LOCK > BROKEN_LINE > DARK_MODIFIED > CLEAN`. When `BROKEN_LINE` and `DARK_MODIFIED` both occur, `status` is `"BROKEN_LINE"` and `dark_modified` is still populated in full.
- **`FAILED_AT_LOCK` / `MOCK_CUT` persistence (`HD-06`)**: Any `FAILED_AT_LOCK` or `MOCK_CUT` chain triggers exit `1` during `lock` AND maps to `BROKEN_LINE` (exit `1`) on every subsequent `check` until fixed and re-locked.
- **`check` vs `check --run` (`HD-04`)**: Default `zhizone check` runs `0` tests and returns exit `1` if any `BROKEN_LINE` exists. `zhizone check --run` has `cli` invoke `py_probe` ONLY on `broken + unlinked` tests; if all pass (no `FAILED_AT_LOCK`/`MOCK_CUT`), `line_core` updates `lock.json` and returns `CLEAN` (exit `0`).
- **Standard Exit Codes (`out_core`, `HD-03`)**:
  - `0` (`clean`): `CLEAN` (including after successful `check --run` re-seal), or `DARK_MODIFIED` under `guided` preset (with explicit warning).
  - `1` (`gate_block`): `BROKEN_LINE` (includes `FAILED_AT_LOCK` / `MOCK_CUT` chains on `lock` and `check`), or `DARK_MODIFIED` under `strict` preset.
  - `2` (`usage_error`): `NO_LOCK`, invalid CLI flags, or corrupted `lock.json` schema.
  - `3` (`system_error`): `MISSING_RUNNER` (always `3` in both `guided` and `strict`), `TIMEOUT`, `PROBE_ERROR` (non-empty `load_errors` from probe), or `SYSTEM_ERROR` (OS/I/O/internal failure).

### Seam Dry-Run (`python_4_behavior_case`, see `acceptance.json`)
1. **Declarative Intake (`HD-01`)**: `cli` collects `wanted_patterns` declared by active Supply Units (`py_env`: `.env*`, `py_link`: `structure_map.md` & `units/*/spec.md`). `repo_io` walks the repo once and returns `code_files` (`[{"rel_path", "ext", "text"}]`, strict prod scope skipping `units/`, `examples/`, `benchmarks/`, dotfiles) and `meta_files` (matching declared `wanted_patterns`, plus read-error records including non-UTF-8 decode errors).
2. **`in_core.normalize_intake(code_files, meta_files, old_lock, config)`**: Validates schemas, enforces prod scope on `code_files`, preserves declared `meta_files` without hardcoding filenames, records any skipped/missing/unreadable files honestly (`cli` surfaces `skipped_or_missing`), and validates `old_lock` (`schema_version == "1.0.0"`).
3. **Map (`py_map` + `map_core`)**: `py_map` calls `ast.parse` **once** per `.py` file in `code_files`, returning `(raw_nodes, line_index, ast_cache)`. Function `#entry` hashes full signature (args, defaults, annotations, returns) + decorators + docstring-stripped body; `<module>#top` includes top-level imports & statements; each class emits `#class` hashing bases, keywords, decorators, and non-method class statements. `map_core.build_repo_map(code_files, raw_nodes)` assembles the deduplicated `spot_table: {spot_id: hash}` and computes universal **Zoom-0 file-hash fallback** directly from `code_files[].text` for any unparsed file (e.g., Rust/TS/Go).
4. **Link & Env**: `py_link` and `py_env` reuse `ast_cache` + `meta_files` → `link_core.build_link_graph` (`direct`/`opaque`/spec drift) → `env_core.reconcile_env` (`required`/`provided`/`missing`, zero secret values).
5. **Line — `lock`**: `cli` injects `repo_io.run_subprocess` into `py_probe` (`HD-02`). `py_probe` runs `pytest`/`unittest` under `--python` & `--timeout` (default `120s`, using an inline bootstrap passed via `-c` and config passed via `stdin` — zero extra repo files and no OS argv-length limit; hooks `unittest.mock._patch.__enter__` for `MOCK_CUT`) and emits `{"runner", "missing_runner", "timed_out", "load_errors", "traces"}`. `line_core.seal_lock` fails closed with `PROBE_ERROR` (exit `3`, no lock written) whenever `load_errors` is non-empty; otherwise seals compact `LockFile` (`spots: [[sid, hash, is_lit]]`, chains with `spot_idxs` and status in `SEALED | UNLINKED | FAILED_AT_LOCK | MOCK_CUT`).
6. **Line — `check`**: `line_core.check_against_lock(repo_map, lock)` runs `0` tests and emits `{"status": "NO_LOCK"|"BROKEN_LINE"|"DARK_MODIFIED"|"CLEAN", "sealed", "broken", "broken_chains", "unlinked", "dark_modified", "added_spots", "removed_spots"}` per `HD-05`/`HD-06` (where `broken_chains` maps each broken `test_id` to its `reason` and exact JSON Pointer refs `#/chains/<test_id>` and `#/spots/<idx>`). If `--run` is passed, `cli` invokes `py_probe` on `broken + unlinked` and re-seals via `line_core.reseal_after_rerun` (`HD-04`): fails closed with `PROBE_ERROR` (exit `3`) if `load_errors` is non-empty, and fails closed with `BROKEN_LINE` (exit `1`) if ANY previously broken test is absent from rerun traces or fails; on clean re-seal, writes updated 1-entry-per-line `lock.json` and returns `status="CLEAN"`, `dark_modified=[]`, exit `0` in both `guided` and `strict`.
7. **Output (`out_core`)**: `out_core.build_envelope(command, payload, preset)` emits deterministic `FactEnvelope` JSON (`source="zhizone"`, `schema_version="1.0.0"`), concise 2–5 line human summary pointing directly to `lock_path` and broken `#/chains/...` / `#/spots/<idx>` locations, and exit code `0 | 1 | 2 | 3`.

---

## 3a. Deliberately Accepted

1. **Grandchild subprocess tests (`spots=0`) stay `UNLINKED` in v0.1.0**: Instead of injecting `sys.monitoring` into grandchild processes spawned inside user tests, `spots=0` tests are honestly marked `UNLINKED` and always included in re-runs (never falsely `SEALED`).
2. **Non-Python files & unsupported frameworks use universal Zoom-0 file-hash fallback in `map_core`**: Visible as `zoom=0` / `OPAQUE` rather than crashing or faking fine-grained coverage.
3. **Static attribute/dynamic calls (~35–49% in Python) marked `OPAQUE` statically**: Captured concretely as executed `spot_idxs` during the one-time `lock` probe via `sys.monitoring`.
4. **Native Zhiyi `units/*/cases.json` probe runner deferred to v0.2.0**: v0.1.0 `py_probe` focuses cleanly on `pytest` and `unittest` (`WANTED_PATTERNS = ()`); Zhiyi unit exams continue running via `zhiyi build` in Tier-1 `bwrap`.
5. **Import-time `<module>#top` and `#class` spots remain `DARK` in v0.1.0**: Module top-level statements and class definitions execute at import/collection time before per-test `sys.monitoring` tracing starts, so edits to module imports/constants or class attributes surface as `DARK_MODIFIED` (warning in `guided`, exit `1` in `strict`) rather than breaking individual per-test chains.

---

## 4. Units

### Zone 1 — Core Units (`zhizone/core/`, pure stdlib Python, zero I/O, `CC <= 6`, `nesting <= 3`, `<= 25` lines/fn)
1. `in_core` (lang: python | deps: none): Canonical schemas (`code_files`/`meta_files` with `rel_path`/`ext`/`text`, `LockFile`), Product Source Scope filter for `code_files`, generic validation of Supply-declared `meta_files` (`HD-01`), and fail-closed `LockFile` validation (`zhizone/core/in_core.py`).
2. `map_core` (lang: python | deps: in_core): Builds canonical `RepoMap` and deduplicated `spot_table` across function Spots, module-level Spots, and universal Zoom-0 file-hash fallback computed from `code_files[].text` (`zhizone/core/map_core.py`).
3. `link_core` (lang: python | deps: in_core, map_core): Builds `LinkGraph` from resolved edges, detects contract/spec drift, and accounts for static `OPAQUE` edges (`zhizone/core/link_core.py`).
4. `env_core` (lang: python | deps: in_core, link_core): Reconciles required vs provided `Signal`s, filters OS env noise, and enforces zero-secret-value retention (`zhizone/core/env_core.py`).
5. `line_core` (lang: python | deps: in_core, map_core, link_core, env_core): Seals compact `LockFile` (`SEALED`/`UNLINKED`/`FAILED_AT_LOCK`/`MOCK_CUT`, spot-level `is_lit`/`DARK`) and runs static `check` diff with strict priority `NO_LOCK > BROKEN_LINE > DARK_MODIFIED > CLEAN` (`HD-05`, `HD-06`) plus partial re-seal support for `check --run` (`HD-04`) (`zhizone/core/line_core.py`).
6. `out_core` (lang: python | deps: in_core): Builds deterministic `FactEnvelope` JSON (`source="zhizone"`, `schema_version="1.0.0"`), maps verdicts/presets/`MISSING_RUNNER`/`TIMEOUT` to standard exit codes `0/1/2/3` (`HD-03`), and renders 3–5 line human summaries (`zhizone/core/out_core.py`).

### Zone 2 — System Units (`zhizone/system/`, universal OS/IO, thin glue `<= 150` lines/file)
7. `repo_io` (lang: python | deps: in_core): Walks repo for scoped `code_files` + Supply-declared `meta_files` (`HD-01`), atomic `.zhizone/lock.json` I/O, and process-group subprocess runner with adjustable timeout (`zhizone/system/repo_io.py`).
8. `cli` (lang: python | deps: in_core, map_core, link_core, env_core, line_core, out_core, repo_io, py_map, py_link, py_env, py_probe): 3-command `argparse` CLI (`lock | check [--run] [--only map|link|env] | status`) with optional `zhizone.toml`, `--json`, `--strict`, `--timeout`, `--python`; injects subprocess runner into `py_probe` (`HD-02`) and handles `check --run` orchestration (`HD-04`) (`zhizone/system/cli.py`).

### Zone 3 — Python Supply Units (`zhizone/supply/python/`, adjustable Python-only sensors; zero System imports)
9. `py_map` (lang: python | deps: in_core): Single-pass `ast.parse` cache per `.py` file and normalized AST Spot extraction (module + def/control-flow) (`zhizone/supply/python/py_map.py`).
10. `py_link` (lang: python | deps: in_core, py_map): Declares `wanted_patterns` for Zhiyi specs (`structure_map.md`, `units/*/spec.md`); extracts Python imports, direct/`OPAQUE` calls, CLI entrypoints, and spec links from shared AST cache (`zhizone/supply/python/py_link.py`).
11. `py_env` (lang: python | deps: in_core, py_map): Declares `wanted_patterns` for `.env*`; extracts `os.environ`/`os.getenv` reads from shared AST cache and `.env` keys without retaining secret values (`zhizone/supply/python/py_env.py`).
12. `py_probe` (lang: python | deps: in_core): Accepts injected subprocess runner (`HD-02`), `--python`, and adjustable `--timeout` to run `pytest`/`unittest` under `sys.monitoring` (inline `-c` bootstrap with `stdin` config, zero extra repo files; hooks `unittest.mock._patch.__enter__` for `MOCK_CUT`), emitting normalized `Trace` or honest `MISSING_RUNNER`/`TIMEOUT`/`load_errors` (`zhizone/supply/python/py_probe.py`).
