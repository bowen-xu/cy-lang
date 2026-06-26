"""LLVM codegen helpers for MIR zero-cost EH prototypes."""

from __future__ import annotations

import re

from cyc.eh_abi import (
    EH_BEGIN_CATCH_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL,
    EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL,
    EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL,
    EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL,
    EH_END_CATCH_SYMBOL,
    EH_RETHROW_SYMBOL,
    EH_THROW_SYMBOL,
    eh_typeinfo_symbol,
)
from cyc.mir.exception_abi import EXCEPTION_OBJECT_FIELDS
from cyc.hir.nodes import HirArrayType, HirDictType, HirFuncType, HirListType, HirSetType, HirTupleType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.eh import (
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchDispatchTerminator,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEndCatchInstr,
    MirInvokeTerminator,
    MirLandingPad,
    MirRethrowTerminator,
    MirResumeTerminator,
    MirThrowTerminator,
)
from cyc.mir.ir import MirFunction


class EHCodegenMixin:
    """Emit the small subset of LLVM EH IR currently modeled in MIR."""

    def _eh_landingpad_type(self):
        return self._struct_type([self._ptr_to(self._int8), self._int32])

    def _declare_eh_personality(self, name: str):
        existing = self._find_global(name)
        if self._is_function_value(existing):
            return existing
        i8_ptr = self._ptr_to(self._int8)
        return self._create_function(
            name,
            self._int32,
            [
                self._int32,
                self._int32,
                self._int64,
                i8_ptr,
                i8_ptr,
            ],
        )

    def _translate_eh_terminator(self, terminator) -> bool:
        if isinstance(terminator, MirCatchDispatchTerminator):
            self._emit_catch_dispatch(terminator)
            return True
        if isinstance(terminator, MirThrowTerminator):
            self._emit_throw_invoke(terminator)
            return True
        if isinstance(terminator, MirRethrowTerminator):
            self._emit_rethrow_invoke(terminator)
            return True
        if not isinstance(terminator, MirInvokeTerminator):
            return False
        callee, fn_type, leading_args = self._resolve_invoke_callee(terminator)
        callable_type = None
        callee_mir_func = None
        if terminator.callee.kind == "var":
            callee_var = terminator.callee.value
            if isinstance(getattr(callee_var, "type", None), HirFuncType):
                callable_type = callee_var.type
        elif terminator.callee.kind == "const":
            callee_mir_func = getattr(self, "_mir_function_cache", {}).get(terminator.callee.value)
        args = [*leading_args]
        fn_arg_types = self._function_type_arg_types(fn_type)
        for index, arg in enumerate(terminator.args):
            target_index = len(args)
            target_type = fn_arg_types[target_index] if target_index < len(fn_arg_types) else None
            args.append(self._get_invoke_arg(arg, target_type=target_type))
        coerced_args = []
        for idx, arg in enumerate(args):
            target_hir_type = None
            callable_arg_index = idx - len(leading_args)
            if (
                callable_type is not None
                and 0 <= callable_arg_index < len(callable_type.params)
            ):
                target_hir_type = callable_type.params[callable_arg_index]
            elif callee_mir_func is not None and idx < len(callee_mir_func.params):
                target_hir_type = callee_mir_func.params[idx].type
            coerced_args.append(
                self._coerce_value_to_type(
                    arg,
                    fn_arg_types[idx],
                    target_unsigned=self._is_unsigned_type(target_hir_type),
                )
            )
        normal_bb = self._block_cache[terminator.normal_label]
        unwind_bb = self._block_cache[terminator.unwind_label]
        result = self._invoke(
            callee,
            coerced_args,
            normal_bb,
            unwind_bb,
            name=terminator.dest.name.strip("%") if terminator.dest is not None else "",
        )
        if terminator.dest is not None:
            self._bind_mir_var(terminator.dest, result)
            self._mark_unsigned(result, terminator.dest.type)
        return True

    def _emit_throw_invoke(self, terminator: MirThrowTerminator) -> None:
        throw = self._get_global(EH_THROW_SYMBOL)
        exception_object = None
        if terminator.exception_object is not None:
            exception_object = self._lookup_mir_var(terminator.exception_object)
        if exception_object is None:
            exception_object = self._null(self._ptr_to(self._int8))
        elif exception_object.type != self._ptr_to(self._int8):
            exception_object = self._coerce_value_to_type(exception_object, self._ptr_to(self._int8))
        if terminator.unwind_label is None:
            self._call(throw, [exception_object])
            self._unreachable()
            return
        normal_bb = self._block_cache[terminator.normal_label] if terminator.normal_label else None
        if normal_bb is None:
            normal_bb = self._append_basic_block(self._current_function(), "throw_unreachable")
        unwind_bb = self._block_cache[terminator.unwind_label]
        self._invoke(throw, [exception_object], normal_bb, unwind_bb)
        self._builder = self._ir_builder_at(normal_bb)
        if not self._block_is_terminated(normal_bb):
            self._unreachable()

    def _emit_rethrow_invoke(self, terminator: MirRethrowTerminator) -> None:
        rethrow = self._get_global(EH_RETHROW_SYMBOL)
        caught_exception = self._lookup_mir_var(terminator.caught_exception)
        if caught_exception.type != self._ptr_to(self._int8):
            caught_exception = self._coerce_value_to_type(caught_exception, self._ptr_to(self._int8))
        if terminator.unwind_label is None:
            self._call(rethrow, [caught_exception])
            self._unreachable()
            return
        normal_bb = self._block_cache[terminator.normal_label] if terminator.normal_label else None
        if normal_bb is None:
            normal_bb = self._append_basic_block(self._current_function(), "rethrow_unreachable")
        unwind_bb = self._block_cache[terminator.unwind_label]
        self._invoke(rethrow, [caught_exception], normal_bb, unwind_bb)
        self._builder = self._ir_builder_at(normal_bb)
        if not self._block_is_terminated(normal_bb):
            self._unreachable()

    def _emit_catch_dispatch(self, terminator: MirCatchDispatchTerminator) -> None:
        type_id = self._lookup_mir_var(terminator.type_id)
        if type_id.type != self._int64:
            type_id = self._coerce_value_to_type(type_id, self._int64)
        default_bb = self._block_cache[terminator.default_label]
        switch = self._switch(type_id, default_bb)
        seen: set[int] = set()
        for case_type_id, target_label in terminator.exact_type_cases():
            if case_type_id in seen:
                continue
            seen.add(case_type_id)
            switch.add_case(self._const_i64(case_type_id), self._block_cache[target_label])

    def _translate_eh_instr(self, instr) -> bool:
        if isinstance(instr, MirBeginCatchInstr):
            landing_value = self._lookup_mir_var(instr.landing_pad)
            caught = self._emit_begin_catch(landing_value)
            if instr.dest is not None:
                self._bind_mir_var(instr.dest, caught)
            return True
        if isinstance(instr, MirCaughtExceptionFieldInstr):
            caught_exception = self._lookup_mir_var(instr.caught_exception)
            field = self._emit_caught_exception_field(caught_exception, instr.field, instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, field)
            self._mark_unsigned(field, instr.dest.type)
            return True
        if isinstance(instr, MirBuildStrValueInstr):
            ptr = self._lookup_mir_var(instr.ptr)
            if ptr.type != self._ptr_to(self._int8):
                ptr = self._coerce_value_to_type(ptr, self._ptr_to(self._int8))
            length = self._lookup_mir_var(instr.length)
            if length.type != self._int64:
                length = self._coerce_value_to_type(length, self._int64)
            value = self._null(self._str_type)
            value = self._insert_value(value, ptr, 0, name=f"{instr.dest.name.strip('%')}_ptr")
            value = self._insert_value(value, length, 1, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, value)
            return True
        if isinstance(instr, MirEndCatchInstr):
            self._emit_end_catch()
            return True
        return False

    def _translate_eh_resume(self, terminator: MirResumeTerminator) -> bool:
        landing_value = self._lookup_mir_var(terminator.landing_pad)
        self._resume(landing_value)
        return True

    def _emit_begin_catch(self, landing_pad_value, name: str = "caught_exception"):
        exception_ptr = self._extract_value(landing_pad_value, 0, name=f"{name}_ptr")
        begin_catch = self._get_global(EH_BEGIN_CATCH_SYMBOL)
        return self._call(begin_catch, [exception_ptr], name=name)

    def _emit_end_catch(self) -> None:
        end_catch = self._get_global(EH_END_CATCH_SYMBOL)
        self._call(end_catch, [])

    def _emit_caught_exception_type_id(self, caught_exception, name: str = "caught_type_id"):
        reader = self._get_global(EH_CAUGHT_EXCEPTION_TYPE_ID_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_message_ptr(self, caught_exception, name: str = "caught_message_ptr"):
        reader = self._get_global(EH_CAUGHT_EXCEPTION_MESSAGE_PTR_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_message_len(self, caught_exception, name: str = "caught_message_len"):
        reader = self._get_global(EH_CAUGHT_EXCEPTION_MESSAGE_LEN_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_payload(self, caught_exception, name: str = "caught_payload"):
        reader = self._get_global(EH_CAUGHT_EXCEPTION_PAYLOAD_SYMBOL)
        return self._call(reader, [caught_exception], name=name)

    def _emit_caught_exception_field(
        self,
        caught_exception,
        field: MirCaughtExceptionField,
        name: str,
    ):
        if field == MirCaughtExceptionField.TYPE_ID:
            return self._emit_caught_exception_type_id(caught_exception, name)
        if field == MirCaughtExceptionField.MESSAGE_PTR:
            return self._emit_caught_exception_message_ptr(caught_exception, name)
        if field == MirCaughtExceptionField.MESSAGE_LEN:
            return self._emit_caught_exception_message_len(caught_exception, name)
        if field == MirCaughtExceptionField.PAYLOAD:
            return self._emit_caught_exception_payload(caught_exception, name)
        raise ValueError(f"Unsupported caught exception field: {field}")

    def _store_caught_exception_to_exception_state(
        self,
        exception_state,
        caught_exception,
        *,
        name: str,
    ) -> None:
        zero = self._const_i32(0)
        flag_slot = self._gep(
            exception_state,
            [zero, self._const_i32(0)],
            name=f"{name}_flag",
        )
        object_slot = self._gep(
            exception_state,
            [zero, self._const_i32(1)],
            name=f"{name}_object",
        )
        self._store(self._const_i64(1), flag_slot)

        type_id = self._emit_caught_exception_type_id(caught_exception, f"{name}_type_id")
        message_ptr = self._emit_caught_exception_message_ptr(caught_exception, f"{name}_message_ptr")
        message_len = self._emit_caught_exception_message_len(caught_exception, f"{name}_message_len")
        payload = self._emit_caught_exception_payload(caught_exception, f"{name}_payload")
        message = self._null(self._str_type)
        message = self._insert_value(message, message_ptr, 0, name=f"{name}_message_ptr_value")
        message = self._insert_value(message, message_len, 1, name=f"{name}_message")
        values = {
            "type_id": type_id,
            "message": message,
            "payload": payload,
        }
        for field in EXCEPTION_OBJECT_FIELDS:
            field_slot = self._gep(
                object_slot,
                [zero, self._const_i32(field.index)],
                name=f"{name}_object_{field.name}",
            )
            value = values[field.name]
            if value.type != field_slot.type.pointee:
                value = self._coerce_value_to_type(value, field_slot.type.pointee)
            self._store(value, field_slot)

    def _emit_throw(self, exception_object=None) -> None:
        throw = self._get_global(EH_THROW_SYMBOL)
        if exception_object is None:
            exception_object = self._null(self._ptr_to(self._int8))
        elif exception_object.type != self._ptr_to(self._int8):
            exception_object = self._coerce_value_to_type(exception_object, self._ptr_to(self._int8))
        self._call(throw, [exception_object])
        self._unreachable()

    def _emit_landing_pad(self, landing_pad: MirLandingPad):
        lp = self._landingpad(
            self._eh_landingpad_type(),
            name=landing_pad.result.name.strip("%") if landing_pad.result is not None else "lp",
            cleanup=landing_pad.cleanup,
        )
        for clause in landing_pad.catches:
            if clause.catches_all:
                lp.add_clause(self._catch_clause(self._null(self._ptr_to(self._int8))))
            elif clause.type_name:
                lp.add_clause(self._catch_clause(self._eh_typeinfo_pointer(clause.type_name)))
        if landing_pad.result is not None:
            self._bind_mir_var(landing_pad.result, lp)
        return lp

    def _eh_typeinfo_symbol(self, type_name: str) -> str:
        return eh_typeinfo_symbol(type_name)

    def _eh_typeinfo_pointer(self, type_name: str):
        symbol = self._eh_typeinfo_symbol(type_name)
        existing = self._find_global(symbol)
        if existing is None:
            existing = self._global_variable(symbol, self._int8)
            self._set_linkage(existing, "external")
        return existing

    def _function_value_type(self, callee):
        function_type = getattr(callee, "function_type", None)
        if function_type is not None:
            return function_type
        return self._fn_type(self._function_return_type(callee), self._function_arg_types(callee))

    def _resolve_invoke_callee(self, terminator: MirInvokeTerminator):
        if terminator.callee.kind == "var":
            callee = self._get_operand(terminator.callee)
            mir_var = terminator.callee.value
            if isinstance(getattr(mir_var, "type", None), HirFuncType):
                code = self._extract_value(callee, 0, name="invoke_callable_code")
                env = self._extract_value(callee, 1, name="invoke_callable_env")
                pointee = getattr(code.type, "pointee", None)
                if not self._is_function_type(pointee):
                    raise TypeError(f"Callable invoke code pointer must have function type, got {code!r}")
                return code, pointee, [env]
            if self._is_function_value(callee):
                return callee, self._function_value_type(callee), []
            pointee = getattr(callee.type, "pointee", None)
            if not self._is_function_type(pointee):
                raise TypeError(f"Invoke callee must resolve to a function or function pointer, got {callee!r}")
            return callee, pointee, []
        if terminator.callee.kind == "const":
            callee_name = terminator.callee.value
            callee = self._func_cache.get(callee_name) or self._find_global(callee_name)
            if not self._is_function_value(callee):
                raise KeyError(f"Unknown invoke callee: {callee_name}")
            return callee, self._function_value_type(callee), []
        raise TypeError(f"Unsupported invoke callee operand kind: {terminator.callee.kind}")

    def _get_invoke_arg(self, arg, *, target_type=None):
        if self._is_llvm_value(arg):
            return arg
        if hasattr(arg, "kind"):
            return self._get_operand(arg)
        value = self._lookup_mir_var(arg)
        if self._call_arg_mixes_legacy_callable_value_with_clean_param(arg, target_type):
            raise TypeError(
                "legacy callable value cannot be passed to a clean callable invoke parameter; "
                "migrate the callable storage to clean ABI or reject this boundary during lowering"
            )
        if isinstance(getattr(arg, "type", None), HirFuncType):
            if not self._callable_value_uses_clean_abi(arg):
                self._reject_legacy_callable_value_generation("invoke callable argument")
            if bool(getattr(arg, "_callable_env_owned", False)):
                arg._callable_env_moved = True
            else:
                value = self._emit_callable_copy_value(
                    value,
                    arg.type,
                    clean=True,
                )
        elif isinstance(getattr(arg, "type", None), HirListType):
            value = self._retain_list_for_value_boundary(value, arg.type, arg)
        elif isinstance(getattr(arg, "type", None), HirDictType):
            value = self._retain_dict_for_value_boundary(value, arg.type, arg)
        elif isinstance(getattr(arg, "type", None), HirSetType):
            value = self._retain_set_for_value_boundary(value, arg.type, arg)
        elif isinstance(getattr(arg, "type", None), HirArrayType):
            value = self._retain_array_for_value_boundary(
                value,
                arg.type,
                arg,
                callable_storage_abi=getattr(arg, "callable_storage_abi", None),
            )
        elif isinstance(getattr(arg, "type", None), HirTupleType):
            value = self._retain_tuple_for_value_boundary(value, arg.type, arg)
        elif is_variant_family_type(getattr(arg, "type", None)):
            value = self._retain_variant_for_value_boundary(value, arg.type, arg)
        return value

    def _declare_eh_personalities(self, functions: list[MirFunction]) -> None:
        native_personality_functions = getattr(self, "_native_personality_functions", None)
        if native_personality_functions is None:
            native_personality_functions = set()
            self._native_personality_functions = native_personality_functions
        for func in functions:
            if func.personality:
                personality = self._declare_eh_personality(func.personality)
                llvm_func = getattr(self, "_func_cache", {}).get(func.name)
                if llvm_func is not None and self._function_set_personality(llvm_func, personality):
                    native_personality_functions.add(func.name)
        for personality in set(getattr(self, "_extra_personality_functions", {}).values()):
            self._declare_eh_personality(personality)

    def _llvm_ir_with_personalities(self, functions: list[MirFunction]) -> str:
        ir = self._module_ir()
        native_personality_functions = getattr(self, "_native_personality_functions", set())
        for func in functions:
            if func.personality and func.name not in native_personality_functions:
                ir = self._inject_function_personality(ir, func.name, func.personality)
        for func_name, personality in getattr(self, "_extra_personality_functions", {}).items():
            if func_name not in native_personality_functions:
                ir = self._inject_function_personality(ir, func_name, personality)
        return ir

    def _register_extra_personality_function(self, function_name: str, personality: str) -> None:
        extra = getattr(self, "_extra_personality_functions", None)
        if extra is None:
            extra = {}
            self._extra_personality_functions = extra
        extra[function_name] = personality
        personality_func = self._declare_eh_personality(personality)
        llvm_func = getattr(self, "_func_cache", {}).get(function_name)
        if llvm_func is not None and self._function_set_personality(llvm_func, personality_func):
            native_personality_functions = getattr(self, "_native_personality_functions", None)
            if native_personality_functions is None:
                native_personality_functions = set()
                self._native_personality_functions = native_personality_functions
            native_personality_functions.add(function_name)

    def _inject_function_personality(self, ir: str, function_name: str, personality: str) -> str:
        quoted_symbol = f'@"{function_name}"('
        bare_symbol = f"@{function_name}("
        personality_attr = f'personality i32 (i32, i32, i64, i8*, i8*)* @"{personality}"'
        updated_lines: list[str] = []
        injected = False
        pending_header = False

        for line in ir.splitlines():
            if pending_header:
                if " personality " in line:
                    pending_header = False
                elif line.strip() == "{":
                    if not updated_lines:
                        raise KeyError(f"Could not inject personality for function: {function_name}")
                    updated_lines[-1] = f"{updated_lines[-1].rstrip()} {personality_attr} {{"
                    injected = True
                    pending_header = False
                    continue
                elif line.rstrip().endswith("{"):
                    brace_index = line.rfind("{")
                    prefix = line[:brace_index].rstrip()
                    suffix = line[brace_index:]
                    line = f"{prefix} {personality_attr} {suffix}"
                    injected = True
                    pending_header = False
                updated_lines.append(line)
                continue
            if (
                not injected
                and line.startswith("define ")
                and " personality " not in line
                and (quoted_symbol in line or bare_symbol in line)
            ):
                if line.rstrip().endswith("{"):
                    brace_index = line.rfind("{")
                    prefix = line[:brace_index].rstrip()
                    suffix = line[brace_index:]
                    line = f"{prefix} {personality_attr} {suffix}"
                    injected = True
                else:
                    pending_header = True
            updated_lines.append(line)

        if not injected:
            raise KeyError(f"Could not inject personality for function: {function_name}")
        return "\n".join(updated_lines) + ("\n" if ir.endswith("\n") else "")
