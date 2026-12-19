# Design: py_probe

## Non-Goals
- Do not import `zhizone.system`, `subprocess`, `os`, `pathlib`, or `tempfile` in `py_probe.py`.
- Do not execute child processes directly; all execution goes through the injected `run_subprocess` callable.
- Do not implement test discovery, pytest/unittest execution, or `sys.monitoring` logic in Python functions; keep that logic inside `_PROBE_BOOTSTRAP`.
- Do not parse or validate `cases.json` contents here.
- Do not mutate `code_files`, `line_index`, or `only_tests`.

## File Scope
- Create `zhizone/supply/python/py_probe.py`.
- Allowed imports in `py_probe.py`: `json`, `typing.Any`, and `from zhizone.core import in_core`.
- Module-level constants: `WANTED_PATTERNS`, `_PROBE_BOOTSTRAP`.
- Public functions: `select_runner`, `parse_probe_stdout`, `run_python_probe`.
- Private helpers: `_require`, `_validate_run_args`, `_has_python_tests`, `_check_pytest`, `_build_probe_cfg`, `_empty_probe_result`, `_timeout_result`, `_normalize_str_list`, `_coerce_str_list`, `_normalize_trace`, `_parse_marker_line`, `_extract_probe_payload`.

## Constants

### `WANTED_PATTERNS: tuple[str, ...]`
Exact value:
~~~python
WANTED_PATTERNS: tuple[str, ...] = ()
~~~

### `_PROBE_BOOTSTRAP: str`
Exact value (raw triple-single-quoted string). The child process receives `cfg_json` via `sys.stdin` (avoiding OS argv length limits) and always prints one line beginning with `ZHIZONE_PROBE_JSON:`.
~~~python
_PROBE_BOOTSTRAP: str = r'''import json, os, sys, unittest
import unittest.mock as _umock

cfg = json.loads(sys.stdin.read())
repo_root = cfg["repo_root"]
runner = cfg["runner"]
line_index = cfg.get("line_index") or {}
only_tests = cfg.get("only_tests")
sys.path.insert(0, repo_root)
tests_dir = os.path.join(repo_root, "tests")
use_tests_dir = os.path.isdir(tests_dir) and not os.path.isfile(os.path.join(tests_dir, "__init__.py"))
if use_tests_dir:
    sys.path.insert(0, tests_dir)

traces = []
load_errors = []
hits = set()
mock_used = [False]

_orig_patch_enter = _umock._patch.__enter__
def _tracked_patch_enter(self):
    mock_used[0] = True
    return _orig_patch_enter(self)
_umock._patch.__enter__ = _tracked_patch_enter

TOOL_ID = getattr(sys.monitoring, "PROFILER_ID", 2)
try:
    sys.monitoring.use_tool_id(TOOL_ID, "zhizone_probe")
except ValueError:
    pass

def on_line(code, line_number):
    try:
        rel = os.path.relpath(code.co_filename, repo_root).replace("\\", "/")
    except ValueError:
        return None
    if rel == ".." or rel.startswith("../"):
        return None
    spot_id = line_index.get(f"{rel}:{line_number}")
    if spot_id is not None:
        hits.add(spot_id)
        if "#" in spot_id and not spot_id.endswith(("#entry", "#top", "#class")):
            hits.add(spot_id.split("#", 1)[0] + "#entry")
    return None

sys.monitoring.register_callback(TOOL_ID, sys.monitoring.events.LINE, on_line)

def enable_line():
    sys.monitoring.set_events(TOOL_ID, sys.monitoring.events.LINE)

def disable_line():
    sys.monitoring.set_events(TOOL_ID, 0)

def _is_test_spot(spot_id):
    f = spot_id.split("::", 1)[0]
    base = f.rsplit("/", 1)[-1]
    return f.startswith("tests/") or "/tests/" in f or base.startswith("test_") or base.endswith("_test.py")

def record(test_id, outcome):
    prod_hits = [s for s in hits if not _is_test_spot(s)]
    traces.append({
        "test_id": test_id,
        "outcome": outcome,
        "spots_hit": sorted(hits),
        "env_read": [],
        "mock_cut": bool(mock_used[0] and not prod_hits),
    })

try:
    if runner == "pytest":
        import pytest
        class ProbePlugin:
            def __init__(self):
                self._failed = False
                self._recorded = False
            def pytest_collectreport(self, report):
                if report.failed:
                    load_errors.append(f"collect_error: {report.nodeid}")
            @pytest.hookimpl(hookwrapper=True)
            def pytest_runtest_protocol(self, item, nextitem):
                hits.clear()
                mock_used[0] = False
                self._failed = False
                self._recorded = False
                enable_line()
                try:
                    yield
                finally:
                    disable_line()
                    if not self._recorded:
                        record(item.nodeid, "FAIL" if self._failed else "PASS")
            @pytest.hookimpl(hookwrapper=True)
            def pytest_runtest_makereport(self, item, call):
                outcome = yield
                rep = outcome.get_result()
                if rep.failed:
                    self._failed = True
                if call.when == "teardown":
                    disable_line()
                    record(item.nodeid, "FAIL" if self._failed else "PASS")
                    self._recorded = True
        rc = int(pytest.main(["-q", "--tb=no", "-o", "addopts="] + (only_tests or []), plugins=[ProbePlugin()]))
        if rc in (2, 3, 4):
            load_errors.append(f"pytest_exit_{rc}")
    elif runner == "unittest":
        recorded_ids = set()
        class ProbeResult(unittest.TestResult):
            def startTest(self, test):
                super().startTest(test)
                hits.clear()
                mock_used[0] = False
                self._sub_failed = False
                self._outcome = None
                enable_line()
            def addSubTest(self, test, subtest, err):
                super().addSubTest(test, subtest, err)
                if err is not None:
                    self._sub_failed = True
            def addSuccess(self, test):
                super().addSuccess(test)
                self._outcome = "FAIL" if self._sub_failed else "PASS"
            def addFailure(self, test, err):
                super().addFailure(test, err)
                self._outcome = "FAIL"
            def addError(self, test, err):
                super().addError(test, err)
                self._outcome = "FAIL"
            def addUnexpectedSuccess(self, test):
                super().addUnexpectedSuccess(test)
                self._outcome = "FAIL"
            def addSkip(self, test, reason):
                super().addSkip(test, reason)
                hits.clear()
                self._outcome = "PASS"
            def stopTest(self, test):
                disable_line()
                super().stopTest(test)
                tid = test.id()
                recorded_ids.add(tid)
                record(tid, self._outcome if self._outcome is not None else ("FAIL" if self._sub_failed else "PASS"))
        loader = unittest.TestLoader()
        if only_tests:
            suite = loader.loadTestsFromNames(only_tests)
        elif use_tests_dir:
            suite = loader.discover(tests_dir)
        else:
            suite = loader.discover(repo_root)
        res = ProbeResult()
        suite.run(res)
        for err_test, _ in res.errors:
            if not isinstance(err_test, unittest.TestCase) or err_test.id() not in recorded_ids:
                load_errors.append(f"unittest_error: {err_test}")
    else:
        load_errors.append(f"unknown_runner: {runner}")
except Exception as exc:
    load_errors.append(f"probe_error: {exc}")
finally:
    disable_line()
    print("ZHIZONE_PROBE_JSON:" + json.dumps({"traces": traces, "load_errors": load_errors}))
'''
~~~

## Function List Lock

### `_require(condition: bool, message: str) -> None`
- If `not condition`, raise `ValueError(message)`.
- Otherwise return `None`.
- Exact helper calls: none.

### `_validate_run_args(repo_root: str, code_files: list[dict], line_index: dict[str, str], python_exe: str, run_subprocess: Any, timeout_s: int) -> None`
- Validate in this exact order using `_require(condition, message)`:
  1. `_require(isinstance(repo_root, str) and repo_root != "", "repo_root must be non-empty str")`
  2. `_require(isinstance(code_files, list), "code_files must be list")`
  3. `_require(isinstance(line_index, dict), "line_index must be dict")`
  4. `_require(isinstance(python_exe, str) and python_exe != "", "python_exe must be non-empty str")`
  5. `_require(callable(run_subprocess), "run_subprocess must be callable")`
  6. `_require(isinstance(timeout_s, int) and not isinstance(timeout_s, bool) and timeout_s > 0, "timeout_s must be positive int")`
- Return `None`.
- Exact helper calls: `_require` six times as above.

### `select_runner(requested: str, has_tests: bool, pytest_available: bool) -> dict`
- If `requested not in ("auto", "pytest", "unittest")`, raise `ValueError("requested must be auto, pytest, or unittest")`.
- If `not has_tests`, return `{"runner": "none", "missing_runner": None}`.
- If `requested == "pytest"`, return `{"runner": "pytest", "missing_runner": None if pytest_available else "pytest"}`.
- If `requested == "unittest"`, return `{"runner": "unittest", "missing_runner": None}`.
- Otherwise (`requested == "auto"`), return `{"runner": "pytest" if pytest_available else "unittest", "missing_runner": None}`.
- Exact helper calls: none.

### `_has_python_tests(code_files: list[dict]) -> bool`
- Iterate `item` in `code_files`.
- Skip non-dict items.
- Skip items where `item.get("ext") != ".py"`.
- Read `rel_path = item.get("rel_path")`.
- Skip if `not isinstance(rel_path, str)`.
- If `in_core.is_test_path(rel_path)` is truthy, return `True`.
- Return `False` if no match.
- Exact helper calls: `in_core.is_test_path(rel_path)`.

### `_check_pytest(python_exe: str, repo_root: str, run_subprocess: Any, timeout_s: int) -> bool`
- Call `res = run_subprocess([python_exe, "-c", "import pytest"], repo_root, None, min(timeout_s, 15))`.
- If `res.get("timed_out")` is truthy, return `False`.
- Return `res.get("returncode") == 0`.
- Exact helper calls: `run_subprocess` once with the exact argument list above.

### `_build_probe_cfg(repo_root: str, runner: str, line_index: dict[str, str], only_tests: list[str] | None) -> str`
- Return `json.dumps({"repo_root": repo_root, "runner": runner, "line_index": line_index, "only_tests": only_tests})`.
- Exact helper calls: `json.dumps` with exactly those four keys.

### `_empty_probe_result(runner: str, missing_runner: str | None = None) -> dict`
- Return `{"runner": runner, "missing_runner": missing_runner, "timed_out": False, "load_errors": [], "traces": []}`.
- Exact helper calls: none.

### `_timeout_result(runner: str) -> dict`
- Return `{"runner": runner, "missing_runner": None, "timed_out": True, "load_errors": ["timeout"], "traces": []}`.
- Exact helper calls: none.

### `_normalize_str_list(value: Any) -> list[str]`
- If `not isinstance(value, list)`, return `[]`.
- Return `sorted({item for item in value if isinstance(item, str)})`.
- Exact helper calls: none.

### `_coerce_str_list(value: Any) -> list[str]`
- If `not isinstance(value, list)`, return `[]`.
- Return `[str(item) for item in value]`.
- Exact helper calls: none.

### `_normalize_trace(trace: Any) -> dict`
- If `not isinstance(trace, dict)`, set `trace = {}`.
- Compute `outcome = "PASS" if trace.get("outcome") == "PASS" else "FAIL"`.
- Return exactly:
  `{"test_id": str(trace.get("test_id", "")), "outcome": outcome, "spots_hit": _normalize_str_list(trace.get("spots_hit")), "env_read": _normalize_str_list(trace.get("env_read")), "mock_cut": bool(trace.get("mock_cut", False))}`.
- Exact helper calls: `_normalize_str_list` twice.

### `_parse_marker_line(line: str, marker: str) -> dict | None`
- Try `payload = json.loads(line[len(marker):])`.
- On `(json.JSONDecodeError, TypeError)`, return `None`.
- If `isinstance(payload, dict) and isinstance(payload.get("traces"), list)`, return `payload`.
- Otherwise return `None`.
- Exact helper calls: `json.loads`.

### `_extract_probe_payload(stdout: str) -> dict | None`
- Set `marker = "ZHIZONE_PROBE_JSON:"`.
- Iterate `line` in `reversed(stdout.splitlines())`.
- If `line.startswith(marker)`, return `_parse_marker_line(line, marker)`.
- Return `None` if no marker line found.
- Exact helper calls: `_parse_marker_line(line, marker)`.

### `parse_probe_stdout(stdout: str, runner: str) -> dict`
- Call `payload = _extract_probe_payload(stdout)`.
- If `payload is None`, return exactly:
  `{"runner": runner, "missing_runner": None, "timed_out": False, "load_errors": ["probe_output_missing_or_invalid"], "traces": []}`.
- Otherwise:
  - `traces = [_normalize_trace(t) for t in payload.get("traces", [])]`
  - `load_errors = _coerce_str_list(payload.get("load_errors"))`
  - Return exactly:
    `{"runner": runner, "missing_runner": None, "timed_out": False, "load_errors": load_errors, "traces": traces}`.
- Exact helper calls: `_extract_probe_payload`, `_normalize_trace`, `_coerce_str_list`.

### `run_python_probe(repo_root: str, code_files: list[dict], line_index: dict[str, str], python_exe: str, run_subprocess: Any, runner: str = "auto", timeout_s: int = 120, only_tests: list[str] | None = None) -> dict`
- Call `_validate_run_args(repo_root, code_files, line_index, python_exe, run_subprocess, timeout_s)`.
- Set `has_tests = _has_python_tests(code_files)`.
- If `not has_tests`, return `_empty_probe_result("none")` without calling `run_subprocess`.
- Set `pytest_available = False`.
- If `runner in ("auto", "pytest")`, set `pytest_available = _check_pytest(python_exe, repo_root, run_subprocess, timeout_s)`.
- Call `selection = select_runner(runner, has_tests, pytest_available)`.
- Set `chosen = selection["runner"]` and `missing = selection["missing_runner"]`.
- If `missing is not None`, return `_empty_probe_result(chosen, missing)`.
- Set `cfg_json = _build_probe_cfg(repo_root, chosen, line_index, only_tests)`.
- Call `res = run_subprocess([python_exe, "-c", _PROBE_BOOTSTRAP], repo_root, None, timeout_s, cfg_json)`.
- If `res.get("timed_out") is True`, return `_timeout_result(chosen)`.
- Return `parse_probe_stdout(str(res.get("stdout", "")), chosen)`.
- Exact helper calls: `_validate_run_args`, `_has_python_tests`, `_empty_probe_result`, `_check_pytest`, `select_runner`, `_build_probe_cfg`, `run_subprocess`, `_timeout_result`, `parse_probe_stdout`.

## Error Handling
- `select_runner` raises `ValueError` for invalid `requested`.
- `_validate_run_args` raises `ValueError` via `_require` for invalid `repo_root`, `code_files`, `line_index`, `python_exe`, `run_subprocess`, or `timeout_s`.
- `parse_probe_stdout` never raises for missing/invalid probe output; it returns `load_errors == ["probe_output_missing_or_invalid"]` and `traces == []`.
- `run_python_probe` returns `{"runner": "none", "missing_runner": None, "timed_out": False, "load_errors": [], "traces": []}` when no Python test files are present.
- `run_python_probe` returns `missing_runner == "pytest"` when pytest was requested/auto-selected but unavailable.
- `run_python_probe` returns `timed_out == True` and `load_errors == ["timeout"]` when the probe subprocess times out.
- The bootstrap always prints `ZHIZONE_PROBE_JSON:` plus JSON even when tests fail or an exception occurs; exceptions are appended to `load_errors`.
