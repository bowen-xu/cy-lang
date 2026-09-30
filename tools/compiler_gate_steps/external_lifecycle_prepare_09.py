"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from pathlib import Path

from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir
from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""

    def compile_dependency_module_global_tuple_dict_list_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
        """提供工具层的 compile_dependency_module_global_tuple_dict_list_lifecycle 操作。"""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(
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
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(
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
