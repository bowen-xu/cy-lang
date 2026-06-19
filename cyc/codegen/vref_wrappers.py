"""LLVM helpers for vref wrapper functions and method matching."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.class_layout import class_linearization
from cyc.hir.decorators import decorators_mark_const_method, decorators_mark_staticmethod
from cyc.mir.exception_abi import exception_state_param_type
from cyc.hir.nodes import (
    HirClass,
    HirCrefType,
    HirFuncType,
    HirFunction,
    HirLiteral,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    HirUnionType,
    HirVariantType,
    HirVrefType,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.vref_abi import is_vref_protocol_method_name, vref_unimplemented_symbol, vref_wrapper_symbol


class VrefWrapperCodegenMixin:
    """Build erased vref wrapper functions for concrete class methods."""

    def _method_owner_name(self, method: HirFunction) -> str:
        protocol_owner = getattr(method, "_owner_protocol_name", None)
        if protocol_owner:
            return protocol_owner
        owner = getattr(method, "_owner_class_name", None)
        if owner:
            return owner
        for class_name, cls in getattr(self, "_hir_class_map", {}).items():
            if any(member is method for member in getattr(cls, "members", [])):
                return class_name
        if "__" in method.name:
            return method.name.split("__", 1)[0]
        raise TypeError(f"Cannot infer owner for method {method.name}")

    def _method_symbol_name(self, owner_name: str, method: HirFunction) -> str:
        origin_module = getattr(method, "_origin_module_name", None)
        has_origin_prefix = bool(origin_module and method.name.startswith(f"{origin_module}__"))
        if has_origin_prefix:
            base_name = method.name
        elif method.name.startswith(f"{owner_name}__"):
            base_name = method.name
        else:
            base_name = f"{owner_name}__{method.name}"
        if (
            origin_module
            and origin_module != getattr(self, "_module_name", None)
            and not base_name.startswith(f"{origin_module}__")
        ):
            external_name = f"{origin_module}__{base_name}"
            if self._func_cache.get(external_name) is not None:
                return external_name
            if self._func_cache.get(base_name) is not None:
                return base_name
            return external_name
        return base_name

    def _vref_method_index(self, method: HirFunction, target_type=None) -> int:
        target_name = self._type_name(target_type)
        owner_name = target_name or self._method_owner_name(method)
        methods = self._vref_protocol_interface_methods(owner_name)
        for idx, candidate in enumerate(methods):
            if candidate is method:
                return idx
        method_key = self._vref_interface_slot_key(method)
        for idx, candidate in enumerate(methods):
            if self._vref_interface_slot_key(candidate) == method_key:
                return idx
        raise TypeError(f"Method {method.source_name or method.name} is not in vref interface {owner_name}")

    def _vref_interface_slot_key(self, method: HirFunction) -> tuple:
        value_params = self._method_value_params(method)
        return (
            method.source_name or method.name,
            self._vref_receiver_key(method),
            tuple(self._vref_type_key(param.type_annotation) for param in value_params),
            self._vref_type_key(method.return_type),
        )

    def _vref_receiver_key(self, method: HirFunction) -> str:
        if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
            return "static"
        if decorators_mark_const_method(getattr(method, "decorator_calls", [])):
            return "cref"
        return "ref"

    def _vref_type_key(self, typ) -> str:
        if typ is None:
            return "None"
        return repr(self._normalize_type_for_key(typ))

    def _vref_interface_methods(self, cls: HirClass | None) -> list[HirFunction]:
        if cls is None:
            return []
        methods: list[HirFunction] = []
        index_by_key: dict[tuple, int] = {}
        for current in reversed(self._class_chain(cls)):
            if current.scope is not None:
                for overloads in current.scope.overloads.values():
                    for member in overloads.funcs:
                        if self._is_vref_interface_method(member):
                            key = self._vref_interface_slot_key(member)
                            if key in index_by_key:
                                methods[index_by_key[key]] = member
                            else:
                                index_by_key[key] = len(methods)
                                methods.append(member)
            else:
                for member in current.members:
                    if isinstance(member, HirFunction) and self._is_vref_interface_method(member):
                        key = self._vref_interface_slot_key(member)
                        if key in index_by_key:
                            methods[index_by_key[key]] = member
                        else:
                            index_by_key[key] = len(methods)
                            methods.append(member)
        return methods

    def _is_vref_interface_method(self, member: HirFunction) -> bool:
        name = member.source_name or member.name
        if name in {"__init__", "__del__"}:
            return False
        if decorators_mark_staticmethod(getattr(member, "decorator_calls", [])):
            return False
        return bool(getattr(member, "is_interface_abi", False) or is_vref_protocol_method_name(name))

    def _vref_protocol_interface_methods(self, protocol_name: str) -> list[HirFunction]:
        protocol = self._protocol_for_vref_key(protocol_name)
        if protocol is not None:
            methods_by_key = getattr(protocol, "_vref_interface_methods_by_key", {})
            if protocol_name in methods_by_key:
                return list(methods_by_key[protocol_name])
            return list(getattr(protocol, "_vref_interface_methods", []))
        cls = self._class_for_vref_key(protocol_name)
        if cls is not None:
            methods_by_key = getattr(cls, "_vref_interface_methods_by_key", {})
            if protocol_name in methods_by_key:
                return list(methods_by_key[protocol_name])
            return self._vref_interface_methods(cls)
        return []

    def _class_chain(self, cls: HirClass | None) -> list[HirClass]:
        if cls is None:
            return []
        return list(reversed(class_linearization(cls, self._hir_class_map)))

    def _vref_clean_wrapper(self, actual_name: str, interface_method: HirFunction) -> ll.Value:
        return self._vref_wrapper_for_abi(actual_name, interface_method)

    def _vref_wrapper_for_abi(self, actual_name: str, interface_method: HirFunction) -> ll.Value:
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
            return self._vref_unimplemented_stub(actual_name, interface_method, clean=True)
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

        wrapper_name = vref_wrapper_symbol(
            actual_name=actual_name,
            owner_name=self._method_owner_name(interface_method),
            method_name=interface_method.name,
            clean=True,
        )
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing.bitcast(ll.PointerType(self._int8))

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
        if len(real_fn.function_type.args) == call_arg_count + 1:
            return self._vref_unimplemented_stub(actual_name, interface_method, clean=True)
        if len(real_fn.function_type.args) != call_arg_count:
            raise TypeError(f"Cannot build clean vref wrapper for {real_name}: incompatible method ABI")
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        obj = wrapper.args[0]
        obj.name = "obj"
        if uses_protocol_default:
            typed_obj = self._protocol_default_self_value(actual_method, actual_name, obj)
        else:
            actual_self_type = real_fn.function_type.args[0]
            adjusted_obj = self._adjust_class_pointer(obj, actual_name, owner_name)
            typed_obj = self._builder.bitcast(adjusted_obj, actual_self_type)
        args = [typed_obj]
        for idx, arg in enumerate(wrapper.args[1:1 + value_params]):
            target_type = real_fn.function_type.args[idx + 1]
            source_type = interface_method.params[idx + 1].type_annotation if idx + 1 < len(interface_method.params) else None
            args.append(self._coerce_vref_wrapper_arg(arg, source_type, target_type, f"{wrapper_name}_arg{idx}"))
        if len(args) < 1 + real_value_param_count:
            missing_params = actual_method.params[len(args):1 + real_value_param_count]
            for param in missing_params:
                if param.default is None:
                    raise TypeError(f"Cannot build vref wrapper for {real_name}: missing argument {param.name}")
                args.append(self._constant_from_hir_expr(param.default, real_fn.function_type.args[len(args)]))
        if len(real_fn.function_type.args) != len(args):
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
        return wrapper.bitcast(ll.PointerType(self._int8))

    def _emit_vref_clean_wrapper_clean_target_call(
        self,
        wrapper: ll.Function,
        wrapper_name: str,
        real_fn: ll.Function,
        args: list[ll.Value],
        wrapper_type: ll.FunctionType,
        return_type,
    ) -> None:
        result_name = "" if isinstance(real_fn.function_type.return_type, ll.VoidType) else "vref_clean_result"
        result = self._builder.call(real_fn, args, name=result_name)
        if isinstance(wrapper_type.return_type, ll.VoidType):
            self._builder.ret_void()
        else:
            result = self._coerce_vref_wrapper_return(
                result,
                return_type,
                wrapper_type.return_type,
                f"{wrapper_name}_ret",
            )
            self._builder.ret(result)

    def _coerce_vref_wrapper_return(self, result: ll.Value, hir_type, target_type: ll.Type, name: str) -> ll.Value:
        if result.type == target_type:
            return result
        if isinstance(hir_type, HirFuncType):
            legacy_type = self._llvm_callable_type_for_abi(hir_type, clean=False)
            clean_type = self._llvm_callable_type_for_abi(hir_type, clean=True)
            if str(result.type) == str(legacy_type) and str(target_type) == str(clean_type):
                raise TypeError(
                    "legacy callable return value cannot be exposed through a clean vref wrapper; "
                    "migrate the actual method return ABI to clean callable or reject this vref slot during lowering"
                )
        return self._coerce_value_to_type(result, target_type)

    def _coerce_vref_wrapper_arg(self, arg: ll.Value, hir_type, target_type: ll.Type, name: str) -> ll.Value:
        if arg.type == target_type:
            return arg
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in getattr(self, "_hir_class_map", {})
            and isinstance(target_type, ll.PointerType)
        ):
            value_type = target_type.pointee
            value = arg if arg.type == value_type else self._coerce_value_to_type(arg, value_type)
            slot = self._builder.alloca(value_type, name=f"{name}_slot")
            self._builder.store(value, slot)
            return slot
        if isinstance(hir_type, HirFuncType):
            legacy_type = self._llvm_callable_type_for_abi(hir_type, clean=False)
            clean_type = self._llvm_callable_type_for_abi(hir_type, clean=True)
            if str(arg.type) == str(legacy_type) and str(target_type) == str(clean_type):
                raise TypeError(
                    "legacy callable argument cannot be passed through a vref legacy slot to a clean actual method; "
                    "migrate the vref caller/slot to clean ABI or reject this boundary during lowering"
                )
        if isinstance(hir_type, HirTupleType):
            converted = self._coerce_vref_tuple_wrapper_arg(arg, hir_type, target_type, name)
            if converted is not None:
                return converted
        return self._coerce_value_to_type(arg, target_type)

    def _coerce_vref_tuple_wrapper_arg(
        self,
        arg: ll.Value,
        hir_type: HirTupleType,
        target_type: ll.Type,
        name: str,
    ) -> ll.Value | None:
        if not isinstance(arg.type, ll.LiteralStructType) or not isinstance(target_type, ll.LiteralStructType):
            return None
        if len(arg.type.elements) != len(target_type.elements) or len(hir_type.elements) != len(target_type.elements):
            return None
        value = ll.Constant(target_type, None)
        changed = False
        for index, elem_hir_type in enumerate(hir_type.elements):
            elem_value = self._builder.extract_value(arg, index, name=f"{name}_tuple_elem{index}")
            target_elem_type = target_type.elements[index]
            converted = elem_value
            if isinstance(elem_hir_type, HirFuncType):
                legacy_type = self._llvm_callable_type_for_abi(elem_hir_type, clean=False)
                clean_type = self._llvm_callable_type_for_abi(elem_hir_type, clean=True)
                if str(elem_value.type) == str(legacy_type) and str(target_elem_type) == str(clean_type):
                    raise TypeError(
                        "legacy callable tuple element cannot be passed through a vref legacy slot to a clean actual method; "
                        "migrate the vref caller/slot to clean ABI or reject this boundary during lowering"
                    )
            elif isinstance(elem_hir_type, HirTupleType):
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
            value = self._builder.insert_value(value, converted, index, name=f"{name}_tuple_coerced{index}")
        return value if changed else None

    def _vref_unimplemented_stub(self, actual_name: str, interface_method: HirFunction, *, clean: bool = False) -> ll.Value:
        owner = self._method_owner_name(interface_method)
        source = interface_method.source_name or interface_method.name
        name = vref_unimplemented_symbol(
            actual_name=actual_name,
            owner_name=owner,
            source_name=source,
            method_name=interface_method.name,
            clean=clean,
        )
        existing = self._func_cache.get(name)
        if existing is not None:
            return existing.bitcast(ll.PointerType(self._int8))

        fn_type = (
            self._vref_clean_wrapper_function_type(interface_method)
            if clean
            else self._vref_wrapper_function_type(interface_method)
        )
        stub = ll.Function(self._llvm_module, fn_type, name)
        stub.linkage = "internal"
        self._func_cache[name] = stub

        saved_builder = self._builder
        block = stub.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()
        self._builder = saved_builder
        return stub.bitcast(ll.PointerType(self._int8))

    def _protocol_default_for_interface_method(self, interface_method: HirFunction) -> HirFunction | None:
        protocol_name = (
            getattr(interface_method, "_owner_protocol_base_name", None)
            or getattr(interface_method, "_owner_protocol_name", None)
        )
        protocol = getattr(self, "_hir_protocol_map", {}).get(protocol_name)
        if protocol is None:
            return None
        source = interface_method.source_name or interface_method.name
        for method in getattr(protocol, "_all_methods", protocol.methods):
            if method.name == source:
                return protocol_default_function(protocol, method)
        return None

    def _protocol_default_self_value(self, default_method: HirFunction, actual_name: str, obj: ll.Value) -> ll.Value:
        target_name = (
            getattr(default_method, "_owner_protocol_base_name", None)
            or self._method_owner_name(default_method)
        )
        vtable = self._vtable_pointer(target_name, actual_name)
        value = ll.Constant(self._vref_type, None)
        value = self._builder.insert_value(value, obj, 0, name="protocol_default_self_obj")
        return self._builder.insert_value(value, vtable, 1, name="protocol_default_self")

    def _vref_wrapper_function_type(self, method: HirFunction) -> ll.FunctionType:
        ret_type = self._llvm_type(method.return_type) if method.return_type is not None else self._void
        params = [ll.PointerType(self._int8)]
        for param in method.params[1:]:
            params.append(self._llvm_type(param.type_annotation))
        params.append(self._llvm_type(exception_state_param_type()))
        return ll.FunctionType(ret_type, params)

    def _vref_clean_wrapper_function_type(self, method: HirFunction) -> ll.FunctionType:
        if method.return_type is None:
            ret_type = self._void
        elif isinstance(method.return_type, HirFuncType):
            ret_type = self._llvm_callable_type_for_abi(method.return_type, clean=True)
        else:
            ret_type = self._llvm_type(method.return_type)
        params = [ll.PointerType(self._int8)]
        for index, param in enumerate(method.params[1:], start=1):
            params.append(self._vref_wrapper_param_type(method, param.type_annotation, clean=True, param_index=index))
        return ll.FunctionType(ret_type, params)

    def _vref_wrapper_param_type(
        self,
        method: HirFunction,
        param_type,
        *,
        clean: bool,
        param_index: int,
    ) -> ll.Type:
        if (
            clean
            and isinstance(param_type, HirFuncType)
            and param_index in (getattr(method, "_vref_clean_callable_param_indices", None) or set())
        ):
            return self._llvm_callable_type_for_abi(param_type, clean=True)
        if clean and isinstance(param_type, HirTupleType):
            storage_abi = clean_callable_storage_abi_for_type(param_type)
            elem_abis = self._vref_tuple_callable_abis_for_clean_signature(param_type)
            if elem_abis is not None or (storage_abi is not None and storage_abi.kind == "tuple"):
                return self._llvm_tuple_type_for_abi(
                    param_type,
                    callable_storage_abi=storage_abi if storage_abi is not None and storage_abi.kind == "tuple" else None,
                    elem_callable_abis=elem_abis,
                )
        return self._llvm_type(param_type)

    def _vref_tuple_callable_abis_for_clean_signature(
        self,
        tuple_type: HirTupleType,
    ) -> tuple[str | None, ...] | None:
        abis = tuple(
            "clean" if isinstance(elem_type, HirFuncType) else None
            for elem_type in tuple_type.elements
        )
        return abis if any(abi == "clean" for abi in abis) else None

    def _vref_wrapper_value_param_count(self, method: HirFunction) -> int:
        return max(len(method.params) - 1, 0) if method.params and method.params[0].name == "self" else len(method.params)

    def _find_vref_actual_method(self, actual_cls: HirClass | None, interface_method: HirFunction) -> HirFunction | None:
        if actual_cls is None:
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in reversed(self._class_chain(actual_cls)):
            if current.scope is None:
                overloads = None
            else:
                overloads = current.scope.overloads.get(source)
            if overloads is not None:
                candidates.extend(overloads.funcs)
            candidates.extend(
                member for member in getattr(current, "members", [])
                if (
                    isinstance(member, HirFunction)
                    and getattr(member, "_interface_slot_instance", False)
                    and (member.source_name or member.name) == source
                )
            )
        for candidate in reversed(candidates):
            if self._vref_actual_candidate_matches(candidate, interface_method):
                return candidate
        return None

    def _find_vref_actual_runtime_method(
        self,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        if actual_cls is None:
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in reversed(self._class_chain(actual_cls)):
            overloads = current.scope.overloads.get(source) if current.scope is not None else None
            if overloads is not None:
                candidates.extend(overloads.funcs)
        for candidate in reversed(candidates):
            if getattr(candidate, "_interface_slot_instance", False):
                continue
            if self._vref_actual_candidate_matches(candidate, interface_method):
                return candidate
        return None

    def _vref_runtime_method_can_replace_slot_instance(
        self,
        runtime_method: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        if self._vref_receiver_key(runtime_method) != self._vref_receiver_key(interface_method):
            return False
        if isinstance(interface_method.return_type, (HirUnionType, HirVariantType)):
            return False
        if self._vref_wrapper_value_param_count(runtime_method) != self._vref_wrapper_value_param_count(interface_method):
            return False
        runtime_params = runtime_method.params[1:] if runtime_method.params and runtime_method.params[0].name == "self" else runtime_method.params
        interface_params = interface_method.params[1:] if interface_method.params and interface_method.params[0].name == "self" else interface_method.params
        for runtime_param, interface_param in zip(runtime_params, interface_params):
            if self._vref_type_key(runtime_param.type_annotation) != self._vref_type_key(interface_param.type_annotation):
                return False
        return self._vref_type_key(runtime_method.return_type) == self._vref_type_key(interface_method.return_type)

    def _method_is_imported_dependency(self, method: HirFunction) -> bool:
        origin_module = getattr(method, "_origin_module_name", None)
        return bool(origin_module and origin_module != getattr(self, "_module_name", None))

    def _vref_actual_candidate_matches(self, candidate: HirFunction, interface_method: HirFunction) -> bool:
        if getattr(candidate, "is_ellipsis_body", False):
            return False
        if (
            getattr(candidate, "_duck_param_template", False)
            or getattr(candidate, "_generic_template", False)
            or getattr(candidate, "_class_constraint_param_template", False)
            or getattr(candidate, "_union_param_template", False)
        ):
            return False
        return self._method_accepts_interface_call(candidate, interface_method)

    def _is_class_interface_method(self, method: HirFunction) -> bool:
        return getattr(method, "_owner_class_name", None) is not None or getattr(method, "_owner_class_base_name", None) is not None

    def _is_vref_protocol_method(self, method: HirFunction) -> bool:
        return is_vref_protocol_method_name(method.source_name or method.name)

    def _vref_actual_inherits_interface_method_owner(self, actual_name: str, method: HirFunction) -> bool:
        actual_cls = self._hir_class_map.get(actual_name)
        if actual_cls is None:
            return False
        try:
            owner_name = self._method_owner_name(method)
        except TypeError:
            return False
        return any(cls.name == owner_name for cls in class_linearization(actual_cls, self._hir_class_map))

    def _method_accepts_interface_call(self, candidate: HirFunction, interface_method: HirFunction) -> bool:
        if (candidate.source_name or candidate.name) != (interface_method.source_name or interface_method.name):
            return False
        actual_params = self._method_value_params(candidate)
        interface_params = self._method_value_params(interface_method)
        if len(interface_params) > len(actual_params):
            return False
        for actual, expected in zip(actual_params, interface_params):
            if not self._vref_param_type_matches(actual.type_annotation, expected.type_annotation):
                return False
        for actual in actual_params[len(interface_params):]:
            if actual.default is None:
                return False
        return True

    def _method_value_params(self, method: HirFunction):
        if method.params and method.params[0].name == "self":
            return method.params[1:]
        return method.params

    def _vref_param_type_matches(self, actual, expected) -> bool:
        if actual is None or expected is None:
            return actual is expected
        return repr(self._normalize_type_for_key(actual)) == repr(self._normalize_type_for_key(expected))

    def _normalize_type_for_key(self, typ):
        if isinstance(typ, HirRefType):
            return HirRefType(self._normalize_type_for_key(typ.inner))
        if isinstance(typ, HirCrefType):
            return HirCrefType(self._normalize_type_for_key(typ.inner))
        if isinstance(typ, HirVrefType):
            return HirVrefType(self._normalize_type_for_key(typ.inner))
        return typ

    def _static_class_type_id(self, class_name: str) -> int:
        result = 1469598103934665603
        for ch in class_name:
            result ^= ord(ch)
            result *= 1099511628211
            result &= 0x7fffffffffffffff
        return result

    def _constant_from_hir_expr(self, expr, target_type: ll.Type) -> ll.Value:
        if isinstance(expr, HirLiteral):
            value = expr.value
            if expr.kind == "none":
                value = 0
            if isinstance(target_type, (ll.FloatType, ll.DoubleType)):
                return ll.Constant(target_type, float(value))
            if isinstance(target_type, ll.IntType):
                if expr.kind == "bool":
                    return ll.Constant(target_type, 1 if value else 0)
                return ll.Constant(target_type, int(value))
            if hasattr(target_type, "pointee"):
                return ll.Constant(target_type, None if value == 0 else value)
        raise TypeError(f"Unsupported default argument for vref wrapper: {expr!r}")
