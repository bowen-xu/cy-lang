"""Generate LLVM IR for clean callable thunks and closure callable values."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import (
    CallArgument,
    ClosureCaptureMetadata,
    HirFunction,
    HirFuncType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    MirInstr,
    MirOperand,
    MirVar,
    abi_identity_hash,
    clean_callable_storage_abi_for_type,
    is_variant_family_type,
    mir_var_hir_type,
    normalize_variant_family_type,
    reject_legacy_callable_value_generation,
    required_destination,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.hir.callable_dispatch import CallableUnionDispatch
from cyc.hir.statement_nodes import HirVarDecl
from cyc.hir.type_identity import semantic_type_key, storage_abi_type_key

__all__: list[str] = ["CallCodegenCallableThunksMixin"]


class CallCodegenCallableThunksMixin:
    """Encapsulate LLVM call emission for callable_thunks."""

    def _call_arg_mixes_legacy_callable_value_with_clean_param(
        self: CallCodegenHost,
        arg: MirVar,
        target_type: object | None,
    ) -> bool:
        """Check whether a legacy callable value crosses a clean parameter boundary."""

        hir_type = mir_var_hir_type(arg)
        if target_type is None or not isinstance(hir_type, HirFuncType):
            return False
        if self._callable_value_uses_clean_abi(arg):
            return False
        clean_type = self._llvm_clean_callable_type(hir_type)
        return self._llvm_types_equivalent(target_type, clean_type)

    def _emit_function_ptr_value(
        self: CallCodegenHost,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None:
        """Generate a clean callable value for a captureless function."""

        if not args_raw:
            raise TypeError("_function_ptr expects a HirFunction target")
        fn_name = args_raw[0]
        if not isinstance(fn_name, str):
            raise TypeError("_function_ptr target name must be a string")
        hir_func = args_raw[1] if len(args_raw) > 1 else None
        if hir_func is not None and not isinstance(hir_func, HirFunction):
            raise TypeError("_function_ptr metadata must be a HirFunction")
        destination = required_destination(instr)
        target_type = mir_var_hir_type(destination)
        if not isinstance(target_type, HirFuncType):
            raise TypeError("_function_ptr destination must be callable type")
        if not self._callable_value_uses_clean_abi(destination):
            reject_legacy_callable_value_generation("function pointer value")
        thunk = self._callable_clean_thunk(
            fn_name,
            hir_func,
            target_type,
            ClosureCaptureMetadata(),
        )
        callable_type = self._llvm_clean_callable_type(target_type)
        value = self._null(callable_type)
        value = self._insert_value(
            value, thunk, 0, name=f"{destination.name.strip('%')}_code"
        )
        value = self._insert_value(
            value,
            self._null(self._ptr_to(self._int8)),
            1,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, value)

    def _emit_closure_value(
        self: CallCodegenHost,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None:
        """Allocate an environment for explicit captures and build a clean callable value."""

        if len(args_raw) < 2:
            raise TypeError(
                "_closure_value expects a function target and HirFunction metadata"
            )
        fn_name = args_raw[0]
        if not isinstance(fn_name, str):
            raise TypeError("_closure_value target name must be a string")
        hir_func = args_raw[1]
        if not isinstance(hir_func, HirFunction):
            raise TypeError("_closure_value expects HirFunction metadata")
        destination = required_destination(instr)
        target_type = mir_var_hir_type(destination)
        if not isinstance(target_type, HirFuncType):
            raise TypeError("_closure_value destination must be callable type")
        if not self._callable_value_uses_clean_abi(destination):
            reject_legacy_callable_value_generation("closure value")
        capture_sources = args_raw[2:]
        metadata = self._closure_capture_metadata(hir_func, capture_sources)
        captured_values: list[ContainerIRValueLike] = []
        for argument in capture_sources:
            if isinstance(argument, MirVar):
                operand = MirOperand(kind="var", value=argument)
            elif isinstance(argument, MirOperand):
                operand = argument
            else:
                raise TypeError("closure captures must be MIR values")
            captured_values.append(self._get_operand(operand))
        env_ptr = self._allocate_closure_env(hir_func, captured_values, metadata)
        thunk = self._callable_clean_thunk(fn_name, hir_func, target_type, metadata)
        callable_type = self._llvm_clean_callable_type(target_type)
        value = self._null(callable_type)
        value = self._insert_value(
            value, thunk, 0, name=f"{destination.name.strip('%')}_code"
        )
        value = self._insert_value(value, env_ptr, 1, name=destination.name.strip("%"))
        _ = self._bind_mir_var(destination, value)
        destination.mark_callable_environment_owned(bool(captured_values))

    def _callable_clean_thunk(
        self: CallCodegenHost,
        fn_name: str,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike:
        """Return or create the clean callable thunk for a direct target."""

        return self._callable_clean_thunk_for_target(
            fn_name,
            hir_func,
            func_type,
            metadata,
        )

    def _callable_clean_thunk_for_target(
        self: CallCodegenHost,
        fn_name: str,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
        metadata: ClosureCaptureMetadata,
    ) -> ContainerIRFunctionLike:
        """Generate a direct or union dispatch clean thunk and load explicit captures."""

        type_key = abi_identity_hash(storage_abi_type_key(func_type).stable_text())
        capture_types = self._closure_capture_types(hir_func, metadata)
        capture_suffix = (
            self._closure_capture_lifecycle_suffix(hir_func, capture_types, metadata)
            if capture_types and hir_func is not None
            else ""
        )
        thunk_name = (
            f"__cy_callable_clean_thunk_{fn_name}_{type_key:016x}{capture_suffix}"
        )
        existing = self._func_cache.get(thunk_name)
        if existing is not None:
            return cast(ContainerIRFunctionLike, existing)
        real_fn = self._func_cache.get(fn_name) or self._find_global(fn_name)
        dispatch = self._callable_union_dispatch(hir_func, func_type)
        if dispatch is None and not self._is_function_value(real_fn):
            raise NameError(f"Unknown function for function value: {fn_name}")
        thunk_type = self._llvm_clean_function_type(func_type)
        thunk = self._create_function_from_type(thunk_name, thunk_type)
        self._set_linkage(thunk, "internal")
        self._func_cache[thunk_name] = thunk

        saved_builder = self._builder
        block = self._append_basic_block(thunk, "entry")
        self._set_codegen_builder(self._ir_builder_at(block))
        env = self._function_args(thunk)[0]
        env.name = "env"
        if dispatch is not None:
            self._emit_callable_union_dispatch_thunk(
                thunk,
                dispatch,
                func_type,
                hir_func,
                metadata,
            )
            self._set_codegen_builder(saved_builder)
            return thunk

        real_args: list[ContainerIRValueLike] = []
        user_arg_count = len(func_type.params)
        for idx, arg in enumerate(self._function_args(thunk)[1 : 1 + user_arg_count]):
            if idx < len(self._function_arg_types(real_fn)):
                real_args.append(
                    self._coerce_value_to_type(
                        arg, self._function_arg_types(real_fn)[idx]
                    )
                )
        if capture_types:
            env_typed = self._bitcast(
                env,
                self._ptr_to(self._closure_env_type(capture_types)),
                name="env_typed",
            )
            zero = self._const_i32(0)
            if hir_func is None:
                raise TypeError("closure capture layout requires HirFunction metadata")
            by_ref_ids = {id(captured) for captured in hir_func.captured_by_ref}
            for idx, capture_type in enumerate(capture_types):
                slot = self._gep(
                    env_typed,
                    [zero, self._const_i32(idx + 2)],
                    name=f"capture_{idx}_ptr",
                )
                param_idx = len(real_args)
                captured_decl = (
                    hir_func.captured_vars[idx]
                    if idx < len(hir_func.captured_vars)
                    else None
                )
                target_arg_type = (
                    self._function_arg_types(real_fn)[param_idx]
                    if param_idx < len(self._function_arg_types(real_fn))
                    else None
                )
                captured = self._closure_capture_call_arg(
                    slot,
                    captured_decl,
                    capture_type,
                    target_arg_type,
                    by_ref_ids,
                    f"capture_{idx}",
                )
                if param_idx < len(self._function_arg_types(real_fn)):
                    captured = self._coerce_value_to_type(
                        captured, self._function_arg_types(real_fn)[param_idx]
                    )
                real_args.append(captured)
        for arg in self._function_args(thunk)[1 + user_arg_count :]:
            param_idx = len(real_args)
            if param_idx < len(self._function_arg_types(real_fn)):
                arg = self._coerce_value_to_type(
                    arg, self._function_arg_types(real_fn)[param_idx]
                )
            real_args.append(arg)
        if len(self._function_arg_types(real_fn)) == len(real_args) + 1:
            message = (
                f"clean callable thunk {thunk_name} cannot target legacy "
                + f"explicit exception ABI function {fn_name}"
            )
            raise TypeError(message)
        elif len(self._function_arg_types(real_fn)) != len(real_args):
            raise TypeError(
                f"Cannot build callable thunk for {fn_name}: incompatible function ABI"
            )

        result = self._call(real_fn, real_args)
        thunk_return_type = self._function_type_return_type(thunk_type)
        if self._is_void_type(thunk_return_type):
            _ = self._ret_void()
        else:
            result = self._adapt_callable_thunk_return(result, hir_func, func_type)
            _ = self._ret(self._coerce_value_to_type(result, thunk_return_type))
        self._set_codegen_builder(saved_builder)
        return thunk

    def _adapt_callable_thunk_return(
        self: CallCodegenHost,
        value: ContainerIRValueLike,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
    ) -> ContainerIRValueLike:
        """Wrap a concrete return into the variant value required by the callable declaration."""

        target_return = func_type.return_type
        source_return = hir_func.return_type if hir_func is not None else None
        variant_type = self._normalize_callable_thunk_variant_return(target_return)
        if variant_type is None or source_return is None:
            return value
        selected_index = self._variant_return_member_index(variant_type, source_return)
        if selected_index is None:
            return value
        variant_storage_abi = clean_callable_storage_abi_for_type(
            variant_type,
            classes=self._hir_class_map,
        )
        member_storage_abis = self._variant_member_callable_storage_abis(
            variant_type,
            callable_storage_abi=variant_storage_abi,
        )
        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            callable_storage_abi=variant_storage_abi,
            member_callable_storage_abis=member_storage_abis,
        )
        if ir_value_type(value) == llvm_variant_type:
            return value
        slot = self._alloca(llvm_variant_type, name="callable_thunk_variant_slot")
        tag_ptr = self._gep(
            slot,
            [self._const_i32(0), self._const_i32(0)],
            name="callable_thunk_variant_tag",
        )
        _ = self._store(self._const_i64(selected_index), tag_ptr)
        data_ptr = self._gep(
            slot,
            [self._const_i32(0), self._const_i32(1)],
            name="callable_thunk_variant_data",
        )
        member_storage_abi = (
            member_storage_abis[selected_index]
            if member_storage_abis is not None
            and selected_index < len(member_storage_abis)
            else None
        )
        llvm_member_type = self._llvm_variant_member_value_type(
            variant_type.members[selected_index],
            callable_storage_abi=member_storage_abi,
        )
        if not self._is_void_type(llvm_member_type):
            member_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(llvm_member_type),
                name="callable_thunk_variant_value",
            )
            _ = self._store(
                self._coerce_value_to_type(value, llvm_member_type), member_ptr
            )
        return self._load(slot, name="callable_thunk_variant")

    def _normalize_callable_thunk_variant_return(
        self: CallCodegenHost,
        hir_type: HirType | None,
    ) -> HirVariantType | None:
        if not is_variant_family_type(hir_type):
            return None
        return normalize_variant_family_type(hir_type, lambda typ: typ)

    def _variant_return_member_index(
        self: CallCodegenHost,
        variant_type: HirVariantType,
        source_type: HirType,
    ) -> int | None:
        source_key = self._callable_thunk_return_type_key(source_type)
        for index, member_type in enumerate(variant_type.members):
            if self._callable_thunk_return_type_key(member_type) == source_key:
                return index
        return None

    def _callable_thunk_return_type_key(
        self: CallCodegenHost, hir_type: HirType
    ) -> str:
        if is_variant_family_type(hir_type):
            hir_type = normalize_variant_family_type(hir_type, lambda typ: typ)
        return semantic_type_key(hir_type).stable_text()

    def _closure_capture_call_arg(
        self: CallCodegenHost,
        slot: ContainerIRValueLike,
        captured_decl: HirVarDecl | None,
        capture_type: object,
        target_arg_type: object | None,
        by_ref_ids: set[int],
        name: str,
    ) -> ContainerIRValueLike:
        """Select the capture address or loaded value according to the by-ref/class ABI."""

        target_pointee = optional_ir_pointer_pointee(target_arg_type)
        if (
            captured_decl is not None
            and id(captured_decl) not in by_ref_ids
            and isinstance(captured_decl.resolved_type, HirUnresolvedType)
            and captured_decl.resolved_type.name in self._class_types
            and target_pointee is not None
            and self._llvm_types_equivalent(target_pointee, capture_type)
        ):
            return (
                slot
                if ir_value_type(slot) == target_arg_type
                else self._bitcast(slot, target_arg_type, name=f"{name}_addr")
            )
        return self._load(slot, name=name)

    def _callable_union_dispatch(
        self: CallCodegenHost,
        hir_func: HirFunction | None,
        func_type: HirFuncType,
    ) -> CallableUnionDispatch[HirFunction, HirType] | None:
        """Read the callable union dispatch table fixed during the semantic phase."""

        if hir_func is None:
            return None
        if not any(isinstance(param, HirUnionType) for param in func_type.params):
            return None
        key = semantic_type_key(func_type).stable_text()
        return hir_func.callable_union_dispatches.get(key)
