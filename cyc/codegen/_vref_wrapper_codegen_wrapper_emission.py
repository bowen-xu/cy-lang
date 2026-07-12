"""Vref wrapper codegen 的 wrapper_emission 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.symbol_identity import function_owner_symbol_name

from cyc.codegen.vref_wrappers import (
    HirFuncType,
    HirFunction,
    HirTupleType,
    HirUnresolvedType,
    vref_wrapper_symbol,
)


class _VrefWrapperCodegenWrapperEmission:
    """封装 vref wrapper 的 wrapper_emission 能力。"""

    def _vref_clean_wrapper(self, actual_name: str, interface_method: HirFunction):
        return self._vref_wrapper_for_abi(actual_name, interface_method)

    def _vref_wrapper_for_abi(self, actual_name: str, interface_method: HirFunction):
        impls_by_actual = getattr(interface_method, "_vref_impls_by_actual", {})
        actual_method = impls_by_actual.get(actual_name)
        if actual_method is None and (
            not self._is_class_interface_method(interface_method)
            or self._is_vref_protocol_method(interface_method)
        ):
            actual_method = self._find_vref_actual_method(self._hir_class_map.get(actual_name), interface_method)
        if (
            actual_method is None
            and getattr(interface_method, "is_interface_abi", False)
            and not getattr(interface_method, "is_ellipsis_body", False)
            and self._vref_actual_inherits_interface_method_owner(actual_name, interface_method)
        ):
            actual_method = interface_method
        uses_protocol_default = actual_method is None
        if uses_protocol_default:
            actual_method = self._protocol_default_for_interface_method(interface_method)
        if actual_method is None:
            return self._vref_unimplemented_stub(actual_name, interface_method)
        if getattr(actual_method, "_interface_slot_instance", False):
            runtime_method = None
            if not getattr(actual_method, "_interface_slot_requires_wrapper", False):
                runtime_method = self._find_vref_actual_runtime_method(
                    self._hir_class_map.get(actual_name),
                    interface_method,
                )
            if runtime_method is not None and self._vref_runtime_method_can_replace_slot_instance(runtime_method, interface_method):
                runtime_owner = self._method_owner_name(runtime_method)
                runtime_name = self._method_symbol_name(runtime_owner, runtime_method)
                if self._func_cache.get(runtime_name) is not None:
                    actual_method = runtime_method
        owner_name = self._method_owner_name(actual_method)
        real_name = actual_method.name if uses_protocol_default else self._method_symbol_name(owner_name, actual_method)
        real_fn = self._func_cache.get(real_name)
        if real_fn is None:
            raise TypeError(f"Cannot build vref wrapper for missing method {real_name}")

        # 兼容既有 wrapper ABI：有函数体的 class-interface 方法曾在 MIR
        # lowering 时被改写为 owner-qualified name；现在显式编码同一身份，
        # 不再依赖 lowering 对 HIR 名称的副作用。
        interface_symbol_name = interface_method.name
        if not getattr(interface_method, "is_ellipsis_body", False):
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

        fn_type = self._vref_clean_wrapper_function_type(interface_method)
        value_params = self._vref_wrapper_value_param_count(interface_method)
        real_value_param_count = self._vref_wrapper_value_param_count(actual_method)
        call_arg_count = 1 + value_params
        if call_arg_count < 1 + real_value_param_count:
            missing_params = actual_method.params[call_arg_count:1 + real_value_param_count]
            for param in missing_params:
                if param.default is None:
                    raise TypeError(f"Cannot build vref wrapper for {real_name}: missing argument {param.name}")
            call_arg_count = 1 + real_value_param_count
        if len(self._function_arg_types(real_fn)) == call_arg_count + 1:
            return self._vref_unimplemented_stub(actual_name, interface_method)
        if len(self._function_arg_types(real_fn)) != call_arg_count:
            raise TypeError(f"Cannot build clean vref wrapper for {real_name}: incompatible method ABI")
        wrapper = self._create_function_from_type(wrapper_name, fn_type)
        self._set_linkage(wrapper, "internal")
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        obj = self._function_args(wrapper)[0]
        obj.name = "obj"
        if uses_protocol_default:
            typed_obj = self._protocol_default_self_value(actual_method, actual_name, obj)
        else:
            actual_self_type = self._function_arg_types(real_fn)[0]
            adjusted_obj = self._adjust_class_pointer(obj, actual_name, owner_name)
            typed_obj = self._bitcast(adjusted_obj, actual_self_type)
        args = [typed_obj]
        for idx, arg in enumerate(self._function_args(wrapper)[1:1 + value_params]):
            target_type = self._function_arg_types(real_fn)[idx + 1]
            source_type = (
                self._vref_param_declared_type(interface_method.params[idx + 1])
                if idx + 1 < len(interface_method.params)
                else None
            )
            args.append(self._coerce_vref_wrapper_arg(arg, source_type, target_type, f"{wrapper_name}_arg{idx}"))
        if len(args) < 1 + real_value_param_count:
            missing_params = actual_method.params[len(args):1 + real_value_param_count]
            for param in missing_params:
                if param.default is None:
                    raise TypeError(f"Cannot build vref wrapper for {real_name}: missing argument {param.name}")
                args.append(self._constant_from_hir_expr(param.default, self._function_arg_types(real_fn)[len(args)]))
        if len(self._function_arg_types(real_fn)) != len(args):
            raise TypeError(f"Cannot build vref wrapper for {real_name}: incompatible method ABI")
        self._emit_vref_clean_wrapper_clean_target_call(
            wrapper,
            wrapper_name,
            real_fn,
            args,
            fn_type,
            interface_method.return_type,
        )
        self._builder = saved_builder
        return self._bitcast_value(wrapper, self._ptr_to(self._int8))

    def _emit_vref_clean_wrapper_clean_target_call(
        self,
        wrapper,
        wrapper_name: str,
        real_fn,
        args: list,
        wrapper_type,
        return_type,
    ) -> None:
        result_name = "" if self._is_void_type(self._function_return_type(real_fn)) else "vref_clean_result"
        result = self._call(real_fn, args, name=result_name)
        wrapper_return_type = self._function_type_return_type(wrapper_type)
        if self._is_void_type(wrapper_return_type):
            self._ret_void()
        else:
            result = self._coerce_vref_wrapper_return(
                result,
                return_type,
                wrapper_return_type,
                f"{wrapper_name}_ret",
            )
            self._ret(result)

    def _coerce_vref_wrapper_return(self, result, hir_type, target_type, name: str):
        if result.type == target_type:
            return result
        if self._is_legacy_callable_layout_to_clean_vref_boundary(result.type, hir_type, target_type):
            raise TypeError(
                "legacy callable return value cannot be exposed through a clean vref wrapper; "
                "migrate the actual method return ABI to clean callable or reject this vref slot during lowering"
            )
        return self._coerce_value_to_type(result, target_type)

    def _coerce_vref_wrapper_arg(self, arg, hir_type, target_type, name: str):
        if arg.type == target_type:
            return arg
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in getattr(self, "_hir_class_map", {})
            and self._is_pointer_type(target_type)
        ):
            value_type = target_type.pointee
            value = arg if arg.type == value_type else self._coerce_value_to_type(arg, value_type)
            slot = self._alloca(value_type, name=f"{name}_slot")
            self._store(value, slot)
            return slot
        if self._is_legacy_callable_layout_to_clean_vref_boundary(arg.type, hir_type, target_type):
            raise TypeError(
                "legacy callable argument cannot be passed through a clean vref wrapper to a clean actual method; "
                "migrate the vref caller/slot to clean ABI or reject this boundary during lowering"
            )
        if isinstance(hir_type, HirTupleType):
            converted = self._coerce_vref_tuple_wrapper_arg(arg, hir_type, target_type, name)
            if converted is not None:
                return converted
        return self._coerce_value_to_type(arg, target_type)

    def _coerce_vref_tuple_wrapper_arg(
        self,
        arg,
        hir_type: HirTupleType,
        target_type,
        name: str,
    ):
        if not self._is_literal_struct_type(arg.type) or not self._is_literal_struct_type(target_type):
            return None
        if len(arg.type.elements) != len(target_type.elements) or len(hir_type.elements) != len(target_type.elements):
            return None
        value = self._null(target_type)
        changed = False
        for index, elem_hir_type in enumerate(hir_type.elements):
            elem_value = self._extract_value(arg, index, name=f"{name}_tuple_elem{index}")
            target_elem_type = target_type.elements[index]
            converted = elem_value
            if self._is_legacy_callable_layout_to_clean_vref_boundary(
                elem_value.type,
                elem_hir_type,
                target_elem_type,
            ):
                raise TypeError(
                    "legacy callable tuple element cannot be passed through a clean vref wrapper to a clean actual method; "
                    "migrate the vref caller/slot to clean ABI or reject this boundary during lowering"
                )
            if isinstance(elem_hir_type, HirTupleType):
                nested = self._coerce_vref_tuple_wrapper_arg(
                    elem_value,
                    elem_hir_type,
                    target_elem_type,
                    f"{name}_tuple_elem{index}",
                )
                if nested is not None:
                    converted = nested
            if converted.type != target_elem_type:
                converted = self._coerce_value_to_type(converted, target_elem_type)
            if converted is not elem_value or converted.type != elem_value.type:
                changed = True
            value = self._insert_value(value, converted, index, name=f"{name}_tuple_coerced{index}")
        return value if changed else None

    def _is_legacy_callable_layout_to_clean_vref_boundary(
        self,
        value_type,
        hir_type,
        target_type,
    ) -> bool:
        if not isinstance(hir_type, HirFuncType):
            return False
        legacy_type = self._legacy_callable_type_for_clean_vref_rejection(hir_type)
        clean_type = self._llvm_clean_callable_type(hir_type)
        return (
            self._llvm_types_equivalent(value_type, legacy_type)
            and self._llvm_types_equivalent(target_type, clean_type)
        )

    def _legacy_callable_type_for_clean_vref_rejection(self, hir_type: HirFuncType):
        return self._llvm_legacy_callable_type(hir_type)
