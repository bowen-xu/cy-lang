"""LLVM lowering helpers for function calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirFuncType, HirFunction, HirRefType
from cyc.mir.ir import MirOperand, MirVar, Opcode


class CallCodegenMixin:
    """Emit direct Cy, support runtime, and grounded builtin calls."""

    def _emit_call_instr(self, instr) -> bool:
        if instr.opcode == Opcode.CALLABLE_COPY:
            self._emit_callable_copy(instr)
            return True
        if instr.opcode == Opcode.CALLABLE_FREE:
            self._emit_callable_free(instr)
            return True
        if instr.opcode != Opcode.CALL:
            return False

        func_name = self._call_target_name(instr)
        args_raw = instr.rhs.value if isinstance(instr.rhs.value, list) else []

        if func_name == "_print":
            self._emit_print_call(args_raw)
            return True

        if func_name == "_str_literal":
            self._emit_str_literal_call(instr, args_raw)
            return True

        if func_name == "_function_ptr":
            self._emit_function_ptr_value(instr, args_raw)
            return True

        if func_name == "_closure_value":
            self._emit_closure_value(instr, args_raw)
            return True

        if instr.lhs.kind == "var":
            self._emit_indirect_function_call(instr, args_raw)
            return True

        grounded = self._grounding.function(func_name)
        if grounded:
            self._emit_grounded_call(instr, grounded, args_raw)
            return True

        support_fn = self._llvm_module.globals.get(func_name)
        if isinstance(support_fn, ll.Function):
            self._emit_llvm_function_call(instr, support_fn, args_raw)
            return True

        callee = self._func_cache.get(func_name)
        if callee is not None:
            self._emit_llvm_function_call(instr, callee, args_raw)
            return True

        raise NameError(f"Unknown function during LLVM codegen: {func_name}")

    def _call_target_name(self, instr) -> str:
        if instr.lhs.kind == "var":
            return "__indirect_function"
        if isinstance(instr.lhs.value, str):
            func_name = instr.lhs.value
        elif hasattr(instr.lhs.value, "name"):
            func_name = instr.lhs.value.name
        else:
            func_name = None
        if not func_name:
            raise NameError(f"Cannot resolve callee for CALL instruction: {instr}")
        return func_name

    def _emit_print_call(self, args_raw: list) -> None:
        if len(args_raw) != 1 or not isinstance(args_raw[0], MirVar):
            raise TypeError("_print expects exactly one str value")
        str_val = self._get_operand(MirOperand(kind="var", value=args_raw[0]))
        fn = self._llvm_module.get_global("_print")
        if fn:
            self._builder.call(fn, [str_val])

    def _emit_str_literal_call(self, instr, args_raw: list) -> None:
        data = args_raw[0] if args_raw and isinstance(args_raw[0], bytes) else b""
        arr_type = ll.ArrayType(self._int8, len(data))
        idx = len(self._global_strs)
        gs = ll.GlobalVariable(self._llvm_module, arr_type, name=f"str_{idx}")
        self._global_strs.append(gs)
        gs.initializer = ll.Constant(arr_type, bytearray(data))
        gs.global_constant = True
        gs.linkage = "internal"
        zero = ll.Constant(self._int32, 0)
        ptr = self._builder.gep(gs, [zero, zero])
        value = ll.Constant(self._str_llvm_type, None)
        value = self._builder.insert_value(value, ptr, 0, name="str_ptr")
        value = self._builder.insert_value(value, ll.Constant(self._int64, len(data)), 1, name="str_val")
        self._bind_mir_var(instr.dest, value)

    def _emit_str_len(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        length = self._builder.extract_value(value, 1, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, length)

    def _emit_grounded_call(self, instr, grounded, args_raw: list) -> None:
        ll_args = []
        for arg in args_raw:
            if isinstance(arg, MirOperand):
                ll_args.append(self._get_operand(arg))
            elif isinstance(arg, MirVar):
                ll_args.append(self._get_operand(MirOperand(kind="var", value=arg)))
        fn = self._llvm_module.get_global(grounded.c_symbol or grounded.name)
        if fn:
            result = self._builder.call(fn, ll_args, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)

    def _emit_llvm_function_call(self, instr, fn: ll.Function, args_raw: list) -> None:
        args = []
        for idx, arg in enumerate(args_raw):
            if isinstance(arg, MirVar):
                value = self._get_operand(MirOperand(kind="var", value=arg))
                if isinstance(getattr(arg, "type", None), HirFuncType):
                    value = self._emit_callable_copy_value(value, arg.type)
            else:
                value = self._get_operand(arg)
            if idx < len(fn.function_type.args):
                value = self._coerce_value_to_type(value, fn.function_type.args[idx])
            args.append(value)
        if isinstance(fn.function_type.return_type, ll.VoidType):
            self._builder.call(fn, args)
        else:
            result = self._builder.call(fn, args, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)
            if isinstance(getattr(instr.dest, "type", None), HirFuncType):
                instr.dest._callable_env_owned = True

    def _emit_function_ptr_value(self, instr, args_raw: list) -> None:
        if not args_raw:
            raise TypeError("_function_ptr expects a HirFunction target")
        fn_name = args_raw[0]
        hir_func = args_raw[1] if len(args_raw) > 1 else None
        target_type = instr.dest.type
        if not isinstance(target_type, HirFuncType):
            raise TypeError("_function_ptr destination must be callable type")
        thunk = self._callable_thunk(fn_name, hir_func, target_type)
        callable_type = self._llvm_type(target_type)
        value = ll.Constant(callable_type, None)
        value = self._builder.insert_value(value, thunk, 0, name=f"{instr.dest.name.strip('%')}_code")
        value = self._builder.insert_value(value, ll.Constant(ll.PointerType(self._int8), None), 1, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, value)

    def _emit_closure_value(self, instr, args_raw: list) -> None:
        if len(args_raw) < 2:
            raise TypeError("_closure_value expects a function target and HirFunction metadata")
        fn_name = args_raw[0]
        hir_func = args_raw[1]
        if not isinstance(hir_func, HirFunction):
            raise TypeError("_closure_value expects HirFunction metadata")
        target_type = instr.dest.type
        if not isinstance(target_type, HirFuncType):
            raise TypeError("_closure_value destination must be callable type")
        captured_values = [
            self._get_operand(MirOperand(kind="var", value=arg)) if isinstance(arg, MirVar) else self._get_operand(arg)
            for arg in args_raw[2:]
        ]
        env_ptr = self._allocate_closure_env(hir_func, captured_values)
        thunk = self._callable_thunk(fn_name, hir_func, target_type)
        callable_type = self._llvm_type(target_type)
        value = ll.Constant(callable_type, None)
        value = self._builder.insert_value(value, thunk, 0, name=f"{instr.dest.name.strip('%')}_code")
        value = self._builder.insert_value(value, env_ptr, 1, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, value)
        instr.dest._callable_env_owned = bool(captured_values)

    def _callable_thunk(self, fn_name: str, hir_func, func_type: HirFuncType) -> ll.Value:
        thunk_name = f"__cy_callable_thunk_{fn_name}"
        existing = self._func_cache.get(thunk_name)
        if existing is not None:
            return existing
        real_fn = self._func_cache.get(fn_name) or self._llvm_module.globals.get(fn_name)
        if not isinstance(real_fn, ll.Function):
            raise NameError(f"Unknown function for function value: {fn_name}")
        thunk_type = self._llvm_function_type(func_type)
        thunk = ll.Function(self._llvm_module, thunk_type, thunk_name)
        thunk.linkage = "internal"
        self._func_cache[thunk_name] = thunk

        saved_builder = self._builder
        block = thunk.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        env = thunk.args[0]
        env.name = "env"
        real_args = []
        user_arg_count = len(func_type.params)
        for idx, arg in enumerate(thunk.args[1:1 + user_arg_count]):
            if idx < len(real_fn.function_type.args):
                real_args.append(self._coerce_value_to_type(arg, real_fn.function_type.args[idx]))
        capture_types = self._closure_capture_types(hir_func)
        if capture_types:
            env_typed = self._builder.bitcast(env, ll.PointerType(self._closure_env_type(capture_types)), name="env_typed")
            zero = ll.Constant(self._int32, 0)
            for idx, capture_type in enumerate(capture_types):
                slot = self._builder.gep(env_typed, [zero, ll.Constant(self._int32, idx + 2)], name=f"capture_{idx}_ptr")
                captured = self._builder.load(slot, name=f"capture_{idx}")
                param_idx = len(real_args)
                if param_idx < len(real_fn.function_type.args):
                    captured = self._coerce_value_to_type(captured, real_fn.function_type.args[param_idx])
                real_args.append(captured)
        for arg in thunk.args[1 + user_arg_count:]:
            param_idx = len(real_args)
            if param_idx < len(real_fn.function_type.args):
                arg = self._coerce_value_to_type(arg, real_fn.function_type.args[param_idx])
            real_args.append(arg)
        result = self._builder.call(real_fn, real_args)
        if isinstance(thunk_type.return_type, ll.VoidType):
            self._builder.ret_void()
        else:
            self._builder.ret(self._coerce_value_to_type(result, thunk_type.return_type))
        self._builder = saved_builder
        return thunk

    def _closure_capture_types(self, hir_func) -> list[ll.Type]:
        if not isinstance(hir_func, HirFunction):
            return []
        types = []
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for captured in getattr(hir_func, "captured_vars", []):
            captured_type = captured.type_annotation or captured.resolved_type
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            types.append(self._llvm_type(captured_type))
        return types

    def _closure_env_type(self, capture_types: list[ll.Type]) -> ll.Type:
        return ll.LiteralStructType([ll.PointerType(self._int8), ll.PointerType(self._int8), *capture_types])

    def _allocate_closure_env(self, hir_func: HirFunction, captured_values: list[ll.Value]) -> ll.Value:
        capture_types = self._closure_capture_types(hir_func)
        if not capture_types:
            return ll.Constant(ll.PointerType(self._int8), None)
        env_type = self._closure_env_type(capture_types)
        env_size = self._abi_sizeof(env_type)
        raw = self._builder.call(
            self._llvm_module.get_global("cy_alloc"),
            [ll.Constant(self._int64, env_size), ll.Constant(self._int64, 8)],
            name="closure_env_raw",
        )
        env = self._builder.bitcast(raw, ll.PointerType(env_type), name="closure_env")
        zero = ll.Constant(self._int32, 0)
        copy_slot = self._builder.gep(env, [zero, ll.Constant(self._int32, 0)], name="closure_copy_fn")
        copy_fn = self._closure_capture_copy_fn(hir_func, capture_types)
        copy_value = self._builder.bitcast(copy_fn, ll.PointerType(self._int8), name="closure_copy_fn_ptr")
        self._builder.store(copy_value, copy_slot)
        release_slot = self._builder.gep(env, [zero, ll.Constant(self._int32, 1)], name="closure_release_fn")
        release_fn = self._closure_capture_release_fn(hir_func, capture_types)
        if release_fn is None:
            release_value = ll.Constant(ll.PointerType(self._int8), None)
        else:
            release_value = self._builder.bitcast(release_fn, ll.PointerType(self._int8), name="closure_release_fn_ptr")
        self._builder.store(release_value, release_slot)
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for idx, value in enumerate(captured_values):
            slot = self._builder.gep(env, [zero, ll.Constant(self._int32, idx + 2)], name=f"closure_capture_{idx}")
            captured_decl = hir_func.captured_vars[idx] if idx < len(getattr(hir_func, "captured_vars", [])) else None
            if captured_decl is not None and id(captured_decl) not in by_ref_ids and isinstance(captured_decl.resolved_type, HirFuncType):
                value = self._emit_callable_copy_value(value, captured_decl.resolved_type)
            self._builder.store(self._coerce_value_to_type(value, capture_types[idx]), slot)
        return raw

    def _emit_callable_copy_value(self, callable_value: ll.Value, callable_type: HirFuncType | None = None) -> ll.Value:
        if isinstance(callable_type, HirFuncType):
            callable_value = self._coerce_value_to_type(callable_value, self._llvm_type(callable_type))
        env_ptr = self._builder.extract_value(callable_value, 1, name="callable_copy_env")
        is_null = self._builder.icmp_unsigned("==", env_ptr, ll.Constant(env_ptr.type, None), name="callable_copy_is_null")
        current = self._builder.block
        copy_block = current.function.append_basic_block("callable_copy")
        done = current.function.append_basic_block("callable_copy_done")
        self._builder.cbranch(is_null, done, copy_block)

        self._builder.position_at_end(copy_block)
        copied_env = self._emit_closure_env_copy(env_ptr, "callable_copy")
        self._builder.branch(done)
        copy_end = self._builder.block

        self._builder.position_at_end(done)
        phi = self._builder.phi(env_ptr.type, name="callable_copied_env")
        phi.add_incoming(env_ptr, current)
        phi.add_incoming(copied_env, copy_end)
        return self._builder.insert_value(callable_value, phi, 1, name="callable_copy_value")

    def _emit_indirect_function_call(self, instr, args_raw: list) -> None:
        callable_value = self._get_operand(instr.lhs)
        func_type = instr.lhs.type
        if not isinstance(func_type, HirFuncType):
            raise TypeError("indirect function call requires callable type")
        callable_value = self._coerce_value_to_type(callable_value, self._llvm_type(func_type))
        fn_ptr = self._builder.extract_value(callable_value, 0, name="callable_code")
        env_ptr = self._builder.extract_value(callable_value, 1, name="callable_env")
        args = []
        pointee = getattr(fn_ptr.type, "pointee", None)
        arg_types = list(getattr(pointee, "args", [])) if isinstance(pointee, ll.FunctionType) else []
        args.append(env_ptr)
        for idx, arg in enumerate(args_raw):
            value = self._get_operand(MirOperand(kind="var", value=arg)) if isinstance(arg, MirVar) else self._get_operand(arg)
            arg_idx = idx + 1
            if arg_idx < len(arg_types):
                value = self._coerce_value_to_type(value, arg_types[arg_idx])
            args.append(value)
        ret_type = getattr(pointee, "return_type", None)
        if isinstance(ret_type, ll.VoidType):
            self._builder.call(fn_ptr, args)
        else:
            result = self._builder.call(fn_ptr, args, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)
            if isinstance(getattr(instr.dest, "type", None), HirFuncType):
                instr.dest._callable_env_owned = True

    def _emit_callable_free(self, instr) -> None:
        callable_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        callable_type = meta.get("type") or getattr(instr.lhs, "type", None)
        self._emit_callable_free_value(callable_value, callable_type)

    def _emit_callable_copy(self, instr) -> None:
        callable_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        callable_type = meta.get("type") or getattr(instr.lhs, "type", None)
        copied = self._emit_callable_copy_value(callable_value, callable_type)
        self._bind_mir_var(instr.dest, copied)
        instr.dest._callable_env_owned = isinstance(callable_type, HirFuncType)

    def _emit_callable_free_value(self, callable_value: ll.Value, callable_type=None) -> None:
        if isinstance(callable_type, HirFuncType):
            callable_value = self._coerce_value_to_type(callable_value, self._llvm_type(callable_type))
        env_ptr = self._builder.extract_value(callable_value, 1, name="callable_free_env")
        self._emit_closure_env_destroy(env_ptr, "callable_free")

    def _emit_closure_env_copy(self, env_ptr: ll.Value, name: str) -> ll.Value:
        header_type = ll.LiteralStructType([ll.PointerType(self._int8), ll.PointerType(self._int8)])
        header = self._builder.bitcast(env_ptr, ll.PointerType(header_type), name=f"{name}_copy_header")
        copy_slot = self._builder.gep(header, [ll.Constant(self._int32, 0), ll.Constant(self._int32, 0)], name=f"{name}_copy_slot")
        copy_raw = self._builder.load(copy_slot, name=f"{name}_copy_raw")
        copy_type = ll.FunctionType(ll.PointerType(self._int8), [ll.PointerType(self._int8)])
        copy_fn = self._builder.bitcast(copy_raw, ll.PointerType(copy_type), name=f"{name}_copy_fn")
        return self._builder.call(copy_fn, [env_ptr], name=f"{name}_env")

    def _emit_closure_env_destroy(self, env_ptr: ll.Value, name: str) -> None:
        is_null = self._builder.icmp_unsigned("==", env_ptr, ll.Constant(env_ptr.type, None), name="callable_free_is_null")
        current = self._builder.block
        done = current.function.append_basic_block(f"{name}_done")
        destroy_block = current.function.append_basic_block(name)
        self._builder.cbranch(is_null, done, destroy_block)

        self._builder.position_at_end(destroy_block)
        self._emit_closure_env_release_callback(env_ptr, name)
        self._builder.call(self._llvm_module.get_global("cy_dealloc"), [env_ptr])
        self._builder.branch(done)
        self._builder.position_at_end(done)

    def _emit_closure_env_release_callback(self, env_ptr: ll.Value, name: str) -> None:
        header_type = ll.LiteralStructType([ll.PointerType(self._int8), ll.PointerType(self._int8)])
        header = self._builder.bitcast(env_ptr, ll.PointerType(header_type), name=f"{name}_release_header")
        release_slot = self._builder.gep(header, [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)], name=f"{name}_release_slot")
        release_raw = self._builder.load(release_slot, name=f"{name}_release_raw")
        is_null = self._builder.icmp_unsigned("==", release_raw, ll.Constant(release_raw.type, None), name=f"{name}_release_is_null")
        current = self._builder.block
        call_block = current.function.append_basic_block(f"{name}_release_call")
        done = current.function.append_basic_block(f"{name}_release_done")
        self._builder.cbranch(is_null, done, call_block)

        self._builder.position_at_end(call_block)
        release_type = ll.FunctionType(self._void, [ll.PointerType(self._int8)])
        release_fn = self._builder.bitcast(release_raw, ll.PointerType(release_type), name=f"{name}_release_fn")
        self._builder.call(release_fn, [env_ptr])
        self._builder.branch(done)
        self._builder.position_at_end(done)

    def _closure_capture_release_fn(self, hir_func: HirFunction, capture_types: list[ll.Type]):
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        releasable_captures = [
            captured
            for captured in getattr(hir_func, "captured_vars", [])
            if id(captured) not in by_ref_ids and isinstance(captured.resolved_type, HirFuncType)
        ]
        if not releasable_captures:
            return None
        releasable_ids = {id(captured) for captured in releasable_captures}
        fn_name = f"__cy_closure_release_{hir_func.name}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return existing
        fn_type = ll.FunctionType(self._void, [ll.PointerType(self._int8)])
        fn = ll.Function(self._llvm_module, fn_type, fn_name)
        fn.linkage = "internal"
        self._func_cache[fn_name] = fn

        saved_builder = self._builder
        block = fn.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        env_ptr = fn.args[0]
        env_ptr.name = "env"
        env_typed = self._builder.bitcast(env_ptr, ll.PointerType(self._closure_env_type(capture_types)), name="env_typed")
        zero = ll.Constant(self._int32, 0)
        for idx, captured_decl in enumerate(getattr(hir_func, "captured_vars", [])):
            if id(captured_decl) not in releasable_ids:
                continue
            slot = self._builder.gep(env_typed, [zero, ll.Constant(self._int32, idx + 2)], name="callable_capture_slot")
            captured = self._builder.load(slot, name="callable_capture_value")
            self._emit_callable_free_value(captured, captured_decl.resolved_type)
        if not self._builder.block.is_terminated:
            self._builder.ret_void()
        self._builder = saved_builder
        return fn

    def _closure_capture_copy_fn(self, hir_func: HirFunction, capture_types: list[ll.Type]):
        fn_name = f"__cy_closure_copy_{hir_func.name}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return existing
        i8_ptr = ll.PointerType(self._int8)
        fn_type = ll.FunctionType(i8_ptr, [i8_ptr])
        fn = ll.Function(self._llvm_module, fn_type, fn_name)
        fn.linkage = "internal"
        self._func_cache[fn_name] = fn

        saved_builder = self._builder
        block = fn.append_basic_block("entry")
        self._builder = ll.IRBuilder(block)
        env_ptr = fn.args[0]
        env_ptr.name = "env"
        env_type = self._closure_env_type(capture_types)
        size = self._abi_sizeof(env_type)
        raw = self._builder.call(
            self._llvm_module.get_global("cy_alloc"),
            [ll.Constant(self._int64, size), ll.Constant(self._int64, 8)],
            name="closure_env_copy_raw",
        )
        src = self._builder.bitcast(env_ptr, ll.PointerType(env_type), name="closure_env_copy_src")
        dst = self._builder.bitcast(raw, ll.PointerType(env_type), name="closure_env_copy_dst")
        zero = ll.Constant(self._int32, 0)
        by_ref_ids = {id(captured) for captured in getattr(hir_func, "captured_by_ref", [])}
        for idx, captured_decl in enumerate(getattr(hir_func, "captured_vars", [])):
            slot = self._builder.gep(src, [zero, ll.Constant(self._int32, idx + 2)], name="closure_copy_src_slot")
            captured = self._builder.load(slot, name="closure_copy_capture")
            if id(captured_decl) not in by_ref_ids and isinstance(captured_decl.resolved_type, HirFuncType):
                captured = self._emit_callable_copy_value(captured, captured_decl.resolved_type)
            dst_slot = self._builder.gep(dst, [zero, ll.Constant(self._int32, idx + 2)], name="closure_copy_dst_slot")
            self._builder.store(self._coerce_value_to_type(captured, capture_types[idx]), dst_slot)
        copy_slot = self._builder.gep(dst, [zero, ll.Constant(self._int32, 0)], name="closure_copy_copy_fn")
        self._builder.store(self._builder.bitcast(fn, i8_ptr, name="closure_copy_copy_fn_ptr"), copy_slot)
        release_slot = self._builder.gep(dst, [zero, ll.Constant(self._int32, 1)], name="closure_copy_release_fn")
        release_fn = self._closure_capture_release_fn(hir_func, capture_types)
        release_value = ll.Constant(i8_ptr, None) if release_fn is None else self._builder.bitcast(release_fn, i8_ptr, name="closure_copy_release_fn_ptr")
        self._builder.store(release_value, release_slot)
        self._builder.ret(raw)
        self._builder = saved_builder
        return fn
