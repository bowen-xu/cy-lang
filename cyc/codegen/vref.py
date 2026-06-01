"""LLVM lowering helpers for Cy ``vref[T]`` values."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import (
    HirClass,
    HirCrefType,
    HirFunction,
    HirLiteral,
    HirRefType,
    HirUnresolvedType,
    HirVrefType,
)


class VrefCodegenMixin:
    """Codegen helpers for virtual reference tables and wrappers."""

    def _method_owner_name(self, method: HirFunction) -> str:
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
        methods = self._vref_interface_methods(cls)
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
                        if (member.source_name or member.name) != "__init__":
                            methods.append(member)
            else:
                for member in current.members:
                    if isinstance(member, HirFunction) and (member.source_name or member.name) != "__init__":
                        methods.append(member)
        return methods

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

    def _vtable_pointer(self, target_name: str, actual_name: str) -> ll.Value:
        target = self._hir_class_map.get(target_name)
        if target is None:
            raise TypeError(f"Unknown vref target class {target_name}")
        methods = self._vref_interface_methods(target)
        entries = [
            self._vref_wrapper(actual_name, method)
            for method in methods
        ]
        array_type = ll.ArrayType(self._vfn_ptr_type, len(entries) or 1)
        global_name = f"__cy_vtable_{actual_name}_as_{target_name}"
        slots_name = f"{global_name}_slots"
        existing = self._llvm_module.globals.get(global_name)
        if existing is None:
            slots_initializer = ll.Constant(array_type, entries or [ll.Constant(self._vfn_ptr_type, None)])
            slots = ll.GlobalVariable(self._llvm_module, array_type, name=slots_name)
            slots.linkage = "internal"
            slots.global_constant = True
            slots.initializer = slots_initializer

            zero = ll.Constant(self._int32, 0)
            slots_ptr = slots.gep([zero, zero])
            initializer = ll.Constant(self._vtable_type, [
                slots_ptr,
                ll.Constant(self._int64, len(entries)),
            ])
            existing = ll.GlobalVariable(self._llvm_module, self._vtable_type, name=global_name)
            existing.linkage = "internal"
            existing.global_constant = True
            existing.initializer = initializer
        return existing

    def _vref_wrapper(self, actual_name: str, interface_method: HirFunction) -> ll.Value:
        actual_method = self._find_vref_actual_method(self._hir_class_map.get(actual_name), interface_method) or interface_method
        owner_name = self._method_owner_name(actual_method)
        real_name = self._method_symbol_name(owner_name, actual_method)
        real_fn = self._func_cache.get(real_name)
        if real_fn is None:
            raise TypeError(f"Cannot build vref wrapper for missing method {real_name}")

        wrapper_name = f"__cy_vref_wrap_{actual_name}_as_{self._method_owner_name(interface_method)}_{interface_method.name}"
        existing = self._func_cache.get(wrapper_name)
        if existing is not None:
            return existing.bitcast(ll.PointerType(self._int8))

        fn_type = self._vref_wrapper_function_type(self._method_owner_name(interface_method), interface_method)
        wrapper = ll.Function(self._llvm_module, fn_type, wrapper_name)
        wrapper.linkage = "internal"
        self._func_cache[wrapper_name] = wrapper

        saved_builder = self._builder
        block = wrapper.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        obj = wrapper.args[0]
        obj.name = "obj"
        actual_self_type = real_fn.function_type.args[0]
        typed_obj = self._builder.bitcast(obj, actual_self_type)
        args = [typed_obj]
        for idx, arg in enumerate(wrapper.args[1:]):
            target_type = real_fn.function_type.args[idx + 1]
            args.append(self._coerce_value_to_type(arg, target_type))
        if len(args) < len(real_fn.function_type.args):
            missing_params = actual_method.params[len(args):]
            for param in missing_params:
                if param.default is None:
                    raise TypeError(f"Cannot build vref wrapper for {real_name}: missing argument {param.name}")
                args.append(self._constant_from_hir_expr(param.default, real_fn.function_type.args[len(args)]))
        if isinstance(real_fn.function_type.return_type, ll.VoidType):
            self._builder.call(real_fn, args)
            self._builder.ret_void()
        else:
            result = self._builder.call(real_fn, args)
            result = self._coerce_value_to_type(result, fn_type.return_type)
            self._builder.ret(result)
        self._builder = saved_builder
        return wrapper.bitcast(ll.PointerType(self._int8))

    def _vref_wrapper_function_type(self, owner_name: str, method: HirFunction) -> ll.FunctionType:
        ret_type = self._llvm_type(method.return_type) if method.return_type is not None else self._void
        params = [ll.PointerType(self._int8)]
        for param in method.params[1:]:
            params.append(self._llvm_type(param.type_annotation))
        return ll.FunctionType(ret_type, params)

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

    def _find_method(self, cls: HirClass | None, source_name: str) -> HirFunction | None:
        for current in self._class_chain(cls):
            for member in current.members:
                if isinstance(member, HirFunction) and (member.source_name or member.name) == source_name:
                    return member
        return None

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
