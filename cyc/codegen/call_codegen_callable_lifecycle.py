"""生成 callable value 与 closure environment 的生命周期 LLVM IR。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, cast

from cyc.codegen.call_codegen_contracts import (
    CallableStorageAbi,
    CallArgument,
    ClosureCaptureMetadata,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    MirInstr,
    MirOperand,
    MirVar,
    instruction_callable_type,
    is_variant_family_type,
    mir_var_hir_type,
    operand_hir_type,
    operand_value,
    reject_legacy_callable_value_generation,
    required_destination,
    required_lhs,
    resolved_capture_type,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRPhiLike,
    ContainerIRValueLike,
    ir_value_type,
)

__all__: list[str] = ["CallCodegenCallableLifecycleMixin"]


class _CallableCopyHost(Protocol):
    """声明 clean callable copy 与 closure header 读取所需的 IR 能力。"""

    _int8: object

    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _extract_value(
        self, aggregate: object, index: int, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _icmp_unsigned(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _current_block(self) -> object: ...
    def _current_function(self) -> ContainerIRFunctionLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _cbranch(
        self, condition: object, true_block: object, false_block: object
    ) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _emit_closure_env_copy(
        self, env_ptr: ContainerIRValueLike, name: str
    ) -> ContainerIRValueLike: ...
    def _branch(self, block: object) -> object: ...
    def _phi(self, typ: object, *, name: str = "") -> ContainerIRPhiLike: ...
    def _insert_value(
        self,
        aggregate: object,
        value: object,
        index: int,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _struct_type(self, elements: Iterable[object]) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _bitcast(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _load(self, pointer: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _fn_type(
        self,
        return_type: object,
        argument_types: Iterable[object],
    ) -> object: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...


class CallCodegenCallableLifecycleMixin:
    """封装 callable_lifecycle 相关的 LLVM 调用生成。"""

    def _emit_callable_copy_value(
        self: _CallableCopyHost,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> ContainerIRValueLike:
        """复制 clean callable value 及其 closure environment。"""

        if not clean:
            reject_legacy_callable_value_generation("callable copy helper")
        if isinstance(callable_type, HirFuncType):
            callable_value = self._coerce_value_to_type(
                callable_value,
                self._llvm_clean_callable_type(callable_type),
            )
        env_ptr = self._extract_value(callable_value, 1, name="callable_copy_env")
        is_null = self._icmp_unsigned(
            "==",
            env_ptr,
            self._null(ir_value_type(env_ptr)),
            name="callable_copy_is_null",
        )
        current_block = self._current_block()
        current_func = self._current_function()
        copy_block = self._append_basic_block(current_func, "callable_copy")
        done = self._append_basic_block(current_func, "callable_copy_done")
        self._cbranch(is_null, done, copy_block)

        self._position_at_end(copy_block)
        copied_env = self._emit_closure_env_copy(env_ptr, "callable_copy")
        self._branch(done)
        copy_end = self._current_block()

        self._position_at_end(done)
        phi = self._phi(ir_value_type(env_ptr), name="callable_copied_env")
        phi.add_incoming(env_ptr, current_block)
        phi.add_incoming(copied_env, copy_end)
        return self._insert_value(callable_value, phi, 1, name="callable_copy_value")

    def _emit_indirect_function_call(
        self: CallCodegenHost,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None:
        """通过 clean callable code/env pair 生成间接函数调用。"""

        lhs = required_lhs(instr)
        func_type = operand_hir_type(lhs)
        if not isinstance(func_type, HirFuncType):
            raise TypeError("indirect function call requires callable type")
        if not self._callable_value_uses_clean_abi(
            cast(MirVar | None, operand_value(lhs))
        ):
            reject_legacy_callable_value_generation("indirect callable call")
        callable_value = self._get_operand(lhs)
        callable_value = self._coerce_value_to_type(
            callable_value, self._llvm_clean_callable_type(func_type)
        )
        fn_ptr = self._extract_value(callable_value, 0, name="callable_code")
        fn_ptr, function_type = self._attach_clean_callable_function_type(
            fn_ptr,
            func_type,
            name="callable_code_typed",
        )
        env_ptr = self._extract_value(callable_value, 1, name="callable_env")
        args: list[ContainerIRValueLike] = []
        arg_types = list(self._function_type_arg_types(function_type))
        args.append(env_ptr)
        for idx, arg in enumerate(args_raw):
            if isinstance(arg, MirVar):
                operand = MirOperand(kind="var", value=arg)
            elif isinstance(arg, MirOperand):
                operand = arg
            else:
                raise TypeError("indirect callable arguments must be MIR values")
            value = self._get_operand(operand)
            arg_idx = idx + 1
            if arg_idx < len(arg_types):
                target_hir_type = (
                    func_type.params[idx] if idx < len(func_type.params) else None
                )
                value = self._coerce_value_to_type(
                    value,
                    arg_types[arg_idx],
                    target_unsigned=self._is_unsigned_type(target_hir_type),
                )
            args.append(value)
        ret_type = self._function_type_return_type(function_type)
        if self._is_void_type(ret_type):
            _ = self._call(fn_ptr, args)
        else:
            destination = required_destination(instr)
            result = self._call(fn_ptr, args, name=destination.name.strip("%"))
            _ = self._bind_mir_var(destination, result)
            if isinstance(mir_var_hir_type(destination), HirFuncType):
                destination.mark_callable_environment_owned()

    def _emit_callable_free(self: CallCodegenHost, instr: MirInstr) -> None:
        """释放 MIR CALLABLE_FREE 指令持有的 clean environment。"""

        lhs = required_lhs(instr)
        if not self._callable_value_uses_clean_abi(
            cast(MirVar | None, operand_value(lhs))
        ):
            reject_legacy_callable_value_generation("top-level callable free")
        callable_value = self._get_operand(lhs)
        callable_type = instruction_callable_type(instr)
        self._emit_callable_free_value(
            callable_value,
            callable_type,
            clean=True,
        )

    def _emit_callable_copy(self: CallCodegenHost, instr: MirInstr) -> None:
        """复制 MIR CALLABLE_COPY 指令的 clean callable value。"""

        lhs = required_lhs(instr)
        destination = required_destination(instr)
        clean = self._callable_value_uses_clean_abi(
            cast(MirVar | None, operand_value(lhs))
        ) or self._callable_value_uses_clean_abi(destination)
        if not clean:
            reject_legacy_callable_value_generation("top-level callable copy")
        callable_value = self._get_operand(lhs)
        callable_type = instruction_callable_type(instr)
        copied = self._emit_callable_copy_value(
            callable_value,
            callable_type,
            clean=True,
        )
        _ = self._bind_mir_var(destination, copied)
        destination.mark_callable_environment_owned(
            isinstance(callable_type, HirFuncType)
        )

    def _emit_callable_free_value(
        self: CallCodegenHost,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> None:
        """释放一个 clean callable value 的 environment。"""

        if not clean:
            reject_legacy_callable_value_generation("callable free helper")
        if isinstance(callable_type, HirFuncType):
            callable_value = self._coerce_value_to_type(
                callable_value,
                self._llvm_clean_callable_type(callable_type),
            )
        env_ptr = self._extract_value(callable_value, 1, name="callable_free_env")
        self._emit_closure_env_destroy(env_ptr, "callable_free")

    def _emit_closure_env_copy(
        self: _CallableCopyHost,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        """通过 environment header 的 copy callback 复制 closure。"""

        header_type = self._struct_type(
            [self._ptr_to(self._int8), self._ptr_to(self._int8)]
        )
        header = self._bitcast(
            env_ptr, self._ptr_to(header_type), name=f"{name}_copy_header"
        )
        copy_slot = self._gep(
            header, [self._const_i32(0), self._const_i32(0)], name=f"{name}_copy_slot"
        )
        copy_raw = self._load(copy_slot, name=f"{name}_copy_raw")
        copy_type = self._fn_type(self._ptr_to(self._int8), [self._ptr_to(self._int8)])
        copy_fn = self._bitcast(
            copy_raw, self._ptr_to(copy_type), name=f"{name}_copy_fn"
        )
        return self._call(copy_fn, [env_ptr], name=f"{name}_env")

    def _emit_closure_env_destroy(
        self: CallCodegenHost,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> None:
        """调用 release callback 并释放 environment storage。"""

        is_null = self._icmp_unsigned(
            "==",
            env_ptr,
            self._null(ir_value_type(env_ptr)),
            name="callable_free_is_null",
        )
        current_func = self._current_function()
        done = self._append_basic_block(current_func, f"{name}_done")
        destroy_block = self._append_basic_block(current_func, name)
        self._cbranch(is_null, done, destroy_block)

        self._position_at_end(destroy_block)
        self._emit_closure_env_release_callback(env_ptr, name)
        _ = self._call(self._get_global("cy_dealloc"), [env_ptr])
        self._branch(done)
        self._position_at_end(done)

    def _emit_closure_env_release_callback(
        self: CallCodegenHost,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> None:
        """读取并调用 environment header 的可选 release callback。"""

        header_type = self._struct_type(
            [self._ptr_to(self._int8), self._ptr_to(self._int8)]
        )
        header = self._bitcast(
            env_ptr, self._ptr_to(header_type), name=f"{name}_release_header"
        )
        release_slot = self._gep(
            header,
            [self._const_i32(0), self._const_i32(1)],
            name=f"{name}_release_slot",
        )
        release_raw = self._load(release_slot, name=f"{name}_release_raw")
        is_null = self._icmp_unsigned(
            "==",
            release_raw,
            self._null(ir_value_type(release_raw)),
            name=f"{name}_release_is_null",
        )
        current_func = self._current_function()
        call_block = self._append_basic_block(current_func, f"{name}_release_call")
        done = self._append_basic_block(current_func, f"{name}_release_done")
        self._cbranch(is_null, done, call_block)

        self._position_at_end(call_block)
        release_type = self._fn_type(self._void, [self._ptr_to(self._int8)])
        release_fn = self._bitcast(
            release_raw, self._ptr_to(release_type), name=f"{name}_release_fn"
        )
        _ = self._call(release_fn, [env_ptr])
        self._branch(done)
        self._position_at_end(done)

    def _closure_capture_release_fn(
        self: CallCodegenHost,
        hir_func: HirFunction,
        capture_types: list[object],
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike | None:
        """返回或生成 closure captures 的 release callback。"""

        by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
        releasable_captures = [
            captured
            for captured in hir_func.captured_vars
            if id(captured) not in by_ref_ids
            and self._closure_capture_needs_release(resolved_capture_type(captured))
        ]
        if not releasable_captures:
            return None
        releasable_ids = {id(captured) for captured in releasable_captures}
        suffix = self._closure_capture_lifecycle_suffix(
            hir_func,
            capture_types,
            metadata,
        )
        fn_name = f"__cy_closure_release_{hir_func.name}{suffix}"
        existing = self._func_cache.get(fn_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        fn_type = self._fn_type(self._void, [self._ptr_to(self._int8)])
        fn = self._create_function_from_type(fn_name, fn_type)
        self._set_linkage(fn, "internal")
        self._func_cache[fn_name] = fn

        saved_builder = self._builder
        block = self._append_basic_block(fn, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        env_ptr = self._function_args(fn)[0]
        env_ptr.name = "env"
        env_typed = self._bitcast(
            env_ptr,
            self._ptr_to(self._closure_env_type(capture_types)),
            name="env_typed",
        )
        zero = self._const_i32(0)
        for idx, captured_decl in enumerate(hir_func.captured_vars):
            if id(captured_decl) not in releasable_ids:
                continue
            slot = self._gep(
                env_typed,
                [zero, self._const_i32(idx + 2)],
                name="callable_capture_slot",
            )
            tuple_list_abis = self._closure_capture_tuple_elem_list_elem_callable_abis(
                metadata,
                idx,
            )
            tuple_tuple_abis = (
                self._closure_capture_tuple_elem_tuple_elem_callable_abis(
                    metadata,
                    idx,
                )
            )
            tuple_dict_abis = self._closure_capture_tuple_elem_dict_value_callable_abis(
                metadata,
                idx,
            )
            self._emit_closure_capture_release_from_slot(
                slot,
                resolved_capture_type(captured_decl),
                callable_storage_abi=self._closure_capture_callable_storage_abi(
                    metadata, idx
                ),
                callable_abi=self._closure_capture_callable_abi(metadata, idx),
                tuple_elem_callable_abis=self._closure_capture_tuple_elem_callable_abis(
                    metadata, idx
                ),
                tuple_elem_list_elem_callable_abis=tuple_list_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_tuple_abis,
                tuple_elem_dict_value_callable_abis=tuple_dict_abis,
            )
        if not self._block_is_terminated():
            self._ret_void()
        self._set_codegen_builder(saved_builder)
        return fn

    def _closure_capture_needs_release(
        self: CallCodegenHost, hir_type: HirType
    ) -> bool:
        """报告 capture 类型是否拥有需 release 的资源。"""

        if isinstance(hir_type, HirFuncType):
            return True
        if isinstance(hir_type, (HirListType, HirDictType, HirSetType)):
            return True
        if is_variant_family_type(hir_type):
            return self._variant_member_type_needs_cleanup(hir_type)
        if isinstance(hir_type, HirTupleType):
            return any(
                self._closure_capture_needs_release(element)
                for element in hir_type.elements
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            return self._class_destructor_function(hir_type.name) is not None
        return False

    def _emit_closure_capture_release_from_slot(
        self: CallCodegenHost,
        slot: ContainerIRValueLike,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None:
        if isinstance(hir_type, HirFuncType):
            captured = self._load(slot, name="callable_capture_value")
            self._emit_callable_free_value(
                captured,
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
            return
        if isinstance(hir_type, HirListType):
            captured = self._load(slot, name="callable_capture_list")
            self._emit_container_free_value(
                captured,
                "list",
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "list"
                else None,
                elem_callable_abi=list_elem_callable_abi
                if isinstance(hir_type.inner, HirFuncType)
                else None,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis
                if isinstance(hir_type.inner, HirTupleType)
                else None,
            )
            return
        if isinstance(hir_type, HirDictType):
            captured = self._load(slot, name="callable_capture_dict")
            self._emit_container_free_value(
                captured,
                "dict",
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "dict_value"
                else None,
                value_callable_abi=dict_value_callable_abi
                if isinstance(hir_type.value, HirFuncType)
                else None,
                value_tuple_elem_callable_abis=tuple_elem_callable_abis
                if isinstance(hir_type.value, HirTupleType)
                else None,
            )
            return
        if isinstance(hir_type, HirSetType):
            captured = self._load(slot, name="callable_capture_set")
            self._emit_container_free_value(
                captured,
                "set",
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "set"
                else None,
            )
            return
        if is_variant_family_type(hir_type):
            self._emit_variant_destroy_for_ptr(
                slot,
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "variant"
                    else None,
                ),
            )
            return
        if isinstance(hir_type, HirTupleType):
            self._emit_closure_tuple_capture_release_from_slot(
                slot,
                hir_type,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            return
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            dtor = self._class_destructor_function(hir_type.name)
            if dtor is not None:
                _ = self._call(dtor, [slot])
