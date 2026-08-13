"""编译器 gate 探针共享的失败与 LLVM IR 查询契约。"""

from __future__ import annotations

import subprocess

__all__: list[str] = [
    "compiler_gate_probe_errors",
    "llvm_function_has_no_arg_signature",
    "llvm_function_ir",
    "llvm_ir_has_call",
    "llvm_ir_has_invoke",
    "llvm_ir_has_no_call_exc_flag",
    "llvm_ir_has_no_legacy_state",
]


def compiler_gate_probe_errors() -> tuple[type[Exception], ...]:
    """返回允许单项探针转换为 fail-closed 证据的边界异常。"""

    # 延迟导入避免只读取 gate contract 时装载完整 compiler composition root。
    from cyc.compiler import CompileError

    return (
        CompileError,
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
        if f'@"{name}"' in header or f"@{name}" in header:
            next_define = ir.find("\ndefine ", line_end)
            return ir[define_start:] if next_define == -1 else ir[define_start:next_define]
        start = line_end + 1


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
        f'define {return_type} @"{name}"()' in header
        or f"define {return_type} @{name}()" in header
    )


def llvm_ir_has_no_legacy_state(*irs: str) -> bool:
    """判断 IR 集合是否完全不含旧异常状态。"""

    return all("__cy_legacy_exc_state" not in ir for ir in irs)


def llvm_ir_has_no_call_exc_flag(*irs: str) -> bool:
    """判断 IR 集合是否完全不含旧调用异常标记。"""

    return all("call_exc_flag" not in ir for ir in irs)
