"""HIR 作用域的静态重载绑定、导入物化与候选解析。"""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from .declaration_nodes import HirFunction
from .decorators import decorators_mark_overload, function_decorator_binding_mode
from .expression_nodes import HirExpression
from .overload_resolution import match_specificity, matches_function
from .symbol_identity import set_function_source_name
from .type_nodes import HirNode, HirType

__all__: list[str] = [
    "AssignableChecker",
    "BindingMode",
    "HirScope",
    "ImportBinding",
    "ImportBindingGroup",
    "ImportedSymbol",
    "NamedModule",
    "Overloader",
    "Overloads",
    "ScopeBinding",
    "TypeResolver",
    "add_definition_to_scope",
    "apply_binding_to_scope",
    "lookup_overloads",
]


TypeResolver = Callable[[HirType], HirType]
AssignableChecker = Callable[[HirType, HirType], None]
BindingMode = Literal["replace", "append"]


class NamedModule(Protocol):
    """导入来源模块用于符号前缀所需的最小只读契约。"""

    name: str


@dataclass(slots=True)
class ImportedSymbol:
    """记录物化后的本地重载集合来源。"""

    source_module: NamedModule | None
    source_name: str


def _import_sources(
    imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None,
) -> list[ImportedSymbol]:
    if imported_from is None:
        return []
    if isinstance(imported_from, ImportedSymbol):
        return [imported_from]
    return list(imported_from)


@dataclass(slots=True)
class ImportBinding:
    """保存在作用域中的延迟 import 绑定。"""

    local_name: str
    source_overloads: Overloads
    source_module: NamedModule | None = None
    source_name: str | None = None

    def imported_symbol(self) -> ImportedSymbol:
        """构造该绑定的来源描述。"""

        return ImportedSymbol(
            source_module=self.source_module,
            source_name=self.source_name or self.source_overloads.name,
        )

    def clone_for(
        self,
        owner_scope: HirScope,
        local_name: str | None = None,
    ) -> Overloads:
        """为目标作用域克隆独立的可扩展重载集合。"""

        return self.source_overloads.clone_exported(
            owner_scope,
            local_name or self.local_name,
            imported_from=[self.imported_symbol()],
        )

    def materialize(self, owner_scope: HirScope) -> Overloads:
        """在目标作用域物化该 import 绑定。"""

        return self.clone_for(owner_scope)


@dataclass(slots=True)
class ImportBindingGroup:
    """合并多个来源重载集合的延迟 import 绑定。"""

    local_name: str
    sources: list[ImportBinding] = field(default_factory=list)

    def append(self, source: ImportBinding) -> None:
        """追加一个同名 import 来源。"""

        self.sources.append(source)

    def materialize(self, owner_scope: HirScope) -> Overloads:
        """将全部来源合并为目标作用域的本地集合。"""

        cloned = Overloads(self.local_name, owner_scope=owner_scope)
        cloned.kind = "overload"
        for source in self.sources:
            cloned.extend(source.clone_for(owner_scope, self.local_name))
        return cloned


@dataclass(slots=True)
class HirScope:
    """维护单个词法作用域的符号、重载与延迟 import 绑定。"""

    parent: HirScope | None
    symbols: dict[str, HirNode] = field(default_factory=dict)
    overloads: dict[str, Overloads] = field(default_factory=dict)
    imports: dict[str, ImportBinding | ImportBindingGroup] = field(
        default_factory=dict,
    )
    outer_reads_before_local_write: set[str] = field(default_factory=set, repr=False)
    is_lexical_subscope: bool = field(default=False, repr=False)

    def binding_scope(self) -> HirScope:
        """返回普通用户变量声明应归属的作用域（越过 except/match 局部绑定子作用域）。"""

        scope: HirScope = self
        while scope.is_lexical_subscope and scope.parent is not None:
            scope = scope.parent
        return scope

    def lookup_in_function_scope(self, name: str) -> HirNode | None:
        """沿当前局部绑定链向上查询至所属函数根作用域（不含外层函数或模块）。"""

        scope: HirScope | None = self
        while scope is not None:
            if name in scope.symbols:
                return scope.symbols[name]
            if not scope.is_lexical_subscope:
                return None
            scope = scope.parent
        return None

    def lookup(self, name: str) -> HirNode | None:
        """沿父作用域查询名称绑定。"""

        if name in self.symbols:
            return self.symbols[name]
        if self.parent is not None:
            return self.parent.lookup(name)
        return None

    def lookup_local(self, name: str) -> HirNode | None:
        """只查询当前作用域的名称绑定。"""

        return self.symbols.get(name)

    def define(self, name: str, node: HirNode) -> None:
        """在当前作用域绑定名称。"""

        self.symbols[name] = node

    def add_definition(self, func: HirFunction) -> Overloads:
        """将函数声明登记到当前作用域的最终重载集合。"""

        return add_definition_to_scope(self, func)

    def get_or_create_local_overloads(self, name: str) -> Overloads:
        """取得当前作用域的重载集合，不存在时创建。"""

        overloads = self.overloads.get(name)
        if overloads is None:
            overloads = Overloads(name, owner_scope=self)
            self.overloads[name] = overloads
        return overloads

    def get_or_materialize_for_definition(self, name: str) -> Overloads:
        """取得可追加声明的本地集合，并按需物化 import。"""

        overloads = self.overloads.get(name)
        if overloads is not None:
            return overloads
        overloads = self.materialize_import(name)
        if overloads is not None:
            return overloads
        return self.get_or_create_local_overloads(name)

    def materialize_import(self, name: str) -> Overloads | None:
        """把延迟 import 绑定物化为当前作用域的重载集合。"""

        binding = self.imports.get(name)
        if binding is None:
            return None
        overloads = binding.materialize(self)
        self.overloads[name] = overloads
        return overloads

    def lookup_overloads(self, name: str) -> Overloads | None:
        """沿父作用域查询最终重载集合。"""

        return lookup_overloads(self, name)


