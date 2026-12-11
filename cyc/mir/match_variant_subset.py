"""MIR lowering for narrowed variant bindings inside match cases."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from cyc.hir.nodes import HirPrimitiveType, HirType, HirVariantType, PrimitiveKind
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:

    class _MatchVariantSubsetHost(Protocol):
        """Declares the minimal host capabilities required for variant subset lowering."""

        _current_func: MirFunction
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

        def _canonical_type(self, typ: HirType) -> HirType: ...

        def _variant_member_index(
            self, variant_type: HirVariantType, member_type: HirType
        ) -> int | None: ...

        def _emit_variant_subset_binding_case(
            self,
            *,
            subject_type: HirVariantType,
            subject_value: MirVar,
            bind_type: HirVariantType,
            merge_block: MirBasicBlock,
            result_slot: MirVar,
            source_index: int,
            target_index: int,
            member_type: HirType,
        ) -> None: ...

else:

    class _MatchVariantSubsetHost:
        """Static host placeholder never instantiated at runtime."""

__all__: list[str] = ["MatchVariantSubsetLoweringMixin"]


class MatchVariantSubsetLoweringMixin:
    """Lower variant-to-variant subset bindings and their dispatch blocks."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Parameter name compatible with property setter contract

    def _lower_variant_subset_binding_value(
        self: _MatchVariantSubsetHost,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
    ) -> MirVar:
        cases: list[tuple[int, int, HirType]] = []
        for source_index, member_type in enumerate(subject_type.members):
            target_index = self._variant_member_index(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
                bind_type, member_type
            )
            if target_index is not None:
                cases.append(
                    (
                        source_index,
                        target_index,
                        self._canonical_type(member_type),  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
                    )
                )
        if not cases:
            raise TypeError(
                f"match binding type {bind_type} is not a subset of {subject_type}"
            )

        result_slot = self._current_func.new_var("match_bind_variant_addr")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        result_slot.type = bind_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )

        merge_block = self._current_func.new_block("match_bind_variant_merge")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        case_blocks = [
            self._current_func.new_block(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
                f"match_bind_variant_case{source_index}"
            )
            for source_index, _, _ in cases
        ]
        trap_block = self._current_func.new_block("match_bind_variant_bad_tag")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract

        tag_var = self._current_func.new_var("match_bind_variant_tag")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(kind="const", value={"variant_type": subject_type}),
            )
        )
        for index, ((source_index, _, _), case_block) in enumerate(
            zip(cases, case_blocks)
        ):
            next_block = (
                self._current_func.new_block(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
                    f"match_bind_variant_check{index + 1}"
                )
                if index + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("match_bind_variant_is_tag")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=tag_var),
                    rhs=MirOperand(kind="const", value=source_index),
                )
            )
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(
                    kind="const", value=(case_block.label, next_block.label)
                ),
            )
            if index + 1 < len(cases):
                self._current_block = next_block  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract

        for case_block, (source_index, target_index, member_type) in zip(
            case_blocks, cases
        ):
            self._current_block = case_block  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            self._emit_variant_subset_binding_case(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
                subject_type=subject_type,
                subject_value=subject_value,
                bind_type=bind_type,
                merge_block=merge_block,
                result_slot=result_slot,
                source_index=source_index,
                target_index=target_index,
                member_type=member_type,
            )

        self._current_block = trap_block  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            MirInstr(opcode=Opcode.TRAP)
        )

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        result = self._current_func.new_var("match_bind_variant")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        result.type = bind_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result

    def _emit_variant_subset_binding_case(
        self: _MatchVariantSubsetHost,
        *,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
        merge_block: MirBasicBlock,
        result_slot: MirVar,
        source_index: int,
        target_index: int,
        member_type: HirType,
    ) -> None:
        """Emit unpack, repack, and merge jump for a variant subset case."""

        member_value = self._current_func.new_var("match_bind_variant_member")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        member_value.type = member_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            MirInstr(
                opcode=Opcode.VARIANT_UNWRAP,
                dest=member_value,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": subject_type,
                        "member_index": source_index,
                        "member_type": member_type,
                    },
                ),
            )
        )
        boxed = self._current_func.new_var("match_bind_variant_boxed")  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
        boxed.type = bind_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=boxed,
                lhs=MirOperand(kind="var", value=member_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": bind_type,
                        "selected_index": target_index,
                        "value_type": member_type,
                    },
                ),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=boxed),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-variant host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=merge_block.label),
        )
