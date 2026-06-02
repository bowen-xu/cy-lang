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
from cyc.mir.exception_abi import ExceptionStateSlots
from cyc.mir.ir import MirOperand, Opcode


class VrefCodegenMixin:
    """Codegen helpers for virtual reference tables and wrappers."""

    def _emit_vref_instr(self, instr) -> bool:
        if instr.opcode == Opcode.VREF_CONSTRUCT:
            self._emit_vref_construct(instr)
            return True
        if instr.opcode == Opcode.VREF_CALL:
            self._emit_vref_call(instr)
            return True
        return False

    def _emit_vref_construct(self, instr) -> None:
        obj = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        target_name = self._type_name(meta.get("target_type"))
        actual_name = self._type_name(meta.get("actual_type")) or target_name
        if target_name is None or actual_name is None:
            raise TypeError("vref construction requires class target and actual types")
        obj_ptr = self._coerce_value_to_type(obj, ll.PointerType(self._int8))
        vtable = self._vtable_pointer(target_name, actual_name)
        value = ll.Constant(self._vref_type, None)
        value = self._builder.insert_value(value, obj_ptr, 0, name=f"{instr.dest.name.strip('%')}_obj")
        value = self._builder.insert_value(value, vtable, 1, name=instr.dest.name.strip("%"))
        self._var_cache[instr.dest.name] = value

    def _emit_vref_call(self, instr) -> None:
        vref_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        if meta.get("extract_object"):
            obj_ptr = self._builder.extract_value(vref_value, 0, name=instr.dest.name.strip("%"))
            vtable_ptr = self._builder.extract_value(vref_value, 1, name="vref_cast_vtable")
            self._trap_if_null(obj_ptr, "null_vref_cast")
            self._trap_if_null(vtable_ptr, "null_vref_cast_table")
            expected_type_id = meta.get("target_type_id")
            if expected_type_id is not None:
                vtable = self._builder.load(vtable_ptr, name="vref_cast_table_value")
                actual_type_id = self._builder.extract_value(vtable, 2, name="vref_cast_type_id")
                is_match = self._builder.icmp_unsigned(
                    "==",
                    actual_type_id,
                    ll.Constant(self._int64, int(expected_type_id)),
                    name="vref_cast_type_match",
                )
                self._trap_if_false(is_match, "bad_vref_cast")
            target_type = self._llvm_type(instr.dest.type)
            self._var_cache[instr.dest.name] = self._coerce_value_to_type(obj_ptr, target_type)
            return

        method = meta.get("method")
        call_args = meta.get("args", [])
        exception_state = meta.get("exception_state")
        if not isinstance(method, HirFunction):
            raise TypeError("vref call requires resolved method metadata")
        method_index = self._vref_method_index(method)
        obj_ptr = self._builder.extract_value(vref_value, 0, name="vref_obj")
        vtable_ptr = self._builder.extract_value(vref_value, 1, name="vref_vtable")
        self._trap_if_null(obj_ptr, "null_vref_obj")
        self._trap_if_null(vtable_ptr, "null_vref_table")
        slots_ptr = self._builder.extract_value(self._builder.load(vtable_ptr, name="vtable"), 0, name="vref_slots")
        slot = self._builder.gep(slots_ptr, [ll.Constant(self._int32, method_index)], name="vref_slot")
        erased_fn = self._builder.load(slot, name="vref_fn_erased")
        owner_name = self._method_owner_name(method)
        concrete_fn_type = self._vref_wrapper_function_type(owner_name, method)
        fn = self._builder.bitcast(erased_fn, ll.PointerType(concrete_fn_type), name="vref_fn")
        args = [obj_ptr]
        for idx, arg_var in enumerate(call_args):
            arg = self._get_operand(MirOperand(kind="var", value=arg_var))
            if idx + 1 < len(concrete_fn_type.args):
                arg = self._coerce_value_to_type(arg, concrete_fn_type.args[idx + 1])
            args.append(arg)
        if isinstance(exception_state, ExceptionStateSlots):
            args.extend(self._exception_state_operands(exception_state, concrete_fn_type, len(args)))
        else:
            args.extend(self._local_exception_state_args())
        if isinstance(concrete_fn_type.return_type, ll.VoidType):
            self._builder.call(fn, args)
        else:
            result = self._builder.call(fn, args, name=instr.dest.name.strip("%"))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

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
                        if (member.source_name or member.name) not in {"__init__", "__del__"}:
                            methods.append(member)
            else:
                for member in current.members:
                    if isinstance(member, HirFunction) and (member.source_name or member.name) not in {"__init__", "__del__"}:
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
                ll.Constant(self._int64, self._static_class_type_id(actual_name)),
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
        args.extend(wrapper.args[1 + value_params:1 + value_params + 2])
        if isinstance(real_fn.function_type.return_type, ll.VoidType):
            self._builder.call(real_fn, args)
            self._builder.ret_void()
        else:
            result = self._builder.call(real_fn, args)
            result = self._coerce_value_to_type(result, fn_type.return_type)
            self._builder.ret(result)
        self._builder = saved_builder
        return wrapper.bitcast(ll.PointerType(self._int8))

    def _needs_exception_state_tail(self, fn: ll.Function, arg_count: int) -> bool:
        params = fn.function_type.args
        if len(params) - arg_count != 2:
            return False
        return all(
            isinstance(param, ll.PointerType) and param.pointee == self._int64
            for param in params[-2:]
        )

    def _local_exception_state_args(self) -> list[ll.Value]:
        flag = self._builder.alloca(self._int64, name="vref_exc_flag")
        exc_type = self._builder.alloca(self._int64, name="vref_exc_type")
        self._builder.store(ll.Constant(self._int64, 0), flag)
        self._builder.store(ll.Constant(self._int64, 0), exc_type)
        return [flag, exc_type]

    def _vref_wrapper_function_type(self, owner_name: str, method: HirFunction) -> ll.FunctionType:
        ret_type = self._llvm_type(method.return_type) if method.return_type is not None else self._void
        params = [ll.PointerType(self._int8)]
        for param in method.params[1:]:
            params.append(self._llvm_type(param.type_annotation))
        params.extend([ll.PointerType(self._int64), ll.PointerType(self._int64)])
        return ll.FunctionType(ret_type, params)

    def _vref_wrapper_value_param_count(self, method: HirFunction) -> int:
        return max(len(method.params) - 1, 0) if method.params and method.params[0].name == "self" else len(method.params)

    def _exception_state_operands(self, state: ExceptionStateSlots, fn_type: ll.FunctionType, arg_count: int) -> list[ll.Value]:
        return [
            self._coerce_value_to_type(self._get_operand(MirOperand(kind="var", value=state.flag)), fn_type.args[arg_count]),
            self._coerce_value_to_type(self._get_operand(MirOperand(kind="var", value=state.type_id)), fn_type.args[arg_count + 1]),
        ]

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
