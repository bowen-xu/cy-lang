"""Compatibility shim for the former private CLI dependency module."""

from cyc import main_dependencies as _implementation
from cyc.main_dependencies import (
    dependency_object_abi_irs,
    dependency_source_artifacts,
    dependency_source_import_abi_irs,
    dependency_source_import_artifacts,
    discover_direct_import_source_paths,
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

    if name in {
        "_dependency_lifecycle_symbols",
        "_dependency_object_abi_irs",
        "_dependency_source_artifacts",
        "_dependency_source_import_abi_irs",
        "_dependency_source_import_artifacts",
        "_dependency_source_public_function_symbols",
        "_dependency_source_public_global_symbols",
        "_discover_dependency_object_abi_sidecars",
        "_discover_direct_import_source_paths",
        "_discover_import_source_paths",
        "_export_dependency_source_public_globals",
        "_has_global_function_definition",
        "_internalize_dependency_source_non_abi_definitions",
        "_llvm_global_lifecycle_array",
        "_prepare_dependency_source_ir",
        "_qualify_dependency_source_public_functions",
        "_read_ir_inputs",
        "_rename_global_symbol",
    }:
        return _implementation.__dict__[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
