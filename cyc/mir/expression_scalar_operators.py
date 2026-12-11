"""Scalar construction, range, and operator mapping for expression helpers."""

from __future__ import annotations

from typing import cast

__all__: list[str] = ["ExpressionScalarOperatorMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirExpression,
    HirLiteral,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.control_flow_static_conditions import (
    is_negative_constant,
    is_positive_constant,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class ExpressionScalarOperatorMixin:
    """Encapsulate MIR helpers related to scalar_and_operator."""

    def _make_const_0(self: ExpressionHelperHost, function: MirFunction) -> MirVar:
        value = function.new_var("zero")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=value,
                lhs=MirOperand(kind="const", value=0),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return value

    def _make_const_1(self: ExpressionHelperHost, function: MirFunction) -> MirVar:
        value = function.new_var("one")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=value,
                lhs=MirOperand(kind="const", value=1),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return value

    def _zero_value(
        self: ExpressionHelperHost, function: MirFunction, value_type: HirType | None
    ) -> MirVar:
        value = function.new_var("zero")
        value.type = value_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ZERO,
                dest=value,
                lhs=MirOperand(kind="const", value=0, type=value_type),
            )
        )
        return value

    def _array_size(self: ExpressionHelperHost, value_type: HirType | None) -> int:
        value_type = self._canonical_type(value_type)
        if not isinstance(value_type, HirArrayType):
            raise TypeError(f"Expected array type, got {value_type}")
        size = cast(object, value_type.size)
        if isinstance(size, HirLiteral):
            size = cast(object, size.value)
        if not isinstance(size, int):
            raise TypeError(f"Expected integer array size, got {size!r}")
        return size

    def _emit_range_condition(
        self: ExpressionHelperHost,
        current: MirVar,
        end: MirVar,
        step: MirVar,
        step_expr: HirExpression | None,
    ) -> MirVar:
        function = self._current_func
        if step_expr is None or is_positive_constant(step_expr):
            result = function.new_var("cmp")
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_LT,
                    dest=result,
                    lhs=MirOperand(kind="var", value=current),
                    rhs=MirOperand(kind="var", value=end),
                )
            )
            return result
        if is_negative_constant(step_expr):
            result = function.new_var("cmp")
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_GT,
                    dest=result,
                    lhs=MirOperand(kind="var", value=current),
                    rhs=MirOperand(kind="var", value=end),
                )
            )
            return result

        zero = self._make_const_0(function)
        step_pos = function.new_var("step_pos")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_GT,
                dest=step_pos,
                lhs=MirOperand(kind="var", value=step),
                rhs=MirOperand(kind="var", value=zero),
            )
        )
        step_neg = function.new_var("step_neg")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=step_neg,
                lhs=MirOperand(kind="var", value=step),
                rhs=MirOperand(kind="var", value=zero),
            )
        )
        cur_lt_end = function.new_var("cur_lt_end")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cur_lt_end,
                lhs=MirOperand(kind="var", value=current),
                rhs=MirOperand(kind="var", value=end),
            )
        )
        cur_gt_end = function.new_var("cur_gt_end")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_GT,
                dest=cur_gt_end,
                lhs=MirOperand(kind="var", value=current),
                rhs=MirOperand(kind="var", value=end),
            )
        )
        pos_ok = function.new_var("range_pos_ok")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.AND,
                dest=pos_ok,
                lhs=MirOperand(kind="var", value=step_pos),
                rhs=MirOperand(kind="var", value=cur_lt_end),
            )
        )
        neg_ok = function.new_var("range_neg_ok")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.AND,
                dest=neg_ok,
                lhs=MirOperand(kind="var", value=step_neg),
                rhs=MirOperand(kind="var", value=cur_gt_end),
            )
        )
        cond_v = function.new_var("range_cond")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.OR,
                dest=cond_v,
                lhs=MirOperand(kind="var", value=pos_ok),
                rhs=MirOperand(kind="var", value=neg_ok),
            )
        )
        return cond_v

    def _is_struct_type(self: ExpressionHelperHost, type_ann: HirType | None) -> bool:
        """Check if a type annotation is a class (struct) type."""
        if type_ann is None:
            return False
        if isinstance(type_ann, HirUnresolvedType):
            # Check if the name is a known class
            return type_ann.name in self._class_fields
        return False

    def _class_name_from_type(
        self: FunctionLoweringHost,
        typ: HirType | None,
    ) -> str | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None

    def _map_binop(self: ExpressionHelperHost, op: str) -> Opcode:
        mapping = {
            "+": Opcode.ADD,
            "-": Opcode.SUB,
            "*": Opcode.MUL,
            "/": Opcode.DIV,
            "//": Opcode.IDIV,
            "%": Opcode.MOD,
            "==": Opcode.CMP_EQ,
            "!=": Opcode.CMP_NE,
            "<": Opcode.CMP_LT,
            "<=": Opcode.CMP_LE,
            ">": Opcode.CMP_GT,
            ">=": Opcode.CMP_GE,
            "and": Opcode.AND,
            "or": Opcode.OR,
            "&": Opcode.AND,
            "|": Opcode.OR,
            "^": Opcode.XOR,
            "<<": Opcode.SHL,
            ">>": Opcode.SHR,
        }
        try:
            return mapping[op]
        except KeyError as exc:
            raise ValueError(
                f"Unsupported direct numeric opcode fallback for operator {op!r}"
            ) from exc

    def _get_operator_method(self: ExpressionHelperHost, op: str) -> str | None:
        """Map an operator to the primitive method name used by grounding."""
        op_methods = {
            "+": "__add__",
            "-": "__sub__",
            "*": "__mul__",
            "/": "__div__",
            "//": "__truncdiv__",
            "%": "__mod__",
            "&": "__and__",
            "|": "__or__",
            "^": "__xor__",
            "<<": "__lshift__",
            ">>": "__rshift__",
            "==": "__eq__",
            "!=": "__ne__",
            "<": "__lt__",
            "<=": "__le__",
            ">": "__gt__",
            ">=": "__ge__",
            "[": "__getitem__",
        }
        return op_methods.get(op)

    def _emit_grounded_call(
        self: ExpressionHelperHost, name: str, args: list[HirExpression]
    ) -> MirVar:
        """Emit a MIR CALL to a grounded extern function."""
        lowered_args = [self._lower_expr(a)[0] for a in args]
        v = self._current_func.new_var("gcall")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                dest=v,
                lhs=MirOperand(kind="const", value=name),
                rhs=MirOperand(kind="const", value=lowered_args),
            )
        )
        return v
