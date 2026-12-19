from collections.abc import Iterable
from typing import Any

LOCK_SCHEMA_VERSION: str = "1.0.0"

LOCK_STATUSES: tuple[str, ...] = (
    "SEALED",
    "UNLINKED",
    "FAILED_AT_LOCK",
    "MOCK_CUT",
)

CHECK_STATUSES: tuple[str, ...] = (
    "NO_LOCK",
    "BROKEN_LINE",
    "DARK_MODIFIED",
    "CLEAN",
)

DEFAULT_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "dist",
        "build",
        ".pytest_cache",
        "prototype",
        ".zhiyi",
        ".zhizone",
        "units",
        "examples",
        "benchmarks",
        "node_modules",
        "target",
    }
)


def _is_invalid_raw_path(cleaned: str) -> bool:
    if not cleaned.strip() or cleaned.startswith("/"):
        return True
    return len(cleaned) >= 2 and cleaned[0].isalpha() and cleaned[1] == ":"


def _split_rel_parts(cleaned: str) -> list[str]:
    parts: list[str] = []
    for seg in cleaned.split("/"):
        if seg == "..":
            raise ValueError(f"parent traversal not allowed: {cleaned!r}")
        if seg not in ("", "."):
            parts.append(seg)
    return parts


def normalize_rel_path(path: str) -> str:
    if not isinstance(path, str):
        raise ValueError("path must be a string")
    cleaned = path.replace("\\", "/")
    if _is_invalid_raw_path(cleaned):
        raise ValueError(f"invalid relative path: {path!r}")
    parts = _split_rel_parts(cleaned)
    if not parts:
        raise ValueError(f"empty relative path: {path!r}")
    return "/".join(parts)


def is_in_product_scope(
    rel_path: str,
    skip_dirs: Iterable[str] | None = None,
) -> bool:
    parts = normalize_rel_path(rel_path).split("/")
    skipped = DEFAULT_SKIP_DIRS if skip_dirs is None else set(skip_dirs)
    has_dot = any(seg.startswith(".") for seg in parts)
    return (not has_dot) and skipped.isdisjoint(parts[:-1])


def is_test_path(rel_path: str) -> bool:
    parts = normalize_rel_path(rel_path).split("/")
    name = parts[-1]
    return (
        parts[0] == "tests"
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


def validate_file_record(record: Any) -> dict[str, str]:
    if not isinstance(record, dict):
        raise ValueError("file record must be a dict")
    rel_path = normalize_rel_path(record.get("rel_path"))
    ext = record.get("ext")
    text = record.get("text")
    if not isinstance(ext, str) or not isinstance(text, str):
        raise ValueError("file record 'ext' and 'text' must be strings")
    return {"rel_path": rel_path, "ext": ext.lower(), "text": text}


def _is_valid_spot(item: Any) -> bool:
    if not isinstance(item, list) or len(item) != 3:
        return False
    return (
        isinstance(item[0], str)
        and isinstance(item[1], str)
        and isinstance(item[2], bool)
    )


def _validate_spots(spots: Any) -> str | None:
    if not isinstance(spots, list):
        return "lock 'spots' must be a list"
    for item in spots:
        if not _is_valid_spot(item):
            return "each spot must be [str, str, bool]"
    return None


def _is_valid_spot_idxs(idxs: Any) -> bool:
    if not isinstance(idxs, list):
        return False
    for idx in idxs:
        if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0:
            return False
    return True


def _is_valid_chain_entry(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    return (
        entry.get("status") in LOCK_STATUSES
        and _is_valid_spot_idxs(entry.get("spot_idxs"))
    )


def _validate_chains(chains: Any) -> str | None:
    if not isinstance(chains, dict):
        return "lock 'chains' must be a dict"
    for key, entry in chains.items():
        if not isinstance(key, str) or not _is_valid_chain_entry(entry):
            return "invalid chain entry in lock 'chains'"
    return None


def validate_lock_schema(old_lock: Any) -> dict[str, Any]:
    if old_lock is None:
        return {"lock": None, "error": None}
    if not isinstance(old_lock, dict):
        return {"lock": None, "error": "lock must be a dict"}
    if old_lock.get("schema_version") != LOCK_SCHEMA_VERSION:
        return {"lock": None, "error": "unsupported or missing lock schema_version"}
    spots_err = _validate_spots(old_lock.get("spots"))
    if spots_err is not None:
        return {"lock": None, "error": spots_err}
    chains_err = _validate_chains(old_lock.get("chains"))
    if chains_err is not None:
        return {"lock": None, "error": chains_err}
    return {"lock": old_lock, "error": None}


def _normalize_code_files(
    code_files: Any,
    skip_dirs: Iterable[str] | None,
) -> tuple[list[dict[str, str]], int]:
    if not isinstance(code_files, list):
        raise ValueError("code_files must be a list")
    kept: list[dict[str, str]] = []
    dropped = 0
    for record in code_files:
        norm = validate_file_record(record)
        if is_in_product_scope(norm["rel_path"], skip_dirs):
            kept.append(norm)
        else:
            dropped += 1
    return kept, dropped


def _normalize_meta_files(meta_files: Any) -> list[dict[str, str]]:
    if not isinstance(meta_files, list):
        raise ValueError("meta_files must be a list")
    return [validate_file_record(record) for record in meta_files]


def _normalize_read_errors(read_errors: Any) -> list[str]:
    if read_errors is None:
        return []
    if not isinstance(read_errors, list):
        raise ValueError("read_errors must be a list")
    for item in read_errors:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("each read_error must be a non-empty string")
    return list(read_errors)


def normalize_intake(
    code_files: list[dict[str, Any]],
    meta_files: list[dict[str, Any]],
    old_lock: Any = None,
    skip_dirs: Iterable[str] | None = None,
    read_errors: list[str] | None = None,
) -> dict[str, Any]:
    kept_code, dropped_count = _normalize_code_files(code_files, skip_dirs)
    kept_meta = _normalize_meta_files(meta_files)
    lock_res = validate_lock_schema(old_lock)
    skipped = _normalize_read_errors(read_errors)
    return {
        "code_files": kept_code,
        "meta_files": kept_meta,
        "dropped_code_count": dropped_count,
        "skipped_or_missing": skipped,
        "lock": lock_res["lock"],
        "lock_error": lock_res["error"],
    }
