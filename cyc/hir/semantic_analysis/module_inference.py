"""模块级 HIR 类型推断编排。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirModule,
    HirNode,
    HirProtocol,
    HirType,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.module_binding_analyzer import (
    ModuleBindingAnalyzer,
)

__all__: list[str] = [
    "ModuleInferenceHost",
    "ModuleInferenceOrchestrator",
    "append_monomorphized_functions",
    "infer_module_declarations",
    "prepare_module_bindings",
]


class ModuleInferenceHost(Protocol):
    """模块编排所需的最小 TypeInferrer 协作接口。"""

    def configure_module_bindings(
        self,
        classes: dict[str, HirClass],
        type_aliases: dict[str, HirType],
        protocols: dict[str, HirProtocol],
        grounding: GroundingSpace,
        module_assigned: set[str],
    ) -> None:
        """接收模块级类型索引和初始赋值集合。"""
        ...

    def mark_module_variable_assigned(self, name: str) -> None:
        """登记模块变量的确定赋值事实。"""
        ...

    def resolve_module_type_alias(self, alias: HirTypeAlias) -> None:
        """解析一个模块级类型别名。"""
        ...

    def infer_module_declaration(self, node: HirNode) -> None:
        """推断一个模块级声明。"""
        ...

    def check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """检查类声明显式实现的协议。"""
        ...

    def monomorphized_function_count(self) -> int:
        """返回当前待追加的单态化函数数量。"""
        ...

    def monomorphized_function_at(self, index: int) -> HirFunction:
        """返回指定位置的待追加单态化函数。"""
        ...

    def infer_monomorphized_function(self, func: HirFunction) -> None:
        """推断一个待追加的单态化函数。"""
        ...

    def cache_protocol_runtime_classes(self) -> None:
        """缓存当前模块的协议运行时类。"""
        ...


@dataclass(slots=True)
class ModuleInferenceOrchestrator:
    """拥有模块级 HIR 推断的稳定阶段顺序。"""

    host: ModuleInferenceHost
    binding_analyzer: ModuleBindingAnalyzer = field(default_factory=ModuleBindingAnalyzer)

    def run(self, module: HirModule) -> HirModule:
        """按绑定、声明、协议缓存和单态化顺序完成模块推断。"""

        prepare_module_bindings(self.host, module, self.binding_analyzer)
        infer_module_declarations(self.host, module)
        self.host.cache_protocol_runtime_classes()
        append_monomorphized_functions(self.host, module)
        return module


def prepare_module_bindings(
    host: ModuleInferenceHost,
    module: HirModule,
    binding_analyzer: ModuleBindingAnalyzer | None = None,
) -> None:
    """收集模块级类型、协议、别名和已初始化名称。"""

    snapshot = (binding_analyzer or ModuleBindingAnalyzer()).analyze(module)
    host.configure_module_bindings(
        snapshot.classes,
        snapshot.type_aliases,
        snapshot.protocols,
        snapshot.grounding,
        snapshot.module_assigned,
    )


def infer_module_declarations(host: ModuleInferenceHost, module: HirModule) -> None:
    """按声明顺序完成模块级别的类型别名、声明和协议检查。"""

    for decl in module.declarations:
        if isinstance(decl, HirVarDecl):
            host.mark_module_variable_assigned(decl.name)
        elif isinstance(decl, HirTypeAlias):
            host.resolve_module_type_alias(decl)
    for decl in module.declarations:
        host.infer_module_declaration(decl)
    for decl in module.declarations:
        if isinstance(decl, HirClass):
            host.check_explicit_protocol_impls(decl)


def append_monomorphized_functions(
    host: ModuleInferenceHost, module: HirModule
) -> None:
    """推断新增单态化函数并按稳定顺序追加到模块声明。"""

    # Register and infer monomorphized instances. Some instances are created
    # for callable runtime dispatch rather than direct call sites, so no
    # caller inference pass will otherwise force their bodies.
    index = 0
    while index < host.monomorphized_function_count():
        func = host.monomorphized_function_at(index)
        host.infer_monomorphized_function(func)
        if func.name not in [
            d.name
            for d in module.declarations
            if isinstance(
                d,
                (HirClass, HirFunction, HirProtocol, HirTypeAlias, HirVarDecl),
            )
        ]:
            module.declarations.append(func)
        index += 1
