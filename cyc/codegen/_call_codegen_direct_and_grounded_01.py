"""Call codegen 的 direct_and_grounded 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.calls import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    MirOperand,
    MirVar,
    is_supported_inline_primitive,
    is_variant_family_type,
)

class _CallCodegenDirectAndGrounded01:
    """封装 direct_and_grounded 相关的 LLVM 调用生成。"""

    def _emit_grounded_call(self, instr, grounded, args_raw: list) -> None:
        ll_args = []
        for arg in args_raw:
            if isinstance(arg, MirOperand):
                ll_args.append(self._get_operand(arg))
            elif isinstance(arg, MirVar):
                ll_args.append(self._get_operand(MirOperand(kind="var", value=arg)))
        if is_supported_inline_primitive(grounded):
            fn = self._define_inline_builtin(grounded)
        else:
            fn = self._get_global(grounded.c_symbol or grounded.name)
        if fn:
            result = self._call(fn, ll_args, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, result)
            self._mark_unsigned(result, instr.dest.type)

    def _emit_llvm_function_call(self, instr, fn, args_raw: list) -> None:
        args = []
        mir_func = getattr(self, "_mir_function_cache", {}).get(fn.name)
        for idx, arg in enumerate(args_raw):
            target_type = self._function_arg_types(fn)[idx] if idx < len(self._function_arg_types(fn)) else None
            target_hir_type = None
            if mir_func is not None and idx < len(mir_func.params):
                target_hir_type = mir_func.params[idx].type
            if isinstance(arg, MirVar):
                value = self._get_operand(MirOperand(kind="var", value=arg))
                if self._call_arg_mixes_legacy_callable_value_with_clean_param(arg, target_type):
                    raise TypeError(
                        "legacy callable value cannot be passed to a clean callable parameter; "
                        "migrate the callable storage to clean ABI or reject this boundary during lowering"
                    )
                if isinstance(getattr(arg, "type", None), HirFuncType):
                    if not self._callable_value_uses_clean_abi(arg):
                        self._reject_legacy_callable_value_generation("direct callable argument")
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
            else:
                value = self._get_operand(arg)
            if target_type is not None:
                value = self._coerce_value_to_type(
                    value,
                    target_type,
                    target_unsigned=self._is_unsigned_type(target_hir_type),
                )
            args.append(value)
        if self._is_void_type(self._function_return_type(fn)):
            self._call(fn, args)
        else:
            dest = instr.dest
            result = self._call(fn, args, name=dest.name.strip("%") if dest is not None else "")
            if dest is None:
                return
            self._bind_mir_var(dest, result)
            if isinstance(getattr(dest, "type", None), HirFuncType):
                dest._callable_env_owned = True
            elif isinstance(getattr(dest, "type", None), HirListType):
                dest._list_owned = True
            elif isinstance(getattr(dest, "type", None), HirDictType):
                dest._dict_owned = True
            elif isinstance(getattr(dest, "type", None), HirSetType):
                dest._set_owned = True
            elif isinstance(getattr(dest, "type", None), HirTupleType):
                dest._tuple_env_owned = True
