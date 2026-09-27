"""Compatibility shim for the former private CLI dependency module."""

from cyc.main_dependencies import (
    dependency_object_abi_irs,
    dependency_source_artifacts,
    dependency_source_import_abi_irs,
    dependency_source_import_artifacts,
    discover_direct_import_source_paths,
    discover_dependency_object_abi_sidecars,
    discover_import_source_paths,
    read_ir_inputs,
)

__all__: list[str] = [
    "dependency_object_abi_irs",
    "dependency_source_artifacts",
    "dependency_source_import_abi_irs",
    "dependency_source_import_artifacts",
    "discover_direct_import_source_paths",
    "discover_import_source_paths",
    "read_ir_inputs",
]


def __getattr__(name: str) -> object:
    """按需转发旧私有 helper，保持历史测试与插件导入路径。"""

    if name == "_discover_dependency_object_abi_sidecars":
        return discover_dependency_object_abi_sidecars
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
