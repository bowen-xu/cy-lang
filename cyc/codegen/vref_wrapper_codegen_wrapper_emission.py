"""Emit clean wrapper functions for vref witness tables."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from cyc.codegen.vref_wrapper_codegen_contracts import (
    VrefIRFunctionLike,
    VrefIRValueLike,
    ir_literal_struct_element_types,
    ir_pointer_pointee_type,
    ir_value_type,
    vref_wrapper_symbol,
)
from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.hir.nodes import (
    HirFunction,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.symbol_identity import function_owner_symbol_name

__all__: list[str] = ["VrefWrapperCodegenWrapperEmissionMixin"]


class VrefWrapperCodegenWrapperEmissionMixin:
    """Emit a clean wrapper for a concrete method, protocol default method, or missing implementation."""

    _builder: object  # pyright: ignore[reportUninitializedInstanceVariable]  # Initialized by composition root host

    def _vref_clean_wrapper(
        self: VrefWrapperCodegenHost,
        actual_name: str,
        interface_method: HirFunction,
    ) -> VrefIRValueLike:
        """Return the clean wrapper pointer for a concrete class and interface method."""

        return self._vref_wrapper_for_abi(actual_name, interface_method)

    def _vref_wrapper_for_abi(
        self: VrefWrapperCodegenHost,
        actual_name: str,
        interface_method: HirFunction,
    ) -> VrefIRValueLike:
        """Resolve the concrete target and emit a wrapper preserving the witness slot ABI."""

        actual_method = interface_method.interface_implementations_by_actual_class.get(
            actual_name
        )
        if actual_method is None and (
            not self._is_class_interface_method(interface_method)
            or self._is_vref_protocol_method(interface_method)
        ):
            actual_method = self._find_vref_actual_method(
                self._hir_class_map.get(actual_name),
                interface_method,
            )
        if (
            actual_method is None
            and interface_method.is_interface_abi
            and not interface_method.is_ellipsis_body
            and self._vref_actual_inherits_interface_method_owner(
                actual_name,
                interface_method,
            )
        ):
            actual_method = interface_method
        uses_protocol_default = actual_method is None
        if uses_protocol_default:
            actual_method = self._protocol_default_for_interface_method(
                interface_method
            )
        if actual_method is None:
            return self._vref_unimplemented_stub(actual_name, interface_method)

        if actual_method.specialization.interface_slot is not None:
            runtime_method: HirFunction | None = None
            if not actual_method.specialization.interface_slot.requires_wrapper:
                runtime_method = self._find_vref_actual_runtime_method(
                    self._hir_class_map.get(actual_name),
                    interface_method,
                )
            if runtime_method is not None and (
                self._vref_runtime_method_can_replace_slot_instance(
                    runtime_method,
                    interface_method,
                )
            ):
                runtime_owner = self._method_owner_name(runtime_method)
                runtime_name = self._method_symbol_name(
                    runtime_owner,
                    runtime_method,
                )
                if self._func_cache.get(runtime_name) is not None:
                    actual_method = runtime_method

        owner_name = self._method_owner_name(actual_method)
        real_name = (
            actual_method.name
            if uses_protocol_default
            else self._method_symbol_name(owner_name, actual_method)
        )
        real_function = self._func_cache.get(real_name)
        if real_function is None:
            raise TypeError(f"Cannot build vref wrapper for missing method {real_name}")

        # Preserve legacy wrapper ABI: class-interface methods with bodies use
        # owner-qualified symbol identity without relying on MIR renaming HIR names.
        interface_symbol_name = interface_method.name
        if not interface_method.is_ellipsis_body:
            interface_symbol_name = function_owner_symbol_name(interface_method)
        wrapper_name = vref_wrapper_symbol(
            actual_name=actual_name,
            owner_name=self._method_owner_name(interface_method),
            method_name=interface_symbol_name,
            clean=True,
            slot_key=self._vref_symbol_slot_key(interface_method),
        )
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return self._bitcast_value(existing, self._ptr_to(self._int8))

        function_type = self._vref_clean_wrapper_function_type(interface_method)
        value_param_count = self._vref_wrapper_value_param_count(interface_method)
        real_value_param_count = self._vref_wrapper_value_param_count(actual_method)
        call_arg_count = 1 + value_param_count
        if call_arg_count < 1 + real_value_param_count:
            missing_params = actual_method.params[
                call_arg_count : 1 + real_value_param_count
            ]
            for parameter in missing_params:
                if parameter.default is None:
                    raise TypeError(
                        f"Cannot build vref wrapper for {real_name}: missing argument "
                        + parameter.name
                    )
            call_arg_count = 1 + real_value_param_count
        real_arg_types = self._function_arg_types(real_function)
        if len(real_arg_types) == call_arg_count + 1:
            return self._vref_unimplemented_stub(actual_name, interface_method)
        if len(real_arg_types) != call_arg_count:
            raise TypeError(
                f"Cannot build clean vref wrapper for {real_name}: "
                + "incompatible method ABI"
            )

        wrapper = self._create_function_from_type(wrapper_name, function_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper
        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        wrapper_args = self._function_args(wrapper)
        object_pointer = wrapper_args[0]
        object_pointer.name = "obj"
        if uses_protocol_default:
            typed_object = self._protocol_default_self_value(
                actual_method,
                actual_name,
                object_pointer,
            )
        else:
            actual_self_type = real_arg_types[0]
            adjusted_object = self._adjust_class_pointer(
                object_pointer,
                actual_name,
                owner_name,
            )
            typed_object = self._bitcast(adjusted_object, actual_self_type)
        arguments: list[VrefIRValueLike] = [typed_object]
        for index, argument in enumerate(wrapper_args[1 : 1 + value_param_count]):
            target_type = real_arg_types[index + 1]
            source_type = (
                self._vref_param_declared_type(interface_method.params[index + 1])
                if index + 1 < len(interface_method.params)
                else None
            )
            arguments.append(
                self._coerce_vref_wrapper_arg(
                    argument,
                    source_type,
                    target_type,
                    f"{wrapper_name}_arg{index}",
                )
            )
        if len(arguments) < 1 + real_value_param_count:
            missing_params = actual_method.params[
                len(arguments) : 1 + real_value_param_count
            ]
            for parameter in missing_params:
                if parameter.default is None:
                    raise TypeError(
                        f"Cannot build vref wrapper for {real_name}: missing argument "
                        + parameter.name
                    )
                arguments.append(
                    self._constant_from_hir_expr(
                        parameter.default,
                        real_arg_types[len(arguments)],
                    )
                )
        if len(real_arg_types) != len(arguments):
            raise TypeError(
                f"Cannot build vref wrapper for {real_name}: incompatible method ABI"
            )
        self._emit_vref_clean_wrapper_clean_target_call(
            wrapper,
            wrapper_name,
            cast(VrefIRFunctionLike, real_function),
            arguments,
            function_type,
            interface_method.return_type,
        )
        self._builder = saved_builder
        return self._bitcast_value(wrapper, self._ptr_to(self._int8))

    def _emit_vref_clean_wrapper_clean_target_call(
        self: VrefWrapperCodegenHost,
        wrapper: VrefIRFunctionLike,
        wrapper_name: str,
        real_function: VrefIRFunctionLike,
        arguments: Sequence[VrefIRValueLike],
        wrapper_type: object,
        return_type: HirType | None,
    ) -> None:
        """Call the clean target and convert the result to the wrapper return ABI."""

        del wrapper
        result_name = (
            ""
            if self._is_void_type(self._function_return_type(real_function))
            else "vref_clean_result"
        )
        result = self._call(real_function, arguments, name=result_name)
        wrapper_return_type = self._function_type_return_type(wrapper_type)
        if self._is_void_type(wrapper_return_type):
            _ = self._ret_void()
            return
        converted = self._coerce_vref_wrapper_return(
            result,
            return_type,
            wrapper_return_type,
            f"{wrapper_name}_ret",
        )
        _ = self._ret(converted)

    def _coerce_vref_wrapper_return(
        self: VrefWrapperCodegenHost,
        result: VrefIRValueLike,
        hir_type: HirType | None,
        target_type: object,
        name: str,
    ) -> VrefIRValueLike:
        """Convert the concrete method return value to the witness slot return ABI."""

        del name
        if self._llvm_types_equivalent(ir_value_type(result), target_type):
            return result
        if self._is_legacy_callable_layout_to_clean_vref_boundary(
            ir_value_type(result),
            hir_type,
            target_type,
        ):
            raise TypeError(
                "legacy callable return value cannot be exposed through a clean "
                + "vref wrapper; migrate the actual method return ABI to clean callable "
                + "or reject this vref slot during lowering"
            )
        return self._coerce_value_to_type(result, target_type)

    def _coerce_vref_wrapper_arg(
        self: VrefWrapperCodegenHost,
        argument: VrefIRValueLike,
        hir_type: HirType | None,
        target_type: object,
        name: str,
    ) -> VrefIRValueLike:
        """Convert a witness slot argument to the concrete method parameter ABI."""

        if self._llvm_types_equivalent(ir_value_type(argument), target_type):
            return argument
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._hir_class_map
            and self._is_pointer_type(target_type)
        ):
            value_type = ir_pointer_pointee_type(target_type)
            value = (
                argument
                if self._llvm_types_equivalent(ir_value_type(argument), value_type)
                else self._coerce_value_to_type(argument, value_type)
            )
            slot = self._alloca(value_type, name=f"{name}_slot")
            _ = self._store(value, slot)
            return slot
        if self._is_legacy_callable_layout_to_clean_vref_boundary(
            ir_value_type(argument),
            hir_type,
            target_type,
        ):
            raise TypeError(
                "legacy callable argument cannot be passed through a clean vref "
                + "wrapper to a clean actual method; migrate the vref caller/slot to "
                + "clean ABI or reject this boundary during lowering"
            )
        if isinstance(hir_type, HirTupleType):
            converted = self._coerce_vref_tuple_wrapper_arg(
                argument,
                hir_type,
                target_type,
                name,
            )
            if converted is not None:
                return converted
        return self._coerce_value_to_type(argument, target_type)

    def _coerce_vref_tuple_wrapper_arg(
        self: VrefWrapperCodegenHost,
        argument: VrefIRValueLike,
        hir_type: HirTupleType,
        target_type: object,
        name: str,
    ) -> VrefIRValueLike | None:
        """Recursively convert legacy and clean callable element layouts in a tuple."""

        argument_type = ir_value_type(argument)
        if not self._is_literal_struct_type(
            argument_type
        ) or not self._is_literal_struct_type(target_type):
            return None
        argument_elements = ir_literal_struct_element_types(argument_type)
        target_elements = ir_literal_struct_element_types(target_type)
        if len(argument_elements) != len(target_elements) or len(
            hir_type.elements
        ) != len(target_elements):
            return None
        value = self._null(target_type)
        changed = False
        for index, element_hir_type in enumerate(hir_type.elements):
            element_value = self._extract_value(
                argument,
                index,
                name=f"{name}_tuple_elem{index}",
            )
            target_element_type = target_elements[index]
            converted = element_value
            if self._is_legacy_callable_layout_to_clean_vref_boundary(
                ir_value_type(element_value),
                element_hir_type,
                target_element_type,
            ):
                raise TypeError(
                    "legacy callable tuple element cannot be passed through a clean "
                    + "vref wrapper to a clean actual method; migrate the vref "
                    + "caller/slot to clean ABI or reject this boundary during lowering"
                )
            if isinstance(element_hir_type, HirTupleType):
                nested = self._coerce_vref_tuple_wrapper_arg(
                    element_value,
                    element_hir_type,
                    target_element_type,
                    f"{name}_tuple_elem{index}",
                )
                if nested is not None:
                    converted = nested
            if not self._llvm_types_equivalent(
                ir_value_type(converted), target_element_type
            ):
                converted = self._coerce_value_to_type(
                    converted,
                    target_element_type,
                )
            if converted is not element_value or not self._llvm_types_equivalent(
                ir_value_type(converted), ir_value_type(element_value)
            ):
                changed = True
            value = self._insert_value(
                value,
                converted,
                index,
                name=f"{name}_tuple_coerced{index}",
            )
        return value if changed else None

    def _is_legacy_callable_layout_to_clean_vref_boundary(
        self: VrefWrapperCodegenHost,
        value_type: object,
        hir_type: HirType | None,
        target_type: object,
    ) -> bool:
        """Determine whether a conversion crosses a forbidden legacy-to-clean callable boundary."""

        if not isinstance(hir_type, HirFuncType):
            return False
        if self._llvm_types_equivalent(value_type, target_type):
            return False
        legacy_type = self._legacy_callable_type_for_clean_vref_rejection(hir_type)
        clean_type = self._llvm_clean_callable_type(hir_type)
        return self._llvm_types_equivalent(
            value_type,
            legacy_type,
        ) and self._llvm_types_equivalent(target_type, clean_type)

    def _legacy_callable_type_for_clean_vref_rejection(
        self: VrefWrapperCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        """Return the legacy callable layout used solely to reject implicit ABI bridges."""

        return self._llvm_legacy_callable_type(hir_type)
