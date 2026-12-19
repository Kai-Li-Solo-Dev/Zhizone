"""Python Supply 2/4: py_link — Python import/call/CLI/spec edge extractor from shared AST cache."""
import ast
import re
from typing import Any

from zhizone.core import in_core
from zhizone.supply.python import py_map

WANTED_PATTERNS: tuple[str, ...] = ("structure_map.md", "units/*/spec.md")
_BACKTICK_RE = re.compile(r"`([^`]+)`")
_INVALID_PATH_CHARS = (" ", "*", "<", ">")
_DYNAMIC_TARGET = "<dynamic>"
_EXPR_OWNER = "<expr>"
_MODULE_QUAL = "<module>"


def _import_node_edges(rel_path: str, node: ast.AST) -> list[dict]:
    if isinstance(node, ast.Import):
        return [{"from": rel_path, "to": alias.name, "kind": "direct"} for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        return [{"from": rel_path, "to": node.module or ".", "kind": "direct"}]
    return []


def _import_edges(rel_path: str, tree: ast.AST) -> list[dict]:
    edges: list[dict] = []
    for node in ast.walk(tree):
        edges.extend(_import_node_edges(rel_path, node))
    return edges


def _attribute_edges(src_id: str, rel_path: str, node: ast.Call) -> list[dict]:
    func = node.func
    owner = func.value.id if isinstance(func.value, ast.Name) else _EXPR_OWNER
    edges = [{"from": src_id, "to": f"{owner}.{func.attr}", "kind": "opaque"}]
    if func.attr != "add_parser" or not node.args:
        return edges
    arg = node.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        edges.append({"from": rel_path, "to": f"cli:{arg.value}", "kind": "cli"})
    return edges


def _call_edges(src_id: str, rel_path: str, node: ast.Call) -> list[dict]:
    func = node.func
    if isinstance(func, ast.Name):
        return [{"from": src_id, "to": func.id, "kind": "direct"}]
    if isinstance(func, ast.Attribute):
        return _attribute_edges(src_id, rel_path, node)
    return [{"from": src_id, "to": "<dynamic>", "kind": "opaque"}]


def _walk_calls_rec(rel_path: str, node: ast.AST, qual_stack: list[str], edges: list[dict]) -> None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        qual_stack.append(node.name)
        for child in ast.iter_child_nodes(node):
            _walk_calls_rec(rel_path, child, qual_stack, edges)
        qual_stack.pop()
        return
    if isinstance(node, ast.Call):
        qual = ".".join(qual_stack)
        src_id = f"{rel_path}::{qual}" if qual else f"{rel_path}::{_MODULE_QUAL}"
        edges.extend(_call_edges(src_id, rel_path, node))
    for child in ast.iter_child_nodes(node):
        _walk_calls_rec(rel_path, child, qual_stack, edges)


def _walk_calls(rel_path: str, tree: ast.AST) -> list[dict]:
    edges: list[dict] = []
    _walk_calls_rec(rel_path, tree, [], edges)
    return edges


def _is_spec_file(rel_path: str) -> bool:
    if rel_path == "structure_map.md":
        return True
    parts = rel_path.split("/")
    return len(parts) == 3 and parts[0] == "units" and parts[2] == "spec.md"


def _is_valid_py_path(path: str) -> bool:
    if not path.endswith(".py"):
        return False
    if path.startswith("/"):
        return False
    if ".." in path:
        return False
    if any(ch in path for ch in _INVALID_PATH_CHARS):
        return False
    return True


def _extract_backtick_py_paths(text: str) -> list[str]:
    results: list[str] = []
    for match in _BACKTICK_RE.finditer(text):
        path = match.group(1)
        if _is_valid_py_path(path):
            results.append(path)
    return results


def _spec_edges(meta_files: list[dict]) -> tuple[list[dict], list[str]]:
    edges: list[dict] = []
    declared: list[str] = []
    for mf in meta_files:
        rel_path = mf["rel_path"]
        if not _is_spec_file(rel_path):
            continue
        for raw_path in _extract_backtick_py_paths(mf["text"]):
            norm = in_core.normalize_rel_path(raw_path)
            declared.append(norm)
            edges.append({"from": rel_path, "to": norm, "kind": "spec"})
    return edges, declared


def _dedupe_and_sort(raw_edges, declared_files) -> dict:
    seen = set()
    unique_edges = []
    for e in raw_edges:
        key = (e["from"], e["to"], e["kind"])
        if key not in seen:
            seen.add(key)
            unique_edges.append(e)
    unique_edges.sort(key=lambda e: (e["from"], e["to"], e["kind"]))
    return {"raw_edges": unique_edges, "declared_files": sorted(set(declared_files))}


def extract_python_links(ast_cache: dict[str, ast.AST], meta_files: list[dict]) -> dict:
    if not isinstance(ast_cache, dict):
        raise ValueError("ast_cache must be a dict")
    if not isinstance(meta_files, list):
        raise ValueError("meta_files must be a list")
    raw_edges = []
    for rel_path, tree in ast_cache.items():
        raw_edges.extend(_import_edges(rel_path, tree))
        raw_edges.extend(_walk_calls(rel_path, tree))
    spec_edges, declared = _spec_edges(meta_files)
    raw_edges.extend(spec_edges)
    return _dedupe_and_sort(raw_edges, declared)


def extract_python_links_from_sources(code_files: list[dict], meta_files: list[dict]) -> dict:
    if not isinstance(code_files, list):
        raise ValueError("code_files must be a list")
    if not isinstance(meta_files, list):
        raise ValueError("meta_files must be a list")
    ast_cache = py_map.extract_python_map(code_files)["ast_cache"]
    return extract_python_links(ast_cache, meta_files)
