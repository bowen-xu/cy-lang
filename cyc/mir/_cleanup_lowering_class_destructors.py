"""Cleanup lowering 的 class_destructors 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.cleanup import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirUnresolvedType,
    MirInstr,
    MirOperand,
    Opcode,
    is_variant_family_type,
)


class _CleanupLoweringClassDestructors:
    """封装 MIR cleanup 的 class_destructors 阶段。"""

    def _emit_class_destructor(self, var_name: str, cls_name: str | None):
        if cls_name is None:
            return
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        self._emit_class_destructor_for_addr(alloc, cls_name)

    def _emit_class_destructor_for_addr(self, alloc, cls_name: str | None):
        if cls_name is None:
            return
        dtor_func = self._class_destructor_function(cls_name)
        if dtor_func is not None:
            self._emit_class_destructor_call(dtor_func, alloc, cls_name)
        if self._class_fields_have_cleanup_effect(cls_name):
            self._emit_class_fields_cleanup_for_addr(alloc, cls_name)

    def _emit_class_destructor_call(self, dtor_func, alloc, cls_name: str) -> None:
        mangled_dtor = self._class_destructor_callee_name(dtor_func, cls_name)
        dtor_call = self._current_func.new_var("dtor")
        if self._class_destructor_may_unwind(dtor_func):
            unwind_label = self._class_destructor_cleanup_range_unwind_label()
            self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=mangled_dtor),
                args=[alloc],
                dest=dtor_call,
                return_type=None,
                unwind_label=unwind_label,
                may_unwind_for_cleanup=unwind_label is None,
            )
        else:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL, dest=dtor_call,
                lhs=MirOperand(kind='const', value=mangled_dtor),
                rhs=MirOperand(kind='const', value=[alloc]),
            ))

    def _class_destructor_may_unwind(self, dtor_func) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        if getattr(self, "_emitting_zero_cost_cleanup_landing", False):
            return False
        may_unwind = getattr(self, "_function_may_unwind_in_zero_cost_context", None)
        if not callable(may_unwind):
            return False
        return bool(may_unwind(dtor_func, set()))

    def _class_destructor_cleanup_range_unwind_label(self) -> str | None:
        context = getattr(self, "_active_cleanup_range_context", None)
        if context is None or getattr(self, "_emitting_zero_cost_cleanup_landing", False):
            return None
        cleanup_label = getattr(self, "_zero_cost_remaining_cleanup_unwind_label", None)
        if not callable(cleanup_label):
            return None
        start, current_index = context
        return cleanup_label(start, current_index)

    def _class_has_cleanup_effect(self, cls_name: str, visiting: set[str] | None = None) -> bool:
        if self._class_destructor_function_name(cls_name) is not None:
            return True
        return self._class_fields_have_cleanup_effect(cls_name, visiting)

    def _class_destructor_function_name(self, cls_name: str) -> str | None:
        dtor_func = self._class_destructor_function(cls_name)
        if dtor_func is None:
            return None
        return self._class_destructor_callee_name(dtor_func, cls_name)

    def _class_destructor_function(self, cls_name: str):
        cls = getattr(self, "_classes", {}).get(cls_name)
        if cls is None:
            return None
        for member in getattr(cls, "members", ()):
            if getattr(member, "name", None) == "__del__" or getattr(member, "source_name", None) == "__del__":
                return member
        return None

    def _class_destructor_callee_name(self, dtor_func, cls_name: str) -> str:
        lowered_name = getattr(self, "_lowered_function_name", None)
        if lowered_name is not None:
            return lowered_name(dtor_func)
        owner = getattr(dtor_func, "_owner_class_name", cls_name)
        return f"{owner}____del__"

    def _class_fields_have_cleanup_effect(self, cls_name: str, visiting: set[str] | None = None) -> bool:
        if visiting is None:
            visiting = set()
        if cls_name in visiting:
            return False
        visiting.add(cls_name)
        cls = getattr(self, "_classes", {}).get(cls_name)
        fields = getattr(cls, "_field_types", {}) if cls is not None else {}
        return any(self._type_cleanup_has_effect(field_type, visiting) for field_type in fields.values())

    def _type_cleanup_has_effect(self, typ, visiting: set[str]) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if isinstance(typ, HirArrayType):
            return self._type_cleanup_has_effect(typ.inner, visiting)
        if isinstance(typ, HirTupleType):
            return any(self._type_cleanup_has_effect(element, visiting) for element in typ.elements)
        if is_variant_family_type(typ):
            return any(self._type_cleanup_has_effect(member, visiting) for member in typ.members)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            return self._class_has_cleanup_effect(typ.name, visiting)
        return False
