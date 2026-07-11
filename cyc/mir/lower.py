"""HIR → MIR lowering.

Transforms fully-resolved HIR into MIR (CFG + three-address code).
For the minimal subset, handles:
- Function definitions (entry/exit blocks)
- Integer/float literals
- Binary operations
- Return statements
- Variable declarations

Reading guide: this class is a dispatcher assembled from feature mixins. Start
with ``cyc.mir.ir`` for the data model, then read ``_lower_stmt`` here to learn
which mixin owns each language feature. Lowering should consume resolved HIR
metadata rather than redo name/type/overload decisions.
"""

from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirBreak,
    HirClass,
    HirContinue,
    HirCrefType,
    HirDel,
    HirDictType,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFuncType,
    HirFunction,
    HirGlobal,
    HirIf,
    HirListType,
    HirMatch,
    HirNonlocal,
    HirPass,
    HirRaise,
    HirRefType,
    HirReturn,
    HirSetType,
    HirStatement,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirVarDecl,
    HirVrefType,
    HirWhile,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.array_membership import ArrayMembershipLoweringMixin
from cyc.mir.assignments import AssignmentLoweringMixin
from cyc.mir.class_assign import ClassAssignLoweringMixin
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.expressions import ExpressionLoweringMixin
from cyc.mir.variables import VariableLoweringMixin
from cyc.mir.cleanup import CleanupLoweringMixin
from cyc.mir.contains_calls import ContainsCallLoweringMixin
from cyc.mir.control_flow import ControlFlowLoweringMixin
from cyc.mir.constructors import ConstructorCallLoweringMixin
from cyc.mir.dict_view_membership import DictViewMembershipLoweringMixin
from cyc.mir.dict_views import DictViewLoweringMixin
from cyc.mir.exceptions import ExceptionLoweringMixin
from cyc.mir.expression_calls import CallExpressionLoweringMixin
from cyc.mir.expression_constructors import ConstructorExpressionLoweringMixin
from cyc.mir.function_params import FunctionParamLoweringMixin
from cyc.mir.functions import FunctionLoweringMixin
from cyc.mir.globals import GlobalVariableLoweringMixin
from cyc.mir.list_membership import ListMembershipLoweringMixin
from cyc.mir.membership import MembershipExpressionLoweringMixin
from cyc.mir.lifetimes import LifetimeLoweringMixin
from cyc.mir.loops import LoopLoweringMixin
from cyc.mir.lvalues import LvalueLoweringMixin
from cyc.mir.reflection import ReflectionLoweringMixin
from cyc.mir.sequence_membership import SequenceMembershipLoweringMixin
from cyc.mir.tuple_membership import TupleMembershipLoweringMixin
from cyc.mir.tuples import TupleLoweringMixin
from cyc.mir.type_helpers import MirTypeHelperMixin
from cyc.mir.variants import VariantLoweringMixin


