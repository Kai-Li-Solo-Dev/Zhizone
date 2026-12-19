"""System Unit 1/2: repo_io — Universal disk walk, atomic lock I/O, and process-group runner."""
import fnmatch
import json
import os
import pathlib
import signal
import subprocess
import tomllib
from typing import Any

from zhizone.core import in_core

_TEXT_EXTS = frozenset({
    ".py", ".rs", ".ts", ".tsx", ".js", ".jsx", ".go", ".c", ".h", ".sh", ".toml", ".yml", ".yaml", ".json", ".md",
})


def _matches_any(rel_path: str, patterns: tuple[str, ...]) -> bool:
    base = rel_path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(rel_path, pat) or fnmatch.fnmatch(base, pat) for pat in patterns)


def read_repo_inputs(
    repo_root: str,
    wanted_meta_patterns: tuple[str, ...] = (),
    skip_dirs: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Walk repo once and return scoped code_files, declared meta_files, and read_errors (HD-01)."""
    root = pathlib.Path(repo_root).resolve()
    effective_skip = skip_dirs if skip_dirs is not None else in_core.DEFAULT_SKIP_DIRS
    code_files: list[dict[str, str]] = []
    meta_files: list[dict[str, str]] = []
    read_errors: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = pathlib.Path(dirpath).relative_to(root).as_posix()
        # Prune heavy non-code dirs unless a declared meta pattern could live under them (e.g., units/)
        pruned: list[str] = []
        for d in sorted(dirnames):
            if d in {".git", "__pycache__", ".venv", "venv", "node_modules", "target", ".pytest_cache"}:
                continue
            pruned.append(d)
        dirnames[:] = pruned

        for fname in sorted(filenames):
            rel = fname if rel_dir == "." else f"{rel_dir}/{fname}"
            in_code = in_core.is_in_product_scope(rel, effective_skip)
            is_meta = _matches_any(rel, wanted_meta_patterns)
            if not in_code and not is_meta:
                continue
            ext = pathlib.Path(fname).suffix.lower()
            if in_code and not is_meta and ext not in _TEXT_EXTS:
                continue
            full = pathlib.Path(dirpath) / fname
            try:
                text = full.read_text(encoding="utf-8")
            except OSError as exc:
                read_errors.append(f"{rel}: {type(exc).__name__}")
                continue
            except UnicodeDecodeError:
                read_errors.append(f"{rel}: UnicodeDecodeError")
                continue
            rec = {"rel_path": rel, "ext": ext, "text": text}
            if in_code:
                code_files.append(rec)
            if is_meta:
                meta_files.append(rec)

    return {"code_files": code_files, "meta_files": meta_files, "read_errors": read_errors}


def read_lock_file(repo_root: str) -> tuple[dict[str, Any] | None, str | None]:
    lock_path = pathlib.Path(repo_root).resolve() / ".zhizone" / "lock.json"
    if not lock_path.is_file():
        return (None, None)
    try:
        return (json.loads(lock_path.read_text(encoding="utf-8")), None)
    except (OSError, ValueError) as exc:
        return (None, f"corrupted lock.json: {exc}")


def _format_lock_json(lock_data: dict[str, Any]) -> str:
    d = lambda obj: json.dumps(obj, separators=(",", ":"))
    spots = ",\n".join(f"    {d(s)}" for s in lock_data.get("spots", []))
    chains = ",\n".join(f"    {d(k)}: {d(v)}" for k, v in lock_data.get("chains", {}).items())
    spots_blk = f"[\n{spots}\n  ]" if spots else "[]"
    chains_blk = f"{{\n{chains}\n  }}" if chains else "{}"
    return (
        "{\n"
        f'  "schema_version": {d(lock_data.get("schema_version"))},\n'
        f'  "repo": {d(lock_data.get("repo"))},\n'
        f'  "runner": {d(lock_data.get("runner"))},\n'
        f'  "spots": {spots_blk},\n'
        f'  "chains": {chains_blk}\n'
        "}\n"
    )


def write_lock_file(repo_root: str, lock_data: dict[str, Any]) -> str:
    lock_dir = pathlib.Path(repo_root).resolve() / ".zhizone"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / "lock.json"
    tmp_path = lock_dir / f".lock.{os.getpid()}.tmp"
    tmp_path.write_text(_format_lock_json(lock_data), encoding="utf-8")
    os.replace(tmp_path, lock_path)
    return str(lock_path)


def load_zhizone_config(repo_root: str) -> dict[str, Any]:
    cfg_path = pathlib.Path(repo_root).resolve() / "zhizone.toml"
    if not cfg_path.is_file():
        return {}
    try:
        return tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def run_subprocess(
    argv: list[str], cwd: str, env: dict[str, str] | None, timeout_s: int, stdin_text: str | None = None,
) -> dict[str, Any]:
    """Run argv with adjustable timeout and process-group (POSIX) or proc (Windows) reaping."""
    kw: dict[str, Any] = {"start_new_session": True} if os.name != "nt" else {}
    proc = subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.PIPE if stdin_text is not None else None,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw,
    )
    try:
        stdout, stderr = proc.communicate(input=stdin_text, timeout=timeout_s)
        return {"returncode": proc.returncode, "stdout": stdout, "stderr": stderr, "timed_out": False}
    except subprocess.TimeoutExpired:
        try:
            proc.terminate() if os.name == "nt" else os.killpg(proc.pid, signal.SIGTERM)
            proc.communicate(timeout=2)
        except Exception:
            try:
                proc.kill() if os.name == "nt" else os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        return {"returncode": -1, "stdout": "", "stderr": "timeout", "timed_out": True}
