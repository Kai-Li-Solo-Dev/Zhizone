import hashlib
from typing import Any

from zhizone.core import in_core

VALID_ZOOMS: frozenset[int] = frozenset({0, 1, 2, 3})


def zoom0_hash(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def _validate_zoom(zoom: Any) -> int:
    if isinstance(zoom, bool) or not isinstance(zoom, int) or zoom not in VALID_ZOOMS:
        raise ValueError(f"invalid zoom level: {zoom!r}")
    return zoom


def _validate_spot_entry(spot_id: Any, digest: Any) -> None:
    if not isinstance(spot_id, str) or not spot_id.strip():
        raise ValueError("spot_id must be a non-empty string")
    if not isinstance(digest, str) or not digest.strip():
        raise ValueError("spot hash must be a non-empty string")


def _validate_node_spots(spots: Any) -> dict[str, str]:
    if not isinstance(spots, dict) or not spots:
        raise ValueError("node 'spots' must be a non-empty dict")
    cleaned: dict[str, str] = {}
    for spot_id, digest in spots.items():
        _validate_spot_entry(spot_id, digest)
        cleaned[spot_id] = digest
    return dict(sorted(cleaned.items()))


def validate_raw_node(node: Any) -> dict[str, Any]:
    if not isinstance(node, dict):
        raise ValueError("raw node must be a dict")
    node_id = node.get("node_id")
    if not isinstance(node_id, str) or not node_id.strip():
        raise ValueError("node 'node_id' must be a non-empty string")
    is_test = node.get("is_test")
    if not isinstance(is_test, bool):
        raise ValueError("node 'is_test' must be a bool")
    return {
        "node_id": node_id,
        "file": in_core.normalize_rel_path(node.get("file")),
        "is_test": is_test,
        "zoom": _validate_zoom(node.get("zoom")),
        "spots": _validate_node_spots(node.get("spots")),
    }


def build_zoom0_node(file_record: Any) -> dict[str, Any]:
    norm = in_core.validate_file_record(file_record)
    rel_path = norm["rel_path"]
    node_id = f"{rel_path}::<file>"
    return {
        "node_id": node_id,
        "file": rel_path,
        "is_test": in_core.is_test_path(rel_path),
        "zoom": 0,
        "spots": {f"{node_id}#zoom0": zoom0_hash(norm["text"])},
    }


def _index_raw_nodes(raw_nodes: Any) -> tuple[dict[str, dict[str, Any]], set[str]]:
    if not isinstance(raw_nodes, list):
        raise ValueError("raw_nodes must be a list")
    nodes: dict[str, dict[str, Any]] = {}
    covered: set[str] = set()
    for raw in raw_nodes:
        node = validate_raw_node(raw)
        if node["node_id"] in nodes:
            raise ValueError(f"duplicate node_id: {node['node_id']!r}")
        nodes[node["node_id"]] = node
        covered.add(node["file"])
    return nodes, covered


def _add_zoom0_fallbacks(
    code_files: Any,
    nodes: dict[str, dict[str, Any]],
    covered: set[str],
) -> None:
    if not isinstance(code_files, list):
        raise ValueError("code_files must be a list")
    for record in code_files:
        norm = in_core.validate_file_record(record)
        if norm["rel_path"] in covered:
            continue
        node = build_zoom0_node(norm)
        if node["node_id"] in nodes:
            raise ValueError(f"duplicate fallback node_id: {node['node_id']!r}")
        nodes[node["node_id"]] = node


def _merge_node_spots(spot_table: dict[str, str], spots: dict[str, str]) -> None:
    for spot_id, digest in spots.items():
        if spot_id in spot_table and spot_table[spot_id] != digest:
            raise ValueError(f"conflicting hash for spot_id: {spot_id!r}")
        spot_table[spot_id] = digest


def _build_spot_table(nodes: dict[str, dict[str, Any]]) -> dict[str, str]:
    spot_table: dict[str, str] = {}
    for node_id in sorted(nodes):
        node = nodes[node_id]
        if not node["is_test"]:
            _merge_node_spots(spot_table, node["spots"])
    return dict(sorted(spot_table.items()))


def build_repo_map(
    code_files: list[dict[str, Any]],
    raw_nodes: list[dict[str, Any]],
) -> dict[str, Any]:
    nodes, covered = _index_raw_nodes(raw_nodes)
    _add_zoom0_fallbacks(code_files, nodes, covered)
    sorted_nodes = dict(sorted(nodes.items()))
    spot_table = _build_spot_table(sorted_nodes)
    zoom0_count = sum(1 for node in sorted_nodes.values() if node["zoom"] == 0)
    return {
        "nodes": sorted_nodes,
        "spot_table": spot_table,
        "prod_spot_count": len(spot_table),
        "zoom0_count": zoom0_count,
    }


def _validate_locked_entry(entry: Any) -> tuple[str, str, bool]:
    if not isinstance(entry, list) or len(entry) != 3:
        raise ValueError("each locked spot must be [spot_id, old_hash, is_lit]")
    spot_id, old_hash, is_lit = entry
    _validate_spot_entry(spot_id, old_hash)
    if not isinstance(is_lit, bool):
        raise ValueError("locked spot 'is_lit' must be a bool")
    return spot_id, old_hash, is_lit


def _validate_cur_spot_table(cur_spot_table: Any) -> None:
    if not isinstance(cur_spot_table, dict):
        raise ValueError("cur_spot_table must be a dict")
    for spot_id, digest in cur_spot_table.items():
        _validate_spot_entry(spot_id, digest)


def _classify_locked_spot(
    idx: int,
    entry: tuple[str, str, bool],
    cur_spot_table: dict[str, str],
    diff: dict[str, list[Any]],
) -> None:
    spot_id, old_hash, is_lit = entry
    if spot_id not in cur_spot_table:
        diff["changed_idxs"].append(idx)
        diff["removed_spots"].append(spot_id)
    elif cur_spot_table[spot_id] != old_hash:
        diff["changed_idxs"].append(idx)
        if not is_lit:
            diff["dark_modified"].append(spot_id)


def diff_spot_tables(
    locked_spots: list[list[Any]],
    cur_spot_table: dict[str, str],
) -> dict[str, Any]:
    if not isinstance(locked_spots, list):
        raise ValueError("locked_spots must be a list")
    _validate_cur_spot_table(cur_spot_table)
    diff: dict[str, list[Any]] = {"changed_idxs": [], "dark_modified": [], "removed_spots": []}
    locked_ids: set[str] = set()
    for idx, raw_entry in enumerate(locked_spots):
        entry = _validate_locked_entry(raw_entry)
        locked_ids.add(entry[0])
        _classify_locked_spot(idx, entry, cur_spot_table, diff)
    return {
        "changed_idxs": diff["changed_idxs"],
        "dark_modified": sorted(diff["dark_modified"]),
        "added_spots": sorted(set(cur_spot_table) - locked_ids),
        "removed_spots": sorted(diff["removed_spots"]),
    }
