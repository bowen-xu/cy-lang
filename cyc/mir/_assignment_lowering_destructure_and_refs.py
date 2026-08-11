"""Assignment lowering 的 tuple 解构与引用算术职责分片。"""

from __future__ import annotations

from typing import override

from cyc.hir.nodes import (
    HirAssign,
    HirExpression,
    HirNameRef,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVarDecl,
)
from cyc.mir._assignment_lowering_contract import AssignmentLoweringContext
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["AssignmentDestructureAndReferenceLoweringMixin"]


class AssignmentDestructureAndReferenceLoweringMixin(AssignmentLoweringContext):
    """降低 tuple 解构赋值和 ref 指针运算。"""

    @override
    def _lower_tuple_destructure(
        self,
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
        # tuple literal 已降低为 alloca 指针；
        # 其他 tuple 值需先落栈再取元素地址。
        if not isinstance(stmt.value, HirTupleLiteral):
            tuple_ptr = self._current_func.new_var("tuple_tmp")
            tuple_ptr.type = val_type or tuple_type
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=tuple_ptr)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=val),
                    rhs=MirOperand(kind="var", value=tuple_ptr),
                )
            )

        for index, target in enumerate(stmt.target.elements):
            elem_type = tuple_type.elements[index]
            self._ensure_destructure_target_storage(target, elem_type)
            gep_var = self._current_func.new_var("tup_gep")
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=gep_var,
                    lhs=MirOperand(kind="var", value=tuple_ptr),
                    rhs=MirOperand(kind="const", value=index),
                )
            )
            elem_var = self._current_func.new_var("tup_elem")
            elem_var.type = elem_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_var,
                    lhs=MirOperand(kind="var", value=gep_var),
                )
            )
            self._store_destructured_value(target, elem_var)

    def _ensure_destructure_target_storage(
        self,
        target: HirExpression,
        elem_type: HirType,
    ) -> None:
        if not isinstance(target, HirNameRef) or target.name in self._var_map:
            return
        resolved = target.resolved_def
        if not isinstance(resolved, HirVarDecl) or resolved.is_global:
            return

        # 普通显式局部变量在声明阶段已分配；
        # 缺席的是解构赋值隐式引入的局部槽。
        alloc_var = MirVar(name=f"%{target.name}_addr", type=elem_type)
        self._current_func.locals.append(alloc_var)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
        )
        self._var_map[target.name] = alloc_var

    def _store_destructured_value(
        self,
        target: HirExpression,
        val: MirVar,
    ) -> None:
        self._store_to_existing_target(target, val)

    @override
    def _lower_ref_ptr_arith(
        self,
        stmt: HirAssign,
        alloc: MirVar,
        val: MirVar,
    ) -> None:
        """降低 ref 指针算术，并将 GEP 结果写回原槽位。"""

        del stmt, val
        gep_var = self._current_func.new_var("gep")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=gep_var,
                lhs=MirOperand(kind="var", value=alloc),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=gep_var),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
