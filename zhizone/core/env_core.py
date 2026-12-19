from typing import Any

from zhizone.core.in_core import normalize_rel_path

SIGNAL_KINDS: tuple[str, ...] = ("required", "provided", "dynamic")
FORBIDDEN_SIGNAL_KEYS: frozenset[str] = frozenset({"value", "secret"})


def _extract_nonempty_key(raw_signal: dict[str, Any]) -> str:
    key = raw_signal.get("key")
    if not isinstance(key, str) or not key.strip():
        raise ValueError("signal 'key' must be a non-empty string")
    return key.strip()


def validate_signal(raw_signal: Any) -> dict[str, str]:
    if not isinstance(raw_signal, dict):
        raise ValueError("signal must be a dict")
    if not FORBIDDEN_SIGNAL_KEYS.isdisjoint(raw_signal):
        raise ValueError("signal must not contain secret or value fields")
    kind = raw_signal.get("kind")
    if kind not in SIGNAL_KINDS:
        raise ValueError(f"invalid signal kind: {kind!r}")
    norm_source = normalize_rel_path(raw_signal.get("source"))
    if kind == "dynamic":
        return {"kind": "dynamic", "source": norm_source}
    key = _extract_nonempty_key(raw_signal)
    return {"kind": str(kind), "key": key, "source": norm_source}


def _validate_link_graph(link_graph: Any) -> None:
    if not isinstance(link_graph, dict):
        raise ValueError("link_graph must be a dict")
    if not isinstance(link_graph.get("edges"), list):
        raise ValueError("link_graph 'edges' must be a list")
    if not isinstance(link_graph.get("opaque_edges"), list):
        raise ValueError("link_graph 'opaque_edges' must be a list")


def _collect_signals(raw_signals: list[Any]) -> tuple[set[str], set[str], int]:
    required: set[str] = set()
    provided: set[str] = set()
    dynamic_count = 0
    for raw in raw_signals:
        sig = validate_signal(raw)
        if sig["kind"] == "required":
            required.add(sig["key"])
        elif sig["kind"] == "provided":
            provided.add(sig["key"])
        else:
            dynamic_count += 1
    return required, provided, dynamic_count


def reconcile_env_signals(link_graph: Any, raw_signals: Any) -> dict[str, Any]:
    _validate_link_graph(link_graph)
    if not isinstance(raw_signals, list):
        raise ValueError("raw_signals must be a list")
    required, provided, dynamic_count = _collect_signals(raw_signals)
    missing = sorted(required - provided) if provided else []
    unused = sorted(provided - required) if provided else []
    return {
        "required_keys": sorted(required),
        "provided_keys": sorted(provided),
        "missing_keys": missing,
        "unused_keys": unused,
        "dynamic_env_count": dynamic_count,
    }


def _validate_str_list(items: Any, field_name: str) -> list[str]:
    if not isinstance(items, list):
        raise ValueError(f"{field_name} must be a list")
    for item in items:
        if not isinstance(item, str):
            raise ValueError(f"{field_name} elements must be strings")
    return items


def filter_runtime_env_keys(runtime_keys: Any, env_report: Any) -> list[str]:
    keys = _validate_str_list(runtime_keys, "runtime_keys")
    if not isinstance(env_report, dict):
        raise ValueError("env_report must be a dict")
    required = set(_validate_str_list(env_report.get("required_keys"), "required_keys"))
    matched = {k.strip() for k in keys if k.strip() in required}
    return sorted(matched)
