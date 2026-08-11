"""定义 memory codegen fragments 的静态 capability 与 metadata 契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "ClassBaseAddressLayout",
    "IRIntegerTypeLike",
    "IRPointerTypeLike",
    "IRValueLike",
    "SliceConstructorMetadata",
    "TupleChildCallableMetadata",
    "class_base_address_layout",
    "constant_index",
    "ir_integer_width",
    "ir_pointer_pointee",
    "ir_value_type",
    "mir_var_from_operand",
    "optional_ir_pointer_pointee",
    "required_dest",
    "required_lhs",
    "required_rhs",
    "slice_constructor_metadata",
]


class IRValueLike(Protocol):
    """声明 memory lowering 消费的 backend value 最小接口。"""

    @property
    def type(self) -> object:
        """返回 backend value 的 LLVM 类型句柄。"""

        ...


class IRIntegerTypeLike(Protocol):
    """声明 integer type 的 ABI width 接口。"""

    width: int


class IRPointerTypeLike(Protocol):
    """声明 provider 已传播 pointee metadata 时的 pointer 接口。"""

    @property
    def pointee(self) -> object:
        """返回 Cy producer 传播的 pointee 类型。"""

        ...


class SliceConstructorMetadata(TypedDict, total=False):
    """描述 ``SLICE_NEW`` 的固定 MIR payload。"""

    start: MirVar
    stop: MirVar
    step: MirVar
    has_start: bool
    has_stop: bool
    has_step: bool


class TupleChildCallableMetadata(TypedDict):
    """描述 tuple child 已解析的 callable storage metadata。"""

    callable_storage_abi: CallableStorageAbi | None
    callable_abi: str | None
    list_elem_callable_abi: str | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    dict_value_callable_abi: str | None
    ref_inner_callable_abi: str | None


class _ClassBaseAddressMetadata(TypedDict, total=False):
    actual_type: HirType
    target_type: HirType
    field_offset: int


@dataclass(frozen=True, slots=True)
class ClassBaseAddressLayout:
    """保存 ``CLASS_BASE_ADDR`` 已解析的源类型与目标类型。"""

    actual_type: HirType | None
    target_type: HirType | None


def ir_value_type(value: object) -> object:
    """返回已经由 backend capability 确认为 IR value 的类型。"""

    return cast(IRValueLike, value).type


def ir_integer_width(typ: object) -> int:
    """返回已经由 backend capability 确认为 integer type 的位宽。"""

    return cast(IRIntegerTypeLike, typ).width


def ir_pointer_pointee(typ: object) -> object:
    """返回必须携带 Cy pointee metadata 的 pointer 类型目标。"""

    return cast(IRPointerTypeLike, typ).pointee


def optional_ir_pointer_pointee(typ: object) -> object | None:
    """读取 opaque pointer 可选的 Cy pointee metadata。

    Native provider 的合法 opaque pointer 会通过 ``AttributeError`` 表示 metadata
    未传播；调用方应使用已经解析的 HIR/MIR layout 恢复该信息。
    """

    try:
        return cast(IRPointerTypeLike, typ).pointee
    except AttributeError:
        return None


def required_dest(instruction: MirInstr) -> MirVar:
    """返回 memory instruction 必需的目标变量。"""

    if instruction.dest is None:
        raise TypeError(f"{instruction.opcode.name} requires a destination variable")
    return instruction.dest


def required_lhs(instruction: MirInstr) -> MirOperand:
    """返回 memory instruction 必需的左操作数。"""

    if instruction.lhs is None:
        raise TypeError(f"{instruction.opcode.name} requires a left operand")
    return instruction.lhs


def required_rhs(instruction: MirInstr) -> MirOperand:
    """返回 memory instruction 必需的右操作数。"""

    if instruction.rhs is None:
        raise TypeError(f"{instruction.opcode.name} requires a right operand")
    return instruction.rhs


def mir_var_from_operand(operand: MirOperand | None) -> MirVar | None:
    """返回 ``var`` operand 携带的 MIR variable。"""

    if operand is None or operand.kind != "var":
        return None
    value = cast(object, operand.value)
    if not isinstance(value, MirVar):
        raise TypeError("var operand must carry MirVar")
    return value


def constant_index(operand: MirOperand | None, *, default: int = 0) -> int:
    """返回 GEP constant operand 的整数索引。"""

    if operand is None:
        return default
    value = cast(object, operand.value)
    if not isinstance(value, int):
        raise TypeError("constant GEP index must be an integer")
    return value


def slice_constructor_metadata(operand: MirOperand | None) -> SliceConstructorMetadata:
    """解析 ``SLICE_NEW`` 的 typed payload。"""

    if operand is None:
        return SliceConstructorMetadata()
    value = cast(object, operand.value)
    if not isinstance(value, dict):
        return SliceConstructorMetadata()
    return cast(SliceConstructorMetadata, cast(object, value))


def class_base_address_layout(operand: MirOperand | None) -> ClassBaseAddressLayout:
    """解析 ``CLASS_BASE_ADDR`` 的 typed payload。"""

    if operand is None:
        return ClassBaseAddressLayout(None, None)
    value = cast(object, operand.value)
    if not isinstance(value, dict):
        return ClassBaseAddressLayout(None, None)
    metadata = cast(_ClassBaseAddressMetadata, cast(object, value))
    return ClassBaseAddressLayout(
        metadata.get("actual_type"),
        metadata.get("target_type"),
    )
