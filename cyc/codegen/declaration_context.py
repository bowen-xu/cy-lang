"""保存 LLVM codegen 所需的已解析 HIR 声明上下文。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from cyc.hir.nodes import HirClass, HirProtocol

__all__: list[str] = ["CodegenDeclarationContext"]


@dataclass(slots=True)
class CodegenDeclarationContext:
    """为 codegen collaborators 提供稳定的 class/protocol 声明索引。"""

    classes: list[HirClass] = field(default_factory=list)
    protocols: list[HirProtocol] = field(default_factory=list)
    class_map: dict[str, HirClass] = field(default_factory=dict, init=False)
    protocol_map: dict[str, HirProtocol] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.set_classes(self.classes)
        self.set_protocols(self.protocols)

    @classmethod
    def from_declarations(
        cls,
        classes: Iterable[HirClass] = (),
        protocols: Iterable[HirProtocol] = (),
    ) -> CodegenDeclarationContext:
        """从已解析声明构造 codegen 使用的名称索引。

        Args:
            classes: 已完成语义解析的 class 声明。
            protocols: 已完成语义解析的 protocol 声明。

        Returns:
            同时持有声明顺序与名称索引的上下文。
        """

        return cls(classes=list(classes), protocols=list(protocols))

    def set_classes(self, classes: Iterable[HirClass]) -> None:
        """更新 class 声明及其名称索引。

        Args:
            classes: 新的 class 声明序列。
        """

        self.classes = list(classes)
        self.class_map = {hir_class.name: hir_class for hir_class in self.classes}

    def set_protocols(self, protocols: Iterable[HirProtocol]) -> None:
        """更新 protocol 声明及其名称索引。

        Args:
            protocols: 新的 protocol 声明序列。
        """

        self.protocols = list(protocols)
        self.protocol_map = {
            protocol.name: protocol for protocol in self.protocols
        }
