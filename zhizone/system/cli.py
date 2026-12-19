"""System Unit 2/2: cli — Universal 3-command CLI (lock | check [--run] | status)."""
import argparse
import json
import pathlib
import sys
from typing import Any

from zhizone.core import env_core, in_core, line_core, link_core, map_core, out_core
from zhizone.supply.python import py_env, py_link, py_map, py_probe
from zhizone.system import repo_io


def _collect_wanted_patterns() -> tuple[str, ...]:
    return py_map.WANTED_PATTERNS + py_link.WANTED_PATTERNS + py_env.WANTED_PATTERNS + py_probe.WANTED_PATTERNS


def _run_static_stages(repo_root: str, load_lock: bool, skip_dirs: frozenset[str] | None) -> dict[str, Any]:
    raw_io = repo_io.read_repo_inputs(repo_root, _collect_wanted_patterns(), skip_dirs=skip_dirs)
    old_lock, lock_read_err = repo_io.read_lock_file(repo_root) if load_lock else (None, None)
    intake = in_core.normalize_intake(
        raw_io["code_files"], raw_io["meta_files"], old_lock=old_lock,
        skip_dirs=skip_dirs, read_errors=raw_io["read_errors"],
    )
    py_mapped = py_map.extract_python_map(intake["code_files"])
    repo_map = map_core.build_repo_map(intake["code_files"], py_mapped["raw_nodes"])
    py_linked = py_link.extract_python_links(py_mapped["ast_cache"], intake["meta_files"])
    link_graph = link_core.build_link_graph(repo_map, py_linked["raw_edges"])
    spec_drift = link_core.detect_spec_drift(repo_map, py_linked["declared_files"])
    raw_signals = py_env.extract_python_env(py_mapped["ast_cache"], intake["meta_files"])
    env_report = env_core.reconcile_env_signals(link_graph, raw_signals)
    return {
        "intake": intake, "lock_read_err": lock_read_err, "line_index": py_mapped["line_index"],
        "repo_map": repo_map, "link_graph": link_graph, "spec_drift": spec_drift, "env_report": env_report,
    }


