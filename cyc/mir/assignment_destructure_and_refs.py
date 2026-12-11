"""Tuple destructuring and reference arithmetic slice for assignment lowering."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAssign,
    HirExpression,
    HirNameRef,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVarDecl,
)
from cyc.mir.assignment_lowering_contract import AssignmentLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["AssignmentDestructureAndReferenceMixin"]


class AssignmentDestructureAndReferenceMixin:
    """Lower tuple destructuring assignments and ref pointer arithmetic."""

    def _lower_tuple_destructure(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
        val: MirVar,
        val_type: HirType | None,
    ) -> None:
        if not isinstance(stmt.target, HirTupleLiteral):
            return
        tuple_type = stmt.value.resolved_type
        if not isinstance(tuple_type, HirTupleType):
            raise TypeError("Cannot destructure non-tuple value")

        tuple_ptr = val
        # Tuple literals are already lowered to alloca pointers;
        # other tuple values must spill to the stack before taking element addresses.
        if not isinstance(stmt.value, HirTupleLiteral):
            # Cross-responsibility host contract.
            tuple_ptr = self._current_func.new_var(  # pyright: ignore[reportPrivateUsage]
                "tuple_tmp"
            )
            tuple_ptr.type = val_type or tuple_type
            # Cross-responsibility host contract.
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
                MirInstr(opcode=Opcode.ALLOCA, dest=tuple_ptr)
            )
            # Cross-responsibility host contract.
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=val),
                    rhs=MirOperand(kind="var", value=tuple_ptr),
                )
            )

        for index, target in enumerate(stmt.target.elements):
            elem_type = tuple_type.elements[index]
            # Cross-responsibility host contract.
            self._ensure_destructure_target_storage(  # pyright: ignore[reportPrivateUsage]
                target, elem_type
            )
            # Cross-responsibility host contract.
            gep_var = self._current_func.new_var(  # pyright: ignore[reportPrivateUsage]
                "tup_gep"
            )
            # Cross-responsibility host contract.
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=gep_var,
                    lhs=MirOperand(kind="var", value=tuple_ptr),
                    rhs=MirOperand(kind="const", value=index),
                )
            )
            # Cross-responsibility host contract.
            elem_var = self._current_func.new_var(  # pyright: ignore[reportPrivateUsage]
                "tup_elem"
            )
            elem_var.type = elem_type
            # Cross-responsibility host contract.
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_var,
                    lhs=MirOperand(kind="var", value=gep_var),
                )
            )
            # Cross-responsibility host contract.
            self._store_destructured_value(  # pyright: ignore[reportPrivateUsage]
                target, elem_var
            )

    def _ensure_destructure_target_storage(
        self: AssignmentLoweringHost,
        target: HirExpression,
        elem_type: HirType,
    ) -> None:
        # Cross-responsibility host contract.
        var_map = self._var_map  # pyright: ignore[reportPrivateUsage]
        if not isinstance(target, HirNameRef) or target.name in var_map:
            return
        resolved = target.resolved_def
        if not isinstance(resolved, HirVarDecl) or resolved.is_global:
            return

        # Regular explicit local variables are allocated at declaration time;
        # missing slots are locals implicitly introduced by destructuring assignment.
        alloc_var = MirVar(name=f"%{target.name}_addr", type=elem_type)
        # Cross-responsibility host contract.
        self._current_func.locals.append(  # pyright: ignore[reportPrivateUsage]
            alloc_var
        )
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
        )
        # Cross-responsibility host contract.
        self._var_map[target.name] = alloc_var  # pyright: ignore[reportPrivateUsage]

    def _store_destructured_value(
        self: AssignmentLoweringHost,
        target: HirExpression,
        val: MirVar,
    ) -> None:
        # Cross-responsibility host contract.
        self._store_to_existing_target(  # pyright: ignore[reportPrivateUsage]
            target, val
        )

    def _lower_ref_ptr_arith(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
        alloc: MirVar,
        val: MirVar,
    ) -> None:
        """Lower ref pointer arithmetic and store the GEP result back into the original slot."""

        del stmt, val
        # Cross-responsibility host contract.
        gep_var = self._current_func.new_var(  # pyright: ignore[reportPrivateUsage]
            "gep"
        )
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.GEP,
                dest=gep_var,
                lhs=MirOperand(kind="var", value=alloc),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=gep_var),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
