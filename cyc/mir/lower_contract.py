"""MIR lower composition root 共享的强类型返回与 finally 契约。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import HirStatement, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirFunction

__all__: list[str] = [
    "FinallyBody",
    "FinallyFrame",
    "ReturnCopyPayload",
    "TupleReturnCallableMetadata",
    "VariantReturnCopyPayload",
    "mir_function_return_callable_storage_abi",
    "mir_function_return_type",
    "required_mir_function_return_type",
]


FinallyBody = Sequence[HirStatement]


@dataclass(frozen=True, slots=True)
class FinallyFrame:
    """记录 active finally body。"""

    body: FinallyBody


@dataclass(frozen=True, slots=True)
class ReturnCopyPayload:
    """描述 callable、容器、array 或 tuple 返回复制 metadata。"""

    value_type: HirType
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """生成现有 MIR/codegen 边界消费的固定字段字典。

        Returns:
            包含返回类型、递归 callable ABI 与兼容投影字段的字典。
        """

        return {
            "type": self.value_type,
            **self.callable_metadata,
            "callable_storage_abi": self.callable_storage_abi,
        }


@dataclass(frozen=True, slots=True)
class TupleReturnCallableMetadata:
    """保存 tuple 返回值固定深度兼容字段的准确类型。"""

    direct_elements: tuple[str | None, ...] | None
    list_elements: tuple[str | None, ...] | None
    tuple_elements: tuple[tuple[str | None, ...] | None, ...] | None
    dict_values: tuple[str | None, ...] | None

    @classmethod
    def from_sources(
        cls,
        value_direct_elements: tuple[str | None, ...] | None,
        function_direct_elements: tuple[str | None, ...] | None,
        projected_fields: Mapping[str, object],
        *,
        value_list_elements: tuple[str | None, ...] | None,
        value_tuple_elements: tuple[tuple[str | None, ...] | None, ...] | None,
        value_dict_values: tuple[str | None, ...] | None,
    ) -> TupleReturnCallableMetadata:
        """合并 MIR value、function ABI 与递归 ABI 投影。

        Args:
            value_direct_elements: value 已携带的直接 callable ABI。
            function_direct_elements: 函数签名声明的直接 callable ABI。
            projected_fields: 递归 callable ABI 产生的兼容字段。
            value_list_elements: value 已携带的 tuple-list ABI。
            value_tuple_elements: value 已携带的 tuple-tuple ABI。
            value_dict_values: value 已携带的 tuple-dict ABI。

        Returns:
            字段均已校验并完成优先级合并的 metadata。
        """

        direct_elements = value_direct_elements or function_direct_elements
        if direct_elements is None:
            direct_elements = _optional_string_tuple(
                projected_fields.get("tuple_elem_callable_abis")
            )
        return cls(
            direct_elements=direct_elements,
            list_elements=value_list_elements
            or _optional_string_tuple(
                projected_fields.get("tuple_elem_list_elem_callable_abis")
            ),
            tuple_elements=value_tuple_elements
            or _optional_nested_string_tuple(
                projected_fields.get("tuple_elem_tuple_elem_callable_abis")
            ),
            dict_values=value_dict_values
            or _optional_string_tuple(
                projected_fields.get("tuple_elem_dict_value_callable_abis")
            ),
        )

    def as_metadata(self) -> dict[str, object]:
        """生成 TUPLE_COPY 指令消费的固定字段字典。

        Returns:
            四类 tuple callable ABI 兼容字段。
        """

        return {
            "tuple_elem_callable_abis": self.direct_elements,
            "tuple_elem_list_elem_callable_abis": self.list_elements,
            "tuple_elem_tuple_elem_callable_abis": self.tuple_elements,
            "tuple_elem_dict_value_callable_abis": self.dict_values,
        }


@dataclass(frozen=True, slots=True)
class VariantReturnCopyPayload:
    """描述 variant 返回复制所需的类型与递归 callable metadata。"""

    variant_type: HirType
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """生成 VARIANT_COPY 指令消费的固定字段字典。

        Returns:
            包含 variant 类型、递归 callable ABI 与兼容投影字段的字典。
        """

        return {
            "variant_type": self.variant_type,
            "callable_storage_abi": self.callable_storage_abi,
            **self.callable_metadata,
        }


def required_mir_function_return_type(function: MirFunction) -> HirType:
    """返回函数已解析的 HIR 返回类型。

    Args:
        function: 当前正在 lowering 的 MIR 函数。

    Returns:
        已完成 HIR 语义解析的返回类型。

    Raises:
        TypeError: MIR 函数没有携带合法 HIR 返回类型。
    """

    value = mir_function_return_type(function)
    if value is not None:
        return value
    raise TypeError(f"{function.name}: MIR return type must be a resolved HIR type")


def mir_function_return_type(function: MirFunction) -> HirType | None:
    """读取函数可为空的 HIR 返回类型。

    Args:
        function: 当前正在 lowering 的 MIR 函数。

    Returns:
        已解析 HIR 返回类型；尚未推导出显式返回值类型时返回 ``None``。

    Raises:
        TypeError: 非空返回类型不是 HIR 类型。
    """

    value = cast(object, function.return_type)
    if value is None or isinstance(value, HirType):
        return value
    raise TypeError(f"{function.name}: MIR return type must be a HIR type or None")


def mir_function_return_callable_storage_abi(
    function: MirFunction,
) -> CallableStorageAbi | None:
    """读取并校验函数返回值的递归 callable storage ABI。

    Args:
        function: 携带返回 ABI metadata 的 MIR 函数。

    Returns:
        递归 callable storage ABI；没有 clean callable 时返回 ``None``。

    Raises:
        TypeError: metadata 不是权威 ``CallableStorageAbi`` 模型。
    """

    value = cast(object, function.return_callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError(f"{function.name}: invalid return callable storage ABI")


def _optional_string_tuple(value: object | None) -> tuple[str | None, ...] | None:
    """校验固定深度 callable ABI 字符串 tuple。"""

    if value is None:
        return None
    if isinstance(value, tuple):
        items = cast(tuple[object, ...], value)
        if all(item is None or isinstance(item, str) for item in items):
            return cast(tuple[str | None, ...], items)
    raise TypeError("tuple return callable metadata must contain strings or None")


def _optional_nested_string_tuple(
    value: object | None,
) -> tuple[tuple[str | None, ...] | None, ...] | None:
    """校验 tuple 元素内嵌 tuple 的 callable ABI 字段。"""

    if value is None:
        return None
    if isinstance(value, tuple):
        items = cast(tuple[object, ...], value)
        has_valid_shape = all(
            item is None or _is_optional_string_tuple(item) for item in items
        )
        if has_valid_shape:
            return cast(tuple[tuple[str | None, ...] | None, ...], items)
    raise TypeError("nested tuple return callable metadata has an invalid shape")


def _is_optional_string_tuple(value: object) -> bool:
    """报告值是否为只含字符串或 ``None`` 的 tuple。"""

    if not isinstance(value, tuple):
        return False
    items = cast(tuple[object, ...], value)
    return all(item is None or isinstance(item, str) for item in items)
