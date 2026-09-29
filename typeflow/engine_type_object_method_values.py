"""TypeFlow type-object method call value responsibilities."""

from __future__ import annotations

__all__ = ["TypeObjectMethodValues"]

from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionParam
from typeflow.model import Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
)


class _TypeObjectMethodValuesHost(Protocol):
    """type-object method dispatch 所需的最小宿主协作契约。"""

    max_variant_members: int

    def _type_object_value_members(
        self, value: AbstractValue
    ) -> tuple[TypeKey, ...]: ...

    def _is_interface_type(self, typ: TypeKey) -> bool: ...

    def _interface_type_has_method(self, typ: TypeKey, method_name: str) -> bool: ...

    def _dispatch_classes_for_type(self, typ: TypeKey) -> tuple[ClassDef, ...]: ...

    def _type_object_dispatch_classes_for_target(
        self, target: TypeKey
    ) -> tuple[ClassDef, ...]: ...

    def _lookup_class_by_name(self, name: str, module: str | None = None) -> ClassDef | None: ...

    def _lookup_method_layers(
        self, class_def: ClassDef, method_name: str
    ) -> tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]: ...

    def _substitute_method_for_receiver_type(
        self, method: FunctionDef, receiver_type: TypeKey, class_def: ClassDef
    ) -> FunctionDef: ...

    def _method_expects_receiver(self, method: FunctionDef) -> bool: ...

    def _complete_call_args(
        self,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None: ...

    def _complete_call_exprs(
        self,
        params: tuple[FunctionParam, ...],
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> tuple[Expr, ...] | None: ...

    def _function_call_narrowed_candidates(
        self,
        function: FunctionDef,
        ordered: list[AbstractValue],
        ordered_exprs: tuple[Expr | None, ...] | None,
        env: TypeEnv | None,
    ) -> tuple[list[AbstractValue], ...]: ...

    def _specialize_function(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionDef: ...

    def _record_generic_specialization(
        self,
        function: FunctionDef,
        specialized: FunctionDef,
        args: list[AbstractValue],
        *,
        owner_name: str | None = None,
    ) -> None: ...

    def _method_specialization_owner(
        self, class_def: ClassDef, method: FunctionDef
    ) -> str: ...

    def _solve_static_method_summary(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue: ...


class TypeObjectMethodValues:
    """推导 type-object method dispatch 和 target values。"""

    def _method_receiver_dispatch_types(self, receiver_value: AbstractValue) -> tuple[TypeKey, ...]:
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return ()
        members: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                members.extend(typ.args)
            else:
                members.append(typ)
        return tuple(dict.fromkeys(members))

    def _infer_type_object_method_call(
        self: _TypeObjectMethodValuesHost,
        method_name: str,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for typ in self._type_object_value_members(receiver_value):
            if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
                invalid.append(typ)
                continue
            target = typ.args[0]
            if self._is_interface_type(target) and not self._interface_type_has_method(
                target, method_name
            ):
                invalid.append(typ)
                continue
            dispatch_classes = self._type_object_dispatch_classes_for_target(target)
            if not dispatch_classes:
                invalid.append(typ)
                continue
            dispatched = False
            for class_def in dispatch_classes:
                for method_owner, methods in self._lookup_method_layers(class_def, method_name):
                    layer_dispatched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(
                            method, target, method_owner
                        )
                        if self._method_expects_receiver(method):
                            continue
                        ordered = self._complete_call_args(method.params, args, kwargs, env)
                        ordered_exprs = (
                            self._complete_call_exprs(method.params, positional_exprs, kwarg_exprs)
                            if positional_exprs is not None
                            else None
                        )
                        if ordered is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(
                            method, ordered, ordered_exprs, env
                        ):
                            specialized = self._specialize_function(method, narrowed_args)
                            self._record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=self._method_specialization_owner(method_owner, method),
                            )
                            summary_value = self._solve_static_method_summary(
                                method_owner,
                                specialized,
                                narrowed_args,
                                env=env,
                                materialization_site=call_site,
                            )
                            dispatched = True
                            layer_dispatched = True
                            result = result.join(
                                summary_value, max_members=self.max_variant_members
                            )
                    if layer_dispatched:
                        break
            if not dispatched:
                invalid.append(typ)
        if invalid:
            raise TypeFlowError(
                f"method '{method_name}' is not available for possible "
                f"type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return result

    def _type_object_dispatch_classes_for_target(
        self: _TypeObjectMethodValuesHost, target: TypeKey
    ) -> tuple[ClassDef, ...]:
        if self._is_interface_type(target):
            return self._dispatch_classes_for_type(target)
        class_def = self._lookup_class_by_name(str(target))
        if class_def is not None:
            return (class_def,)
        return ()
