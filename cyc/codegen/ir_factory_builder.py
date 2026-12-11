"""Provide LLVM instruction builder and control-flow construction adapters."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRPhiLike,
    ContainerIRValueLike,
)
from cyc.codegen.eh_codegen_contracts import EHIRLandingPadLike, EHIRSwitchLike
from cyc.codegen.ir_factory_host import IRFactoryCapabilityHost

__all__: list[str] = ["LLVMIRBuilderFactoryMixin"]


class LLVMIRBuilderFactoryMixin(IRFactoryCapabilityHost):
    """Construct LLVM instructions and control-flow at an explicit insertion point."""

    def _ir_builder_at(self, block: object) -> object:
        builder = self.ir_backend().builder_at(block)
        self._on_builder_created(builder)
        return builder

    def _alloca(
        self,
        typ: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_alloca(
                self._builder if builder is None else builder,
                typ,
                name,
            ),
        )

    def _load(
        self,
        pointer: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_load(
                self._builder if builder is None else builder,
                pointer,
                name,
            ),
        )

    def _store(
        self,
        value: object,
        pointer: object,
        *,
        builder: object | None = None,
    ) -> object:
        return self.ir_backend().builder_store(
            self._builder if builder is None else builder,
            value,
            pointer,
        )

    def _position_at_end(
        self,
        block: object,
        *,
        builder: object | None = None,
    ) -> None:
        self.ir_backend().builder_position_at_end(
            self._builder if builder is None else builder,
            block,
        )

    def _extract_value(
        self,
        aggregate: object,
        index: int,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_extract_value(
                self._builder if builder is None else builder,
                aggregate,
                index,
                name,
            ),
        )

    def _insert_value(
        self,
        aggregate: object,
        value: object,
        index: int,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_insert_value(
                self._builder if builder is None else builder,
                aggregate,
                value,
                index,
                name,
            ),
        )

    def _select(
        self,
        condition: object,
        true_value: object,
        false_value: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_select(
                self._builder if builder is None else builder,
                condition,
                true_value,
                false_value,
                name,
            ),
        )

    def _phi(
        self,
        typ: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRPhiLike:
        return cast(
            ContainerIRPhiLike,
            self.ir_backend().builder_phi(
                self._builder if builder is None else builder,
                typ,
                name,
            ),
        )

    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_call(
                self._builder if builder is None else builder,
                function,
                tuple(args),
                name,
            ),
        )

    def _current_block(self, builder: object | None = None) -> object:
        return self.ir_backend().builder_current_block(
            self._builder if builder is None else builder
        )

    def _current_function(
        self,
        builder: object | None = None,
    ) -> ContainerIRFunctionLike:
        return cast(
            ContainerIRFunctionLike,
            self.ir_backend().builder_current_function(
                self._builder if builder is None else builder
            ),
        )

    def _block_is_terminated(self, block: object | None = None) -> bool:
        return self.ir_backend().block_is_terminated(
            self._current_block() if block is None else block
        )

    def _block_is_empty(self, block: object) -> bool:
        return self.ir_backend().block_is_empty(block)

    def _block_name(self, block: object) -> str:
        return self.ir_backend().block_name(block)

    def _branch(
        self,
        block: object,
        *,
        builder: object | None = None,
    ) -> object:
        return self.ir_backend().builder_branch(
            self._builder if builder is None else builder,
            block,
        )

    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
        *,
        builder: object | None = None,
    ) -> object:
        return self.ir_backend().builder_conditional_branch(
            self._builder if builder is None else builder,
            condition,
            true_block,
            false_block,
        )

    def _ret(self, value: object, *, builder: object | None = None) -> object:
        return self.ir_backend().builder_return(
            self._builder if builder is None else builder,
            value,
        )

    def _ret_void(self, *, builder: object | None = None) -> object:
        return self.ir_backend().builder_return_void(
            self._builder if builder is None else builder
        )

    def _unreachable(self, *, builder: object | None = None) -> object:
        return self.ir_backend().builder_unreachable(
            self._builder if builder is None else builder
        )

    def _invoke(
        self,
        function: object,
        arguments: Iterable[object],
        normal_block: object,
        unwind_block: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_invoke(
                self._builder if builder is None else builder,
                function,
                tuple(arguments),
                normal_block,
                unwind_block,
                name,
            ),
        )

    def _landingpad(
        self,
        typ: object,
        *,
        name: str = "",
        cleanup: bool = False,
        builder: object | None = None,
    ) -> EHIRLandingPadLike:
        return cast(
            EHIRLandingPadLike,
            self.ir_backend().builder_landingpad(
                self._builder if builder is None else builder,
                typ,
                name,
                cleanup,
            ),
        )

    def _resume(self, value: object, *, builder: object | None = None) -> object:
        return self.ir_backend().builder_resume(
            self._builder if builder is None else builder,
            value,
        )

    def _switch(
        self,
        value: object,
        default_block: object,
        *,
        builder: object | None = None,
    ) -> EHIRSwitchLike:
        return cast(
            EHIRSwitchLike,
            self.ir_backend().builder_switch(
                self._builder if builder is None else builder,
                value,
                default_block,
            ),
        )

    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_bitcast(
                self._builder if builder is None else builder,
                value,
                target_type,
                name,
            ),
        )

    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
        builder: object | None = None,
    ) -> ContainerIRValueLike:
        return cast(
            ContainerIRValueLike,
            self.ir_backend().builder_gep(
                self._builder if builder is None else builder,
                pointer,
                tuple(indices),
                name,
            ),
        )
