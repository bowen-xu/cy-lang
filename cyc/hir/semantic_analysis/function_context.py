"""管理 HIR 函数类型推断期间的上下文状态。"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirIListType,
    HirImport,
    HirListType,
    HirModule,
    HirProtocol,
    HirType,
    HirTypeAlias,
)
from cyc.hir.symbol_identity import FunctionCapability

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.function_context_host import FunctionInferenceHost

    _FunctionInferenceHostBase = FunctionInferenceHost
else:

    class _FunctionInferenceHostBase:
        pass

__all__: list[str] = ["FunctionInferenceMixin"]


class FunctionInferenceMixin(_FunctionInferenceHostBase):
    """Infer function bodies while preserving enclosing inference state."""

    def _infer_function(self, func: HirFunction) -> None:
        if id(func) in self._inferred_functions:
            return
        if self._defer_template_function_body(func):
            return
        if id(func) in self._inferring_functions:
            return
        self._inferring_functions.add(id(func))

        prev_return_type = self._current_return_type
        prev_return_constraint_type = self._current_return_constraint_type
        prev_return_closed_abi = self._current_return_closed_abi
        prev_infer_current_return_type = self._infer_current_return_type
        prev_infer_current_return_none_seen = self._infer_current_return_none_seen
        prev_assigned = self._assigned
        prev_deleted_refs = self._deleted_refs
        prev_grounding = self._grounding
        prev_generic_params = self._current_generic_params
        prev_const_method_self = self._const_method_self
        prev_except_depth = self._except_depth
        prev_match_narrowing_stack = self._match_narrowing_stack
        prev_current_function = self._current_function
        prev_destructor_local_receivers = self._destructor_local_constructor_receivers
        prev_destructor_self_ref_receivers = self._destructor_self_ref_receivers
        prev_classes = self._classes
        prev_protocols = self._protocols
        prev_type_aliases = self._type_aliases

        self._merge_origin_module_type_bindings(func)

        declared_return_type = None
        if func.return_type:
            declared_return_type = self._storage_type_context(func.return_type)
        closed_return_abi = self._function_uses_closed_return_abi(func) or (
            declared_return_type is not None
            and self._is_protocol_type(declared_return_type)
        )
        self._current_return_closed_abi = closed_return_abi
        self._infer_current_return_type = (
            func.return_type is None or not closed_return_abi
        )
        self._infer_current_return_none_seen = False
        if declared_return_type is not None:
            func.surface_return_type = declared_return_type
            if closed_return_abi:
                func.protocol_return_type = (
                    declared_return_type
                    if self._is_protocol_type(declared_return_type)
                    else None
                )
                func.return_type = self._protocol_storage_type(declared_return_type)
                self._current_return_type = (
                    self._resolve_type(func.return_type) if func.return_type else None
                )
                self._current_return_constraint_type = None
            else:
                func.return_constraint_type = declared_return_type
                func.return_type = None
                self._current_return_type = None
                self._current_return_constraint_type = self._resolve_type(
                    declared_return_type
                )
        else:
            self._current_return_type = None
            self._current_return_constraint_type = None
        self._assigned = set(self._module_assigned)
        self._deleted_refs = set()
        self._current_generic_params = func.generic_params
        self._const_method_self = decorators_mark_const_method(func.decorator_calls)
        self._except_depth = 0
        self._match_narrowing_stack = []
        self._current_function = func
        self._destructor_local_constructor_receivers = set()
        self._destructor_self_ref_receivers = set()

        if func.provenance.builtin_module:
            self._grounding = grounding_for_module(func.provenance.builtin_module)
        elif func.symbol_identity.has(FunctionCapability.VARIADIC_PRINT):
            self._grounding = grounding_for_module(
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
                self._infer_current_return_type
                and self._current_return_type is not None
            ):
                func.return_type = self._current_return_type
            elif (
                self._infer_current_return_type
                and self._current_return_constraint_type is not None
            ):
                func.return_type = self._current_return_constraint_type
            success = True
        finally:
            self._current_return_type = prev_return_type
            self._current_return_constraint_type = prev_return_constraint_type
            self._current_return_closed_abi = prev_return_closed_abi
            self._infer_current_return_type = prev_infer_current_return_type
            self._infer_current_return_none_seen = prev_infer_current_return_none_seen
            self._assigned = prev_assigned
            self._deleted_refs = prev_deleted_refs
            self._grounding = prev_grounding
            self._current_generic_params = prev_generic_params
            self._const_method_self = prev_const_method_self
            self._except_depth = prev_except_depth
            self._match_narrowing_stack = prev_match_narrowing_stack
            self._current_function = prev_current_function
            self._destructor_local_constructor_receivers = (
                prev_destructor_local_receivers
            )
            self._destructor_self_ref_receivers = prev_destructor_self_ref_receivers
            self._classes = prev_classes
            self._protocols = prev_protocols
            self._type_aliases = prev_type_aliases
            self._inferring_functions.discard(id(func))
            if success:
                self._inferred_functions.add(id(func))

    def _defer_template_function_body(self, func: HirFunction) -> bool:
        """识别需要实例化后再推断的函数，并记录对应模板种类。"""

        # 1. 签名声明没有函数体，但其返回类型仍需进入当前 storage type 语境。
        if func.is_ellipsis_body:
            if func.return_type:
                func.return_type = self._storage_type_context(func.return_type)
                func.return_type = self._resolve_type(func.return_type)
            self._inferred_functions.add(id(func))
            return True

        # 2. 模板种类有稳定优先级；实例化标记阻止再次把实例误判为模板。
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
        if func.generic_params and not func.specialization.is_instance(
            FunctionSpecializationKind.GENERIC
        ):
            return mark_template(FunctionSpecializationKind.GENERIC)
        return False

    def _prepare_function_inputs(self, func: HirFunction) -> None:
        """解析参数的 surface/storage 类型、默认值及初始赋值状态。"""

        # 1. 参数签名先转换为函数 ABI 使用的 storage 类型。
        for param in func.params:
            if param.type_annotation:
                original_param_type = self._resolve_type(param.type_annotation)
                param.surface_type_annotation = original_param_type
                if isinstance(original_param_type, HirIListType):
                    original_param_type = HirListType(inner=original_param_type.inner)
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

            # 2. 默认值在参数类型确定后推断并执行协议/实参 coercion。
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

        # 3. 闭包捕获值在进入函数体前也属于已赋值变量。
        for captured in func.captured_vars:
            self._assigned.add(captured.name)

    def _ensure_function_inferred(self, func: HirFunction) -> None:
        if func.return_type is None or id(func) not in self._inferred_functions:
            self._infer_function(func)

    def _function_effective_return_type(self, func: HirFunction) -> HirType | None:
        return (
            func.return_type or func.return_constraint_type or func.surface_return_type
        )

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
        self._classes = dict(self._classes)
        self._protocols = dict(self._protocols)
        self._type_aliases = dict(self._type_aliases)
        for decl in origin_module.declarations:
            if isinstance(decl, HirClass):
                self._classes.setdefault(decl.name, decl)
            elif isinstance(decl, HirProtocol):
                self._protocols.setdefault(decl.name, decl)
            elif isinstance(decl, HirTypeAlias):
                self._type_aliases.setdefault(decl.name, decl.target_type)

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
        modules: list[HirModule] = []
        seen: set[int] = set()

        def add(module: HirModule) -> None:
            if id(module) in seen:
                return
            seen.add(id(module))
            modules.append(module)

        add(root)
        root_declarations = [*root.body, *root.declarations]
        for decl in root_declarations:
            if isinstance(decl, HirModule):
                add(decl)
            if not isinstance(decl, HirImport):
                continue
            for namespace in decl.import_metadata.resolved_modules:
                if isinstance(namespace, HirModule):
                    add(namespace)
            for import_info in decl.import_metadata.resolved_imports:
                add(import_info.imported_module)
        return modules

    def _should_skip_self_for_template_detection(self, func: HirFunction) -> bool:
        if not (func.params and func.params[0].name == "self"):
            return False
        if func.symbol_identity.owner_name is not None:
            return True
        if func.declaring_protocol_name is not None:
            return True
        current_class = self._current_class
        return current_class is not None and func in current_class.members
