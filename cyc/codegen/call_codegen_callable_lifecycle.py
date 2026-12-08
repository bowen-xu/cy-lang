"""生成 callable value 与 closure environment 的生命周期 LLVM IR。"""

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
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    ir_value_type,
)
from cyc.eh_abi import EH_ENTER_ACTIVE_UNWIND_SYMBOL, EH_LEAVE_ACTIVE_UNWIND_SYMBOL
from cyc.mir.eh import DEFAULT_EH_PERSONALITY

__all__: list[str] = ["CallCodegenCallableLifecycleMixin"]


def _callable_free_active_unwind(instr: MirInstr) -> bool:
    """读取 CALLABLE_FREE payload 中由 MIR 决定的活动异常清理模式。"""

    payload = instr.rhs.value if instr.rhs is not None else None
    if not isinstance(payload, dict):
        return False
    active = cast(dict[str, object], payload).get("active_unwind", False)
    return active is True


class CallCodegenCallableLifecycleMixin(  # pyright: ignore[reportImplicitAbstractClass]  # 宿主
    CallCodegenHost,
):
    """封装 callable_lifecycle 相关的 LLVM 调用生成。"""

    @override
    def _emit_callable_copy_value(
        self,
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

    @override
    def _emit_callable_free(self, instr: MirInstr) -> None:
        """释放 MIR CALLABLE_FREE 指令持有的 clean environment。"""

        lhs = required_lhs(instr)
        if not self._callable_value_uses_clean_abi(
            cast(MirVar | None, operand_value(lhs))
        ):
            reject_legacy_callable_value_generation("top-level callable free")
        callable_value = self._get_operand(lhs)
        callable_type = instruction_callable_type(instr)
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        with cleanup_host._cleanup_unwind_mode(_callable_free_active_unwind(instr)):
            self._emit_callable_free_value(
                callable_value,
                callable_type,
                clean=True,
            )

    @override
    def _emit_callable_copy(self, instr: MirInstr) -> None:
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

    @override
    def _emit_callable_free_value(
        self,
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

    @override
    def _emit_closure_env_copy(
        self,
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

    @override
    def _emit_closure_env_destroy(
        self,
        env_ptr: ContainerIRValueLike,
        name: str,
    ) -> None:
        """调用 release callback 并释放 environment storage。

        release callback 的签名固定为 ``void(ptr)``，无法携带清理模式参数；
        活动异常清理通过 runtime 线程局部模式标记跨越该间接调用边界，
        callback 入口读取后立即清除，用户析构内部不会观察到该标记。
        """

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
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        if cleanup_host._cleanup_active_unwind:
            previous = self._call(
                self._get_global(EH_ENTER_ACTIVE_UNWIND_SYMBOL),
                [],
                name=f"{name}_previous_unwind_mode",
            )
            self._emit_closure_env_release_callback(env_ptr, name)
            _ = self._call(self._get_global(EH_LEAVE_ACTIVE_UNWIND_SYMBOL), [previous])
        else:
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
        _ = self._cbranch(is_null, done, call_block)

        self._position_at_end(call_block)
        release_type = self._fn_type(self._void, [self._ptr_to(self._int8)])
        release_fn = self._bitcast(
            release_raw, self._ptr_to(release_type), name=f"{name}_release_fn"
        )
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        if cleanup_host._cleanup_active_unwind:
            cleanup_host._call_cleanup(release_fn, [env_ptr])
        else:
            # capture 析构抛出时 environment 本身仍须释放，再传播原异常。
            landing = self._append_basic_block(current_func, f"{name}_release_unwind")
            cleanup_host._register_extra_personality_function(
                current_func.name, DEFAULT_EH_PERSONALITY
            )
            _ = cleanup_host._invoke(release_fn, [env_ptr], done, landing)
            self._position_at_end(landing)
            exception = cleanup_host._landingpad(
                cleanup_host._eh_landingpad_type(),
                name=f"{name}_release_exception",
                cleanup=True,
            )
            _ = self._call(self._get_global("cy_dealloc"), [env_ptr])
            _ = cleanup_host._resume(exception)
            self._position_at_end(done)
            return
        _ = self._branch(done)
        self._position_at_end(done)
