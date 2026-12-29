"""Manage context state during HIR function type inference."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, cast, override

from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeDecl,
    HirAssociatedTypeRef,
    HirClass,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirGenericParam,
    HirImport,
    HirModule,
    HirProtocol,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.symbol_identity import FunctionCapability

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.function_context_host import FunctionInferenceHost
    from cyc.hir.semantic_analysis.type_inference_session import (
        TypeInferenceModuleSession,
    )

    _FunctionInferenceHostBase = FunctionInferenceHost
else:

    class _FunctionInferenceHostBase:
        pass

__all__: list[str] = ["FunctionInferenceMixin", "origin_module_type_bindings_scope"]


def _collect_reachable_hir_modules(root: HirModule) -> list[HirModule]:
    """Collect all HIR modules transitively reachable from ``root`` via imports."""

    modules: list[HirModule] = []
    seen: set[int] = set()
    queue: list[HirModule] = []

    def add(module: HirModule) -> None:
        if id(module) in seen:
            return
        seen.add(id(module))
        modules.append(module)
        queue.append(module)

    add(root)
    idx = 0
    while idx < len(queue):
        current = queue[idx]
        idx += 1
        for imported in current.module_metadata.resolved_import_modules:
            add(imported)
        for decl in [*current.body, *current.declarations]:
            if isinstance(decl, HirModule):
                add(decl)
            if not isinstance(decl, HirImport):
                continue
            for namespace in decl.import_metadata.resolved_modules:
                add(namespace)
            for import_info in decl.import_metadata.resolved_imports:
                add(import_info.imported_module)
    return modules


def _reachable_modules(
    module_session: TypeInferenceModuleSession, root: HirModule
) -> list[HirModule]:
    """Return the modules reachable from ``root``, walking the import graph once per pass.

    Import metadata is resolved before inference starts, so the reachable set of a
    root does not change while its declarations are inferred. The set is needed
    often: every class inference enters ``origin_module_type_bindings_scope``, also
    the ones that return at once because the class is already inferred, and module
    preparation asks for every pair of classes. With ``n`` generic instantiations
    that is ``n * (n + prelude classes)`` walks of every declaration in the module.

    Args:
        module_session: Session of the current inference pass; owns the cache.
        root: Module whose imports and nested modules are collected.

    Returns:
        The reachable modules in discovery order. Callers must not modify the list.
    """

    cached: tuple[HirModule, list[HirModule]] | None = (
        module_session.reachable_modules.get(id(root))
    )
    if cached is not None:
        return cached[1]
    modules = _collect_reachable_hir_modules(root)
    module_session.reachable_modules[id(root)] = (root, modules)
    return modules


@contextmanager
def origin_module_type_bindings_scope(
    module_session: TypeInferenceModuleSession,
    root_module: HirModule | None,
    origin_name: str | None,
) -> Generator[None]:
    """Temporarily merge an imported declaration's origin-module type bindings.

    Newly instantiated generic classes are preserved into the enclosing class map
    upon exit so downstream field, method, and MIR lookups always see them.
    """

    origin_module: HirModule | None = None
    if origin_name is not None and root_module is not None:
        for candidate in _reachable_modules(module_session, root_module):
            if candidate.name == origin_name:
                origin_module = candidate
                break

    if origin_module is None or origin_module is root_module:
        yield
        return

    prev_classes = module_session.classes
    prev_protocols = module_session.protocols
    prev_type_aliases = module_session.type_aliases
    module_session.classes = dict(prev_classes)
    module_session.protocols = dict(prev_protocols)
    module_session.type_aliases = dict(prev_type_aliases)
    for decl in origin_module.declarations:
        if isinstance(decl, HirClass):
            _ = module_session.classes.setdefault(decl.name, decl)
        elif isinstance(decl, HirProtocol):
            _ = module_session.protocols.setdefault(decl.name, decl)
        elif isinstance(decl, HirTypeAlias):
            _ = module_session.type_aliases.setdefault(decl.name, decl.target_type)
    try:
        yield
    finally:
        for cls_name, cls_decl in module_session.classes.items():
            if cls_decl.is_generic_class_instance:
                _ = prev_classes.setdefault(cls_name, cls_decl)
        module_session.classes = prev_classes
        module_session.protocols = prev_protocols
        module_session.type_aliases = prev_type_aliases


def _open_ellipsis_type_names(
    func: HirFunction,
    current_class: HirClass | None,
    current_generic_params: list[HirGenericParam],
    classes: dict[str, HirClass],
) -> set[str]:
    """Collect open generic and unbound associated type names active on an ellipsis signature."""

    names = {param.name for param in func.generic_params}
    names.update(param.name for param in current_generic_params)
    if current_class is None:
        return names
    if not current_class.is_generic_class_instance:
        names.update(param.name for param in current_class.generic_params)
    bound_associated = set(current_class.associated_type_bindings)
    pending = [current_class]
    visited: set[str] = set()
    while pending:
        cls = pending.pop()
        if cls.name in visited:
            continue
        visited.add(cls.name)
        for member in cls.members:
            if (
                isinstance(member, HirAssociatedTypeDecl)
                and member.name not in bound_associated
            ):
                names.add(member.name)
        base_candidates = (
            [cls.base_type, *cls.base_types]
            if cls.base_type is not None
            else list(cls.base_types)
        )
        for base_type in base_candidates:
            if (
                isinstance(base_type, (HirUnresolvedType, HirGenericClassType))
                and base_type.name in classes
            ):
                pending.append(classes[base_type.name])
    return names


def _type_has_open_ellipsis_placeholder(
    typ: HirType | None,
    open_names: set[str],
) -> bool:
    """Return whether ``typ`` mentions an open generic, associated, or placeholder type."""

    if typ is None:
        return False
    if isinstance(typ, HirAssociatedTypeRef):
        return True
    if isinstance(typ, HirUnresolvedType):
        return typ.name in {"?", "Self"} or typ.name in open_names
    if isinstance(typ, HirGenericClassType):
        return typ.name in open_names or any(
            _type_has_open_ellipsis_placeholder(arg, open_names)
            for arg in typ.type_args
        )
    if isinstance(typ, HirConstrainedProtocolType):
        return typ.name in open_names or any(
            _type_has_open_ellipsis_placeholder(bound, open_names)
            for bound in typ.associated_types.values()
        )
    if isinstance(typ, HirTupleType):
        return any(
            _type_has_open_ellipsis_placeholder(elem, open_names)
            for elem in typ.elements
        )
    if isinstance(typ, (HirVariantType, HirUnionType)):
        return any(
            _type_has_open_ellipsis_placeholder(member, open_names)
            for member in typ.members
        )
    if isinstance(typ, HirFuncType):
        return any(
            _type_has_open_ellipsis_placeholder(param, open_names)
            for param in typ.params
        ) or _type_has_open_ellipsis_placeholder(typ.return_type, open_names)
    if isinstance(
        typ,
        (
            HirArrayType,
            HirPtrType,
            HirRefType,
            HirCrefType,
            HirVrefType,
            HirConstType,
            HirTypeObjectType,
        ),
    ):
        return _type_has_open_ellipsis_placeholder(typ.inner, open_names)
    return False


class FunctionInferenceMixin(_FunctionInferenceHostBase):
    """Infer function bodies while preserving enclosing inference state."""

    def _infer_function(self, func: HirFunction) -> None:
        state = self._state
        module_session = self._module_session
        if id(func) in self._inferred_functions:
            return
        if self._defer_template_function_body(func):
            return
        if id(func) in self._inferring_functions:
            return
        self._inferring_functions.add(id(func))

        prev_return_type = state.current_return_type
        prev_return_constraint_type = state.current_return_constraint_type
        prev_return_closed_abi = state.current_return_closed_abi
        prev_infer_current_return_type = state.infer_current_return_type
        prev_infer_current_return_none_seen = state.infer_current_return_none_seen
        prev_assigned = state.assigned
        prev_deleted_refs = state.deleted_refs
        prev_grounding = module_session.grounding
        prev_generic_params = state.current_generic_params
        prev_const_method_self = state.const_method_self
        prev_except_depth = state.except_depth
        prev_match_narrowing_stack = state.match_narrowing_stack
        prev_current_function = state.current_function
        prev_destructor_local_receivers = state.destructor_local_constructor_receivers
        prev_destructor_self_ref_receivers = state.destructor_self_ref_receivers
        prev_classes = module_session.classes
        prev_protocols = module_session.protocols
        prev_type_aliases = module_session.type_aliases

        self._merge_origin_module_type_bindings(func)

        declared_return_type = None
        if func.return_type:
            declared_return_type = self._storage_type_context(func.return_type)
        closed_return_abi = self._function_uses_closed_return_abi(func) or (
            declared_return_type is not None
            and self._is_protocol_type(declared_return_type)
        )
        state.current_return_closed_abi = closed_return_abi
        state.infer_current_return_type = (
            func.return_type is None or not closed_return_abi
        )
        state.infer_current_return_none_seen = False
        if declared_return_type is not None:
            func.surface_return_type = declared_return_type
            if closed_return_abi:
                func.protocol_return_type = (
                    declared_return_type
                    if self._is_protocol_type(declared_return_type)
                    else None
                )
                func.return_type = self._protocol_storage_type(declared_return_type)
                state.current_return_type = (
                    self._resolve_type(func.return_type) if func.return_type else None
                )
                state.current_return_constraint_type = None
            else:
                func.return_constraint_type = declared_return_type
                func.return_type = None
                state.current_return_type = None
                state.current_return_constraint_type = self._resolve_type(
                    declared_return_type
                )
        else:
            state.current_return_type = None
            state.current_return_constraint_type = None
        state.assigned = set(self._module_assigned)
        state.deleted_refs = set()
        state.current_generic_params = func.generic_params
        state.const_method_self = decorators_mark_const_method(func.decorator_calls)
        state.except_depth = 0
        state.match_narrowing_stack = []
        state.current_function = func
        state.destructor_local_constructor_receivers = set()
        state.destructor_self_ref_receivers = set()

        if func.provenance.builtin_module:
            module_session.grounding = grounding_for_module(
                func.provenance.builtin_module
            )
        elif func.provenance.origin_module_name == "std":
            module_session.grounding = grounding_for_module("std")
        elif func.symbol_identity.has(FunctionCapability.VARIADIC_PRINT):
            module_session.grounding = grounding_for_module(
                func.name,
                visible_builtin_module=func.symbol_identity.grounding_module,
            )

        success = False
        try:
            self._resolve_class_value_param_assign(func)
            self._prepare_function_inputs(func)

            for stmt in func.body:
                self._infer_stmt(stmt)
                if self._stmt_stops_current_flow(stmt):
                    break

            if (
                state.infer_current_return_type
                and state.current_return_type is not None
            ):
                func.return_type = state.current_return_type
            elif (
                state.infer_current_return_type
                and state.current_return_constraint_type is not None
            ):
                func.return_type = state.current_return_constraint_type
            success = True
        finally:
            state.current_return_type = prev_return_type
            state.current_return_constraint_type = prev_return_constraint_type
            state.current_return_closed_abi = prev_return_closed_abi
            state.infer_current_return_type = prev_infer_current_return_type
            state.infer_current_return_none_seen = prev_infer_current_return_none_seen
            state.assigned = prev_assigned
            state.deleted_refs = prev_deleted_refs
            module_session.grounding = prev_grounding
            state.current_generic_params = prev_generic_params
            state.const_method_self = prev_const_method_self
            state.except_depth = prev_except_depth
            state.match_narrowing_stack = prev_match_narrowing_stack
            state.current_function = prev_current_function
            state.destructor_local_constructor_receivers = (
                prev_destructor_local_receivers
            )
            state.destructor_self_ref_receivers = prev_destructor_self_ref_receivers
            if module_session.classes is not prev_classes:
                for cls_name, cls_decl in module_session.classes.items():
                    if cls_decl.is_generic_class_instance:
                        _ = prev_classes.setdefault(cls_name, cls_decl)
            module_session.classes = prev_classes
            module_session.protocols = prev_protocols
            module_session.type_aliases = prev_type_aliases
            self._inferring_functions.discard(id(func))
            if success:
                self._inferred_functions.add(id(func))

    def _defer_template_function_body(self, func: HirFunction) -> bool:
        """Identify functions requiring instantiation before inference and record their template kind."""

        # 1. Signature declarations lack a body, but closed parameter/return
        # types still resolve into concrete ABI types.
        if func.is_ellipsis_body:
            if func.params:
                state = self._state
                open_names = _open_ellipsis_type_names(
                    func,
                    state.current_class,
                    state.current_generic_params,
                    self._module_session.classes,
                )
                for param in func.params:
                    if (
                        param.type_annotation is not None
                        and not _type_has_open_ellipsis_placeholder(
                            param.type_annotation, open_names
                        )
                    ):
                        resolved_param = self._resolve_type(param.type_annotation)
                        param.surface_type_annotation = resolved_param
                        param.type_annotation = resolved_param
                        if param.declaration is not None:
                            param.declaration.type_annotation = resolved_param
                            param.declaration.resolved_type = resolved_param
            if func.return_type:
                func.return_type = self._storage_type_context(func.return_type)
                func.return_type = self._resolve_type(func.return_type)
            self._inferred_functions.add(id(func))
            return True

        # 2. Template kinds have stable precedence; the instantiation flag prevents misclassifying instances as templates.
        skip_self = self._should_skip_self_for_template_detection(func)

        def mark_template(kind: FunctionSpecializationKind) -> bool:
            func.specialization.mark_template(kind)
            self._inferred_functions.add(id(func))
            return True

        if not func.specialization.is_instance(
            FunctionSpecializationKind.VARARGS
        ) and self._function_has_varargs(func, skip_self=skip_self):
            return mark_template(FunctionSpecializationKind.VARARGS)
        if not func.specialization.is_instance(
            FunctionSpecializationKind.KWARGS
        ) and self._function_has_kwargs(func, skip_self=skip_self):
            return mark_template(FunctionSpecializationKind.KWARGS)
        if func.generic_params and not func.specialization.is_instance(
            FunctionSpecializationKind.GENERIC
        ):
            return mark_template(FunctionSpecializationKind.GENERIC)
        if not func.specialization.is_instance(
            FunctionSpecializationKind.UNION_PARAMETER
        ) and self._function_has_union_params(func):
            return mark_template(FunctionSpecializationKind.UNION_PARAMETER)
        if (
            not func.specialization.is_instance(
                FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
            )
            and not func.specialization.is_instance(
                FunctionSpecializationKind.UNION_PARAMETER
            )
            and self._function_has_class_constraint_params(func, skip_self=skip_self)
        ):
            return mark_template(FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER)
        if (
            not func.specialization.is_instance(
                FunctionSpecializationKind.DUCK_PARAMETER
            )
            and not func.specialization.is_instance(
                FunctionSpecializationKind.UNION_PARAMETER
            )
            and not func.specialization.is_instance(
                FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
            )
            and self._function_has_duck_params(func, skip_self=skip_self)
        ):
            return mark_template(FunctionSpecializationKind.DUCK_PARAMETER)
        return False

    def _prepare_function_inputs(self, func: HirFunction) -> None:
        """Resolve parameter surface/storage types, default values, and initial assignment states."""

        # 1. Parameter signatures are first converted to the storage types used by the function ABI.
        for param in func.params:
            if param.type_annotation:
                original_param_type = self._resolve_type(param.type_annotation)
                if param.literal_list_only and isinstance(
                    original_param_type, HirCrefType
                ):
                    param.surface_type_annotation = original_param_type.inner
                else:
                    param.surface_type_annotation = original_param_type
                    if param.literal_list_only and isinstance(
                        original_param_type, HirUnresolvedType
                    ):
                        original_param_type = HirCrefType(inner=original_param_type)
                param.protocol_annotation = (
                    original_param_type
                    if self._is_protocol_type(original_param_type)
                    else None
                )
                param.type_annotation = self._protocol_storage_type(original_param_type)
                param_decl = param.declaration
                if param_decl is not None:
                    if param.protocol_annotation is not None:
                        param_decl.protocol_annotation = param.protocol_annotation
                    param_decl.type_annotation = param.type_annotation
                    param_decl.resolved_type = param.type_annotation

            # 2. Default values are inferred after parameter types are determined and undergo protocol/argument coercion.
            if param.default is not None:
                self._infer_expr(param.default)
                if param.type_annotation:
                    protocol_type = param.protocol_annotation
                    if protocol_type:
                        param.default = self._coerce_protocol_value(
                            protocol_type, param.default
                        )
                    param_type = cast(
                        HirType | None, self._resolve_type(param.type_annotation)
                    )
                    if param_type is not None:
                        param.default = self._coerce_argument_expr(
                            param.default, param_type
                        )
                        if param.default.resolved_type is not None:
                            self._check_assignable(
                                param_type, param.default.resolved_type
                            )
            self._assigned.add(param.name)

        # 3. Closure-captured values also count as assigned variables before entering the function body.
        for captured in func.captured_vars:
            self._assigned.add(captured.name)

    def _ensure_function_inferred(self, func: HirFunction) -> None:
        if func.return_type is None or id(func) not in self._inferred_functions:
            self._infer_function(func)

    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        return (
            func.return_type or func.return_constraint_type or func.surface_return_type
        )

    @override
    def _function_uses_closed_return_abi(self, func: HirFunction) -> bool:
        return (
            func.is_interface_abi
            or func.specialization.interface_slot is not None
            or func.is_protocol_default_method
        )

    def _merge_origin_module_type_bindings(self, func: HirFunction) -> None:
        origin_module = self._function_origin_module(func)
        if origin_module is None or origin_module is self._module:
            return
        module_session = self._module_session
        module_session.classes = dict(module_session.classes)
        module_session.protocols = dict(module_session.protocols)
        module_session.type_aliases = dict(module_session.type_aliases)
        for decl in origin_module.declarations:
            if isinstance(decl, HirClass):
                _ = module_session.classes.setdefault(decl.name, decl)
            elif isinstance(decl, HirProtocol):
                _ = module_session.protocols.setdefault(decl.name, decl)
            elif isinstance(decl, HirTypeAlias):
                _ = module_session.type_aliases.setdefault(
                    decl.name, decl.target_type
                )

    def _function_origin_module(self, func: HirFunction) -> HirModule | None:
        origin_name = func.provenance.origin_module_name
        root = self._module
        if origin_name is None or root is None:
            return None
        for module in self._reachable_hir_modules(root):
            if module.name == origin_name:
                return module
        return None

    def _reachable_hir_modules(self, root: HirModule) -> list[HirModule]:
        return _reachable_modules(self._module_session, root)

    def _should_skip_self_for_template_detection(self, func: HirFunction) -> bool:
        if not (func.params and func.params[0].name == "self"):
            return False
        if func.symbol_identity.owner_name is not None:
            return True
        if func.declaring_protocol_name is not None:
            return True
        current_class = self._current_class
        return current_class is not None and func in current_class.members