@dataclass(slots=True)
class ScopeBinding:
    """按源码顺序作用于当前作用域名称的一次绑定操作。"""

    target_name: str
    mode: BindingMode
    source: HirFunction | ImportBinding


class Overloads:
    """当前作用域内一个源码名称的最终重载集合。"""

    def __init__(
        self,
        name: str,
        *,
        owner_scope: HirScope | None = None,
        imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None = None,
    ) -> None:
        self.name: str = name
        self.owner_scope: HirScope | None = owner_scope
        self.imported_from: list[ImportedSymbol] = _import_sources(imported_from)
        self.funcs: list[HirFunction] = []
        self.kind: str | None = None

    def add_definition(self, func: HirFunction) -> None:
        """按函数装饰器语义追加或覆盖声明。"""

        if decorators_mark_overload(func.decorator_calls):
            self.add_overload(func)
        else:
            self.overwrite(func)

    def add_overload(self, func: HirFunction) -> None:
        """将函数追加为 overload 候选。"""

        self.funcs.append(func)
        if self.kind is None:
            self.kind = "overload"

    def overwrite(self, func: HirFunction) -> None:
        """用普通声明重置当前候选集合。"""

        self.funcs = [func]
        self.kind = "overwrite"

    def extend(self, other: Overloads) -> None:
        """追加另一个集合的候选与来源信息。"""

        self.funcs.extend(other.funcs)
        self.imported_from.extend(other.imported_from)
        if self.kind is None:
            self.kind = other.kind or "overload"

    def resolve(
        self,
        arg_types: list[HirType],
        kwargs: dict[str, HirType] | None = None,
        *,
        resolve_type: TypeResolver,
        check_assignable: AssignableChecker,
        skip_self: bool = False,
        arg_exprs: list[HirExpression] | None = None,
        kwarg_exprs: dict[str, HirExpression] | None = None,
    ) -> HirFunction | None:
        """按定义顺序和语义特异度解析最终候选。"""

        best_func: HirFunction | None = None
        best_specificity: int | None = None
        for func in reversed(self.funcs):
            if matches_function(
                func,
                arg_types,
                kwargs or {},
                resolve_type=resolve_type,
                check_assignable=check_assignable,
                skip_self=skip_self,
                arg_exprs=arg_exprs,
                kwarg_exprs=kwarg_exprs,
            ):
                specificity = match_specificity(
                    func,
                    arg_exprs,
                    kwarg_exprs,
                    resolve_type=resolve_type,
                    skip_self=skip_self,
                )
                if best_specificity is None or specificity > best_specificity:
                    best_func = func
                    best_specificity = specificity
                    continue
                if specificity == best_specificity:
                    return best_func
        return best_func

    def clone_exported(
        self,
        owner_scope: HirScope | None,
        local_name: str | None = None,
        *,
        imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None = None,
    ) -> Overloads:
        """为导入方深拷贝候选，避免修改来源模块。"""

        import_sources = _import_sources(imported_from)
        cloned = Overloads(
            local_name or self.name,
            owner_scope=owner_scope,
            imported_from=import_sources,
        )
        name_prefix = None
        if len(import_sources) == 1 and import_sources[0].source_module is not None:
            name_prefix = import_sources[0].source_module.name
        for func in self.funcs:
            func_clone = copy.deepcopy(func)
            if name_prefix:
                func_clone.name = f"{name_prefix}__{func_clone.name}"
                func_clone.symbol_identity.abi_name_override = func_clone.name
            func_clone.provenance.imported_dependency = True
            cloned.funcs.append(func_clone)
        cloned.kind = self.kind
        return cloned


