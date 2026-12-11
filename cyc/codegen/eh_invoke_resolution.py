"""Resolve zero-cost EH invoke callee, function type, and argument ownership."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.eh_codegen_contracts import (
    EHIRValueLike,
    constant_callee_name,
    ir_pointer_pointee,
    ir_value_type,
    mir_var_type,
)
from cyc.codegen.eh_codegen_host import EHCodegenHost
from cyc.codegen.owned_result_destroy_wrapper import owned_result_destroy_wrapper
from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.eh import MirInvokeTerminator
from cyc.mir.ir import MirOperand, MirVar
from cyc.vref_abi import TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL

__all__: list[str] = ["EHInvokeResolutionMixin"]


class EHInvokeResolutionMixin:
    """Resolve direct, function-pointer, and clean-callable invoke ABIs."""

    def _function_value_type(self: EHCodegenHost, callee: EHIRValueLike) -> object:
        return self._fn_type(
            self._function_return_type(callee),
            self._function_arg_types(callee),
        )

    def _resolve_invoke_callee(
        self: EHCodegenHost,
        terminator: MirInvokeTerminator,
    ) -> tuple[EHIRValueLike, object, list[EHIRValueLike]]:
        if terminator.callee.kind == "var":
            callee = self._get_operand(terminator.callee)
            mir_value = terminator.callee.value
            if isinstance(mir_value, MirVar):
                callable_type = mir_var_type(mir_value)
                if isinstance(callable_type, HirFuncType):
                    code = self._extract_value(
                        callee,
                        0,
                        name="invoke_callable_code",
                    )
                    environment = self._extract_value(
                        callee,
                        1,
                        name="invoke_callable_env",
                    )
                    code, function_type = self._attach_clean_callable_function_type(
                        code,
                        callable_type,
                        name="invoke_callable_code_typed",
                    )
                    return code, function_type, [environment]
            if self._is_function_value(callee):
                return callee, self._function_value_type(callee), []
            pointee = ir_pointer_pointee(ir_value_type(callee))
            if not self._is_function_type(pointee):
                raise TypeError(
                    f"Invoke callee must resolve to a function or function pointer, got {callee!r}"
                )
            return callee, pointee, []
        if terminator.callee.kind == "const":
            callee_name = constant_callee_name(terminator.callee)
            if callee_name == TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL:
                host = cast(ContainerCleanupHost, cast(object, self))
                vref_host = cast(VrefTableCodegenHost, cast(object, self))
                wrapped = owned_result_destroy_wrapper(
                    host, vref_host._type_object_owned_result_type
                )
                return wrapped, self._function_value_type(wrapped), []
            callee = self._func_cache.get(callee_name)
            if callee is None:
                callee = self._find_global(callee_name)
            if not self._is_function_value(callee):
                raise KeyError(f"Unknown invoke callee: {callee_name}")
            return callee, self._function_value_type(callee), []
        raise TypeError(
            f"Unsupported invoke callee operand kind: {terminator.callee.kind}"
        )

    def _get_invoke_arg(
        self: EHCodegenHost,
        argument: object,
        *,
        target_type: object | None = None,
    ) -> EHIRValueLike:
        if self._is_llvm_value(argument):
            return argument
        if isinstance(argument, MirOperand):
            return self._get_operand(argument)
        if not isinstance(argument, MirVar):
            raise TypeError(f"Unsupported invoke argument: {argument!r}")

        value = self._lookup_mir_var(argument)
        if self._call_arg_mixes_legacy_callable_value_with_clean_param(
            argument,
            target_type,
        ):
            message_parts = (
                "legacy callable value cannot be passed to a clean callable",
                "invoke parameter; migrate the callable storage to clean ABI",
                "or reject this boundary during lowering",
            )
            message = " ".join(message_parts)
            raise TypeError(message)

        argument_type = mir_var_type(argument)
        if isinstance(argument_type, HirFuncType):
            if not self._callable_value_uses_clean_abi(argument):
                reject_legacy_callable_value_generation("invoke callable argument")
            if not argument.consume_callable_environment_ownership():
                value = self._emit_callable_copy_value(
                    value,
                    argument_type,
                    clean=True,
                )
        elif isinstance(argument_type, HirListType):
            value = self._retain_list_for_value_boundary(
                value,
                argument_type,
                argument,
            )
        elif isinstance(argument_type, HirDictType):
            value = self._retain_dict_for_value_boundary(
                value,
                argument_type,
                argument,
            )
        elif isinstance(argument_type, HirSetType):
            value = self._retain_set_for_value_boundary(
                value,
                argument_type,
                argument,
            )
        elif isinstance(argument_type, HirArrayType):
            value = self._retain_array_for_value_boundary(
                value,
                argument_type,
                argument,
                callable_storage_abi=argument.callable_storage_abi,
            )
        elif isinstance(argument_type, HirTupleType):
            value = self._retain_tuple_for_value_boundary(
                value,
                argument_type,
                argument,
            )
        elif is_variant_family_type(argument_type):
            value = self._retain_variant_for_value_boundary(
                value,
                argument_type,
                argument,
            )
        return value
