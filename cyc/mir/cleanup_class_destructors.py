"""MIR class-value destructor 与字段 cleanup 判定。"""

from __future__ import annotations

from typing import cast

from cyc.hir.class_layout import ordered_class_field_types
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import (
    CleanupLoweringContext,
    required_current_block,
    required_current_function,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanupClassDestructorLoweringMixin"]


def _resolved_class_field_types(
    class_declaration: HirClass,
    classes: dict[str, HirClass],
) -> tuple[HirType, ...]:
    """收窄语义分析已经解析完成的 class field 类型。"""

    field_types: list[HirType] = []
    for field_name, field_type in ordered_class_field_types(
        class_declaration,
        classes,
    ).items():
        if not isinstance(field_type, HirType):
            qualified_name = f"{class_declaration.name}.{field_name}"
            raise TypeError(
                f"class field {qualified_name} requires resolved HIR type metadata"
            )
        field_types.append(field_type)
    return tuple(field_types)


class CleanupClassDestructorLoweringMixin:
    """降低 class destructor，并递归判定字段 cleanup 效果。"""

    def _emit_class_destructor(
        self: CleanupLoweringContext,
        variable_name: str,
        class_name: str | None,
    ) -> None:
        if class_name is None:
            return
        allocation = self._alloc_for_name(variable_name)
        if allocation is not None:
            self._emit_class_destructor_for_addr(allocation, class_name)

    def _emit_class_destructor_for_addr(
        self: CleanupLoweringContext,
        address: MirVar,
        class_name: str | None,
    ) -> None:
        if class_name is None:
            return
        destructor = self._class_destructor_function(class_name)
        if destructor is not None:
            self._emit_class_destructor_call(destructor, address, class_name)
        if self._class_fields_have_cleanup_effect(class_name):
            self._emit_class_fields_cleanup_for_addr(address, class_name)

    def _emit_class_destructor_call(
        self: CleanupLoweringContext,
        destructor: HirFunction,
        address: MirVar,
        class_name: str,
    ) -> None:
        mangled_destructor = self._class_destructor_callee_name(
            destructor,
            class_name,
        )
        current_function = required_current_function(self._current_func)
        current_block = required_current_block(self._current_block)
        result = current_function.new_var("dtor")
        if self._class_destructor_may_unwind(destructor):
            unwind_label = self._class_destructor_cleanup_range_unwind_label()
            _ = self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=mangled_destructor),
                args=[address],
                dest=result,
                return_type=None,
                unwind_label=unwind_label,
                may_unwind_for_cleanup=unwind_label is None,
            )
            return
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                dest=result,
                lhs=MirOperand(kind="const", value=mangled_destructor),
                rhs=MirOperand(kind="const", value=[address]),
            )
        )

    def _class_destructor_may_unwind(
        self: CleanupLoweringContext, destructor: HirFunction
    ) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        if self._emitting_zero_cost_cleanup_landing:
            return False
        return self._function_exception_effect_summary(destructor, set()).may_unwind

    def _class_destructor_cleanup_range_unwind_label(
        self: CleanupLoweringContext,
    ) -> str | None:
        context = self._active_cleanup_range_context
        if context is None or self._emitting_zero_cost_cleanup_landing:
            return None
        start, current_index = context
        return self._zero_cost_remaining_cleanup_unwind_label(
            start,
            current_index,
        )

    def _class_has_cleanup_effect(
        self: CleanupLoweringContext,
        class_name: str,
        visiting: set[str] | None = None,
    ) -> bool:
        if self._class_destructor_function_name(class_name) is not None:
            return True
        return self._class_fields_have_cleanup_effect(class_name, visiting)

    def _class_destructor_function_name(
        self: CleanupLoweringContext, class_name: str
    ) -> str | None:
        destructor = self._class_destructor_function(class_name)
        if destructor is None:
            return None
        return self._class_destructor_callee_name(destructor, class_name)

    def _class_destructor_function(
        self: CleanupLoweringContext, class_name: str
    ) -> HirFunction | None:
        class_declaration = self._classes.get(class_name)
        if class_declaration is None:
            return None
        return next(
            (
                member
                for member in class_declaration.members
                if isinstance(member, HirFunction)
                and member.symbol_identity.source_name == "__del__"
            ),
            None,
        )

    def _class_destructor_callee_name(
        self: CleanupLoweringContext,
        destructor: HirFunction,
        class_name: str,
    ) -> str:
        _ = class_name
        return self._lowered_function_name(destructor)

    def _class_fields_have_cleanup_effect(
        self: CleanupLoweringContext,
        class_name: str,
        visiting: set[str] | None = None,
    ) -> bool:
        active_classes: set[str] = set() if visiting is None else visiting
        if class_name in active_classes:
            return False
        active_classes.add(class_name)
        class_declaration = self._classes.get(class_name)
        if class_declaration is None:
            return False
        return any(
            self._type_cleanup_has_effect(field_type, active_classes)
            for field_type in _resolved_class_field_types(
                class_declaration,
                self._classes,
            )
        )

    def _type_cleanup_has_effect(
        self: CleanupLoweringContext,
        value_type: HirType,
        visiting: set[str],
    ) -> bool:
        canonical_type = self._canonical_type(value_type)
        if isinstance(
            canonical_type,
            (HirListType, HirDictType, HirSetType, HirFuncType),
        ):
            return True
        if isinstance(canonical_type, HirArrayType):
            return self._type_cleanup_has_effect(canonical_type.inner, visiting)
        if isinstance(canonical_type, HirTupleType):
            return any(
                self._type_cleanup_has_effect(element, visiting)
                for element in canonical_type.elements
            )
        if is_variant_family_type(canonical_type):
            variant_type = cast(
                HirVariantType | HirUnionType,
                canonical_type,
            )
            return any(
                self._type_cleanup_has_effect(member, visiting)
                for member in variant_type.members
            )
        if (
            isinstance(canonical_type, HirUnresolvedType)
            and canonical_type.name in self._classes
        ):
            return self._class_has_cleanup_effect(canonical_type.name, visiting)
        return False
