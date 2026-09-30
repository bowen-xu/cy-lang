"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir

__all__: list[str] = []


class _CompileGateFile(Protocol):
    """描述 external lifecycle 阶段使用的窄编译入口。"""

    def __call__(
        self,
        filepath: str,
        *,
        search_paths: list[str],
        compiled: dict[str, object],
        opt_level: str | int | None = 0,
    ) -> str: ...


class _ExternalLifecyclePrepareState(Protocol):
    """声明 external lifecycle prepare-09 阶段的 state 能力。"""

    root: Path
    compile_file: _CompileGateFile
    dependency_module_global_tuple_dict_list_fini_source: str
    dependency_module_global_tuple_dict_list_rollback_source: str
    compile_dependency_module_global_tuple_dict_list_lifecycle: object
    compile_dependency_module_global_tuple_dict_list_rollback: object


def run(state: _ExternalLifecyclePrepareState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""

    def compile_dependency_module_global_tuple_dict_list_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """提供工具层的 compile_dependency_module_global_tuple_dict_list_lifecycle 操作。"""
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
        """提供工具层的 compile_dependency_module_global_tuple_dict_list_rollback 操作。"""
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
