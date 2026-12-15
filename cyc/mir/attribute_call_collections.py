"""Container operation and class method lowering for attribute calls."""

from __future__ import annotations

from typing import cast

from cyc.hir.class_layout import class_linearization
from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirExpression,
    HirFunction,
    HirListType,
    HirSetType,
    HirSubscript,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.symbol_identity import function_owner_symbol_name
from cyc.hir.type_identity import (
    is_std_prelude_class,
    semantic_types_equal,
    std_class_template_name,
)
from cyc.mir.attribute_call_contract import (
    AttributeCallResult,
    CollectionElementMutationPayload,
    DictRemovePayload,
    mir_callable_storage_abi,
    resolved_call_function,
)
from cyc.mir.attribute_call_host import AttributeCallLoweringContext
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.std_container_literals import stage_rvalue_class_receiver

__all__: list[str] = ["AttributeCallCollectionAndClassLoweringMixin"]


class AttributeCallCollectionAndClassLoweringMixin:
    """Lower list/set/dict operations and resolved class method calls."""

    def _lower_collection_method_call(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult | None:
        obj_type = self._canonical_type(obj.resolved_type)
        if isinstance(obj_type, HirListType) and method_name == "append":
            return self._lower_list_append(expr, obj, obj_type)
        if isinstance(obj_type, HirSetType) and method_name == "add":
            return self._lower_set_add(expr, obj, obj_type)
        if isinstance(obj_type, HirDictType) and method_name == "remove":
            return self._lower_dict_remove(expr, obj, obj_type)
        if isinstance(obj_type, HirSetType) and method_name == "remove":
            return self._lower_set_remove(expr, obj, obj_type)
        return None

    def _lower_list_append(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        list_type: HirListType,
    ) -> AttributeCallResult:
        obj_var, _ = self._lower_expr(obj)
        storage_abi = mir_callable_storage_abi(obj_var)
        callable_metadata = self._project_list_element_callable_metadata(
            obj_var,
            storage_abi,
        )
        value_var, _ = self._lower_expr_with_callable_abi_context(
            expr.args[0],
            expected_type=list_type.inner,
            allow_clean_callable=(
                any(value is not None for value in callable_metadata.values())
                or self._type_can_use_clean_callable_storage_context(list_type.inner)
            ),
        )
        payload = CollectionElementMutationPayload(
            element_type=list_type.inner,
            value=value_var,
            callable_storage_abi=storage_abi,
            callable_metadata=callable_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_APPEND,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=payload.as_metadata()),
            )
        )
        result = self._current_func.new_var("list_append")
        result.type = expr.resolved_type
        return result, expr.resolved_type

    def _lower_set_add(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        set_type: HirSetType,
    ) -> AttributeCallResult:
        obj_var, _ = self._lower_expr(obj)
        storage_abi = mir_callable_storage_abi(obj_var)
        callable_metadata = self._project_set_element_callable_metadata(
            obj_var,
            storage_abi,
        )
        value_var, _ = self._lower_expr_with_callable_abi_context(
            expr.args[0],
            expected_type=set_type.inner,
            allow_clean_callable=(
                callable_metadata.get("elem_callable_abi") == "clean"
                or self._type_can_use_clean_callable_storage_context(set_type.inner)
            ),
        )
        payload = CollectionElementMutationPayload(
            element_type=set_type.inner,
            value=value_var,
            callable_storage_abi=storage_abi,
            callable_metadata=callable_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.SET_ADD,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=payload.as_metadata()),
            )
        )
        result = self._current_func.new_var("set_add")
        result.type = expr.resolved_type
        return result, expr.resolved_type

    def _lower_dict_remove(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        dict_type: HirDictType,
    ) -> AttributeCallResult:
        obj_var, _ = self._lower_expr(obj)
        key_var, _ = self._lower_expr(expr.args[0])
        payload = DictRemovePayload(
            key_type=dict_type.key,
            value_type=dict_type.value,
            key=key_var,
            value_callable_abi=obj_var.dict_value_callable_abi,
        )
        return self._emit_collection_remove(
            expr,
            obj_var,
            Opcode.DICT_REMOVE,
            payload.as_metadata(),
        )

    def _lower_set_remove(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        set_type: HirSetType,
    ) -> AttributeCallResult:
        obj_var, _ = self._lower_expr(obj)
        value_var, _ = self._lower_expr_with_callable_abi_context(
            expr.args[0],
            expected_type=set_type.inner,
            allow_clean_callable=self._type_can_use_clean_callable_storage_context(
                set_type.inner
            ),
        )
        storage_abi = mir_callable_storage_abi(obj_var)
        payload = CollectionElementMutationPayload(
            element_type=set_type.inner,
            value=value_var,
            callable_storage_abi=storage_abi,
            callable_metadata=self._project_set_element_callable_metadata(obj_var),
        )
        return self._emit_collection_remove(
            expr,
            obj_var,
            Opcode.SET_REMOVE,
            payload.as_metadata(),
        )

    def _emit_collection_remove(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj_var: MirVar,
        opcode: Opcode,
        metadata: dict[str, object],
    ) -> AttributeCallResult:
        result = self._current_func.new_var("remove")
        result.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=opcode,
                dest=result,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value=metadata),
            )
        )
        return result, expr.resolved_type

    def _lower_class_method_call(
        self: AttributeCallLoweringContext,
        expr: HirCall,
        obj: HirExpression,
        method_name: str,
    ) -> AttributeCallResult:
        receiver_expr = expr.runtime_dispatch.cref_method_receiver or obj
        receiver_type = self._canonical_type(receiver_expr.resolved_type)
        obj_var: MirVar | None = None
        if isinstance(receiver_type, HirUnresolvedType) and (
            receiver_type.name in self._class_fields
        ):
            if isinstance(receiver_expr, HirSubscript):
                obj_var = self._lower_subscript_addr(receiver_expr)
            elif self._is_lowerable_lvalue_expr(receiver_expr):
                obj_var = self._lower_lvalue_addr(receiver_expr)
        if obj_var is None:
            obj_var, _ = self._lower_expr(receiver_expr)
        resolved_method = resolved_call_function(expr)
        receiver_cls_name = self._class_hint_for_expr(obj)
        if receiver_cls_name is None:
            raise TypeError(f"method call on non-class object: {method_name}")
        full_host = cast(FunctionLoweringHost, cast(object, self))
        obj_var, is_expiring_rvalue = stage_rvalue_class_receiver(
            full_host, receiver_expr, obj_var, receiver_cls_name
        )

        owner_cls_name = receiver_cls_name
        if resolved_method is not None:
            owner_cls_name = (
                resolved_method.symbol_identity.owner_name
                or self._owner_class_name_for_resolved_method(
                    receiver_cls_name,
                    resolved_method,
                )
                or receiver_cls_name
            )
            if is_expiring_rvalue and method_name in {"values", "items"}:
                owner_cls = self._classes.get(owner_cls_name)
                if (
                    owner_cls is not None
                    and is_std_prelude_class(owner_cls)
                    and std_class_template_name(owner_cls) == "dict"
                ):
                    take_method = owner_cls.method_definitions.get(
                        f"__{method_name}_take__"
                    )
                    if isinstance(take_method, HirFunction):
                        resolved_method = take_method
            mangled = function_owner_symbol_name(
                resolved_method,
                fallback_owner_name=owner_cls_name,
            )
        else:
            mangled = f"{receiver_cls_name}__{method_name}"

        if mangled not in self._class_methods.get(owner_cls_name, set()):
            raise TypeError(f"unknown method {receiver_cls_name}.{method_name}")
        if resolved_method is not None:
            mangled = self._function_abi_symbol_name(
                resolved_method,
                fallback_owner_name=owner_cls_name,
            )

        binds_receiver = self._method_binds_receiver(resolved_method)
        lowered_args: list[MirVar] = []
        if binds_receiver:
            obj_var = self._adjust_method_receiver_to_owner(
                obj_var,
                receiver_cls_name,
                owner_cls_name,
            )
            lowered_args.append(obj_var)

        method_args = list(expr.args)
        if resolved_method is not None:
            method_args = self._complete_call_args(
                resolved_method,
                method_args,
                expr.kwargs,
                skip_self=binds_receiver,
            )
        lowered_method_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            resolved_method,
            param_offset=1 if binds_receiver else 0,
            call_expr=expr,
        )
        lowered_method_args = self._materialize_owned_attr_call_args(
            lowered_method_args,
            method_args,
            resolved_method,
            param_offset=1 if binds_receiver else 0,
        )
        lowered_args.extend(lowered_method_args)

        result = self._current_func.new_var("call")
        result.type = expr.resolved_type
        self._mark_attr_call_callable_return_abi(result, resolved_method)
        _ = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(
                resolved_method
            ),
        )
        return result, expr.resolved_type

    def _owner_class_name_for_resolved_method(
        self: AttributeCallLoweringContext,
        receiver_cls_name: str,
        method: HirFunction | None,
    ) -> str | None:
        if method is None:
            return None
        for cls in self._classes.values():
            if any(
                member is method
                for member in cls.members
                if isinstance(member, HirFunction)
            ):
                return cls.name

        receiver_cls = self._classes.get(receiver_cls_name)
        if receiver_cls is None:
            return None
        method_params = self._non_variadic_params(method)
        for cls in reversed(class_linearization(receiver_cls, self._classes)):
            for member in cls.members:
                if not isinstance(member, HirFunction):
                    continue
                if (member.source_name or member.name) != (
                    method.source_name or method.name
                ):
                    continue
                member_params = self._non_variadic_params(member)
                if len(member_params) != len(method_params):
                    continue
                if self._parameter_types_match(member_params, method_params):
                    return cls.name
        return None

    @staticmethod
    def _non_variadic_params(method: HirFunction) -> list[HirType | None]:
        return [
            param.type_annotation
            for param in method.params
            if not param.is_args and not param.is_kwargs
        ]

    def _parameter_types_match(
        self: AttributeCallLoweringContext,
        left: list[HirType | None],
        right: list[HirType | None],
    ) -> bool:
        return all(
            semantic_types_equal(
                self._canonical_type(left_type),
                self._canonical_type(right_type),
            )
            for left_type, right_type in zip(left, right)
        )
