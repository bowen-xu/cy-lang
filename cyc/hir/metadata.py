"""HIR 跨阶段稳定 metadata 模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cyc.hir._nodes_module import HirModule, HirResolvedImport
    from typeflow.cy_bridge import CyTypeFlowReturnBootstrapResult

__all__: list[str] = [
    "HirImportMetadata",
    "HirModuleMetadata",
    "HirProvenance",
]


@dataclass(slots=True)
class HirProvenance:
    """声明的来源、源码顺序与 import/builtin 身份。"""

    origin_module_name: str | None = None
    module_order: int | None = None
    class_member_order: int | None = None
    builtin_module: str | None = None
    imported_dependency: bool = False


@dataclass(slots=True)
class HirImportMetadata:
    """单条 import 在解析阶段产出的模块与名称绑定。"""

    resolved_modules: tuple[HirModule, ...] = ()
    resolved_imports: tuple[HirResolvedImport, ...] = ()


@dataclass(slots=True)
class HirModuleMetadata:
    """模块图与可选 TypeFlow bridge 的跨阶段结果。"""

    resolved_import_modules: tuple[HirModule, ...] = ()
    typeflow_report_modules: tuple[HirModule, ...] = ()
    typeflow_return_bootstrap_result: CyTypeFlowReturnBootstrapResult | None = field(
        default=None,
        repr=False,
    )
