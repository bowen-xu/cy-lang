"""Collaborator assembly and ownership for the MIR lowering composition root."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.mir.assignment_lowering_contract import AssignmentLoweringHost
from cyc.mir.assignment_lowering_orchestration import AssignmentLoweringOrchestrator
from cyc.mir.cleanup_contract import CleanupLoweringContext
from cyc.mir.cleanup_scope_stack import CleanupScopeLoweringOrchestrator
from cyc.mir.control_flow import ControlFlowLoweringOrchestrator
from cyc.mir.dict_view_membership import DictViewMembershipLoweringOrchestrator
from cyc.mir.dict_views import DictViewLoweringOrchestrator
from cyc.mir.exception_dispatch import ExceptionLoweringOrchestrator
from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.expression_host import ExpressionLoweringContext
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.function_params import FunctionParamLoweringOrchestrator
from cyc.mir.globals import GlobalVariableLoweringOrchestrator
from cyc.mir.lifetimes import LifetimeLoweringOrchestrator
from cyc.mir.list_membership import (
    ListMembershipLoweringHost,
    ListMembershipLoweringOrchestrator,
)
from cyc.mir.loops import LoopLoweringHost, LoopLoweringOrchestrator
from cyc.mir.lower_aggregate_returns import AggregateReturnLoweringOrchestrator
from cyc.mir.lower_container_returns import ContainerReturnLoweringOrchestrator
from cyc.mir.lower_host import LoweringHost
from cyc.mir.lower_return_dispatch import ReturnDispatchLoweringOrchestrator
from cyc.mir.lower_statement_finally import StatementFinallyLoweringOrchestrator
from cyc.mir.lvalue_host import LvalueLoweringHost
from cyc.mir.lvalues import LvalueLoweringOrchestrator
from cyc.mir.match_control_flow_host import MatchControlFlowHost
from cyc.mir.reflection import ReflectionLoweringOrchestrator
from cyc.mir.tuple_contract import TupleLoweringHost
from cyc.mir.tuples import TupleLoweringOrchestrator
from cyc.mir.variables import VariableLoweringOrchestrator

__all__: list[str] = [
    "MirLoweringCollaboratorContext",
    "MirLoweringCollaborators",
]


@dataclass(frozen=True, slots=True)
class MirLoweringCollaboratorContext:
    """Hold the narrow host view required by each lowering collaborator."""

    lower: LoweringHost
    function: FunctionLoweringHost
    expression: ExpressionLoweringContext
    tuple: TupleLoweringHost
    list_membership: ListMembershipLoweringHost
    control_flow: MatchControlFlowHost
    assignment: AssignmentLoweringHost
    loop: LoopLoweringHost
    lvalue: LvalueLoweringHost
    exception: ExceptionLoweringHost
    cleanup: CleanupLoweringContext


@dataclass(slots=True)
class MirLoweringCollaborators:
    """Own all explicit collaborators for a MIR composition root."""

    statement_finally: StatementFinallyLoweringOrchestrator
    return_dispatch: ReturnDispatchLoweringOrchestrator
    container_return: ContainerReturnLoweringOrchestrator
    aggregate_return: AggregateReturnLoweringOrchestrator
    function_param: FunctionParamLoweringOrchestrator
    list_membership: ListMembershipLoweringOrchestrator
    dict_view: DictViewLoweringOrchestrator
    dict_view_membership: DictViewMembershipLoweringOrchestrator
    tuple: TupleLoweringOrchestrator
    reflection: ReflectionLoweringOrchestrator
    global_variable: GlobalVariableLoweringOrchestrator
    lifetime: LifetimeLoweringOrchestrator
    variable: VariableLoweringOrchestrator
    control_flow: ControlFlowLoweringOrchestrator
    assignment: AssignmentLoweringOrchestrator
    loop: LoopLoweringOrchestrator
    lvalue: LvalueLoweringOrchestrator
    exception: ExceptionLoweringOrchestrator
    cleanup_scope: CleanupScopeLoweringOrchestrator

    @classmethod
    def create(cls, context: MirLoweringCollaboratorContext) -> MirLoweringCollaborators:
        """Create all lowering collaborators from explicit host views."""

        return cls(
            statement_finally=StatementFinallyLoweringOrchestrator(context.lower),
            return_dispatch=ReturnDispatchLoweringOrchestrator(context.lower),
            container_return=ContainerReturnLoweringOrchestrator(context.lower),
            aggregate_return=AggregateReturnLoweringOrchestrator(context.lower),
            function_param=FunctionParamLoweringOrchestrator(context.function),
            list_membership=ListMembershipLoweringOrchestrator(context.list_membership),
            dict_view=DictViewLoweringOrchestrator(context.function),
            dict_view_membership=DictViewMembershipLoweringOrchestrator(
                context.function
            ),
            tuple=TupleLoweringOrchestrator(context.tuple),
            reflection=ReflectionLoweringOrchestrator(context.expression),
            global_variable=GlobalVariableLoweringOrchestrator(context.function),
            lifetime=LifetimeLoweringOrchestrator(context.function),
            variable=VariableLoweringOrchestrator(context.function),
            control_flow=ControlFlowLoweringOrchestrator(context.control_flow),
            assignment=AssignmentLoweringOrchestrator(context.assignment),
            loop=LoopLoweringOrchestrator(context.loop),
            lvalue=LvalueLoweringOrchestrator(context.lvalue),
            exception=ExceptionLoweringOrchestrator(context.exception),
            cleanup_scope=CleanupScopeLoweringOrchestrator(context.cleanup),
        )
