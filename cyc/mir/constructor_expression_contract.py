"""定义构造表达式 lowering 的稳定数据契约。"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TypeVar

from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    NestedCallableAbis,
    OptionalCallableAbis,
)

__all__: list[str] = [
    "DictLiteralMetadata",
    "ListLiteralMetadata",
    "shared_non_none_value",
]


_MetadataItem = TypeVar("_MetadataItem")
_MetadataValue = TypeVar("_MetadataValue")


def shared_non_none_value(
    values: Iterable[_MetadataItem],
    selector: Callable[[_MetadataItem], _MetadataValue | None],
) -> _MetadataValue | None:
    """返回所有输入共有的非空 metadata 值。

    Args:
        values: 按源码顺序产生的 MIR metadata 值。
        selector: 从单个输入提取待比较字段的纯函数。

    Returns:
        所有输入字段相同且非空时返回该字段，否则返回 ``None``。
    """

    iterator = iter(values)
    first_value = next(iterator, None)
    if first_value is None:
        return None
    candidate = selector(first_value)
    if candidate is None:
        return None
    if all(selector(value) == candidate for value in iterator):
        return candidate
    return None


@dataclass(slots=True)
class DictLiteralMetadata:
    """维护 dict value 的 clean callable 候选与最终兼容字段。"""

    allows_direct_callable: bool
    value_list_element_callable_abi: str | None
    value_tuple_element_callable_abis: OptionalCallableAbis | None
    value_tuple_element_list_element_callable_abis: OptionalCallableAbis | None
    value_tuple_element_tuple_element_callable_abis: NestedCallableAbis | None
    value_tuple_element_dict_value_callable_abis: OptionalCallableAbis | None
    value_callable_abi: str | None = None

    def allows_clean_lowering(
        self, value_storage_abi: CallableStorageAbi | None
    ) -> bool:
        """判断 value expression 是否可在 clean callable context 中降低。"""

        return (
            (value_storage_abi is not None and value_storage_abi.has_clean_callable())
            or self.allows_direct_callable
            or any(
                candidate is not None
                for candidate in (
                    self.value_tuple_element_callable_abis,
                    self.value_tuple_element_list_element_callable_abis,
                    self.value_tuple_element_tuple_element_callable_abis,
                    self.value_tuple_element_dict_value_callable_abis,
                    self.value_list_element_callable_abi,
                )
            )
        )

    def as_legacy_fields(self) -> CallableStorageMetadata:
        """返回 MIR/codegen 兼容层仍消费的固定字段。"""

        return {
            "value_callable_abi": self.value_callable_abi,
            "value_list_elem_callable_abi": self.value_list_element_callable_abi,
            "value_tuple_elem_callable_abis": self.value_tuple_element_callable_abis,
            "value_tuple_elem_list_elem_callable_abis": (
                self.value_tuple_element_list_element_callable_abis
            ),
            "value_tuple_elem_tuple_elem_callable_abis": (
                self.value_tuple_element_tuple_element_callable_abis
            ),
            "value_tuple_elem_dict_value_callable_abis": (
                self.value_tuple_element_dict_value_callable_abis
            ),
        }


@dataclass(slots=True)
class ListLiteralMetadata:
    """维护 list element 的递归 clean callable 候选与最终兼容字段。"""

    allows_direct_callable: bool
    element_list_element_callable_abi: str | None
    element_tuple_element_callable_abis: OptionalCallableAbis | None
    element_tuple_element_list_element_callable_abis: OptionalCallableAbis | None
    element_tuple_element_tuple_element_callable_abis: NestedCallableAbis | None
    element_tuple_element_dict_value_callable_abis: OptionalCallableAbis | None
    element_dict_value_callable_abi: str | None
    element_dict_value_list_element_callable_abi: str | None
    element_dict_value_tuple_element_callable_abis: OptionalCallableAbis | None
    element_dict_value_tuple_element_list_element_callable_abis: (
        OptionalCallableAbis | None
    )
    element_dict_value_tuple_element_tuple_element_callable_abis: (
        NestedCallableAbis | None
    )
    element_dict_value_tuple_element_dict_value_callable_abis: (
        OptionalCallableAbis | None
    )
    element_callable_abi: str | None = None

    def allows_clean_lowering(
        self,
        element_storage_abi: CallableStorageAbi | None,
    ) -> bool:
        """判断 element expression 是否可在 clean callable context 中降低。"""

        return (
            (
                element_storage_abi is not None
                and element_storage_abi.has_clean_callable()
            )
            or self.allows_direct_callable
            or any(
                candidate is not None
                for candidate in (
                    self.element_list_element_callable_abi,
                    self.element_tuple_element_callable_abis,
                    self.element_tuple_element_list_element_callable_abis,
                    self.element_tuple_element_tuple_element_callable_abis,
                    self.element_tuple_element_dict_value_callable_abis,
                    self.element_dict_value_callable_abi,
                    self.element_dict_value_list_element_callable_abi,
                    self.element_dict_value_tuple_element_callable_abis,
                    self.element_dict_value_tuple_element_list_element_callable_abis,
                    self.element_dict_value_tuple_element_tuple_element_callable_abis,
                    self.element_dict_value_tuple_element_dict_value_callable_abis,
                )
            )
        )

    def as_legacy_fields(self) -> CallableStorageMetadata:
        """返回 MIR/codegen 兼容层仍消费的固定字段。"""

        return {
            "elem_callable_abi": self.element_callable_abi,
            "elem_list_elem_callable_abi": self.element_list_element_callable_abi,
            "elem_tuple_elem_callable_abis": self.element_tuple_element_callable_abis,
            "elem_tuple_elem_list_elem_callable_abis": (
                self.element_tuple_element_list_element_callable_abis
            ),
            "elem_tuple_elem_tuple_elem_callable_abis": (
                self.element_tuple_element_tuple_element_callable_abis
            ),
            "elem_tuple_elem_dict_value_callable_abis": (
                self.element_tuple_element_dict_value_callable_abis
            ),
            "elem_dict_value_callable_abi": self.element_dict_value_callable_abi,
            "elem_dict_value_list_elem_callable_abi": (
                self.element_dict_value_list_element_callable_abi
            ),
            "elem_dict_value_tuple_elem_callable_abis": (
                self.element_dict_value_tuple_element_callable_abis
            ),
            "elem_dict_value_tuple_elem_list_elem_callable_abis": (
                self.element_dict_value_tuple_element_list_element_callable_abis
            ),
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis": (
                self.element_dict_value_tuple_element_tuple_element_callable_abis
            ),
            "elem_dict_value_tuple_elem_dict_value_callable_abis": (
                self.element_dict_value_tuple_element_dict_value_callable_abis
            ),
        }
