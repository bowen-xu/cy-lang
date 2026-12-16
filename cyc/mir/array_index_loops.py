"""MIR lowering for index-based array loop forms."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirExpression,
    HirFor,
    HirPrimitiveType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["ArrayIndexLoopLoweringMixin"]


if TYPE_CHECKING:

    class _ArrayIndexLoopHost(LoweringHost, Protocol):
        """Declare loop and metadata capabilities consumed by array index-loop fragments."""

        _loop_stack: list[CleanupLoopInfo]

        def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...

        def _lower_array_index_loop(
            self,
            stmt: HirFor,
            array_type: HirArrayType,
            array_var: MirVar,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _array_size(self, array_type: HirType | None) -> int: ...
        def _apply_array_element_callable_storage_metadata(
            self,
            target: MirVar,
            target_type: HirType | None,
            array_var: MirVar | None,
            array_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> CallableStorageAbi | None: ...
        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType,
        ) -> None: ...

else:

    class _ArrayIndexLoopHost:
        """Empty runtime base class; substituted by the loop contract during static checking."""


def _apply_array_metadata(
    host: _ArrayIndexLoopHost,
    target: MirVar,
    target_type: HirType | None,
    array_var: MirVar | None,
) -> None:
    """Write array element callable metadata via an explicit host contract."""

    # Cross-responsibility host contract.
    _ = host._apply_array_element_callable_storage_metadata  # pyright: ignore[reportPrivateUsage]
    _ = _(target, target_type, array_var)


class ArrayIndexLoopLoweringMixin:
    """Lower array iteration to fixed-size index loops."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Match property setter contract parameter name

    def _lower_for_array(
        self: _ArrayIndexLoopHost, stmt: HirFor, array_type: HirArrayType
    ) -> None:
        """Lower `for x in array[T, N]` to a fixed-size index loop."""
        # Cross-responsibility host contract.
        array_var = self._lower_lvalue_addr(  # pyright: ignore[reportPrivateUsage]
            stmt.iterable
        )
        # Cross-responsibility host contract.
        self._lower_array_index_loop(  # pyright: ignore[reportPrivateUsage]
            stmt,
            array_type,
            array_var,
                # Cross-responsibility host contract.
                self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]
                stmt.targets,
                array_type.inner,
                "for over array expects one target or tuple-arity targets",
            ),
        )

    def _lower_for_enumerate_array(
        self: _ArrayIndexLoopHost,
        stmt: HirFor,
        array_type: HirArrayType,
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(array) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(array) requires a call source")
        # Cross-responsibility host contract.
        array_var = self._lower_lvalue_addr(  # pyright: ignore[reportPrivateUsage]
            stmt.iterable.args[0]
        )
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        # Cross-responsibility host contract.
        self._lower_array_index_loop(  # pyright: ignore[reportPrivateUsage]
            stmt,
            array_type,
            array_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], array_type.inner, "value"),
            ],
        )

    def _lower_array_index_loop(
        self: _ArrayIndexLoopHost,
        stmt: HirFor,
        array_type: HirArrayType,
        array_var: MirVar,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        """Lower array iteration to a fixed-size index loop."""
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            # Cross-responsibility host contract.
            old_binding, alloc = self._bind_loop_target(  # pyright: ignore[reportPrivateUsage]
                target_name, target_type
            )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        idx_alloc = mf.new_var("array_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc)
        )
        # Cross-responsibility host contract.
        zero = self._zero_value(  # pyright: ignore[reportPrivateUsage]
            mf, int64_type
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )

        cond_block = mf.new_block("for_array_cond")
        body_block = mf.new_block("for_array_body")
        step_block = mf.new_block("for_array_step")
        merge_block = mf.new_block("for_array_merge")
        # Cross-responsibility host contract.
        self._loop_stack.append(  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            self._loop_info(  # pyright: ignore[reportPrivateUsage]
                merge_block.label, step_block.label
            )
        )

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("array_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        cond_val = mf.new_var("array_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(
                    kind="const",
                    # Cross-responsibility host contract.
                    value=self._array_size(  # pyright: ignore[reportPrivateUsage]
                        array_type
                    ),
                    type=int64_type,
                ),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=idx_val),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
        elem_addr = mf.new_var("array_iter_elem")
        elem_addr.type = array_type.inner
        _apply_array_metadata(
            self,
            elem_addr,
            array_type.inner,
            array_var,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=array_var),
                rhs=MirOperand(kind="var", value=idx_val),
            )
        )
        elem_val = mf.new_var("array_iter_value")
        elem_val.type = array_type.inner
        _apply_array_metadata(
            self,
            elem_val,
            array_type.inner,
            array_var,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        # Cross-responsibility host contract.
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]
            target_specs, target_allocs, elem_val, array_type.inner
        )

        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block
        step_idx = mf.new_var("array_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=step_idx,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        next_idx = mf.new_var("array_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=next_idx,
                lhs=MirOperand(kind="var", value=step_idx),
                rhs=MirOperand(kind="var", value=one),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_idx),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = merge_block
        # Cross-responsibility host contract.
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]
        for target_name, old_binding in reversed(old_bindings):
            # Cross-responsibility host contract.
            self._restore_loop_target(  # pyright: ignore[reportPrivateUsage]
                target_name, old_binding
            )
