"""Generate lifecycle LLVM IR for callable values and closure environments."""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.call_codegen_contracts import (
    CallArgument,
    HirFuncType,
    MirInstr,
    MirOperand,
    MirVar,
    instruction_callable_type,
    mir_var_hir_type,
    operand_hir_type,
    operand_value,
    reject_legacy_callable_value_generation,
    required_destination,
    required_lhs,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    ir_value_type,
)

__all__: list[str] = ["CallCodegenCallableLifecycleMixin"]


class CallCodegenCallableLifecycleMixin(  # pyright: ignore[reportImplicitAbstractClass]  # host
    CallCodegenHost,
):
    """Encapsulate LLVM call generation for callable_lifecycle."""

    @override
    def _emit_callable_copy_value(
        self,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> ContainerIRValueLike:
        """Copy a clean callable value and its closure environment."""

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
        _ = self._cbranch(is_null, done, copy_block)

        self._position_at_end(copy_block)
        copied_env = self._emit_closure_env_copy(env_ptr, "callable_copy")
        _ = self._branch(done)
        copy_end = self._current_block()

        self._position_at_end(done)
        phi = self._phi(ir_value_type(env_ptr), name="callable_copied_env")
        phi.add_incoming(env_ptr, current_block)
        phi.add_incoming(copied_env, copy_end)
        return self._insert_value(callable_value, phi, 1, name="callable_copy_value")

    @override
    def _emit_indirect_function_call(
        self,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None:
        """Emit an indirect function call through a clean callable code/env pair."""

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

    @override
    def _emit_callable_free(self, instr: MirInstr) -> None:
        """Release the clean environment held by a MIR CALLABLE_FREE instruction."""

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

    @override
    def _emit_callable_copy(self, instr: MirInstr) -> None:
        """Copy the clean callable value for a MIR CALLABLE_COPY instruction."""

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

    @override
    def _emit_callable_free_value(
        self,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> None:
        """Release the environment of a clean callable value."""

        if not clean:
            reject_legacy_callable_value_generation("callable free helper")
        if isinstance(callable_type, HirFuncType):
            callable_value = self._coerce_value_to_type(
                callable_value,
                self._llvm_clean_callable_type(callable_type),
            )
        env_ptr = self._extract_value(callable_value, 1, name="callable_free_env")
        self._emit_closure_env_destroy(env_ptr, "callable_free")

    @override
    def _emit_closure_env_copy(
        self,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        """Copy a closure via the copy callback in its environment header."""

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

    @override
    def _emit_closure_env_destroy(
        self,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> None:
        """Invoke the release callback and free the environment storage."""

        is_null = self._icmp_unsigned(
            "==",
            env_ptr,
            self._null(ir_value_type(env_ptr)),
            name="callable_free_is_null",
        )
        current_func = self._current_function()
        done = self._append_basic_block(current_func, f"{name}_done")
        destroy_block = self._append_basic_block(current_func, name)
        _ = self._cbranch(is_null, done, destroy_block)

        self._position_at_end(destroy_block)
        self._emit_closure_env_release_callback(env_ptr, name)
        _ = self._call(self._get_global("cy_dealloc"), [env_ptr])
        _ = self._branch(done)
        self._position_at_end(done)

    @override
    def _emit_closure_env_release_callback(
        self,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> None:
        """Load and invoke the optional release callback from the environment header."""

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
        _ = self._cbranch(is_null, done, call_block)

        self._position_at_end(call_block)
        release_type = self._fn_type(self._void, [self._ptr_to(self._int8)])
        release_fn = self._bitcast(
            release_raw, self._ptr_to(release_type), name=f"{name}_release_fn"
        )
        # Capture destructors never propagate exceptions; call the release callback directly.
        _ = self._call(release_fn, [env_ptr])
        _ = self._branch(done)
        self._position_at_end(done)
