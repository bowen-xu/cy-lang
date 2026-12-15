"""Emit LLVM IR for direct, grounded, and support function calls."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import (
    CallArgument,
    GroundedFunction,
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    MirInstr,
    MirOperand,
    MirVar,
    is_supported_inline_primitive,
    is_variant_family_type,
    mir_var_hir_type,
    reject_legacy_callable_value_generation,
    required_destination,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)

__all__: list[str] = ["CallCodegenDirectInvocationMixin"]


class CallCodegenDirectInvocationMixin:
    """Implement direct calls to grounded primitives and regular LLVM functions."""

    def _emit_grounded_call(
        self: CallCodegenHost,
        instr: MirInstr,
        grounded: GroundedFunction,
        arguments: list[CallArgument],
    ) -> None:
        """Invoke an inline primitive or a registered grounded support symbol."""

        destination = required_destination(instr)
        llvm_arguments: list[ContainerIRValueLike] = []
        for argument in arguments:
            if isinstance(argument, MirOperand):
                llvm_arguments.append(self._get_operand(argument))
            elif isinstance(argument, MirVar):
                llvm_arguments.append(
                    self._get_operand(MirOperand(kind="var", value=argument))
                )
        function = (
            self._define_inline_builtin(grounded)
            if is_supported_inline_primitive(grounded)
            else self._get_global(grounded.c_symbol or grounded.name)
        )
        arg_types = self._function_arg_types(function)
        coerced_arguments = [
            self._coerce_value_to_type(arg, arg_types[idx])
            if idx < len(arg_types)
            else arg
            for idx, arg in enumerate(llvm_arguments)
        ]
        if self._is_void_type(self._function_return_type(function)):
            _ = self._call(function, coerced_arguments)
            return
        result = self._call(
            function,
            coerced_arguments,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, result)
        self._mark_unsigned(result, mir_var_hir_type(destination))

    def _emit_llvm_function_call(
        self: CallCodegenHost,
        instr: MirInstr,
        function: ContainerIRFunctionLike,
        arguments: list[CallArgument],
    ) -> None:
        """Invoke an LLVM function and maintain ownership across argument/result boundaries."""

        llvm_arguments: list[ContainerIRValueLike] = []
        mir_function = self._mir_function_cache.get(function.name)
        function_arg_types = self._function_arg_types(function)
        for index, argument in enumerate(arguments):
            target_type = (
                function_arg_types[index] if index < len(function_arg_types) else None
            )
            target_hir_type = (
                mir_var_hir_type(mir_function.params[index])
                if mir_function is not None and index < len(mir_function.params)
                else None
            )
            value = self._call_argument_value(argument, target_type)
            if target_type is not None:
                value = self._coerce_value_to_type(
                    value,
                    target_type,
                    target_unsigned=self._is_unsigned_type(target_hir_type),
                )
            llvm_arguments.append(value)
        if self._is_void_type(self._function_return_type(function)):
            _ = self._call(function, llvm_arguments)
            return
        destination = instr.dest
        result = self._call(
            function,
            llvm_arguments,
            name=destination.name.strip("%") if destination is not None else "",
        )
        if destination is None:
            return
        _ = self._bind_mir_var(destination, result)
        self._mark_return_value_owned(destination)

    def _call_argument_value(
        self: CallCodegenHost,
        argument: CallArgument,
        target_type: object | None,
    ) -> ContainerIRValueLike:
        """Load a call argument and perform any required value-boundary retain."""

        if not isinstance(argument, MirVar):
            if not isinstance(argument, MirOperand):
                raise TypeError("LLVM function argument must be a MIR value")
            return self._get_operand(argument)
        value = self._get_operand(MirOperand(kind="var", value=argument))
        if self._call_arg_mixes_legacy_callable_value_with_clean_param(
            argument,
            target_type,
        ):
            message = (
                "legacy callable value cannot be passed to a clean callable parameter; "
                + "migrate the callable storage to clean ABI or reject this boundary "
                + "during lowering"
            )
            raise TypeError(message)
        hir_type = mir_var_hir_type(argument)
        if isinstance(hir_type, HirFuncType):
            if not self._callable_value_uses_clean_abi(argument):
                reject_legacy_callable_value_generation("direct callable argument")
            if not argument.consume_callable_environment_ownership():
                value = self._emit_callable_copy_value(value, hir_type, clean=True)
        elif isinstance(hir_type, HirListType):
            value = self._retain_list_for_value_boundary(value, hir_type, argument)
        elif isinstance(hir_type, HirDictType):
            value = self._retain_dict_for_value_boundary(value, hir_type, argument)
        elif isinstance(hir_type, HirSetType):
            value = self._retain_set_for_value_boundary(value, hir_type, argument)
        elif isinstance(hir_type, HirArrayType):
            value = self._retain_array_for_value_boundary(
                value,
                hir_type,
                argument,
                callable_storage_abi=argument.callable_storage_abi,
            )
        elif isinstance(hir_type, HirTupleType):
            value = self._retain_tuple_for_value_boundary(value, hir_type, argument)
        elif hir_type is not None and is_variant_family_type(hir_type):
            value = self._retain_variant_for_value_boundary(value, hir_type, argument)
        elif hir_type is not None:
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            if cleanup_host._is_heap_iterator_type(hir_type):
                value = cleanup_host._retain_iterator_for_value_boundary(
                    value, hir_type, argument
                )
        return value

    def _mark_return_value_owned(self: CallCodegenHost, destination: MirVar) -> None:
        """Record ownership of a direct call return value on the destination MIR variable."""

        hir_type = mir_var_hir_type(destination)
        if isinstance(hir_type, HirFuncType):
            destination.mark_callable_environment_owned()
        elif isinstance(hir_type, HirListType):
            destination.mark_cleanup_resource_owned("list")
        elif isinstance(hir_type, HirDictType):
            destination.mark_cleanup_resource_owned("dict")
        elif isinstance(hir_type, HirSetType):
            destination.mark_cleanup_resource_owned("set")
        elif isinstance(hir_type, HirTupleType):
            destination.mark_tuple_environment_owned()
        elif hir_type is not None:
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            if cleanup_host._is_heap_iterator_type(hir_type):
                destination.mark_cleanup_resource_owned("iterator")
            elif cleanup_host._class_needs_owned_copy(hir_type):
                destination.mark_cleanup_resource_owned("class")
