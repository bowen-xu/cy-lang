"""LLVM helpers for vref wrapper functions and method matching."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.mir.exception_abi import exception_state_param_type
from cyc.hir.nodes import (
    HirClass,
    HirCrefType,
    HirFunction,
    HirLiteral,
    HirRefType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.hir.protocol_defaults import protocol_default_function


class VrefWrapperCodegenMixin:
    """Build erased vref wrapper functions for concrete class methods."""

    def _method_owner_name(self, method: HirFunction) -> str:
        protocol_owner = getattr(method, "_owner_protocol_name", None)
        if protocol_owner:
            return protocol_owner
        owner = getattr(method, "_owner_class_name", None)
        if owner:
            return owner
        if "__" in method.name:
            return method.name.split("__", 1)[0]
        raise TypeError(f"Cannot infer owner for method {method.name}")

    def _method_symbol_name(self, owner_name: str, method: HirFunction) -> str:
        if method.name.startswith(f"{owner_name}__"):
            return method.name
        return f"{owner_name}__{method.name}"

    def _vref_method_index(self, method: HirFunction) -> int:
        owner_name = self._method_owner_name(method)
        cls = self._hir_class_map.get(owner_name)
        methods = self._vref_interface_methods(cls) if cls is not None else self._vref_protocol_interface_methods(owner_name)
        for idx, candidate in enumerate(methods):
            if candidate is method:
                return idx
        for idx, candidate in enumerate(methods):
            if candidate.name == method.name and self._method_owner_name(candidate) == owner_name:
                return idx
        raise TypeError(f"Method {method.source_name or method.name} is not in vref interface {owner_name}")

    def _vref_interface_methods(self, cls: HirClass | None) -> list[HirFunction]:
        if cls is None:
            return []
        methods: list[HirFunction] = []
        for current in reversed(self._class_chain(cls)):
            if current.scope is not None:
                for overloads in current.scope.overloads.values():
                    for member in overloads.funcs:
                        if (member.source_name or member.name) not in {"__init__", "__del__"}:
                            methods.append(member)
            else:
                for member in current.members:
                    if isinstance(member, HirFunction) and (member.source_name or member.name) not in {"__init__", "__del__"}:
                        methods.append(member)
        return methods

    def _vref_protocol_interface_methods(self, protocol_name: str) -> list[HirFunction]:
        protocol = self._protocol_for_vref_key(protocol_name)
        if protocol is None:
            return []
        methods_by_key = getattr(protocol, "_vref_interface_methods_by_key", {})
        if protocol_name in methods_by_key:
            return list(methods_by_key[protocol_name])
        return list(getattr(protocol, "_vref_interface_methods", []))

    def _class_chain(self, cls: HirClass | None) -> list[HirClass]:
        if cls is None:
            return []
        chain = [cls]
        seen = {cls.name}
        current = cls
        while isinstance(getattr(current, "base_type", None), HirUnresolvedType):
            base_name = current.base_type.name
            if base_name in seen:
                break
            base = self._hir_class_map.get(base_name)
            if base is None:
                break
            chain.append(base)
            seen.add(base.name)
            current = base
        return chain

    def _vref_wrapper(self, actual_name: str, interface_method: HirFunction) -> ll.Value:
        actual_method = self._find_vref_actual_method(self._hir_class_map.get(actual_name), interface_method)
        uses_protocol_default = actual_method is None
        if uses_protocol_default:
            actual_method = self._protocol_default_for_interface_method(interface_method)
        if actual_method is None:
            actual_method = interface_method
        owner_name = self._method_owner_name(actual_method)
        real_name = actual_method.name if uses_protocol_default else self._method_symbol_name(owner_name, actual_method)
        real_fn = self._func_cache.get(real_name)
        if real_fn is None:
            raise TypeError(f"Cannot build vref wrapper for missing method {real_name}")

        wrapper_name = f"__cy_vref_wrap_{actual_name}_as_{self._method_owner_name(interface_method)}_{interface_method.name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing.bitcast(ll.PointerType(self._int8))

        fn_type = self._vref_wrapper_function_type(interface_method)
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
            typed_obj = self._builder.bitcast(obj, actual_self_type)
        args = [typed_obj]
        value_params = self._vref_wrapper_value_param_count(interface_method)
        for idx, arg in enumerate(wrapper.args[1:1 + value_params]):
            target_type = real_fn.function_type.args[idx + 1]
            args.append(self._coerce_value_to_type(arg, target_type))
        real_value_param_count = self._vref_wrapper_value_param_count(actual_method)
        if len(args) < 1 + real_value_param_count:
            missing_params = actual_method.params[len(args):1 + real_value_param_count]
            for param in missing_params:
                if param.default is None:
                    raise TypeError(f"Cannot build vref wrapper for {real_name}: missing argument {param.name}")
                args.append(self._constant_from_hir_expr(param.default, real_fn.function_type.args[len(args)]))
        args.extend(wrapper.args[1 + value_params:1 + value_params + 1])
        if isinstance(real_fn.function_type.return_type, ll.VoidType):
            self._builder.call(real_fn, args)
            self._builder.ret_void()
        else:
            result = self._builder.call(real_fn, args)
            result = self._coerce_value_to_type(result, fn_type.return_type)
            self._builder.ret(result)
        self._builder = saved_builder
        return wrapper.bitcast(ll.PointerType(self._int8))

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

    def _vref_wrapper_value_param_count(self, method: HirFunction) -> int:
        return max(len(method.params) - 1, 0) if method.params and method.params[0].name == "self" else len(method.params)

    def _find_vref_actual_method(self, actual_cls: HirClass | None, interface_method: HirFunction) -> HirFunction | None:
        if actual_cls is None:
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in reversed(self._class_chain(actual_cls)):
            if current.scope is None:
                continue
            overloads = current.scope.overloads.get(source)
            if overloads is not None:
                candidates.extend(overloads.funcs)
        for candidate in reversed(candidates):
            if self._method_accepts_interface_call(candidate, interface_method):
                return candidate
        return None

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
