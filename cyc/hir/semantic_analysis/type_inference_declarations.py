"""Declaration-level dispatch for HIR type inference."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirNode,
    HirProtocol,
    HirTypeAlias,
    HirVarDecl,
)

__all__: list[str] = [
    "TypeInferenceDeclarationHost",
    "TypeInferenceDeclarationOrchestrator",
    "infer_declaration",
]


class TypeInferenceDeclarationHost(Protocol):
    """声明分派所需的最小语义推断能力。"""

    def infer_function_declaration(self, func: HirFunction) -> None:
        """推断函数声明。"""
        ...

    def infer_class_declaration(self, cls: HirClass) -> None:
        """推断类声明。"""
        ...

    def infer_protocol_declaration(self, protocol: HirProtocol) -> None:
        """推断协议声明。"""
        ...

    def infer_variable_declaration(self, decl: HirVarDecl) -> None:
        """推断模块或函数中的变量声明。"""
        ...


@dataclass(slots=True)
class TypeInferenceDeclarationOrchestrator:
    """拥有声明类型分派顺序，避免 composition root 直接承载分派逻辑。"""

    host: TypeInferenceDeclarationHost

    def run(self, node: HirNode) -> None:
        """将一个声明交给其唯一的语义推断职责。"""

        infer_declaration(self.host, node)


def infer_declaration(host: TypeInferenceDeclarationHost, node: HirNode) -> None:
    """按 HIR 声明类型分派推断，类型别名由独立预处理阶段解析。"""

    if isinstance(node, HirFunction):
        host.infer_function_declaration(node)
    elif isinstance(node, HirClass):
        host.infer_class_declaration(node)
    elif isinstance(node, HirProtocol):
        host.infer_protocol_declaration(node)
    elif isinstance(node, HirVarDecl):
        host.infer_variable_declaration(node)
    elif isinstance(node, HirTypeAlias):
        return
