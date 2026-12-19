# Zhizone

[![Zhizone CI](https://github.com/Kai-Li-Solo-Dev/Zhizone/actions/workflows/ci.yml/badge.svg)](https://github.com/Kai-Li-Solo-Dev/Zhizone/actions/workflows/ci.yml)

**Deterministic 4-stage incremental verification engine for humans and AI coding agents — pure Python `>= 3.12` stdlib, zero third-party dependencies.**

`zhizone` observes your existing tests **once** under Python 3.12+ `sys.monitoring`, locks normalized AST content hashes in `.zhizone/lock.json`, and turns subsequent checks into fast static structural gates (`0` test runs) that pinpoint exact broken chains and re-run **only** affected tests.

---

## What Zhizone Is (and Is NOT)

- **Zhizone does NOT replace `pytest` or `unittest`.**  
  Your existing tests remain the source of truth. `zhizone` wraps your test runner: it runs `pytest` or `unittest` once during `zhizone lock` to observe Start-to-End execution chains, skips untouched tests on later edits, and calls `pytest`/`unittest` back only for broken or `UNLINKED` chains (`zhizone check --run`).
- **Why use it?**
  - **Fast static feedback (`< 0.5s`, 0 test runs)**: Comments, blank lines, docstrings, and line-number shifts never break chains.
  - **Honest fail-closed visibility**: Distinguishes `SEALED` (covered), `DARK` (unexecuted code), `UNLINKED` (e.g., subprocess-only tests that cannot be traced in-process — never falsely marked `SEALED`), `FAILED_AT_LOCK`, and `MOCK_CUT` (tests that mock out all production code).
  - **Direct pointers for humans and AI**: Every break points straight to the changed code spot and its exact RFC 6901 JSON Pointer inside a readable, 1-entry-per-line `.zhizone/lock.json`.
  - **Built to stay simple and maintainable**: Three strict one-way zones — `6` pure zero-I/O Core units (`CC <= 6`, `nesting <= 3`, `<= 25` lines/fn), `2` thin System units (`<= 150` lines/file), and `4` swappable Python Supply sensors.

---

## Quickstart

Requires **Python `>= 3.12`** (zero third-party runtime dependencies).

```bash
pip install zhizone
# or from a local wheel / editable checkout:
pip install -e .
```

### Daily 3-Command Workflow

```bash
# 1. Run your test suite once to observe chains and seal .zhizone/lock.json
zhizone lock

# 2. After editing code, run a fast static check (0 test runs)
zhizone check

# 3. Re-run ONLY broken + unlinked tests and auto-reseal lock.json if all pass
zhizone check --run

# Inspect current repo & lock summary anytime
zhizone status
```

### Example Terminal Output

When you edit a default argument in `src/calc.py`, `zhizone check` runs `0` tests and points directly to the changed spot and its exact location in `.zhizone/lock.json`:

```text
[BROKEN_LINE] broken line
  tests/test_calc.py::test_mul <- src/calc.py::mul#entry
  lock: .zhizone/lock.json (#/chains/tests~1test_calc.py::test_mul, #/spots/1)
  next: zhizone check --run
```

And `.zhizone/lock.json` is written cleanly with one spot and one chain per line so humans can open and diff it directly:

```json
{
  "schema_version": "1.0.0",
  "repo": "my_project",
  "runner": "pytest",
  "spots": [
    ["src/__init__.py::<file>#zoom0","e3b0c44298fc",false],
    ["src/calc.py::mul#entry","ca838cd0f91a",true],
    ["src/calc.py::mul#return_1","7765c04b0b6d",true]
  ],
  "chains": {
    "tests/test_calc.py::test_mul": {"spot_idxs":[1,2],"env_read":[],"status":"SEALED"}
  }
}
```

---

## CLI Options & Configuration

All three commands (`lock`, `check`, `status`) accept:

| Flag | Default | Description |
|---|---|---|
| `--repo PATH` | `.` | Target repository root |
| `--json` | off | Emit deterministic `FactEnvelope` JSON (`source="zhizone"`, `schema_version="1.0.0"`) |
| `--strict` | off | Treat `DARK_MODIFIED` as exit `1` (`gate_block`) instead of warning exit `0` |
| `--timeout SEC` | `120` | Adjustable subprocess timeout in seconds (must be `> 0`) |
| `--python EXE` | current Python | Python interpreter used to run the target repo's test suite (e.g., `.venv/bin/python`) |
| `--runner NAME` | `auto` | `auto` (prefers `pytest`, falls back to `unittest`), `pytest`, or `unittest` |

Extra flags on `zhizone check`:
- `--run`: Re-run only `broken + unlinked` tests via `--runner` and auto-reseal `.zhizone/lock.json` on clean pass.
- `--only map|link|env`: Inspect a single static stage (`map`, `link`, or `env`) without running tests.

Optional `zhizone.toml` at your repo root sets defaults:

```toml
timeout = 180
runner = "auto"
preset = "guided"   # or "strict"
python = ".venv/bin/python"
```

---

## Use as a GitHub Action

Zhizone can also be run directly in GitHub Actions (composite action, zero extra dependencies, Linux/macOS/Windows):

```yaml
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
  with:
    python-version: "3.12"
- uses: Kai-Li-Solo-Dev/Zhizone@v0.1.0
  with:
    command: check
    run: "true"
    strict: "true"
```

Commit `.zhizone/lock.json` (written cleanly 1-entry-per-line for readable diffs) or cache it with `actions/cache`, and Zhizone will run a fast static check on every PR and re-run only broken + unlinked tests. See [action.yml](action.yml) for all inputs and outputs (`status`, `exit-code`).

---

## Exit Code Contract

| Exit Code | Envelope Status | Meaning |
|---|---|---|
| `0` | `clean` | `CLEAN` (including after a clean `check --run` re-seal), or `DARK_MODIFIED` in `guided` mode |
| `1` | `gate_block` | `BROKEN_LINE` (including persistent `FAILED_AT_LOCK` / `MOCK_CUT`), or `DARK_MODIFIED` in `--strict` mode |
| `2` | `usage_error` | `NO_LOCK`, corrupted `lock.json`, or invalid CLI/config flags (e.g. `--timeout 0`) |
| `3` | `system_error` | `MISSING_RUNNER` (requested `pytest` not installed), `TIMEOUT`, `PROBE_ERROR` (collection/setup crash), or OS/I/O error |

---

## Architecture (3 Zones, 12 Units)

Zhizone follows strict one-way dependencies (`System -> Supply -> Core`, `System -> Core`; Supply never imports System; Core has zero I/O). Full design and invariants live in [structure_map.md](structure_map.md).

```text
zhizone/
├── system/          # Zone 2: Universal OS/IO & CLI (<= 150 lines/file, zero ast parsing)
│   ├── repo_io.py   # Single disk walk, readable atomic lock.json, timeout-reaped subprocess
│   └── cli.py       # 3-command CLI (lock | check | status); injects runner into py_probe
├── supply/python/   # Zone 3: Adjustable Python sensors (zero system imports)
│   ├── py_map.py    # Single-pass ast.parse cache -> module, class, def & control Spots
│   ├── py_link.py   # Imports, direct/OPAQUE calls, CLI subcommands, spec declared files
│   ├── py_env.py    # os.getenv/os.environ & .env* keys (zero secret values retained)
│   └── py_probe.py  # sys.monitoring pytest/unittest probe over injected subprocess + stdin
└── core/            # Zone 1: Pure stdlib, zero I/O, CC <= 6, nesting <= 3, <= 25 lines/fn
    ├── in_core.py   # Canonical intake & lock schema validation
    ├── map_core.py  # RepoMap, deduplicated spot_table, universal Zoom-0 file-hash fallback
    ├── link_core.py # LinkGraph & spec drift detection
    ├── env_core.py  # Required vs provided env reconciliation (forbids secret/value fields)
    ├── line_core.py # Lock sealing, static check diff + RFC 6901 pointers, fail-closed reseal
    └── out_core.py  # FactEnvelope JSON, exit code priority, concise human summary
```

---

## Honest Boundaries (v0.1.0)

- **Grandchild subprocess tests stay `UNLINKED`**: Tests that only spawn child processes hit `0` in-process production spots and are marked `UNLINKED` (always included in `check --run`, never falsely `SEALED`).
- **Non-Python files use Zoom-0 fallback**: Non-Python files (Rust, TypeScript, Go, etc.) are tracked by normalized file hash (`zoom=0`) in `map_core`.
- **Import-time module/class spots stay `DARK`**: Top-level `<module>#top` (imports/constants) and `#class` (bases/class attributes) execute at import time before per-test tracing, so edits surface as `DARK_MODIFIED` (warning in `guided`, exit `1` in `--strict`).
- **Native Zhiyi `cases.json` probe runner**: Deferred to v0.2.0; v0.1.0 focuses cleanly on `pytest` and `unittest`.

---

## Development & Verification

```bash
python3 -m unittest tests/test_zhizone_e2e.py -v
```

Built with [Zhiyi](https://github.com/Kai-Li-Solo-Dev/Zhiyi) (`222` blind unit tests sealed in Tier-1 `bwrap` + executable E2E suite + cross-vendor KP4 audit).

## License

[Apache-2.0](LICENSE)
