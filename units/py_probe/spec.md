# Unit Spec: `py_probe`

- **Zone**: Zone 3 — Python Supply Unit (`zhizone/supply/python/py_probe.py`)
- **Dependencies**: Python stdlib (`json`, `typing`), `zhizone.core.in_core`
- **Forbidden**: No `zhizone.system` imports, no `subprocess` import, no `os`/`pathlib`/`tempfile` imports (`HD-02`). Subprocess execution MUST go solely through the injected `run_subprocess` callable.

## Public Contract

### `WANTED_PATTERNS: tuple[str, ...]`
- **SPEC-PYPROBE-01**: Exact value `()` in v0.1.0 (`pytest`/`unittest` probe requires no extra meta files; native `cases.json` runner is deferred to v0.2.0 in `structure_map.md` `§3a`).

### `select_runner(requested: str, has_tests: bool, pytest_available: bool) -> dict`
- **SPEC-PYPROBE-02**: Validate `requested` is in `("auto", "pytest", "unittest")` (else raise `ValueError`).
  - If `not has_tests`: return `{"runner": "none", "missing_runner": None}`.
  - If `requested == "pytest"`: return `{"runner": "pytest", "missing_runner": None if pytest_available else "pytest"}`.
  - If `requested == "unittest"`: return `{"runner": "unittest", "missing_runner": None}`.
  - If `requested == "auto"`: return `{"runner": "pytest" if pytest_available else "unittest", "missing_runner": None}`.

### `parse_probe_stdout(stdout: str, runner: str) -> dict`
- **SPEC-PYPROBE-03**: Scan `stdout.splitlines()` in reverse for a line starting with `"ZHIZONE_PROBE_JSON:"`.
  - If found and valid JSON dict containing list `"traces"`: normalize each trace dict to `{"test_id": str, "outcome": "PASS" if outcome == "PASS" else "FAIL", "spots_hit": sorted unique str list, "env_read": sorted unique str list, "mock_cut": bool}` and return `{"runner": runner, "missing_runner": None, "timed_out": False, "load_errors": list[str], "traces": normalized_traces}`.
  - If marker not found or invalid JSON: return `{"runner": runner, "missing_runner": None, "timed_out": False, "load_errors": ["probe_output_missing_or_invalid"], "traces": []}`.

### `run_python_probe(repo_root: str, code_files: list[dict], line_index: dict[str, str], python_exe: str, run_subprocess: Any, runner: str = "auto", timeout_s: int = 120, only_tests: list[str] | None = None) -> dict`
- **SPEC-PYPROBE-04**: Validate `repo_root` (non-empty str), `code_files` (list), `line_index` (dict), `python_exe` (non-empty str), `run_subprocess` (callable), `timeout_s` (positive int) — else raise `ValueError`.
- **SPEC-PYPROBE-05**: Determine `has_tests` = any dict item in `code_files` with `ext == ".py"` and `in_core.is_test_path(rel_path)`.
  - If `not has_tests`: return `{"runner": "none", "missing_runner": None, "timed_out": False, "load_errors": [], "traces": []}` without invoking `run_subprocess`.
  - When `runner in ("auto", "pytest")`, check `pytest` availability by calling `run_subprocess([python_exe, "-c", "import pytest"], repo_root, None, min(timeout_s, 15))`; `pytest_available = (not res.get("timed_out")) and res.get("returncode") == 0`.
  - Call `select_runner(runner, has_tests, pytest_available)`. If `missing_runner` is not `None`, return `{"runner": chosen, "missing_runner": missing_runner, "timed_out": False, "load_errors": [], "traces": []}`.
- **SPEC-PYPROBE-06**: Invoke `run_subprocess([python_exe, "-c", bootstrap_code], repo_root, None, timeout_s, cfg_json)` passing `cfg_json` via stdin (avoiding Linux `MAX_ARG_STRLEN` limits on large repos), where `bootstrap_code` reads `cfg_json` from `sys.stdin`, runs `pytest` or `unittest` in-process with Python 3.12+ `sys.monitoring` LINE tracing mapped against `line_index` (`f"{rel_path}:{lineno}"`) and automatically marks the enclosing function's `#entry` spot whenever any control spot inside that function executes, adds `repo_root` (and `tests/` if it lacks `__init__.py`) to `sys.path`, discovers `tests/` cleanly under `unittest` even without `__init__.py`, traces the full `pytest_runtest_protocol` (setup + call + teardown) recording setup/call/teardown failures and appending collection or runner errors (`pytest_collectreport` failures or `pytest.main` exit codes `2/3/4`) to `load_errors`, overrides `unittest.TestResult.addSubTest` so failing subtests record `FAIL`, overrides `addUnexpectedSuccess` as `FAIL` and `addSkip` as `UNLINKED` (cleared hits), appends class/module-level `unittest` setup/teardown/import errors (`_ErrorHolder` entries in `result.errors` not recorded via `stopTest`) to `load_errors`, detects `mock_cut` by instrumenting `unittest.mock._patch.__enter__` (catching `with mock.patch(...)`, `@mock.patch`, and `.start()`) whenever active during a test that hits zero production spots, respects `only_tests` when provided, and prints `"ZHIZONE_PROBE_JSON:" + json.dumps({"traces": ..., "load_errors": ...})`.
  - If `res.get("timed_out")` is True: return `{"runner": chosen, "missing_runner": None, "timed_out": True, "load_errors": ["timeout"], "traces": []}`.
  - Otherwise return `parse_probe_stdout(str(res.get("stdout", "")), chosen)`.
