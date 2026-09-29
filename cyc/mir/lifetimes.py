"""MIR lowering helpers for explicit object/array lifetime operations."""

from __future__ import annotations

from typing import TypedDict

from cyc.hir.nodes import (
    HirArrayType,
    HirDel,
    HirFunction,
    HirLiteral,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUrefType,
    PrimitiveKind,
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
    MirLandingPad,
    MirResumeTerminator,
    MirThrowTerminator,
)
from cyc.mir.exception_abi import exception_object_values
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["LifetimeLoweringMixin"]


class _NewArrayMetadata(TypedDict):
    array_type: HirArrayType
    callable_storage_abi: CallableStorageAbi | None
    values: list[MirVar]
    elem_class_name: str | None
    elem_ctor: HirFunction | None
    elem_ctor_args: list[MirVar]


class LifetimeLoweringMixin:
    """Lower ``new`` and ``del`` into lifetime-specific MIR opcodes."""

    def _lower_del(self, stmt: HirDel) -> None:
        target_var, _ = self._lower_expr(stmt.target)
        target_type = self._canonical_type(stmt.target.resolved_type)
        if not isinstance(target_type, HirRefType):
            raise TypeError("del target must be ref[T]")

        self._emit_delete(target_var, self._canonical_type(target_type.inner))
        if isinstance(stmt.target, HirNameRef):
            self._clear_deleted_name_slot(stmt.target.name, target_type)

    def _emit_delete(self, target_var: MirVar, inner_type: HirType | None) -> None:
        if isinstance(inner_type, HirArrayType):
            elem_class_name = self._class_name_from_type(inner_type.inner)
            callable_storage_abi = (
                target_var.ref_inner_callable_storage_abi
                or self._callable_storage_abi_for_clean_signature(inner_type)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.DELETE_ARRAY,
                    lhs=MirOperand(kind="var", value=target_var),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "array_type": inner_type,
                            "callable_storage_abi": callable_storage_abi,
                            "elem_class_name": elem_class_name,
                        },
                    ),
                )
            )
            return

        class_name = self._class_name_from_type(inner_type)
        if class_name is None:
            raise TypeError(
                "del currently supports only ref[class] and ref[array[T, N]]"
            )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DELETE_OBJECT,
                lhs=MirOperand(kind="var", value=target_var),
                rhs=MirOperand(kind="const", value={"class_name": class_name}),
            )
        )

    def _clear_deleted_name_slot(self, name: str, target_type: HirRefType) -> None:
        target_slot = self._var_map.get(name)
        if target_slot is None:
            return
        null_ref = self._current_func.new_var("null_ref")
        null_ref.type = target_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=null_ref,
                lhs=MirOperand(kind="const", value=0, type=target_type),
                rhs=MirOperand(kind="const", value=0, type=target_type),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=null_ref),
                rhs=MirOperand(kind="var", value=target_slot),
            )
        )

    def _lower_new_expr(self, expr: HirNewExpr) -> ExpressionLoweringResult:
        target_type = self._canonical_type(expr.target_type)
        if isinstance(target_type, HirArrayType):
            if expr.placement is not None:
                return self._lower_placement_new_array_expr(expr, target_type)
            return self._lower_new_array_expr(expr, target_type)
        if expr.placement is not None:
            return self._lower_placement_new_object_expr(expr)
        return self._lower_new_object_expr(expr)

    def _lower_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> ExpressionLoweringResult:
        meta = self._new_array_meta(expr, target_type, owns_storage=True)
        var = self._current_func.new_var("newarray")
        var.type = expr.resolved_type
        var.callable_storage_abi = meta.get("callable_storage_abi")
        self._mark_ref_inner_clean_callable_storage_abi(var, expr.resolved_type)
        if self._array_default_ctors_use_zero_cost(meta):
            allocation_meta = dict(meta)
            allocation_meta["elem_ctor"] = None
            allocation_meta["elem_ctor_args"] = []
            allocation_meta["skip_elem_ctor"] = True
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.NEW_ARRAY,
                    dest=var,
                    rhs=MirOperand(kind="const", value=allocation_meta),
                )
            )
            self._emit_zero_cost_array_default_ctors(var, meta, owns_storage=True)
            return var, expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.NEW_ARRAY,
                dest=var,
                rhs=MirOperand(kind="const", value=meta),
            )
        )
        return var, expr.resolved_type

    def _lower_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> ExpressionLoweringResult:
        placement = expr.placement
        if placement is None:
            raise TypeError("placement array construction requires a target")
        placement_type = self._canonical_type(placement.resolved_type)
        if isinstance(placement_type, HirRefType):
            place_var, _ = self._lower_expr(placement)
        else:
            place_var = self._lower_lvalue_addr(placement)
        meta = self._new_array_meta(expr, target_type, owns_storage=False)
        if self._array_default_ctors_use_zero_cost(meta):
            allocation_meta = dict(meta)
            allocation_meta["elem_ctor"] = None
            allocation_meta["elem_ctor_args"] = []
            allocation_meta["skip_elem_ctor"] = True
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.PLACEMENT_ARRAY,
                    lhs=MirOperand(kind="var", value=place_var),
                    rhs=MirOperand(kind="const", value=allocation_meta),
                )
            )
            self._emit_zero_cost_array_default_ctors(
                place_var, meta, owns_storage=False
            )
            if isinstance(placement_type, HirRefType):
                place_var.callable_storage_abi = meta.get("callable_storage_abi")
                self._mark_ref_inner_clean_callable_storage_abi(
                    place_var, expr.resolved_type
                )
                return place_var, expr.resolved_type
            result = self._current_func.new_var("placement_array")
            result.type = expr.resolved_type
            result.callable_storage_abi = meta.get("callable_storage_abi")
            self._mark_ref_inner_clean_callable_storage_abi(result, expr.resolved_type)
            self._current_block.instructions.append(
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
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.PLACEMENT_ARRAY,
                lhs=MirOperand(kind="var", value=place_var),
                rhs=MirOperand(kind="const", value=meta),
            )
        )
        if isinstance(placement_type, HirRefType):
            place_var.callable_storage_abi = meta.get("callable_storage_abi")
            self._mark_ref_inner_clean_callable_storage_abi(
                place_var, expr.resolved_type
            )
            return place_var, expr.resolved_type
        result = self._current_func.new_var("placement_array")
        result.type = expr.resolved_type
        result.callable_storage_abi = meta.get("callable_storage_abi")
        self._mark_ref_inner_clean_callable_storage_abi(result, expr.resolved_type)
        self._current_block.instructions.append(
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
        self, expr: HirNewExpr, target_type: HirArrayType, *, owns_storage: bool
    ) -> _NewArrayMetadata:
        values: list[MirVar] = []
        if expr.args:
            initializer = expr.args[0]
            allow_clean_elem = self._type_can_use_clean_callable_storage_context(
                target_type.inner
            )
            for element in initializer.elements:
                element_var, _ = self._lower_expr_with_callable_abi_context(
                    element,
                    expected_type=target_type.inner,
                    allow_clean_callable=allow_clean_elem,
                )
                values.append(element_var)
        elem_class_name = self._class_name_from_type(target_type.inner)
        resolved_constructor = expr.resolved_element_constructor
        if resolved_constructor is not None and not isinstance(
            resolved_constructor,
            HirFunction,
        ):
            raise TypeError("array element constructor must resolve to a function")
        ctor = resolved_constructor
        ctor_args: list[MirVar] = []
        if ctor is not None and not expr.args:
            for arg in self._complete_call_args(ctor, [], {}, skip_self=True):
                arg_var, _ = self._lower_expr(arg)
                ctor_args.append(arg_var)
        return {
            "array_type": target_type,
            "callable_storage_abi": self._callable_storage_abi_for_clean_signature(
                target_type
            ),
            "values": values,
            "elem_class_name": elem_class_name,
            "elem_ctor": ctor,
            "elem_ctor_args": ctor_args,
        }

    def _array_default_ctors_use_zero_cost(self, meta: _NewArrayMetadata) -> bool:
        ctor = meta.get("elem_ctor")
        return (
            ctor is not None
            and not meta.get("values")
            and self._uses_zero_cost_exceptions()
        )

    def _array_static_size_value(self, array_type: HirArrayType) -> int:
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
        self,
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
        self._apply_array_element_callable_storage_metadata(
            elem_addr,
            array_type.inner,
            array_var,
            array_callable_storage_abi,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=array_var),
                rhs=MirOperand(kind="const", value=index),
            )
        )
        return elem_addr

    def _emit_zero_cost_array_default_ctors(
        self, array_var: MirVar, meta: _NewArrayMetadata, *, owns_storage: bool
    ) -> None:
        ctor = meta.get("elem_ctor")
        class_name = meta.get("elem_class_name")
        array_type = meta.get("array_type")
        if (
            ctor is None
            or class_name is None
            or not isinstance(array_type, HirArrayType)
        ):
            return
        count = self._array_static_size_value(array_type)
        for index in range(count):
            elem_addr = self._emit_array_element_addr(
                array_var,
                array_type,
                index,
                meta.get("callable_storage_abi"),
            )
            cleanup_landing = self._build_zero_cost_array_ctor_cleanup_landing(
                array_var,
                array_type,
                class_name,
                constructed_count=index,
                owns_storage=owns_storage,
            )
            self._emit_constructor_call(
                class_name=class_name,
                self_var=elem_addr,
                ctor=ctor,
                args=meta.get("elem_ctor_args", []),
                unwind_label=cleanup_landing.label
                if cleanup_landing is not None
                else None,
            )

    def _build_zero_cost_array_ctor_cleanup_landing(
        self,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        *,
        constructed_count: int,
        owns_storage: bool,
    ) -> MirBasicBlock:
        original_unwind_label = self._active_zero_cost_unwind_label()
        callable_storage_abi = (
            array_var.callable_storage_abi
            or array_var.ref_inner_callable_storage_abi
            or self._callable_storage_abi_for_clean_signature(array_type)
        )
        cleanup_block = self._current_func.new_block("array_ctor_cleanup_landing")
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
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        previous_block = self._current_block
        self._current_block = cleanup_block
        if original_unwind_label is None:
            self._append_array_ctor_cleanup(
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
            self._current_block = previous_block
            return cleanup_block

        self._append_array_ctor_cleanup_rethrow(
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
        self._current_block = previous_block
        return cleanup_block

    def _append_array_ctor_cleanup(
        self,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        callable_storage_abi: CallableStorageAbi | None,
        constructed_count: int,
        owns_storage: bool,
    ) -> None:
        """向当前 cleanup block 写入 array constructor cleanup opcode。"""

        self._current_block.instructions.append(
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
    ) -> None:
        """提取外层异常 payload 并沿原 unwind edge 重新抛出。"""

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
        self._current_func.locals.extend(
            [caught_exception, type_id, message_ptr, message_len, payload]
        )
        cleanup_block.instructions.extend(
            [
                MirBeginCatchInstr(
                    landing_pad=landing_pad.result, dest=caught_exception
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
        self._append_array_ctor_cleanup(
            array_var,
            array_type,
            elem_class_name,
            callable_storage_abi,
            constructed_count,
            owns_storage,
        )
        message = self._current_func.new_var(f"{cleanup_block.label}_message")
        message.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        cleanup_block.instructions.append(
            MirBuildStrValueInstr(
                ptr=message_ptr,
                length=message_len,
                dest=message,
            )
        )
        thrown_object = self._build_zero_cost_exception_object_from_values(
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
        self, expr: HirNewExpr
    ) -> ExpressionLoweringResult:
        class_name = self._class_name_from_type(expr.target_type)
        if class_name is None:
            raise TypeError(
                "placement new currently supports only class types or array[T, N]"
            )

        placement = expr.placement
        if placement is None:
            raise TypeError("placement object construction requires a target")
        placement_type = self._canonical_type(placement.resolved_type)
        if isinstance(placement_type, HirRefType):
            place_var, _ = self._lower_expr(placement)
        else:
            place_var = self._lower_lvalue_addr(placement)
        ctor = expr.resolved_ctor
        if ctor is not None and not isinstance(ctor, HirFunction):
            raise TypeError("object constructor must resolve to a function")
        lowered_args = self._lower_constructor_arg_exprs(ctor, expr)

        self._emit_constructor_call(
            class_name=class_name,
            self_var=place_var,
            ctor=ctor,
            args=lowered_args,
        )
        if isinstance(placement_type, HirRefType):
            return place_var, expr.resolved_type
        result = self._current_func.new_var("placement_obj")
        result.type = expr.resolved_type
        self._current_block.instructions.append(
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

    def _lower_new_object_expr(self, expr: HirNewExpr) -> ExpressionLoweringResult:
        class_name = self._class_name_from_type(expr.target_type)
        if class_name is None:
            raise TypeError("new currently supports only class types or array[T, N]")

        ctor = expr.resolved_ctor
        if ctor is not None and not isinstance(ctor, HirFunction):
            raise TypeError("object constructor must resolve to a function")
        lowered_args = self._lower_constructor_arg_exprs(ctor, expr)

        var = self._current_func.new_var("newobj")
        var.type = expr.resolved_type
        if ctor is not None and self._uses_zero_cost_exceptions():
            self._current_block.instructions.append(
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
            cleanup_landing = self._build_zero_cost_payload_ctor_cleanup_landing(
                var, class_name
            )
            self._emit_constructor_call(
                class_name=class_name,
                self_var=var,
                ctor=ctor,
                args=lowered_args,
                unwind_label=cleanup_landing.label
                if cleanup_landing is not None
                else None,
            )
            return var, expr.resolved_type

        self._current_block.instructions.append(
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
