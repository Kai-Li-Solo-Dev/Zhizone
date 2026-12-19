"""Executable E2E acceptance and 3-zone purity tests for zhizone v0.1.0."""
import ast
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import venv

ZHIZONE_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _run_cli(*args: str) -> tuple[int, dict]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ZHIZONE_ROOT)
    res = subprocess.run(
        [sys.executable, "-m", "zhizone", *args],
        cwd=str(ZHIZONE_ROOT), env=env, capture_output=True, text=True, timeout=30,
    )
    return res.returncode, json.loads(res.stdout)


def _make_sample_repo(base: pathlib.Path) -> pathlib.Path:
    base.mkdir(parents=True, exist_ok=True)
    (base / "app").mkdir()
    (base / "tests").mkdir()
    (base / ".env").write_text("TAX_RATE=0.05\nSECRET_TOKEN=super_secret_do_not_store\n", encoding="utf-8")
    (base / "app" / "__init__.py").write_text("", encoding="utf-8")
    (base / "app" / "tax.py").write_text(
        'import os\ndef get_rate():\n    return float(os.environ.get("TAX_RATE", "0.05"))\n',
        encoding="utf-8",
    )
    (base / "app" / "pay.py").write_text(
        "from app.tax import get_rate\n"
        "def calc_discount(amount, vip=False, bulk=False):\n"
        "    if vip:\n"
        "        return round(amount * 0.9 * (1 + get_rate()), 2)\n"
        "    if bulk:\n"
        "        return round(amount * 0.85, 2)\n"
        "    return amount\n",
        encoding="utf-8",
    )
    (base / "app" / "math_util.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (base / "tests" / "test_app.py").write_text(
        "import subprocess, sys, unittest\n"
        "from app.pay import calc_discount\n"
        "from app.math_util import add\n"
        "class TestApp(unittest.TestCase):\n"
        "    def test_vip_discount(self):\n"
        "        self.assertGreater(calc_discount(100, vip=True), 0)\n"
        "    def test_math_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n"
        "    def test_cli_subprocess(self):\n"
        "        r = subprocess.run([sys.executable, '-c', 'print(1)'], capture_output=True, text=True)\n"
        "        self.assertEqual(r.returncode, 0)\n",
        encoding="utf-8",
    )
    return base


