"""MIR cleanup fragments 共享的强类型状态与协作契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    Literal,
    NamedTuple,
    Protocol,
    TypedDict,
    cast,
    overload,
)

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirFunction,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirFunction, MirOperand, MirVar

__all__: list[str] = [
    "ArrayCleanupPayload",
    "CallableCleanupPayload",
    "ClassCleanupMetadata",
    "CleanupContainerKind",
    "CleanupEntry",
    "CleanupKind",
    "CleanupLoopInfo",
    "CleanupLoweringContext",
    "CleanupMetadata",
    "CleanupRangeContext",
    "ContainerFreePayload",
    "IteratorFreePayload",
    "TupleCleanupPayload",
    "VariantCleanupPayload",
    "mir_callable_storage_abi",
    "mir_hir_type",
    "required_class_cleanup_metadata",
    "required_current_block",
    "required_current_function",
]


CleanupContainerKind = Literal["list", "dict", "set"]
CleanupKind = Literal[
    "class",
    "variant",
    "tuple",
    "list",
    "dict",
    "set",
    "array",
    "callable",
    "iterator",
    "dict_view",
    "type_object_owned_result",
]
CleanupRangeContext = tuple[int, int]


@dataclass(frozen=True, slots=True)
class ClassCleanupMetadata:
    """记录 class cleanup 的类型名与可选初始化 guard。"""

    class_name: str | None
    initialized_flag: MirVar | None = None


CleanupMetadata = HirType | str | ClassCleanupMetadata | None


class CleanupEntry(NamedTuple):
    """记录一个按逆序执行的 scoped cleanup 项。"""

    kind: CleanupKind
    variable_name: str
    metadata: CleanupMetadata


# ``continue`` 是既有 loop-info ABI 键，functional TypedDict 保留该关键字字段。
CleanupLoopInfo = TypedDict(
    "CleanupLoopInfo",
    {
        "merge": str,
        "continue": str,
        "cleanup_start": int,
        "break_emitted": bool,
    },
)


def required_class_cleanup_metadata(entry: CleanupEntry) -> ClassCleanupMetadata:
    """把 class cleanup 项收窄为统一 metadata 模型。

    Args:
        entry: kind 已经收窄为 ``class`` 的 cleanup 项。

    Returns:
        带 class 名称与可选初始化 guard 的 metadata。

    Raises:
        TypeError: cleanup 项携带了不属于 class cleanup 的 metadata。
    """

    if isinstance(entry.metadata, ClassCleanupMetadata):
        return entry.metadata
    if entry.metadata is None or isinstance(entry.metadata, str):
        return ClassCleanupMetadata(class_name=entry.metadata)
    raise TypeError("class cleanup requires class-name metadata")


@dataclass(frozen=True, slots=True)
class ContainerFreePayload:
    """封装 container free 的稳定类型与 callable metadata。"""

    kind: CleanupContainerKind
    container_type: HirType
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """生成现有 MIR/Codegen 边界消费的 metadata。

        Returns:
            包含容器种类、静态类型与递归 callable ABI 投影的字典。
        """

        return {
            "kind": self.kind,
            "type": self.container_type,
            **self.callable_metadata,
        }


@dataclass(frozen=True, slots=True)
class IteratorFreePayload:
    """封装 iterator/dict-view free 的类型与容器 callable metadata。"""

    value_type: HirType
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """生成现有 MIR/Codegen 边界消费的 metadata。

        Returns:
            包含迭代器类型与底层容器 callable ABI 投影的字典。
        """

        return {
            "type": self.value_type,
            **self.callable_metadata,
        }


class CallableCleanupPayload(TypedDict):
    """描述 callable cleanup 的静态函数类型。"""

    type: HirFuncType


class VariantCleanupPayload(TypedDict):
    """描述 variant cleanup 的成员递归 callable ABI。"""

    variant_type: HirVariantType | HirUnionType
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]


class ArrayCleanupPayload(TypedDict):
    """描述已构造 array 元素的 cleanup 边界。"""

    array_type: HirArrayType
    callable_storage_abi: CallableStorageAbi | None
    constructed_count: int
    owns_storage: bool


class TupleCleanupPayload(TypedDict):
    """描述 tuple cleanup 的递归 callable ABI。"""

    tuple_type: HirTupleType
    callable_storage_abi: CallableStorageAbi | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    )
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """校验 MIR 变量携带的递归 callable storage ABI。

    Args:
        variable: 携带 ABI metadata 的 MIR 变量。

    Returns:
        有效的递归 ABI；未携带 metadata 时返回 ``None``。

    Raises:
        TypeError: 字段值不是约定的 ABI 模型。
    """

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """把 MIR 变量的兼容类型字段收窄为 HIR 类型。

    Args:
        variable: 待读取静态类型的 MIR 变量。

    Returns:
        HIR 类型；字段未携带 HIR 类型时返回 ``None``。
    """

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None


def required_current_function(function: MirFunction | None) -> MirFunction:
    """返回当前活动 MIR 函数。

    Args:
        function: lowerer 当前函数状态。

    Returns:
        已进入 lowering 的 MIR 函数。

    Raises:
        RuntimeError: 当前不在函数 lowering 中。
    """

    if function is None:
        raise RuntimeError("cleanup lowering requires an active MIR function")
    return function


def required_current_block(block: MirBasicBlock | None) -> MirBasicBlock:
    """返回当前活动 MIR basic block。

    Args:
        block: lowerer 当前 basic block 状态。

    Returns:
        可接收 cleanup 指令的 basic block。

    Raises:
        RuntimeError: 当前不在 basic block lowering 中。
    """

    if block is None:
        raise RuntimeError("cleanup lowering requires an active MIR basic block")
    return block


if TYPE_CHECKING:

    class CleanupLoweringContext(Protocol):
        """声明 cleanup fragments 从宿主 lowerer 消费的稳定能力。"""

        _current_func: MirFunction = cast(MirFunction, object())
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        def _cleanup_vars(self) -> list[CleanupEntry]: ...
        @_cleanup_vars.setter
        def _cleanup_vars(self, value: list[CleanupEntry]) -> None: ...
        _scope_stack: list[int] = cast(list[int], object())
        _active_cleanup_range_context: CleanupRangeContext | None = None
        _emitting_zero_cost_cleanup_landing: bool = False
        _var_map: dict[str, MirVar] = cast(dict[str, MirVar], object())
        _classes: dict[str, HirClass] = cast(dict[str, HirClass], object())
        _class_fields: dict[str, dict[str, int]] = cast(
            dict[str, dict[str, int]],
            object(),
        )
        _external_dependency_value_type_names: set[str] = cast(set[str], object())

        def _set_current_block(self, _block: MirBasicBlock) -> None: ...

        @overload
        def _canonical_type(self, _typ: None) -> None: ...

        @overload
        def _canonical_type(self, _typ: HirType) -> HirType: ...

        def _canonical_type(self, _typ: HirType | None) -> HirType | None:
            """返回 lowerer 的 canonical HIR 类型。"""

            raise NotImplementedError

        def _alloc_bool(self, _prefix: str) -> MirVar:
            """分配 bool guard slot。"""

            raise NotImplementedError

        def _lowered_function_name(self, _function: HirFunction) -> str:
            """返回函数的 MIR 符号名。"""

            raise NotImplementedError

        def _emit_call_or_invoke(
            self,
            *,
            callee: MirOperand,
            args: list[MirVar],
            dest: MirVar,
            return_type: HirType | None,
            unwind_label: str | None = None,
            may_unwind_for_cleanup: bool = False,
        ) -> bool:
            """按异常上下文发出 call 或 invoke。"""

            _ = (
                callee,
                args,
                dest,
                return_type,
                unwind_label,
                may_unwind_for_cleanup,
            )
            raise NotImplementedError

        def _uses_zero_cost_exceptions(
            self,
            _function: HirFunction | None = None,
        ) -> bool:
            """报告当前函数是否使用 zero-cost EH。"""

            raise NotImplementedError

        def _function_exception_effect_summary(
            self,
            _function: HirFunction,
            _visiting: set[int] | None = None,
        ) -> ExceptionEffectSummary:
            """返回函数的权威异常 effect 摘要。"""

            raise NotImplementedError

        def _zero_cost_remaining_cleanup_unwind_label(
            self,
            _start: int,
            _end: int,
        ) -> str | None:
            """返回剩余 cleanup 的 EH landing label。"""

            raise NotImplementedError

        def _emit_class_fields_cleanup_for_addr(
            self,
            _address: MirVar,
            _class_name: str,
            _initialized_fields: list[str] | None = None,
        ) -> None:
            """清理 class value 已初始化字段。"""

            raise NotImplementedError

        def _class_destructor_function(
            self, _class_name: str
        ) -> HirFunction | None: ...
        def _emit_class_destructor_call(
            self, _destructor: HirFunction, _address: MirVar, _class_name: str
        ) -> None: ...
        def _class_fields_have_cleanup_effect(
            self, _class_name: str, _visiting: set[str] | None = None
        ) -> bool: ...
        def _class_destructor_callee_name(
            self, _destructor: HirFunction, _class_name: str
        ) -> str: ...
        def _class_destructor_may_unwind(self, _destructor: HirFunction) -> bool: ...
        def _class_destructor_cleanup_range_unwind_label(self) -> str | None: ...
        def _class_destructor_function_name(
            self, _class_name: str
        ) -> str | None: ...
        def _class_has_cleanup_effect(
            self, _class_name: str, _visiting: set[str] | None = None
        ) -> bool: ...
        def _type_cleanup_has_effect(
            self, _value_type: HirType, _visiting: set[str]
        ) -> bool: ...

        def _iterator_container_free_callable_metadata(
            self, _iterator_variable: MirVar, _iterator_type: HirType
        ) -> dict[str, object]: ...
        def _iterator_container_cleanup_kind(
            self, _iterator_type: HirType
        ) -> str | None: ...

        def _container_free_callable_metadata(
            self,
            _container: MirVar,
            _kind: str,
        ) -> dict[str, object]:
            """返回容器 cleanup 的递归 callable ABI 投影。"""

            raise NotImplementedError

        def _callable_storage_abi_for_clean_signature(
            self,
            _value_type: HirType | None,
        ) -> CallableStorageAbi | None:
            """返回类型的递归 clean callable ABI。"""

            raise NotImplementedError

        def _array_static_size_value(self, _array_type: HirArrayType) -> int:
            """返回静态 array 元素数。"""

            raise NotImplementedError

        def _is_list_iterator_type(self, _value_type: HirType | None) -> bool:
            """报告类型是否为 list iterator。"""

            raise NotImplementedError

        def _is_dict_iterator_type(self, _value_type: HirType | None) -> bool:
            """报告类型是否为 dict iterator。"""

            raise NotImplementedError

        def _is_set_iterator_type(self, _value_type: HirType | None) -> bool:
            """报告类型是否为 set iterator。"""

            raise NotImplementedError

        def _is_hash_iterator_type(self, _value_type: HirType | None) -> bool:
            """报告类型是否为 hash-container iterator。"""

            raise NotImplementedError

        def _is_dict_view_iterator_type(self, _value_type: HirType | None) -> bool:
            """报告类型是否为 dict-view iterator。"""

            raise NotImplementedError

        def _is_dict_view_type(self, _value_type: HirType | None) -> bool:
            """报告类型是否为 borrowed dict view。"""

            raise NotImplementedError

        def _alloc_for_name(self, _name: str) -> MirVar | None:
            """按 cleanup 名称查找 storage。"""

            raise NotImplementedError

        def _alloc_for_cleanup_name(
            self,
            _name: str,
            _expected_type: HirType | None,
        ) -> MirVar | None:
            """按名称与类型查找 cleanup storage。"""

            raise NotImplementedError

        def _cleanup_alloc_matches_type(
            self,
            _allocation: MirVar | None,
            _expected_type: HirType | None,
        ) -> bool:
            """报告 storage 是否匹配 cleanup 静态类型。"""

            raise NotImplementedError

        def _register_owned_container(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 owned 容器。"""

            raise NotImplementedError

        def _register_owned_array(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 owned array。"""

            raise NotImplementedError

        def _register_owned_variant(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 owned variant。"""

            raise NotImplementedError

        def _register_owned_tuple(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 owned tuple。"""

            raise NotImplementedError

        def _register_owned_callable(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 owned callable。"""

            raise NotImplementedError

        def _register_owned_iterator(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 owned iterator。"""

            raise NotImplementedError

        def _register_owned_dict_view(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 borrowed dict view storage。"""

            raise NotImplementedError

        def _register_owned_type_object_result(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """登记 type-object owned result。"""

            raise NotImplementedError

        def _is_type_object_owned_result_type(
            self,
            _value_type: HirType | None,
        ) -> bool:
            """报告类型是否为 type-object owned result。"""

            raise NotImplementedError

        def _variant_has_class_value_member(self, _value_type: HirType) -> bool:
            """报告 variant 是否含 class value。"""

            raise NotImplementedError

        def _variant_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """报告 variant 是否需要 cleanup。"""

            raise NotImplementedError

        def _type_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """报告 HIR 类型是否拥有需释放资源。"""

            raise NotImplementedError

        def _tuple_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """报告 tuple 是否需要 cleanup。"""

            raise NotImplementedError

        def _tuple_member_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """报告 tuple member 是否需要 cleanup。"""

            raise NotImplementedError

        def _discard_class_cleanup_for_var(self, _variable: MirVar) -> None:
            """移除 MIR variable 对应的 class cleanup。"""

            raise NotImplementedError

        def _discard_class_cleanup_for_name(self, _variable_name: str) -> None:
            """移除名称对应的 class cleanup。"""

            raise NotImplementedError

        def _emit_cleanup_range(self, _start: int, _end: int) -> None:
            """逆序发出指定区间的 cleanup。"""

            raise NotImplementedError

        def _emit_pending_destructors(self) -> None:
            """发出当前函数全部 pending cleanup。"""

            raise NotImplementedError

        def _enter_scope(self) -> None:
            """记录新作用域 cleanup 起点。"""

            raise NotImplementedError

        def _leave_scope(self) -> None:
            """发出并弹出当前作用域 cleanup。"""

            raise NotImplementedError

        def _loop_info(
            self,
            _merge_label: str,
            _continue_label: str,
        ) -> CleanupLoopInfo:
            """建立循环 cleanup context。"""

            raise NotImplementedError

        def _emit_control_flow_cleanup(
            self,
            _loop_info: CleanupLoopInfo,
        ) -> None:
            """发出 break/continue 路径 cleanup。"""

            raise NotImplementedError

        def _cleanup_range_has_effect(self, _start: int, _end: int) -> bool:
            """报告 cleanup 区间是否有可观察效果。"""

            raise NotImplementedError

        def _emit_cleanup_entry(self, _entry: CleanupEntry) -> None:
            """发出单个 cleanup 项。"""

            raise NotImplementedError

        def _cleanup_entry_has_effect(self, _entry: CleanupEntry) -> bool:
            """报告单个 cleanup 项是否有可观察效果。"""

            raise NotImplementedError

        def _cleanup_owner_moved(
            self,
            _kind: CleanupKind,
            _allocation: MirVar | None,
        ) -> bool:
            """报告 cleanup owner 是否已转移。"""

            raise NotImplementedError

        def _emit_class_destructor(
            self,
            _variable_name: str,
            _class_name: str | None,
        ) -> None:
            """发出 class storage 析构。"""

            raise NotImplementedError

        def _emit_class_destructor_for_addr(
            self,
            _address: MirVar,
            _class_name: str | None,
        ) -> None:
            """发出指定地址的 class 析构。"""

            raise NotImplementedError

        def _class_has_cleanup_effect(
            self,
            _class_name: str,
            _visiting: set[str] | None = None,
        ) -> bool:
            """报告 class 析构或字段 cleanup 是否有作用。"""

            raise NotImplementedError

        def _emit_container_free(
            self,
            _variable_name: str,
            _kind: CleanupContainerKind,
            _container_type: HirType,
        ) -> None:
            """发出 owned container free。"""

            raise NotImplementedError

        def _emit_callable_free(
            self,
            _variable_name: str,
            _callable_type: HirFuncType,
        ) -> None:
            """发出 callable environment free。"""

            raise NotImplementedError

        def _emit_iterator_free(
            self,
            _variable_name: str,
            _iterator_type: HirType,
        ) -> None:
            """发出 iterator free。"""

            raise NotImplementedError

        def _emit_dict_view_free(
            self,
            _variable_name: str,
            _view_type: HirType,
        ) -> None:
            """发出 dict view free。"""

            raise NotImplementedError

        def _emit_variant_destructor(
            self,
            _variable_name: str,
            _variant_type: HirType | None,
        ) -> None:
            """发出 variant destructor。"""

            raise NotImplementedError

        def _emit_variant_destructor_for_addr(
            self,
            _address: MirVar,
            _variant_type: HirType | None,
        ) -> None:
            """发出指定地址的 variant destructor。"""

            raise NotImplementedError

        def _emit_array_destructor(
            self,
            _variable_name: str,
            _array_type: HirArrayType,
        ) -> None:
            """发出 array destructor。"""

            raise NotImplementedError

        def _emit_tuple_destructor(
            self,
            _variable_name: str,
            _tuple_type: HirTupleType,
        ) -> None:
            """发出 tuple destructor。"""

            raise NotImplementedError

        def _emit_type_object_owned_result_free(
            self,
            _variable_name: str,
        ) -> None:
            """释放 type-object owned result。"""

            raise NotImplementedError

        def _guard_class_cleanup_for_name(
            self,
            _variable_name: str,
        ) -> MirVar | None:
            """为 class cleanup 建立初始化 guard。"""

            raise NotImplementedError

        def _emit_registered_cleanup_before_store(
            self,
            _variable_name: str,
        ) -> MirVar | None:
            """在覆盖 storage 前执行已登记 cleanup。"""

            raise NotImplementedError

        def _mark_cleanup_owner_reinitialized(self, _variable_name: str) -> None:
            """复位重新初始化 storage 的 ownership transfer。"""

            raise NotImplementedError

        def _store_class_cleanup_initialized_flag(
            self,
            _flag: MirVar | None,
            _value: bool,
        ) -> None:
            """写入 class cleanup 初始化 guard。"""

            raise NotImplementedError

        def _emit_guarded_class_destructor(
            self,
            _variable_name: str,
            _class_name: str | None,
            _initialized_flag: MirVar,
        ) -> None:
            """仅在 guard 为真时发出 class destructor。"""

            raise NotImplementedError

else:

    class CleanupLoweringContext:
        """提供不影响 lowerer MRO 的运行时空基类。"""
