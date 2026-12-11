"""Stage implementation for a compiler gate."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir

__all__: list[str] = []


class _CompileGateFile(Protocol):
    """Describe the narrow compile entry point used by external lifecycle stages."""

    def __call__(
        self,
        filepath: str,
        *,
        search_paths: list[str],
        compiled: dict[str, object],
        opt_level: str | int | None = 0,
    ) -> str: ...


class _ExternalLifecyclePrepareState(Protocol):
    """Declare the state capabilities for the external lifecycle prepare-09 stage."""

    root: Path
    compile_file: _CompileGateFile
    dependency_module_global_tuple_dict_list_fini_source: str
    dependency_module_global_tuple_dict_list_rollback_source: str
    compile_dependency_module_global_tuple_dict_list_lifecycle: object
    compile_dependency_module_global_tuple_dict_list_rollback: object


def run(state: _ExternalLifecyclePrepareState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state for the gate stage.

    Returns:
        Updated gate state.
    """

    def compile_dependency_module_global_tuple_dict_list_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """Provide the tool-layer compile_dependency_module_global_tuple_dict_list_lifecycle operation."""
        _ = case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_tuple_dict_list_fini_source, encoding="utf-8"
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (
            ir,
            _llvm_function_ir(ir, "__cy_module_init"),
            _llvm_function_ir(ir, "__cy_module_fini"),
        )

    state.compile_dependency_module_global_tuple_dict_list_lifecycle = (
        compile_dependency_module_global_tuple_dict_list_lifecycle
    )

    def compile_dependency_module_global_tuple_dict_list_rollback(
        case_dir: Path,
    ) -> tuple[str, str]:
        """Provide the tool-layer compile_dependency_module_global_tuple_dict_list_rollback operation."""
        _ = case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        _ = path.write_text(
            state.dependency_module_global_tuple_dict_list_rollback_source,
            encoding="utf-8",
        )
        ir = state.compile_file(
            str(path),
            search_paths=[str(case_dir), str(state.root)],
            compiled={},
            opt_level=0,
        )
        return (ir, _llvm_function_ir(ir, "__cy_module_init"))

    state.compile_dependency_module_global_tuple_dict_list_rollback = (
        compile_dependency_module_global_tuple_dict_list_rollback
    )
