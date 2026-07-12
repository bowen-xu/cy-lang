"""Expression helper 的 scalar_and_operator 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expr_utils import (
    HirArrayType,
    HirExpression,
    HirUnresolvedType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

class _ExpressionHelperScalarAndOperator01:
    """封装 scalar_and_operator 相关的 MIR helper。"""

    def _make_const_0(self, mf):
        v = mf.new_var("zero")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=v,
            lhs=MirOperand(kind='const', value=0), rhs=MirOperand(kind='const', value=0)))
        return v

    def _make_const_1(self, mf):
        v = mf.new_var("one")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=v,
            lhs=MirOperand(kind='const', value=1), rhs=MirOperand(kind='const', value=0)))
        return v

    def _zero_value(self, mf, typ):
        v = mf.new_var("zero")
        v.type = typ
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ZERO, dest=v,
            lhs=MirOperand(kind='const', value=0, type=typ),
        ))
        return v

    def _array_size(self, typ) -> int:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirArrayType):
            raise TypeError(f"Expected array type, got {typ}")
        size = typ.size
        if hasattr(size, "value"):
            size = size.value
        return int(size)

    def _emit_range_condition(self, cur_val: MirVar, end_val: MirVar, step_val: MirVar, step_expr: HirExpression | None) -> MirVar:
        mf = self._current_func
        if step_expr is None or self._is_positive_constant(step_expr):
            cmp_v = mf.new_var("cmp")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_LT, dest=cmp_v,
                lhs=MirOperand(kind='var', value=cur_val),
                rhs=MirOperand(kind='var', value=end_val)))
            return cmp_v
        if self._is_negative_constant(step_expr):
            cmp_v = mf.new_var("cmp")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_GT, dest=cmp_v,
                lhs=MirOperand(kind='var', value=cur_val),
                rhs=MirOperand(kind='var', value=end_val)))
            return cmp_v

        zero_v = self._make_const_0(mf)
        step_pos = mf.new_var("step_pos")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_GT, dest=step_pos,
            lhs=MirOperand(kind='var', value=step_val),
            rhs=MirOperand(kind='var', value=zero_v)))
        step_neg = mf.new_var("step_neg")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT, dest=step_neg,
            lhs=MirOperand(kind='var', value=step_val),
            rhs=MirOperand(kind='var', value=zero_v)))
        cur_lt_end = mf.new_var("cur_lt_end")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT, dest=cur_lt_end,
            lhs=MirOperand(kind='var', value=cur_val),
            rhs=MirOperand(kind='var', value=end_val)))
        cur_gt_end = mf.new_var("cur_gt_end")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_GT, dest=cur_gt_end,
            lhs=MirOperand(kind='var', value=cur_val),
            rhs=MirOperand(kind='var', value=end_val)))
        pos_ok = mf.new_var("range_pos_ok")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.AND, dest=pos_ok,
            lhs=MirOperand(kind='var', value=step_pos),
            rhs=MirOperand(kind='var', value=cur_lt_end)))
        neg_ok = mf.new_var("range_neg_ok")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.AND, dest=neg_ok,
            lhs=MirOperand(kind='var', value=step_neg),
            rhs=MirOperand(kind='var', value=cur_gt_end)))
        cond_v = mf.new_var("range_cond")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.OR, dest=cond_v,
            lhs=MirOperand(kind='var', value=pos_ok),
            rhs=MirOperand(kind='var', value=neg_ok)))
        return cond_v

    def _is_struct_type(self, type_ann) -> bool:
        """Check if a type annotation is a class (struct) type."""
        if type_ann is None:
            return False
        if isinstance(type_ann, HirUnresolvedType):
            # Check if the name is a known class
            return type_ann.name in self._class_fields
        return False

    def _class_name_from_type(self, typ) -> str | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None

    def _map_binop(self, op: str) -> Opcode:
        mapping = {
            '+': Opcode.ADD, '-': Opcode.SUB,
            '*': Opcode.MUL, '/': Opcode.DIV,
            '//': Opcode.IDIV, '%': Opcode.MOD,
            '==': Opcode.CMP_EQ, '!=': Opcode.CMP_NE,
            '<': Opcode.CMP_LT, '<=': Opcode.CMP_LE,
            '>': Opcode.CMP_GT, '>=': Opcode.CMP_GE,
            'and': Opcode.AND, 'or': Opcode.OR,
            '&': Opcode.AND, '|': Opcode.OR, '^': Opcode.XOR,
            '<<': Opcode.SHL, '>>': Opcode.SHR,
        }
        try:
            return mapping[op]
        except KeyError as exc:
            raise ValueError(f"Unsupported direct numeric opcode fallback for operator {op!r}") from exc

    def _get_operator_method(self, op: str) -> str | None:
        """Map an operator to the primitive method name used by grounding."""
        op_methods = {
            '+': '__add__', '-': '__sub__', '*': '__mul__', '/': '__div__',
            '//': '__truncdiv__', '%': '__mod__',
            '&': '__and__', '|': '__or__', '^': '__xor__',
            '<<': '__lshift__', '>>': '__rshift__',
            '==': '__eq__', '!=': '__ne__', '<': '__lt__', '<=': '__le__',
            '>': '__gt__', '>=': '__ge__',
            '[': '__getitem__',
        }
        return op_methods.get(op)

    def _emit_grounded_call(self, name: str, args: list[HirExpression]) -> MirVar:
        """Emit a MIR CALL to a grounded extern function."""
        lowered_args = [self._lower_expr(a)[0] for a in args]
        v = self._current_func.new_var("gcall")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=v,
            lhs=MirOperand(kind='const', value=name),
            rhs=MirOperand(kind='const', value=lowered_args),
        ))
        return v
