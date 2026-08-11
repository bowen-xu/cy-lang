"""MIR attribute-call fragments 共享的强类型协作契约。"""

# TYPE_CHECKING 分支仅描述宿主 API，关键字参数必须保留公开名称。
# pyright: reportUnusedParameter=false

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    Literal,
    NotRequired,
    TypedDict,
    cast,
    overload,
)

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirParam,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirFunction, MirOperand, MirVar

__all__: list[str] = [
    "AttributeCallLoweringContext",
    "AttributeCallResult",
    "CollectionElementMutationPayload",
    "DictRemovePayload",
    "StringByteSlicePayload",
    "VrefCallPayload",
    "VrefMethodPointerPayload",
    "VrefRawObjectPayload",
    "mir_callable_storage_abi",
    "mir_hir_type",
    "resolved_call_function",
]


AttributeCallResult = tuple[MirVar, HirType | None]


@dataclass(frozen=True, slots=True)
class CollectionElementMutationPayload:
    """封装 list/set 元素修改指令的类型与 callable metadata。"""

    element_type: HirType
    value: MirVar
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """返回现有 MIR 指令消费的稳定 metadata 字典。

        Returns:
            同时包含固定字段与过渡期 callable 投影的 metadata。
        """

        return {
            "elem_type": self.element_type,
            "value": self.value,
            **self.callable_metadata,
            "callable_storage_abi": self.callable_storage_abi,
        }


@dataclass(frozen=True, slots=True)
class DictRemovePayload:
    """封装 dict.remove 的 key/value 类型与 value callable ABI。"""

    key_type: HirType
    value_type: HirType
    key: MirVar
    value_callable_abi: str | None

    def as_metadata(self) -> dict[str, object]:
        """返回 DICT_REMOVE 指令消费的 metadata。

        Returns:
            仅包含 dict.remove 稳定字段的 metadata。
        """

        return {
            "key_type": self.key_type,
            "value_type": self.value_type,
            "key": self.key,
            "value_callable_abi": self.value_callable_abi,
        }


class StringByteSlicePayload(TypedDict):
    """描述 UTF-8 byte slice 的起止 MIR 值。"""

    start: MirVar
    stop: MirVar


class VrefCallPayload(TypedDict):
    """描述 vref 方法调用的已解析目标与实参。"""

    method: HirFunction
    args: list[MirVar]
    target_type: HirType
    vref_abi: NotRequired[Literal["clean"]]


class VrefRawObjectPayload(TypedDict):
    """描述从 vref 中提取 raw object 的 MIR 操作。"""

    extract_raw_object: Literal[True]


class VrefMethodPointerPayload(TypedDict):
    """描述从 vref 中提取 clean method pointer 的 MIR 操作。"""

    extract_method_ptr: Literal[True]
    method: HirFunction
    target_type: HirType
    vref_abi: Literal["clean"]


def resolved_call_function(expression: HirCall) -> HirFunction | None:
    """收窄 HirCall 上过渡期的 resolved function 字段。

    Args:
        expression: 已经过 HIR 语义决议的调用表达式。

    Returns:
        已解析函数；不存在函数目标时返回 ``None``。
    """

    resolved = cast(object, expression.resolved_func)
    return resolved if isinstance(resolved, HirFunction) else None


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """校验 MIR 变量携带的递归 callable storage ABI。

    Args:
        variable: 携带容器存储 ABI 的 MIR 变量。

    Returns:
        有效的递归 ABI；未标记 clean callable 存储时返回 ``None``。

    Raises:
        TypeError: 字段值不是约定的 ABI 模型。
    """

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """收窄 MIR 变量上过渡期的 HIR 类型字段。

    Args:
        variable: 待读取静态类型的 MIR 变量。

    Returns:
        经过运行时收窄的 HIR 类型；非 HIR 类型时返回 ``None``。
    """

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None


