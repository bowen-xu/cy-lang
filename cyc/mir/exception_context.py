"""Shared context and clean-vref call emitter for the exception ABI migration boundary."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, cast

from cyc.hir.nodes import HirFunction, HirType, HirUrefType, HirVrefType
from cyc.hir.symbol_identity import FunctionCapability
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanVrefInvokeMixin", "ExceptionAbiContextMixin"]


if TYPE_CHECKING:

    class ExceptionAbiContextHost(Protocol):
        """Declare host capabilities consumed by the exception ABI context fragment."""

        _current_func: MirFunction
        _legacy_callable_storage_target_names: set[str]

        def _uses_zero_cost_exceptions(self) -> bool: ...
        def _lowered_function_name(self, func: HirFunction) -> str: ...
        def _function_supports_zero_cost_fast_path(self, func: HirFunction) -> bool: ...
        def _mir_function_uses_zero_cost_exception_abi(
            self, func: MirFunction
        ) -> bool: ...
        def _current_function_uses_zero_cost_exception_abi(self) -> bool: ...
        def _current_function_can_use_clean_dynamic_dispatch(self) -> bool: ...
        def _current_function_uses_zero_cost_call_cleanup(self) -> bool: ...
        def _call_site_uses_clean_value_param_abi(
            self, func: HirFunction | None
        ) -> bool: ...
        def _is_legacy_callable_storage_target_name(self, lowered_name: str) -> bool: ...
        def _is_legacy_callable_storage_target(self, func: HirFunction) -> bool: ...
        def _function_is_unsupported_exception_abi_boundary(
            self, resolved: object
        ) -> bool: ...

    class CleanVrefInvokeHost(ExceptionAbiContextHost, Protocol):
        """Declare host capabilities consumed by the clean-vref invoke fragment."""

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

        def _active_zero_cost_call_unwind_label(self) -> str | None: ...
        def _zero_cost_function_needs_cleanup(self) -> bool: ...
        def _zero_cost_function_cleanup_unwind_label(
            self, *, force: bool = False
        ) -> str | None: ...
        def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
        def _emit_zero_cost_invoke_call(
            self,
            *,
            callee: MirOperand,
            args: list[MirVar],
            dest: MirVar,
            return_type: HirType | None,
            unwind_label: str,
        ) -> MirBasicBlock: ...

else:

    class ExceptionAbiContextHost:
        """Empty runtime base class; replaced by the exception ABI contract during static checking."""

    class CleanVrefInvokeHost:
        """Empty runtime base class; replaced by the clean-vref contract during static checking."""


def _mir_abi_checker(
    host: ExceptionAbiContextHost, func: MirFunction
) -> bool:
    """Invoke the host's MIR exception ABI query."""

    # Cross-concern host contract.
    return host._mir_function_uses_zero_cost_exception_abi(  # pyright: ignore[reportPrivateUsage]
        func
    )


def _current_abi_checker(
    host: ExceptionAbiContextHost,
) -> Callable[[], bool]:
    """Return the exception ABI querier for the current function."""

    return (
        # Cross-concern host contract.
        host._current_function_uses_zero_cost_exception_abi  # pyright: ignore[reportPrivateUsage]
    )


