"""Python Supply 1/4: py_map — Single-pass ast.parse cache and normalized AST Spot extraction."""
import ast
import hashlib
import sys
from typing import Any

from zhizone.core import in_core

WANTED_PATTERNS: tuple[str, ...] = ()
CONTROL_NODES: tuple[type[ast.AST], ...] = (
    ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.Return, ast.Raise, ast.Match,
)
ZOOM: int = 3
_DUMP_KW: dict[str, Any] = (
    {"include_attributes": False, "show_empty": True}
    if sys.version_info >= (3, 13)
    else {"include_attributes": False}
)


def hash_ast_text(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("text must be str")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _strip_docstring(body):
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        return body[1:]
    return body


def _hash_function(fn):
    original = fn.body
    fn.body = [s for s in _strip_docstring(original) if not isinstance(s, CONTROL_NODES)]
    try:
        return hash_ast_text(ast.dump(fn, **_DUMP_KW))
    finally:
        fn.body = original


def _hash_class(cls):
    original = cls.body
    cls.body = [s for s in _strip_docstring(original) if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
    try:
        return hash_ast_text(ast.dump(cls, **_DUMP_KW))
    finally:
        cls.body = original


def _map_node_lines(line_index, rel_path, spot_id, node):
    start = getattr(node, "lineno", None)
    if start is None:
        return
    end = getattr(node, "end_lineno", None) or start
    for ln in range(start, end + 1):
        line_index[f"{rel_path}:{ln}"] = spot_id


def _collect_control_spots(fn, fid, rel_path, line_index):
    spots = {}
    counts = {}
    stack = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, CONTROL_NODES):
            kind = type(node).__name__.lower()
            counts[kind] = counts.get(kind, 0) + 1
            spot_id = f"{fid}#{kind}_{counts[kind]}"
            spots[spot_id] = hash_ast_text(ast.dump(node, **_DUMP_KW))
            _map_node_lines(line_index, rel_path, spot_id, node)
        stack.extend(ast.iter_child_nodes(node))
    return spots


def _parse_py_file(file_info):
    if not isinstance(file_info, dict):
        return None
    if file_info.get("ext") != ".py":
        return None
    rel_path = file_info.get("rel_path")
    text = file_info.get("text")
    if not isinstance(rel_path, str) or not isinstance(text, str):
        return None
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    return (rel_path, tree)


def _emit_module_top(rel_path, is_test, body, raw_nodes, line_index):
    top = [s for s in body if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if not top:
        return
    top_hash = hash_ast_text(ast.dump(ast.Module(body=top, type_ignores=[]), **_DUMP_KW))
    raw_nodes.append({"node_id": f"{rel_path}::<module>", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::<module>#top": top_hash}})
    for stmt in top:
        _map_node_lines(line_index, rel_path, f"{rel_path}::<module>#top", stmt)


def _emit_function_node(rel_path, is_test, qual, fn, raw_nodes, line_index):
    fid = f"{rel_path}::{qual}"
    entry_id = f"{fid}#entry"
    _map_node_lines(line_index, rel_path, entry_id, fn)
    control_spots = _collect_control_spots(fn, fid, rel_path, line_index)
    spots = {f"{fid}#entry": _hash_function(fn), **control_spots}
    raw_nodes.append({"node_id": fid, "file": rel_path, "is_test": is_test, "zoom": 3, "spots": spots})


def _emit_class_node(rel_path, is_test, cls, raw_nodes, line_index):
    cls_hash = _hash_class(cls)
    class_spot_id = f"{rel_path}::{cls.name}#class"
    raw_nodes.append({"node_id": f"{rel_path}::{cls.name}", "file": rel_path, "is_test": is_test, "zoom": 3, "spots": {f"{rel_path}::{cls.name}#class": cls_hash}})
    line_index[f"{rel_path}:{cls.lineno}"] = class_spot_id
    for stmt in _strip_docstring(cls.body):
        if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _map_node_lines(line_index, rel_path, class_spot_id, stmt)
    for child in cls.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _emit_function_node(rel_path, is_test, f"{cls.name}.{child.name}", child, raw_nodes, line_index)


def _emit_file_nodes(rel_path, tree, raw_nodes, line_index):
    is_test = in_core.is_test_path(rel_path)
    body = _strip_docstring(tree.body)
    _emit_module_top(rel_path, is_test, body, raw_nodes, line_index)
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            _emit_class_node(rel_path, is_test, node, raw_nodes, line_index)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _emit_function_node(rel_path, is_test, node.name, node, raw_nodes, line_index)


def extract_python_map(code_files: list[dict]) -> dict:
    if not isinstance(code_files, list):
        raise ValueError("code_files must be list")
    raw_nodes = []
    line_index = {}
    ast_cache = {}
    for file_info in code_files:
        parsed = _parse_py_file(file_info)
        if parsed is None:
            continue
        rel_path, tree = parsed
        ast_cache[rel_path] = tree
        _emit_file_nodes(rel_path, tree, raw_nodes, line_index)
    return {"raw_nodes": raw_nodes, "line_index": line_index, "ast_cache": ast_cache}


def extract_python_nodes_only(code_files: list[dict]) -> dict:
    result = extract_python_map(code_files)
    return {"raw_nodes": result["raw_nodes"], "line_index": result["line_index"], "parsed_files": sorted(result["ast_cache"].keys())}