def _handle_lock(repo_root: str, st: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    probe = py_probe.run_python_probe(
        repo_root, st["intake"]["code_files"], st["line_index"],
        args.python, repo_io.run_subprocess, runner=args.runner, timeout_s=args.timeout,
    )
    res = line_core.seal_lock(
        pathlib.Path(repo_root).resolve().name, st["repo_map"], st["link_graph"], st["env_report"], probe,
    )
    if res["sealed_ok"] and res["lock"] is not None:
        repo_io.write_lock_file(repo_root, res["lock"])
    return {
        "status": res["error_kind"] or ("BROKEN_LINE" if res["has_gate_block"] else "CLEAN"),
        "error_kind": res["error_kind"], "has_gate_block": res["has_gate_block"],
        "lock_path": ".zhizone/lock.json" if (res["sealed_ok"] and res["lock"] is not None) else None,
        "summary": res["summary"], "env": st["env_report"], "spec_drift": st["spec_drift"],
        "skipped_or_missing": st["intake"]["skipped_or_missing"],
    }


def _handle_check(repo_root: str, st: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    sk = st["intake"]["skipped_or_missing"]
    if args.only == "map":
        return {"status": "CLEAN", "prod_spot_count": st["repo_map"]["prod_spot_count"], "zoom0_count": st["repo_map"]["zoom0_count"], "skipped_or_missing": sk}
    if args.only == "link":
        return {"status": "CLEAN", "direct_count": st["link_graph"]["direct_count"], "opaque_count": st["link_graph"]["opaque_count"], "spec_drift": st["spec_drift"], "skipped_or_missing": sk}
    if args.only == "env":
        return {"status": "CLEAN", "env": st["env_report"], "skipped_or_missing": sk}
    if st["lock_read_err"] or st["intake"]["lock_error"]:
        return {"status": "USAGE_ERROR", "error": st["lock_read_err"] or st["intake"]["lock_error"], "skipped_or_missing": st["intake"]["skipped_or_missing"]}
    chk = line_core.check_against_lock(st["repo_map"], st["intake"]["lock"])
    chk["lock_path"] = ".zhizone/lock.json" if chk["status"] != "NO_LOCK" else None
    chk["skipped_or_missing"] = st["intake"]["skipped_or_missing"]
    if args.run and chk["status"] != "NO_LOCK" and (chk["broken"] or chk["unlinked"]):
        targets = sorted(set(chk["broken"] + chk["unlinked"]))
        rerun = py_probe.run_python_probe(
            repo_root, st["intake"]["code_files"], st["line_index"],
            args.python, repo_io.run_subprocess, runner=args.runner, timeout_s=args.timeout, only_tests=targets,
        )
        resealed = line_core.reseal_after_rerun(st["repo_map"], st["intake"]["lock"], st["env_report"], rerun)
        if resealed["resealed"] and resealed["lock"] is not None:
            repo_io.write_lock_file(repo_root, resealed["lock"])
            return {"status": "CLEAN", "resealed": True, "lock_path": ".zhizone/lock.json", "rerun_tests": targets, "broken": [], "broken_chains": {}, "unlinked": chk["unlinked"], "dark_modified": [], "skipped_or_missing": st["intake"]["skipped_or_missing"]}
        err_kind = resealed["status"] if resealed["status"] in ("TIMEOUT", "MISSING_RUNNER", "PROBE_ERROR") else None
        return {"status": resealed["status"], "error_kind": err_kind, "resealed": False, "lock_path": ".zhizone/lock.json", "rerun_tests": targets, "broken": chk["broken"], "broken_chains": chk["broken_chains"], "unlinked": chk["unlinked"], "dark_modified": chk["dark_modified"], "skipped_or_missing": st["intake"]["skipped_or_missing"]}
    return chk


def _handle_status(st: dict[str, Any]) -> dict[str, Any]:
    chk = line_core.check_against_lock(st["repo_map"], st["intake"]["lock"])
    return {
        **chk, "lock_path": ".zhizone/lock.json" if chk["status"] != "NO_LOCK" else None,
        "prod_spot_count": st["repo_map"]["prod_spot_count"],
        "zoom0_count": st["repo_map"]["zoom0_count"], "env": st["env_report"],
        "skipped_or_missing": st["intake"]["skipped_or_missing"],
    }


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="zhizone", description="Deterministic 4-stage incremental verification engine")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("lock", "check", "status"):
        sp = sub.add_parser(name)
        sp.add_argument("--repo", default=".")
        sp.add_argument("--json", action="store_true")
        sp.add_argument("--strict", action="store_true")
        sp.add_argument("--timeout", type=int, default=None)
        sp.add_argument("--python", default=None)
        sp.add_argument("--runner", choices=["auto", "pytest", "unittest"], default=None)
        if name == "check":
            sp.add_argument("--run", action="store_true", help="Re-run broken + unlinked tests and auto-reseal")
            sp.add_argument("--only", choices=["map", "link", "env"], default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    preset = "strict" if args.strict else "guided"
    try:
        cfg = repo_io.load_zhizone_config(args.repo)
        args.timeout = args.timeout if args.timeout is not None else int(cfg.get("timeout", 120))
        args.python = args.python or str(cfg.get("python", sys.executable))
        args.runner = args.runner or str(cfg.get("runner", "auto"))
        preset = "strict" if args.strict else str(cfg.get("preset", "guided"))
        skip_dirs = frozenset(cfg["skip_dirs"]) if isinstance(cfg.get("skip_dirs"), list) else None
        if args.timeout <= 0 or preset not in ("guided", "strict"):
            payload = {"status": "USAGE_ERROR", "error": "invalid timeout or preset"}
            preset = "strict" if args.strict else "guided"
        else:
            st = _run_static_stages(args.repo, load_lock=(args.command != "lock"), skip_dirs=skip_dirs)
            payload = _handle_lock(args.repo, st, args) if args.command == "lock" else (_handle_check(args.repo, st, args) if args.command == "check" else _handle_status(st))
    except (OSError, ValueError) as exc:
        payload = {"status": "SYSTEM_ERROR", "error_kind": "SYSTEM_ERROR", "error": str(exc)}

    envelope = out_core.build_envelope(args.command, payload, preset=preset)
    print(json.dumps(envelope, indent=2) if args.json else out_core.render_human_summary(envelope))
    return int(envelope["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