class ExceptionAbiContextMixin:
    """Encapsulate exception ABI policy queries so callers avoid reading MIR metadata directly."""

    def _mir_function_uses_zero_cost_exception_abi(
        self: ExceptionAbiContextHost, func: MirFunction
    ) -> bool:
        mode = func.exception_lowering_mode
        if mode is None:
            mode = ExceptionLoweringMode.ZERO_COST
        return mode == ExceptionLoweringMode.ZERO_COST

    def _current_function_uses_zero_cost_exception_abi(
        self: ExceptionAbiContextHost,
    ) -> bool:
        # Allow standalone use of the policy mixin; treat unbound root functions as having no context.
        try:
            # Cross-concern host contract.
            # Cross-concern host contract.
            current_func = self._current_func  # pyright: ignore[reportPrivateUsage]
        except AttributeError:
            current_func = None
        return (
            current_func is not None
            and _mir_abi_checker(self, current_func)
        )

    def _current_function_can_use_clean_dynamic_dispatch(
        self: ExceptionAbiContextHost,
    ) -> bool:
        return _current_abi_checker(self)()

    def _current_function_uses_zero_cost_call_cleanup(
        self: ExceptionAbiContextHost,
    ) -> bool:
        # Cross-concern host contract.
        if not self._uses_zero_cost_exceptions():  # pyright: ignore[reportPrivateUsage]
            return False
        return _current_abi_checker(self)()

    def _call_site_uses_clean_value_param_abi(
        self: ExceptionAbiContextHost, func: HirFunction | None
    ) -> bool:
        if func is None:
            return True
        # Cross-concern host contract.
        lowered_name = self._lowered_function_name(func)  # pyright: ignore[reportPrivateUsage]
        is_legacy_name = (
            # Cross-concern host contract.
            self._is_legacy_callable_storage_target_name  # pyright: ignore[reportPrivateUsage]
        )
        return not is_legacy_name(lowered_name)

    def _is_legacy_callable_storage_target_name(
        self: ExceptionAbiContextHost, lowered_name: str
    ) -> bool:
        legacy_targets = (
            # Cross-concern host contract.
            self._legacy_callable_storage_target_names  # pyright: ignore[reportPrivateUsage]
        )
        return lowered_name in legacy_targets

    def _is_legacy_callable_storage_target(
        self: ExceptionAbiContextHost, func: HirFunction
    ) -> bool:
        # Cross-concern host contract.
        lowered_name = self._lowered_function_name(func)  # pyright: ignore[reportPrivateUsage]
        # Cross-concern host contract.
        return self._is_legacy_callable_storage_target_name(  # pyright: ignore[reportPrivateUsage]
            lowered_name
        )

    def _function_is_unsupported_exception_abi_boundary(
        self: ExceptionAbiContextHost, resolved: object
    ) -> bool:
        if not isinstance(resolved, HirFunction):
            return False
        if resolved.symbol_identity.has(FunctionCapability.ENTRYPOINT):
            return False
        supports_fast_path = (
            # Cross-responsibility host contract.
            self._function_supports_zero_cost_fast_path  # pyright: ignore[reportPrivateUsage]
        )
        return not supports_fast_path(resolved)


class CleanVrefInvokeMixin(ExceptionAbiContextMixin):
    """Emit an unwindable vref indirect call using the clean ABI."""

    def _emit_clean_vref_method_invoke(
        self: CleanVrefInvokeHost,
        obj_var: MirVar,
        method: HirFunction,
        args: list[MirVar],
        result: MirVar,
    ) -> bool:
        """Emit a clean-vref invoke in the current zero-cost EH context.

        Returns False when this call site does not require an unwind edge, so
        the caller should fall back to a plain `VREF_CALL`. When returning True,
        this method has already written both the result and exception control flow.
        """
        get_active_unwind_label = (
            # Cross-responsibility host contract.
            self._active_zero_cost_call_unwind_label  # pyright: ignore[reportPrivateUsage]
        )
        active_unwind_label = get_active_unwind_label()
        cleanup_unwind_label = None
        needs_cleanup = (
            # Cross-responsibility host contract.
            self._zero_cost_function_needs_cleanup  # pyright: ignore[reportPrivateUsage]
        )
        get_cleanup_unwind_label = (
            # Cross-responsibility host contract.
            self._zero_cost_function_cleanup_unwind_label  # pyright: ignore[reportPrivateUsage]
        )
        if active_unwind_label is None and needs_cleanup():
            cleanup_unwind_label = get_cleanup_unwind_label(
                force=True
            )
        unwind_label = active_unwind_label or cleanup_unwind_label
        if unwind_label is None:
            return False

        # Step 1: Extract the erased object from vref, preserving the receiver's dynamic identity.
        # Cross-responsibility host contract.
        raw_obj = self._current_func.new_var("vref_obj")  # pyright: ignore[reportPrivateUsage]
        raw_obj.type = HirUrefType()
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=raw_obj,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
            )
        )

        # Step 2: Extract the clean ABI function pointer using target interface and method metadata.
        # Cross-responsibility host contract.
        target_type = self._canonical_type(  # pyright: ignore[reportPrivateUsage]
            cast(HirType | None, obj_var.type)
        )
        if not isinstance(target_type, HirVrefType):
            raise TypeError("clean-vref invoke requires a vref receiver")
        target_type = target_type.inner
        # Cross-responsibility host contract.
        fn_var = self._current_func.new_var("vref_fn")  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=fn_var,
                lhs=MirOperand(kind="var", value=obj_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "extract_method_ptr": True,
                        "method": method,
                        "target_type": target_type,
                        "vref_abi": "clean",
                    },
                ),
            )
        )

        # Step 3: Wire the current cleanup/catch unwind edge so protocol calls do not swallow exceptions.
        # Cross-responsibility host contract.
        _ = self._emit_zero_cost_invoke_call(  # pyright: ignore[reportPrivateUsage]
            callee=MirOperand(kind="var", value=fn_var),
            args=[raw_obj, *args],
            dest=result,
            return_type=cast(HirType | None, result.type),
            unwind_label=unwind_label,
        )
        return True
