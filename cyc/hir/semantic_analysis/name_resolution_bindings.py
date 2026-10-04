"""Top-level declaration and overload binding helpers for name resolution."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.hir.builtin_symbols import GLOBAL_BUILTIN_NAMES
from cyc.hir.decorators import (
    decorators_mark_interface,
    decorators_mark_overload,
    function_decorator_binding_mode,
)
from cyc.hir.interface_keys import (
    InterfaceTypeSignatureKey,
    interface_type_signature_key,
)
from cyc.hir.module_imports import decl_public_name
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirImport,
    HirModule,
    HirNameRef,
    HirNode,
    HirProtocol,
    HirResolvedImport,
    HirScope,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.hir.overloader import ImportBinding, ScopeBinding, apply_binding_to_scope
from cyc.hir.symbol_identity import set_function_source_name

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.name_resolution_binding_host import (
        TopLevelNameBindingHost,
    )

    _TopLevelNameBindingHostBase = TopLevelNameBindingHost
else:

    class _TopLevelNameBindingHostBase:
        pass

__all__: list[str] = ["TopLevelNameBindingMixin", "prepare_overload_metadata"]


def _is_generated_function_instance(func: HirFunction) -> bool:
    """判断函数是否为生成的泛型实例。"""

    return func.specialization.is_generated_instance()


def _mangle_duplicate_functions(nodes: list[HirNode]) -> None:
    """为同名函数建立稳定的 overload ABI 名称。"""

    groups: dict[str, list[HirFunction]] = {}
    for node in nodes:
        if not isinstance(node, HirFunction):
            continue
        if _is_generated_function_instance(node):
            continue
        set_function_source_name(node, node.source_name or node.name)
        groups.setdefault(node.source_name, []).append(node)
    for source_name, funcs in groups.items():
        if len(funcs) == 1 and not decorators_mark_overload(funcs[0].decorator_calls):
            continue
        for index, func in enumerate(funcs, start=1):
            func.name = f"{source_name}__ov{index}"


def prepare_overload_metadata(module: HirModule) -> None:
    """准备模块及类成员的稳定 overload 元数据。"""

    _mangle_duplicate_functions(module.declarations)
    for decl in module.declarations:
        if isinstance(decl, HirClass):
            _mangle_duplicate_functions(decl.members)


class TopLevelNameBindingMixin(_TopLevelNameBindingHostBase):
    """Prepare module/class scopes and overload entries before body resolution."""

    def _declare_top_level(self, decl: HirNode) -> None:
        if isinstance(decl, HirImport):
            for namespace in decl.import_metadata.resolved_modules:
                self._current_scope.define(namespace.name, namespace)
            for import_info in decl.import_metadata.resolved_imports:
                self._register_import_binding(import_info)
        elif isinstance(decl, HirFunction):
            self._register_function_binding(
                self._current_scope, decl, context="module function"
            )
        elif isinstance(decl, (HirModule, HirClass, HirProtocol)):
            self._current_scope.define(decl.name, decl)
        elif isinstance(decl, HirTypeAlias):
            existing = self._current_scope.lookup_local(decl.name)
            if existing is not None and existing is not decl:
                raise self._name_error(
                    f"Type alias {decl.name} redefines an existing module symbol"
                )
            self._current_scope.define(decl.name, decl)
        elif isinstance(decl, HirVarDecl):
            decl.is_global = True
            existing = self._current_scope.lookup_local(decl.name)
            if isinstance(existing, HirVarDecl) and existing is not decl:
                decl.is_redefinition = True
                decl.redefined_target = existing
            self._current_scope.define(decl.name, decl)

    def _register_import_binding(
        self,
        import_info: HirResolvedImport,
    ) -> None:
        local_name = import_info.local_name
        imported_module = import_info.imported_module
        source_name = import_info.source_name
        representative = self._representative_export(imported_module, source_name)
        source_scope = imported_module.scope
        source_overloads = (
            source_scope.lookup_overloads(source_name)
            if source_scope is not None
            else None
        )
        binding = None
        if source_overloads is not None:
            binding = ImportBinding(
                local_name=local_name,
                source_overloads=source_overloads,
                source_module=imported_module,
                source_name=source_name,
            )
        bind_mode = import_info.mode
        scope = self._current_scope
        if binding is not None:
            _ = apply_binding_to_scope(
                scope, ScopeBinding(local_name, bind_mode, binding)
            )
        elif bind_mode == "replace":
            _ = scope.overloads.pop(local_name, None)
            _ = scope.imports.pop(local_name, None)
        if representative is not None:
            scope.define(local_name, representative)

    def _representative_export(self, module: HirModule, name: str) -> HirNode | None:
        for decl in module.declarations:
            if (
                isinstance(decl, HirFunction)
                and (decl.source_name or decl.name) == name
            ):
                return decl
            if decl_public_name(decl) == name:
                return decl
        return None

    def _register_function_binding(
        self, scope: HirScope, func: HirFunction, *, context: str
    ) -> None:
        if self._is_generated_function_instance(func):
            return
        self._validate_function_decorators(func, context=context)
        func.interface_context = context
        source_name = func.source_name or func.name
        mode = function_decorator_binding_mode(func.decorator_calls)
        if context == "module function" and mode == "append":
            self._validate_module_interface_overload_binding(scope, func, source_name)
        _ = apply_binding_to_scope(scope, ScopeBinding(source_name, mode, func))
        scope.define(source_name, func)

    def _validate_module_interface_overload_binding(
        self,
        scope: HirScope,
        func: HirFunction,
        source_name: str,
    ) -> None:
        if not decorators_mark_interface(func.decorator_calls):
            return
        overloads = scope.lookup_overloads(source_name)
        if overloads is None:
            return
        call_signature = self._module_interface_call_signature_key(func)
        return_signature = interface_type_signature_key(func.return_type)
        for existing in overloads.funcs:
            if not decorators_mark_interface(existing.decorator_calls):
                continue
            if self._module_interface_call_signature_key(existing) != call_signature:
                continue
            existing_return = interface_type_signature_key(existing.return_type)
            if existing_return != return_signature:
                raise self._name_error(
                    f"Interface function {source_name} cannot overload by return type only"
                )
            raise self._name_error(
                f"Interface function {source_name} has duplicate closed ABI signature"
            )

    def _module_interface_call_signature_key(
        self, func: HirFunction
    ) -> tuple[InterfaceTypeSignatureKey, ...]:
        return tuple(
            interface_type_signature_key(param.type_annotation) for param in func.params
        )

    def _build_global_scope(self) -> HirScope:
        """Create the prelude/global scope used as every module scope parent."""
        scope = HirScope(parent=None)
        for name in sorted(GLOBAL_BUILTIN_NAMES):
            scope.define(name, HirNameRef(name))
        return scope

    def _prepare_overload_metadata(self, module: HirModule) -> None:
        prepare_overload_metadata(module)

    def prepare_overload_metadata(self, module: HirModule) -> None:
        """准备模块级重载元数据，供独立依赖分析复用。"""

        self._prepare_overload_metadata(module)

    def _mangle_duplicate_functions(self, nodes: list[HirNode]) -> None:
        _mangle_duplicate_functions(nodes)

    def _is_generated_function_instance(self, func: HirFunction) -> bool:
        return _is_generated_function_instance(func)
