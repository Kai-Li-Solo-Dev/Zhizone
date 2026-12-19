"""Python Supply 3/4: py_env — AST env-read & .env* signal extractor (zero secret values)."""
import ast
import re
from typing import Any

from zhizone.core import in_core
from zhizone.supply.python import py_map

WANTED_PATTERNS: tuple[str, ...] = (".env", ".env.example", ".env.*")
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _valid_ast_items(ast_cache: dict) -> list[tuple[str, ast.AST]]:
    return [(k, v) for k, v in ast_cache.items() if isinstance(k, str) and isinstance(v, ast.AST)]


def _is_os_name(node: ast.AST) -> bool:
    return isinstance(node, ast.Name) and node.id == "os"


def _is_os_environ(node: ast.AST) -> bool:
    if not isinstance(node, ast.Attribute):
        return False
    if node.attr != "environ":
        return False
    return _is_os_name(node.value)


def _is_env_call(node: ast.Call) -> bool:
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr == "getenv":
        return _is_os_name(func.value)
    if func.attr in ("get", "pop"):
        return _is_os_environ(func.value)
    return False


def _is_environ_subscript(node: ast.AST) -> bool:
    if not isinstance(node, ast.Subscript):
        return False
    if not isinstance(node.ctx, ast.Load):
        return False
    return _is_os_environ(node.value)


def _extract_call_signal(node: ast.Call, rel_path: str) -> dict:
    if node.args:
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            key = first.value.strip()
            if key:
                return {"kind": "required", "key": key, "source": rel_path}
    return {"kind": "dynamic", "source": rel_path}


def _extract_subscript_signal(node: ast.Subscript, rel_path: str) -> dict:
    sl = node.slice
    if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
        key = sl.value.strip()
        if key:
            return {"kind": "required", "key": key, "source": rel_path}
    return {"kind": "dynamic", "source": rel_path}


def _node_signal(node: ast.AST, rel_path: str) -> dict | None:
    if isinstance(node, ast.Call) and _is_env_call(node):
        return _extract_call_signal(node, rel_path)
    if isinstance(node, ast.Subscript) and _is_environ_subscript(node):
        return _extract_subscript_signal(node, rel_path)
    return None


def _collect_ast_signals(ast_cache: dict[str, ast.Module]) -> list[dict]:
    signals: list[dict] = []
    for rel_path, tree in sorted(_valid_ast_items(ast_cache), key=lambda kv: kv[0]):
        for node in ast.walk(tree):
            sig = _node_signal(node, rel_path)
            signals += [sig] if sig is not None else []
    return signals


def _is_env_file(rel_path: str) -> bool:
    base = rel_path.rsplit("/", 1)[-1]
    return base == ".env" or base.startswith(".env.")


def _parse_env_line(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[len("export "):]
    if "=" not in stripped:
        return None
    key = stripped.split("=", 1)[0].strip()
    if not _ENV_KEY_RE.match(key):
        return None
    return key


def _meta_item_signals(item: dict) -> list[dict]:
    if not isinstance(item, dict):
        return []
    rel_path = item.get("rel_path", "")
    text = item.get("text", "")
    if not (isinstance(rel_path, str) and isinstance(text, str) and _is_env_file(rel_path)):
        return []
    source = in_core.normalize_rel_path(rel_path)
    keys = filter(lambda k: k is not None, map(_parse_env_line, text.splitlines()))
    return [{"kind": "provided", "key": k, "source": source} for k in keys]


def _collect_meta_signals(meta_files: list[dict]) -> list[dict]:
    signals: list[dict] = []
    for item in meta_files:
        signals.extend(_meta_item_signals(item))
    return signals


def _dedupe_and_sort(signals: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    result: list[dict] = []
    for sig in signals:
        key = (sig["kind"], sig.get("key", ""), sig["source"])
        if key in seen:
            continue
        seen.add(key)
        result.append(sig)
    result.sort(key=lambda s: (s["kind"], s.get("key", ""), s["source"]))
    return result


def extract_python_env(ast_cache: dict[str, ast.Module], meta_files: list[dict]) -> list[dict]:
    if not isinstance(ast_cache, dict):
        raise ValueError("ast_cache must be a dict")
    if not isinstance(meta_files, list):
        raise ValueError("meta_files must be a list")
    signals = _collect_ast_signals(ast_cache) + _collect_meta_signals(meta_files)
    return _dedupe_and_sort(signals)


def extract_python_env_from_sources(code_files: list[dict], meta_files: list[dict]) -> list[dict]:
    if not isinstance(code_files, list):
        raise ValueError("code_files must be a list")
    if not isinstance(meta_files, list):
        raise ValueError("meta_files must be a list")
    ast_cache = py_map.extract_python_map(code_files)["ast_cache"]
    return extract_python_env(ast_cache, meta_files)
