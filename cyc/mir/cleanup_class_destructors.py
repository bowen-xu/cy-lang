"""MIR class-value destructor 与字段 cleanup 判定。"""

from __future__ import annotations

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
    HirUnresolvedType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import (
    CleanupLoweringContext,
    required_current_block,
    required_current_function,
)
from cyc.mir.eh_terminate import ensure_terminate_landing
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanupClassDestructorLoweringMixin"]


def _active_unwind_cleanup(host: CleanupLoweringContext) -> bool:
    """报告当前 cleanup 是否发生在已有异常传播的路径上。"""

    return host._uses_zero_cost_exceptions() and (  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup host contract
        host._emitting_zero_cost_cleanup_landing  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup host contract
        or host._propagating_exception_cleanup  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup host contract
    )


def _resolved_class_field_types(
    class_declaration: HirClass,
    classes: dict[str, HirClass],
) -> tuple[HirType, ...]:
    """收窄语义分析已经解析完成的 class field 类型。"""

    return tuple(
        ordered_class_field_types(class_declaration, classes).values()
    )


class CleanupClassDestructorLoweringMixin:
    """降低 class destructor，并递归判定字段 cleanup 效果。"""

    def _emit_class_destructor(
        self: CleanupLoweringContext,
        variable_name: str,
        class_name: str | None,
    ) -> None:
        if class_name is None:
            return
        allocation = self._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        if allocation is not None:
            self._emit_class_destructor_for_addr(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                allocation, class_name
            )

    def _emit_class_destructor_for_addr(
        self: CleanupLoweringContext,
        address: MirVar,
        class_name: str | None,
    ) -> None:
        if class_name is None:
            return
        field_guard = self._class_field_guard_state.get(address.name)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        field_flags = field_guard[0] if field_guard is not None else None
        destructor = self._class_destructor_function(class_name)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        if destructor is not None:
            self._emit_class_destructor_call(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                destructor, address, class_name, field_flags_alloc=field_flags
            )
        if self._class_fields_have_cleanup_effect(class_name):  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            self._emit_class_fields_cleanup_for_addr(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                address, class_name, field_flags_alloc=field_flags
            )

    def _emit_class_destructor_call(
        self: CleanupLoweringContext,
        destructor: HirFunction,
        address: MirVar,
        class_name: str,
        *,
        field_flags_alloc: MirVar | None = None,
    ) -> None:
        mangled_destructor = self._class_destructor_callee_name(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            destructor,
            class_name,
        )
        current_function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        current_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        result = current_function.new_var("dtor")
        if _active_unwind_cleanup(self) and self._function_exception_effect_summary(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            destructor, set()
        ).may_unwind:
            # 活动异常清理中的析构若再次抛出，必须立即终止；不能以普通 call
            # 把二次异常传给调用方 handler，也不能继续剩余清理。
            _ = self._emit_call_or_invoke(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                callee=MirOperand(kind="const", value=mangled_destructor),
                args=[address],
                dest=result,
                return_type=None,
                unwind_label=ensure_terminate_landing(current_function),
            )
            return
        if self._class_destructor_may_unwind(destructor):  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            unwind_label = self._class_destructor_cleanup_range_unwind_label()  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            if self._class_fields_have_cleanup_effect(class_name):  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                if unwind_label is None:
                    unwind_label = self._active_zero_cost_call_unwind_label()  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                if unwind_label is None:
                    unwind_label = self._zero_cost_function_cleanup_unwind_label()  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                unwind_label = self._zero_cost_class_fields_unwind_label(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                    address,
                    class_name,
                    None,
                    unwind_label,
                    field_flags_alloc=field_flags_alloc,
                )
            _ = self._emit_call_or_invoke(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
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
        if not self._uses_zero_cost_exceptions():  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            return False
        if self._emitting_zero_cost_cleanup_landing:  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            return False
        if self._propagating_exception_cleanup:  # pyright: ignore[reportPrivateUsage]  # 正在传播异常时析构不能进入同一 catch
            return False
        return self._function_exception_effect_summary(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            destructor, set()
        ).may_unwind

    def _class_destructor_cleanup_range_unwind_label(
        self: CleanupLoweringContext,
    ) -> str | None:
        if self._field_cleanup_unwind_label is not None:  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            return self._field_cleanup_unwind_label  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        context = self._active_cleanup_range_context  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        if context is None or self._emitting_zero_cost_cleanup_landing:  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            return None
        start, current_index = context
        return self._zero_cost_remaining_cleanup_unwind_label(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            start,
            current_index,
        )

    def _class_has_cleanup_effect(
        self: CleanupLoweringContext,
        class_name: str,
        visiting: set[str] | None = None,
    ) -> bool:
        if self._class_destructor_function_name(class_name) is not None:  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            return True
        return self._class_fields_have_cleanup_effect(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            class_name, visiting
        )

    def _class_destructor_function_name(
        self: CleanupLoweringContext, class_name: str
    ) -> str | None:
        destructor = self._class_destructor_function(class_name)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        if destructor is None:
            return None
        return self._class_destructor_callee_name(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            destructor, class_name
        )

    def _class_destructor_function(
        self: CleanupLoweringContext, class_name: str
    ) -> HirFunction | None:
        class_declaration = self._classes.get(class_name)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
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
        return self._lowered_function_name(destructor)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract

    def _class_fields_have_cleanup_effect(
        self: CleanupLoweringContext,
        class_name: str,
        visiting: set[str] | None = None,
    ) -> bool:
        active_classes: set[str] = set() if visiting is None else visiting
        if class_name in active_classes:
            return False
        active_classes.add(class_name)
        class_declaration = self._classes.get(class_name)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        if class_declaration is None:
            return False
        return any(
            self._type_cleanup_has_effect(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                field_type, active_classes
            )
            for field_type in _resolved_class_field_types(
                class_declaration,
                self._classes,  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
            )
        )

    def _type_cleanup_has_effect(
        self: CleanupLoweringContext,
        value_type: HirType,
        visiting: set[str],
    ) -> bool:
        canonical_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        if isinstance(
            canonical_type,
            (HirListType, HirDictType, HirSetType, HirFuncType),
        ):
            return True
        if isinstance(canonical_type, HirArrayType):
            return self._type_cleanup_has_effect(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                canonical_type.inner, visiting
            )
        if isinstance(canonical_type, HirTupleType):
            return any(
                self._type_cleanup_has_effect(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                    element, visiting
                )
                for element in canonical_type.elements
            )
        if is_variant_family_type(canonical_type):
            variant_type = canonical_type
            return any(
                self._type_cleanup_has_effect(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                    member, visiting
                )
                for member in variant_type.members
            )
        if (
            isinstance(canonical_type, HirUnresolvedType)
            and canonical_type.name in self._classes  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
        ):
            return self._class_has_cleanup_effect(  # pyright: ignore[reportPrivateUsage]  # 窄 class-cleanup host contract
                canonical_type.name, visiting
            )
        return False
