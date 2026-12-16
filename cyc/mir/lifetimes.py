"""MIR lowering helpers for explicit object/array lifetime operations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast, overload, override

from cyc.hir.nodes import (
    HirArrayType,
    HirDel,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    release_call_class_arg_snapshots,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEndCatchInstr,
    MirHeapDeleteInvokeTerminator,
    MirLandingPad,
    MirResumeTerminator,
    MirThrowTerminator,
)
from cyc.mir.exception_abi import (
    ExceptionObjectSlots,
    ExceptionObjectValues,
    exception_object_values,
)
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lifetime_array_allocations import (
    LifetimeArrayAllocationHost,
    LifetimeArrayAllocationMixin,
    NewArrayMetadata,
)

__all__: list[str] = [
    "LifetimeLoweringKernel",
    "LifetimeLoweringMixin",
    "LifetimeLoweringOrchestrator",
]


if TYPE_CHECKING:

    class LifetimeLoweringHost(LifetimeArrayAllocationHost, Protocol):
        """Declare composition-root capabilities consumed by the lifetime lowering fragment."""

        _current_func: MirFunction
        _var_map: dict[str, MirVar]

        @override
        def _lower_expr(
            self, expression: HirExpression
        ) -> ExpressionLoweringResult: ...

        @overload
        def _canonical_type(self, typ: None) -> None: ...

        @overload
        def _canonical_type(self, typ: HirType) -> HirType: ...

        @override
        def _canonical_type(self, typ: HirType | None) -> HirType | None: ...

        @override
        def _class_name_from_type(self, typ: HirType | None) -> str | None: ...

        def _emit_constructor_call(
            self,
            *,
            class_name: str,
            self_var: MirVar,
            ctor: HirFunction | None,
            args: list[MirVar],
            unwind_label: str | None = None,
        ) -> None: ...

        def _lower_constructor_arg_exprs(
            self, ctor: HirFunction | None, expr: HirNewExpr
        ) -> list[MirVar]: ...

        def _set_current_block(self, block: MirBasicBlock) -> None: ...
        def _assign_target_alloc(self, target: HirNameRef) -> MirVar | None: ...
        def _active_zero_cost_unwind_label(self) -> str | None: ...
        def _active_zero_cost_call_unwind_label(self) -> str | None: ...
        def _zero_cost_function_cleanup_unwind_label(self) -> str | None: ...
        def _owned_cleanup_may_unwind(self, typ: HirType) -> bool: ...

        @override
        def _uses_zero_cost_exceptions(self) -> bool: ...

        def _build_zero_cost_payload_ctor_cleanup_landing(
            self, obj_ref: MirVar, class_name: str
        ) -> MirBasicBlock: ...

        def _build_zero_cost_exception_object_from_values(
            self, values: ExceptionObjectValues, name: str
        ) -> ExceptionObjectSlots: ...

        def _emit_delete(
            self,
            target_var: MirVar,
            inner_type: HirType | None,
            *,
            clear_slot: MirVar | None = None,
        ) -> None: ...

        def _clear_deleted_name_slot(
            self, name: str, target_type: HirRefType
        ) -> None: ...

        def _lower_new_expr(self, expr: HirNewExpr) -> ExpressionLoweringResult: ...

        def _lower_placement_new_array_expr(
            self, expr: HirNewExpr, target_type: HirArrayType
        ) -> ExpressionLoweringResult: ...

        def _lower_new_array_expr(
            self, expr: HirNewExpr, target_type: HirArrayType
        ) -> ExpressionLoweringResult: ...

        def _array_static_size_value(self, array_type: HirArrayType) -> int: ...

        def _emit_array_element_addr(
            self,
            array_var: MirVar,
            array_type: HirArrayType,
            index: int,
            array_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> MirVar: ...

        @override
        def _emit_zero_cost_array_default_ctors(
            self, array_var: MirVar, meta: NewArrayMetadata, *, owns_storage: bool
        ) -> None: ...

        def _build_zero_cost_array_ctor_cleanup_landing(
            self,
            array_var: MirVar,
            array_type: HirArrayType,
            elem_class_name: str,
            *,
            constructed_count: int,
            owns_storage: bool,
        ) -> MirBasicBlock: ...

        def _append_array_ctor_cleanup(
            self,
            array_var: MirVar,
            array_type: HirArrayType,
            elem_class_name: str,
            callable_storage_abi: CallableStorageAbi | None,
            constructed_count: int,
            owns_storage: bool,
        ) -> None: ...

        def _append_array_ctor_cleanup_rethrow(
            self,
            cleanup_block: MirBasicBlock,
            landing_pad: MirLandingPad,
            original_unwind_label: str,
            array_var: MirVar,
            array_type: HirArrayType,
            elem_class_name: str,
            callable_storage_abi: CallableStorageAbi | None,
            constructed_count: int,
            owns_storage: bool,
        ) -> None: ...

        def _lower_placement_new_object_expr(
            self, expr: HirNewExpr
        ) -> ExpressionLoweringResult: ...

        def _lower_new_object_expr(
            self, expr: HirNewExpr
        ) -> ExpressionLoweringResult: ...

else:

    class LifetimeLoweringHost:
        """Empty runtime base class; replaced by the lifetime host contract during static checking."""


def _append_deleted_slot_clear(
    host: LifetimeLoweringHost, target_slot: MirVar, target_type: HirRefType
) -> None:
    """Clear the local or module storage slot for a destroyed reference."""
    null_ref = host._current_func.new_var("null_ref")  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
    null_ref.type = target_type
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        MirInstr(
            opcode=Opcode.ADD,
            dest=null_ref,
            lhs=MirOperand(kind="const", value=0, type=target_type),
            rhs=MirOperand(kind="const", value=0, type=target_type),
        )
    )
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=null_ref),
            rhs=MirOperand(kind="var", value=target_slot),
        )
    )


class LifetimeLoweringMixin(LifetimeArrayAllocationMixin):
    """Lower ``new`` and ``del`` into lifetime-specific MIR opcodes."""

    def lower_del(self, stmt: HirDel) -> None:
        """Lower a ``del`` statement through the public responsibility entry point."""

        host: LifetimeLoweringHost = cast(LifetimeLoweringHost, cast(object, self))
        LifetimeLoweringMixin._lower_del(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # narrow host contract compatible with mixins
            host, stmt
        )

    def lower_new_expr(self, expr: HirNewExpr) -> ExpressionLoweringResult:
        """Lower a ``new`` expression through the public responsibility entry point."""

        host: LifetimeLoweringHost = cast(LifetimeLoweringHost, cast(object, self))
        return LifetimeLoweringMixin._lower_new_expr(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # narrow host contract compatible with mixins
            host, expr
        )

    if TYPE_CHECKING:

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # parameter name required by property setter contract

    def _lower_del(self: LifetimeLoweringHost, stmt: HirDel) -> None:
        target_var, _ = self._lower_expr(stmt.target)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        target_type = self._canonical_type(stmt.target.resolved_type)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        if not isinstance(target_type, HirRefType):
            raise TypeError("del target must be ref[T]")

        inner_type = self._canonical_type(target_type.inner)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        may_unwind = self._owned_cleanup_may_unwind(inner_type)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        name_slot = (
            self._assign_target_alloc(stmt.target)  # pyright: ignore[reportPrivateUsage]  # reuse local and global storage resolution from name binding
            if isinstance(stmt.target, HirNameRef)
            else None
        )
        self._emit_delete(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
            target_var, inner_type, clear_slot=name_slot if may_unwind else None
        )
        if name_slot is not None and not may_unwind:
            _append_deleted_slot_clear(self, name_slot, target_type)

    def _emit_delete(
        self: LifetimeLoweringHost,
        target_var: MirVar,
        inner_type: HirType | None,
        *,
        clear_slot: MirVar | None = None,
    ) -> None:
        if inner_type is None:
            raise TypeError("del requires a resolved target type")
        may_unwind = self._owned_cleanup_may_unwind(inner_type)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        if isinstance(inner_type, HirArrayType):
            elem_class_name = self._class_name_from_type(inner_type.inner)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
            callable_storage_abi = (
                target_var.ref_inner_callable_storage_abi
                or self._callable_storage_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
                    inner_type
                )
            )
            instruction = MirInstr(
                opcode=Opcode.DELETE_ARRAY,
                lhs=MirOperand(kind="var", value=target_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "array_type": inner_type,
                        "callable_storage_abi": callable_storage_abi,
                        "elem_class_name": elem_class_name,
                        "may_unwind": may_unwind,
                        "clear_slot": clear_slot,
                    },
                ),
            )
        else:
            class_name = self._class_name_from_type(inner_type)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
            if class_name is None:
                raise TypeError(
                    "del currently supports only ref[class] and ref[array[T, N]]"
                )
            instruction = MirInstr(
                opcode=Opcode.DELETE_OBJECT,
                lhs=MirOperand(kind="var", value=target_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "class_name": class_name,
                        "may_unwind": may_unwind,
                        "clear_slot": clear_slot,
                    },
                ),
            )
        if may_unwind:
            unwind = self._active_zero_cost_call_unwind_label()  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
            if unwind is None:
                unwind = self._zero_cost_function_cleanup_unwind_label()  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
            if unwind is not None:
                normal = self._current_func.new_block("heap_delete_normal")  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
                self._current_block.terminator = MirHeapDeleteInvokeTerminator(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
                    instruction=instruction,
                    normal_label=normal.label,
                    unwind_label=unwind,
                )
                self._set_current_block(normal)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
                return
        self._current_block.instructions.append(instruction)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract

    def _clear_deleted_name_slot(
        self: LifetimeLoweringHost, name: str, target_type: HirRefType
    ) -> None:
        target_slot = self._var_map.get(name)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        if target_slot is None:
            return
        _append_deleted_slot_clear(self, target_slot, target_type)

    def _lower_new_expr(
        self: LifetimeLoweringHost, expr: HirNewExpr
    ) -> ExpressionLoweringResult:
        target_type = self._canonical_type(expr.target_type)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        if isinstance(target_type, HirArrayType):
            if expr.placement is not None:
                return self._lower_placement_new_array_expr(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
                    expr, target_type
                )
            return self._lower_new_array_expr(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
                expr, target_type
            )
        if expr.placement is not None:
            return self._lower_placement_new_object_expr(expr)  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
        return self._lower_new_object_expr(expr)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract

    def _emit_zero_cost_array_default_ctors(
        self: LifetimeLoweringHost,
        array_var: MirVar,
        meta: NewArrayMetadata,
        *,
        owns_storage: bool,
    ) -> None:
        ctor = meta.get("elem_ctor")
        class_name = meta.get("elem_class_name")
        array_type = meta.get("array_type")
        if ctor is None or class_name is None:
            return
        count = self._array_static_size_value(array_type)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        for index in range(count):
            elem_addr = self._emit_array_element_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                array_var,
                array_type,
                index,
                meta.get("callable_storage_abi"),
            )
            cleanup_landing = self._build_zero_cost_array_ctor_cleanup_landing(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                array_var,
                array_type,
                class_name,
                constructed_count=index,
                owns_storage=owns_storage,
            )
            self._emit_constructor_call(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                class_name=class_name,
                self_var=elem_addr,
                ctor=ctor,
                args=meta.get("elem_ctor_args", []),
                unwind_label=cleanup_landing.label,
            )

    def _build_zero_cost_array_ctor_cleanup_landing(
        self: LifetimeLoweringHost,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        *,
        constructed_count: int,
        owns_storage: bool,
    ) -> MirBasicBlock:
        original_unwind_label = self._active_zero_cost_unwind_label()  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        callable_storage_abi = (
            array_var.callable_storage_abi
            or array_var.ref_inner_callable_storage_abi
            or self._callable_storage_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                array_type
            )
        )
        cleanup_block = self._current_func.new_block("array_ctor_cleanup_landing")  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[]
            if original_unwind_label is None
            else [
                MirCatchClause(
                    type_name=None, type_id=None, target_label=cleanup_block.label
                )
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        if self._current_func.personality is None:  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            self._current_func.personality = DEFAULT_EH_PERSONALITY  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract

        previous_block = self._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        self._current_block = cleanup_block  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        if original_unwind_label is None:
            self._append_array_ctor_cleanup(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                array_var,
                array_type,
                elem_class_name,
                callable_storage_abi,
                constructed_count,
                owns_storage,
            )
            cleanup_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad.result
            )
            self._current_block = previous_block  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            return cleanup_block

        self._append_array_ctor_cleanup_rethrow(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            cleanup_block,
            landing_pad,
            original_unwind_label,
            array_var,
            array_type,
            elem_class_name,
            callable_storage_abi,
            constructed_count,
            owns_storage,
        )
        self._current_block = previous_block  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        return cleanup_block

    def _append_array_ctor_cleanup(
        self: LifetimeLoweringHost,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        callable_storage_abi: CallableStorageAbi | None,
        constructed_count: int,
        owns_storage: bool,
    ) -> None:
        """Write the array constructor cleanup opcode to the current cleanup block."""

        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            MirInstr(
                opcode=Opcode.ARRAY_CTOR_CLEANUP,
                lhs=MirOperand(kind="var", value=array_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "array_type": array_type,
                        "callable_storage_abi": callable_storage_abi,
                        "elem_class_name": elem_class_name,
                        "constructed_count": constructed_count,
                        "owns_storage": owns_storage,
                    },
                ),
            )
        )

    def _append_array_ctor_cleanup_rethrow(
        self: LifetimeLoweringHost,
        cleanup_block: MirBasicBlock,
        landing_pad: MirLandingPad,
        original_unwind_label: str,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        callable_storage_abi: CallableStorageAbi | None,
        constructed_count: int,
        owns_storage: bool,
    ) -> None:
        """Extract the outer exception payload and rethrow it along the original unwind edge."""

        caught_exception = MirVar(
            name=f"%{cleanup_block.label}_exception", type=HirUrefType()
        )
        type_id = MirVar(
            name=f"%{cleanup_block.label}_type",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        message_ptr = MirVar(
            name=f"%{cleanup_block.label}_message_ptr", type=HirUrefType()
        )
        message_len = MirVar(
            name=f"%{cleanup_block.label}_message_len",
            type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        payload = MirVar(name=f"%{cleanup_block.label}_payload", type=HirUrefType())
        landing_pad_result = cast(MirVar, landing_pad.result)
        self._current_func.locals.extend(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            [caught_exception, type_id, message_ptr, message_len, payload]
        )
        cleanup_block.instructions.extend(
            [
                MirBeginCatchInstr(
                    landing_pad=landing_pad_result, dest=caught_exception
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.TYPE_ID,
                    dest=type_id,
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.MESSAGE_PTR,
                    dest=message_ptr,
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.MESSAGE_LEN,
                    dest=message_len,
                ),
                MirCaughtExceptionFieldInstr(
                    caught_exception=caught_exception,
                    field=MirCaughtExceptionField.PAYLOAD,
                    dest=payload,
                ),
            ]
        )
        self._append_array_ctor_cleanup(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            array_var,
            array_type,
            elem_class_name,
            callable_storage_abi,
            constructed_count,
            owns_storage,
        )
        message = self._current_func.new_var(f"{cleanup_block.label}_message")  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        message.type = HirUnresolvedType(name="str")
        cleanup_block.instructions.append(
            MirBuildStrValueInstr(
                ptr=message_ptr,
                length=message_len,
                dest=message,
            )
        )
        thrown_object = self._build_zero_cost_exception_object_from_values(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            exception_object_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            f"{cleanup_block.label}_rethrow",
        )
        cleanup_block.instructions.append(MirEndCatchInstr())
        cleanup_block.terminator = MirThrowTerminator(
            exception_object=thrown_object.object,
            unwind_label=original_unwind_label,
        )

    def _lower_placement_new_object_expr(
        self: LifetimeLoweringHost, expr: HirNewExpr
    ) -> ExpressionLoweringResult:
        class_name = self._class_name_from_type(expr.target_type)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        if class_name is None:
            raise TypeError(
                "placement new currently supports only class types or array[T, N]"
            )

        placement = expr.placement
        if placement is None:
            raise TypeError("placement object construction requires a target")
        placement_type = self._canonical_type(placement.resolved_type)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        if isinstance(placement_type, HirRefType):
            place_var, _ = self._lower_expr(placement)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        else:
            place_var = self._lower_lvalue_addr(placement)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        ctor = expr.resolved_ctor
        if ctor is not None and not isinstance(ctor, HirFunction):
            raise TypeError("object constructor must resolve to a function")
        lowered_args = self._lower_constructor_arg_exprs(ctor, expr)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract

        self._emit_constructor_call(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            class_name=class_name,
            self_var=place_var,
            ctor=ctor,
            args=lowered_args,
        )
        if isinstance(placement_type, HirRefType):
            return place_var, expr.resolved_type
        result = self._current_func.new_var("placement_obj")  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        result.type = expr.resolved_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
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

    def _lower_new_object_expr(
        self: LifetimeLoweringHost, expr: HirNewExpr
    ) -> ExpressionLoweringResult:
        class_name = self._class_name_from_type(expr.target_type)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        if class_name is None:
            raise TypeError("new currently supports only class types or array[T, N]")

        ctor = expr.resolved_ctor
        if ctor is not None and not isinstance(ctor, HirFunction):
            raise TypeError("object constructor must resolve to a function")
        lowered_args = self._lower_constructor_arg_exprs(ctor, expr)  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract

        var = self._current_func.new_var("newobj")  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
        var.type = expr.resolved_type
        if ctor is not None and self._uses_zero_cost_exceptions():  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                MirInstr(
                    opcode=Opcode.NEW_OBJECT,
                    dest=var,
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "class_name": class_name,
                            "skip_ctor": True,
                        },
                    ),
                )
            )
            cleanup_landing = self._build_zero_cost_payload_ctor_cleanup_landing(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                var, class_name
            )
            self._emit_constructor_call(  # pyright: ignore[reportPrivateUsage]  # Narrow lifetime host contract
                class_name=class_name,
                self_var=var,
                ctor=ctor,
                args=lowered_args,
                unwind_label=cleanup_landing.label,
            )
            return var, expr.resolved_type

        release_call_class_arg_snapshots(
            cast(CallClassSnapshotHost, cast(object, self)),
            lowered_args,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow lifetime host contract
            MirInstr(
                opcode=Opcode.NEW_OBJECT,
                dest=var,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "class_name": class_name,
                        "args": lowered_args,
                        "ctor": ctor,
                    },
                ),
            )
        )
        return var, expr.resolved_type


class LifetimeLoweringKernel:
    """Provide an explicit lifetime kernel facade for the composition root."""

    @staticmethod
    def emit_delete(
        host: LifetimeLoweringHost,
        target_var: MirVar,
        inner_type: HirType | None,
        *,
        clear_slot: MirVar | None = None,
    ) -> None:
        """Emit delete MIR."""

        LifetimeLoweringMixin._emit_delete(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)),
            target_var,
            inner_type,
            clear_slot=clear_slot,
        )

    @staticmethod
    def clear_deleted_name_slot(
        host: LifetimeLoweringHost, name: str, target_type: HirRefType
    ) -> None:
        """Clean up a deleted name slot."""

        LifetimeLoweringMixin._clear_deleted_name_slot(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)), name, target_type
        )

    @staticmethod
    def lower_placement_new_object_expr(
        host: LifetimeLoweringHost, expr: HirNewExpr
    ) -> ExpressionLoweringResult:
        """Lower placement object construction。"""

        return LifetimeLoweringMixin._lower_placement_new_object_expr(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)), expr
        )

    @staticmethod
    def lower_new_object_expr(
        host: LifetimeLoweringHost, expr: HirNewExpr
    ) -> ExpressionLoweringResult:
        """Lower object construction。"""

        return LifetimeLoweringMixin._lower_new_object_expr(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)), expr
        )

    @staticmethod
    def emit_zero_cost_array_default_ctors(
        host: LifetimeLoweringHost,
        array_var: MirVar,
        meta: NewArrayMetadata,
        *,
        owns_storage: bool,
    ) -> None:
        """Emit zero-cost array default constructors."""

        LifetimeLoweringMixin._emit_zero_cost_array_default_ctors(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)),
            array_var,
            meta,
            owns_storage=owns_storage,
        )

    @staticmethod
    def build_zero_cost_array_ctor_cleanup_landing(
        host: LifetimeLoweringHost,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        *,
        constructed_count: int,
        owns_storage: bool,
    ) -> MirBasicBlock:
        """Build array constructor cleanup landing."""

        return LifetimeLoweringMixin._build_zero_cost_array_ctor_cleanup_landing(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)),
            array_var,
            array_type,
            elem_class_name,
            constructed_count=constructed_count,
            owns_storage=owns_storage,
        )

    @staticmethod
    def append_array_ctor_cleanup(
        host: LifetimeLoweringHost,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        callable_storage_abi: CallableStorageAbi | None,
        constructed_count: int,
        owns_storage: bool,
    ) -> None:
        """Emit array constructor cleanup into the cleanup block."""

        LifetimeLoweringMixin._append_array_ctor_cleanup(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)),
            array_var,
            array_type,
            elem_class_name,
            callable_storage_abi,
            constructed_count,
            owns_storage,
        )

    @staticmethod
    def append_array_ctor_cleanup_rethrow(
        host: LifetimeLoweringHost,
        cleanup_block: MirBasicBlock,
        landing_pad: MirLandingPad,
        original_unwind_label: str,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        callable_storage_abi: CallableStorageAbi | None,
        constructed_count: int,
        owns_storage: bool,
    ) -> None:
        """Rethrow array constructor exception along the original unwind edge."""

        LifetimeLoweringMixin._append_array_ctor_cleanup_rethrow(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # kernel facade calls internal implementation
            cast(LifetimeLoweringMixin, cast(object, host)),
            cleanup_block,
            landing_pad,
            original_unwind_label,
            array_var,
            array_type,
            elem_class_name,
            callable_storage_abi,
            constructed_count,
            owns_storage,
        )


@dataclass(slots=True)
class LifetimeLoweringOrchestrator:
    """Explicit dispatch collaborator owning lifetime syntax unit entry points."""

    host: FunctionLoweringHost

    def lower_del(self, stmt: HirDel) -> None:
        """Lower ``del`` statements while keeping the legacy lifetime implementation as a compatibility kernel."""

        LifetimeLoweringMixin._lower_del(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # narrow host contract for legacy lifetime mixin
            cast(LifetimeLoweringHost, cast(object, self.host)), stmt
        )

    def lower_new_expr(self, expr: HirNewExpr) -> ExpressionLoweringResult:
        """Lower ``new`` expressions while keeping the legacy lifetime implementation as a compatibility kernel."""

        return LifetimeLoweringMixin._lower_new_expr(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType, reportPrivateUsage]  # narrow host contract for legacy lifetime mixin
            cast(LifetimeLoweringHost, cast(object, self.host)), expr
        )
