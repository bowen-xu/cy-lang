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

from cyc.hir.exception_effects import ExceptionEffectSummary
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
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.expressions import ExpressionLoweringMixin
from cyc.mir.variables import VariableLoweringMixin
from cyc.mir.cleanup import CleanupLoweringMixin
from cyc.mir.cleanup_contract import (
    CleanupEntry,
    CleanupLoopInfo,
    CleanupRangeContext,
)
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
from cyc.mir.lowering_capabilities import validate_mir_lowering_capabilities
from cyc.mir.loops import LoopLoweringMixin
from cyc.mir.lvalues import LvalueLoweringMixin
from cyc.mir.reflection import ReflectionLoweringMixin
from cyc.mir.sequence_membership import SequenceMembershipLoweringMixin
from cyc.mir.tuple_membership import TupleMembershipLoweringMixin
from cyc.mir.tuples import TupleLoweringMixin
from cyc.mir.type_helpers import MirTypeHelperMixin
from cyc.mir.variants import VariantLoweringMixin

from ._mir_lowerer_statements_and_finally import _MirLowererStatementsAndFinally
from ._mir_lowerer_return_dispatch import _MirLowererReturnDispatch
from ._mir_lowerer_container_returns import _MirLowererContainerReturns
from ._mir_lowerer_aggregate_returns import _MirLowererAggregateReturns

__all__: list[str] = ["MirLowerer"]


class MirLowerer(
    _MirLowererStatementsAndFinally,
    _MirLowererReturnDispatch,
    _MirLowererContainerReturns,
    _MirLowererAggregateReturns,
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
        # Step 1：先校验 ownership/ABI/unwind 能力，避免缺失 mixin 时静默选择不安全默认值。
        validate_mir_lowering_capabilities(self)
        self._current_func: MirFunction | None = None
        self._current_block: MirBasicBlock | None = None
        self._var_map: dict[str, MirVar] = {}  # HIR var name → MIR var
        self._class_fields: dict[str, dict[str, int]] = {}  # class → {field: idx}
        self._class_methods: dict[str, set[str]] = {}  # class → mangled method names
        self._classes: dict[str, HirClass] = {}
        self._loop_stack: list[CleanupLoopInfo] = []
        self._for_depth = 0
        self._nested_functions: list[MirFunction] = []  # collected nested MIR functions
        self._nested_function_names: dict[int, str] = {}
        self._nested_function_counter = 0
        self._by_ref_capture_names: set[str] = set()
        self._global_var_map: dict[str, MirVar] = {}
        self._module_global_decls: list[HirVarDecl] = []
        self._global_init_stack: list[tuple[MirVar, HirType]] = []
        self._current_function_origin_module: str | None = None
        self._cleanup_vars: list[CleanupEntry] = []
        self._scope_stack: list[int] = []
        self._active_cleanup_range_context: CleanupRangeContext | None = None
        self._emitting_zero_cost_cleanup_landing: bool = False
        self._external_dependency_value_type_names: set[str] = set()
        self._init_exception_lowering_state()
        self._grounding: GroundingSpace = grounding_for_module(None)
        self._match_narrowing_stack: list[dict[str, MirVar]] = []
        self._expected_clean_callable_type_stack: list[HirType | None] = []
        self._expected_clean_container_type_stack: list[HirType] = []
        self._expected_tuple_elem_callable_abis_stack: list[tuple[str | None, ...]] = []
        self._force_legacy_callable_value_stack: list[bool] = []
        self._finally_stack: list[dict] = []
        self._constructor_initialized_fields_stack: list[set[str]] = []
        self._constructor_cleanup_context_stack: list[ConstructorCleanupContext] = []
        # HIR 已完成语义解析后 effect 不再变化；按 function identity 缓存根查询，
        # 避免 eligibility 与各 lowering consumer 重复遍历同一调用图。
        self._exception_effect_summary_cache: dict[int, ExceptionEffectSummary] = {}
        self._control_flow_effect_summary_cache: dict[int, ExceptionEffectSummary] = {}
