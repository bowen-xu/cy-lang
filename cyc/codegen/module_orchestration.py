"""LLVM module generation 的阶段编排协作者。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.mir.ir import MirModule

__all__: list[str] = ["CodegenModuleHost", "CodegenModuleOrchestrator"]


class CodegenModuleHost(Protocol):
    """声明 module-level codegen 编排所需的最小 root 能力。"""

    @property
    def module(self) -> object:
        """返回当前 backend module。"""
        ...

    def prepare_module_declarations(self, mir: MirModule) -> None:
        """准备类型、全局变量和函数声明。"""
        ...

    def emit_module_abi_indexes(self) -> None:
        """发射 module-level ABI 索引和 manifest。"""
        ...


@dataclass(slots=True)
class CodegenModuleOrchestrator:
    """拥有 LLVM module generation 的稳定阶段顺序。"""

    root: CodegenModuleHost
    function_host: FunctionCodegenHost

    def run(self, mir: MirModule) -> object:
        """按声明、函数体和 ABI 索引顺序生成 backend module。"""

        self.root.prepare_module_declarations(mir)
        for func in mir.functions:
            if func.is_external_declaration:
                continue
            self.function_host._generate_function(func)
        self.root.emit_module_abi_indexes()
        return self.root.module
