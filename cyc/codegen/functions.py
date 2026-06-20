"""LLVM lowering helpers for MIR function bodies."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirCrefType, HirFuncType, HirRefType, HirTupleType, HirUnresolvedType
from cyc.mir.eh import MirResumeTerminator
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, Opcode


class FunctionCodegenMixin:
    """Declare LLVM functions and translate MIR blocks/terminators."""

    def _declare_function(self, func: MirFunction):
        """Declare LLVM function stub for forward references."""
        is_method = bool(getattr(func, "is_method", False))
        binds_receiver = bool(getattr(func, "binds_receiver", False))
        struct_type = None
        if is_method and binds_receiver:
            cls_name = getattr(func.params[0], "type_hint", None) if func.params else None
            cls_name = cls_name or func.name.split("__")[0]
            struct_type = self._class_types.get(cls_name)

        ret_type = self._void
        if func.return_type is not None:
            if getattr(func, "return_callable_abi", None) == "clean":
                ret_type = self._llvm_callable_type_for_abi(func.return_type, clean=True)
            elif (
                isinstance(func.return_type, (HirRefType, HirCrefType))
                and isinstance(getattr(func.return_type, "inner", None), HirFuncType)
                and getattr(func, "return_ref_inner_callable_abi", None) == "clean"
            ):
                ret_type = ll.PointerType(self._llvm_clean_callable_type(func.return_type.inner))
            elif (
                isinstance(func.return_type, (HirRefType, HirCrefType))
                and getattr(func, "return_ref_inner_callable_storage_abi", None) is not None
            ):
                inner_type = self._llvm_type_for_callable_storage_abi(
                    func.return_type.inner,
                    getattr(func, "return_ref_inner_callable_storage_abi", None),
                )
                if isinstance(inner_type, ll.VoidType):
                    inner_type = self._int8
                ret_type = ll.PointerType(inner_type)
            elif getattr(func, "return_callable_storage_abi", None) is not None:
                ret_type = self._llvm_type_for_callable_storage_abi(
                    func.return_type,
                    getattr(func, "return_callable_storage_abi", None),
                )
            elif (
                isinstance(func.return_type, HirTupleType)
                and (
                    getattr(func, "return_tuple_elem_callable_abis", None) is not None
                    or getattr(func, "return_tuple_elem_ref_inner_callable_abis", None) is not None
                    or getattr(getattr(func, "return_callable_storage_abi", None), "kind", None) == "tuple"
                )
            ):
                storage_abi = getattr(func, "return_callable_storage_abi", None)
                ret_type = self._llvm_tuple_type_for_abi(
                    func.return_type,
                    callable_storage_abi=(
                        storage_abi
                        if getattr(storage_abi, "kind", None) == "tuple"
                        else None
                    ),
                    elem_callable_abis=getattr(func, "return_tuple_elem_callable_abis", None),
                    elem_ref_inner_callable_abis=getattr(func, "return_tuple_elem_ref_inner_callable_abis", None),
                )
            else:
                ret_type = self._llvm_type(func.return_type)
            if isinstance(func.return_type, HirUnresolvedType) and func.return_type.name in self._class_types:
                ret_type = self._class_types[func.return_type.name]
        if is_method and "init" in func.name.lower():
            ret_type = self._void

        param_types = []
        for i, param in enumerate(func.params):
            if i == 0 and is_method and binds_receiver and struct_type:
                param_types.append(ll.PointerType(struct_type))
            elif param.type_hint and param.type_hint in self._class_types:
                param_types.append(ll.PointerType(self._class_types[param.type_hint]))
            elif isinstance(param.type, ll.Type):
                param_types.append(param.type)
            elif param.type is not None:
                if (
                    isinstance(param.type, (HirRefType, HirCrefType))
                    and isinstance(getattr(param.type, "inner", None), HirFuncType)
                    and getattr(param, "ref_inner_callable_abi", None) == "clean"
                ):
                    param_types.append(ll.PointerType(self._llvm_clean_callable_type(param.type.inner)))
                elif (
                    isinstance(param.type, (HirRefType, HirCrefType))
                    and getattr(param, "ref_inner_callable_storage_abi", None) is not None
                ):
                    inner_type = self._llvm_type_for_callable_storage_abi(
                        param.type.inner,
                        getattr(param, "ref_inner_callable_storage_abi", None),
                    )
                    if isinstance(inner_type, ll.VoidType):
                        inner_type = self._int8
                    param_types.append(ll.PointerType(inner_type))
                elif getattr(param, "callable_storage_abi", None) is not None:
                    param_types.append(
                        self._llvm_type_for_callable_storage_abi(
                            param.type,
                            getattr(param, "callable_storage_abi", None),
                        )
                    )
                elif self._callable_value_uses_clean_abi(param):
                    param_types.append(self._llvm_callable_type_for_abi(param.type, clean=True))
                elif (
                    isinstance(param.type, HirTupleType)
                    and (
                        getattr(param, "tuple_elem_callable_abis", None) is not None
                        or getattr(param, "tuple_elem_ref_inner_callable_abis", None) is not None
                        or getattr(getattr(param, "callable_storage_abi", None), "kind", None) == "tuple"
                    )
                ):
                    storage_abi = getattr(param, "callable_storage_abi", None)
                    param_types.append(
                        self._llvm_tuple_type_for_abi(
                            param.type,
                            callable_storage_abi=(
                                storage_abi
                                if getattr(storage_abi, "kind", None) == "tuple"
                                else None
                            ),
                            elem_callable_abis=getattr(param, "tuple_elem_callable_abis", None),
                            elem_ref_inner_callable_abis=getattr(param, "tuple_elem_ref_inner_callable_abis", None),
                        )
                    )
                else:
                    param_types.append(self._llvm_param_type(param.type))
            else:
                param_types.append(self._int64)

        llvm_func_type = ll.FunctionType(ret_type, param_types)
        llvm_func = ll.Function(self._llvm_module, llvm_func_type, func.name)
        for attr in sorted(getattr(func, "attributes", ())):
            llvm_func.attributes.add(attr)
        self._func_cache[func.name] = llvm_func

    def _generate_function(self, func: MirFunction):
        """Translate a MIR function body to LLVM IR."""
        llvm_func = self._func_cache.get(func.name)
        if not llvm_func:
            self._declare_function(func)
            llvm_func = self._func_cache.get(func.name)
        if not llvm_func:
            return

        entry = llvm_func.append_basic_block("entry")
        self._builder = ll.IRBuilder(entry)
        self._var_cache = {}
        self._mir_var_cache = {}
        self._unsigned_values = set()
        self._current_landing_blocks = getattr(func, "landing_blocks", {})
        self._current_mir_function = func
        self._seed_function_globals()
        self._block_cache = {"entry": entry}

        for i, param in enumerate(func.params):
            arg = llvm_func.args[i]
            arg.name = param.name.lstrip("%")
            self._bind_mir_var(param, arg)
            self._mark_unsigned(arg, param.type)

        for label in func.blocks:
            if label != "entry":
                self._block_cache[label] = llvm_func.append_basic_block(label)

        for bb in func.blocks.values():
            self._translate_block(llvm_func, bb)

        if not entry.is_terminated:
            self._builder = ll.IRBuilder(entry)
            self._builder.ret_void()

    def _translate_block(self, llvm_func: ll.Function, bb: MirBasicBlock):
        llvm_bb = self._block_cache.get(bb.label)
        if not llvm_bb:
            return

        self._builder = ll.IRBuilder(llvm_bb)
        landing_pad = getattr(self, "_current_landing_blocks", {}).get(bb.label)
        if landing_pad is not None and not llvm_bb.instructions:
            self._emit_landing_pad(landing_pad)
        for instr in bb.instructions:
            if self._translate_eh_instr(instr):
                continue
            self._translate_instr(instr)

        if bb.terminator:
            self._translate_terminator(bb.terminator)

    def _translate_terminator(self, instr: MirInstr):
        builder = self._builder

        if self._translate_eh_terminator(instr):
            return
        if isinstance(instr, MirResumeTerminator):
            self._translate_eh_resume(instr)
            return

        if instr.opcode == Opcode.RET:
            val = self._get_operand(instr.lhs) if instr.lhs else None
            if val:
                ret_type = self._builder.function.function_type.return_type
                if val.type != ret_type:
                    val = self._coerce_value_to_type(
                        val,
                        ret_type,
                        target_unsigned=self._is_unsigned_type(getattr(self._current_mir_function, "return_type", None)),
                    )
                builder.ret(val)
            else:
                builder.ret_void()

        elif instr.opcode == Opcode.RET_VOID:
            builder.ret_void()

        elif instr.opcode == Opcode.TRAP:
            panic = self._llvm_module.get_global("cy_panic_null_ref")
            builder.call(panic, [])
            builder.unreachable()

        elif instr.opcode == Opcode.CALL_NORETURN:
            callee_name = instr.lhs.value if instr.lhs is not None else None
            callee = self._func_cache.get(callee_name) if isinstance(callee_name, str) else None
            if callee is None:
                callee = self._llvm_module.globals.get(callee_name) if isinstance(callee_name, str) else None
            if not isinstance(callee, ll.Function):
                raise NameError(f"Unknown noreturn callee during LLVM codegen: {callee_name}")
            args_raw = instr.rhs.value if instr.rhs is not None and isinstance(instr.rhs.value, list) else []
            if args_raw:
                raise NotImplementedError("CALL_NORETURN currently supports only no-argument helpers")
            builder.call(callee, [])
            builder.unreachable()

        elif instr.opcode == Opcode.THROW:
            exception_object = self._get_operand(instr.lhs) if instr.lhs is not None else None
            self._emit_throw(exception_object)

        elif instr.opcode == Opcode.BR:
            label = instr.lhs.value if instr.lhs else "entry"
            target = self._block_cache.get(label)
            if target:
                builder.branch(target)

        elif instr.opcode == Opcode.BR_COND:
            cond = self._get_operand(instr.lhs)
            true_label, false_label = instr.rhs.value if instr.rhs else ("entry", "entry")
            true_bb = self._block_cache.get(true_label)
            false_bb = self._block_cache.get(false_label)
            if true_bb and false_bb:
                builder.cbranch(cond, true_bb, false_bb)
