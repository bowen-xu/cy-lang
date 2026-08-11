"""MIR 异常 lowering 模式、运行时值与 slot helper。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.features.exceptions import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_OBJECT_TYPE_NAME,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_RECORD_TYPE_NAME,
    ExceptionValueField,
    exception_object_field,
    exception_object_field_index,
    exception_object_field_type,
    exception_object_value_type,
    exception_record_field,
    exception_record_field_index,
    exception_record_field_type,
    exception_record_value_type,
    is_exception_record_type,
)
from cyc.hir.nodes import HirType, HirUnresolvedType, HirVarDecl
from cyc.mir.exception_abi_reason import ExceptionAbiFallbackCode
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS",
    "DEFAULT_EXCEPTION_LOWERING_MODE",
    "EXCEPTION_OBJECT_FIELDS",
    "EXCEPTION_OBJECT_TYPE_NAME",
    "EXCEPTION_RECORD_FIELDS",
    "EXCEPTION_RECORD_TYPE_NAME",
    "ExceptionAbiField",
    "ExceptionBindingSlotsRegistry",
    "ExceptionLoweringMode",
    "ExceptionObjectSlots",
    "ExceptionObjectValues",
    "builtin_exception_type_id",
    "exception_object_field",
    "exception_object_field_index",
    "exception_object_field_type",
    "exception_object_slot",
    "exception_object_slots",
    "exception_object_value_field",
    "exception_object_value_type",
    "exception_object_values",
    "exception_record_field",
    "exception_record_field_index",
    "exception_record_field_type",
    "exception_record_value_type",
    "is_exception_record_type",
]

# 保留原有 MIR 公共导入名称；字段模型的权威定义已归属
# 异常语法特性契约。
ExceptionAbiField = ExceptionValueField
ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS: frozenset[
    ExceptionAbiFallbackCode
] = frozenset()


class ExceptionLoweringMode(Enum):
    """Cy 异常的 MIR lowering 策略。"""

    LEGACY_STATE = "explicit_state"
    ZERO_COST = "zero_cost"


# zero-cost 是默认策略；只有已登记的兼容边界才可显式选择 legacy state。
DEFAULT_EXCEPTION_LOWERING_MODE = ExceptionLoweringMode.ZERO_COST


def _exception_object_slot_suffix(field_name: str) -> str:
    return "type" if field_name == "type_id" else field_name


@dataclass(frozen=True, slots=True)
class ExceptionObjectSlots:
    """一份 MIR ``ExceptionObject`` 聚合值的全部 slot。"""

    object: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    payload_class_name: str | None = None

    def as_meta(self) -> dict[str, MirVar]:
        """返回供 MIR 指令 metadata 使用的稳定 slot 映射。"""

        return {
            "object": self.object,
            "type_id": self.type_id,
            "message": self.message,
            "payload": self.payload,
        }


@dataclass(frozen=True, slots=True)
class ExceptionObjectValues:
    """当前异常对象在 MIR 中携带的运行时值。"""

    type_id: int | MirVar
    message: MirVar | None
    payload: MirVar | None
    payload_class_name: str | None = None


def exception_object_values(
    *,
    type_id: int | MirVar,
    message: MirVar | None,
    payload: MirVar | None,
    payload_class_name: str | None = None,
) -> ExceptionObjectValues:
    """构造一组完整的异常对象运行时值。"""

    return ExceptionObjectValues(
        type_id=type_id,
        message=message,
        payload=payload,
        payload_class_name=payload_class_name,
    )


def exception_object_value_field(
    values: ExceptionObjectValues,
    field_name: str,
) -> int | str | MirVar | None:
    """按名称读取异常对象运行时值。

    Args:
        values: 已分组的异常对象运行时值。
        field_name: 稳定字段名，或 MIR 附加的 ``payload_class_name``。

    Returns:
        对应字段值。

    Raises:
        KeyError: 字段名称不属于异常对象值模型。
    """

    if field_name == "payload_class_name":
        return values.payload_class_name
    if exception_object_field(field_name) is None:
        raise KeyError(f"Unknown exception object values field {field_name}")
    if field_name == "type_id":
        return values.type_id
    if field_name == "message":
        return values.message
    if field_name == "payload":
        return values.payload
    raise AssertionError(f"Unhandled ExceptionObject field {field_name}")


def builtin_exception_type_id(
    type_id_fn: Callable[[HirType], int],
    name: str,
) -> int:
    """返回当前受支持内建异常的稳定类型编号。

    Args:
        type_id_fn: 从 HIR 类型生成稳定编号的调用边界。
        name: 内建异常类型名称。

    Returns:
        异常类型的稳定整数编号。

    Raises:
        NotImplementedError: 名称不是当前支持的内建异常。
    """

    if name not in BUILTIN_EXCEPTIONS:
        raise NotImplementedError(
            f"raise currently supports only built-in exceptions, got {name}"
        )
    return type_id_fn(HirUnresolvedType(name=name))


def exception_object_slot(slots: ExceptionObjectSlots, field_name: str) -> MirVar | None:
    """按语义字段名读取异常对象 slot；未知字段返回 ``None``。"""

    if field_name == "object":
        return slots.object
    if exception_object_field(field_name) is None:
        return None
    if field_name == "type_id":
        return slots.type_id
    if field_name == "message":
        return slots.message
    if field_name == "payload":
        return slots.payload
    return None


class ExceptionBindingSlotsRegistry:
    """保存一次 MIR lowering 生命周期内的 except 绑定 slot。

    Registry 显式拥有 HIR 声明到 MIR slot 的映射，避免把后端状态写入
    HIR 节点。条目同时保留声明对象的强引用，以防对象编号复用导致误命中。
    """

    def __init__(self) -> None:
        self._entries: dict[int, tuple[HirVarDecl, ExceptionObjectSlots]] = {}

    def bind(
        self,
        declaration: HirVarDecl,
        slots: ExceptionObjectSlots,
        *,
        payload_class_name: str | None,
    ) -> None:
        """记录 except 绑定对应的 MIR 对象 slot。

        Args:
            declaration: HIR except 绑定声明。
            slots: lowering 生成的异常对象 slot。
            payload_class_name: 用户异常 payload 的静态类名。
        """

        bound_slots = ExceptionObjectSlots(
            object=slots.object,
            type_id=slots.type_id,
            message=slots.message,
            payload=slots.payload,
            payload_class_name=payload_class_name,
        )
        self._entries[id(declaration)] = (declaration, bound_slots)

    def get(self, declaration: HirVarDecl | None) -> ExceptionObjectSlots | None:
        """读取 except 绑定的 MIR 对象 slot。

        Args:
            declaration: 待查询的 HIR except 绑定声明。

        Returns:
            已绑定的 MIR slot；声明为空或尚未绑定时返回 ``None``。
        """

        if declaration is None:
            return None
        entry = self._entries.get(id(declaration))
        if entry is None or entry[0] is not declaration:
            return None
        return entry[1]


def exception_object_slots(
    prefix: str | MirVar,
    *,
    payload_class_name: str | None = None,
) -> ExceptionObjectSlots:
    """按照稳定字段模型构造一组 MIR 异常对象 slot。"""

    name = prefix.name.lstrip("%") if isinstance(prefix, MirVar) else prefix
    object_var = (
        prefix
        if isinstance(prefix, MirVar)
        else MirVar(name=f"%{name}", type=exception_object_value_type())
    )
    slots = {
        field.name: MirVar(
            name=f"%{name}_{_exception_object_slot_suffix(field.name)}",
            type=field.type,
        )
        for field in EXCEPTION_OBJECT_FIELDS
    }
    return ExceptionObjectSlots(
        object=object_var,
        type_id=slots["type_id"],
        message=slots["message"],
        payload=slots["payload"],
        payload_class_name=payload_class_name,
    )
