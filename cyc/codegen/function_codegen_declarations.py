"""Declare LLVM function signatures and select callable-aware ABI layouts."""

from __future__ import annotations

from cyc.codegen.function_codegen_contracts import (
    mir_variable_type,
    tuple_callable_storage_abi,
)
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.hir.nodes import (
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.ir import MirFunction, MirVar

__all__: list[str] = ["FunctionCodegenDeclarationsMixin"]


class FunctionCodegenDeclarationsMixin:
    """Map MIR function and parameter metadata to backend function signatures."""

    def _llvm_return_type_for_function(
        self: FunctionCodegenHost, function: MirFunction
    ) -> object:
        """Return the callable-aware LLVM return type of a MIR function."""

        return_hir_type = function.return_type
        if return_hir_type is None:
            return self._void

        return_type = self._return_storage_type(function, return_hir_type)
        if (
            isinstance(return_hir_type, HirUnresolvedType)
            and return_hir_type.name in self._class_types
        ):
            return self._class_types[return_hir_type.name]
        return return_type

    def _return_storage_type(
        self: FunctionCodegenHost,
        function: MirFunction,
        return_hir_type: HirType,
    ) -> object:
        """Select the concrete backend storage type from function return metadata."""

        if function.return_callable_abi == "clean" and isinstance(
            return_hir_type,
            HirFuncType,
        ):
            return self._llvm_clean_callable_type(return_hir_type)
        if isinstance(return_hir_type, (HirRefType, HirCrefType)):
            reference_type = self._reference_return_storage_type(
                function,
                return_hir_type,
            )
            if reference_type is not None:
                return reference_type
        if function.return_callable_storage_abi is not None:
            return self._llvm_type_for_callable_storage_abi(
                return_hir_type,
                function.return_callable_storage_abi,
            )
        if isinstance(return_hir_type, HirTupleType) and (
            function.return_tuple_elem_callable_abis is not None
            or function.return_tuple_elem_ref_inner_callable_abis is not None
        ):
            return self._llvm_tuple_type_for_abi(
                return_hir_type,
                callable_storage_abi=tuple_callable_storage_abi(
                    function.return_callable_storage_abi
                ),
                elem_callable_abis=function.return_tuple_elem_callable_abis,
                elem_ref_inner_callable_abis=(
                    function.return_tuple_elem_ref_inner_callable_abis
                ),
            )
        return self._llvm_type(return_hir_type)

    def _reference_return_storage_type(
        self: FunctionCodegenHost,
        function: MirFunction,
        return_hir_type: HirRefType | HirCrefType,
    ) -> object | None:
        """Select the callable-aware storage layout referenced by a ref/cref return."""

        if (
            isinstance(return_hir_type.inner, HirFuncType)
            and function.return_ref_inner_callable_abi == "clean"
        ):
            return self._ptr_to(self._llvm_clean_callable_type(return_hir_type.inner))
        inner_storage_abi = function.return_ref_inner_callable_storage_abi
        if inner_storage_abi is None:
            return None
        inner_type = self._llvm_type_for_callable_storage_abi(
            return_hir_type.inner,
            inner_storage_abi,
        )
        if self._is_void_type(inner_type):
            inner_type = self._int8
        return self._ptr_to(inner_type)

    def _declare_function(self: FunctionCodegenHost, function: MirFunction) -> None:
        """Declare a backend function stub for forward references."""

        receiver_type = self._method_receiver_type(function)
        return_type = self._llvm_return_type_for_function(function)
        if function.is_method and function.is_constructor:
            return_type = self._void

        parameter_types = [
            self._parameter_type(function, parameter, index, receiver_type)
            for index, parameter in enumerate(function.params)
        ]
        function_type = self._fn_type(return_type, parameter_types)
        llvm_function = self._create_function_from_type(
            function.name,
            function_type,
        )
        if function.is_internal_linkage and not function.is_external_declaration:
            self._set_linkage(llvm_function, "internal")
        for attribute in sorted(function.attributes):
            self._function_add_attribute(llvm_function, attribute)
        self._func_cache[function.name] = llvm_function

    def _method_receiver_type(
        self: FunctionCodegenHost, function: MirFunction
    ) -> object | None:
        """Return the class backend type of a bound method receiver."""

        if not function.is_method or not function.binds_receiver:
            return None
        class_name = (
            function.params[0].type_hint if function.params else None
        ) or function.owner_type_name
        if class_name is None:
            return None
        return self._class_types.get(class_name)

    def _parameter_type(
        self: FunctionCodegenHost,
        function: MirFunction,
        parameter: MirVar,
        index: int,
        receiver_type: object | None,
    ) -> object:
        """Select the backend ABI type for a single MIR parameter."""

        if (
            index == 0
            and function.is_method
            and function.binds_receiver
            and receiver_type is not None
        ):
            return self._ptr_to(receiver_type)
        if parameter.type_hint is not None and parameter.type_hint in self._class_types:
            return self._ptr_to(self._class_types[parameter.type_hint])

        parameter_type = mir_variable_type(parameter)
        if parameter_type is not None and self._is_llvm_type(parameter_type):
            return parameter_type
        if not isinstance(parameter_type, HirType):
            return self._int64
        return self._hir_parameter_type(parameter, parameter_type)

    def _hir_parameter_type(
        self: FunctionCodegenHost,
        parameter: MirVar,
        parameter_type: HirType,
    ) -> object:
        """Select an HIR parameter layout based on callable/ref/tuple metadata."""

        if isinstance(parameter_type, (HirRefType, HirCrefType)):
            reference_type = self._reference_parameter_type(parameter, parameter_type)
            if reference_type is not None:
                return reference_type
        if parameter.callable_storage_abi is not None:
            return self._llvm_type_for_callable_storage_abi(
                parameter_type,
                parameter.callable_storage_abi,
            )
        if isinstance(parameter_type, HirFuncType) and (
            self._callable_value_uses_clean_abi(parameter)
        ):
            return self._llvm_clean_callable_type(parameter_type)
        if isinstance(parameter_type, HirTupleType) and (
            parameter.tuple_elem_callable_abis is not None
            or parameter.tuple_elem_ref_inner_callable_abis is not None
        ):
            return self._llvm_tuple_type_for_abi(
                parameter_type,
                callable_storage_abi=tuple_callable_storage_abi(
                    parameter.callable_storage_abi
                ),
                elem_callable_abis=parameter.tuple_elem_callable_abis,
                elem_ref_inner_callable_abis=(
                    parameter.tuple_elem_ref_inner_callable_abis
                ),
            )
        return self._llvm_param_type(parameter_type)

    def _reference_parameter_type(
        self: FunctionCodegenHost,
        parameter: MirVar,
        parameter_type: HirRefType | HirCrefType,
    ) -> object | None:
        """Return the specialized callable-aware layout for a ref/cref parameter."""

        if (
            isinstance(parameter_type.inner, HirFuncType)
            and parameter.ref_inner_callable_abi == "clean"
        ):
            return self._ptr_to(self._llvm_clean_callable_type(parameter_type.inner))
        inner_storage_abi = parameter.ref_inner_callable_storage_abi
        if inner_storage_abi is None:
            return None
        inner_type = self._llvm_type_for_callable_storage_abi(
            parameter_type.inner,
            inner_storage_abi,
        )
        if self._is_void_type(inner_type):
            inner_type = self._int8
        return self._ptr_to(inner_type)