class MirLowerer(
    ArrayMembershipLoweringMixin,
    AssignmentLoweringMixin,
    ClassAssignLoweringMixin,
    CleanupLoweringMixin,
    ContainsCallLoweringMixin,
    ControlFlowLoweringMixin,
    ConstructorCallLoweringMixin,
    DictViewMembershipLoweringMixin,
    DictViewLoweringMixin,
    ExceptionLoweringMixin,
    CallExpressionLoweringMixin,
    ConstructorExpressionLoweringMixin,
    ExpressionHelperMixin,
    ExpressionLoweringMixin,
    FunctionParamLoweringMixin,
    FunctionLoweringMixin,
    GlobalVariableLoweringMixin,
    ListMembershipLoweringMixin,
    MembershipExpressionLoweringMixin,
    LifetimeLoweringMixin,
    LoopLoweringMixin,
    LvalueLoweringMixin,
    ReflectionLoweringMixin,
    SequenceMembershipLoweringMixin,
    TupleMembershipLoweringMixin,
    TupleLoweringMixin,
    VariableLoweringMixin,
    VariantLoweringMixin,
    MirTypeHelperMixin,
):
    """Lower HIR to MIR.

    The large inheritance list is intentional: each mixin owns one feature
    family, while this class owns shared state such as current block, scopes,
    cleanup stacks, exception context, and match narrowing maps.
    """
    
    def __init__(self):
        self._current_func: MirFunction | None = None
        self._current_block: MirBasicBlock | None = None
        self._var_map: dict[str, MirVar] = {}  # HIR var name → MIR var
        self._class_fields: dict[str, dict[str, int]] = {}  # class → {field: idx}
        self._class_methods: dict[str, set[str]] = {}  # class → mangled method names
        self._classes: dict[str, HirClass] = {}
        self._loop_stack: list[dict] = []  # {merge_label, continue_label, cleanup_start}
        self._for_depth = 0
        self._nested_functions: list[MirFunction] = []  # collected nested MIR functions
        self._nested_function_names: dict[int, str] = {}
        self._nested_function_counter = 0
        self._by_ref_capture_names: set[str] = set()
        self._global_var_map: dict[str, MirVar] = {}
        self._module_global_decls: list[HirVarDecl] = []
        self._global_init_stack: list[tuple[MirVar, HirType]] = []
        self._current_function_origin_module: str | None = None
        self._cleanup_vars: list[tuple[str, str, str | None]] = []  # (kind, var_name, metadata)
        self._scope_stack: list[int] = []  # lengths of _cleanup_vars at scope entry
        self._init_exception_lowering_state()
        self._grounding: GroundingSpace = grounding_for_module(None)
        self._match_narrowing_stack: list[dict[str, MirVar]] = []
        self._finally_stack: list[dict] = []
        self._constructor_initialized_fields_stack: list[set[str]] = []
        self._constructor_cleanup_context_stack: list[dict] = []
    
    def _lower_stmt(self, stmt: HirStatement):
        # Statement dispatch map for readers:
        # declarations/assignments -> variables/assignments mixins,
        # control flow -> control_flow/loops/exceptions mixins,
        # expressions -> expression helper/call/constructor mixins.
        if isinstance(stmt, HirVarDecl):
            self._lower_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            pass
        elif isinstance(stmt, HirReturn):
            self._lower_return(stmt)
        elif isinstance(stmt, HirExprStmt):
            self._lower_expr(stmt.expr)
        elif isinstance(stmt, HirAssign):
            self._lower_assign(stmt)
        elif isinstance(stmt, HirIf):
            self._lower_if(stmt)
        elif isinstance(stmt, HirMatch):
            self._lower_match(stmt)
        elif isinstance(stmt, HirWhile):
            self._lower_while(stmt)
        elif isinstance(stmt, HirFor):
            self._lower_for(stmt)
        elif isinstance(stmt, HirTry):
            self._lower_try(stmt)
        elif isinstance(stmt, HirRaise):
            if self._for_depth > 0 and self._is_stop_iteration_raise(stmt):
                self._lower_break()
                return
            self._lower_raise(stmt)
        elif isinstance(stmt, HirDel):
            self._lower_del(stmt)
        elif isinstance(stmt, HirNonlocal):
            pass
        elif isinstance(stmt, HirGlobal):
            pass
        elif isinstance(stmt, HirFunction):
            # Nested function: register for future lowering
            self._lower_nested_function(stmt)
        elif isinstance(stmt, HirBreak):
            self._lower_break()
        elif isinstance(stmt, HirContinue):
            self._lower_continue()
        elif isinstance(stmt, HirPass):
            pass

    def _emit_active_finally_bodies(self, *, target_check_label: str | None = None) -> None:
        if not self._finally_stack or self._current_block.terminator is not None:
            return
        frames = list(self._finally_stack)
        for frame in reversed(frames):
            if target_check_label is not None and frame.get("check_label") == target_check_label:
                break
            self._emit_finally_body(frame)
            if self._current_block.terminator is not None:
                break

    def _emit_finally_body(self, frame_or_body) -> None:
        body = frame_or_body.get("body") if isinstance(frame_or_body, dict) else frame_or_body
        if not body or self._current_block.terminator is not None:
            return
        saved_stack = self._finally_stack
        saved_try_stack = self._try_stack
        saved_exc_state = self._exc_state
        check_label = frame_or_body.get("check_label") if isinstance(frame_or_body, dict) else None
        finally_exc_state = frame_or_body.get("exc_state") if isinstance(frame_or_body, dict) else None
        pending_exception_state = frame_or_body.get("pending_exception_state") if isinstance(frame_or_body, dict) else None
        if isinstance(frame_or_body, dict) and saved_stack and saved_stack[-1] is frame_or_body:
            self._finally_stack = saved_stack[:-1]
        elif isinstance(frame_or_body, dict):
            self._finally_stack = [item for item in saved_stack if item is not frame_or_body]
        else:
            self._finally_stack = [item for item in saved_stack if item.get("body") is not body]
        if check_label is not None:
            self._try_stack = [item for item in saved_try_stack if item.get("check_label") != check_label]
        if finally_exc_state is not None:
            self._exc_state = finally_exc_state
        try:
            self._finally_pending_exception_stack.append(pending_exception_state)
            self._enter_scope()
            for stmt in body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(stmt)
            self._leave_scope()
        finally:
            self._finally_pending_exception_stack.pop()
            self._finally_stack = saved_stack
            self._try_stack = saved_try_stack
            self._exc_state = saved_exc_state

    def _lower_return(self, stmt: HirReturn) -> None:
        self._emit_finally_override_exception_cleanup()
        self._emit_zero_cost_finally_override_exception_cleanup()
        if self._current_block.terminator is not None:
            return

        mir_function = self._current_func
        assert mir_function is not None, "return lowering requires an active MIR function"
        if stmt.value and self._is_none_type(mir_function.return_type):
            self._lower_expr(stmt.value)
            if not self._emit_return_exit_cleanups():
                return
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        elif stmt.value:
            value, value_type = self._lower_expr(stmt.value)
            value = self._prepare_return_value(
                source_expr=stmt.value,
                value=value,
                value_type=value_type,
                mir_function=mir_function,
            )
            if not self._emit_return_exit_cleanups():
                return
            self._current_block.terminator = MirInstr(
                opcode=Opcode.RET,
                lhs=MirOperand(kind="var", value=value),
            )
        else:
            if not self._emit_return_exit_cleanups():
                return
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)

    def _prepare_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        """将表达式结果转换为符合函数返回所有权约定的 MIR 值。"""

        # 第一步：class/tuple 地址临时值只需物化；它们已有独立返回所有权。
        materialized = self._materialize_direct_return_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )
        if materialized is not None:
            return materialized

        # 第二步：按返回类型选择 copy/move 规则，并同步递归 callable ABI metadata。
        return_type = self._canonical_type(mir_function.return_type)
        if isinstance(return_type, HirArrayType):
            return self._prepare_array_return_value(value, mir_function)
        if isinstance(return_type, HirFuncType):
            return self._prepare_callable_return_value(value, mir_function)
        if isinstance(return_type, HirListType):
            return self._prepare_list_return_value(value, mir_function)
        if isinstance(return_type, HirDictType):
            return self._prepare_dict_return_value(value, mir_function)
        if isinstance(return_type, HirSetType):
            return self._prepare_set_return_value(value, mir_function)
        if isinstance(return_type, HirTupleType):
            return self._prepare_tuple_return_value(value, mir_function)
        if is_variant_family_type(return_type):
            return self._prepare_variant_return_value(value, mir_function)
        return value

    def _materialize_direct_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        """物化已有独立所有权的地址值；其他值交给类型专属路径。"""

        is_reference_return = isinstance(
            mir_function.return_type,
            (HirRefType, HirCrefType, HirVrefType),
        )
        if value.type_hint and not is_reference_return:
            loaded_value = mir_function.new_var("retval")
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=loaded_value,
                    lhs=MirOperand(kind="var", value=value),
                )
            )
            return loaded_value

        if not isinstance(source_expr, HirTupleLiteral):
            return None

        loaded_value = mir_function.new_var("retval")
        loaded_value.type = value_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        return loaded_value

    def _prepare_array_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """复制 array 返回值，并保留元素的递归 callable ABI metadata。"""

        loaded_value = mir_function.new_var("retval")
        loaded_value.type = mir_function.return_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded_value,
                lhs=MirOperand(kind="var", value=value),
            )
        )
        self._copy_callable_storage_abi_preserving_existing(loaded_value, value)
        return_storage_abi = (
            loaded_value.callable_storage_abi
            or value.callable_storage_abi
            or mir_function.return_callable_storage_abi
        )
        copied_value = mir_function.new_var("array_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, loaded_value)
        copied_value.callable_storage_abi = return_storage_abi
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        self._apply_projected_callable_storage_metadata(
            copied_value,
            mir_function.return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ARRAY_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=loaded_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        "callable_storage_abi": return_storage_abi,
                        **return_metadata,
                    },
                ),
            )
        )
        return copied_value

    def _prepare_callable_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 callable 环境；借用值则复制环境后再返回。"""

        if bool(getattr(value, "_callable_env_owned", False)):
            value._callable_env_moved = True
            return value

        copied_value = mir_function.new_var("callable_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi(copied_value, value)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALLABLE_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        "callable_storage_abi": value.callable_storage_abi,
                    },
                ),
            )
        )
        return copied_value

    def _prepare_list_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 list；借用值则复制 storage 与元素 ABI metadata。"""

        if bool(getattr(value, "_list_owned", False)):
            value._list_moved = True
            return value

        return_storage_abi = (
            value.callable_storage_abi or mir_function.return_callable_storage_abi
        )
        return_metadata = self._project_list_element_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("list_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            mir_function.return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        **return_metadata,
                        "callable_storage_abi": return_storage_abi,
                    },
                ),
            )
        )
        return copied_value

    def _prepare_dict_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 dict；借用值则复制 storage 与 value ABI metadata。"""

        if bool(getattr(value, "_dict_owned", False)):
            value._dict_moved = True
            return value

        return_storage_abi = (
            value.callable_storage_abi or mir_function.return_callable_storage_abi
        )
        return_metadata = self._project_dict_value_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("dict_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            mir_function.return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        **return_metadata,
                        "callable_storage_abi": return_storage_abi,
                    },
                ),
            )
        )
        return copied_value

    def _prepare_set_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 set；借用值则复制 storage 与元素 ABI metadata。"""

        if bool(getattr(value, "_set_owned", False)):
            value._set_moved = True
            return value

        return_storage_abi = (
            value.callable_storage_abi or mir_function.return_callable_storage_abi
        )
        return_metadata = self._project_set_element_callable_metadata(
            value,
            return_storage_abi,
        )
        copied_value = mir_function.new_var("set_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            mir_function.return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.SET_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        **return_metadata,
                        "callable_storage_abi": return_storage_abi,
                    },
                ),
            )
        )
        return copied_value

    def _prepare_tuple_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 tuple 环境；借用值则复制全部可表示的成员 ABI metadata。"""

        return_storage_abi = (
            value.callable_storage_abi or mir_function.return_callable_storage_abi
        )
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        tuple_elem_callable_abis = (
            value.tuple_elem_callable_abis
            or mir_function.return_tuple_elem_callable_abis
            or return_metadata.get("tuple_elem_callable_abis")
        )
        tuple_elem_list_elem_callable_abis = (
            value.tuple_elem_list_elem_callable_abis
            or return_metadata.get("tuple_elem_list_elem_callable_abis")
        )
        tuple_elem_tuple_elem_callable_abis = (
            value.tuple_elem_tuple_elem_callable_abis
            or return_metadata.get("tuple_elem_tuple_elem_callable_abis")
        )
        tuple_elem_dict_value_callable_abis = (
            value.tuple_elem_dict_value_callable_abis
            or return_metadata.get("tuple_elem_dict_value_callable_abis")
        )
        if bool(getattr(value, "_tuple_env_owned", False)):
            value._tuple_env_moved = True
            return value

        copied_value = mir_function.new_var("tuple_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        copied_value.tuple_elem_callable_abis = tuple_elem_callable_abis
        copied_value.tuple_elem_list_elem_callable_abis = tuple_elem_list_elem_callable_abis
        copied_value.tuple_elem_tuple_elem_callable_abis = tuple_elem_tuple_elem_callable_abis
        copied_value.tuple_elem_dict_value_callable_abis = tuple_elem_dict_value_callable_abis
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.TUPLE_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "type": mir_function.return_type,
                        "callable_storage_abi": return_storage_abi,
                        "tuple_elem_callable_abis": tuple_elem_callable_abis,
                        "tuple_elem_list_elem_callable_abis": (
                            tuple_elem_list_elem_callable_abis
                        ),
                        "tuple_elem_tuple_elem_callable_abis": (
                            tuple_elem_tuple_elem_callable_abis
                        ),
                        "tuple_elem_dict_value_callable_abis": (
                            tuple_elem_dict_value_callable_abis
                        ),
                    },
                ),
            )
        )
        return copied_value

    def _prepare_variant_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """移动自有 variant；借用值则复制 active member 与递归 ABI metadata。"""

        if bool(getattr(value, "_variant_owned", False)):
            value._variant_moved = True
            return value

        return_storage_abi = (
            value.callable_storage_abi or mir_function.return_callable_storage_abi
        )
        return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
        copied_value = mir_function.new_var("variant_ret")
        copied_value.type = mir_function.return_type
        self._copy_callable_storage_abi_preserving_existing(copied_value, value)
        copied_value.callable_storage_abi = return_storage_abi
        self._apply_projected_callable_storage_metadata(
            copied_value,
            mir_function.return_type,
            return_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_COPY,
                dest=copied_value,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": mir_function.return_type,
                        "callable_storage_abi": return_storage_abi,
                        **return_metadata,
                    },
                ),
            )
        )
        return copied_value

    def _emit_return_exit_cleanups(self) -> bool:
        """按 ABI 顺序执行 return 前清理，并报告当前路径是否仍可发出 RET。"""

        # 1. finally 可以用 return/raise 覆盖原 return；覆盖后不得继续当前路径。
        self._emit_active_finally_bodies()
        if self._current_block.terminator is not None:
            return False

        # 2. 确认路径仍返回后，再结束 catch 并按所有权顺序清理 payload 与局部值。
        self._emit_active_zero_cost_end_catch()
        self._emit_active_caught_exception_payload_cleanup()
        self._emit_function_exit_cleanups()
        return True
