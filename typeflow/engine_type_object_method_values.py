"""TypeFlow type-object method call value responsibilities."""

from __future__ import annotations

__all__ = ["TypeObjectMethodValues"]

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
)


class TypeObjectMethodValues:
    """推导 type-object method dispatch 和 target values。"""

    def _method_receiver_dispatch_types(
        self, receiver_value: AbstractValue
    ) -> tuple[TypeKey, ...]:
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
        self,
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
                for method_owner, methods in self._lookup_method_layers(
                    class_def, method_name
                ):
                    layer_dispatched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(
                            method, target, method_owner
                        )
                        if self._method_expects_receiver(method):
                            continue
                        ordered = self._complete_call_args(
                            method.params, args, kwargs, env
                        )
                        ordered_exprs = (
                            self._complete_call_exprs(
                                method.params, positional_exprs, kwarg_exprs
                            )
                            if positional_exprs is not None
                            else None
                        )
                        if ordered is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(
                            method, ordered, ordered_exprs, env
                        ):
                            specialized = self._specialize_function(
                                method, narrowed_args
                            )
                            self._record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=self._method_specialization_owner(
                                    method_owner, method
                                ),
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
                f"method '{method_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return result

    def _type_object_dispatch_classes_for_target(
        self, target: TypeKey
    ) -> tuple[ClassDef, ...]:
        if self._is_interface_type(target):
            return self._dispatch_classes_for_type(target)
        class_def = self._lookup_class_by_name(str(target))
        if class_def is not None:
            return (class_def,)
        return ()
