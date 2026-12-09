"""分派 zero-cost EH terminator 并生成 invoke/throw/rethrow 控制流。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_contracts import optional_container_cleanup_metadata
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.dict_container_contracts import (
    DictContainerMetadata,
    mir_variable_operand,
    projected_dict_container_metadata,
    required_key_type,
)
from cyc.codegen.dict_container_host import DictContainerHost
from cyc.codegen.eh_codegen_contracts import (
    EHIRValueLike,
    constant_callee_name,
    ir_value_type,
    mir_var_type,
)
from cyc.codegen.eh_codegen_host import EHCodegenHost
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.object_codegen_host import ObjectLifecycleCodegenHost
from cyc.codegen.set_container_contracts import (
    SetContainerMetadata,
    projected_set_container_metadata,
)
from cyc.codegen.set_container_host import SetContainerHost
from cyc.eh_abi import EH_RETHROW_SYMBOL, EH_THROW_SYMBOL
from cyc.hir.nodes import HirFuncType, HirType
from cyc.mir.eh import (
    MirAggregateFreeInvokeTerminator,
    MirCatchDispatchTerminator,
    MirContainerFreeInvokeTerminator,
    MirHashQueryInvokeTerminator,
    MirHeapDeleteInvokeTerminator,
    MirInvokeTerminator,
    MirListSliceInvokeTerminator,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
)
from cyc.mir.ir import MirFunction, MirOperand, MirVar, Opcode

__all__: list[str] = ["EHTerminatorDispatchMixin"]


class EHTerminatorDispatchMixin:
    """生成 EH terminator 的 normal/unwind edges 与 catch dispatch。"""

    def _translate_eh_terminator(self: EHCodegenHost, terminator: object) -> bool:
        if isinstance(terminator, MirHashQueryInvokeTerminator):
            self._emit_hash_query_invoke(terminator)
            return True
        if isinstance(terminator, MirHeapDeleteInvokeTerminator):
            host = cast(ObjectLifecycleCodegenHost, cast(object, self))
            host._emit_heap_delete_invoke(terminator)
            return True
        if isinstance(terminator, MirAggregateFreeInvokeTerminator):
            host = cast(ContainerCleanupHost, cast(object, self))
            wrapper = host._aggregate_dtor_from_payload(terminator.payload)
            arg = host._aggregate_cleanup_address(
                MirOperand(kind="var", value=terminator.slot)
            )
            _ = self._invoke(
                wrapper,
                [arg],
                self._block_cache[terminator.normal_label],
                self._block_cache[terminator.unwind_label],
            )
            return True
        if isinstance(terminator, MirListSliceInvokeTerminator):
            host = cast(ListContainerHost, cast(object, self))
            host._emit_list_slice_invoke(terminator)
            return True
        if isinstance(terminator, MirContainerFreeInvokeTerminator):
            host = cast(ContainerCleanupHost, cast(object, self))
            metadata = optional_container_cleanup_metadata(
                terminator.payload.as_metadata()
            )
            wrapper = host._container_free_slot_wrapper(metadata)
            slot = host._get_operand(MirOperand(kind="var", value=terminator.slot))
            arg = self._coerce_value_to_type(slot, self._ptr_to(self._int8))
            _ = self._invoke(
                wrapper,
                [arg],
                self._block_cache[terminator.normal_label],
                self._block_cache[terminator.unwind_label],
            )
            return True
        if isinstance(terminator, MirCatchDispatchTerminator):
            self._emit_catch_dispatch(terminator)
            return True
        if isinstance(terminator, MirThrowTerminator):
            self._emit_throw_invoke(terminator)
            return True
        if isinstance(terminator, MirRethrowTerminator):
            self._emit_rethrow_invoke(terminator)
            return True
        if not isinstance(terminator, MirInvokeTerminator):
            return False
        self._emit_invoke_terminator(terminator)
        return True

    def _emit_hash_query_invoke(
        self: EHCodegenHost, terminator: MirHashQueryInvokeTerminator
    ) -> None:
        instruction = terminator.instruction
        destination = instruction.dest
        if destination is None or instruction.lhs is None or instruction.rhs is None:
            raise TypeError("hash query requires a destination, container and metadata")
        raw_metadata = instruction.rhs.value
        if not isinstance(raw_metadata, dict):
            raise TypeError("hash query requires container metadata")
        container = self._get_operand(instruction.lhs)
        dict_host = cast(DictContainerHost, cast(object, self))
        set_host = cast(SetContainerHost, cast(object, self))
        dict_metadata: DictContainerMetadata | None = None
        if instruction.opcode in (Opcode.DICT_GET_ADDR, Opcode.DICT_CONTAINS):
            dict_metadata = projected_dict_container_metadata(
                cast(DictContainerMetadata, cast(object, raw_metadata))
            )
            key = dict_host._get_operand(
                mir_variable_operand(dict_metadata.get("key"), "key")
            )
            key_pointer = dict_host._emit_temp_ptr(
                key,
                dict_host._llvm_type(required_key_type(dict_metadata)),
                "hash_query_key",
            )
            function_name = (
                "cy_dict_get_ref"
                if instruction.opcode == Opcode.DICT_GET_ADDR
                else "cy_dict_contains"
            )
        elif instruction.opcode == Opcode.SET_CONTAINS:
            set_metadata = projected_set_container_metadata(
                cast(SetContainerMetadata, cast(object, raw_metadata))
            )
            key = set_host._get_operand(
                mir_variable_operand(set_metadata.get("value"), "value")
            )
            key_pointer = set_host._emit_temp_ptr(
                key,
                set_host._llvm_set_elem_type_from_meta(set_metadata),
                "hash_query_value",
            )
            function_name = "cy_set_contains"
        else:
            raise TypeError("unsupported hash query invoke opcode")

        normal = dict_host._append_basic_block(
            self._current_function(), "hash_query_result"
        )
        result = self._invoke(
            self._get_global(function_name),
            [container, key_pointer],
            normal,
            self._block_cache[terminator.unwind_label],
            name="hash_query_raw",
        )
        dict_host._position_at_end(normal)
        if instruction.opcode == Opcode.DICT_GET_ADDR:
            if dict_metadata is None:
                raise TypeError("dictionary lookup requires dictionary metadata")
            dict_host._bind_dict_value_metadata_from_meta(destination, dict_metadata)
            result = dict_host._bitcast(
                result,
                dict_host._ptr_to(
                    dict_host._llvm_dict_value_type_from_meta(dict_metadata)
                ),
                name=destination.name.strip("%"),
            )
        else:
            result = dict_host._bool_from_i64(result, destination.name)
        _ = self._bind_mir_var(destination, result)
        _ = dict_host._branch(self._block_cache[terminator.normal_label])

    def _emit_invoke_terminator(
        self: EHCodegenHost, terminator: MirInvokeTerminator
    ) -> None:
        callee, function_type, leading_arguments = self._resolve_invoke_callee(
            terminator
        )
        callable_type = self._invoke_callable_type(terminator)
        callee_mir_function = self._invoke_mir_function(terminator)
        arguments = list(leading_arguments)
        function_argument_types = self._function_type_arg_types(function_type)
        for argument in cast(tuple[object, ...], terminator.args):
            target_index = len(arguments)
            target_type = (
                function_argument_types[target_index]
                if target_index < len(function_argument_types)
                else None
            )
            arguments.append(self._get_invoke_arg(argument, target_type=target_type))

        coerced_arguments: list[EHIRValueLike] = []
        for index, argument in enumerate(arguments):
            target_hir_type = self._invoke_argument_hir_type(
                index,
                leading_count=len(leading_arguments),
                callable_type=callable_type,
                callee_mir_function=callee_mir_function,
            )
            coerced_arguments.append(
                self._coerce_value_to_type(
                    argument,
                    function_argument_types[index],
                    target_unsigned=self._is_unsigned_type(target_hir_type),
                )
            )

        normal_block = self._block_cache[terminator.normal_label]
        unwind_block = self._block_cache[terminator.unwind_label]
        result = self._invoke(
            callee,
            coerced_arguments,
            normal_block,
            unwind_block,
            name=(
                terminator.dest.name.strip("%") if terminator.dest is not None else ""
            ),
        )
        if terminator.dest is not None:
            _ = self._bind_mir_var(terminator.dest, result)
            self._mark_unsigned(result, mir_var_type(terminator.dest))

    def _invoke_callable_type(
        self: EHCodegenHost,
        terminator: MirInvokeTerminator,
    ) -> HirFuncType | None:
        if terminator.callee.kind != "var":
            return None
        value = terminator.callee.value
        if not isinstance(value, MirVar):
            return None
        value_type = mir_var_type(value)
        return value_type if isinstance(value_type, HirFuncType) else None

    def _invoke_mir_function(
        self: EHCodegenHost,
        terminator: MirInvokeTerminator,
    ) -> MirFunction | None:
        if terminator.callee.kind != "const":
            return None
        name = constant_callee_name(terminator.callee)
        return self._mir_function_cache.get(name)

    def _invoke_argument_hir_type(
        self: EHCodegenHost,
        index: int,
        *,
        leading_count: int,
        callable_type: HirFuncType | None,
        callee_mir_function: MirFunction | None,
    ) -> HirType | None:
        callable_index = index - leading_count
        if callable_type is not None and 0 <= callable_index < len(
            callable_type.params
        ):
            return callable_type.params[callable_index]
        if callee_mir_function is not None and index < len(callee_mir_function.params):
            return mir_var_type(callee_mir_function.params[index])
        return None

    def _emit_throw_invoke(self: EHCodegenHost, terminator: MirThrowTerminator) -> None:
        throw = self._get_global(EH_THROW_SYMBOL)
        exception_object: EHIRValueLike | None = None
        if terminator.exception_object is not None:
            exception_object = self._lookup_mir_var(terminator.exception_object)
        exception_object = self._erased_exception_pointer(exception_object)
        if terminator.unwind_label is None:
            _ = self._call(throw, [exception_object])
            _ = self._unreachable()
            return
        normal_block = (
            self._block_cache[terminator.normal_label]
            if terminator.normal_label is not None
            else self._append_basic_block(
                self._current_function(),
                "throw_unreachable",
            )
        )
        unwind_block = self._block_cache[terminator.unwind_label]
        _ = self._invoke(throw, [exception_object], normal_block, unwind_block)
        # Builder 的生命周期由顶层 codegen 在 invoke normal edge 上接管。
        builder = self._ir_builder_at(normal_block)
        # builder 由调用方安装，生命周期由顶层 codegen 管理。
        self._builder: object = builder  # pyright: ignore[reportUninitializedInstanceVariable]
        if not self._block_is_terminated(normal_block):
            _ = self._unreachable()

    def _emit_rethrow_invoke(
        self: EHCodegenHost, terminator: MirRethrowTerminator
    ) -> None:
        rethrow = self._get_global(EH_RETHROW_SYMBOL)
        caught_exception = self._erased_exception_pointer(
            self._lookup_mir_var(terminator.caught_exception)
        )
        if terminator.unwind_label is None:
            _ = self._call(rethrow, [caught_exception])
            _ = self._unreachable()
            return
        normal_block = (
            self._block_cache[terminator.normal_label]
            if terminator.normal_label is not None
            else self._append_basic_block(
                self._current_function(),
                "rethrow_unreachable",
            )
        )
        unwind_block = self._block_cache[terminator.unwind_label]
        _ = self._invoke(rethrow, [caught_exception], normal_block, unwind_block)
        self._builder = self._ir_builder_at(normal_block)
        if not self._block_is_terminated(normal_block):
            _ = self._unreachable()

    def _erased_exception_pointer(
        self: EHCodegenHost,
        exception_object: EHIRValueLike | None,
    ) -> EHIRValueLike:
        erased_pointer_type = self._ptr_to(self._int8)
        if exception_object is None:
            return self._null(erased_pointer_type)
        if ir_value_type(exception_object) != erased_pointer_type:
            return self._coerce_value_to_type(
                exception_object,
                erased_pointer_type,
            )
        return exception_object

    def _emit_catch_dispatch(
        self: EHCodegenHost,
        terminator: MirCatchDispatchTerminator,
    ) -> None:
        type_id = self._lookup_mir_var(terminator.type_id)
        if ir_value_type(type_id) != self._int64:
            type_id = self._coerce_value_to_type(type_id, self._int64)
        default_block = self._block_cache[terminator.default_label]
        switch = self._switch(type_id, default_block)
        seen: set[int] = set()
        for case_type_id, target_label in terminator.exact_type_cases():
            if case_type_id in seen:
                continue
            seen.add(case_type_id)
            switch.add_case(
                self._const_i64(case_type_id),
                self._block_cache[target_label],
            )

    def _translate_eh_resume(
        self: EHCodegenHost, terminator: MirResumeTerminator
    ) -> bool:
        landing_value = self._lookup_mir_var(terminator.landing_pad)
        _ = self._resume(landing_value)
        return True

    def _emit_throw(
        self: EHCodegenHost, exception_object: EHIRValueLike | None = None
    ) -> None:
        throw = self._get_global(EH_THROW_SYMBOL)
        erased_exception = self._erased_exception_pointer(exception_object)
        _ = self._call(throw, [erased_exception])
        _ = self._unreachable()
