"""定义 call lowering 的参数、closure capture metadata 与基础类型契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NoReturn, Protocol, cast, runtime_checkable

from cyc.codegen import unicode_grapheme_data
from cyc.grounding.grounded import GroundedFunction, is_supported_inline_primitive
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.statement_nodes import HirVarDecl
from cyc.hir.type_normalization import (
    is_variant_family_type,
    normalize_variant_family_type,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = [
    "EXTENDED_PICTOGRAPHIC_RANGES",
    "GRAPHEME_CONTROL_RANGES",
    "GRAPHEME_CR_RANGES",
    "GRAPHEME_EXTEND_RANGES",
    "GRAPHEME_HANGUL_L_RANGES",
    "GRAPHEME_HANGUL_T_RANGES",
    "GRAPHEME_HANGUL_V_RANGES",
    "GRAPHEME_INCB_CONSONANT_RANGES",
    "GRAPHEME_INCB_EXTEND_RANGES",
    "GRAPHEME_INCB_LINKER_RANGES",
    "GRAPHEME_LF_RANGES",
    "GRAPHEME_PREPEND_RANGES",
    "GRAPHEME_REGIONAL_INDICATOR_RANGES",
    "GRAPHEME_ZWJ_RANGES",
    "CallArgument",
    "CallSliceBounds",
    "CallableStorageAbi",
    "CaptureCallableMetadata",
    "ClosureCaptureMetadata",
    "GroundedFunction",
    "GroundingRegistryLike",
    "HirArrayType",
    "HirDictType",
    "HirFuncType",
    "HirFunction",
    "HirListType",
    "HirPrimitiveType",
    "HirRefType",
    "HirSetType",
    "HirTupleType",
    "HirType",
    "HirUnionType",
    "HirUnresolvedType",
    "HirVariantType",
    "MirInstr",
    "MirOperand",
    "MirVar",
    "Opcode",
    "PrimitiveKind",
    "abi_identity_hash",
    "call_instruction_arguments",
    "call_target_name",
    "clean_callable_storage_abi_for_type",
    "dict_value_callable_storage_abi",
    "instruction_callable_type",
    "is_supported_inline_primitive",
    "is_variant_family_type",
    "list_element_callable_storage_abi",
    "mir_var_hir_type",
    "normalize_variant_family_type",
    "operand_hir_type",
    "operand_value",
    "reject_legacy_callable_value_generation",
    "required_destination",
    "required_lhs",
    "required_rhs",
    "required_slice_bounds",
    "resolved_capture_type",
    "set_element_callable_storage_abi",
    "tuple_child_capture_metadata",
]

type CallArgument = MirOperand | MirVar | HirFunction | GroundedFunction | str | bytes
type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]
type UnicodeCodepointRange = tuple[int, int, str]
type UnicodeCodepointRanges = tuple[UnicodeCodepointRange, ...]


def reject_legacy_callable_value_generation(context: str) -> NoReturn:
    """拒绝在 codegen 阶段重新生成已经删除的 legacy callable value ABI。"""

    message = (
        f"legacy callable value generation is disabled for {context}; "
        + "migrate the destination/storage to clean callable ABI before codegen"
    )
    raise TypeError(message)


EXTENDED_PICTOGRAPHIC_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.EXTENDED_PICTOGRAPHIC_RANGES),
)
GRAPHEME_CONTROL_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_CONTROL_RANGES),
)
GRAPHEME_CR_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_CR_RANGES),
)
GRAPHEME_EXTEND_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_EXTEND_RANGES),
)
GRAPHEME_HANGUL_L_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_HANGUL_L_RANGES),
)
GRAPHEME_HANGUL_T_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_HANGUL_T_RANGES),
)
GRAPHEME_HANGUL_V_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_HANGUL_V_RANGES),
)
GRAPHEME_INCB_CONSONANT_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_INCB_CONSONANT_RANGES),
)
GRAPHEME_INCB_EXTEND_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_INCB_EXTEND_RANGES),
)
GRAPHEME_INCB_LINKER_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_INCB_LINKER_RANGES),
)
GRAPHEME_LF_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_LF_RANGES),
)
GRAPHEME_PREPEND_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_PREPEND_RANGES),
)
GRAPHEME_REGIONAL_INDICATOR_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_REGIONAL_INDICATOR_RANGES),
)
GRAPHEME_ZWJ_RANGES = cast(
    UnicodeCodepointRanges,
    cast(object, unicode_grapheme_data.GRAPHEME_ZWJ_RANGES),
)


@runtime_checkable
class _NamedCallTarget(Protocol):
    """声明 CALL 指令允许携带的命名 target。"""

    name: str


class GroundingRegistryLike(Protocol):
    """声明 call dispatch 消费的 grounding registry 最小接口。"""

    def function(self, name: str) -> GroundedFunction | None:
        """按语言级名称返回 grounded function。"""

        ...


@dataclass(frozen=True, slots=True)
class CallSliceBounds:
    """保存 string slice 指令的起止 MIR variable。"""

    start: MirVar
    stop: MirVar


@dataclass(frozen=True, slots=True)
class CaptureCallableMetadata:
    """保存一个 capture/tuple child 的 callable lifecycle metadata。"""

    callable_storage_abi: CallableStorageAbi | None = None
    callable_abi: str | None = None
    list_elem_callable_abi: str | None = None
    tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    dict_value_callable_abi: str | None = None


@dataclass(frozen=True, slots=True)
class ClosureCaptureMetadata:
    """保存一个 closure 全部 capture 的 recursive callable ABI 投影。"""

    callable_abis: tuple[str | None, ...] = ()
    tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] = ()
    tuple_elem_list_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] = ()
    tuple_elem_tuple_elem_callable_abis: tuple[_NestedCallableAbis | None, ...] = ()
    tuple_elem_dict_value_callable_abis: tuple[tuple[str | None, ...] | None, ...] = ()
    callable_storage_abis: tuple[CallableStorageAbi | None, ...] = ()


def call_instruction_arguments(instr: MirInstr) -> list[CallArgument]:
    """解析 CALL 指令的强类型参数列表。"""

    if instr.rhs is None:
        return []
    raw_arguments = instr.rhs.value
    if not isinstance(raw_arguments, list):
        return []
    arguments: list[CallArgument] = []
    for raw_argument in cast(list[object], raw_arguments):
        if isinstance(
            raw_argument,
            (MirOperand, MirVar, HirFunction, GroundedFunction, str, bytes),
        ):
            arguments.append(raw_argument)
            continue
        raise TypeError(f"unsupported CALL argument metadata: {raw_argument!r}")
    return arguments


def call_target_name(instr: MirInstr) -> str:
    """解析 CALL 指令的 direct target 名称。"""

    lhs = required_lhs(instr)
    if lhs.kind == "var":
        return "__indirect_function"
    target = lhs.value
    if isinstance(target, str):
        return target
    if isinstance(target, _NamedCallTarget) and target.name:
        return target.name
    raise NameError(f"Cannot resolve callee for CALL instruction: {instr}")


def mir_var_hir_type(var: MirVar) -> HirType | None:
    """返回 MIR variable 在 codegen 阶段携带的 HIR 类型。"""

    value = cast(object, var.type)
    return value if isinstance(value, HirType) else None


def operand_hir_type(operand: MirOperand) -> HirType | None:
    """返回 MIR operand 在 lowering 阶段携带的 HIR 类型。"""

    value = cast(object, operand.type)
    return value if isinstance(value, HirType) else None


def operand_value(operand: MirOperand) -> object:
    """把 MIR operand 的兼容字段收窄为静态 object 边界。"""

    return operand.value


def resolved_capture_type(captured: HirVarDecl) -> HirType:
    """返回已经过语义分析的 closure capture 类型。"""

    hir_type = captured.type_annotation or captured.resolved_type
    if hir_type is None:
        raise TypeError(f"closure capture {captured.name!r} has no resolved type")
    return hir_type


def instruction_callable_type(instr: MirInstr) -> HirFuncType | None:
    """读取 callable lifecycle 指令携带的显式 callable 类型。"""

    if instr.rhs is not None:
        raw_metadata = instr.rhs.value
        if isinstance(raw_metadata, dict):
            metadata = cast(dict[object, object], raw_metadata)
            metadata_type = metadata.get("type")
            if isinstance(metadata_type, HirFuncType):
                return metadata_type
    if instr.lhs is None:
        return None
    operand_type = cast(object, instr.lhs.type)
    return operand_type if isinstance(operand_type, HirFuncType) else None


def required_destination(instr: MirInstr) -> MirVar:
    """返回 call instruction 必需的目标 MIR variable。"""

    if instr.dest is None:
        raise TypeError(f"{instr.opcode.name} requires a destination")
    return instr.dest


def required_lhs(instr: MirInstr) -> MirOperand:
    """返回 lowering 指令必需的左操作数。"""

    if instr.lhs is None:
        raise TypeError(f"{instr.opcode.name} requires a left operand")
    return instr.lhs


def required_rhs(instr: MirInstr) -> MirOperand:
    """返回 lowering 指令必需的右操作数。"""

    if instr.rhs is None:
        raise TypeError(f"{instr.opcode.name} requires a right operand")
    return instr.rhs


def required_slice_bounds(instr: MirInstr) -> CallSliceBounds:
    """解析 string slice 指令携带的强类型边界 metadata。"""

    raw_metadata = required_rhs(instr).value
    if not isinstance(raw_metadata, dict):
        raise TypeError("string slice requires start/stop metadata")
    metadata = cast(dict[object, object], raw_metadata)
    start = metadata.get("start")
    stop = metadata.get("stop")
    if not isinstance(start, MirVar) or not isinstance(stop, MirVar):
        raise TypeError("string slice start/stop must be MIR variables")
    return CallSliceBounds(start=start, stop=stop)


def tuple_child_capture_metadata(
    index: int,
    *,
    callable_storage_abi: CallableStorageAbi | None = None,
    elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
    elem_tuple_elem_callable_abis: tuple[
        tuple[str | None, ...] | None,
        ...,
    ]
    | None = None,
    elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
) -> CaptureCallableMetadata:
    """投影一个 tuple capture child 的固定 lifecycle metadata。"""

    def at[T](values: tuple[T | None, ...] | None) -> T | None:
        return values[index] if values is not None and index < len(values) else None

    return CaptureCallableMetadata(
        callable_storage_abi=(
            callable_storage_abi.child_at("tuple", index)
            if callable_storage_abi is not None
            else None
        ),
        callable_abi=at(elem_callable_abis),
        list_elem_callable_abi=at(elem_list_elem_callable_abis),
        tuple_elem_callable_abis=at(elem_tuple_elem_callable_abis),
        dict_value_callable_abi=at(elem_dict_value_callable_abis),
    )


def list_element_callable_storage_abi(
    abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 list storage 的 element callable ABI。"""

    return abi.child("list") if abi is not None else None


def dict_value_callable_storage_abi(
    abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 dict storage 的 value callable ABI。"""

    return abi.child("dict_value") if abi is not None else None


def set_element_callable_storage_abi(
    abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """返回 set storage 的 element callable ABI。"""

    return abi.child("set") if abi is not None else None
