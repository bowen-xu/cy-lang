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

    def _lower_return(self, stmt: HirReturn):
        self._emit_finally_override_exception_cleanup()
        self._emit_zero_cost_finally_override_exception_cleanup()
        if self._current_block.terminator is not None:
            return
        mf = self._current_func
        if stmt.value and self._is_none_type(mf.return_type):
            self._lower_expr(stmt.value)
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            self._emit_active_zero_cost_end_catch()
            self._emit_active_caught_exception_payload_cleanup()
            self._emit_function_exit_cleanups()
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        elif stmt.value:
            val, val_type = self._lower_expr(stmt.value)
            # If returning a struct alloca, load the struct value
            if hasattr(val, 'type_hint') and val.type_hint and not isinstance(mf.return_type, (HirRefType, HirCrefType, HirVrefType)):
                load_v = mf.new_var("retval")
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=load_v,
                    lhs=MirOperand(kind='var', value=val),
                ))
                val = load_v
            elif isinstance(stmt.value, HirTupleLiteral):
                load_v = mf.new_var("retval")
                load_v.type = val_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=load_v,
                    lhs=MirOperand(kind='var', value=val),
                ))
                val = load_v
            elif isinstance(self._canonical_type(mf.return_type), HirArrayType):
                load_v = mf.new_var("retval")
                load_v.type = mf.return_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=load_v,
                    lhs=MirOperand(kind='var', value=val),
                ))
                self._copy_callable_storage_abi_preserving_existing(load_v, val)
                return_storage_abi = (
                    getattr(load_v, "callable_storage_abi", None)
                    or getattr(val, "callable_storage_abi", None)
                    or getattr(mf, "return_callable_storage_abi", None)
                )
                copy_v = mf.new_var("array_ret")
                copy_v.type = mf.return_type
                self._copy_callable_storage_abi_preserving_existing(copy_v, load_v)
                copy_v.callable_storage_abi = return_storage_abi
                return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
                self._apply_projected_callable_storage_metadata(copy_v, mf.return_type, return_metadata)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.ARRAY_COPY,
                    dest=copy_v,
                    lhs=MirOperand(kind='var', value=load_v),
                    rhs=MirOperand(kind='const', value={
                        "type": mf.return_type,
                        "callable_storage_abi": return_storage_abi,
                        **return_metadata,
                    }),
                ))
                val = copy_v
            elif isinstance(self._canonical_type(mf.return_type), HirFuncType):
                if bool(getattr(val, "_callable_env_owned", False)):
                    val._callable_env_moved = True
                else:
                    copy_v = mf.new_var("callable_ret")
                    copy_v.type = mf.return_type
                    self._copy_callable_storage_abi(copy_v, val)
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CALLABLE_COPY,
                        dest=copy_v,
                        lhs=MirOperand(kind='var', value=val),
                        rhs=MirOperand(kind='const', value={
                            "type": mf.return_type,
                            "callable_storage_abi": getattr(val, "callable_storage_abi", None),
                        }),
                    ))
                    val = copy_v
            elif isinstance(self._canonical_type(mf.return_type), HirListType):
                if bool(getattr(val, "_list_owned", False)):
                    val._list_moved = True
                else:
                    return_storage_abi = (
                        getattr(val, "callable_storage_abi", None)
                        or getattr(mf, "return_callable_storage_abi", None)
                    )
                    return_metadata = self._project_list_element_callable_metadata(val, return_storage_abi)
                    copy_v = mf.new_var("list_ret")
                    copy_v.type = mf.return_type
                    self._copy_callable_storage_abi_preserving_existing(copy_v, val)
                    copy_v.callable_storage_abi = return_storage_abi
                    self._apply_projected_callable_storage_metadata(copy_v, mf.return_type, return_metadata)
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.LIST_COPY,
                        dest=copy_v,
                        lhs=MirOperand(kind='var', value=val),
                        rhs=MirOperand(kind='const', value={
                            "type": mf.return_type,
                            **return_metadata,
                            "callable_storage_abi": return_storage_abi,
                        }),
                    ))
                    val = copy_v
            elif isinstance(self._canonical_type(mf.return_type), HirDictType):
                if bool(getattr(val, "_dict_owned", False)):
                    val._dict_moved = True
                else:
                    return_storage_abi = (
                        getattr(val, "callable_storage_abi", None)
                        or getattr(mf, "return_callable_storage_abi", None)
                    )
                    return_metadata = self._project_dict_value_callable_metadata(val, return_storage_abi)
                    copy_v = mf.new_var("dict_ret")
                    copy_v.type = mf.return_type
                    self._copy_callable_storage_abi_preserving_existing(copy_v, val)
                    copy_v.callable_storage_abi = return_storage_abi
                    self._apply_projected_callable_storage_metadata(copy_v, mf.return_type, return_metadata)
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.DICT_COPY,
                        dest=copy_v,
                        lhs=MirOperand(kind='var', value=val),
                        rhs=MirOperand(kind='const', value={
                            "type": mf.return_type,
                            **return_metadata,
                            "callable_storage_abi": return_storage_abi,
                        }),
                    ))
                    val = copy_v
            elif isinstance(self._canonical_type(mf.return_type), HirSetType):
                if bool(getattr(val, "_set_owned", False)):
                    val._set_moved = True
                else:
                    return_storage_abi = (
                        getattr(val, "callable_storage_abi", None)
                        or getattr(mf, "return_callable_storage_abi", None)
                    )
                    return_metadata = self._project_set_element_callable_metadata(val, return_storage_abi)
                    copy_v = mf.new_var("set_ret")
                    copy_v.type = mf.return_type
                    self._copy_callable_storage_abi_preserving_existing(copy_v, val)
                    copy_v.callable_storage_abi = return_storage_abi
                    self._apply_projected_callable_storage_metadata(copy_v, mf.return_type, return_metadata)
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.SET_COPY,
                        dest=copy_v,
                        lhs=MirOperand(kind='var', value=val),
                        rhs=MirOperand(kind='const', value={
                            "type": mf.return_type,
                            **return_metadata,
                            "callable_storage_abi": return_storage_abi,
                        }),
                    ))
                    val = copy_v
            elif isinstance(self._canonical_type(mf.return_type), HirTupleType):
                return_storage_abi = (
                    getattr(val, "callable_storage_abi", None)
                    or getattr(mf, "return_callable_storage_abi", None)
                )
                return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
                tuple_elem_callable_abis = (
                    getattr(val, "tuple_elem_callable_abis", None)
                    or getattr(mf, "return_tuple_elem_callable_abis", None)
                    or return_metadata.get("tuple_elem_callable_abis")
                )
                tuple_elem_list_elem_callable_abis = (
                    getattr(val, "tuple_elem_list_elem_callable_abis", None)
                    or return_metadata.get("tuple_elem_list_elem_callable_abis")
                )
                tuple_elem_tuple_elem_callable_abis = (
                    getattr(val, "tuple_elem_tuple_elem_callable_abis", None)
                    or return_metadata.get("tuple_elem_tuple_elem_callable_abis")
                )
                tuple_elem_dict_value_callable_abis = (
                    getattr(val, "tuple_elem_dict_value_callable_abis", None)
                    or return_metadata.get("tuple_elem_dict_value_callable_abis")
                )
                if bool(getattr(val, "_tuple_env_owned", False)):
                    val._tuple_env_moved = True
                else:
                    copy_v = mf.new_var("tuple_ret")
                    copy_v.type = mf.return_type
                    self._copy_callable_storage_abi_preserving_existing(copy_v, val)
                    copy_v.callable_storage_abi = return_storage_abi
                    copy_v.tuple_elem_callable_abis = tuple_elem_callable_abis
                    copy_v.tuple_elem_list_elem_callable_abis = tuple_elem_list_elem_callable_abis
                    copy_v.tuple_elem_tuple_elem_callable_abis = tuple_elem_tuple_elem_callable_abis
                    copy_v.tuple_elem_dict_value_callable_abis = tuple_elem_dict_value_callable_abis
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.TUPLE_COPY,
                        dest=copy_v,
                        lhs=MirOperand(kind='var', value=val),
                        rhs=MirOperand(kind='const', value={
                            "type": mf.return_type,
                            "callable_storage_abi": return_storage_abi,
                            "tuple_elem_callable_abis": tuple_elem_callable_abis,
                            "tuple_elem_list_elem_callable_abis": tuple_elem_list_elem_callable_abis,
                            "tuple_elem_tuple_elem_callable_abis": tuple_elem_tuple_elem_callable_abis,
                            "tuple_elem_dict_value_callable_abis": tuple_elem_dict_value_callable_abis,
                        }),
                    ))
                    val = copy_v
            elif is_variant_family_type(self._canonical_type(mf.return_type)):
                if bool(getattr(val, "_variant_owned", False)):
                    val._variant_moved = True
                else:
                    return_storage_abi = (
                        getattr(val, "callable_storage_abi", None)
                        or getattr(mf, "return_callable_storage_abi", None)
                    )
                    return_metadata = project_callable_storage_fields_for_abi(return_storage_abi)
                    copy_v = mf.new_var("variant_ret")
                    copy_v.type = mf.return_type
                    self._copy_callable_storage_abi_preserving_existing(copy_v, val)
                    copy_v.callable_storage_abi = return_storage_abi
                    self._apply_projected_callable_storage_metadata(copy_v, mf.return_type, return_metadata)
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.VARIANT_COPY,
                        dest=copy_v,
                        lhs=MirOperand(kind='var', value=val),
                        rhs=MirOperand(kind='const', value={
                            "variant_type": mf.return_type,
                            "callable_storage_abi": return_storage_abi,
                            **return_metadata,
                        }),
                    ))
                    val = copy_v
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            self._emit_active_zero_cost_end_catch()
            self._emit_active_caught_exception_payload_cleanup()
            self._emit_function_exit_cleanups()
            self._current_block.terminator = MirInstr(
                opcode=Opcode.RET,
                lhs=MirOperand(kind='var', value=val),
            )
        else:
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            self._emit_active_zero_cost_end_catch()
            self._emit_active_caught_exception_payload_cleanup()
            self._emit_function_exit_cleanups()
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
    
