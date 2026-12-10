"""HIR 节点来源与源码顺序模型。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "GenericParameterIdentity",
    "HirProvenance",
    "SourceDeclarationIdentity",
]


@dataclass(frozen=True, slots=True)
class SourceDeclarationIdentity:
    """当前编译图中源文件内声明的位置，不用于外部 ABI。"""

    source_path: str
    source_digest: str
    module_name: str
    module_order: int
    class_member_order: int | None


@dataclass(frozen=True, slots=True)
class GenericParameterIdentity:
    """源码声明及序号，区分同名类型形参；不编码外部 ABI。"""

    owner: SourceDeclarationIdentity
    owner_kind: Literal["function", "class"]
    index: int


@dataclass(slots=True)
class HirProvenance:
    """记录节点来源、源码顺序与导入身份。"""

    origin_module_name: str | None = None
    module_order: int | None = None
    class_member_order: int | None = None
    builtin_module: str | None = None
    imported_dependency: bool = False
    imported_public_name: str | None = None
    origin_source_path: str | None = None
    origin_source_digest: str | None = None
    span: SourceSpan | None = None
    name_span: SourceSpan | None = None
    instantiation_span: SourceSpan | None = None

    def source_declaration_identity(self) -> SourceDeclarationIdentity | None:
        """返回可证明的源声明身份；该身份不区分同一模板的不同实例。"""

        if (
            self.origin_source_path is None
            or self.origin_source_digest is None
            or self.origin_module_name is None
            or self.module_order is None
        ):
            return None
        return SourceDeclarationIdentity(
            source_path=self.origin_source_path,
            source_digest=self.origin_source_digest,
            module_name=self.origin_module_name,
            module_order=self.module_order,
            class_member_order=self.class_member_order,
        )
