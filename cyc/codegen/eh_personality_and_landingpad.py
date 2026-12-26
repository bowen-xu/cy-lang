"""Emit zero-cost EH personality, typeinfo, and landingpad IR."""

from __future__ import annotations

from cyc.codegen.eh_codegen_contracts import EHIRLandingPadLike, EHIRValueLike
from cyc.codegen.eh_codegen_host import EHCodegenHost
from cyc.codegen.function_codegen_contracts import function_exception_slots
from cyc.eh_abi import EH_TERMINATE_SYMBOL, eh_typeinfo_symbol
from cyc.mir.eh import MirExceptionSlot, MirLandingPad
from cyc.mir.ir import MirFunction

__all__: list[str] = ["EHPersonalityAndLandingPadMixin"]


class EHPersonalityAndLandingPadMixin:
    """Maintain personality metadata and emit landingpads and typeinfo."""

    def _eh_landingpad_type(self: EHCodegenHost) -> object:
        return self._struct_type([self._ptr_to(self._int8), self._int32])

    def _allocate_exception_slots(
        self: EHCodegenHost, function: MirFunction
    ) -> dict[MirExceptionSlot, EHIRValueLike]:
        """Allocate in the entry block the exception slots the landing pads of ``function`` use.

        A cleanup body reached from several landing pads reads the value of the exception back
        from its slot, so every slot exists before the first block is translated.
        """

        slots: dict[MirExceptionSlot, EHIRValueLike] = {}
        used = function_exception_slots(function)
        for slot in MirExceptionSlot:
            if slot not in used:
                continue
            if slot is MirExceptionSlot.LANDING_PAD_VALUE:
                slots[slot] = self._alloca(
                    self._eh_landingpad_type(), name="cleanup_landing_pad_slot"
                )
            else:
                slots[slot] = self._alloca(
                    self._ptr_to(self._int8), name="cleanup_caught_exception_slot"
                )
        return slots

    def _declare_eh_personality(self: EHCodegenHost, name: str) -> EHIRValueLike:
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

    def _emit_landing_pad(
        self: EHCodegenHost, landing_pad: MirLandingPad
    ) -> EHIRLandingPadLike:
        result_name = (
            landing_pad.result.name.strip("%")
            if landing_pad.result is not None
            else "lp"
        )
        instruction = self._landingpad(
            self._eh_landingpad_type(),
            name=result_name,
            cleanup=landing_pad.cleanup,
        )
        for clause in landing_pad.catches:
            if clause.catches_all:
                catch_value = self._null(self._ptr_to(self._int8))
                instruction.add_clause(self._catch_clause(catch_value))
            elif clause.type_name is not None:
                typeinfo = self._eh_typeinfo_pointer(clause.type_name)
                instruction.add_clause(self._catch_clause(typeinfo))
        if landing_pad.result is not None:
            _ = self._bind_mir_var(landing_pad.result, instruction)
        return instruction

    def _emit_eh_terminate(
        self: EHCodegenHost, landing_pad_value: EHIRValueLike
    ) -> None:
        """Call runtime terminate with a secondary exception caught by a landing pad."""

        exception_pointer = self._extract_value(
            landing_pad_value, 0, name="active_unwind_terminate_ptr"
        )
        _ = self._call(self._get_global(EH_TERMINATE_SYMBOL), [exception_pointer])
        _ = self._unreachable()

    def _eh_typeinfo_symbol(self: EHCodegenHost, type_name: str) -> str:
        return eh_typeinfo_symbol(type_name)

    def _eh_typeinfo_pointer(self: EHCodegenHost, type_name: str) -> object:
        symbol = self._eh_typeinfo_symbol(type_name)
        existing = self._find_global(symbol)
        if existing is None:
            existing = self._global_variable(symbol, self._int8)
            self._set_linkage(existing, "external")
        return existing

    def _declare_eh_personalities(
        self: EHCodegenHost, functions: list[MirFunction]
    ) -> None:
        # Initialized during the personalities declaration phase.
        object.__setattr__(self, "_native_personality_functions", set())
        for function in functions:
            if function.personality is None:
                continue
            personality = self._declare_eh_personality(function.personality)
            llvm_function = self._func_cache.get(function.name)
            if llvm_function is None:
                raise KeyError(
                    f"Missing declared function for personality: {function.name}"
                )
            if not self._function_set_personality(llvm_function, personality):
                raise RuntimeError(
                    "IR backend must support native function personality metadata"
                )
            self._native_personality_functions.add(function.name)

        for (
            function_name,
            personality_name,
        ) in self._extra_personality_functions.items():
            personality = self._declare_eh_personality(personality_name)
            llvm_function = self._func_cache.get(function_name)
            if llvm_function is None:
                continue
            if not self._function_set_personality(llvm_function, personality):
                raise RuntimeError(
                    "IR backend must support native function personality metadata"
                )
            self._native_personality_functions.add(function_name)

    def _llvm_ir_with_personalities(
        self: EHCodegenHost, functions: list[MirFunction]
    ) -> str:
        expected = {function.name for function in functions if function.personality}
        expected.update(self._extra_personality_functions)
        missing = expected - self._native_personality_functions
        if missing:
            names = ", ".join(sorted(missing))
            raise RuntimeError(
                f"IR backend omitted function personality metadata: {names}"
            )
        return self._module_ir()

    def _register_extra_personality_function(
        self: EHCodegenHost,
        function_name: str,
        personality: str,
    ) -> None:
        self._extra_personality_functions[function_name] = personality
        personality_function = self._declare_eh_personality(personality)
        llvm_function = self._func_cache.get(function_name)
        if llvm_function is None:
            return
        if not self._function_set_personality(
            llvm_function,
            personality_function,
        ):
            raise RuntimeError(
                "IR backend must support native function personality metadata"
            )
        self._native_personality_functions.add(function_name)