def add_definition_to_scope(scope: HirScope, func: HirFunction) -> Overloads:
    """在作用域登记函数，并返回其最终重载集合。"""
    source_name = func.source_name or func.name
    set_function_source_name(func, source_name)
    mode = function_decorator_binding_mode(func.decorator_calls)
    overloads = apply_binding_to_scope(
        scope,
        ScopeBinding(source_name, mode, func),
    )
    if overloads is None:
        raise RuntimeError("函数声明绑定必须返回重载集合")
    return overloads


def apply_binding_to_scope(
    scope: HirScope,
    binding: ScopeBinding,
) -> Overloads | None:
    """按 replace/append 模式应用一个声明或 import 绑定。"""
    if binding.mode not in {"replace", "append"}:
        raise ValueError(f"unknown binding mode {binding.mode!r}")
    if isinstance(binding.source, HirFunction):
        return _apply_function_binding(
            scope,
            binding.target_name,
            binding.mode,
            binding.source,
        )
    return _apply_import_binding(
        scope,
        binding.target_name,
        binding.mode,
        binding.source,
    )


def _apply_function_binding(
    scope: HirScope,
    target_name: str,
    mode: BindingMode,
    func: HirFunction,
) -> Overloads:
    set_function_source_name(func, func.source_name or target_name)
    if mode == "append":
        overloads = scope.get_or_materialize_for_definition(target_name)
        overloads.add_overload(func)
        return overloads

    _ = scope.imports.pop(target_name, None)
    overloads = scope.get_or_create_local_overloads(target_name)
    overloads.overwrite(func)
    return overloads


def _apply_import_binding(
    scope: HirScope,
    target_name: str,
    mode: BindingMode,
    imported: ImportBinding,
) -> Overloads | None:
    if mode == "append":
        return _append_import_binding(scope, target_name, imported)

    _ = scope.overloads.pop(target_name, None)
    scope.imports[target_name] = imported
    return None


def _append_import_binding(
    scope: HirScope,
    local_name: str,
    binding: ImportBinding,
) -> Overloads | None:
    overloads = scope.overloads.get(local_name)
    if overloads is not None:
        overloads.extend(binding.clone_for(scope, local_name))
        return overloads

    existing = scope.imports.get(local_name)
    if isinstance(existing, ImportBindingGroup):
        existing.append(binding)
    elif isinstance(existing, ImportBinding):
        scope.imports[local_name] = ImportBindingGroup(
            local_name=local_name,
            sources=[existing, binding],
        )
    else:
        scope.imports[local_name] = ImportBindingGroup(
            local_name=local_name,
            sources=[binding],
        )
    return None


def lookup_overloads(scope: HirScope, name: str) -> Overloads | None:
    """沿作用域链查询最终重载集合。"""
    current = scope
    while current is not None:
        overloads = current.overloads.get(name)
        if overloads is not None:
            return overloads
        binding = current.imports.get(name)
        if binding is not None:
            return current.materialize_import(name)
        current = current.parent
    return None


class Overloader:
    """为既有调用方保留的隔离作用域重载 facade。"""

    def __init__(self) -> None:
        self.scope: HirScope = HirScope(parent=None)

    @property
    def bindings(self) -> dict[str, Overloads]:
        """返回 facade 内部作用域的重载映射。"""

        return self.scope.overloads

    def add_definition(self, func: HirFunction) -> None:
        """向 facade 的隔离作用域登记函数。"""

        _ = self.scope.add_definition(func)

    def get(self, name: str) -> Overloads | None:
        """查询 facade 当前作用域内的本地重载集合。"""

        return self.scope.overloads.get(name)

    def resolve(
        self,
        name: str,
        arg_types: list[HirType],
        kwargs: dict[str, HirType] | None = None,
        *,
        resolve_type: TypeResolver,
        check_assignable: AssignableChecker,
        skip_self: bool = False,
    ) -> HirFunction | None:
        """在 facade 的隔离作用域内解析函数。"""

        overloads = self.scope.lookup_overloads(name)
        if overloads is None:
            return None
        return overloads.resolve(
            arg_types,
            kwargs,
            resolve_type=resolve_type,
            check_assignable=check_assignable,
            skip_self=skip_self,
        )
