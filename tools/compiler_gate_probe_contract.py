"""编译器 gate 探针共享的失败与 LLVM IR 查询契约。"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Protocol, cast

from cyc.codegen.ir_backend_provider import IRBackendProvider

__all__: list[str] = [
    "COMPILER_GATE_ROOT",
    "compile_error_type",
    "compile_gate_file",
    "compile_gate_file_with_provider",
    "compiler_gate_probe_errors",
    "llvm_function_has_no_arg_signature",
    "llvm_function_ir",
    "llvm_ir_has_call",
    "llvm_ir_has_invoke",
    "llvm_ir_has_no_call_exc_flag",
    "llvm_ir_has_no_legacy_state",
    "llvm_reachable_cleanup_ir",
]

COMPILER_GATE_ROOT: Path = Path(__file__).resolve().parents[1]


class _CompileGateFile(Protocol):
    """描述 gate 探针实际使用的窄编译入口。"""

    def __call__(
        self,
        filepath: str,
        *,
        search_paths: list[str],
        compiled: dict[str, object],
        opt_level: str | int | None = 0,
    ) -> str: ...


def compile_error_type() -> type[Exception]:
    """返回编译器公开的编译失败类型。"""

    # 延迟导入避免只读取 gate contract 时装载完整 compiler composition root。
    from cyc.compiler import CompileError

    return CompileError


def compile_gate_file(
    filepath: str,
    *,
    search_paths: list[str],
    compiled: dict[str, object],
    opt_level: str | int | None = 0,
) -> str:
    """通过编译器公开入口编译单个 gate 探针。"""

    # 延迟导入保持 gate step 的 import 边界轻量，并集中 compiler 装载位置。
    from cyc.compiler import compile_file as compiler_compile_file

    compile_file = cast(_CompileGateFile, compiler_compile_file)
    return compile_file(
        filepath,
        search_paths=search_paths,
        compiled=compiled,
        opt_level=opt_level,
    )


def compile_gate_file_with_provider(
    filepath: str,
    *,
    search_paths: list[str],
    compiled: dict[str, object],
    ir_backend_provider: IRBackendProvider,
    externalize_imported_dependencies: bool = False,
    opt_level: str | int | None = 0,
) -> str:
    """通过指定测试后端编译单个 gate 探针。"""

    from cyc.compiler import compile_file as compiler_compile_file

    return compiler_compile_file(
        filepath,
        search_paths=search_paths,
        compiled=compiled,
        ir_backend_provider=ir_backend_provider,
        externalize_imported_dependencies=externalize_imported_dependencies,
        opt_level=opt_level,
    )


def compiler_gate_probe_errors() -> tuple[type[Exception], ...]:
    """返回允许单项探针转换为 fail-closed 证据的边界异常。"""

    return (
        compile_error_type(),
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    )


def llvm_function_ir(ir: str, name: str) -> str:
    """从模块 IR 中提取指定函数定义。"""

    start = 0
    while True:
        define_start = ir.find("define ", start)
        if define_start == -1:
            return ""
        line_end = ir.find("\n", define_start)
        if line_end == -1:
            line_end = len(ir)
        header = ir[define_start:line_end]
        if f'@"{name}"(' in header or f"@{name}(" in header:
            next_define = ir.find("\ndefine ", line_end)
            return ir[define_start:] if next_define == -1 else ir[define_start:next_define]
        start = line_end + 1


def llvm_reachable_cleanup_ir(module_ir: str, function_ir: str) -> str:
    """收集函数实际调用的内部 cleanup，实现跨 wrapper 的生命周期检查。

    Args:
        module_ir: 包含调用方及其内部 cleanup 函数的 LLVM 模块。
        function_ir: 待核对的调用方函数定义。

    Returns:
        调用方及可达内部 cleanup 函数的 IR 文本；无关函数不会加入。
    """
    pattern: re.Pattern[str] = re.compile(
        r'(?:call|invoke)\s+void\s+@"?(__cy_(?:container_owner_dtor|list_dtor|dict_dtor|set_dtor|tuple_dtor|array_dtor|dtor_variant|callable_clean_dtor)[A-Za-z0-9_]+)"?\s*\('
    )
    parts = [function_ir]
    seen: set[str] = set()
    index = 0
    while index < len(parts):
        for match in pattern.finditer(parts[index]):
            name = match.group(1)
            if name in seen:
                continue
            seen.add(name)
            callee = llvm_function_ir(module_ir, name)
            if callee:
                parts.append(callee)
        index += 1
    return "\n".join(parts)


def llvm_ir_has_call(ir: str, return_type: str, name: str) -> bool:
    """判断 IR 是否包含指定普通调用。"""

    return f'call {return_type} @"{name}"' in ir or f"call {return_type} @{name}" in ir


def llvm_ir_has_invoke(ir: str, return_type: str, name: str) -> bool:
    """判断 IR 是否包含指定异常感知调用。"""

    return f'invoke {return_type} @"{name}"' in ir or f"invoke {return_type} @{name}" in ir


def llvm_function_has_no_arg_signature(
    function_ir: str,
    return_type: str,
    name: str,
) -> bool:
    """判断函数定义是否具有指定的无参数签名。"""

    if not function_ir:
        return False
    header = function_ir.splitlines()[0]
    return (
        f'define {return_type} @"{name}"()' in header or f"define {return_type} @{name}()" in header
    )


def llvm_ir_has_no_legacy_state(*irs: str) -> bool:
    """判断 IR 集合是否完全不含旧异常状态。"""

    return all("__cy_legacy_exc_state" not in ir for ir in irs)


def llvm_ir_has_no_call_exc_flag(*irs: str) -> bool:
    """判断 IR 集合是否完全不含旧调用异常标记。"""

    return all("call_exc_flag" not in ir for ir in irs)