if TYPE_CHECKING:

    class AttributeCallLoweringContext:
        """声明 attribute-call fragments 从宿主 lowerer 消费的能力。"""

        _current_func: MirFunction = cast(MirFunction, object())
        _current_block: MirBasicBlock = cast(MirBasicBlock, object())
        _classes: dict[str, HirClass] = cast(dict[str, HirClass], object())
        _class_fields: dict[str, dict[str, int]] = cast(
            dict[str, dict[str, int]],
            object(),
        )
        _class_methods: dict[str, set[str]] = cast(
            dict[str, set[str]],
            object(),
        )

        @overload
        def _canonical_type(self, _typ: None) -> None: ...

        @overload
        def _canonical_type(self, _typ: HirType) -> HirType: ...

        def _canonical_type(self, _typ: HirType | None) -> HirType | None: ...

        def _lower_expr(
            self,
            _expr: HirExpression,
        ) -> AttributeCallResult: ...

        def _lower_expr_with_callable_abi_context(
            self,
            _expr: HirExpression,
            *,
            expected_type: HirType | None,
            allow_clean_callable: bool,
        ) -> AttributeCallResult: ...

        def _lower_lvalue_addr(self, _expr: HirExpression) -> MirVar: ...

        def _complete_call_args(
            self,
            _func: HirFunction,
            _args: list[HirExpression],
            _kwargs: dict[str, HirExpression] | None = None,
            *,
            skip_self: bool = False,
        ) -> list[HirExpression]: ...

        def _materialize_owned_call_args(
            self,
            _lowered_args: list[MirVar],
            _arg_exprs: list[HirExpression],
            _params: list[HirParam],
            *,
            param_offset: int = 0,
            clean_callable_params: bool = True,
            clean_callable_param_indices: set[int] | None = None,
        ) -> list[MirVar]: ...

        def _call_site_uses_clean_value_param_abi(
            self,
            _func: HirFunction | None,
        ) -> bool: ...

        def _current_function_uses_zero_cost_call_cleanup(self) -> bool: ...

        def _current_function_can_use_clean_dynamic_dispatch(self) -> bool: ...

        def _type_can_use_clean_callable_storage_context(
            self,
            _typ: HirType | None,
        ) -> bool: ...

        def _project_list_element_callable_metadata(
            self,
            _list_var: MirVar | None,
            _list_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> dict[str, object]: ...

        def _project_set_element_callable_metadata(
            self,
            _set_var: MirVar | None,
            _set_callable_storage_abi: CallableStorageAbi | None = None,
        ) -> dict[str, object]: ...

        def _mark_callable_result_storage_abi(
            self,
            _result: MirVar,
            _result_type: HirType | None,
            *,
            returns_clean_callable: bool = False,
            returns_clean_list: bool = False,
            returns_clean_dict: bool = False,
            returns_clean_set: bool = False,
            returns_clean_tuple: bool = False,
            returns_clean_array: bool = False,
        ) -> None: ...

        def _mark_callable_result_storage_abi_from_function(
            self,
            _result: MirVar,
            _result_type: HirType | None,
            _func: HirFunction | None,
        ) -> None: ...

        def _mark_ref_inner_clean_callable_storage_abi(
            self,
            _result: MirVar,
            _ref_type: HirType | None,
        ) -> None: ...

        def _class_hint_for_expr(self, _expr: HirExpression) -> str | None: ...

        def _function_abi_symbol_name(
            self,
            _func: HirFunction,
            *,
            fallback_owner_name: str | None = None,
        ) -> str: ...

        def _lowered_function_name(self, _func: HirFunction) -> str: ...

        def _emit_call_or_invoke(
            self,
            *,
            callee: MirOperand,
            args: list[MirVar],
            dest: MirVar,
            return_type: HirType | None,
            unwind_label: str | None = None,
            may_unwind_for_cleanup: bool = False,
        ) -> bool: ...

        def _emit_zero_cost_invoke_call(
            self,
            *,
            callee: MirOperand,
            args: list[MirVar],
            dest: MirVar,
            return_type: HirType | None,
            unwind_label: str,
            normal_label_prefix: str = "invoke_normal",
        ) -> MirBasicBlock: ...

        def _call_may_unwind_for_function_cleanup(
            self,
            _resolved_func: HirFunction | None,
        ) -> bool: ...

        def _active_zero_cost_call_unwind_label(self) -> str | None: ...

        def _active_zero_cost_unwind_label(self) -> str | None: ...

        def _active_zero_cost_catch_cleanup_label(self) -> str | None: ...

        def _zero_cost_function_cleanup_unwind_label(
            self,
            *,
            force: bool = False,
        ) -> str | None: ...

        def _zero_cost_function_needs_cleanup(self) -> bool: ...

        def _vref_dynamic_call_can_use_clean_abi(self, _call: HirCall) -> bool: ...

        def _vref_method_param_uses_clean_callable_abi(
            self,
            _method: HirFunction,
            _param_index: int,
        ) -> bool: ...

        def _primitive_method_target(
            self,
            _obj_type: HirType | None,
            _method_name: str,
        ) -> str | None | Literal[False]: ...

        def _lower_dict_view_expr(
            self,
            _expr: HirCall,
        ) -> AttributeCallResult | None: ...

        def _lower_builtin_contains_method_call(
            self,
            _expr: HirCall,
        ) -> AttributeCallResult | None: ...

        def _lower_type_object_static_method_call(
            self,
            _expr: HirCall,
        ) -> AttributeCallResult: ...

        def _lower_variant_method_call(
            self,
            _expr: HirCall,
        ) -> AttributeCallResult: ...

        def _lower_vref_method_call(
            self,
            _expr: HirCall,
            _obj: HirExpression,
            _method_name: str,
        ) -> AttributeCallResult: ...

        def _lower_primitive_method_call(
            self,
            _expr: HirCall,
            _obj: HirExpression,
            _method_name: str,
        ) -> AttributeCallResult | None: ...

        def _lower_collection_method_call(
            self,
            _expr: HirCall,
            _obj: HirExpression,
            _method_name: str,
        ) -> AttributeCallResult | None: ...

        def _lower_class_method_call(
            self,
            _expr: HirCall,
            _obj: HirExpression,
            _method_name: str,
        ) -> AttributeCallResult: ...

        def _lower_class_staticmethod_call(
            self,
            _expr: HirCall,
        ) -> AttributeCallResult: ...

        def _lower_attr_call_args_with_callable_abi(
            self,
            _args: list[HirExpression],
            _resolved_func: HirFunction | None,
            *,
            param_offset: int = 0,
            allow_clean_callable_arg: bool | None = None,
            clean_callable_param_indices: set[int] | None = None,
            load_class_value_args: bool = False,
        ) -> list[MirVar]: ...

        def _materialize_owned_attr_call_args(
            self,
            _lowered_args: list[MirVar],
            _arg_exprs: list[HirExpression],
            _resolved_func: HirFunction | None,
            *,
            param_offset: int = 0,
            clean_callable_param_indices: set[int] | None = None,
        ) -> list[MirVar]: ...

        def _mark_attr_call_callable_return_abi(
            self,
            _result: MirVar,
            _resolved_func: HirFunction | None,
        ) -> None: ...

        def _method_binds_receiver(self, _method: HirFunction | None) -> bool: ...

        def _adjust_method_receiver_to_owner(
            self,
            _obj_var: MirVar,
            _cls_name: str,
            _owner_cls_name: str,
        ) -> MirVar: ...

else:

    class AttributeCallLoweringContext:
        """仅用于组合 fragments 的运行时轻量基类。"""
