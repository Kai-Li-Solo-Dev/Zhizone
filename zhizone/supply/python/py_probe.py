"""Python Supply 4/4: py_probe — Injected-subprocess pytest/unittest sys.monitoring probe."""
import json
from typing import Any

from zhizone.core import in_core

WANTED_PATTERNS: tuple[str, ...] = ()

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


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _validate_run_args(
    repo_root: str,
    code_files: list[dict],
    line_index: dict[str, str],
    python_exe: str,
    run_subprocess: Any,
    timeout_s: int,
) -> None:
    _require(isinstance(repo_root, str) and repo_root != "", "repo_root must be non-empty str")
    _require(isinstance(code_files, list), "code_files must be list")
    _require(isinstance(line_index, dict), "line_index must be dict")
    _require(isinstance(python_exe, str) and python_exe != "", "python_exe must be non-empty str")
    _require(callable(run_subprocess), "run_subprocess must be callable")
    _require(isinstance(timeout_s, int) and not isinstance(timeout_s, bool) and timeout_s > 0, "timeout_s must be positive int")


def select_runner(requested: str, has_tests: bool, pytest_available: bool) -> dict:
    if requested not in ("auto", "pytest", "unittest"):
        raise ValueError("requested must be auto, pytest, or unittest")
    if not has_tests:
        return {"runner": "none", "missing_runner": None}
    table = {
        ("pytest", True): {"runner": "pytest", "missing_runner": None},
        ("pytest", False): {"runner": "pytest", "missing_runner": "pytest"},
        ("unittest", True): {"runner": "unittest", "missing_runner": None},
        ("unittest", False): {"runner": "unittest", "missing_runner": None},
        ("auto", True): {"runner": "pytest", "missing_runner": None},
        ("auto", False): {"runner": "unittest", "missing_runner": None},
    }
    return table[(requested, bool(pytest_available))]


def _has_python_tests(code_files: list[dict]) -> bool:
    for item in code_files:
        if not isinstance(item, dict):
            continue
        if item.get("ext") != ".py":
            continue
        rel_path = item.get("rel_path")
        if not isinstance(rel_path, str):
            continue
        if in_core.is_test_path(rel_path):
            return True
    return False


def _check_pytest(python_exe: str, repo_root: str, run_subprocess: Any, timeout_s: int) -> bool:
    res = run_subprocess([python_exe, "-c", "import pytest"], repo_root, None, min(timeout_s, 15))
    if res.get("timed_out"):
        return False
    return res.get("returncode") == 0


def _build_probe_cfg(
    repo_root: str,
    runner: str,
    line_index: dict[str, str],
    only_tests: list[str] | None,
) -> str:
    return json.dumps({
        "repo_root": repo_root,
        "runner": runner,
        "line_index": line_index,
        "only_tests": only_tests,
    })


def _empty_probe_result(runner: str, missing_runner: str | None = None) -> dict:
    return {"runner": runner, "missing_runner": missing_runner, "timed_out": False, "load_errors": [], "traces": []}


def _timeout_result(runner: str) -> dict:
    return {"runner": runner, "missing_runner": None, "timed_out": True, "load_errors": ["timeout"], "traces": []}


def _normalize_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({item for item in value if isinstance(item, str)})


def _coerce_str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _normalize_trace(trace: Any) -> dict:
    if not isinstance(trace, dict):
        trace = {}
    outcome = "PASS" if trace.get("outcome") == "PASS" else "FAIL"
    return {
        "test_id": str(trace.get("test_id", "")),
        "outcome": outcome,
        "spots_hit": _normalize_str_list(trace.get("spots_hit")),
        "env_read": _normalize_str_list(trace.get("env_read")),
        "mock_cut": bool(trace.get("mock_cut", False))}


def _parse_marker_line(line: str, marker: str) -> dict | None:
    try:
        payload = json.loads(line[len(marker):])
    except (json.JSONDecodeError, TypeError):
        return None
    if isinstance(payload, dict) and isinstance(payload.get("traces"), list):
        return payload
    return None


def _extract_probe_payload(stdout: str) -> dict | None:
    marker = "ZHIZONE_PROBE_JSON:"
    for line in reversed(stdout.splitlines()):
        if line.startswith(marker):
            return _parse_marker_line(line, marker)
    return None


def parse_probe_stdout(stdout: str, runner: str) -> dict:
    payload = _extract_probe_payload(stdout)
    if payload is None:
        return {
            "runner": runner,
            "missing_runner": None,
            "timed_out": False,
            "load_errors": ["probe_output_missing_or_invalid"],
            "traces": [],
        }
    traces = [_normalize_trace(t) for t in payload.get("traces", [])]
    load_errors = _coerce_str_list(payload.get("load_errors"))
    return {
        "runner": runner,
        "missing_runner": None,
        "timed_out": False,
        "load_errors": load_errors,
        "traces": traces,
    }


def run_python_probe(repo_root: str, code_files: list[dict], line_index: dict[str, str], python_exe: str, run_subprocess: Any, runner: str = "auto", timeout_s: int = 120, only_tests: list[str] | None = None) -> dict:
    _validate_run_args(repo_root, code_files, line_index, python_exe, run_subprocess, timeout_s)
    has_tests = _has_python_tests(code_files)
    if not has_tests:
        return _empty_probe_result("none")
    pytest_available = False
    if runner in ("auto", "pytest"):
        pytest_available = _check_pytest(python_exe, repo_root, run_subprocess, timeout_s)
    selection = select_runner(runner, has_tests, pytest_available)
    chosen = selection["runner"]
    missing = selection["missing_runner"]
    if missing is not None:
        return _empty_probe_result(chosen, missing)
    cfg_json = _build_probe_cfg(repo_root, chosen, line_index, only_tests)
    res = run_subprocess([python_exe, "-c", _PROBE_BOOTSTRAP], repo_root, None, timeout_s, cfg_json)
    if res.get("timed_out") is True:
        return _timeout_result(chosen)
    return parse_probe_stdout(str(res.get("stdout", "")), chosen)
