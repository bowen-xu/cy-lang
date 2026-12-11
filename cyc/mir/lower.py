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

from collections.abc import Sequence
from contextlib import AbstractContextManager
from typing import Literal, cast, override

from cyc.hir.class_assignment import ClassAssignmentOwner
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirBinOp,
    HirCall,
    HirClass,
    HirDel,
    HirDictType,
    HirExpression,
    HirFor,
    HirFunction,
    HirFuncType,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirListType,
    HirMatch,
    HirMatchCase,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirReturn,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTry,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirWhile,
)
from cyc.mir.array_membership import (
    const_array_membership_bool,
    lower_array_membership,
    lower_array_membership_elem,
    or_array_membership_bool,
)
from cyc.mir.array_membership_host import ArrayMembershipLoweringHost
from cyc.mir.assignment_lowering_contract import AssignmentLoweringHost
from cyc.mir.assignment_lowering_orchestration import AssignmentLoweringOrchestrator
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.class_assign import (
    ClassAssignLoweringHost,
    class_assign_callee,
    emit_class_assign,
    emit_class_assign_call,
    emit_class_assign_for_decl,
    emit_class_assign_from_vars,
)
from cyc.mir.cleanup import CleanupLoweringMixin
from cyc.mir.cleanup_contract import (
    CleanupEntry,
    CleanupLoopInfo,
    CleanupLoweringContext,
)
from cyc.mir.cleanup_scope_stack import CleanupScopeLoweringOrchestrator
from cyc.mir.cleanup_state import MirCleanupLoweringState
from cyc.mir.constructors import (
    ConstructorCallLoweringHost,
    constructor_call_needs_owned_arg_cleanup,
    constructor_class_for_call,
    constructor_name,
    direct_constructor_call,
    emit_constructor_call,
    lower_constructor_arg_exprs,
    resolved_constructor_for_call,
)
from cyc.mir.contains_calls import (
    ContainsCallLoweringHost,
    lower_builtin_contains_method_call,
    lower_hash_container_contains,
)
from cyc.mir.control_flow import (
    ControlFlowLoweringOrchestrator,
)
from cyc.mir.dict_view_membership import DictViewMembershipLoweringOrchestrator
from cyc.mir.dict_views import DictViewLoweringOrchestrator
from cyc.mir.eh import MirLandingPad
from cyc.mir.exception_dispatch import ExceptionLoweringOrchestrator
from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.exception_lowering_state import MirExceptionLoweringState
from cyc.mir.exceptions import ExceptionLoweringMixin
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.expression_calls import CallExpressionLoweringMixin
from cyc.mir.expression_constructors import ConstructorExpressionLoweringMixin
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_host import ExpressionLoweringContext
from cyc.mir.expressions import ExpressionLoweringMixin
from cyc.mir.function_contract import (
    FunctionExecutionState,
    MirCallableStorageState,
    MirFunctionContextState,
    MirLoopState,
    MirLoweringAnalysisState,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.function_module_orchestration import MirModuleLoweringOrchestrator
from cyc.mir.function_params import FunctionParamLoweringOrchestrator
from cyc.mir.functions import FunctionLoweringMixin
from cyc.mir.globals import GlobalVariableLoweringOrchestrator
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirGlobalVar,
    MirModule,
    MirVar,
)
from cyc.mir.lifetime_array_allocations import (
    LifetimeArrayAllocationKernel,
    NewArrayMetadata,
)
from cyc.mir.lifetimes import (
    LifetimeLoweringHost,
    LifetimeLoweringKernel,
    LifetimeLoweringOrchestrator,
)
from cyc.mir.list_membership import (
    ListMembershipLoweringHost,
    ListMembershipLoweringOrchestrator,
)
from cyc.mir.loops import (
    LoopLoweringHost,
    LoopLoweringMixin,
    LoopLoweringOrchestrator,
)
from cyc.mir.lower_aggregate_returns import AggregateReturnLoweringOrchestrator
from cyc.mir.lower_container_returns import ContainerReturnLoweringOrchestrator
from cyc.mir.lower_contract import FinallyBody, FinallyFrame
from cyc.mir.lower_host import LoweringHost
from cyc.mir.lower_return_dispatch import ReturnDispatchLoweringOrchestrator
from cyc.mir.lower_statement_finally import StatementFinallyLoweringOrchestrator
from cyc.mir.lowering_capabilities import validate_mir_lowering_capabilities
from cyc.mir.lowering_collaborators import (
    MirLoweringCollaboratorContext,
    MirLoweringCollaborators,
)
from cyc.mir.lowering_module_session import MirLoweringModuleSession
from cyc.mir.lowering_session import MirLoweringSession
from cyc.mir.lowering_session_facade import MirLoweringSessionFacade
from cyc.mir.lvalue_host import LvalueLoweringHost
from cyc.mir.match_control_flow_host import MatchControlFlowHost
from cyc.mir.match_pattern_contract import VrefExtractTypeCheckMetadata
from cyc.mir.membership import (
    MembershipExpressionLoweringHost,
    lower_membership_expr,
    lower_positive_membership_expr,
)
from cyc.mir.reflection import ReflectionLoweringOrchestrator
from cyc.mir.sequence_membership import (
    SequenceMembershipLoweringHost,
    lower_sequence_protocol_membership,
)
from cyc.mir.tuple_contract import TupleLoweringHost
from cyc.mir.tuple_membership import (
    TupleMembershipLoweringHost,
    lower_tuple_membership,
    lower_tuple_membership_elem,
    tuple_membership_elem_comparable,
)
from cyc.mir.tuples import TupleLoweringOrchestrator
from cyc.mir.type_helpers import MirTypeHelperMixin
from cyc.mir.variables import (
    VariableLoweringOrchestrator,
    callable_decl_has_later_legacy_redefinition_kernel,
    callable_name_has_later_legacy_assignment_kernel,
    callable_param_has_later_legacy_redefinition_kernel,
    function_alias_has_duck_params_kernel,
    function_alias_is_runtime_value_kernel,
    invalidate_match_narrowing_for_var_redefinition_kernel,
    is_ref_like_type_kernel,
    lower_ctor_var_decl_kernel,
    lower_runtime_function_alias_decl_kernel,
    lower_var_initializer_kernel,
    lower_var_redefinition_kernel,
    tuple_initializer_source_callable_abis_kernel,
    tuple_iterator_decl_callable_abis_kernel,
)
from cyc.mir.variants import VariantLoweringMixin

__all__: list[str] = ["MirLowerer"]


