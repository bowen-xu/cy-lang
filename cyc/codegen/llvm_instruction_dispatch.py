"""MIR instruction dispatch for the LLVM codegen composition root."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.eh_codegen_contracts import EHIRValueLike
from cyc.codegen.eh_codegen_host import EHCodegenHost
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.memory_host import MemoryCodegenMixinBase
from cyc.codegen.numeric_codegen_host import NumericCodegenHost
from cyc.codegen.object_codegen_host import ObjectLifecycleCodegenHost
from cyc.codegen.ptr_primitives_codegen import (
    PtrPrimitivesCodegenHost,
    emit_ptr_primitive_instr,
)
from cyc.codegen.value_codegen_host import ValueCodegenHost
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.hir.nodes import HirType
from cyc.mir.ir import MirInstr, Opcode

__all__: list[str] = [
    "LLVMInstructionDispatchHost",
    "LLVMInstructionDispatchOrchestrator",
]


class LLVMInstructionDispatchHost(Protocol):
    """Declare the composition-root capabilities consumed directly by instruction dispatch."""

    def _emit_container_instr(self, instr: MirInstr) -> bool: ...
    def _get_global(self, name: str) -> object: ...
    def _call(self, function: object, args: object) -> object: ...
    def _unreachable(self) -> object: ...
    def _get_operand(self, operand: object) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: None,
    ) -> object: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> object: ...


class _VrefInstructionHost(Protocol):
    """Declare a single narrow boundary for the vref instruction emitter."""

    def _emit_vref_instr(self, instr: MirInstr) -> bool: ...


def _try_emit_vref_instr(
    host: LLVMInstructionDispatchHost,
    instr: MirInstr,
) -> bool:
    """Attempt to consume an instruction via the narrow vref host contract."""

    vref_host = cast(_VrefInstructionHost, cast(object, host))
    # vref dispatch goes through an explicit host contract.
    return vref_host._emit_vref_instr(  # pyright: ignore[reportPrivateUsage]
        instr
    )


@dataclass(slots=True)
class LLVMInstructionDispatchOrchestrator:
    """Own the dispatch of MIR instructions to codegen feature hosts."""

    host: LLVMInstructionDispatchHost

    def translate_instr(self, instr: MirInstr) -> None:
        """Delegate to the corresponding feature host by MIR opcode."""

        LLVMInstructionDispatchOrchestrator._translate_with_host(self.host, instr)

    @staticmethod
    def _translate_with_host(
        host: LLVMInstructionDispatchHost,
        instr: MirInstr,
    ) -> None:
        """Perform stateless instruction dispatch on an explicit host parameter."""

        if (
            cast(MemoryCodegenMixinBase, cast(object, host))._emit_memory_instr(instr)
            or emit_ptr_primitive_instr(
                cast(PtrPrimitivesCodegenHost, cast(object, host)),
                instr,
            )
            or cast(NumericCodegenHost, cast(object, host))._emit_numeric_instr(instr)
        ):
            pass

        elif instr.opcode == Opcode.NEW_OBJECT:
            cast(ObjectLifecycleCodegenHost, cast(object, host))._emit_new_object(instr)

        elif instr.opcode == Opcode.NEW_ARRAY:
            cast(ObjectLifecycleCodegenHost, cast(object, host))._emit_new_array(instr)

        elif instr.opcode == Opcode.PLACEMENT_ARRAY:
            cast(ObjectLifecycleCodegenHost, cast(object, host))._emit_placement_array(instr)

        elif instr.opcode == Opcode.ARRAY_CTOR_CLEANUP:
            cast(ObjectLifecycleCodegenHost, cast(object, host))._emit_array_ctor_cleanup(instr)

        elif instr.opcode == Opcode.ARRAY_COPY:
            cast(ListContainerHost, cast(object, host))._emit_array_copy(instr)

        elif instr.opcode == Opcode.CLASS_COPY:
            cast(ContainerCleanupHost, cast(object, host))._emit_class_copy(instr)

        elif instr.opcode == Opcode.CLEANUP_STACK_INIT:
            cast(ContainerCleanupHost, cast(object, host))._emit_cleanup_stack_init(instr)

        elif instr.opcode == Opcode.CLEANUP_STACK_MARK:
            cast(ContainerCleanupHost, cast(object, host))._emit_cleanup_stack_mark(instr)

        elif instr.opcode == Opcode.CLEANUP_STACK_PUSH:
            cast(ContainerCleanupHost, cast(object, host))._emit_cleanup_stack_push(instr)

        elif instr.opcode == Opcode.CLEANUP_STACK_DEACTIVATE:
            cast(ContainerCleanupHost, cast(object, host))._emit_cleanup_stack_deactivate(
                instr
            )

        elif instr.opcode == Opcode.HEAP_ALLOC_TEMP:
            cast(ContainerCleanupHost, cast(object, host))._emit_heap_alloc_temp(instr)

        elif instr.opcode == Opcode.HEAP_DEALLOC_TEMP:
            cast(ContainerCleanupHost, cast(object, host))._emit_heap_dealloc_temp(instr)

        elif instr.opcode == Opcode.DELETE_OBJECT:
            cast(ObjectLifecycleCodegenHost, cast(object, host))._emit_delete_object(instr)

        elif instr.opcode == Opcode.DELETE_ARRAY:
            cast(ObjectLifecycleCodegenHost, cast(object, host))._emit_delete_array(instr)

        # dispatch uses an explicit host contract.
        elif host._emit_container_instr(  # pyright: ignore[reportPrivateUsage]
            instr
        ):
            pass

        elif instr.opcode == Opcode.ITERATOR_COPY:
            cast(ContainerCleanupHost, cast(object, host))._emit_iterator_copy(instr)

        elif instr.opcode == Opcode.ITERATOR_FREE:
            cast(ContainerCleanupHost, cast(object, host))._emit_iterator_free(instr)

        elif instr.opcode == Opcode.DICT_VIEW_FREE:
            cast(ContainerCleanupHost, cast(object, host))._emit_dict_view_free(instr)

        elif instr.opcode == Opcode.VARIANT_NEW:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_new(instr)

        elif instr.opcode == Opcode.VARIANT_TAG:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_tag(instr)

        elif instr.opcode == Opcode.VARIANT_TYPE_ID:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_type_id(instr)

        elif instr.opcode == Opcode.VARIANT_HASATTR:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_hasattr(instr)

        elif instr.opcode == Opcode.VARIANT_UNWRAP:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_unwrap(instr)

        elif instr.opcode == Opcode.VARIANT_MEMBER_ADDR:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_member_addr(instr)

        elif instr.opcode == Opcode.VARIANT_COPY:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_copy(instr)

        elif instr.opcode == Opcode.VARIANT_DESTROY:
            cast(VariantCodegenHost, cast(object, host))._emit_variant_destroy(instr)

        elif instr.opcode == Opcode.TUPLE_COPY:
            cast(VariantCodegenHost, cast(object, host))._emit_tuple_copy(instr)

        elif instr.opcode == Opcode.TUPLE_DESTROY:
            cast(VariantCodegenHost, cast(object, host))._emit_tuple_destroy(instr)

        elif instr.opcode == Opcode.TRAP:
            # dispatch uses an explicit host contract.
            panic = host._get_global(  # pyright: ignore[reportPrivateUsage]
                "cy_panic_null_ref"
            )
            # dispatch uses an explicit host contract.
            _ = host._call(  # pyright: ignore[reportPrivateUsage]
                panic, []
            )
            # dispatch uses an explicit host contract.
            _ = host._unreachable()  # pyright: ignore[reportPrivateUsage]

        elif instr.opcode == Opcode.THROW:
            exception_object = (
                cast(
                    EHIRValueLike,
                    # dispatch uses an explicit host contract.
                    host._get_operand(  # pyright: ignore[reportPrivateUsage]
                        instr.lhs
                    ),
                )
                if instr.lhs is not None
                else None
            )
            cast(EHCodegenHost, cast(object, host))._emit_throw(exception_object)

        elif instr.opcode == Opcode.BITCAST:
            value = cast(ValueCodegenHost, cast(object, host))._get_operand(instr.lhs)
            if instr.rhs is None:
                raise TypeError("BITCAST requires a target type operand")
            target_hir_type = instr.rhs.value
            if target_hir_type is not None and not isinstance(target_hir_type, HirType):
                raise TypeError("BITCAST target type must be HIR type metadata")
            # dispatch uses an explicit host contract.
            llvm_type_fn = (
                host._llvm_type_for_callable_storage_abi  # pyright: ignore[reportPrivateUsage]
            )
            target_type = llvm_type_fn(target_hir_type, None)
            # Use an explicit host contract for dispatch.
            result = host._coerce_value_to_type(  # pyright: ignore[reportPrivateUsage]
                value,
                target_type,
                target_unsigned=cast(
                    FunctionCodegenHost, cast(object, host)
                )._is_unsigned_type(target_hir_type),
            )
            if instr.dest is None:
                raise TypeError("BITCAST requires a destination")
            _ = cast(FunctionCodegenHost, cast(object, host))._bind_mir_var(
                instr.dest, result
            )

        elif instr.opcode == Opcode.STR_LEN:
            cast(CallCodegenHost, cast(object, host))._emit_str_len(instr)

        elif instr.opcode == Opcode.STR_BYTE_AT:
            cast(CallCodegenHost, cast(object, host))._emit_str_byte_at(instr)

        elif instr.opcode == Opcode.STR_BYTE_SLICE:
            cast(CallCodegenHost, cast(object, host))._emit_str_byte_slice(instr)

        elif instr.opcode == Opcode.STR_CODEPOINT_AT:
            cast(CallCodegenHost, cast(object, host))._emit_str_codepoint_at(instr)

        elif instr.opcode == Opcode.STR_CODEPOINT_LEN:
            cast(CallCodegenHost, cast(object, host))._emit_str_codepoint_len(instr)

        elif instr.opcode == Opcode.STR_GRAPHEME_LEN:
            cast(CallCodegenHost, cast(object, host))._emit_str_grapheme_len(instr)

        elif (
            cast(CallCodegenHost, cast(object, host))._emit_call_instr(instr)
            or _try_emit_vref_instr(host, instr)
        ):
            pass

        elif instr.opcode == Opcode.TYPE_OBJECT_TABLE_DISPATCH:
            cast(VrefTableCodegenHost, cast(object, host))._emit_type_object_table_dispatch(instr)

        elif instr.opcode == Opcode.TYPE_OBJECT_STATIC_CALL:
            cast(VrefTableCodegenHost, cast(object, host))._emit_type_object_static_call(instr)

        elif instr.opcode == Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL:
            cast(VrefTableCodegenHost, cast(object, host))._emit_type_object_constructor_call(instr)

        elif instr.opcode == Opcode.TYPE_OBJECT_RESULT_LAYOUT_LOOKUP:
            cast(VrefTableCodegenHost, cast(object, host))._emit_type_object_result_layout_lookup(
                instr
            )

        elif instr.opcode == Opcode.TYPE_OBJECT_OWNED_RESULT_FIELD:
            cast(VrefTableCodegenHost, cast(object, host))._emit_type_object_owned_result_field(
                instr
            )

        elif instr.opcode == Opcode.TYPE_OBJECT_OWNED_RESULT_VREF:
            cast(VrefTableCodegenHost, cast(object, host))._emit_type_object_owned_result_vref(
                instr
            )

        elif instr.opcode == Opcode.TYPE_OBJECT_OWNED_RESULT_DESTROY:
            cast(VrefTableCodegenHost, cast(object, host))._emit_type_object_owned_result_destroy(
                instr
            )

        else:
            raise NotImplementedError(
                f"Unsupported MIR opcode during LLVM codegen: {instr.opcode}"
            )
