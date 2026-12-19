from typing import Any

from zhizone.core.in_core import normalize_rel_path

EDGE_KINDS: tuple[str, ...] = ("direct", "opaque", "cli", "spec")


def _require_non_empty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"edge '{field}' must be a non-empty string")
    return value.strip()


def _validate_repo_map_nodes(repo_map: Any) -> dict[str, Any]:
    if not isinstance(repo_map, dict):
        raise ValueError("repo_map must be a dict")
    nodes = repo_map.get("nodes")
    if not isinstance(nodes, dict):
        raise ValueError("repo_map['nodes'] must be a dict")
    return nodes


def _dedupe_sort_edges(raw_edges: list[Any]) -> list[dict[str, str]]:
    unique: dict[tuple[str, str, str], dict[str, str]] = {}
    for raw in raw_edges:
        edge = validate_edge(raw)
        key = (edge["from"], edge["to"], edge["kind"])
        unique[key] = edge
    return [unique[key] for key in sorted(unique)]


def _normalize_declared_files(declared_files: Any) -> list[str]:
    if not isinstance(declared_files, list):
        raise ValueError("declared_files must be a list")
    normalized = {normalize_rel_path(path) for path in declared_files}
    return sorted(normalized)


def _collect_prod_files(nodes: dict[str, Any]) -> set[str]:
    prod_files: set[str] = set()
    for node in nodes.values():
        if isinstance(node, dict) and node.get("is_test") is False:
            prod_files.add(normalize_rel_path(node.get("file")))
    return prod_files


def validate_edge(edge: Any) -> dict[str, str]:
    if not isinstance(edge, dict):
        raise ValueError("edge must be a dict")
    src = _require_non_empty_str(edge.get("from"), "from")
    dst = _require_non_empty_str(edge.get("to"), "to")
    kind = edge.get("kind")
    if not isinstance(kind, str) or kind not in EDGE_KINDS:
        raise ValueError(f"invalid edge kind: {kind!r}")
    return {"from": src, "to": dst, "kind": kind}


def build_link_graph(repo_map: Any, raw_edges: Any) -> dict[str, Any]:
    _validate_repo_map_nodes(repo_map)
    if not isinstance(raw_edges, list):
        raise ValueError("raw_edges must be a list")
    edges: list[dict[str, str]] = []
    opaque_edges: list[dict[str, str]] = []
    for edge in _dedupe_sort_edges(raw_edges):
        if edge["kind"] == "opaque":
            opaque_edges.append(edge)
        else:
            edges.append(edge)
    return {
        "edges": edges,
        "opaque_edges": opaque_edges,
        "direct_count": len(edges),
        "opaque_count": len(opaque_edges),
        "edge_count": len(edges) + len(opaque_edges),
    }


def detect_spec_drift(repo_map: Any, declared_files: Any) -> dict[str, Any]:
    nodes = _validate_repo_map_nodes(repo_map)
    declared = _normalize_declared_files(declared_files)
    if not declared:
        return {
            "has_drift": False,
            "missing_files": [],
            "unregistered_files": [],
        }
    declared_set = set(declared)
    prod_set = _collect_prod_files(nodes)
    missing_files = sorted(declared_set - prod_set)
    unregistered_files = sorted(prod_set - declared_set)
    return {
        "has_drift": bool(missing_files or unregistered_files),
        "missing_files": missing_files,
        "unregistered_files": unregistered_files,
    }
