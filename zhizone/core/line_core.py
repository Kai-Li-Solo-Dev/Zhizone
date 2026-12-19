from typing import Any

from zhizone.core import env_core, map_core

SCHEMA_VERSION = "1.0.0"
GATE_BLOCK_STATUSES: frozenset[str] = frozenset({"FAILED_AT_LOCK", "MOCK_CUT"})


def _require_dict(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a dict")
    return value


def _require_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _require_int_list(value: Any, name: str) -> list[int]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list")
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            raise ValueError(f"{name} elements must be ints")
    return value


def _validate_repo_map(repo_map: Any) -> dict[str, str]:
    data = _require_dict(repo_map, "repo_map")
    return _require_dict(data.get("spot_table"), "repo_map.spot_table")


def _validate_env_report(env_report: Any) -> dict[str, Any]:
    data = _require_dict(env_report, "env_report")
    if not isinstance(data.get("required_keys"), list):
        raise ValueError("env_report.required_keys must be a list")
    return data


def _validate_probe_result(probe_result: Any) -> dict[str, Any]:
    return _require_dict(probe_result, "probe_result")


def _validate_lock(lock: Any) -> dict[str, Any]:
    data = _require_dict(lock, "lock")
    if not isinstance(data.get("spots"), list):
        raise ValueError("lock.spots must be a list")
    if not isinstance(data.get("chains"), dict):
        raise ValueError("lock.chains must be a dict")
    return data


def _validate_link_graph(link_graph: Any) -> dict[str, Any]:
    return _require_dict(link_graph, "link_graph")


def _has_missing_runner(probe_result: dict[str, Any]) -> bool:
    runner = probe_result.get("missing_runner")
    return isinstance(runner, str) and bool(runner.strip())


def _get_traces(probe_result: dict[str, Any]) -> list[Any]:
    traces = probe_result.get("traces", [])
    if not isinstance(traces, list):
        raise ValueError("probe_result.traces must be a list")
    return traces


def _extract_runner(probe_result: dict[str, Any], fallback: Any = "") -> str:
    runner = probe_result.get("runner")
    if isinstance(runner, str) and runner.strip():
        return runner
    return fallback if isinstance(fallback, str) else ""


def _filter_valid_hits(spots_hit: Any, spot_table: dict[str, str]) -> list[str]:
    if not isinstance(spots_hit, list):
        raise ValueError("trace.spots_hit must be a list")
    seen: set[str] = set()
    valid: list[str] = []
    for spot_id in spots_hit:
        if isinstance(spot_id, str) and spot_id in spot_table and spot_id not in seen:
            seen.add(spot_id)
            valid.append(spot_id)
    return valid


def _classify_trace(trace: dict[str, Any], valid_hits: list[str]) -> str:
    if trace.get("mock_cut") is True:
        return "MOCK_CUT"
    if trace.get("outcome") != "PASS":
        return "FAILED_AT_LOCK"
    if not valid_hits:
        return "UNLINKED"
    return "SEALED"


def _trace_to_chain(
    raw_trace: Any, spot_table: dict[str, str], spot_index: dict[str, int], env_report: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    trace = _require_dict(raw_trace, "trace")
    test_id = _require_nonempty_str(trace.get("test_id"), "trace.test_id")
    valid_hits = _filter_valid_hits(trace.get("spots_hit", []), spot_table)
    env_read = env_core.filter_runtime_env_keys(trace.get("env_read", []), env_report)
    status = _classify_trace(trace, valid_hits)
    spot_idxs = sorted(spot_index[spot_id] for spot_id in valid_hits)
    return test_id, {"spot_idxs": spot_idxs, "env_read": env_read, "status": status}


def _count_statuses(chains: dict[str, dict[str, Any]]) -> dict[str, int]:
    counts = {"SEALED": 0, "UNLINKED": 0, "FAILED_AT_LOCK": 0, "MOCK_CUT": 0}
    for chain in chains.values():
        status = chain.get("status")
        if status in counts:
            counts[status] += 1
    return counts


def _summarize(spots: list[list[Any]], chains: dict[str, dict[str, Any]]) -> dict[str, int]:
    counts = _count_statuses(chains)
    lit_spots = sum(1 for spot in spots if spot[2])
    return {
        "prod_spots": len(spots),
        "lit_spots": lit_spots,
        "dark_spots": len(spots) - lit_spots,
        "tests": len(chains),
        "sealed": counts["SEALED"],
        "unlinked": counts["UNLINKED"],
        "failed": counts["FAILED_AT_LOCK"],
        "mock_cut": counts["MOCK_CUT"],
    }


def _has_gate_block(chains: dict[str, dict[str, Any]]) -> bool:
    return any(chain.get("status") in GATE_BLOCK_STATUSES for chain in chains.values())


def _classify_chain(chain: Any, changed_idxs: set[int]) -> str:
    entry = _require_dict(chain, "chain")
    status = entry.get("status")
    spot_idxs = _require_int_list(entry.get("spot_idxs", []), "chain.spot_idxs")
    if status == "UNLINKED":
        return "unlinked"
    if status in GATE_BLOCK_STATUSES:
        return "broken"
    if any(idx in changed_idxs for idx in spot_idxs):
        return "broken"
    return "sealed"


def _check_status(broken: list[str], dark_modified: list[str]) -> str:
    if broken:
        return "BROKEN_LINE"
    if dark_modified:
        return "DARK_MODIFIED"
    return "CLEAN"


def _old_spot_ids(old_spots: list[Any]) -> list[str]:
    spot_ids: list[str] = []
    for entry in old_spots:
        if not isinstance(entry, list) or len(entry) != 3:
            raise ValueError("old_lock.spots entries must be [spot_id, hash, is_lit]")
        spot_ids.append(_require_nonempty_str(entry[0], "old_lock.spot_id"))
    return spot_ids


def _remap_old_chain(
    chain: Any, old_ids: list[str], new_index: dict[str, int],
) -> dict[str, Any] | None:
    entry = _require_dict(chain, "chain")
    old_idxs = _require_int_list(entry.get("spot_idxs", []), "chain.spot_idxs")
    remapped: list[int] = []
    for idx in old_idxs:
        if not (0 <= idx < len(old_ids)) or old_ids[idx] not in new_index:
            return None
        remapped.append(new_index[old_ids[idx]])
    env_read = entry.get("env_read", [])
    return {
        "spot_idxs": sorted(set(remapped)),
        "env_read": list(env_read) if isinstance(env_read, list) else [],
        "status": entry.get("status", "SEALED"),
    }


def _merge_chains(
    old_chains: dict[str, Any], old_ids: list[str],
    rerun_chains: dict[str, dict[str, Any]], new_index: dict[str, int],
) -> tuple[dict[str, dict[str, Any]], bool]:
    merged: dict[str, dict[str, Any]] = {}
    has_removed = False
    for test_id in sorted(set(old_chains) | set(rerun_chains)):
        if test_id in rerun_chains:
            merged[test_id] = rerun_chains[test_id]
            continue
        remapped = _remap_old_chain(old_chains[test_id], old_ids, new_index)
        if remapped is None:
            has_removed = True
        else:
            merged[test_id] = remapped
    return merged, has_removed


def _lit_ids_from_chains(chains: dict[str, dict[str, Any]], spot_ids: list[str]) -> set[str]:
    lit_ids: set[str] = set()
    for chain in chains.values():
        for idx in chain["spot_idxs"]:
            lit_ids.add(spot_ids[idx])
    return lit_ids


def _compose_lock(
    repo_name: Any, runner: str, spot_table: dict[str, str],
    lit_ids: set[str], chains: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    spots = [[sid, spot_table[sid], sid in lit_ids] for sid in sorted(spot_table)]
    return {
        "schema_version": SCHEMA_VERSION,
        "repo": repo_name if isinstance(repo_name, str) else "",
        "runner": runner,
        "spots": spots,
        "chains": dict(sorted(chains.items())),
    }


def _probe_failure_kind(probe: dict[str, Any]) -> str | None:
    if probe.get("timed_out") is True:
        return "TIMEOUT"
    if _has_missing_runner(probe):
        return "MISSING_RUNNER"
    errs = probe.get("load_errors")
    if isinstance(errs, list) and len(errs) > 0:
        return "PROBE_ERROR"
    return None


def _has_missing_broken(old_broken: list[str], rerun_chains: dict[str, dict[str, Any]]) -> bool:
    return any(test_id not in rerun_chains for test_id in old_broken)


def seal_lock(repo_name: str, repo_map: dict[str, Any], link_graph: dict[str, Any], env_report: dict[str, Any], probe_result: dict[str, Any]) -> dict[str, Any]:
    repo_name = _require_nonempty_str(repo_name, "repo_name")
    spot_table = _validate_repo_map(repo_map)
    _validate_link_graph(link_graph)
    env_report = _validate_env_report(env_report)
    probe = _validate_probe_result(probe_result)
    err = _probe_failure_kind(probe)
    if err is not None:
        return {"sealed_ok": False, "error_kind": err, "has_gate_block": False, "lock": None, "summary": {}}
    spot_ids = sorted(spot_table)
    spot_index = dict(zip(spot_ids, range(len(spot_ids))))
    chains: dict[str, dict[str, Any]] = {}
    for raw_trace in _get_traces(probe):
        test_id, chain = _trace_to_chain(raw_trace, spot_table, spot_index, env_report)
        chains[test_id] = chain
    lit_ids = _lit_ids_from_chains(chains, spot_ids)
    lock = _compose_lock(repo_name, _extract_runner(probe), spot_table, lit_ids, chains)
    return {"sealed_ok": True, "error_kind": None, "has_gate_block": _has_gate_block(chains), "lock": lock, "summary": _summarize(lock["spots"], chains)}


def _broken_chain_detail(test_id: str, chain: dict, old_ids: list[str], changed_idxs: set[int]) -> dict:
    ptr = test_id.replace("~", "~0").replace("/", "~1")
    status = chain.get("status")
    if status in GATE_BLOCK_STATUSES:
        return {"reason": status, "lock_ref": f"#/chains/{ptr}", "spots": []}
    hit = sorted(idx for idx in chain.get("spot_idxs", []) if idx in changed_idxs)
    spots = [
        {"idx": idx, "spot_id": old_ids[idx], "lock_ref": f"#/spots/{idx}"}
        for idx in hit
        if 0 <= idx < len(old_ids)
    ]
    return {"reason": "SPOT_CHANGED", "lock_ref": f"#/chains/{ptr}", "spots": spots}


def check_against_lock(repo_map, lock):
    spot_table = _validate_repo_map(repo_map)
    if lock is None:
        return {"status": "NO_LOCK", "sealed": 0, "broken": [], "broken_chains": {}, "unlinked": [], "dark_modified": [], "added_spots": [], "removed_spots": []}
    lock_data = _validate_lock(lock)
    old_ids = _old_spot_ids(lock_data["spots"])
    diff = map_core.diff_spot_tables(lock_data["spots"], spot_table)
    changed_idxs = set(diff["changed_idxs"])
    broken, broken_chains, unlinked, sealed = [], {}, [], 0
    for test_id, chain in sorted(lock_data["chains"].items()):
        kind = _classify_chain(chain, changed_idxs)
        if kind == "broken":
            broken.append(test_id)
            broken_chains[test_id] = _broken_chain_detail(test_id, chain, old_ids, changed_idxs)
        elif kind == "sealed":
            sealed += 1
        elif kind == "unlinked":
            unlinked.append(test_id)
    return {"status": _check_status(broken, diff["dark_modified"]), "sealed": sealed, "broken": broken, "broken_chains": broken_chains, "unlinked": unlinked, "dark_modified": diff["dark_modified"], "added_spots": diff["added_spots"], "removed_spots": diff["removed_spots"]}


def reseal_after_rerun(repo_map: dict[str, Any], old_lock: dict[str, Any], env_report: dict[str, Any], rerun_probe_result: dict[str, Any]) -> dict[str, Any]:
    spot_table = _validate_repo_map(repo_map)
    probe = _validate_probe_result(rerun_probe_result)
    err = _probe_failure_kind(probe)
    if err is not None:
        return {"resealed": False, "status": err, "lock": None}
    old_data = _validate_lock(old_lock)
    _validate_env_report(env_report)
    old_broken = check_against_lock(repo_map, old_data)["broken"]
    spot_ids = sorted(spot_table)
    new_index = dict(zip(spot_ids, range(len(spot_ids))))
    rerun_chains: dict[str, dict[str, Any]] = {}
    for raw_trace in _get_traces(probe):
        test_id, chain = _trace_to_chain(raw_trace, spot_table, new_index, env_report)
        rerun_chains[test_id] = chain
    merged, has_removed = _merge_chains(old_data["chains"], _old_spot_ids(old_data["spots"]), rerun_chains, new_index)
    if any((has_removed, _has_gate_block(merged), _has_missing_broken(old_broken, rerun_chains))):
        return {"resealed": False, "status": "BROKEN_LINE", "lock": None}
    lit_ids = _lit_ids_from_chains(merged, spot_ids)
    runner = _extract_runner(probe, old_data.get("runner", ""))
    new_lock = _compose_lock(old_data.get("repo", ""), runner, spot_table, lit_ids, merged)
    return {"resealed": True, "status": "CLEAN", "lock": new_lock}