class TestZhizoneE2E(unittest.TestCase):
    def test_01_full_lock_check_dark_broken_and_reseal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _make_sample_repo(pathlib.Path(td))
            # 1. check before lock -> exit 2 (NO_LOCK)
            rc, env = _run_cli("check", "--repo", str(repo), "--json")
            self.assertEqual(rc, 2)
            self.assertEqual(env["data"]["status"], "NO_LOCK")

            # 2. lock once -> 2 SEALED, 1 UNLINKED, zero secret values stored
            rc, env = _run_cli("lock", "--repo", str(repo), "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(env["source"], "zhizone")
            self.assertEqual(env["schema_version"], "1.0.0")
            self.assertEqual(env["data"]["summary"]["sealed"], 2)
            self.assertEqual(env["data"]["summary"]["unlinked"], 1)
            self.assertEqual(env["data"]["env"]["required_keys"], ["TAX_RATE"])
            lock_raw = (repo / ".zhizone" / "lock.json").read_text(encoding="utf-8")
            self.assertNotIn("super_secret_do_not_store", lock_raw)

            # 3. comment + blank line edit -> CLEAN, exit 0
            pay = repo / "app" / "pay.py"
            orig_pay = pay.read_text(encoding="utf-8")
            pay.write_text("# harmless comment\n\n" + orig_pay, encoding="utf-8")
            rc, env = _run_cli("check", "--repo", str(repo), "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(env["data"]["status"], "CLEAN")
            self.assertEqual(env["data"]["broken"], [])

            # 4. DARK branch edit -> guided exit 0, strict exit 1 (HD-03)
            pay.write_text(orig_pay.replace("0.85", "0.80"), encoding="utf-8")
            rc_g, env_g = _run_cli("check", "--repo", str(repo), "--json")
            self.assertEqual(rc_g, 0)
            self.assertEqual(env_g["data"]["status"], "DARK_MODIFIED")
            rc_s, _ = _run_cli("check", "--repo", str(repo), "--strict", "--json")
            self.assertEqual(rc_s, 1)

            # 5. Simultaneous LIT + DARK edit -> BROKEN_LINE priority (HD-05) + exact lock pointers
            pay.write_text(orig_pay.replace("0.9", "0.88").replace("0.85", "0.80"), encoding="utf-8")
            rc, env = _run_cli("check", "--repo", str(repo), "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(env["data"]["status"], "BROKEN_LINE")
            self.assertEqual(env["data"]["lock_path"], ".zhizone/lock.json")
            self.assertEqual(len(env["data"]["broken"]), 1)
            broken_id = env["data"]["broken"][0]
            self.assertTrue(broken_id.endswith("test_vip_discount"), broken_id)
            bc = env["data"]["broken_chains"][broken_id]
            expected_ptr = "#/chains/" + broken_id.replace("~", "~0").replace("/", "~1")
            self.assertEqual(bc["lock_ref"], expected_ptr)
            self.assertTrue(len(bc["spots"]) >= 1 and bc["spots"][0]["lock_ref"].startswith("#/spots/"))
            self.assertGreater(len(lock_raw.splitlines()), 5)  # 1-entry-per-line readable lock.json
            self.assertEqual(len(env["data"]["unlinked"]), 1)
            unlinked_id = env["data"]["unlinked"][0]
            self.assertTrue(unlinked_id.endswith("test_cli_subprocess"), unlinked_id)
            self.assertTrue(len(env["data"]["dark_modified"]) >= 1)

            # 6. check --run -> re-runs ONLY broken + unlinked, auto-reseals to exit 0 (HD-04)
            rc, env = _run_cli("check", "--repo", str(repo), "--run", "--json")
            self.assertEqual(rc, 0)
            self.assertTrue(env["data"]["resealed"])
            self.assertEqual(env["data"]["rerun_tests"], sorted([broken_id, unlinked_id]))

    def test_02_missing_runner_and_timeout_exit_3(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _make_sample_repo(pathlib.Path(td) / "repo")
            no_pytest_venv = pathlib.Path(td) / "no_pytest_venv"
            venv.create(no_pytest_venv, with_pip=False)
            bare_py = str(no_pytest_venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
            rc, env = _run_cli("lock", "--repo", str(repo), "--runner", "pytest", "--python", bare_py, "--json")
            self.assertEqual(rc, 3)
            self.assertEqual(env["data"]["error_kind"], "MISSING_RUNNER")
            self.assertFalse((repo / ".zhizone" / "lock.json").exists())

            (repo / "tests" / "test_app.py").write_text(
                "import time, unittest\nclass T(unittest.TestCase):\n    def test_slow(self): time.sleep(5)\n",
                encoding="utf-8",
            )
            rc, env = _run_cli("lock", "--repo", str(repo), "--timeout", "1", "--json")
            self.assertEqual(rc, 3)
            self.assertEqual(env["data"]["error_kind"], "TIMEOUT")
            self.assertFalse((repo / ".zhizone" / "lock.json").exists())

    def test_03_corrupted_lock_exit_2_and_mock_cut_exit_1(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _make_sample_repo(pathlib.Path(td))
            (repo / ".zhizone").mkdir()
            (repo / ".zhizone" / "lock.json").write_text("{corrupt", encoding="utf-8")
            rc, _ = _run_cli("check", "--repo", str(repo), "--json")
            self.assertEqual(rc, 2)

            (repo / "tests" / "test_app.py").write_text(
                "import unittest\nfrom unittest import mock\nimport app.math_util\n"
                "class T(unittest.TestCase):\n"
                "    def test_mocked(self):\n"
                "        with mock.patch('app.math_util.add', return_value=99):\n"
                "            self.assertEqual(app.math_util.add(1, 1), 99)\n",
                encoding="utf-8",
            )
            rc_lock, env_lock = _run_cli("lock", "--repo", str(repo), "--json")
            self.assertEqual(rc_lock, 1)
            self.assertTrue(env_lock["data"]["has_gate_block"])
            self.assertEqual(env_lock["data"]["summary"]["mock_cut"], 1)
            self.assertEqual(env_lock["data"]["summary"]["failed"], 0)
            rc_chk, env_chk = _run_cli("check", "--repo", str(repo), "--json")
            self.assertEqual(rc_chk, 1)
            self.assertEqual(env_chk["data"]["status"], "BROKEN_LINE")

    def test_04_three_zone_architecture_purity(self) -> None:
        # Zone 1: 6 Core files — zero I/O, zero System/Supply imports
        forbidden_core = {"os", "pathlib", "ast", "subprocess", "sys", "zhizone.system", "zhizone.supply"}
        for name in ("in_core.py", "map_core.py", "link_core.py", "env_core.py", "line_core.py", "out_core.py"):
            tree = ast.parse((ZHIZONE_ROOT / "zhizone" / "core" / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertNotIn(a.name.split(".")[0], forbidden_core, f"{name} imported {a.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        any(node.module == f or node.module.startswith(f + ".") for f in forbidden_core),
                        f"{name} imported from {node.module}",
                    )
        # Zone 3: 4 Python Supply files — zero System imports (HD-02)
        for name in ("py_map.py", "py_link.py", "py_env.py", "py_probe.py"):
            tree = ast.parse((ZHIZONE_ROOT / "zhizone" / "supply" / "python" / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertFalse(a.name.startswith("zhizone.system"), f"{name} imported {a.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith("zhizone.system"), f"{name} imported {node.module}")
        # Zone 2: 2 System files — <= 150 lines each, zero ast imports
        for name in ("repo_io.py", "cli.py"):
            text = (ZHIZONE_ROOT / "zhizone" / "system" / name).read_text(encoding="utf-8")
            self.assertLessEqual(len(text.splitlines()), 150, f"{name} exceeded 150 lines")
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertNotEqual(a.name.split(".")[0], "ast", f"{name} imported ast")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotEqual(node.module.split(".")[0], "ast", f"{name} imported from ast")

    def test_05_adversarial_no_fake_greens_and_system_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _make_sample_repo(pathlib.Path(td))
            rc, _ = _run_cli("lock", "--repo", str(repo), "--json")
            self.assertEqual(rc, 0)

            # 1. Default-arg edit MUST break line (never false CLEAN)
            pay = repo / "app" / "pay.py"
            orig_pay = pay.read_text(encoding="utf-8")
            pay.write_text(orig_pay.replace("vip=False", "vip=True"), encoding="utf-8")
            rc, env = _run_cli("check", "--repo", str(repo), "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(env["data"]["status"], "BROKEN_LINE")

            # 2. --strict check --run reseal MUST exit 0 with CLEAN and empty dark_modified
            rc, env = _run_cli("check", "--repo", str(repo), "--run", "--strict", "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(env["data"]["status"], "CLEAN")
            self.assertEqual(env["data"]["dark_modified"], [])

            # 3. Module import edit MUST be detected (not silent CLEAN)
            pay.write_text(orig_pay.replace("from app.tax import get_rate", "from app.tax import get_rate as get_rate"), encoding="utf-8")
            rc_s, env_s = _run_cli("check", "--repo", str(repo), "--strict", "--json")
            self.assertEqual(rc_s, 1)
            self.assertNotEqual(env_s["data"]["status"], "CLEAN")

            # 4. Nonexistent --python MUST exit 3 with structured JSON (no raw traceback)
            rc, env = _run_cli("lock", "--repo", str(repo), "--python", "/nonexistent/python999", "--json")
            self.assertEqual(rc, 3)
            self.assertEqual(env["status"], "system_error")
            self.assertEqual(env["data"]["error_kind"], "SYSTEM_ERROR")

            # 5. Non-UTF-8 file MUST be recorded in skipped_or_missing (never silently dropped)
            (repo / "app" / "bad_utf8.py").write_bytes(b"\xff\xfe\x00\x01")
            rc, env = _run_cli("status", "--repo", str(repo), "--json")
            self.assertTrue(any("bad_utf8.py" in e for e in env["data"]["skipped_or_missing"]))

            # 6. Invalid --timeout <= 0 MUST return USAGE_ERROR exit 2
            rc, env = _run_cli("check", "--repo", str(repo), "--timeout", "0", "--json")
            self.assertEqual(rc, 2)
            self.assertEqual(env["data"]["status"], "USAGE_ERROR")

            # 7. Failing unittest subTest MUST fail lock (FAILED_AT_LOCK exit 1, never dropped!)
            (repo / "app" / "bad_utf8.py").unlink()
            (repo / "tests" / "test_app.py").write_text(
                "import unittest\nfrom app.math_util import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_sub(self):\n"
                "        with self.subTest(i=1):\n"
                "            self.assertEqual(add(1, 1), 999)\n",
                encoding="utf-8",
            )
            rc, env = _run_cli("lock", "--repo", str(repo), "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(env["data"]["summary"]["failed"], 1)

            # 8. Failing unittest setUpClass MUST fail closed with PROBE_ERROR exit 3 (never dropped!)
            (repo / "tests" / "test_app.py").write_text(
                "import unittest\nfrom app.math_util import add\n"
                "class A(unittest.TestCase):\n"
                "    @classmethod\n"
                "    def setUpClass(cls):\n"
                "        raise RuntimeError('boom')\n"
                "    def test_a(self):\n"
                "        self.assertEqual(add(1, 1), 2)\n"
                "class B(unittest.TestCase):\n"
                "    def test_b(self):\n"
                "        self.assertEqual(add(2, 2), 4)\n",
                encoding="utf-8",
            )
            rc, env = _run_cli("lock", "--repo", str(repo), "--runner", "unittest", "--json")
            self.assertEqual(rc, 3)
            self.assertEqual(env["data"]["error_kind"], "PROBE_ERROR")


if __name__ == "__main__":
    unittest.main()
