"""Compatibility shim for the former private snapshot module."""

from cyc.profile_snapshots import (
    SCHEMA_VERSION,
    build_snapshot,
    file_sha256,
    json_safe,
    now_iso,
    relpath,
    safe_name,
    snapshot_hir,
    snapshot_mir,
    write_json,
)

__all__: list[str] = [
    "SCHEMA_VERSION",
    "build_snapshot",
    "file_sha256",
    "json_safe",
    "now_iso",
    "relpath",
    "safe_name",
    "snapshot_hir",
    "snapshot_mir",
    "write_json",
]


def __getattr__(name: str) -> object:
    """按需转发旧私有 snapshot helper，保持历史测试路径。"""

    compatibility = {
        "_file_sha256": file_sha256,
        "_json_safe": json_safe,
        "_now_iso": now_iso,
        "_relpath": relpath,
        "_safe_name": safe_name,
        "_snapshot_hir": snapshot_hir,
        "_snapshot_mir": snapshot_mir,
        "_write_json": write_json,
    }
    if name in compatibility:
        return compatibility[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
