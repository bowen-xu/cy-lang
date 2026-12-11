"""Address and type adjustments required for ref/cref/vref construction."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.class_layout import class_base_field_offset
from cyc.hir.nodes import (
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorReferenceAddressMixin"]


class ConstructorReferenceAddressMixin(_ConstructorExpressionHostBase, ABC):
    """Adjust the ref/cref base class address and construct the reference address value."""

    @override
    def _adjust_reference_base_addr(
        self: ConstructorExpressionHost,
        addr: MirVar,
        actual_type: HirType | None,
        expected_ref_type: HirType | None,
    ) -> MirVar:
        expected_ref_type = self._canonical_type(expected_ref_type)
        if not isinstance(expected_ref_type, (HirRefType, HirCrefType)):
            return addr
        target_type = self._canonical_type(expected_ref_type.inner)
        actual_type = self._canonical_type(actual_type)
        if isinstance(actual_type, (HirRefType, HirCrefType)):
            actual_type = self._canonical_type(actual_type.inner)
        if not isinstance(actual_type, HirUnresolvedType) or not isinstance(
            target_type,
            HirUnresolvedType,
        ):
            return addr
        if actual_type.name == target_type.name:
            return addr
        actual_cls = self._classes.get(actual_type.name)
        if actual_cls is None:
            return addr
        offset = class_base_field_offset(actual_cls, target_type.name, self._classes)
        if offset is None or offset == 0:
            return addr
        base_addr = self._current_func.new_var("ref_base_addr")
        base_addr.type = target_type
        base_addr.type_hint = target_type.name
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CLASS_BASE_ADDR,
                dest=base_addr,
                lhs=MirOperand(kind="var", value=addr),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "actual_type": actual_type,
                        "target_type": target_type,
                        "field_offset": offset,
                    },
                ),
            )
        )
        return base_addr

    @override
    def _ref_like_address_value(
        self, addr: MirVar, ref_type: HirType | None
    ) -> MirVar:
        result = self._current_func.new_var("ref_addr")
        result.type = ref_type
        if (
            isinstance(ref_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(ref_type.inner), HirFuncType)
            and addr.callable_abi == "clean"
        ):
            result.ref_inner_callable_abi = "clean"
        self._mark_ref_inner_clean_callable_storage_abi(result, ref_type)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        zero = self._current_func.new_var("ref_zero")
        zero.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=zero,
                lhs=MirOperand(kind="const", value=0, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.PTR_ADD,
                dest=result,
                lhs=MirOperand(kind="var", value=addr),
                rhs=MirOperand(kind="var", value=zero),
            )
        )
        return result

    @override
    def _vref_unsafe_cast_type_ids(
        self: ConstructorExpressionHost, target_inner_type: HirType | None
    ) -> list[int]:
        target_inner_type = self._canonical_type(target_inner_type)
        if not isinstance(target_inner_type, HirUnresolvedType):
            return [self._type_id(target_inner_type)]
        target_name = target_inner_type.name
        ids = [self._type_id(target_inner_type)]
        for class_name in sorted(self._classes):
            if class_name == target_name:
                continue
            if self._is_subclass_name(class_name, target_name):
                ids.append(self._type_id(HirUnresolvedType(name=class_name)))
        return ids
