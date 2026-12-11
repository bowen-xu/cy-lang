"""MIR lowering for array allocation and placement construction."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, TypedDict, cast, override

from cyc.hir.nodes import (
    HirArrayType,
    HirExpression,
    HirFunction,
    HirListLiteral,
    HirLiteral,
    HirNewExpr,
    HirPrimitiveType,
    HirRefType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

else:

    class LoweringHost(Protocol):
        """Static host placeholder not instantiated at runtime."""

__all__: list[str] = [
    "LifetimeArrayAllocationKernel",
    "LifetimeArrayAllocationMixin",
    "NewArrayMetadata",
]


class NewArrayMetadata(TypedDict):
    """Describes shared MIR metadata for array allocation and element construction."""

    array_type: HirArrayType
    callable_storage_abi: CallableStorageAbi | None
    values: list[MirVar]
    elem_class_name: str | None
    elem_ctor: HirFunction | None
    elem_ctor_args: list[MirVar]


class LifetimeArrayAllocationHost(LoweringHost, Protocol):
    """Declares host capabilities required for array allocation lowering."""

    @property
    @override
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...

    def _type_can_use_clean_callable_storage_context(self, typ: HirType) -> bool: ...

    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType,
        allow_clean_callable: bool,
    ) -> tuple[MirVar, HirType | None]: ...

    def _class_name_from_type(self, typ: HirType | None) -> str | None: ...

    def _callable_storage_abi_for_clean_signature(
        self, typ: HirType
    ) -> CallableStorageAbi | None: ...

    def _mark_ref_inner_clean_callable_storage_abi(
        self, var: MirVar, typ: HirType | None
    ) -> None: ...

    def _apply_array_element_callable_storage_metadata(
        self,
        elem_addr: MirVar,
        elem_type: HirType,
        array_var: MirVar,
        array_callable_storage_abi: CallableStorageAbi | None,
    ) -> None: ...

    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...

    def _new_array_meta(
        self,
        expr: HirNewExpr,
        target_type: HirArrayType,
        *,
        _owns_storage: bool,
    ) -> NewArrayMetadata: ...

    def _array_default_ctors_use_zero_cost(self, meta: NewArrayMetadata) -> bool: ...

    def _uses_zero_cost_exceptions(self) -> bool: ...

    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression],
        *,
        skip_self: bool,
    ) -> list[HirExpression]: ...

    def _emit_zero_cost_array_default_ctors(
        self, array_var: MirVar, meta: NewArrayMetadata, *, owns_storage: bool
    ) -> None: ...


class LifetimeArrayAllocationMixin:
    """Lower array allocation and placement construction."""

    def _lower_new_array_expr(
        self: LifetimeArrayAllocationHost,
        expr: HirNewExpr,
        target_type: HirArrayType,
    ) -> ExpressionLoweringResult:
        meta = self._new_array_meta(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            expr, target_type, _owns_storage=True
        )
        var = self._current_func.new_var("newarray")
        var.type = expr.resolved_type
        var.callable_storage_abi = meta.get("callable_storage_abi")
        self._mark_ref_inner_clean_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            var, expr.resolved_type
        )
        if self._array_default_ctors_use_zero_cost(meta):  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            allocation_meta = dict(meta)
            allocation_meta["elem_ctor"] = None
            allocation_meta["elem_ctor_args"] = []
            allocation_meta["skip_elem_ctor"] = True
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                MirInstr(
                    opcode=Opcode.NEW_ARRAY,
                    dest=var,
                    rhs=MirOperand(kind="const", value=allocation_meta),
                )
            )
            self._emit_zero_cost_array_default_ctors(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                var, meta, owns_storage=True
            )
            return var, expr.resolved_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            MirInstr(
                opcode=Opcode.NEW_ARRAY,
                dest=var,
                rhs=MirOperand(kind="const", value=meta),
            )
        )
        return var, expr.resolved_type

    def _lower_placement_new_array_expr(
        self: LifetimeArrayAllocationHost,
        expr: HirNewExpr,
        target_type: HirArrayType,
    ) -> ExpressionLoweringResult:
        placement = expr.placement
        if placement is None:
            raise TypeError("placement array construction requires a target")
        placement_type = self._canonical_type(placement.resolved_type)
        if isinstance(placement_type, HirRefType):
            place_var, _ = self._lower_expr(placement)
        else:
            place_var = self._lower_lvalue_addr(placement)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
        meta = self._new_array_meta(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            expr, target_type, _owns_storage=False
        )
        if self._array_default_ctors_use_zero_cost(meta):  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            allocation_meta = dict(meta)
            allocation_meta["elem_ctor"] = None
            allocation_meta["elem_ctor_args"] = []
            allocation_meta["skip_elem_ctor"] = True
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                MirInstr(
                    opcode=Opcode.PLACEMENT_ARRAY,
                    lhs=MirOperand(kind="var", value=place_var),
                    rhs=MirOperand(kind="const", value=allocation_meta),
                )
            )
            self._emit_zero_cost_array_default_ctors(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                place_var, meta, owns_storage=False
            )
            if isinstance(placement_type, HirRefType):
                place_var.callable_storage_abi = meta.get("callable_storage_abi")
                self._mark_ref_inner_clean_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                    place_var, expr.resolved_type
                )
                return place_var, expr.resolved_type
            result = self._current_func.new_var("placement_array")
            result.type = expr.resolved_type
            result.callable_storage_abi = meta.get("callable_storage_abi")
            self._mark_ref_inner_clean_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                result, expr.resolved_type
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                MirInstr(
                    opcode=Opcode.PTR_ADD,
                    dest=result,
                    lhs=MirOperand(kind="var", value=place_var),
                    rhs=MirOperand(
                        kind="const",
                        value=0,
                        type=HirPrimitiveType(kind=PrimitiveKind.INT64),
                    ),
                )
            )
            return result, expr.resolved_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            MirInstr(
                opcode=Opcode.PLACEMENT_ARRAY,
                lhs=MirOperand(kind="var", value=place_var),
                rhs=MirOperand(kind="const", value=meta),
            )
        )
        if isinstance(placement_type, HirRefType):
            place_var.callable_storage_abi = meta.get("callable_storage_abi")
            self._mark_ref_inner_clean_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                place_var, expr.resolved_type
            )
            return place_var, expr.resolved_type
        result = self._current_func.new_var("placement_array")
        result.type = expr.resolved_type
        result.callable_storage_abi = meta.get("callable_storage_abi")
        self._mark_ref_inner_clean_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            result, expr.resolved_type
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            MirInstr(
                opcode=Opcode.PTR_ADD,
                dest=result,
                lhs=MirOperand(kind="var", value=place_var),
                rhs=MirOperand(
                    kind="const",
                    value=0,
                    type=HirPrimitiveType(kind=PrimitiveKind.INT64),
                ),
            )
        )
        return result, expr.resolved_type

    def _new_array_meta(
        self: LifetimeArrayAllocationHost,
        expr: HirNewExpr,
        target_type: HirArrayType,
        *,
        _owns_storage: bool,
    ) -> NewArrayMetadata:
        values: list[MirVar] = []
        if expr.args:
            initializer = expr.args[0]
            if not isinstance(initializer, HirListLiteral):
                raise TypeError("array initializer must be a list literal")
            allow_clean_elem = self._type_can_use_clean_callable_storage_context(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                target_type.inner
            )
            for element in initializer.elements:
                element_var, _ = self._lower_expr_with_callable_abi_context(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                    element,
                    expected_type=target_type.inner,
                    allow_clean_callable=allow_clean_elem,
                )
                values.append(element_var)
        elem_class_name = self._class_name_from_type(target_type.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
        resolved_constructor = expr.resolved_element_constructor
        if resolved_constructor is not None and not isinstance(
            resolved_constructor,
            HirFunction,
        ):
            raise TypeError("array element constructor must resolve to a function")
        ctor = resolved_constructor
        ctor_args: list[MirVar] = []
        if ctor is not None and not expr.args:
            for arg in self._complete_call_args(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                ctor, [], {}, skip_self=True
            ):
                arg_var, _ = self._lower_expr(arg)
                ctor_args.append(arg_var)
        return {
            "array_type": target_type,
            "callable_storage_abi": self._callable_storage_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
                target_type
            ),
            "values": values,
            "elem_class_name": elem_class_name,
            "elem_ctor": ctor,
            "elem_ctor_args": ctor_args,
        }

    def _array_default_ctors_use_zero_cost(
        self: LifetimeArrayAllocationHost, meta: NewArrayMetadata
    ) -> bool:
        ctor = meta.get("elem_ctor")
        return (
            ctor is not None
            and not meta.get("values")
            and self._uses_zero_cost_exceptions()  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
        )

    def _array_static_size_value(
        self: LifetimeArrayAllocationHost, array_type: HirArrayType
    ) -> int:
        size = array_type.size
        if isinstance(size, HirLiteral):
            size = size.value
        if size == "..." or size is None:
            raise TypeError(
                f"Cannot lower array lifetime without concrete size: {array_type}"
            )
        if isinstance(size, int):
            return size
        if isinstance(size, str):
            return int(size)
        raise TypeError(f"array size must be an integer literal: {size!r}")

    def _emit_array_element_addr(
        self: LifetimeArrayAllocationHost,
        array_var: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> MirVar:
        array_callable_storage_abi = (
            array_callable_storage_abi or array_var.callable_storage_abi
        )
        elem_addr = self._current_func.new_var("array_ctor_elem")
        elem_addr.type = array_type.inner
        self._apply_array_element_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            elem_addr,
            array_type.inner,
            array_var,
            array_callable_storage_abi,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime-array host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=array_var),
                rhs=MirOperand(kind="const", value=index),
            )
        )
        return elem_addr


class LifetimeArrayAllocationKernel:
    """Provides an explicit array-allocation kernel facade for the composition root."""

    @staticmethod
    def lower_new_array_expr(
        host: LifetimeArrayAllocationHost,
        expr: HirNewExpr,
        target_type: HirArrayType,
    ) -> ExpressionLoweringResult:
        """Lower array construction with owned storage."""

        return LifetimeArrayAllocationMixin._lower_new_array_expr(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeArrayAllocationMixin, cast(object, host)), expr, target_type
        )

    @staticmethod
    def lower_placement_new_array_expr(
        host: LifetimeArrayAllocationHost,
        expr: HirNewExpr,
        target_type: HirArrayType,
    ) -> ExpressionLoweringResult:
        """Lower placement array construction."""

        return LifetimeArrayAllocationMixin._lower_placement_new_array_expr(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeArrayAllocationMixin, cast(object, host)), expr, target_type
        )

    @staticmethod
    def new_array_meta(
        host: LifetimeArrayAllocationHost,
        expr: HirNewExpr,
        target_type: HirArrayType,
        *,
        owns_storage: bool,
    ) -> NewArrayMetadata:
        """Build array allocation metadata."""

        return LifetimeArrayAllocationMixin._new_array_meta(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeArrayAllocationMixin, cast(object, host)),
            expr,
            target_type,
            _owns_storage=owns_storage,
        )

    @staticmethod
    def array_default_ctors_use_zero_cost(
        host: LifetimeArrayAllocationHost, meta: NewArrayMetadata
    ) -> bool:
        """Return whether the array default constructor uses zero-cost EH."""

        return LifetimeArrayAllocationMixin._array_default_ctors_use_zero_cost(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeArrayAllocationMixin, cast(object, host)), meta
        )

    @staticmethod
    def array_static_size_value(
        host: LifetimeArrayAllocationHost, array_type: HirArrayType
    ) -> int:
        """Read the static array size."""

        return LifetimeArrayAllocationMixin._array_static_size_value(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeArrayAllocationMixin, cast(object, host)), array_type
        )

    @staticmethod
    def emit_array_element_addr(
        host: LifetimeArrayAllocationHost,
        array_var: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> MirVar:
        """Emit an array element address."""

        return LifetimeArrayAllocationMixin._emit_array_element_addr(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeArrayAllocationMixin, cast(object, host)),
            array_var,
            array_type,
            index,
            array_callable_storage_abi,
        )
