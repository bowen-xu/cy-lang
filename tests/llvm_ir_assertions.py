"""LLVM IR 测试使用的后端无关文本匹配工具。"""

from __future__ import annotations

import re


_QUOTED_IDENTIFIER_PATTERN = re.compile(r'([%@])"([^"]+)"')


def normalize_ir_identifiers(ir: str) -> str:
    """移除 LLVM 标识符的可选引号，不改变类型、指令或 ABI 文本。"""

    return _QUOTED_IDENTIFIER_PATTERN.sub(r"\1\2", ir)


def ir_symbol_pattern(name: str) -> str:
    """返回同时匹配 quoted 与 bare LLVM global symbol 的正则片段。"""

    return rf'@"?{re.escape(name)}"?'


def extract_ir_function(ir: str, name: str) -> str:
    """按稳定 symbol 名提取单个 LLVM 函数定义。

    Args:
        ir: 完整 LLVM module 文本。
        name: 不带 ``@`` 和引号的函数名。

    Returns:
        从目标 ``define`` 到下一个函数定义之前的文本。

    Raises:
        ValueError: module 中不存在目标函数定义。
    """

    header_pattern = re.compile(
        rf"^define\b[^\n]*{ir_symbol_pattern(name)}\s*\(",
        re.MULTILINE,
    )
    match = header_pattern.search(ir)
    if match is None:
        raise ValueError(f"missing LLVM function definition: {name}")
    next_definition = re.search(r"^define\b", ir[match.end() :], re.MULTILINE)
    if next_definition is None:
        return ir[match.start() :]
    end = match.end() + next_definition.start()
    return ir[match.start() : end]
