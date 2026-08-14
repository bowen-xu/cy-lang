from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir

__all__: list[str] = []



def run(state: Any) -> Any:

    def compile_dependency_module_global_tuple_dict_list_lifecycle(
        case_dir: Path,
    ) -> tuple[str, str, str]:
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