class MirLowerer(  # pyright: ignore[reportIncompatibleMethodOverride]  # static overloads from narrow host contracts are composed explicitly at runtime
    MirLoweringSessionFacade,
    CleanupLoweringMixin,
    ExceptionLoweringMixin,
    CallExpressionLoweringMixin,
    ConstructorExpressionLoweringMixin,
    ExpressionHelperMixin,
    ExpressionLoweringMixin,
    FunctionLoweringMixin,
    LoopLoweringMixin,
    VariantLoweringMixin,
    MirTypeHelperMixin,
):
    """Lower HIR to MIR.

    The large inheritance list is intentional: each mixin owns one feature
    family, while this class owns shared state such as current block, scopes,
    cleanup stacks, exception context, and match narrowing maps.
    """

    _session: MirLoweringSession

    def _lower_array_membership(
        self,
        array_expr: HirExpression,
        needle_expr: HirExpression,
        array_type: HirArrayType,
    ) -> MirVar:
        """Lower fixed-array membership checks via the array-membership collaborator."""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return lower_array_membership(host, array_expr, needle_expr, array_type)

    @override
    def _lower_builtin_contains_method_call(
        self,
        expr: HirCall,
    ) -> tuple[MirVar, HirType] | None:
        """Dispatch container contains calls via the explicit contains collaborator."""

        host = cast(ContainsCallLoweringHost, cast(object, self))
        return lower_builtin_contains_method_call(host, expr)

    def _lower_list_membership(
        self,
        list_expr: HirExpression,
        needle_expr: HirExpression,
        list_type: HirListType,
    ) -> MirVar:
        """Lower list membership via the explicit list-membership collaborator."""

        return self._list_membership_orchestrator.lower(
            list_expr, needle_expr, list_type
        )

    def _lower_dict_view_membership(
        self,
        expr: HirExpression,
        needle_expr: HirExpression,
    ) -> MirVar:
        """Lower membership via the explicit dict-view collaborator."""

        return self._dict_view_membership_orchestrator.lower(expr, needle_expr)

    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        """Check the view type via the dict-view collaborator."""

        return self._dict_view_orchestrator.is_dict_view_type(typ)

    def _dict_view_source_expr(self, expr: HirExpression) -> HirExpression:
        """Extract the source expression via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_source_expr(expr)

    @override
    def _lower_dict_view_expr(
        self, expr: HirCall
    ) -> tuple[MirVar, HirUnresolvedType] | None:
        """Lower view construction via the dict-view collaborator."""

        return self._dict_view_orchestrator.lower_dict_view_expr(expr)

    def _init_dict_view_storage(
        self,
        expr: HirCall,
        view_var: MirVar,
        view_type: HirType | None = None,
    ) -> None:
        """Initialize view storage via the dict-view collaborator."""

        self._dict_view_orchestrator.init_dict_view_storage(expr, view_var, view_type)

    def _lower_dict_view_source(self, expr: HirExpression) -> MirVar:
        """Lower the view source via the dict-view collaborator."""

        return self._dict_view_orchestrator.lower_dict_view_source(expr)

    def _dict_view_storage_type(self, typ: HirType | None) -> HirType:
        """Return the view storage type via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_storage_type(typ)

    def _dict_view_dict_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """Return the inner dict slot via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_dict_slot(view_var, view_type)

    def _dict_view_owned_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """Return the ownership slot via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_owned_slot(view_var, view_type)

    def _load_dict_view_dict(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """Load the underlying dict via the dict-view collaborator."""

        return self._dict_view_orchestrator.load_dict_view_dict(view_var, view_type)

    def _dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType:
        """Return the key type via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_key_type(view_type)

    def _dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType:
        """Return the value type via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_value_type(view_type)

    def _dict_view_iter_type(self, view_type: HirUnresolvedType) -> HirType:
        """Return the iteration type via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_iter_type(view_type)

    def _lower_for_dict_view(
        self, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        """Lower direct view iteration via the dict-view collaborator."""

        self._dict_view_orchestrator.lower_for_dict_view(stmt, view_type)

    def _lower_for_enumerate_dict_view(
        self, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        """Lower enumerate view iteration via the dict-view collaborator."""

        self._dict_view_orchestrator.lower_for_enumerate_dict_view(stmt, view_type)

    def _lower_dict_view_index_loop(
        self,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        """Lower an index loop via the dict-view collaborator."""

        self._dict_view_orchestrator.lower_dict_view_index_loop(
            stmt, dict_var, view_type, target_specs
        )

    def _prepare_dict_view_loop_targets(
        self,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
        dict_var: MirVar,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        """Prepare loop targets via the dict-view collaborator."""

        return self._dict_view_orchestrator.prepare_dict_view_loop_targets(
            view_type, target_specs, dict_var
        )

    def _initialize_dict_view_loop(
        self, dict_var: MirVar, int64_type: HirPrimitiveType
    ) -> tuple[MirVar, MirVar]:
        """Initialize loop state via the dict-view collaborator."""

        return self._dict_view_orchestrator.initialize_dict_view_loop(
            dict_var, int64_type
        )

    def _create_dict_view_loop_blocks(
        self,
    ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]:
        """Create loop blocks via the dict-view collaborator."""

        return self._dict_view_orchestrator.create_dict_view_loop_blocks()

    def _emit_dict_view_loop_condition(
        self,
        cond_block: MirBasicBlock,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
        idx_alloc: MirVar,
        len_var: MirVar,
        int64_type: HirPrimitiveType,
    ) -> MirVar:
        """Emit the loop condition via the dict-view collaborator."""

        return self._dict_view_orchestrator.emit_dict_view_loop_condition(
            cond_block, body_block, merge_block, idx_alloc, len_var, int64_type
        )

    def _emit_dict_view_loop_body(
        self,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        idx_val: MirVar,
        body_block: MirBasicBlock,
        key_type: HirType,
        value_type: HirType,
        iter_type: HirType,
        step_block: MirBasicBlock,
    ) -> None:
        """Emit the loop body via the dict-view collaborator."""

        self._dict_view_orchestrator.emit_dict_view_loop_body(
            stmt,
            dict_var,
            view_type,
            target_specs,
            target_allocs,
            idx_val,
            body_block,
            key_type,
            value_type,
            iter_type,
            step_block,
        )

    def _lower_dict_view_step(
        self, step_block: MirBasicBlock, idx_alloc: MirVar, cond_label: str
    ) -> None:
        """Emit the loop step via the dict-view collaborator."""

        self._dict_view_orchestrator.lower_dict_view_step(
            step_block, idx_alloc, cond_label
        )

    def _lower_dict_view_key(
        self, dict_var: MirVar, key_type: HirType, idx_val: MirVar
    ) -> MirVar:
        """Read a key via the dict-view collaborator."""

        return self._dict_view_orchestrator.lower_dict_view_key(
            dict_var, key_type, idx_val
        )

    def _lower_dict_view_value(
        self, dict_var: MirVar, value_type: HirType, idx_val: MirVar
    ) -> MirVar:
        """Read a value via the dict-view collaborator."""

        return self._dict_view_orchestrator.lower_dict_view_value(
            dict_var, value_type, idx_val
        )

    def _dict_view_target_uses_clean_callable_value(
        self, view_type: HirUnresolvedType, target_type: HirType, source: str
    ) -> bool:
        """Check for a clean callable value via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_target_uses_clean_callable_value(
            view_type, target_type, source
        )

    def _dict_view_target_uses_clean_callable_list_value(
        self, view_type: HirUnresolvedType, target_type: HirType, source: str
    ) -> bool:
        """Check for a clean callable list value via the dict-view collaborator."""

        return self._dict_view_orchestrator.dict_view_target_uses_clean_callable_list_value(
            view_type, target_type, source
        )

    def _lower_dict_view_item_tuple(
        self,
        key_var: MirVar,
        value_var: MirVar,
        key_type: HirType,
        value_type: HirType,
        iter_type: HirType,
    ) -> MirVar:
        """Materialize an items tuple via the dict-view collaborator."""

        return self._dict_view_orchestrator.lower_dict_view_item_tuple(
            key_var, value_var, key_type, value_type, iter_type
        )

    @override
    def _lower_membership_expr(
        self, expr: HirBinOp
    ) -> tuple[MirVar, HirType]:
        """Dispatch in/not-in via the explicit membership collaborator."""

        host = cast(MembershipExpressionLoweringHost, cast(object, self))
        return lower_membership_expr(host, expr)

    def _lower_positive_membership_expr(self, expr: HirBinOp) -> MirVar:
        """Lower the unnegated branch via the explicit membership collaborator."""

        host = cast(MembershipExpressionLoweringHost, cast(object, self))
        return lower_positive_membership_expr(host, expr)

    def _const_bool_var(self, value: bool, name: str) -> MirVar:
        """Create a boolean constant variable for the current function via the tuple collaborator."""

        return self._tuple_orchestrator.const_bool_var(value, name)

    def _and_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        """Combine two boolean variables via the tuple collaborator."""

        return self._tuple_orchestrator.and_bool_vars(left, right, name)

    def _or_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        """Combine two boolean variables with logical OR via the tuple collaborator."""

        return self._tuple_orchestrator.or_bool_vars(left, right, name)

    def _lower_tuple_operand_addr(self, expr: HirExpression) -> MirVar:
        """Get the tuple operand address via the tuple collaborator."""

        return self._tuple_orchestrator.lower_tuple_operand_addr(expr)

    def _load_tuple_equality_elem(
        self,
        elem_addr: MirVar,
        elem_type: HirType,
        name: str,
    ) -> MirVar:
        """Load an element value for equality comparison via the tuple collaborator."""

        return self._tuple_orchestrator.load_tuple_equality_elem(
            elem_addr, elem_type, name
        )

    @override
    def _is_tuple_comparison_expr(self, expr: HirBinOp) -> bool:
        """Determine comparison dispatch via the explicit tuple collaborator."""

        return self._tuple_orchestrator.is_comparison(expr)

    @override
    def _lower_tuple_comparison_expr(
        self,
        expr: HirBinOp,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a comparison via the explicit tuple collaborator."""

        return self._tuple_orchestrator.lower_comparison(expr)

    @override
    def _lower_tuple_subscript_value(
        self,
        expr: HirSubscript,
        tuple_type: HirTupleType,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a value subscript via the explicit tuple collaborator."""

        return self._tuple_orchestrator.lower_subscript_value(expr, tuple_type)

    def _lower_dynamic_tuple_subscript_addr(
        self,
        expr: HirSubscript,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """Lower a dynamic lvalue subscript via the explicit tuple collaborator."""

        return self._tuple_orchestrator.lower_dynamic_subscript_addr(expr, tuple_type)

    @override
    def _lower_isinstance_expr(
        self, expr: HirIsinstance
    ) -> tuple[MirVar, HirType | None]:
        """Lower ``isinstance`` via the explicit reflection collaborator."""

        return self._reflection_orchestrator.lower_isinstance_expr(expr)

    @override
    def _lower_type_expr(
        self, expr: HirTypeExpr
    ) -> tuple[MirVar, HirType | None]:
        """Lower ``type`` via the explicit reflection collaborator."""

        return self._reflection_orchestrator.lower_type_expr(expr)

    @override
    def _lower_hasattr_expr(
        self, expr: HirHasattr
    ) -> tuple[MirVar, HirType | None]:
        """Lower ``hasattr`` via the explicit reflection collaborator."""

        return self._reflection_orchestrator.lower_hasattr_expr(expr)

    def _combine_variant_tag_matches(
        self,
        tag_var: MirVar,
        target_indexes: list[int],
        result_type: HirType | None,
    ) -> MirVar:
        """Combine variant tag conditions via the explicit reflection collaborator."""

        return self._reflection_orchestrator.combine_variant_tag_matches(
            tag_var,
            target_indexes,
            result_type,
        )

    def _lower_del(self, stmt: HirDel) -> None:
        """Lower ``del`` via the explicit lifetime collaborator."""

        self._lifetime_orchestrator.lower_del(stmt)

    @override
    def _lower_new_expr(
        self, expr: HirNewExpr
    ) -> tuple[MirVar, HirType | None]:
        """Lower ``new`` via the explicit lifetime collaborator."""

        return self._lifetime_orchestrator.lower_new_expr(expr)

    def _lower_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> tuple[MirVar, HirType | None]:
        """Lower owning array construction via the array-allocation kernel."""

        return LifetimeArrayAllocationKernel.lower_new_array_expr(
            cast(LifetimeLoweringHost, cast(object, self)), expr, target_type
        )

    def _lower_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> tuple[MirVar, HirType | None]:
        """Lower placement array construction via the array-allocation kernel."""

        return LifetimeArrayAllocationKernel.lower_placement_new_array_expr(
            cast(LifetimeLoweringHost, cast(object, self)), expr, target_type
        )

    def _new_array_meta(
        self,
        expr: HirNewExpr,
        target_type: HirArrayType,
        *,
        _owns_storage: bool,
    ) -> NewArrayMetadata:
        """Construct array metadata via the array-allocation kernel."""

        return LifetimeArrayAllocationKernel.new_array_meta(
            cast(LifetimeLoweringHost, cast(object, self)),
            expr,
            target_type,
            owns_storage=_owns_storage,
        )

    def _array_default_ctors_use_zero_cost(self, meta: NewArrayMetadata) -> bool:
        """Check for zero-cost array constructors via the array-allocation kernel."""

        return LifetimeArrayAllocationKernel.array_default_ctors_use_zero_cost(
            cast(LifetimeLoweringHost, cast(object, self)), meta
        )

    def _array_static_size_value(self, array_type: HirArrayType) -> int:
        """Read the static array size via the array-allocation kernel."""

        return LifetimeArrayAllocationKernel.array_static_size_value(
            cast(LifetimeLoweringHost, cast(object, self)), array_type
        )

    def _emit_array_element_addr(
        self,
        array_var: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> MirVar:
        """Emit an element address via the array-allocation kernel."""

        return LifetimeArrayAllocationKernel.emit_array_element_addr(
            cast(LifetimeLoweringHost, cast(object, self)),
            array_var,
            array_type,
            index,
            array_callable_storage_abi,
        )

    def _emit_delete(
        self, target_var: MirVar, inner_type: HirType | None,
        *, clear_slot: MirVar | None = None,
    ) -> None:
        """Emit delete via the lifetime kernel."""

        LifetimeLoweringKernel.emit_delete(
            cast(LifetimeLoweringHost, cast(object, self)), target_var, inner_type,
            clear_slot=clear_slot,
        )

    def _clear_deleted_name_slot(
        self, name: str, target_type: HirRefType
    ) -> None:
        """Clear the deleted name slot via the lifetime kernel."""

        LifetimeLoweringKernel.clear_deleted_name_slot(
            cast(LifetimeLoweringHost, cast(object, self)), name, target_type
        )

    def _lower_placement_new_object_expr(
        self, expr: HirNewExpr
    ) -> tuple[MirVar, HirType | None]:
        """Lower a placement object via the lifetime kernel."""

        return LifetimeLoweringKernel.lower_placement_new_object_expr(
            cast(LifetimeLoweringHost, cast(object, self)), expr
        )

    def _lower_new_object_expr(
        self, expr: HirNewExpr
    ) -> tuple[MirVar, HirType | None]:
        """Lower object construction via the lifetime kernel."""

        return LifetimeLoweringKernel.lower_new_object_expr(
            cast(LifetimeLoweringHost, cast(object, self)), expr
        )

    def _emit_zero_cost_array_default_ctors(
        self,
        array_var: MirVar,
        meta: NewArrayMetadata,
        *,
        owns_storage: bool,
    ) -> None:
        """Emit array default constructors via the lifetime kernel."""

        LifetimeLoweringKernel.emit_zero_cost_array_default_ctors(
            cast(LifetimeLoweringHost, cast(object, self)),
            array_var,
            meta,
            owns_storage=owns_storage,
        )

    def _build_zero_cost_array_ctor_cleanup_landing(
        self,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        *,
        constructed_count: int,
        owns_storage: bool,
    ) -> MirBasicBlock:
        """Construct an array cleanup landing via the lifetime kernel."""

        return LifetimeLoweringKernel.build_zero_cost_array_ctor_cleanup_landing(
            cast(LifetimeLoweringHost, cast(object, self)),
            array_var,
            array_type,
            elem_class_name,
            constructed_count=constructed_count,
            owns_storage=owns_storage,
        )

    def _append_array_ctor_cleanup(
        self,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        callable_storage_abi: CallableStorageAbi | None,
        constructed_count: int,
        owns_storage: bool,
    ) -> None:
        """Write array cleanup via the lifetime kernel."""

        LifetimeLoweringKernel.append_array_ctor_cleanup(
            cast(LifetimeLoweringHost, cast(object, self)),
            array_var,
            array_type,
            elem_class_name,
            callable_storage_abi,
            constructed_count,
            owns_storage,
        )

    def _append_array_ctor_cleanup_rethrow(
        self,
        cleanup_block: MirBasicBlock,
        landing_pad: MirLandingPad,
        original_unwind_label: str,
        array_var: MirVar,
        array_type: HirArrayType,
        elem_class_name: str,
        callable_storage_abi: CallableStorageAbi | None,
        constructed_count: int,
        owns_storage: bool,
    ) -> None:
        """Rethrow an array cleanup exception via the lifetime kernel."""

        LifetimeLoweringKernel.append_array_ctor_cleanup_rethrow(
            cast(LifetimeLoweringHost, cast(object, self)),
            cleanup_block,
            landing_pad,
            original_unwind_label,
            array_var,
            array_type,
            elem_class_name,
            callable_storage_abi,
            constructed_count,
            owns_storage,
        )

    @override
    def _lower_var_decl(self, decl: HirVarDecl) -> None:
        """Lower a variable declaration via the explicit variable collaborator."""

        self._variable_orchestrator.lower_var_decl(decl)

    def _lower_var_initializer(
        self,
        *,
        decl: HirVarDecl,
        alloc_var: MirVar,
        decl_type: HirType | None,
        force_legacy_callable_storage: bool,
        struct_hint: str | None,
    ) -> None:
        """Lower an initializer expression via the variable kernel."""

        lower_var_initializer_kernel(
            cast(FunctionLoweringHost, cast(object, self)),
            decl=decl,
            alloc_var=alloc_var,
            decl_type=decl_type,
            force_legacy_callable_storage=force_legacy_callable_storage,
            struct_hint=struct_hint,
        )

    def _lower_var_redefinition(self, decl: HirVarDecl) -> bool:
        """Lower a redefinition via the variable kernel."""

        return lower_var_redefinition_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl
        )

    def _callable_name_has_later_legacy_assignment(
        self,
        name: str,
        *,
        current_func: HirFunction | None = None,
        start_after: HirStatement | None = None,
        redefinition_only: bool = False,
    ) -> bool:
        """Query subsequent legacy callable assignments via the variable kernel."""

        return callable_name_has_later_legacy_assignment_kernel(
            cast(FunctionLoweringHost, cast(object, self)),
            name,
            current_func=current_func,
            start_after=start_after,
            redefinition_only=redefinition_only,
        )

    def _callable_decl_has_later_legacy_redefinition(
        self,
        decl: HirVarDecl,
        current_func: HirFunction | None = None,
    ) -> bool:
        """Query subsequent redefinitions of a callable declaration via the variable kernel."""

        return callable_decl_has_later_legacy_redefinition_kernel(
            cast(FunctionLoweringHost, cast(object, self)),
            decl,
            current_func,
        )

    def _callable_param_has_later_legacy_redefinition(
        self,
        param: HirParam,
        current_func: HirFunction | None = None,
    ) -> bool:
        """Query subsequent redefinitions of a callable parameter via the variable kernel."""

        return callable_param_has_later_legacy_redefinition_kernel(
            cast(FunctionLoweringHost, cast(object, self)),
            param,
            current_func,
        )

    def _tuple_iterator_decl_callable_abis(
        self,
        decl: HirVarDecl,
        decl_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        """Query the tuple iterator ABI via the variable kernel."""

        return tuple_iterator_decl_callable_abis_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl, decl_type
        )

    def _tuple_initializer_source_callable_abis(
        self, initializer: HirExpression | None
    ) -> tuple[str | None, ...] | None:
        """Query the tuple initializer ABI via the variable kernel."""

        return tuple_initializer_source_callable_abis_kernel(
            cast(FunctionLoweringHost, cast(object, self)), initializer
        )

    def _function_alias_is_runtime_value(self, decl: HirVarDecl) -> bool:
        """Determine whether a function alias is a runtime value via the variable kernel."""

        return function_alias_is_runtime_value_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl
        )

    @override
    def _function_alias_has_duck_params(self, target: HirFunction) -> bool:
        """Determine whether an alias has duck parameters via the variable kernel."""

        return function_alias_has_duck_params_kernel(
            cast(FunctionLoweringHost, cast(object, self)), target
        )

    def _lower_runtime_function_alias_decl(self, decl: HirVarDecl) -> None:
        """Lower a runtime function alias via the variable kernel."""

        lower_runtime_function_alias_decl_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl
        )

    def _is_ref_like_type(self, typ: HirType | None) -> bool:
        """Determine whether a type is a reference class type via the variable kernel."""

        return is_ref_like_type_kernel(cast(FunctionLoweringHost, cast(object, self)), typ)

    def _invalidate_match_narrowing_for_var_redefinition(
        self, decl: HirVarDecl, alloc: MirVar
    ) -> None:
        """Invalidate post-redefinition match narrowing via the variable kernel."""

        invalidate_match_narrowing_for_var_redefinition_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl, alloc
        )

    def _lower_ctor_var_decl(self, decl: HirVarDecl, call: HirCall) -> None:
        """Lower a constructor-backed local via the variable kernel."""

        lower_ctor_var_decl_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl, call
        )

    @override
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool:
        """Determine address availability via the lvalue collaborator."""

        return self._collaborators.lvalue.is_lowerable_lvalue_expr(expression)

    @override
    def _materialize_owned_subscript_source(
        self,
        value: MirVar,
        typ: HirType | None,
        *,
        transfer_callable_ownership: bool = False,
        transfer_container_ownership: bool = False,
        transfer_tuple_ownership: bool = False,
        transfer_variant_ownership: bool = False,
    ) -> MirVar:
        """Materialize a source that owns cleanup via the lvalue collaborator."""

        return self._collaborators.lvalue.materialize_owned_subscript_source(
            value,
            typ,
            transfer_callable_ownership=transfer_callable_ownership,
            transfer_container_ownership=transfer_container_ownership,
            transfer_tuple_ownership=transfer_tuple_ownership,
            transfer_variant_ownership=transfer_variant_ownership,
        )

    def _lower_slice_index_parts(
        self, expr: HirExpression
    ) -> dict[str, MirVar | bool]:
        """Lower slice index metadata via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_slice_index_parts(expr)

    def _lower_slice_field(
        self, expr: HirExpression, field_name: str
    ) -> MirVar:
        """Lower a slice field via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_slice_field(expr, field_name)

    def _lower_slice_bool_field(
        self, expr: HirExpression, field_name: str
    ) -> MirVar:
        """Lower a slice boolean field via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_slice_bool_field(expr, field_name)

    @override
    def _lower_slice_part(
        self, expr: HirExpression | None, default_value: int
    ) -> MirVar:
        """Lower a slice boundary via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_slice_part(expr, default_value)

    @override
    def _lower_slice_subscript(
        self, expr: HirSubscript
    ) -> ExpressionLoweringResult:
        """Lower a list slice via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_slice_subscript(expr)

    def _lower_slice_assign(
        self, target: HirSubscript, value: MirVar
    ) -> bool:
        """Lower a list slice assignment via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_slice_assign(target, value)

    @override
    def _lower_lvalue_addr(
        self, expression: HirExpression, *, use_narrowing: bool = True
    ) -> MirVar:
        """Lower an addressable expression via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_lvalue_addr(
            expression, use_narrowing=use_narrowing
        )

    @override
    def _lower_class_value_temp_addr(
        self, expr: HirExpression, typ: HirType | None = None
    ) -> MirVar:
        """Materialize a class value address via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_class_value_temp_addr(expr, typ)

    @override
    def _lower_subscript_addr(
        self, expr: HirSubscript
    ) -> MirVar | None:
        """Lower a subscript address via the lvalue collaborator."""

        return self._collaborators.lvalue.lower_subscript_addr(expr)

    def _lower_assign(self, stmt: HirAssign) -> None:
        """Lower an assignment via the explicit assignment collaborator."""

        self._assignment_orchestrator.lower_assign(stmt)

    def _lower_assignment_value(
        self, stmt: HirAssign
    ) -> tuple[MirVar, HirType | None]:
        """Lower an assignment rvalue via the assignment collaborator."""

        return self._assignment_orchestrator.lower_assignment_value(stmt)

    def _assignment_storage_type(
        self, target: HirExpression, target_alloc: MirVar | None
    ) -> HirType | None:
        """Get the target storage type via the assignment collaborator."""

        return self._assignment_orchestrator.assignment_storage_type(
            target, target_alloc
        )

    def _store_constructor_member_target(
        self,
        stmt: HirAssign,
        val: MirVar,
        *,
        is_constructor_field_initializer: bool,
    ) -> None:
        """Write to a constructor member target via the assignment collaborator."""

        self._assignment_orchestrator.store_constructor_member_target(
            stmt,
            val,
            is_constructor_field_initializer=is_constructor_field_initializer,
        )

    def _store_name_target(self, stmt: HirAssign, val: MirVar) -> None:
        """Write to a name target via the assignment collaborator."""

        self._assignment_orchestrator.store_name_target(stmt, val)

    def _invalidate_match_narrowing_for_name_assignment(
        self, target: HirNameRef, alloc: MirVar
    ) -> None:
        """Clear name narrowing via the assignment collaborator."""

        self._assignment_orchestrator.invalidate_match_narrowing_for_name_assignment(
            target, alloc
        )

    def _invalidate_match_narrowing_for_assignment_target(
        self, target: HirExpression, addr: MirVar
    ) -> None:
        """Clear target narrowing via the assignment collaborator."""

        self._assignment_orchestrator.invalidate_match_narrowing_for_assignment_target(
            target, addr
        )

    def _mark_constructor_self_field_initializer(self, stmt: HirAssign) -> bool:
        """Register constructor field initialization via the assignment collaborator."""

        return self._assignment_orchestrator.mark_constructor_self_field_initializer(
            stmt
        )

    def _mark_constructor_self_field_runtime_initialized(
        self, stmt: HirAssign
    ) -> None:
        """Register constructor field state via the assignment collaborator."""

        self._assignment_orchestrator.mark_constructor_self_field_runtime_initialized(
            stmt
        )

    def _emit_constructor_self_field_overwrite_cleanup_if_needed(
        self, stmt: HirAssign
    ) -> None:
        """Emit constructor field overwrite cleanup via the assignment collaborator."""

        self._assignment_orchestrator.emit_constructor_self_field_overwrite_cleanup_if_needed(
            stmt
        )

    def _is_constructor_self_field_assign(self, stmt: HirAssign) -> bool:
        """Check constructor field assignment via the assignment collaborator."""

        return self._assignment_orchestrator.is_constructor_self_field_assign(stmt)

    def _emit_constructor_assignment_to_target(
        self,
        stmt: HirAssign,
        *,
        is_constructor_field_initializer: bool,
        target_type_hint: HirType | None = None,
    ) -> bool:
        """Handle writing to a constructor target via the assignment collaborator."""

        return self._assignment_orchestrator.emit_constructor_assignment_to_target(
            stmt,
            is_constructor_field_initializer=is_constructor_field_initializer,
            target_type_hint=target_type_hint,
        )

    def _assignment_target_addr(self, target: HirExpression) -> MirVar | None:
        """Get the target address via the assignment collaborator."""

        return self._assignment_orchestrator.assignment_target_addr(target)

    def _store_to_existing_target(
        self,
        target: HirExpression,
        val: MirVar,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        """Write to an existing target via the assignment collaborator."""

        self._assignment_orchestrator.store_to_existing_target(
            target, val, cleanup_existing=cleanup_existing
        )

    def _store_to_subscript_target(
        self,
        target: HirSubscript,
        val: MirVar,
        *,
        cleanup_existing: bool,
    ) -> None:
        """Write to a subscript target via the assignment collaborator."""

        self._assignment_orchestrator.store_to_subscript_target(
            target, val, cleanup_existing=cleanup_existing
        )

    def _emit_dict_set(
        self, target: HirSubscript, val: MirVar, dict_type: HirDictType
    ) -> None:
        """Emit a dict write via the assignment collaborator."""

        self._assignment_orchestrator.emit_dict_set(target, val, dict_type)

    def _sync_assignment_callable_storage_metadata(
        self, target: MirVar, value: MirVar
    ) -> None:
        """Synchronize callable storage metadata via the assignment collaborator."""

        self._assignment_orchestrator.sync_assignment_callable_storage_metadata(
            target, value
        )

    def _is_slice_assignment_target(self, target: HirSubscript) -> bool:
        """Check slice assignment via the assignment collaborator."""

        return self._assignment_orchestrator.is_slice_assignment_target(target)

    def _emit_sequence_protocol_setitem(
        self, target: HirSubscript, val: MirVar
    ) -> None:
        """Emit sequence setitem via the assignment collaborator."""

        self._assignment_orchestrator.emit_sequence_protocol_setitem(target, val)

    def _store_to_addr(
        self,
        address: MirVar,
        val: MirVar,
        target_type: HirType,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        """Write to an address via the assignment collaborator."""

        self._assignment_orchestrator.store_to_addr(
            address, val, target_type, cleanup_existing=cleanup_existing
        )

    def _assign_target_alloc(self, target: HirNameRef) -> MirVar | None:
        """Read the name target slot via the assignment collaborator."""

        return self._assignment_orchestrator.assign_target_alloc(target)

    def _required_target_type(self, target: HirExpression) -> HirType:
        """Get the target type via the assignment collaborator."""

        return self._assignment_orchestrator.required_target_type(target)

    def _emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None:
        """Emit overwrite destruction via the assignment collaborator."""

        active_func = cast(MirFunction | None, self._current_func)
        if active_func is not None:
            with active_func.push_synthetic_debug_span():
                self._assignment_orchestrator.emit_destructor_for_address(addr, typ)
            return
        self._assignment_orchestrator.emit_destructor_for_address(addr, typ)

    def _emit_assignment_tuple_destructor(
        self, addr: MirVar, tuple_type: HirTupleType
    ) -> None:
        """Emit tuple overwrite destruction via the assignment collaborator."""

        self._assignment_orchestrator.emit_assignment_tuple_destructor(
            addr, tuple_type
        )

    def _emit_assignment_array_destructor(
        self, addr: MirVar, array_type: HirArrayType
    ) -> None:
        """Emit array overwrite destruction via the assignment collaborator."""

        self._assignment_orchestrator.emit_assignment_array_destructor(
            addr, array_type
        )

    def _emit_assignment_container_destructor(
        self,
        addr: MirVar,
        storage_type: HirType,
        container_type: HirListType | HirDictType | HirSetType,
        kind: Literal["list", "dict", "set"],
    ) -> None:
        """Emit container overwrite destruction via the assignment collaborator."""

        self._assignment_orchestrator.emit_assignment_container_destructor(
            addr, storage_type, container_type, kind
        )

    def _emit_assignment_callable_destructor(
        self,
        addr: MirVar,
        storage_type: HirType,
        callable_type: HirFuncType,
    ) -> None:
        """Emit callable overwrite destruction via the assignment collaborator."""

        self._assignment_orchestrator.emit_assignment_callable_destructor(
            addr, storage_type, callable_type
        )

    def _lower_tuple_destructure(
        self, stmt: HirAssign, val: MirVar, val_type: HirType | None
    ) -> None:
        """Lower tuple destructuring via the assignment collaborator."""

        self._assignment_orchestrator.lower_tuple_destructure(stmt, val, val_type)

    def _ensure_destructure_target_storage(
        self, target: HirExpression, elem_type: HirType
    ) -> None:
        """Set up destructuring target slots via the assignment collaborator."""

        self._assignment_orchestrator.ensure_destructure_target_storage(
            target, elem_type
        )

    def _store_destructured_value(self, target: HirExpression, val: MirVar) -> None:
        """Write a destructured element via the assignment collaborator."""

        self._assignment_orchestrator.store_destructured_value(target, val)

    def _lower_ref_ptr_arith(
        self, stmt: HirAssign, alloc: MirVar, val: MirVar
    ) -> None:
        """Lower ref pointer arithmetic via the assignment collaborator."""

        self._assignment_orchestrator.lower_ref_ptr_arith(stmt, alloc, val)

    @override
    def _lower_for(self, stmt: HirFor) -> None:
        """Lower for via the explicit loop collaborator."""

        self._loop_orchestrator.lower_for(stmt)

    @override
    def _lower_try(self, stmt: HirTry) -> None:
        """Lower try via the explicit exception collaborator."""

        self._exception_orchestrator.lower_try(stmt)

    @override
    def _lower_raise(self, stmt: HirRaise) -> None:
        """Lower raise via the explicit exception collaborator."""

        self._exception_orchestrator.lower_raise(stmt)

    @override
    def _emit_pending_destructors(self) -> None:
        """Emit function-tail cleanup via the explicit cleanup-scope collaborator."""

        self._cleanup_scope_orchestrator.emit_pending_destructors()

    @override
    def _enter_scope(self) -> None:
        """Enter a lexical scope via the explicit cleanup-scope collaborator."""

        self._cleanup_scope_orchestrator.enter_scope()

    @override
    def _leave_scope(self) -> None:
        """Exit a lexical scope via the explicit cleanup-scope collaborator."""

        self._cleanup_scope_orchestrator.leave_scope()

    @override
    def _loop_info(
        self,
        merge_label: str,
        continue_label: str,
    ) -> CleanupLoopInfo:
        """Create loop metadata via the explicit cleanup-scope collaborator."""

        return self._cleanup_scope_orchestrator.loop_info(
            merge_label,
            continue_label,
        )

    @override
    def _emit_control_flow_cleanup(self, loop_info: CleanupLoopInfo) -> None:
        """Emit loop-exit cleanup via the explicit cleanup-scope collaborator."""

        self._cleanup_scope_orchestrator.emit_control_flow_cleanup(loop_info)

    @override
    def _emit_temp_cleanup_entries(
        self,
        entries: Sequence[CleanupEntry],
        *,
        active_unwind: bool = False,
    ) -> None:
        """Clean up compiler temporaries via the explicit cleanup-scope collaborator."""

        self._cleanup_scope_orchestrator.emit_temp_cleanup_entries(
            entries, active_unwind=active_unwind
        )

    @override
    def _emit_single_temp_cleanup(self, temp_name: str) -> None:
        """Clean up a single temporary value via the explicit cleanup-scope collaborator."""

        self._cleanup_scope_orchestrator.emit_single_temp_cleanup(temp_name)

    def _lower_if(self, stmt: HirIf) -> None:
        """Lower if via the explicit control-flow collaborator."""

        self._control_flow_orchestrator.lower_if(stmt)

    def _lower_match(self, stmt: HirMatch) -> None:
        """Lower match via the explicit control-flow collaborator."""

        self._control_flow_orchestrator.lower_match(stmt)

    def _lower_match_subject_slot(self, stmt: HirMatch) -> tuple[MirVar, HirType]:
        """Set up the match subject slot via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_match_subject_slot(stmt)

    def _match_case_is_statically_unreachable(
        self, subject_type: HirType, case: HirMatchCase
    ) -> bool:
        """Check match case reachability via the control-flow collaborator."""

        return self._control_flow_orchestrator.match_case_is_statically_unreachable(
            subject_type, case
        )

    def _lower_match_case_body(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        subject_slot: MirVar,
        subject_type: HirType,
        *,
        bind_patterns: bool = True,
    ) -> None:
        """Lower the match case body via the control-flow collaborator."""

        self._control_flow_orchestrator.lower_match_case_body(
            stmt,
            case,
            subject_slot,
            subject_type,
            bind_patterns=bind_patterns,
        )

    def _preallocate_match_binding_locals(self, stmt: HirMatch) -> None:
        """Preallocate function-scoped match binding slots via the control-flow collaborator."""

        self._control_flow_orchestrator.preallocate_match_binding_locals(stmt)

    def _commit_match_binding_value(
        self,
        bind_name: str,
        bind_type: HirType,
        value: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Commit a match pattern binding value via the control-flow collaborator."""

        self._control_flow_orchestrator.commit_match_binding_value(
            bind_name, bind_type, value, bind_decl=bind_decl
        )

    def _commit_match_binding_from_addr(
        self,
        bind_name: str,
        bind_type: HirType,
        value_addr: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Commit an address-sourced match binding via the control-flow collaborator."""

        self._control_flow_orchestrator.commit_match_binding_from_addr(
            bind_name, bind_type, value_addr, bind_decl=bind_decl
        )

    def _match_case_narrowed_subject_name(
        self, case: HirMatchCase
    ) -> str | None:
        """Query the narrowing binding name via the control-flow collaborator."""

        return self._control_flow_orchestrator.match_case_narrowed_subject_name(case)

    def _match_pattern_bind_names(self, case: HirMatchCase) -> list[str]:
        """Collect pattern binding names via the control-flow collaborator."""

        return self._control_flow_orchestrator.match_pattern_bind_names(case)

    def _push_match_case_narrowing(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        narrowed_var: MirVar | None,
    ) -> None:
        """Push match narrowing via the control-flow collaborator."""

        self._control_flow_orchestrator.push_match_case_narrowing(
            stmt, case, narrowed_var
        )

    def _lower_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a match case condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_match_case_condition(
            subject_slot, subject_type, case
        )

    def _lower_literal_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        subject_expr: HirNameRef,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a literal match condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_literal_match_case_condition(
            subject_slot, subject_type, subject_expr, case
        )

    def _lower_literal_pattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        literal_expr: HirExpression,
        subject_expr: HirNameRef | None = None,
    ) -> MirVar:
        """Lower a literal pattern condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_literal_pattern_condition(
            value_addr,
            value_type,
            literal_expr,
            subject_expr=subject_expr,
        )

    def _lower_tuple_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a tuple match condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_tuple_match_case_condition(
            subject_slot, subject_type, case
        )

    def _lower_class_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a class match condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_class_match_case_condition(
            subject_slot, subject_type, case
        )

    def _tuple_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirTupleType | None:
        """Resolve the tuple match type via the control-flow collaborator."""

        return self._control_flow_orchestrator.tuple_match_case_type(subject_type, case)

    def _tuple_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """Get the tuple match address via the control-flow collaborator."""

        return self._control_flow_orchestrator.tuple_match_subject_addr(
            subject_slot, subject_type, tuple_type
        )

    def _class_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirUnresolvedType | None:
        """Resolve the class match type via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_match_case_type(subject_type, case)

    def _class_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        """Get the class match address via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_match_subject_addr(
            subject_slot, subject_type, class_type
        )

    def _class_pattern_type_matches(
        self, subject_type: HirType, pattern_type: HirType
    ) -> bool:
        """Determine the class pattern type via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_pattern_type_matches(
            subject_type, pattern_type
        )

    def _class_variant_member_indexes(
        self, subject_type: HirVariantType, class_type: HirUnresolvedType
    ) -> list[int]:
        """Return the class variant member index via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_variant_member_indexes(
            subject_type, class_type
        )

    def _adjust_class_pattern_addr(
        self,
        class_addr: MirVar,
        actual_type: HirType,
        pattern_type: HirUnresolvedType,
    ) -> MirVar:
        """Adjust the class pattern address via the control-flow collaborator."""

        return self._control_flow_orchestrator.adjust_class_pattern_addr(
            class_addr, actual_type, pattern_type
        )

    def _vref_extract_type_check_meta(
        self, inner_type: HirType, class_type: HirUnresolvedType
    ) -> VrefExtractTypeCheckMetadata:
        """Return vref type-check metadata via the control-flow collaborator."""

        return self._control_flow_orchestrator.vref_extract_type_check_meta(
            inner_type, class_type
        )

    def _class_match_needs_vref_runtime_type_check(
        self, subject_type: HirType, class_type: HirUnresolvedType
    ) -> bool:
        """Determine whether a vref type check is required via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_match_needs_vref_runtime_type_check(
            subject_type, class_type
        )

    def _lower_class_match_vref_runtime_type_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        """Lower a vref type condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_class_match_vref_runtime_type_condition(
            subject_slot, subject_type, class_type
        )

    def _lower_vref_runtime_class_pattern_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a vref class pattern condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_vref_runtime_class_pattern_condition(
            subject_slot, subject_type, class_type, case
        )

    def _lower_class_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar | None:
        """Lower a class variant tag condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_class_match_variant_tag_condition(
            subject_slot, subject_type, class_type
        )

    def _lower_class_pattern_condition(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower class pattern field conditions via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_class_pattern_condition(
            class_addr, class_type, case
        )

    def _class_match_field_type(
        self, class_type: HirUnresolvedType, field_case: HirMatchCase
    ) -> HirType:
        """Resolve the class field type via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_match_field_type(
            class_type, field_case
        )

    def _class_match_field_cases(self, case: HirMatchCase) -> list[HirMatchCase]:
        """Collect class field patterns via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_match_field_cases(case)

    def _class_field_addr(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        field_name: str,
        field_type: HirType,
        prefix: str,
    ) -> MirVar:
        """Get the class field address via the control-flow collaborator."""

        return self._control_flow_orchestrator.class_field_addr(
            class_addr, class_type, field_name, field_type, prefix
        )

    def _lower_match_subpattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> MirVar:
        """Lower a recursive subpattern condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_match_subpattern_condition(
            value_addr, value_type, subcase
        )

    def _lower_type_subpattern_condition(
        self, value_addr: MirVar, value_type: HirType, pattern_type: HirType
    ) -> MirVar:
        """Lower a type subpattern condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_type_subpattern_condition(
            value_addr, value_type, pattern_type
        )

    def _bind_tuple_pattern_values(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """Bind a tuple pattern via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_tuple_pattern_values(
            tuple_addr, tuple_type, case
        )

    def _bind_tuple_rest_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """Bind tuple rest via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_tuple_rest_pattern_value(
            tuple_addr, tuple_type, case
        )

    def _bind_tuple_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """Bind a tuple pattern value via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_tuple_pattern_value(
            tuple_addr, tuple_type, case
        )

    def _bind_class_pattern_values(
        self, class_addr: MirVar, class_type: HirUnresolvedType, case: HirMatchCase
    ) -> None:
        """Bind a class pattern value via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_class_pattern_values(
            class_addr, class_type, case
        )

    def _bind_match_subpattern_value(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """Bind a recursive subpattern value via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_match_subpattern_value(
            value_addr, value_type, subcase
        )

    def _bind_tuple_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """Bind a tuple subpattern via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_tuple_subpattern_values(
            value_addr, value_type, subcase
        )

    def _bind_class_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """Bind a class subpattern via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_class_subpattern_values(
            value_addr, value_type, subcase
        )

    def _bind_scalar_match_pattern_value(
        self,
        value_addr: MirVar,
        bind_type: HirType,
        bind_name: str,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Bind a scalar pattern via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_scalar_match_pattern_value(
            value_addr, bind_type, bind_name, bind_decl=bind_decl
        )

    def _bind_variant_scalar_match_pattern_value(
        self,
        value_addr: MirVar,
        value_type: HirVariantType,
        bind_type: HirType,
        bind_name: str,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Bind a variant scalar pattern via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_variant_scalar_match_pattern_value(
            value_addr,
            value_type,
            bind_type,
            bind_name,
            bind_decl=bind_decl,
        )

    def _load_tuple_match_element(
        self, tuple_addr: MirVar, elem_type: HirType, index: int
    ) -> MirVar:
        """Load a tuple element via the control-flow collaborator."""

        return self._control_flow_orchestrator.load_tuple_match_element(
            tuple_addr, elem_type, index
        )

    def _lower_tuple_pattern_condition(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> MirVar:
        """Lower a tuple pattern condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_tuple_pattern_condition(
            tuple_addr, tuple_type, case
        )

    def _lower_tuple_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar | None:
        """Lower a tuple variant tag condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_tuple_match_variant_tag_condition(
            subject_slot, subject_type, tuple_type
        )

    def _lower_tuple_match_element_condition(
        self,
        tuple_addr: MirVar,
        elem_type: HirType,
        index: int,
        element_case: HirMatchCase,
    ) -> MirVar:
        """Lower a tuple element condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_tuple_match_element_condition(
            tuple_addr, elem_type, index, element_case
        )

    def _lower_variant_literal_pattern_condition(
        self,
        value_addr: MirVar,
        variant_type: HirVariantType,
        literal_expr: HirExpression,
        literal_type: HirType,
    ) -> MirVar:
        """Lower a variant literal condition via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_variant_literal_pattern_condition(
            value_addr, variant_type, literal_expr, literal_type
        )

    def _literal_match_variant_member_indexes(
        self, subject_type: HirVariantType, literal_type: HirType
    ) -> list[int]:
        """Return the literal variant member index via the control-flow collaborator."""

        return self._control_flow_orchestrator.literal_match_variant_member_indexes(
            subject_type, literal_type
        )

    def _bind_match_case_narrowed_subject(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        """Establish a narrowed subject via the control-flow collaborator."""

        return self._control_flow_orchestrator.bind_match_case_narrowed_subject(
            stmt, subject_slot, subject_type, case
        )

    def _bind_match_case_value(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind a match case value via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_match_case_value(
            stmt, subject_slot, subject_type, case
        )

    def _bind_tuple_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind tuple pattern sub-values via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_tuple_match_case_values(
            subject_slot, subject_type, case
        )

    def _bind_class_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind class pattern fields via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_class_match_case_values(
            subject_slot, subject_type, case
        )

    def _bind_match_tuple_case_value(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind the overall tuple match case value via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_match_tuple_case_value(
            stmt, subject_slot, subject_type, case
        )

    def _bind_match_class_case_value(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> None:
        """Bind the overall class match case value via the control-flow collaborator."""

        self._control_flow_orchestrator.bind_match_class_case_value(
            subject_slot, subject_type, case
        )

    def _lower_while(self, stmt: HirWhile) -> None:
        """Lower while via the explicit control-flow collaborator."""

        self._control_flow_orchestrator.lower_while(stmt)

    def _lower_break(self) -> None:
        """Lower break via the explicit control-flow collaborator."""

        self._control_flow_orchestrator.lower_break()

    def _lower_continue(self) -> None:
        """Lower continue via the explicit control-flow collaborator."""

        self._control_flow_orchestrator.lower_continue()

    @override
    def _ensure_i1(self, value: MirVar) -> MirVar:
        """Narrow a value to i1 via the control-flow collaborator."""

        return self._control_flow_orchestrator.ensure_i1(value)

    def _lower_if_body(self, body: list[HirStatement]) -> None:
        """Lower an if body via the control-flow collaborator."""

        self._control_flow_orchestrator.lower_if_body(body)

    def _push_if_condition_narrowings(
        self,
        conditions: list[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        """Push conditional narrowing via the control-flow collaborator."""

        self._control_flow_orchestrator.push_if_condition_narrowings(
            conditions, truthy=truthy
        )

    def _push_if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        """Push isinstance narrowing via the control-flow collaborator."""

        self._control_flow_orchestrator.push_if_isinstance_narrowing(
            condition, truthy=truthy
        )

    def _if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, MirVar | None] | None:
        """Compute isinstance narrowing via the control-flow collaborator."""

        return self._control_flow_orchestrator.if_isinstance_narrowing(
            condition, truthy=truthy
        )

    def _lower_if_isinstance_narrowed_var(
        self,
        condition: HirIsinstance,
        *,
        truthy: bool,
    ) -> MirVar | None:
        """Lower isinstance variant narrowing via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_if_isinstance_narrowed_var(
            condition, truthy=truthy
        )

    def _lower_variant_subset_binding_value(
        self,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
    ) -> MirVar:
        """Lower a variant subset binding value via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_variant_subset_binding_value(
            subject_type, subject_value, bind_type
        )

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
    ) -> None:
        """Emit a variant subset case via the control-flow collaborator."""

        self._control_flow_orchestrator.emit_variant_subset_binding_case(
            subject_type=subject_type,
            subject_value=subject_value,
            bind_type=bind_type,
            merge_block=merge_block,
            result_slot=result_slot,
            source_index=source_index,
            target_index=target_index,
            member_type=member_type,
        )

    def _lower_match_binding_subject_addr(
        self, subject_slot: MirVar, bind_type: HirType, case: HirMatchCase
    ) -> MirVar | None:
        """Reuse the match subject address via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_match_binding_subject_addr(
            subject_slot, bind_type, case
        )

    def _lower_match_binding_addr(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        """Obtain the match member address via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_match_binding_addr(
            stmt, subject_slot, bind_type, case
        )

    def _lower_match_binding_value(
        self, stmt: HirMatch, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """Convert a match binding value via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_match_binding_value(
            stmt, subject_value, bind_type
        )

    def _lower_match_binding_value_for_subject_type(
        self, subject_type: HirType, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """Convert a binding value by subject type via the control-flow collaborator."""

        return self._control_flow_orchestrator.lower_match_binding_value_for_subject_type(
            subject_type, subject_value, bind_type
        )

    def _match_binding_callable_storage_metadata(
        self, bind_type: HirType
    ) -> dict[str, object]:
        """Return callable storage metadata via the control-flow collaborator."""

        return self._control_flow_orchestrator.match_binding_callable_storage_metadata(
            bind_type
        )

    def _mark_match_binding_clean_callable_value(
        self, var: MirVar, bind_type: HirType
    ) -> None:
        """Mark a clean callable binding via the control-flow collaborator."""

        self._control_flow_orchestrator.mark_match_binding_clean_callable_value(
            var, bind_type
        )

    def _lower_static_condition_effects(self, expression: HirExpression) -> None:
        """Lower static condition side effects via the control-flow collaborator."""

        self._control_flow_orchestrator.lower_static_condition_effects(expression)

    def _preallocate_variant_union_locals(self, statement: HirStatement) -> None:
        """Preallocate a variant union local slot via the control-flow collaborator."""

        self._control_flow_orchestrator.preallocate_variant_union_locals(statement)

    def _preallocate_type_object_union_locals(
        self, statement: HirStatement
    ) -> None:
        """Preallocate a type-object union local slot via the control-flow collaborator."""

        self._control_flow_orchestrator.preallocate_type_object_union_locals(statement)

    def _lower_static_true_while(self, statement: HirWhile) -> None:
        """Lower a statically true while loop via the control-flow collaborator."""

        self._control_flow_orchestrator.lower_static_true_while(statement)

    def _static_condition_bool(self, expression: HirExpression) -> bool | None:
        """Query a static condition value via the control-flow collaborator."""

        return self._control_flow_orchestrator.static_condition_bool(expression)

    def _static_isinstance_bool(self, expression: HirExpression) -> bool | None:
        """Query a static isinstance value via the control-flow collaborator."""

        return self._control_flow_orchestrator.static_isinstance_bool(expression)

    def _static_type_matches_isinstance(
        self,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
        """Query a static type match via the control-flow collaborator."""

        return self._control_flow_orchestrator.static_type_matches_isinstance(
            subject_type, target_type
        )

    def _collect_module_globals(self, hir_module: HirModule) -> list[MirGlobalVar]:
        """Collect global declarations via the explicit module-global collaborator."""

        return self._global_variable_orchestrator.collect_module_globals(hir_module)

    def _collect_module_global_decls(
        self, hir_module: HirModule
    ) -> list[HirVarDecl]:
        """Collect declaration closures via the explicit module-global collaborator."""

        return self._global_variable_orchestrator.collect_module_global_decls(
            hir_module
        )

    def _emit_module_global_initializers(self) -> None:
        """Emit initialization via the explicit module-global collaborator."""

        self._global_variable_orchestrator.emit_module_global_initializers()

    def _emit_module_global_finalizers(self) -> None:
        """Emit finalization cleanup via the explicit module-global collaborator."""

        self._global_variable_orchestrator.emit_module_global_finalizers()

    @override
    def _module_global_for_decl(self, declaration: HirVarDecl) -> MirVar | None:
        """Look up global storage via the explicit module-global collaborator."""

        return self._global_variable_orchestrator.module_global_for_decl(declaration)

    def _module_global_for_name(self, name: str) -> MirVar | None:
        """Look up global storage by name via the explicit module-global collaborator."""

        return self._global_variable_orchestrator.module_global_for_name(name)

    def _module_global_callable_abi(self, decl: HirVarDecl) -> str | None:
        """Query callable ABI via the explicit module-global collaborator."""

        return self._global_variable_orchestrator.module_global_callable_abi(decl)

    def _module_global_cleanup_eh_region(
        self, name: str
    ) -> AbstractContextManager[None]:
        """Create a cleanup region via the explicit module-global collaborator."""

        return self._global_variable_orchestrator.module_global_cleanup_eh_region(name)

    def _tuple_elem_addr(
        self,
        tuple_ptr: MirVar,
        elem_type: HirType,
        index: int,
        name: str,
    ) -> MirVar:
        """Project an element address via the explicit tuple collaborator."""

        return self._tuple_orchestrator.tuple_elem_addr(
            tuple_ptr,
            elem_type,
            index,
            name,
        )

    def _homogeneous_tuple_lvalue_type(
        self,
        tuple_type: HirTupleType,
    ) -> HirType | None:
        """Query the homogeneous lvalue element type via the explicit tuple collaborator."""

        return self._tuple_orchestrator.homogeneous_lvalue_type(tuple_type)

    def _lower_hash_container_contains(
        self,
        obj: HirExpression,
        needle_expr: HirExpression,
        collection_type: HirDictType | HirSetType,
        result_type: HirType,
    ) -> MirVar:
        """Lower dict/set membership through the explicit contains collaborator."""

        host = cast(ContainsCallLoweringHost, cast(object, self))
        return lower_hash_container_contains(
            host, obj, needle_expr, collection_type, result_type
        )

    def _direct_constructor_call(
        self, expr: HirExpression | None
    ) -> HirCall | None:
        """Resolve a direct constructor call through the explicit constructor collaborator."""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return direct_constructor_call(host, expr)

    @override
    def _resolved_constructor_for_call(self, call: HirCall) -> HirFunction | None:
        """Resolve a constructor through the explicit constructor collaborator."""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return resolved_constructor_for_call(host, call)

    @override
    def _constructor_class_for_call(self, call: HirCall) -> HirClass | None:
        """Resolve a static class through the explicit constructor collaborator."""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return constructor_class_for_call(host, call)

    def _constructor_name(self, class_name: str, ctor: HirFunction | None) -> str:
        """Generate an ABI symbol name through the explicit constructor collaborator."""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return constructor_name(host, class_name, ctor)

    @override
    def _lower_constructor_arg_exprs(
        self, ctor: HirFunction | None, call: HirCall
    ) -> list[MirVar]:
        """Lower constructor arguments through the explicit constructor collaborator."""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return lower_constructor_arg_exprs(host, ctor, call)

    @override
    def _emit_constructor_call(
        self,
        *,
        class_name: str | None,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None:
        """Emit a call/invoke through the explicit constructor collaborator."""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        emit_constructor_call(
            host,
            class_name=cast(str, class_name),
            self_var=self_var,
            ctor=ctor,
            args=args,
            unwind_label=unwind_label,
        )

    def _constructor_call_needs_owned_arg_cleanup(self) -> bool:
        """Query owned-argument cleanup through the explicit constructor collaborator."""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return constructor_call_needs_owned_arg_cleanup(host)

    def _lower_array_membership_elem(
        self,
        array_ptr: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None,
    ) -> MirVar:
        """Load an array element through the array-membership collaborator."""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return lower_array_membership_elem(
            host,
            array_ptr,
            array_type,
            index,
            array_callable_storage_abi,
        )

    def _or_array_membership_bool(self, left: MirVar, right: MirVar) -> MirVar:
        """Merge membership results through the array-membership collaborator."""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return or_array_membership_bool(host, left, right)

    def _const_array_membership_bool(self, value: bool) -> MirVar:
        """Create a boolean constant through the array-membership collaborator."""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return const_array_membership_bool(host, value)

    def _lower_tuple_membership(
        self,
        tuple_expr: HirExpression,
        needle_expr: HirExpression,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """Lower tuple membership checks through the tuple-membership collaborator."""

        host = cast(TupleMembershipLoweringHost, cast(object, self))
        return lower_tuple_membership(host, tuple_expr, needle_expr, tuple_type)

    def _lower_tuple_membership_elem(
        self,
        tuple_ptr: MirVar,
        needle_var: MirVar,
        elem_type: HirType,
        index: int,
    ) -> MirVar:
        """Lower an element comparison through the tuple-membership collaborator."""

        host = cast(TupleMembershipLoweringHost, cast(object, self))
        return lower_tuple_membership_elem(host, tuple_ptr, needle_var, elem_type, index)

    def _tuple_membership_elem_comparable(
        self, value_type: HirType | None, elem_type: HirType
    ) -> bool:
        """Check element comparability through the tuple-membership collaborator."""

        host = cast(TupleMembershipLoweringHost, cast(object, self))
        return tuple_membership_elem_comparable(host, value_type, elem_type)

    def _lower_sequence_protocol_membership(self, expr: HirBinOp) -> MirVar:
        """Lower protocol membership through the sequence-membership collaborator."""

        host = cast(SequenceMembershipLoweringHost, cast(object, self))
        return lower_sequence_protocol_membership(host, expr)

    def _set_sequence_membership_block(self, block: MirBasicBlock) -> None:
        """Update the current sequence-membership block through the narrow host contract."""

        self._set_current_block(block)

    def _emit_class_assign_for_decl(self, decl: HirVarDecl, target: MirVar) -> bool:
        """Handle declaration initialization through the class-assignment collaborator."""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign_for_decl(host, decl, target)

    def _emit_class_assign(
        self, owner: ClassAssignmentOwner, target: MirVar
    ) -> bool:
        """Emit an assignment hook through the class-assignment collaborator."""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign(host, owner, target)

    def _emit_class_assign_from_vars(
        self,
        owner: HirParam,
        target: MirVar,
        sources: list[MirVar],
    ) -> bool:
        """Consume the lowered source variable through the class-assignment collaborator."""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign_from_vars(host, owner, target, sources)

    def _emit_class_assign_call(
        self, assign_func: HirFunction, args: list[MirVar]
    ) -> bool:
        """Emit a call/invoke through the class-assignment collaborator."""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign_call(host, assign_func, args)

    def _class_assign_callee(self, func: HirFunction) -> str:
        """Return the lowered symbol for class assignment."""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return class_assign_callee(host, func)

    @property
    @override
    def _module_session(self) -> MirLoweringModuleSession:
        """Return the module state for the current lowering session."""

        return self._session.module

    @_module_session.setter
    def _module_session(self, value: MirLoweringModuleSession) -> None:
        self._session.module = value

    @property
    @override
    def _function_context(self) -> MirFunctionContextState:
        """Return the function state for the current lowering session."""

        return self._session.function

    @_function_context.setter
    def _function_context(self, value: MirFunctionContextState) -> None:
        self._session.function = value

    @property
    @override
    def _analysis_state(self) -> MirLoweringAnalysisState:
        """Return the analysis state for the current lowering session."""

        return self._session.analysis

    @_analysis_state.setter
    def _analysis_state(self, value: MirLoweringAnalysisState) -> None:
        self._session.analysis = value

    @property
    @override
    def _callable_storage_state(self) -> MirCallableStorageState:
        """Return the callable-storage state for the current lowering session."""

        return self._session.callable_storage

    @_callable_storage_state.setter
    def _callable_storage_state(self, value: MirCallableStorageState) -> None:
        self._session.callable_storage = value

    @property
    @override
    def _loop_state(self) -> MirLoopState:
        """Return the loop state for the current lowering session."""

        return self._session.loop

    @_loop_state.setter
    def _loop_state(self, value: MirLoopState) -> None:
        self._session.loop = value

    @property
    @override
    def _exception_state(self) -> MirExceptionLoweringState:
        """Return the exception state for the current lowering session."""

        return self._session.exception

    @_exception_state.setter
    def _exception_state(self, value: MirExceptionLoweringState) -> None:
        self._session.exception = value

    @property
    @override
    def _cleanup_state(self) -> MirCleanupLoweringState:
        """Return the cleanup state uniquely owned by the current lowering session."""

        return self._session.cleanup

    @_cleanup_state.setter
    def _cleanup_state(self, value: MirCleanupLoweringState) -> None:
        self._session.cleanup = value

    @property
    @override
    def _externalize_imported_dependencies(self) -> bool:
        return self._session.externalize_imported_dependencies

    @_externalize_imported_dependencies.setter
    def _externalize_imported_dependencies(self, value: bool) -> None:
        self._session.externalize_imported_dependencies = value

    @property
    @override
    def _saved_internal_module_state(self) -> FunctionExecutionState | None:
        return self._session.saved_internal_module_state

    @_saved_internal_module_state.setter
    def _saved_internal_module_state(
        self, value: FunctionExecutionState | None
    ) -> None:
        self._session.saved_internal_module_state = value

    @property
    def _collaborators(self) -> MirLoweringCollaborators:
        """Return the collaborator bundle uniquely owned by the current lowering session."""

        return cast(MirLoweringCollaborators, self._session.collaborators)

    @_collaborators.setter
    def _collaborators(self, value: MirLoweringCollaborators) -> None:
        self._session.collaborators = value

    @property
    def _statement_finally_orchestrator(self) -> StatementFinallyLoweringOrchestrator:
        return self._collaborators.statement_finally

    @property
    def _return_dispatch_orchestrator(self) -> ReturnDispatchLoweringOrchestrator:
        return self._collaborators.return_dispatch

    @property
    def _container_return_orchestrator(self) -> ContainerReturnLoweringOrchestrator:
        return self._collaborators.container_return

    @property
    def _aggregate_return_orchestrator(self) -> AggregateReturnLoweringOrchestrator:
        return self._collaborators.aggregate_return

    @property
    def _function_param_orchestrator(self) -> FunctionParamLoweringOrchestrator:
        return self._collaborators.function_param

    @property
    def _list_membership_orchestrator(self) -> ListMembershipLoweringOrchestrator:
        return self._collaborators.list_membership

    @property
    def _dict_view_orchestrator(self) -> DictViewLoweringOrchestrator:
        return self._collaborators.dict_view

    @property
    def _dict_view_membership_orchestrator(
        self,
    ) -> DictViewMembershipLoweringOrchestrator:
        return self._collaborators.dict_view_membership

    @property
    def _tuple_orchestrator(self) -> TupleLoweringOrchestrator:
        return self._collaborators.tuple

    @property
    def _reflection_orchestrator(self) -> ReflectionLoweringOrchestrator:
        return self._collaborators.reflection

    @property
    def _global_variable_orchestrator(self) -> GlobalVariableLoweringOrchestrator:
        return self._collaborators.global_variable

    @property
    def _lifetime_orchestrator(self) -> LifetimeLoweringOrchestrator:
        return self._collaborators.lifetime

    @property
    def _variable_orchestrator(self) -> VariableLoweringOrchestrator:
        return self._collaborators.variable

    @property
    def _control_flow_orchestrator(self) -> ControlFlowLoweringOrchestrator:
        return self._collaborators.control_flow

    @property
    def _assignment_orchestrator(self) -> AssignmentLoweringOrchestrator:
        return self._collaborators.assignment

    @property
    def _loop_orchestrator(self) -> LoopLoweringOrchestrator:
        return self._collaborators.loop

    @property
    def _exception_orchestrator(self) -> ExceptionLoweringOrchestrator:
        return self._collaborators.exception

    @property
    def _cleanup_scope_orchestrator(self) -> CleanupScopeLoweringOrchestrator:
        return self._collaborators.cleanup_scope

    def __init__(self, *, externalize_imported_dependencies: bool = False) -> None:
        # Exception state mixins initialize the zero-cost region stack during
        # ``super().__init__``; install its backing session before that call so
        # the delegated property remains valid throughout MRO construction.
        self._session = MirLoweringSession.create()
        super().__init__()
        # Step 1: Validate ownership/ABI/unwind capabilities first to avoid silent unsafe defaults when mixins are missing.
        validate_mir_lowering_capabilities(self)
        # Preserve session owner identity; temporary state written by EH mixins during initialization
        # is cleared together after capability validation, without replacing the session object held by the composition root.
        self._session.reset()
        self._externalize_imported_dependencies = externalize_imported_dependencies
        # Functions, blocks, and variables are owned by function context; feature fragments only consume
        # non-null views once lowering starts, and snapshots explicitly preserve this lifetime boundary.
        # Module-level declarations, nested functions, and ABI indices are held by ``_module_session``.
        self._saved_internal_module_state = None
        # All collaborators are owned by one explicit bundle.  The root keeps
        # compatibility aliases below, but construction and lifetime ownership
        # live in ``MirLoweringCollaborators`` rather than in this facade.
        self._collaborators = MirLoweringCollaborators.create(
            MirLoweringCollaboratorContext(
                lower=cast(LoweringHost, cast(object, self)),
                function=cast(FunctionLoweringHost, cast(object, self)),
                expression=cast(ExpressionLoweringContext, cast(object, self)),
                tuple=cast(TupleLoweringHost, cast(object, self)),
                list_membership=cast(ListMembershipLoweringHost, cast(object, self)),
                control_flow=cast(MatchControlFlowHost, cast(object, self)),
                assignment=cast(AssignmentLoweringHost, cast(object, self)),
                loop=cast(LoopLoweringHost, cast(object, self)),
                lvalue=cast(LvalueLoweringHost, cast(object, self)),
                exception=cast(ExceptionLoweringHost, cast(object, self)),
                cleanup=cast(CleanupLoweringContext, cast(object, self)),
            )
        )
        # Effects stay fixed once HIR semantic resolution completes; cache root queries by function identity
        # to avoid re-traversing the same call graph across eligibility and lowering consumers.

    @override
    def lower_module(self, hir_module: HirModule) -> MirModule:
        """Lower an entire HIR module through the explicit module orchestrator."""

        return MirModuleLoweringOrchestrator(
            cast(FunctionLoweringHost, cast(object, self))
        ).run(hir_module)

    def _lower_stmt(self, stmt: HirStatement) -> None:
        """Dispatch a statement to the stable statement/finally collaborator."""

        self._statement_finally_orchestrator.lower_stmt(stmt)

    def _emit_active_finally_bodies(
        self,
        *,
        target_check_label: str | None = None,
    ) -> None:
        """Emit the finally body for the current scope."""

        self._statement_finally_orchestrator.emit_active_finally_bodies(
            target_check_label=target_check_label
        )

    def _emit_finally_body(self, frame_or_body: FinallyFrame | FinallyBody) -> None:
        """Emit a finally body in an isolated scope."""

        self._statement_finally_orchestrator.emit_finally_body(frame_or_body)

    def _lower_return(self, stmt: HirReturn) -> None:
        """Dispatch return handling to the return-value ownership collaborator."""

        self._return_dispatch_orchestrator.lower(stmt)

    def _prepare_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare a return value satisfying the function ABI."""

        return self._return_dispatch_orchestrator.prepare_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )

    def _materialize_direct_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar | None:
        """Materialize a direct return value that already has independent ownership."""

        return self._return_dispatch_orchestrator.materialize_direct_value(
            source_expr=source_expr,
            value=value,
            value_type=value_type,
            mir_function=mir_function,
        )

    def _prepare_array_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare an array return value."""

        return self._return_dispatch_orchestrator.prepare_array_value(
            value,
            mir_function,
        )

    def _prepare_callable_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare a callable return value."""

        return self._container_return_orchestrator.prepare_callable_value(
            value,
            mir_function,
        )

    def _prepare_list_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare a list return value."""

        return self._container_return_orchestrator.prepare_list_value(
            value,
            mir_function,
        )

    def _prepare_dict_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare a dict return value."""

        return self._container_return_orchestrator.prepare_dict_value(
            value,
            mir_function,
        )

    def _prepare_set_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare a set return value."""

        return self._container_return_orchestrator.prepare_set_value(
            value,
            mir_function,
        )

    def _prepare_tuple_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare a tuple return value."""

        return self._aggregate_return_orchestrator.prepare_tuple_value(
            value,
            mir_function,
        )

    def _prepare_variant_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """Prepare a variant return value."""

        return self._aggregate_return_orchestrator.prepare_variant_value(
            value,
            mir_function,
        )

    def _emit_return_exit_cleanups(
        self,
        *,
        moved_class_temp: MirVar | None = None,
    ) -> bool:
        """Emit exit cleanup on the return path."""

        active_func = cast(MirFunction | None, self._current_func)
        if active_func is not None:
            with active_func.push_synthetic_debug_span():
                return self._aggregate_return_orchestrator.emit_return_exit_cleanups(
                    moved_class_temp=moved_class_temp
                )
        return self._aggregate_return_orchestrator.emit_return_exit_cleanups(
            moved_class_temp=moved_class_temp
        )

    def _append_method_self_param(self, func: HirFunction, cls_name: str) -> None:
        """Register the method receiver parameter."""

        self._function_param_orchestrator.append_method_self_param(func, cls_name)

    def _append_user_param_vars(
        self,
        params: list[HirParam],
    ) -> list[tuple[HirParam, MirVar, str | None]]:
        """Create MIR entry variables for user parameters."""

        return self._function_param_orchestrator.append_user_param_vars(params)

    def _materialize_param_slots(
        self,
        pending: list[tuple[HirParam, MirVar, str | None]],
    ) -> None:
        """Materialize a local slot for a parameter."""

        self._function_param_orchestrator.materialize_param_slots(pending)

    def _materialize_plain_param(
        self,
        param: HirParam,
        param_var: MirVar,
    ) -> None:
        """Materialize a local slot for a regular parameter."""

        self._function_param_orchestrator.materialize_plain_param(param, param_var)

    def _materialize_class_param(
        self,
        param: HirParam,
        param_var: MirVar,
        cls_name: str,
    ) -> None:
        """Materialize a local slot for a class parameter."""

        self._function_param_orchestrator.materialize_class_param(
            param,
            param_var,
            cls_name,
        )

    def _class_param_name(self, param: HirParam) -> str | None:
        """Return the class hint name of a parameter."""

        return self._function_param_orchestrator.class_param_name(param)

    @override
    def _param_declared_type(self, param: HirParam) -> HirType | None:
        """Return the declared type of a parameter."""

        return self._function_param_orchestrator.param_declared_type(param)
