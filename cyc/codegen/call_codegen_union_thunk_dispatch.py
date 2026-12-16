"""Emit tag-dispatch LLVM IR for callable union thunks."""

from __future__ import annotations

from typing import override

from cyc.codegen.call_codegen_contracts import (
    ClosureCaptureMetadata,
    HirFunction,
    HirFuncType,
    HirPrimitiveType,
    HirType,
    HirUnionType,
    PrimitiveKind,
    clean_callable_storage_abi_for_type,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.hir.callable_dispatch import CallableUnionDispatch, CallableUnionDispatchCase

__all__: list[str] = ["CallCodegenUnionThunkDispatchMixin"]


class CallCodegenUnionThunkDispatchMixin(  # pyright: ignore[reportImplicitAbstractClass]  # host
    CallCodegenHost,
):
    """Encapsulate LLVM call emission for callable_thunks."""

    @override
    def _emit_callable_union_dispatch_thunk(
        self,
        thunk: ContainerIRFunctionLike,
        dispatch: CallableUnionDispatch[HirFunction, HirType],
        func_type: HirFuncType,
        hir_func: HirFunction | None,
        metadata: ClosureCaptureMetadata,
    ) -> None:
        """Emit a tag decision tree for a callable union dispatch thunk."""

        positions = dispatch["positions"]
        cases = dispatch["cases"]
        tags_by_position = {
            position: self._extract_value(
                self._function_args(thunk)[1 + position],
                0,
                name=f"callable_union_tag_{position}",
            )
            for position in positions
        }
        end_block = self._append_basic_block(thunk, "callable_union_done")
        ret_type = self._function_return_type(thunk)
        result_incomings: list[tuple[ContainerIRValueLike, object]] = []
        current_block = self._current_block()

        for case_index, case in enumerate(cases):
            case_tags = case["tags"]
            if len(case_tags) != len(positions):
                raise TypeError("callable union dispatch case tag arity mismatch")
            call_block = self._append_basic_block(
                thunk, f"callable_union_case_{case_index}"
            )
            next_block = self._append_basic_block(
                thunk, f"callable_union_next_{case_index}"
            )
            self._position_at_end(current_block)
            is_case = None
            for tag_index, (position, expected_tag) in enumerate(
                zip(positions, case_tags)
            ):
                tag_matches = self._icmp_signed(
                    "==",
                    tags_by_position[position],
                    self._const_i64(int(expected_tag)),
                    name=f"callable_union_is_case_{case_index}_{tag_index}",
                )
                is_case = (
                    tag_matches
                    if is_case is None
                    else self._and_(
                        is_case,
                        tag_matches,
                        name=f"callable_union_case_match_{case_index}_{tag_index}",
                    )
                )
            if is_case is None:
                is_case = self._const_i1(1)
            _ = self._cbranch(is_case, call_block, next_block)

            self._position_at_end(call_block)
            result = self._emit_callable_union_case_call(
                thunk,
                case,
                func_type,
                hir_func,
                positions,
                metadata,
            )
            case_end = self._current_block()
            if not self._block_is_terminated(case_end):
                _ = self._branch(end_block)
            if not self._is_void_type(ret_type):
                result_incomings.append(
                    (self._coerce_value_to_type(result, ret_type), case_end)
                )
            current_block = next_block

        self._position_at_end(current_block)
        panic = self._get_global("cy_panic_null_ref")
        _ = self._call(panic, [])
        _ = self._unreachable()

        self._position_at_end(end_block)
        if self._is_void_type(ret_type):
            _ = self._ret_void()
        else:
            result_phi = self._phi(ret_type, name="callable_union_result")
            for value, block in result_incomings:
                result_phi.add_incoming(value, block)
            _ = self._ret(result_phi)

    @override
    def _emit_callable_union_case_call(
        self,
        thunk: ContainerIRFunctionLike,
        case: CallableUnionDispatchCase[HirFunction, HirType],
        func_type: HirFuncType,
        hir_func: HirFunction | None,
        positions: tuple[int, ...],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRValueLike:
        """Emit the specialized function call for a union tag case."""

        target_name = case["function"].name
        real_fn = self._func_cache.get(target_name)
        if not self._is_function_value(real_fn):
            raise NameError(f"Unknown callable union case function: {target_name}")
        args: list[ContainerIRValueLike] = []
        user_arg_count = len(func_type.params)
        type_by_position = dict(zip(positions, case["types"]))
        for idx, arg in enumerate(self._function_args(thunk)[1 : 1 + user_arg_count]):
            param_type = func_type.params[idx]
            if isinstance(param_type, HirUnionType):
                arg = self._extract_callable_union_arg(arg, type_by_position[idx])
            if idx < len(self._function_arg_types(real_fn)):
                arg = self._coerce_callable_union_arg(
                    arg, self._function_arg_types(real_fn)[idx]
                )
            args.append(arg)
        capture_types = self._closure_capture_types(hir_func, metadata)
        if capture_types:
            if hir_func is None:
                raise TypeError("union thunk capture layout requires HirFunction")
            env = self._function_args(thunk)[0]
            env_typed = self._bitcast(
                env,
                self._ptr_to(self._closure_env_type(capture_types)),
                name="callable_union_env_typed",
            )
            zero = self._const_i32(0)
            by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
            for idx, _capture_type in enumerate(capture_types):
                slot = self._gep(
                    env_typed,
                    [zero, self._const_i32(idx + 2)],
                    name=f"callable_union_capture_{idx}_ptr",
                )
                param_idx = len(args)
                captured_decl = (
                    hir_func.captured_vars[idx]
                    if idx < len(hir_func.captured_vars)
                    else None
                )
                target_arg_type = (
                    self._function_arg_types(real_fn)[param_idx]
                    if param_idx < len(self._function_arg_types(real_fn))
                    else None
                )
                captured = self._closure_capture_call_arg(
                    slot,
                    captured_decl,
                    _capture_type,
                    target_arg_type,
                    by_ref_ids,
                    f"callable_union_capture_{idx}",
                )
                if param_idx < len(self._function_arg_types(real_fn)):
                    captured = self._coerce_value_to_type(
                        captured, self._function_arg_types(real_fn)[param_idx]
                    )
                args.append(captured)
        for arg in self._function_args(thunk)[1 + user_arg_count :]:
            param_idx = len(args)
            if param_idx < len(self._function_arg_types(real_fn)):
                arg = self._coerce_value_to_type(
                    arg, self._function_arg_types(real_fn)[param_idx]
                )
            args.append(arg)
        return self._call(real_fn, args)

    @override
    def _coerce_callable_union_arg(
        self,
        arg: ContainerIRValueLike,
        target_type: object,
    ) -> ContainerIRValueLike:
        """Adapt between a class value address and a plain value at a union case boundary."""

        target_pointee = optional_ir_pointer_pointee(target_type)
        arg_type = ir_value_type(arg)
        if (
            target_pointee is not None
            and optional_ir_pointer_pointee(arg_type) is None
            and self._llvm_types_equivalent(arg_type, target_pointee)
        ):
            slot = self._alloca(arg_type, name="callable_union_class_arg")
            _ = self._store(arg, slot)
            return slot
        return self._coerce_value_to_type(arg, target_type)

    @override
    def _extract_callable_union_arg(
        self,
        variant_value: ContainerIRValueLike,
        member_type: HirType,
    ) -> ContainerIRValueLike:
        """Extract concrete arguments required by a union case from a variant payload."""

        if (
            isinstance(member_type, HirPrimitiveType)
            and member_type.kind == PrimitiveKind.NONETYPE
        ):
            return self._zero_llvm_constant(self._llvm_param_type(member_type))
        llvm_member_type = self._llvm_type_for_callable_storage_abi(
            member_type,
            clean_callable_storage_abi_for_type(
                member_type,
                classes=self._hir_class_map,
            ),
        )
        data = self._extract_value(variant_value, 1, name="callable_union_data")
        data_slot = self._alloca(
            ir_value_type(data),
            name="callable_union_data_slot",
        )
        _ = self._store(data, data_slot)
        typed_ptr = self._bitcast(
            data_slot, self._ptr_to(llvm_member_type), name="callable_union_arg_ptr"
        )
        return self._load(typed_ptr, name="callable_union_arg")
