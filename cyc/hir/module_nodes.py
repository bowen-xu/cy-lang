"""HIR 模块与作用域节点定义。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import override

from cyc.hir.declaration_nodes import (
    HirDecorator,
)
from cyc.hir.metadata import HirImportMetadata, HirModuleMetadata
from cyc.hir.overloader import BindingMode, HirScope
from cyc.hir.type_nodes import (
    HirNode,
)

__all__: list[str] = [
    "HirImport",
    "HirModule",
    "HirResolvedImport",
    "HirScope",
]


@dataclass
class HirImport(HirNode):
    """源码中的 import 声明。"""

    module: str
    names: list[tuple[str, str | None]] = field(default_factory=list)
    is_wildcard: bool = False
    is_namespace_import: bool = False
    decorators: list[str] = field(default_factory=list)
    decorator_calls: list[HirDecorator] = field(default_factory=list)
    import_metadata: HirImportMetadata[HirModule, HirResolvedImport] = field(
        default_factory=HirImportMetadata,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"Import({self.module})"


@dataclass
class HirResolvedImport:
    """按源码顺序解析完成的一条 import 名称绑定。"""

    local_name: str
    imported_module: HirModule
    source_name: str
    mode: BindingMode = "replace"


@dataclass
class HirModule(HirNode):
    """作为编译单元的顶层 HIR 模块。"""

    name: str
    imports: list[HirImport] = field(default_factory=list)
    declarations: list[HirNode] = field(default_factory=list)
    body: list[HirNode] = field(default_factory=list)
    scope: HirScope | None = None
    global_scope: HirScope | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    source_path: str | None = field(default=None, init=False, repr=False, compare=False)
    source_digest: str | None = field(
        default=None, init=False, repr=False, compare=False
    )
    include_entry_declarations: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    is_loading: bool = field(default=False, init=False, repr=False, compare=False)
    module_metadata: HirModuleMetadata[HirModule] = field(
        default_factory=HirModuleMetadata,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"Module({self.name})"
