"""定义异常控制流分析跨职责共享的强类型状态。"""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import NotRequired, TypedDict

from cyc.hir.nodes import HirFunction, HirStatement

__all__: list[str] = [
    "BodyUnwindAnalysisOptions",
    "CleanCallableAnalysisOptions",
    "ExceptionClause",
    "ExceptionUnwindAnalysisState",
]


type ExceptionClause = tuple[str, str | None, list[HirStatement]]


class CleanCallableAnalysisOptions(TypedDict):
    """定义递归 unwind helper 可选消费的 callable 证明集合。"""

    clean_callable_names: NotRequired[set[str] | None]
    clean_callable_list_names: NotRequired[set[str] | None]
    clean_callable_dict_names: NotRequired[set[str] | None]
    clean_callable_set_names: NotRequired[set[str] | None]
    clean_callable_tuple_names: NotRequired[set[str] | None]
    clean_callable_array_names: NotRequired[set[str] | None]
    clean_callable_list_iterator_names: NotRequired[set[str] | None]
    clean_callable_set_iterator_names: NotRequired[set[str] | None]
    clean_callable_tuple_iterator_names: NotRequired[set[str] | None]
    clean_callable_array_iterator_names: NotRequired[set[str] | None]
    clean_callable_dict_view_iterator_names: NotRequired[set[str] | None]
    legacy_callable_boundary_names: NotRequired[set[str] | None]


class BodyUnwindAnalysisOptions(CleanCallableAnalysisOptions):
    """补充 body unwind 对 reraise 与 record-view 路径证明的输入。"""

    bare_raise_exception_names: NotRequired[set[str] | None]
    record_view_reraise_names: NotRequired[set[str] | None]
    record_view_container_names: NotRequired[set[str] | None]


class ExceptionUnwindAnalysisState(set[int]):
    """维护一次 unwind 查询的递归访问集与 callable 静态目标作用域。"""

    __slots__: tuple[str, ...] = ("clean_static_target_stack",)

    clean_static_target_stack: list[Mapping[str, HirFunction]]

    def __init__(self, visiting_ids: set[int] | None = None) -> None:
        """从已有递归访问集建立一次独立的 unwind 查询状态。"""

        super().__init__(set() if visiting_ids is None else visiting_ids)
        self.clean_static_target_stack = []

    @property
    def visiting_ids(self) -> set[int]:
        """返回兼容既有 set-based 分析入口的递归访问集。"""

        return self

    @classmethod
    def for_query(
        cls,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> ExceptionUnwindAnalysisState:
        """复用当前查询状态，或在旧分析入口处包装 visiting IDs。"""

        if isinstance(visiting, ExceptionUnwindAnalysisState):
            return visiting
        return cls(visiting)

    @contextmanager
    def bind_clean_static_targets(
        self,
        targets: Mapping[str, HirFunction],
    ) -> Generator[None]:
        """在递归分析一个 callable target 时压入对应的实参绑定。"""

        self.clean_static_target_stack.append(targets)
        try:
            yield
        finally:
            _ = self.clean_static_target_stack.pop()

    def clean_static_target(self, name: str) -> HirFunction | None:
        """读取最内层 callable 参数对应的静态函数目标。"""

        if not self.clean_static_target_stack:
            return None
        return self.clean_static_target_stack[-1].get(name)
