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


class MirLowerer(  # pyright: ignore[reportIncompatibleMethodOverride]  # 多个窄 host contract 的静态 overload 由运行时显式组合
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
        """通过 array-membership collaborator lower 固定数组包含判断。"""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return lower_array_membership(host, array_expr, needle_expr, array_type)

    @override
    def _lower_builtin_contains_method_call(
        self,
        expr: HirCall,
    ) -> tuple[MirVar, HirType] | None:
        """通过显式 contains collaborator 分派容器 contains 调用。"""

        host = cast(ContainsCallLoweringHost, cast(object, self))
        return lower_builtin_contains_method_call(host, expr)

    def _lower_list_membership(
        self,
        list_expr: HirExpression,
        needle_expr: HirExpression,
        list_type: HirListType,
    ) -> MirVar:
        """通过显式 list-membership collaborator lower list membership。"""

        return self._list_membership_orchestrator.lower(
            list_expr, needle_expr, list_type
        )

    def _lower_dict_view_membership(
        self,
        expr: HirExpression,
        needle_expr: HirExpression,
    ) -> MirVar:
        """通过显式 dict-view collaborator lower membership。"""

        return self._dict_view_membership_orchestrator.lower(expr, needle_expr)

    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        """通过 dict-view collaborator 判断 view 类型。"""

        return self._dict_view_orchestrator.is_dict_view_type(typ)

    def _dict_view_source_expr(self, expr: HirExpression) -> HirExpression:
        """通过 dict-view collaborator 提取 source expression。"""

        return self._dict_view_orchestrator.dict_view_source_expr(expr)

    @override
    def _lower_dict_view_expr(
        self, expr: HirCall
    ) -> tuple[MirVar, HirUnresolvedType] | None:
        """通过 dict-view collaborator lower view construction。"""

        return self._dict_view_orchestrator.lower_dict_view_expr(expr)

    def _init_dict_view_storage(
        self,
        expr: HirCall,
        view_var: MirVar,
        view_type: HirType | None = None,
    ) -> None:
        """通过 dict-view collaborator 初始化 view storage。"""

        self._dict_view_orchestrator.init_dict_view_storage(expr, view_var, view_type)

    def _lower_dict_view_source(self, expr: HirExpression) -> MirVar:
        """通过 dict-view collaborator lower view source。"""

        return self._dict_view_orchestrator.lower_dict_view_source(expr)

    def _dict_view_storage_type(self, typ: HirType | None) -> HirType:
        """通过 dict-view collaborator 返回 view storage type。"""

        return self._dict_view_orchestrator.dict_view_storage_type(typ)

    def _dict_view_dict_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """通过 dict-view collaborator 返回内部 dict slot。"""

        return self._dict_view_orchestrator.dict_view_dict_slot(view_var, view_type)

    def _dict_view_owned_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """通过 dict-view collaborator 返回 ownership slot。"""

        return self._dict_view_orchestrator.dict_view_owned_slot(view_var, view_type)

    def _load_dict_view_dict(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """通过 dict-view collaborator 读取底层 dict。"""

        return self._dict_view_orchestrator.load_dict_view_dict(view_var, view_type)

    def _dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType:
        """通过 dict-view collaborator 返回 key type。"""

        return self._dict_view_orchestrator.dict_view_key_type(view_type)

    def _dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType:
        """通过 dict-view collaborator 返回 value type。"""

        return self._dict_view_orchestrator.dict_view_value_type(view_type)

    def _dict_view_iter_type(self, view_type: HirUnresolvedType) -> HirType:
        """通过 dict-view collaborator 返回 iteration type。"""

        return self._dict_view_orchestrator.dict_view_iter_type(view_type)

    def _lower_for_dict_view(
        self, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        """通过 dict-view collaborator lower direct view iteration。"""

        self._dict_view_orchestrator.lower_for_dict_view(stmt, view_type)

    def _lower_for_enumerate_dict_view(
        self, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        """通过 dict-view collaborator lower enumerate view iteration。"""

        self._dict_view_orchestrator.lower_for_enumerate_dict_view(stmt, view_type)

    def _lower_dict_view_index_loop(
        self,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        """通过 dict-view collaborator lower index loop。"""

        self._dict_view_orchestrator.lower_dict_view_index_loop(
            stmt, dict_var, view_type, target_specs
        )

    def _prepare_dict_view_loop_targets(
        self,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
        dict_var: MirVar,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        """通过 dict-view collaborator 准备 loop targets。"""

        return self._dict_view_orchestrator.prepare_dict_view_loop_targets(
            view_type, target_specs, dict_var
        )

    def _initialize_dict_view_loop(
        self, dict_var: MirVar, int64_type: HirPrimitiveType
    ) -> tuple[MirVar, MirVar]:
        """通过 dict-view collaborator 初始化 loop state。"""

        return self._dict_view_orchestrator.initialize_dict_view_loop(
            dict_var, int64_type
        )

    def _create_dict_view_loop_blocks(
        self,
    ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]:
        """通过 dict-view collaborator 创建 loop blocks。"""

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
        """通过 dict-view collaborator 发射 loop condition。"""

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
        """通过 dict-view collaborator 发射 loop body。"""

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
        """通过 dict-view collaborator 发射 loop step。"""

        self._dict_view_orchestrator.lower_dict_view_step(
            step_block, idx_alloc, cond_label
        )

    def _lower_dict_view_key(
        self, dict_var: MirVar, key_type: HirType, idx_val: MirVar
    ) -> MirVar:
        """通过 dict-view collaborator 读取 key。"""

        return self._dict_view_orchestrator.lower_dict_view_key(
            dict_var, key_type, idx_val
        )

    def _lower_dict_view_value(
        self, dict_var: MirVar, value_type: HirType, idx_val: MirVar
    ) -> MirVar:
        """通过 dict-view collaborator 读取 value。"""

        return self._dict_view_orchestrator.lower_dict_view_value(
            dict_var, value_type, idx_val
        )

    def _dict_view_target_uses_clean_callable_value(
        self, view_type: HirUnresolvedType, target_type: HirType, source: str
    ) -> bool:
        """通过 dict-view collaborator 判断 clean callable value。"""

        return self._dict_view_orchestrator.dict_view_target_uses_clean_callable_value(
            view_type, target_type, source
        )

    def _dict_view_target_uses_clean_callable_list_value(
        self, view_type: HirUnresolvedType, target_type: HirType, source: str
    ) -> bool:
        """通过 dict-view collaborator 判断 clean callable list value。"""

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
        """通过 dict-view collaborator 物化 items tuple。"""

        return self._dict_view_orchestrator.lower_dict_view_item_tuple(
            key_var, value_var, key_type, value_type, iter_type
        )

    @override
    def _lower_membership_expr(
        self, expr: HirBinOp
    ) -> tuple[MirVar, HirType]:
        """通过显式 membership collaborator 分派 in/not-in。"""

        host = cast(MembershipExpressionLoweringHost, cast(object, self))
        return lower_membership_expr(host, expr)

    def _lower_positive_membership_expr(self, expr: HirBinOp) -> MirVar:
        """通过显式 membership collaborator lower 未取反分支。"""

        host = cast(MembershipExpressionLoweringHost, cast(object, self))
        return lower_positive_membership_expr(host, expr)

    def _const_bool_var(self, value: bool, name: str) -> MirVar:
        """通过 tuple collaborator 创建当前函数的布尔常量变量。"""

        return self._tuple_orchestrator.const_bool_var(value, name)

    def _and_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        """通过 tuple collaborator 合并两个布尔变量。"""

        return self._tuple_orchestrator.and_bool_vars(left, right, name)

    def _or_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        """通过 tuple collaborator 合并两个布尔变量的或结果。"""

        return self._tuple_orchestrator.or_bool_vars(left, right, name)

    def _lower_tuple_operand_addr(self, expr: HirExpression) -> MirVar:
        """通过 tuple collaborator 获取 tuple operand 地址。"""

        return self._tuple_orchestrator.lower_tuple_operand_addr(expr)

    def _load_tuple_equality_elem(
        self,
        elem_addr: MirVar,
        elem_type: HirType,
        name: str,
    ) -> MirVar:
        """通过 tuple collaborator 加载 equality comparison 的元素值。"""

        return self._tuple_orchestrator.load_tuple_equality_elem(
            elem_addr, elem_type, name
        )

    @override
    def _is_tuple_comparison_expr(self, expr: HirBinOp) -> bool:
        """通过显式 tuple collaborator 判定 comparison 分派。"""

        return self._tuple_orchestrator.is_comparison(expr)

    @override
    def _lower_tuple_comparison_expr(
        self,
        expr: HirBinOp,
    ) -> tuple[MirVar, HirType | None]:
        """通过显式 tuple collaborator lower comparison。"""

        return self._tuple_orchestrator.lower_comparison(expr)

    @override
    def _lower_tuple_subscript_value(
        self,
        expr: HirSubscript,
        tuple_type: HirTupleType,
    ) -> tuple[MirVar, HirType | None]:
        """通过显式 tuple collaborator lower value subscript。"""

        return self._tuple_orchestrator.lower_subscript_value(expr, tuple_type)

    def _lower_dynamic_tuple_subscript_addr(
        self,
        expr: HirSubscript,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """通过显式 tuple collaborator lower dynamic lvalue subscript。"""

        return self._tuple_orchestrator.lower_dynamic_subscript_addr(expr, tuple_type)

    @override
    def _lower_isinstance_expr(
        self, expr: HirIsinstance
    ) -> tuple[MirVar, HirType | None]:
        """通过显式 reflection collaborator lower ``isinstance``。"""

        return self._reflection_orchestrator.lower_isinstance_expr(expr)

    @override
    def _lower_type_expr(
        self, expr: HirTypeExpr
    ) -> tuple[MirVar, HirType | None]:
        """通过显式 reflection collaborator lower ``type``。"""

        return self._reflection_orchestrator.lower_type_expr(expr)

    @override
    def _lower_hasattr_expr(
        self, expr: HirHasattr
    ) -> tuple[MirVar, HirType | None]:
        """通过显式 reflection collaborator lower ``hasattr``。"""

        return self._reflection_orchestrator.lower_hasattr_expr(expr)

    def _combine_variant_tag_matches(
        self,
        tag_var: MirVar,
        target_indexes: list[int],
        result_type: HirType | None,
    ) -> MirVar:
        """通过显式 reflection collaborator 合并 variant tag 条件。"""

        return self._reflection_orchestrator.combine_variant_tag_matches(
            tag_var,
            target_indexes,
            result_type,
        )

    def _lower_del(self, stmt: HirDel) -> None:
        """通过显式 lifetime collaborator lower ``del``。"""

        self._lifetime_orchestrator.lower_del(stmt)

    @override
    def _lower_new_expr(
        self, expr: HirNewExpr
    ) -> tuple[MirVar, HirType | None]:
        """通过显式 lifetime collaborator lower ``new``。"""

        return self._lifetime_orchestrator.lower_new_expr(expr)

    def _lower_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> tuple[MirVar, HirType | None]:
        """通过 array-allocation kernel lower owning array construction。"""

        return LifetimeArrayAllocationKernel.lower_new_array_expr(
            cast(LifetimeLoweringHost, cast(object, self)), expr, target_type
        )

    def _lower_placement_new_array_expr(
        self, expr: HirNewExpr, target_type: HirArrayType
    ) -> tuple[MirVar, HirType | None]:
        """通过 array-allocation kernel lower placement array construction。"""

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
        """通过 array-allocation kernel 构造 array metadata。"""

        return LifetimeArrayAllocationKernel.new_array_meta(
            cast(LifetimeLoweringHost, cast(object, self)),
            expr,
            target_type,
            owns_storage=_owns_storage,
        )

    def _array_default_ctors_use_zero_cost(self, meta: NewArrayMetadata) -> bool:
        """通过 array-allocation kernel 判断 zero-cost array constructors。"""

        return LifetimeArrayAllocationKernel.array_default_ctors_use_zero_cost(
            cast(LifetimeLoweringHost, cast(object, self)), meta
        )

    def _array_static_size_value(self, array_type: HirArrayType) -> int:
        """通过 array-allocation kernel 读取静态 array size。"""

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
        """通过 array-allocation kernel 发射 element address。"""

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
        """通过 lifetime kernel 发射 delete。"""

        LifetimeLoweringKernel.emit_delete(
            cast(LifetimeLoweringHost, cast(object, self)), target_var, inner_type,
            clear_slot=clear_slot,
        )

    def _clear_deleted_name_slot(
        self, name: str, target_type: HirRefType
    ) -> None:
        """通过 lifetime kernel 清理 deleted name slot。"""

        LifetimeLoweringKernel.clear_deleted_name_slot(
            cast(LifetimeLoweringHost, cast(object, self)), name, target_type
        )

    def _lower_placement_new_object_expr(
        self, expr: HirNewExpr
    ) -> tuple[MirVar, HirType | None]:
        """通过 lifetime kernel lower placement object。"""

        return LifetimeLoweringKernel.lower_placement_new_object_expr(
            cast(LifetimeLoweringHost, cast(object, self)), expr
        )

    def _lower_new_object_expr(
        self, expr: HirNewExpr
    ) -> tuple[MirVar, HirType | None]:
        """通过 lifetime kernel lower object construction。"""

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
        """通过 lifetime kernel 发射 array default constructors。"""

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
        """通过 lifetime kernel 构造 array cleanup landing。"""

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
        """通过 lifetime kernel 写入 array cleanup。"""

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
        """通过 lifetime kernel 重抛 array cleanup 异常。"""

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
        """通过显式 variable collaborator lower 变量声明。"""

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
        """通过 variable kernel lower 初始化表达式。"""

        lower_var_initializer_kernel(
            cast(FunctionLoweringHost, cast(object, self)),
            decl=decl,
            alloc_var=alloc_var,
            decl_type=decl_type,
            force_legacy_callable_storage=force_legacy_callable_storage,
            struct_hint=struct_hint,
        )

    def _lower_var_redefinition(self, decl: HirVarDecl) -> bool:
        """通过 variable kernel lower 重定义。"""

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
        """通过 variable kernel 查询后续 legacy callable 赋值。"""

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
        """通过 variable kernel 查询 callable 声明的后续重定义。"""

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
        """通过 variable kernel 查询 callable 参数的后续重定义。"""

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
        """通过 variable kernel 查询 tuple iterator ABI。"""

        return tuple_iterator_decl_callable_abis_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl, decl_type
        )

    def _tuple_initializer_source_callable_abis(
        self, initializer: HirExpression | None
    ) -> tuple[str | None, ...] | None:
        """通过 variable kernel 查询 tuple initializer ABI。"""

        return tuple_initializer_source_callable_abis_kernel(
            cast(FunctionLoweringHost, cast(object, self)), initializer
        )

    def _function_alias_is_runtime_value(self, decl: HirVarDecl) -> bool:
        """通过 variable kernel 判断 function alias 是否为运行时值。"""

        return function_alias_is_runtime_value_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl
        )

    @override
    def _function_alias_has_duck_params(self, target: HirFunction) -> bool:
        """通过 variable kernel 判断 alias 是否含 duck 参数。"""

        return function_alias_has_duck_params_kernel(
            cast(FunctionLoweringHost, cast(object, self)), target
        )

    def _lower_runtime_function_alias_decl(self, decl: HirVarDecl) -> None:
        """通过 variable kernel lower runtime function alias。"""

        lower_runtime_function_alias_decl_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl
        )

    def _is_ref_like_type(self, typ: HirType | None) -> bool:
        """通过 variable kernel 判断引用类类型。"""

        return is_ref_like_type_kernel(cast(FunctionLoweringHost, cast(object, self)), typ)

    def _invalidate_match_narrowing_for_var_redefinition(
        self, decl: HirVarDecl, alloc: MirVar
    ) -> None:
        """通过 variable kernel 失效重定义后的 match narrowing。"""

        invalidate_match_narrowing_for_var_redefinition_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl, alloc
        )

    def _lower_ctor_var_decl(self, decl: HirVarDecl, call: HirCall) -> None:
        """通过 variable kernel lower constructor-backed local。"""

        lower_ctor_var_decl_kernel(
            cast(FunctionLoweringHost, cast(object, self)), decl, call
        )

    @override
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool:
        """通过 lvalue collaborator 判断地址可用性。"""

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
        """通过 lvalue collaborator materialize 拥有 cleanup 的 source。"""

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
        """通过 lvalue collaborator lower slice index metadata。"""

        return self._collaborators.lvalue.lower_slice_index_parts(expr)

    def _lower_slice_field(
        self, expr: HirExpression, field_name: str
    ) -> MirVar:
        """通过 lvalue collaborator lower slice field。"""

        return self._collaborators.lvalue.lower_slice_field(expr, field_name)

    def _lower_slice_bool_field(
        self, expr: HirExpression, field_name: str
    ) -> MirVar:
        """通过 lvalue collaborator lower slice boolean field。"""

        return self._collaborators.lvalue.lower_slice_bool_field(expr, field_name)

    @override
    def _lower_slice_part(
        self, expr: HirExpression | None, default_value: int
    ) -> MirVar:
        """通过 lvalue collaborator lower slice boundary。"""

        return self._collaborators.lvalue.lower_slice_part(expr, default_value)

    @override
    def _lower_slice_subscript(
        self, expr: HirSubscript
    ) -> ExpressionLoweringResult:
        """通过 lvalue collaborator lower list slice。"""

        return self._collaborators.lvalue.lower_slice_subscript(expr)

    def _lower_slice_assign(
        self, target: HirSubscript, value: MirVar
    ) -> bool:
        """通过 lvalue collaborator lower list slice assignment。"""

        return self._collaborators.lvalue.lower_slice_assign(target, value)

    @override
    def _lower_lvalue_addr(
        self, expression: HirExpression, *, use_narrowing: bool = True
    ) -> MirVar:
        """通过 lvalue collaborator lower addressable expression。"""

        return self._collaborators.lvalue.lower_lvalue_addr(
            expression, use_narrowing=use_narrowing
        )

    @override
    def _lower_class_value_temp_addr(
        self, expr: HirExpression, typ: HirType | None = None
    ) -> MirVar:
        """通过 lvalue collaborator materialize class value address。"""

        return self._collaborators.lvalue.lower_class_value_temp_addr(expr, typ)

    @override
    def _lower_subscript_addr(
        self, expr: HirSubscript
    ) -> MirVar | None:
        """通过 lvalue collaborator lower subscript address。"""

        return self._collaborators.lvalue.lower_subscript_addr(expr)

    def _lower_assign(self, stmt: HirAssign) -> None:
        """通过显式 assignment collaborator lower 赋值。"""

        self._assignment_orchestrator.lower_assign(stmt)

    def _lower_assignment_value(
        self, stmt: HirAssign
    ) -> tuple[MirVar, HirType | None]:
        """通过 assignment collaborator lower 赋值右值。"""

        return self._assignment_orchestrator.lower_assignment_value(stmt)

    def _assignment_storage_type(
        self, target: HirExpression, target_alloc: MirVar | None
    ) -> HirType | None:
        """通过 assignment collaborator 获取目标存储类型。"""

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
        """通过 assignment collaborator 写入构造函数成员目标。"""

        self._assignment_orchestrator.store_constructor_member_target(
            stmt,
            val,
            is_constructor_field_initializer=is_constructor_field_initializer,
        )

    def _store_name_target(self, stmt: HirAssign, val: MirVar) -> None:
        """通过 assignment collaborator 写入名称目标。"""

        self._assignment_orchestrator.store_name_target(stmt, val)

    def _invalidate_match_narrowing_for_name_assignment(
        self, target: HirNameRef, alloc: MirVar
    ) -> None:
        """通过 assignment collaborator 清理名称 narrowing。"""

        self._assignment_orchestrator.invalidate_match_narrowing_for_name_assignment(
            target, alloc
        )

    def _invalidate_match_narrowing_for_assignment_target(
        self, target: HirExpression, addr: MirVar
    ) -> None:
        """通过 assignment collaborator 清理目标 narrowing。"""

        self._assignment_orchestrator.invalidate_match_narrowing_for_assignment_target(
            target, addr
        )

    def _mark_constructor_self_field_initializer(self, stmt: HirAssign) -> bool:
        """通过 assignment collaborator 登记构造函数字段初始化。"""

        return self._assignment_orchestrator.mark_constructor_self_field_initializer(
            stmt
        )

    def _mark_constructor_self_field_runtime_initialized(
        self, stmt: HirAssign
    ) -> None:
        """通过 assignment collaborator 登记构造函数字段状态。"""

        self._assignment_orchestrator.mark_constructor_self_field_runtime_initialized(
            stmt
        )

    def _emit_constructor_self_field_overwrite_cleanup_if_needed(
        self, stmt: HirAssign
    ) -> None:
        """通过 assignment collaborator 发射构造函数字段覆盖 cleanup。"""

        self._assignment_orchestrator.emit_constructor_self_field_overwrite_cleanup_if_needed(
            stmt
        )

    def _is_constructor_self_field_assign(self, stmt: HirAssign) -> bool:
        """通过 assignment collaborator 判断构造函数字段赋值。"""

        return self._assignment_orchestrator.is_constructor_self_field_assign(stmt)

    def _emit_constructor_assignment_to_target(
        self,
        stmt: HirAssign,
        *,
        is_constructor_field_initializer: bool,
        target_type_hint: HirType | None = None,
    ) -> bool:
        """通过 assignment collaborator 处理构造函数目标写入。"""

        return self._assignment_orchestrator.emit_constructor_assignment_to_target(
            stmt,
            is_constructor_field_initializer=is_constructor_field_initializer,
            target_type_hint=target_type_hint,
        )

    def _assignment_target_addr(self, target: HirExpression) -> MirVar | None:
        """通过 assignment collaborator 获取目标地址。"""

        return self._assignment_orchestrator.assignment_target_addr(target)

    def _store_to_existing_target(
        self,
        target: HirExpression,
        val: MirVar,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        """通过 assignment collaborator 写入已有目标。"""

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
        """通过 assignment collaborator 写入下标目标。"""

        self._assignment_orchestrator.store_to_subscript_target(
            target, val, cleanup_existing=cleanup_existing
        )

    def _emit_dict_set(
        self, target: HirSubscript, val: MirVar, dict_type: HirDictType
    ) -> None:
        """通过 assignment collaborator 发射 dict 写入。"""

        self._assignment_orchestrator.emit_dict_set(target, val, dict_type)

    def _sync_assignment_callable_storage_metadata(
        self, target: MirVar, value: MirVar
    ) -> None:
        """通过 assignment collaborator 同步 callable storage metadata。"""

        self._assignment_orchestrator.sync_assignment_callable_storage_metadata(
            target, value
        )

    def _is_slice_assignment_target(self, target: HirSubscript) -> bool:
        """通过 assignment collaborator 判断 slice assignment。"""

        return self._assignment_orchestrator.is_slice_assignment_target(target)

    def _emit_sequence_protocol_setitem(
        self, target: HirSubscript, val: MirVar
    ) -> None:
        """通过 assignment collaborator 发射 sequence setitem。"""

        self._assignment_orchestrator.emit_sequence_protocol_setitem(target, val)

    def _store_to_addr(
        self,
        address: MirVar,
        val: MirVar,
        target_type: HirType,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        """通过 assignment collaborator 向地址写入。"""

        self._assignment_orchestrator.store_to_addr(
            address, val, target_type, cleanup_existing=cleanup_existing
        )

    def _assign_target_alloc(self, target: HirNameRef) -> MirVar | None:
        """通过 assignment collaborator 读取名称目标槽位。"""

        return self._assignment_orchestrator.assign_target_alloc(target)

    def _required_target_type(self, target: HirExpression) -> HirType:
        """通过 assignment collaborator 获取目标类型。"""

        return self._assignment_orchestrator.required_target_type(target)

    def _emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None:
        """通过 assignment collaborator 发射覆盖析构。"""

        active_func = cast(MirFunction | None, self._current_func)
        if active_func is not None:
            with active_func.push_synthetic_debug_span():
                self._assignment_orchestrator.emit_destructor_for_address(addr, typ)
            return
        self._assignment_orchestrator.emit_destructor_for_address(addr, typ)

    def _emit_assignment_tuple_destructor(
        self, addr: MirVar, tuple_type: HirTupleType
    ) -> None:
        """通过 assignment collaborator 发射 tuple 覆盖析构。"""

        self._assignment_orchestrator.emit_assignment_tuple_destructor(
            addr, tuple_type
        )

    def _emit_assignment_array_destructor(
        self, addr: MirVar, array_type: HirArrayType
    ) -> None:
        """通过 assignment collaborator 发射 array 覆盖析构。"""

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
        """通过 assignment collaborator 发射容器覆盖析构。"""

        self._assignment_orchestrator.emit_assignment_container_destructor(
            addr, storage_type, container_type, kind
        )

    def _emit_assignment_callable_destructor(
        self,
        addr: MirVar,
        storage_type: HirType,
        callable_type: HirFuncType,
    ) -> None:
        """通过 assignment collaborator 发射 callable 覆盖析构。"""

        self._assignment_orchestrator.emit_assignment_callable_destructor(
            addr, storage_type, callable_type
        )

    def _lower_tuple_destructure(
        self, stmt: HirAssign, val: MirVar, val_type: HirType | None
    ) -> None:
        """通过 assignment collaborator lower tuple 解构。"""

        self._assignment_orchestrator.lower_tuple_destructure(stmt, val, val_type)

    def _ensure_destructure_target_storage(
        self, target: HirExpression, elem_type: HirType
    ) -> None:
        """通过 assignment collaborator 建立解构目标槽位。"""

        self._assignment_orchestrator.ensure_destructure_target_storage(
            target, elem_type
        )

    def _store_destructured_value(self, target: HirExpression, val: MirVar) -> None:
        """通过 assignment collaborator 写入解构元素。"""

        self._assignment_orchestrator.store_destructured_value(target, val)

    def _lower_ref_ptr_arith(
        self, stmt: HirAssign, alloc: MirVar, val: MirVar
    ) -> None:
        """通过 assignment collaborator lower ref 指针算术。"""

        self._assignment_orchestrator.lower_ref_ptr_arith(stmt, alloc, val)

    @override
    def _lower_for(self, stmt: HirFor) -> None:
        """通过显式 loop collaborator lower for。"""

        self._loop_orchestrator.lower_for(stmt)

    @override
    def _lower_try(self, stmt: HirTry) -> None:
        """通过显式 exception collaborator lower try。"""

        self._exception_orchestrator.lower_try(stmt)

    @override
    def _lower_raise(self, stmt: HirRaise) -> None:
        """通过显式 exception collaborator lower raise。"""

        self._exception_orchestrator.lower_raise(stmt)

    @override
    def _emit_pending_destructors(self) -> None:
        """通过显式 cleanup-scope collaborator 发射函数尾 cleanup。"""

        self._cleanup_scope_orchestrator.emit_pending_destructors()

    @override
    def _enter_scope(self) -> None:
        """通过显式 cleanup-scope collaborator 进入 lexical scope。"""

        self._cleanup_scope_orchestrator.enter_scope()

    @override
    def _leave_scope(self) -> None:
        """通过显式 cleanup-scope collaborator 离开 lexical scope。"""

        self._cleanup_scope_orchestrator.leave_scope()

    @override
    def _loop_info(
        self,
        merge_label: str,
        continue_label: str,
    ) -> CleanupLoopInfo:
        """通过显式 cleanup-scope collaborator 创建 loop metadata。"""

        return self._cleanup_scope_orchestrator.loop_info(
            merge_label,
            continue_label,
        )

    @override
    def _emit_control_flow_cleanup(self, loop_info: CleanupLoopInfo) -> None:
        """通过显式 cleanup-scope collaborator 发射 loop-exit cleanup。"""

        self._cleanup_scope_orchestrator.emit_control_flow_cleanup(loop_info)

    @override
    def _emit_temp_cleanup_entries(
        self,
        entries: Sequence[CleanupEntry],
        *,
        active_unwind: bool = False,
    ) -> None:
        """通过显式 cleanup-scope collaborator 清理编译器临时值。"""

        self._cleanup_scope_orchestrator.emit_temp_cleanup_entries(
            entries, active_unwind=active_unwind
        )

    @override
    def _emit_single_temp_cleanup(self, temp_name: str) -> None:
        """通过显式 cleanup-scope collaborator 清理单个临时值。"""

        self._cleanup_scope_orchestrator.emit_single_temp_cleanup(temp_name)

    def _lower_if(self, stmt: HirIf) -> None:
        """通过显式 control-flow collaborator lower if。"""

        self._control_flow_orchestrator.lower_if(stmt)

    def _lower_match(self, stmt: HirMatch) -> None:
        """通过显式 control-flow collaborator lower match。"""

        self._control_flow_orchestrator.lower_match(stmt)

    def _lower_match_subject_slot(self, stmt: HirMatch) -> tuple[MirVar, HirType]:
        """通过 control-flow collaborator 建立 match subject 槽位。"""

        return self._control_flow_orchestrator.lower_match_subject_slot(stmt)

    def _match_case_is_statically_unreachable(
        self, subject_type: HirType, case: HirMatchCase
    ) -> bool:
        """通过 control-flow collaborator 判断 match case 可达性。"""

        return self._control_flow_orchestrator.match_case_is_statically_unreachable(
            subject_type, case
        )

    def _lower_match_case_body(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        subject_slot: MirVar,
        subject_type: HirType,
    ) -> None:
        """通过 control-flow collaborator lower match case body。"""

        self._control_flow_orchestrator.lower_match_case_body(
            stmt, case, subject_slot, subject_type
        )

    def _match_case_narrowed_subject_name(
        self, case: HirMatchCase
    ) -> str | None:
        """通过 control-flow collaborator 查询 narrowing 绑定名。"""

        return self._control_flow_orchestrator.match_case_narrowed_subject_name(case)

    def _match_pattern_bind_names(self, case: HirMatchCase) -> list[str]:
        """通过 control-flow collaborator 收集 pattern 绑定名。"""

        return self._control_flow_orchestrator.match_pattern_bind_names(case)

    def _push_match_case_narrowing(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        narrowed_var: MirVar | None,
    ) -> None:
        """通过 control-flow collaborator 压入 match narrowing。"""

        self._control_flow_orchestrator.push_match_case_narrowing(
            stmt, case, narrowed_var
        )

    def _lower_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """通过 control-flow collaborator lower match case condition。"""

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
        """通过 control-flow collaborator lower literal match condition。"""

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
        """通过 control-flow collaborator lower literal pattern condition。"""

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
        """通过 control-flow collaborator lower tuple match condition。"""

        return self._control_flow_orchestrator.lower_tuple_match_case_condition(
            subject_slot, subject_type, case
        )

    def _lower_class_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """通过 control-flow collaborator lower class match condition。"""

        return self._control_flow_orchestrator.lower_class_match_case_condition(
            subject_slot, subject_type, case
        )

    def _tuple_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirTupleType | None:
        """通过 control-flow collaborator 解析 tuple match 类型。"""

        return self._control_flow_orchestrator.tuple_match_case_type(subject_type, case)

    def _tuple_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """通过 control-flow collaborator 取得 tuple match 地址。"""

        return self._control_flow_orchestrator.tuple_match_subject_addr(
            subject_slot, subject_type, tuple_type
        )

    def _class_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirUnresolvedType | None:
        """通过 control-flow collaborator 解析 class match 类型。"""

        return self._control_flow_orchestrator.class_match_case_type(subject_type, case)

    def _class_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        """通过 control-flow collaborator 取得 class match 地址。"""

        return self._control_flow_orchestrator.class_match_subject_addr(
            subject_slot, subject_type, class_type
        )

    def _class_pattern_type_matches(
        self, subject_type: HirType, pattern_type: HirType
    ) -> bool:
        """通过 control-flow collaborator 判断 class pattern 类型。"""

        return self._control_flow_orchestrator.class_pattern_type_matches(
            subject_type, pattern_type
        )

    def _class_variant_member_indexes(
        self, subject_type: HirVariantType, class_type: HirUnresolvedType
    ) -> list[int]:
        """通过 control-flow collaborator 返回 class variant 成员索引。"""

        return self._control_flow_orchestrator.class_variant_member_indexes(
            subject_type, class_type
        )

    def _adjust_class_pattern_addr(
        self,
        class_addr: MirVar,
        actual_type: HirType,
        pattern_type: HirUnresolvedType,
    ) -> MirVar:
        """通过 control-flow collaborator 调整 class pattern 地址。"""

        return self._control_flow_orchestrator.adjust_class_pattern_addr(
            class_addr, actual_type, pattern_type
        )

    def _vref_extract_type_check_meta(
        self, inner_type: HirType, class_type: HirUnresolvedType
    ) -> VrefExtractTypeCheckMetadata:
        """通过 control-flow collaborator 返回 vref 类型检查 metadata。"""

        return self._control_flow_orchestrator.vref_extract_type_check_meta(
            inner_type, class_type
        )

    def _class_match_needs_vref_runtime_type_check(
        self, subject_type: HirType, class_type: HirUnresolvedType
    ) -> bool:
        """通过 control-flow collaborator 判断 vref 类型检查需求。"""

        return self._control_flow_orchestrator.class_match_needs_vref_runtime_type_check(
            subject_type, class_type
        )

    def _lower_class_match_vref_runtime_type_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        """通过 control-flow collaborator 降低 vref 类型条件。"""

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
        """通过 control-flow collaborator 降低 vref class pattern 条件。"""

        return self._control_flow_orchestrator.lower_vref_runtime_class_pattern_condition(
            subject_slot, subject_type, class_type, case
        )

    def _lower_class_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar | None:
        """通过 control-flow collaborator 降低 class variant tag 条件。"""

        return self._control_flow_orchestrator.lower_class_match_variant_tag_condition(
            subject_slot, subject_type, class_type
        )

    def _lower_class_pattern_condition(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar:
        """通过 control-flow collaborator 降低 class pattern 字段条件。"""

        return self._control_flow_orchestrator.lower_class_pattern_condition(
            class_addr, class_type, case
        )

    def _class_match_field_type(
        self, class_type: HirUnresolvedType, field_case: HirMatchCase
    ) -> HirType:
        """通过 control-flow collaborator 解析 class 字段类型。"""

        return self._control_flow_orchestrator.class_match_field_type(
            class_type, field_case
        )

    def _class_match_field_cases(self, case: HirMatchCase) -> list[HirMatchCase]:
        """通过 control-flow collaborator 收集 class 字段 pattern。"""

        return self._control_flow_orchestrator.class_match_field_cases(case)

    def _class_field_addr(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        field_name: str,
        field_type: HirType,
        prefix: str,
    ) -> MirVar:
        """通过 control-flow collaborator 取得 class 字段地址。"""

        return self._control_flow_orchestrator.class_field_addr(
            class_addr, class_type, field_name, field_type, prefix
        )

    def _lower_match_subpattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> MirVar:
        """通过 control-flow collaborator 降低递归 subpattern 条件。"""

        return self._control_flow_orchestrator.lower_match_subpattern_condition(
            value_addr, value_type, subcase
        )

    def _lower_type_subpattern_condition(
        self, value_addr: MirVar, value_type: HirType, pattern_type: HirType
    ) -> MirVar:
        """通过 control-flow collaborator 降低 type subpattern 条件。"""

        return self._control_flow_orchestrator.lower_type_subpattern_condition(
            value_addr, value_type, pattern_type
        )

    def _bind_tuple_pattern_values(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定 tuple pattern。"""

        self._control_flow_orchestrator.bind_tuple_pattern_values(
            tuple_addr, tuple_type, case
        )

    def _bind_tuple_rest_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定 tuple rest。"""

        self._control_flow_orchestrator.bind_tuple_rest_pattern_value(
            tuple_addr, tuple_type, case
        )

    def _bind_tuple_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定 tuple pattern 值。"""

        self._control_flow_orchestrator.bind_tuple_pattern_value(
            tuple_addr, tuple_type, case
        )

    def _bind_class_pattern_values(
        self, class_addr: MirVar, class_type: HirUnresolvedType, case: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定 class pattern 值。"""

        self._control_flow_orchestrator.bind_class_pattern_values(
            class_addr, class_type, case
        )

    def _bind_match_subpattern_value(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定递归 subpattern 值。"""

        self._control_flow_orchestrator.bind_match_subpattern_value(
            value_addr, value_type, subcase
        )

    def _bind_tuple_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定 tuple subpattern。"""

        self._control_flow_orchestrator.bind_tuple_subpattern_values(
            value_addr, value_type, subcase
        )

    def _bind_class_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定 class subpattern。"""

        self._control_flow_orchestrator.bind_class_subpattern_values(
            value_addr, value_type, subcase
        )

    def _bind_scalar_match_pattern_value(
        self, value_addr: MirVar, bind_type: HirType, bind_name: str
    ) -> None:
        """通过 control-flow collaborator 绑定 scalar pattern。"""

        self._control_flow_orchestrator.bind_scalar_match_pattern_value(
            value_addr, bind_type, bind_name
        )

    def _bind_variant_scalar_match_pattern_value(
        self,
        value_addr: MirVar,
        value_type: HirVariantType,
        bind_type: HirType,
        bind_name: str,
    ) -> None:
        """通过 control-flow collaborator 绑定 variant scalar pattern。"""

        self._control_flow_orchestrator.bind_variant_scalar_match_pattern_value(
            value_addr, value_type, bind_type, bind_name
        )

    def _load_tuple_match_element(
        self, tuple_addr: MirVar, elem_type: HirType, index: int
    ) -> MirVar:
        """通过 control-flow collaborator 加载 tuple 元素。"""

        return self._control_flow_orchestrator.load_tuple_match_element(
            tuple_addr, elem_type, index
        )

    def _lower_tuple_pattern_condition(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> MirVar:
        """通过 control-flow collaborator 降低 tuple pattern 条件。"""

        return self._control_flow_orchestrator.lower_tuple_pattern_condition(
            tuple_addr, tuple_type, case
        )

    def _lower_tuple_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar | None:
        """通过 control-flow collaborator 降低 tuple variant tag 条件。"""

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
        """通过 control-flow collaborator 降低 tuple 元素条件。"""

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
        """通过 control-flow collaborator 降低 variant literal 条件。"""

        return self._control_flow_orchestrator.lower_variant_literal_pattern_condition(
            value_addr, variant_type, literal_expr, literal_type
        )

    def _literal_match_variant_member_indexes(
        self, subject_type: HirVariantType, literal_type: HirType
    ) -> list[int]:
        """通过 control-flow collaborator 返回 literal variant 成员索引。"""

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
        """通过 control-flow collaborator 建立 narrowed subject。"""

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
        """通过 control-flow collaborator 绑定 match case value。"""

        self._control_flow_orchestrator.bind_match_case_value(
            stmt, subject_slot, subject_type, case
        )

    def _bind_tuple_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """通过 control-flow collaborator 绑定 tuple pattern 子值。"""

        self._control_flow_orchestrator.bind_tuple_match_case_values(
            subject_slot, subject_type, case
        )

    def _bind_class_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """通过 control-flow collaborator 绑定 class pattern 字段。"""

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
        """通过 control-flow collaborator 绑定 tuple match case 整体值。"""

        self._control_flow_orchestrator.bind_match_tuple_case_value(
            stmt, subject_slot, subject_type, case
        )

    def _bind_match_class_case_value(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> None:
        """通过 control-flow collaborator 绑定 class match case 整体值。"""

        self._control_flow_orchestrator.bind_match_class_case_value(
            subject_slot, subject_type, case
        )

    def _lower_while(self, stmt: HirWhile) -> None:
        """通过显式 control-flow collaborator lower while。"""

        self._control_flow_orchestrator.lower_while(stmt)

    def _lower_break(self) -> None:
        """通过显式 control-flow collaborator lower break。"""

        self._control_flow_orchestrator.lower_break()

    def _lower_continue(self) -> None:
        """通过显式 control-flow collaborator lower continue。"""

        self._control_flow_orchestrator.lower_continue()

    @override
    def _ensure_i1(self, value: MirVar) -> MirVar:
        """通过 control-flow collaborator 将值收窄为 i1。"""

        return self._control_flow_orchestrator.ensure_i1(value)

    def _lower_if_body(
        self, body: list[HirStatement], *, isolated: bool = False
    ) -> None:
        """通过 control-flow collaborator 降低 if body。"""

        self._control_flow_orchestrator.lower_if_body(body, isolated=isolated)

    def _push_if_condition_narrowings(
        self,
        conditions: list[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        """通过 control-flow collaborator 压入条件 narrowing。"""

        self._control_flow_orchestrator.push_if_condition_narrowings(
            conditions, truthy=truthy
        )

    def _push_if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        """通过 control-flow collaborator 压入 isinstance narrowing。"""

        self._control_flow_orchestrator.push_if_isinstance_narrowing(
            condition, truthy=truthy
        )

    def _if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, MirVar | None] | None:
        """通过 control-flow collaborator 计算 isinstance narrowing。"""

        return self._control_flow_orchestrator.if_isinstance_narrowing(
            condition, truthy=truthy
        )

    def _lower_if_isinstance_narrowed_var(
        self,
        condition: HirIsinstance,
        *,
        truthy: bool,
    ) -> MirVar | None:
        """通过 control-flow collaborator 降低 isinstance variant narrowing。"""

        return self._control_flow_orchestrator.lower_if_isinstance_narrowed_var(
            condition, truthy=truthy
        )

    def _lower_variant_subset_binding_value(
        self,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
    ) -> MirVar:
        """通过 control-flow collaborator 降低 variant 子集绑定值。"""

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
        """通过 control-flow collaborator 发射 variant subset case。"""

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
        """通过 control-flow collaborator 复用 match subject 地址。"""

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
        """通过 control-flow collaborator 取得 match member 地址。"""

        return self._control_flow_orchestrator.lower_match_binding_addr(
            stmt, subject_slot, bind_type, case
        )

    def _lower_match_binding_value(
        self, stmt: HirMatch, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """通过 control-flow collaborator 转换 match binding 值。"""

        return self._control_flow_orchestrator.lower_match_binding_value(
            stmt, subject_value, bind_type
        )

    def _lower_match_binding_value_for_subject_type(
        self, subject_type: HirType, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """通过 control-flow collaborator 按 subject 类型转换 binding 值。"""

        return self._control_flow_orchestrator.lower_match_binding_value_for_subject_type(
            subject_type, subject_value, bind_type
        )

    def _match_binding_callable_storage_metadata(
        self, bind_type: HirType
    ) -> dict[str, object]:
        """通过 control-flow collaborator 返回 callable storage metadata。"""

        return self._control_flow_orchestrator.match_binding_callable_storage_metadata(
            bind_type
        )

    def _mark_match_binding_clean_callable_value(
        self, var: MirVar, bind_type: HirType
    ) -> None:
        """通过 control-flow collaborator 标记 clean callable binding。"""

        self._control_flow_orchestrator.mark_match_binding_clean_callable_value(
            var, bind_type
        )

    def _lower_static_condition_effects(self, expression: HirExpression) -> None:
        """通过 control-flow collaborator 降低静态条件副作用。"""

        self._control_flow_orchestrator.lower_static_condition_effects(expression)

    def _preallocate_variant_union_locals(self, statement: HirStatement) -> None:
        """通过 control-flow collaborator 预分配 variant union 局部槽。"""

        self._control_flow_orchestrator.preallocate_variant_union_locals(statement)

    def _preallocate_type_object_union_locals(
        self, statement: HirStatement
    ) -> None:
        """通过 control-flow collaborator 预分配 type-object union 局部槽。"""

        self._control_flow_orchestrator.preallocate_type_object_union_locals(statement)

    def _lower_static_true_while(self, statement: HirWhile) -> None:
        """通过 control-flow collaborator 降低静态真 while。"""

        self._control_flow_orchestrator.lower_static_true_while(statement)

    def _static_condition_bool(self, expression: HirExpression) -> bool | None:
        """通过 control-flow collaborator 查询静态条件值。"""

        return self._control_flow_orchestrator.static_condition_bool(expression)

    def _static_isinstance_bool(self, expression: HirExpression) -> bool | None:
        """通过 control-flow collaborator 查询静态 isinstance 值。"""

        return self._control_flow_orchestrator.static_isinstance_bool(expression)

    def _static_type_matches_isinstance(
        self,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
        """通过 control-flow collaborator 查询静态类型匹配。"""

        return self._control_flow_orchestrator.static_type_matches_isinstance(
            subject_type, target_type
        )

    def _collect_module_globals(self, hir_module: HirModule) -> list[MirGlobalVar]:
        """通过显式 module-global collaborator 收集全局声明。"""

        return self._global_variable_orchestrator.collect_module_globals(hir_module)

    def _collect_module_global_decls(
        self, hir_module: HirModule
    ) -> list[HirVarDecl]:
        """通过显式 module-global collaborator 收集声明闭包。"""

        return self._global_variable_orchestrator.collect_module_global_decls(
            hir_module
        )

    def _emit_module_global_initializers(self) -> None:
        """通过显式 module-global collaborator 发射初始化。"""

        self._global_variable_orchestrator.emit_module_global_initializers()

    def _emit_module_global_finalizers(self) -> None:
        """通过显式 module-global collaborator 发射终结 cleanup。"""

        self._global_variable_orchestrator.emit_module_global_finalizers()

    @override
    def _module_global_for_decl(self, declaration: HirVarDecl) -> MirVar | None:
        """通过显式 module-global collaborator 查找 global storage。"""

        return self._global_variable_orchestrator.module_global_for_decl(declaration)

    def _module_global_for_name(self, name: str) -> MirVar | None:
        """通过显式 module-global collaborator 按名称查找 global storage。"""

        return self._global_variable_orchestrator.module_global_for_name(name)

    def _module_global_callable_abi(self, decl: HirVarDecl) -> str | None:
        """通过显式 module-global collaborator 查询 callable ABI。"""

        return self._global_variable_orchestrator.module_global_callable_abi(decl)

    def _module_global_cleanup_eh_region(
        self, name: str
    ) -> AbstractContextManager[None]:
        """通过显式 module-global collaborator 创建 cleanup region。"""

        return self._global_variable_orchestrator.module_global_cleanup_eh_region(name)

    def _tuple_elem_addr(
        self,
        tuple_ptr: MirVar,
        elem_type: HirType,
        index: int,
        name: str,
    ) -> MirVar:
        """通过显式 tuple collaborator 投影元素地址。"""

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
        """通过显式 tuple collaborator 查询同构 lvalue 元素类型。"""

        return self._tuple_orchestrator.homogeneous_lvalue_type(tuple_type)

    def _lower_hash_container_contains(
        self,
        obj: HirExpression,
        needle_expr: HirExpression,
        collection_type: HirDictType | HirSetType,
        result_type: HirType,
    ) -> MirVar:
        """通过显式 contains collaborator lower dict/set membership。"""

        host = cast(ContainsCallLoweringHost, cast(object, self))
        return lower_hash_container_contains(
            host, obj, needle_expr, collection_type, result_type
        )

    def _direct_constructor_call(
        self, expr: HirExpression | None
    ) -> HirCall | None:
        """通过显式 constructor collaborator 解析 direct constructor call。"""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return direct_constructor_call(host, expr)

    @override
    def _resolved_constructor_for_call(self, call: HirCall) -> HirFunction | None:
        """通过显式 constructor collaborator 解析构造器。"""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return resolved_constructor_for_call(host, call)

    @override
    def _constructor_class_for_call(self, call: HirCall) -> HirClass | None:
        """通过显式 constructor collaborator 解析静态 class。"""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return constructor_class_for_call(host, call)

    def _constructor_name(self, class_name: str, ctor: HirFunction | None) -> str:
        """通过显式 constructor collaborator 生成 ABI symbol 名。"""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return constructor_name(host, class_name, ctor)

    @override
    def _lower_constructor_arg_exprs(
        self, ctor: HirFunction | None, call: HirCall
    ) -> list[MirVar]:
        """通过显式 constructor collaborator lower 构造参数。"""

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
        """通过显式 constructor collaborator emit call/invoke。"""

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
        """通过显式 constructor collaborator 查询 owned-argument cleanup。"""

        host = cast(ConstructorCallLoweringHost, cast(object, self))
        return constructor_call_needs_owned_arg_cleanup(host)

    def _lower_array_membership_elem(
        self,
        array_ptr: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None,
    ) -> MirVar:
        """通过 array-membership collaborator load 一个数组元素。"""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return lower_array_membership_elem(
            host,
            array_ptr,
            array_type,
            index,
            array_callable_storage_abi,
        )

    def _or_array_membership_bool(self, left: MirVar, right: MirVar) -> MirVar:
        """通过 array-membership collaborator 合并包含结果。"""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return or_array_membership_bool(host, left, right)

    def _const_array_membership_bool(self, value: bool) -> MirVar:
        """通过 array-membership collaborator 生成布尔常量。"""

        host = cast(ArrayMembershipLoweringHost, cast(object, self))
        return const_array_membership_bool(host, value)

    def _lower_tuple_membership(
        self,
        tuple_expr: HirExpression,
        needle_expr: HirExpression,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """通过 tuple-membership collaborator lower tuple 包含判断。"""

        host = cast(TupleMembershipLoweringHost, cast(object, self))
        return lower_tuple_membership(host, tuple_expr, needle_expr, tuple_type)

    def _lower_tuple_membership_elem(
        self,
        tuple_ptr: MirVar,
        needle_var: MirVar,
        elem_type: HirType,
        index: int,
    ) -> MirVar:
        """通过 tuple-membership collaborator lower 一个元素比较。"""

        host = cast(TupleMembershipLoweringHost, cast(object, self))
        return lower_tuple_membership_elem(host, tuple_ptr, needle_var, elem_type, index)

    def _tuple_membership_elem_comparable(
        self, value_type: HirType | None, elem_type: HirType
    ) -> bool:
        """通过 tuple-membership collaborator 检查元素可比较性。"""

        host = cast(TupleMembershipLoweringHost, cast(object, self))
        return tuple_membership_elem_comparable(host, value_type, elem_type)

    def _lower_sequence_protocol_membership(self, expr: HirBinOp) -> MirVar:
        """通过 sequence-membership collaborator lower protocol membership。"""

        host = cast(SequenceMembershipLoweringHost, cast(object, self))
        return lower_sequence_protocol_membership(host, expr)

    def _set_sequence_membership_block(self, block: MirBasicBlock) -> None:
        """通过窄 host contract 更新 sequence membership 当前 block。"""

        self._set_current_block(block)

    def _emit_class_assign_for_decl(self, decl: HirVarDecl, target: MirVar) -> bool:
        """通过 class-assignment collaborator 处理声明初始化。"""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign_for_decl(host, decl, target)

    def _emit_class_assign(
        self, owner: ClassAssignmentOwner, target: MirVar
    ) -> bool:
        """通过 class-assignment collaborator 发出 assignment hook。"""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign(host, owner, target)

    def _emit_class_assign_from_vars(
        self,
        owner: HirParam,
        target: MirVar,
        sources: list[MirVar],
    ) -> bool:
        """通过 class-assignment collaborator 使用已 lower 的源变量。"""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign_from_vars(host, owner, target, sources)

    def _emit_class_assign_call(
        self, assign_func: HirFunction, args: list[MirVar]
    ) -> bool:
        """通过 class-assignment collaborator 发出 call/invoke。"""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return emit_class_assign_call(host, assign_func, args)

    def _class_assign_callee(self, func: HirFunction) -> str:
        """返回 class assignment lowered symbol。"""

        host = cast(ClassAssignLoweringHost, cast(object, self))
        return class_assign_callee(host, func)

    @property
    @override
    def _module_session(self) -> MirLoweringModuleSession:
        """返回当前 lowering session 的模块状态。"""

        return self._session.module

    @_module_session.setter
    def _module_session(self, value: MirLoweringModuleSession) -> None:
        self._session.module = value

    @property
    @override
    def _function_context(self) -> MirFunctionContextState:
        """返回当前 lowering session 的函数状态。"""

        return self._session.function

    @_function_context.setter
    def _function_context(self, value: MirFunctionContextState) -> None:
        self._session.function = value

    @property
    @override
    def _analysis_state(self) -> MirLoweringAnalysisState:
        """返回当前 lowering session 的分析状态。"""

        return self._session.analysis

    @_analysis_state.setter
    def _analysis_state(self, value: MirLoweringAnalysisState) -> None:
        self._session.analysis = value

    @property
    @override
    def _callable_storage_state(self) -> MirCallableStorageState:
        """返回当前 lowering session 的 callable-storage 状态。"""

        return self._session.callable_storage

    @_callable_storage_state.setter
    def _callable_storage_state(self, value: MirCallableStorageState) -> None:
        self._session.callable_storage = value

    @property
    @override
    def _loop_state(self) -> MirLoopState:
        """返回当前 lowering session 的循环状态。"""

        return self._session.loop

    @_loop_state.setter
    def _loop_state(self, value: MirLoopState) -> None:
        self._session.loop = value

    @property
    @override
    def _exception_state(self) -> MirExceptionLoweringState:
        """返回当前 lowering session 的异常状态。"""

        return self._session.exception

    @_exception_state.setter
    def _exception_state(self, value: MirExceptionLoweringState) -> None:
        self._session.exception = value

    @property
    @override
    def _cleanup_state(self) -> MirCleanupLoweringState:
        """返回当前 lowering session 唯一拥有的 cleanup 状态。"""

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
        """返回当前 lowering session 唯一拥有的 collaborator bundle。"""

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
        # Step 1：先校验 ownership/ABI/unwind 能力，避免缺失 mixin 时静默选择不安全默认值。
        validate_mir_lowering_capabilities(self)
        # 保持 session owner identity；初始化阶段由 EH mixin 写入的临时 state
        # 在能力校验后统一清空，但不再替换 composition root 持有的 session 对象。
        self._session.reset()
        self._externalize_imported_dependencies = externalize_imported_dependencies
        # 函数/block/变量由 function context 统一拥有；feature fragment 只消费
        # 已进入 lowering 后的非空视图，快照仍显式保留这个生命周期边界。
        # 模块级声明、nested function 与 ABI 索引由 ``_module_session`` 持有。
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
        # HIR 已完成语义解析后 effect 不再变化；按 function identity 缓存根查询，
        # 避免 eligibility 与各 lowering consumer 重复遍历同一调用图。

    @override
    def lower_module(self, hir_module: HirModule) -> MirModule:
        """通过显式 module orchestrator lower 完整 HIR 模块。"""

        return MirModuleLoweringOrchestrator(
            cast(FunctionLoweringHost, cast(object, self))
        ).run(hir_module)

    def _lower_stmt(self, stmt: HirStatement) -> None:
        """把 statement 分派给稳定的语句/finally 协作者。"""

        self._statement_finally_orchestrator.lower_stmt(stmt)

    def _emit_active_finally_bodies(
        self,
        *,
        target_check_label: str | None = None,
    ) -> None:
        """发射当前作用域的 finally body。"""

        self._statement_finally_orchestrator.emit_active_finally_bodies(
            target_check_label=target_check_label
        )

    def _emit_finally_body(self, frame_or_body: FinallyFrame | FinallyBody) -> None:
        """在隔离 scope 中发射一个 finally body。"""

        self._statement_finally_orchestrator.emit_finally_body(frame_or_body)

    def _lower_return(self, stmt: HirReturn) -> None:
        """把 return 分派给返回值所有权协作者。"""

        self._return_dispatch_orchestrator.lower(stmt)

    def _prepare_return_value(
        self,
        *,
        source_expr: HirExpression,
        value: MirVar,
        value_type: HirType | None,
        mir_function: MirFunction,
    ) -> MirVar:
        """准备满足函数 ABI 的返回值。"""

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
        """物化已有独立所有权的直接返回值。"""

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
        """准备 array 返回值。"""

        return self._return_dispatch_orchestrator.prepare_array_value(
            value,
            mir_function,
        )

    def _prepare_callable_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """准备 callable 返回值。"""

        return self._container_return_orchestrator.prepare_callable_value(
            value,
            mir_function,
        )

    def _prepare_list_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """准备 list 返回值。"""

        return self._container_return_orchestrator.prepare_list_value(
            value,
            mir_function,
        )

    def _prepare_dict_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """准备 dict 返回值。"""

        return self._container_return_orchestrator.prepare_dict_value(
            value,
            mir_function,
        )

    def _prepare_set_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """准备 set 返回值。"""

        return self._container_return_orchestrator.prepare_set_value(
            value,
            mir_function,
        )

    def _prepare_tuple_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """准备 tuple 返回值。"""

        return self._aggregate_return_orchestrator.prepare_tuple_value(
            value,
            mir_function,
        )

    def _prepare_variant_return_value(
        self,
        value: MirVar,
        mir_function: MirFunction,
    ) -> MirVar:
        """准备 variant 返回值。"""

        return self._aggregate_return_orchestrator.prepare_variant_value(
            value,
            mir_function,
        )

    def _emit_return_exit_cleanups(
        self,
        *,
        moved_class_temp: MirVar | None = None,
    ) -> bool:
        """发射 return 路径的退出 cleanup。"""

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
        """登记 method receiver 参数。"""

        self._function_param_orchestrator.append_method_self_param(func, cls_name)

    def _append_user_param_vars(
        self,
        params: list[HirParam],
    ) -> list[tuple[HirParam, MirVar, str | None]]:
        """创建用户参数的 MIR 入口变量。"""

        return self._function_param_orchestrator.append_user_param_vars(params)

    def _materialize_param_slots(
        self,
        pending: list[tuple[HirParam, MirVar, str | None]],
    ) -> None:
        """物化参数局部槽。"""

        self._function_param_orchestrator.materialize_param_slots(pending)

    def _materialize_plain_param(
        self,
        param: HirParam,
        param_var: MirVar,
    ) -> None:
        """物化普通参数局部槽。"""

        self._function_param_orchestrator.materialize_plain_param(param, param_var)

    def _materialize_class_param(
        self,
        param: HirParam,
        param_var: MirVar,
        cls_name: str,
    ) -> None:
        """物化 class 参数局部槽。"""

        self._function_param_orchestrator.materialize_class_param(
            param,
            param_var,
            cls_name,
        )

    def _class_param_name(self, param: HirParam) -> str | None:
        """返回参数的 class 提示名称。"""

        return self._function_param_orchestrator.class_param_name(param)

    @override
    def _param_declared_type(self, param: HirParam) -> HirType | None:
        """返回参数的声明类型。"""

        return self._function_param_orchestrator.param_declared_type(param)
