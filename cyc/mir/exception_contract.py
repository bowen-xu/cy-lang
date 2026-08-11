"""异常纯分析与 zero-cost EH 共享的数据契约。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TypedDict

__all__: list[str] = [
    "DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME",
    "RECORD_ONLY_BINDING_FIELDS",
    "CleanCallableAnalysisContext",
    "ExceptBindingUseKind",
    "TryCallableContext",
    "ZeroCostSupportContext",
]

DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME = "__cy_dynamic_payload_cleanup__"
RECORD_ONLY_BINDING_FIELDS = frozenset({"message", "type_id"})


class ExceptBindingUseKind(Enum):
    """描述 except binding 在 catch body 中的最强使用方式。"""

    UNUSED = "unused"
    ZERO_COST_RECORD_VIEW = "zero_cost_record_view"
    PAYLOAD_FIELD = "payload_field"
    DYNAMIC_PAYLOAD = "dynamic_payload"


class CleanCallableAnalysisContext(TypedDict):
    """保存 try/catch callable storage 分析所需的命名集合。"""

    clean_callable_names: set[str]
    clean_callable_list_names: set[str]
    clean_callable_dict_names: set[str]
    clean_callable_set_names: set[str]
    clean_callable_tuple_names: set[str]
    clean_callable_array_names: set[str]
    clean_callable_list_iterator_names: set[str]
    clean_callable_set_iterator_names: set[str]
    clean_callable_tuple_iterator_names: set[str]
    clean_callable_array_iterator_names: set[str]
    clean_callable_dict_view_iterator_names: set[str]
    legacy_callable_boundary_names: set[str]


class ZeroCostSupportContext(TypedDict):
    """保存 zero-cost support helper 消费的标准化命名集合。"""

    callable: set[str]
    callable_list: set[str]
    callable_dict: set[str]
    callable_set: set[str]
    callable_tuple: set[str]
    callable_array: set[str]
    callable_list_iterator: set[str]
    callable_set_iterator: set[str]
    callable_tuple_iterator: set[str]
    callable_array_iterator: set[str]
    callable_dict_view_iterator: set[str]
    legacy_callable_boundary: set[str]
    vref_list_iterator: set[str]
    vref_dict_view_iterator: set[str]


@dataclass(slots=True)
class TryCallableContext:
    """维护一条 try/catch 控制流路径上的 callable storage 证明。"""

    clean_callable_names: set[str]
    clean_callable_list_names: set[str]
    clean_callable_dict_names: set[str]
    clean_callable_set_names: set[str]
    clean_callable_tuple_names: set[str]
    clean_callable_array_names: set[str]
    clean_callable_list_iterator_names: set[str]
    clean_callable_set_iterator_names: set[str]
    clean_callable_tuple_iterator_names: set[str]
    clean_callable_array_iterator_names: set[str]
    clean_callable_dict_view_iterator_names: set[str]
    legacy_callable_boundary_names: set[str]

    @classmethod
    def from_normalized_context(
        cls,
        clean_context: CleanCallableAnalysisContext,
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext:
        """从标准化结果建立独立的可变路径状态。"""

        legacy_names = (
            clean_context["legacy_callable_boundary_names"]
            if legacy_callable_boundary_names is None
            else legacy_callable_boundary_names
        )
        return cls(
            clean_callable_names=set(clean_context["clean_callable_names"]),
            clean_callable_list_names=set(clean_context["clean_callable_list_names"]),
            clean_callable_dict_names=set(clean_context["clean_callable_dict_names"]),
            clean_callable_set_names=set(clean_context["clean_callable_set_names"]),
            clean_callable_tuple_names=set(clean_context["clean_callable_tuple_names"]),
            clean_callable_array_names=set(clean_context["clean_callable_array_names"]),
            clean_callable_list_iterator_names=set(
                clean_context["clean_callable_list_iterator_names"]
            ),
            clean_callable_set_iterator_names=set(
                clean_context["clean_callable_set_iterator_names"]
            ),
            clean_callable_tuple_iterator_names=set(
                clean_context["clean_callable_tuple_iterator_names"]
            ),
            clean_callable_array_iterator_names=set(
                clean_context["clean_callable_array_iterator_names"]
            ),
            clean_callable_dict_view_iterator_names=set(
                clean_context["clean_callable_dict_view_iterator_names"]
            ),
            legacy_callable_boundary_names=set(legacy_names),
        )

    def copy(self) -> TryCallableContext:
        """复制路径状态，防止分支证明泄漏到兄弟路径。"""

        return TryCallableContext.from_normalized_context(
            self.as_support_kwargs(),
            self.legacy_callable_boundary_names,
        )

    def as_support_kwargs(self) -> CleanCallableAnalysisContext:
        """复制为 support 判定 API 的关键字参数。"""

        return {
            "clean_callable_names": set(self.clean_callable_names),
            "clean_callable_list_names": set(self.clean_callable_list_names),
            "clean_callable_dict_names": set(self.clean_callable_dict_names),
            "clean_callable_set_names": set(self.clean_callable_set_names),
            "clean_callable_tuple_names": set(self.clean_callable_tuple_names),
            "clean_callable_array_names": set(self.clean_callable_array_names),
            "clean_callable_list_iterator_names": set(
                self.clean_callable_list_iterator_names
            ),
            "clean_callable_set_iterator_names": set(
                self.clean_callable_set_iterator_names
            ),
            "clean_callable_tuple_iterator_names": set(
                self.clean_callable_tuple_iterator_names
            ),
            "clean_callable_array_iterator_names": set(
                self.clean_callable_array_iterator_names
            ),
            "clean_callable_dict_view_iterator_names": set(
                self.clean_callable_dict_view_iterator_names
            ),
            "legacy_callable_boundary_names": set(self.legacy_callable_boundary_names),
        }

    def as_mutable_support_kwargs(self) -> CleanCallableAnalysisContext:
        """返回可由当前递归分支原地推进的命名集合。"""

        return {
            "clean_callable_names": self.clean_callable_names,
            "clean_callable_list_names": self.clean_callable_list_names,
            "clean_callable_dict_names": self.clean_callable_dict_names,
            "clean_callable_set_names": self.clean_callable_set_names,
            "clean_callable_tuple_names": self.clean_callable_tuple_names,
            "clean_callable_array_names": self.clean_callable_array_names,
            "clean_callable_list_iterator_names": self.clean_callable_list_iterator_names,
            "clean_callable_set_iterator_names": self.clean_callable_set_iterator_names,
            "clean_callable_tuple_iterator_names": self.clean_callable_tuple_iterator_names,
            "clean_callable_array_iterator_names": self.clean_callable_array_iterator_names,
            "clean_callable_dict_view_iterator_names": (
                self.clean_callable_dict_view_iterator_names
            ),
            "legacy_callable_boundary_names": self.legacy_callable_boundary_names,
        }

    def retain_common_proofs(self, paths: Sequence[TryCallableContext]) -> None:
        """仅保留所有后继路径都成立的 callable storage 证明。"""

        self.clean_callable_names.intersection_update(
            *(path.clean_callable_names for path in paths)
        )
        self.clean_callable_list_names.intersection_update(
            *(path.clean_callable_list_names for path in paths)
        )
        self.clean_callable_dict_names.intersection_update(
            *(path.clean_callable_dict_names for path in paths)
        )
        self.clean_callable_set_names.intersection_update(
            *(path.clean_callable_set_names for path in paths)
        )
        self.clean_callable_tuple_names.intersection_update(
            *(path.clean_callable_tuple_names for path in paths)
        )
        self.clean_callable_array_names.intersection_update(
            *(path.clean_callable_array_names for path in paths)
        )
        self.clean_callable_list_iterator_names.intersection_update(
            *(path.clean_callable_list_iterator_names for path in paths)
        )
        self.clean_callable_set_iterator_names.intersection_update(
            *(path.clean_callable_set_iterator_names for path in paths)
        )
        self.clean_callable_tuple_iterator_names.intersection_update(
            *(path.clean_callable_tuple_iterator_names for path in paths)
        )
        self.clean_callable_array_iterator_names.intersection_update(
            *(path.clean_callable_array_iterator_names for path in paths)
        )
        self.clean_callable_dict_view_iterator_names.intersection_update(
            *(path.clean_callable_dict_view_iterator_names for path in paths)
        )
        self.legacy_callable_boundary_names.intersection_update(
            *(path.legacy_callable_boundary_names for path in paths)
        )

    def as_zero_cost_support_context(self) -> ZeroCostSupportContext:
        """返回 exception-effect support helper 使用的短键上下文。"""

        return {
            "callable": self.clean_callable_names,
            "callable_list": self.clean_callable_list_names,
            "callable_dict": self.clean_callable_dict_names,
            "callable_set": self.clean_callable_set_names,
            "callable_tuple": self.clean_callable_tuple_names,
            "callable_array": self.clean_callable_array_names,
            "callable_list_iterator": self.clean_callable_list_iterator_names,
            "callable_set_iterator": self.clean_callable_set_iterator_names,
            "callable_tuple_iterator": self.clean_callable_tuple_iterator_names,
            "callable_array_iterator": self.clean_callable_array_iterator_names,
            "callable_dict_view_iterator": (
                self.clean_callable_dict_view_iterator_names
            ),
            "legacy_callable_boundary": self.legacy_callable_boundary_names,
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }
