"""MIR cleanup 生命周期的显式状态容器。"""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.mir.cleanup_contract import CleanupEntry, CleanupRangeContext
from cyc.mir.ir import MirVar

__all__: list[str] = ["MirCleanupLoweringState"]


@dataclass(slots=True)
class MirCleanupLoweringState:
    """集中拥有当前函数的 cleanup ownership 与 scope 生命周期状态。

    cleanup entries 与 scope stack 会被异常、赋值、容器和控制流 lowering
    共同消费，但它们不属于函数上下文本身。将其单独建模可以保证所有
    feature fragment 通过同一个 cleanup owner 读写，函数上下文只保留
    当前 HIR/MIR 执行位置。
    """

    entries: list[CleanupEntry] = field(default_factory=list)
    scope_stack: list[int] = field(default_factory=list)
    active_range_context: CleanupRangeContext | None = None
    emitting_zero_cost_landing: bool = False
    propagating_exception_cleanup: bool = False
    field_cleanup_unwind_label: str | None = None
    dynamic_cleanup_stack: MirVar | None = None
    dynamic_slot_vars: dict[str, MirVar] = field(default_factory=dict)
    dynamic_scope_marks: list[MirVar] = field(default_factory=list)
    dynamic_region_marks: dict[str, MirVar] = field(default_factory=dict)
    dynamic_temp_region_depth: int = 0
    subscript_assigned_names: frozenset[str] = field(default_factory=frozenset)
    array_elem_guard_state: dict[str, tuple[MirVar, MirVar]] = field(
        default_factory=dict
    )
    field_assigned_names: frozenset[str] = field(default_factory=frozenset)
    has_ref_deref_assignment: bool = False
    class_field_guard_state: dict[str, tuple[MirVar, MirVar, str]] = field(
        default_factory=dict
    )
    ref_owner_state: dict[str, tuple[MirVar, MirVar, MirVar]] = field(
        default_factory=dict
    )
    ref_expr_owners: dict[str, tuple[int, MirVar, MirVar]] = field(
        default_factory=dict
    )

    @classmethod
    def create(cls) -> MirCleanupLoweringState:
        """创建一个空的 cleanup lowering 状态。"""

        return cls()
