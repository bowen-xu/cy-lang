"""将具有构造语义的 HIR 表达式降低为 MIR。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from cyc.hir.class_layout import class_base_field_offset
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi, project_callable_storage_fields_for_abi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


__all__: list[str] = ["ConstructorExpressionLoweringMixin"]


def _shared_non_none_attribute(
    values: Iterable[object],
    attribute: str,
) -> object | None:
    """返回所有 value 共有的非空属性值，否则返回 ``None``。"""

    iterator = iter(values)
    first_value = next(iterator, None)
    if first_value is None:
        return None
    candidate = getattr(first_value, attribute, None)
    if candidate is None:
        return None
    if all(getattr(value, attribute, None) == candidate for value in iterator):
        return candidate
    return None


@dataclass(slots=True)
class _DictLiteralMetadata:
    """维护 dict value 的 clean callable 候选与最终 legacy 字段。"""

    allows_direct_callable: bool
    value_list_element_callable_abi: str | None
    value_tuple_element_callable_abis: object | None
    value_tuple_element_list_element_callable_abis: object | None
    value_tuple_element_tuple_element_callable_abis: object | None
    value_tuple_element_dict_value_callable_abis: object | None
    value_callable_abi: str | None = None

    def allows_clean_lowering(self, value_storage_abi: CallableStorageAbi | None) -> bool:
        """判断 value expression 是否可在 clean callable context 中降低。"""

        return (
            value_storage_abi is not None
            and value_storage_abi.has_clean_callable()
        ) or self.allows_direct_callable or any(
            candidate is not None
            for candidate in (
                self.value_tuple_element_callable_abis,
                self.value_tuple_element_list_element_callable_abis,
                self.value_tuple_element_tuple_element_callable_abis,
                self.value_tuple_element_dict_value_callable_abis,
                self.value_list_element_callable_abi,
            )
        )

    def as_legacy_fields(self) -> dict[str, object | None]:
        """返回 MIR/codegen 仍消费的稳定 metadata 字段名。"""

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
class _ListLiteralMetadata:
    """维护 list element 的递归 clean callable 候选与最终字段。"""

    allows_direct_callable: bool
    element_list_element_callable_abi: str | None
    element_tuple_element_callable_abis: object | None
    element_tuple_element_list_element_callable_abis: object | None
    element_tuple_element_tuple_element_callable_abis: object | None
    element_tuple_element_dict_value_callable_abis: object | None
    element_dict_value_callable_abi: str | None
    element_dict_value_list_element_callable_abi: str | None
    element_dict_value_tuple_element_callable_abis: object | None
    element_dict_value_tuple_element_list_element_callable_abis: object | None
    element_dict_value_tuple_element_tuple_element_callable_abis: object | None
    element_dict_value_tuple_element_dict_value_callable_abis: object | None
    element_callable_abi: str | None = None

    def allows_clean_lowering(
        self,
        element_storage_abi: CallableStorageAbi | None,
    ) -> bool:
        """判断 element expression 是否可在 clean callable context 中降低。"""

        return (
            element_storage_abi is not None
            and element_storage_abi.has_clean_callable()
        ) or self.allows_direct_callable or any(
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

    def as_legacy_fields(self) -> dict[str, object | None]:
        """返回 MIR/codegen 仍消费的稳定 metadata 字段名。"""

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


class ConstructorExpressionLoweringMixin:
    """降低会分配 MIR value 的容器、引用和对象构造表达式。"""

    def _lower_constructor_expr(
        self,
        expr: HirExpression,
    ) -> tuple[MirVar, HirType | None] | None:
        """把 constructor-like HIR 节点分派到对应 lowering 路径。"""

        if isinstance(expr, HirTupleLiteral):
            return self._lower_tuple_literal(expr)
        if isinstance(expr, HirListLiteral):
            return self._lower_list_literal(expr)
        if isinstance(expr, HirDictLiteral):
            return self._lower_dict_literal(expr)
        if isinstance(expr, HirSetLiteral):
            return self._lower_set_literal(expr)
        if isinstance(expr, HirArrayConsExpr):
            return self._lower_array_constructor(expr)
        if isinstance(expr, HirVariantConsExpr):
            return self._lower_variant_constructor(expr)
        if isinstance(expr, HirRefExpr):
            return self._lower_ref_constructor(expr)
        if isinstance(expr, HirCrefExpr):
            return self._lower_cref_constructor(expr)
        if isinstance(expr, HirCrefLoadExpr):
            return self._lower_cref_load(expr)
        if isinstance(expr, HirVrefExpr):
            return self._lower_vref_constructor(expr)
        if isinstance(expr, HirUnsafeCastExpr):
            return self._lower_unsafe_cast(expr)
        if isinstance(expr, HirNewExpr):
            return self._lower_new_expr(expr)
        return None

    def _lower_list_literal(
        self,
        expr: HirListLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """降低 list literal，并在发出 LIST_NEW 前固定递归 callable metadata。"""

        list_type = self._canonical_type(expr.resolved_type)
        expected_stack = getattr(self, "_expected_clean_container_type_stack", [])
        expected_type = self._canonical_type(expected_stack[-1]) if expected_stack else None
        if isinstance(expected_type, HirListType) and repr(expected_type) == repr(list_type):
            list_type = expected_type
        if not isinstance(list_type, HirListType):
            raise TypeError(f"Expected list type, got {list_type}")
        values: list[MirVar] = []
        force_legacy_callable = self._force_legacy_callable_value_active()
        list_storage_abi = (
            self._literal_callable_storage_abi(expr, list_type)
            if not force_legacy_callable
            else None
        )
        element_storage_abi = self._list_element_callable_storage_abi(
            None,
            list_storage_abi,
        )

        # 1. 静态 element type 与 literal 形态共同确定 clean ABI 候选。
        metadata = self._build_list_literal_metadata(
            expr,
            list_type,
            force_legacy_callable=force_legacy_callable,
        )

        # 2. 所有元素必须在相同候选 context 中按源码顺序 lowering。
        for element in expr.elements:
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=list_type.inner,
                allow_clean_callable=metadata.allows_clean_lowering(element_storage_abi),
            )
            values.append(element_var)

        # 3. 实际 MIR values 达成共识后，稳定字段随 LIST_NEW 一次性发出。
        self._reconcile_list_literal_metadata(metadata, values, list_type)
        list_metadata = self._project_list_element_callable_metadata(
            None,
            list_storage_abi,
        )
        list_metadata = self._merge_callable_storage_metadata(
            list_metadata,
            metadata.as_legacy_fields(),
        )
        list_var = self._current_func.new_var("list")
        list_var.type = expr.resolved_type
        list_var.callable_storage_abi = list_storage_abi
        self._apply_projected_callable_storage_metadata(
            list_var,
            list_type,
            list_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_NEW,
                dest=list_var,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": list_type.inner,
                        "values": values,
                        **list_metadata,
                        "callable_storage_abi": list_storage_abi,
                    },
                ),
            )
        )
        list_var._list_owned = True
        return list_var, expr.resolved_type

    def _lower_dict_literal(
        self,
        expr: HirDictLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """降低 dict literal，并在发出 DICT_NEW 前固定 value callable metadata。"""

        dict_type = self._canonical_type(expr.resolved_type)
        expected_stack = getattr(self, "_expected_clean_container_type_stack", [])
        expected_type = self._canonical_type(expected_stack[-1]) if expected_stack else None
        if isinstance(expected_type, HirDictType) and repr(expected_type) == repr(dict_type):
            dict_type = expected_type
        if not isinstance(dict_type, HirDictType):
            raise TypeError(f"Expected dict type, got {dict_type}")
        entries: list[tuple[MirVar, MirVar]] = []
        force_legacy_callable = self._force_legacy_callable_value_active()
        expected_storage_abi = (
            self._literal_callable_storage_abi(expr, dict_type)
            if not force_legacy_callable
            else None
        )
        expected_value_storage_abi = self._dict_value_callable_storage_abi(
            None,
            expected_storage_abi,
        )

        # 1. 先依据静态 value type 与 literal 形态确定允许的 clean ABI 候选。
        metadata = self._build_dict_literal_metadata(
            expr,
            dict_type,
            force_legacy_callable=force_legacy_callable,
        )

        # 2. key 禁止 callable context；value 必须在候选允许的 context 中依次 lowering。
        for key, value in expr.entries:
            key_var, _ = self._lower_expr_with_callable_abi_context(
                key,
                expected_type=dict_type.key,
                allow_clean_callable=False,
            )
            value_var, _ = self._lower_expr_with_callable_abi_context(
                value,
                expected_type=dict_type.value,
                allow_clean_callable=metadata.allows_clean_lowering(
                    expected_value_storage_abi
                ),
            )
            entries.append((key_var, value_var))

        # 3. 用实际 MIR values 校验共识，再把稳定字段附加到 DICT_NEW。
        self._reconcile_dict_literal_metadata(metadata, entries, dict_type)
        dict_storage_abi = (
            self._literal_callable_storage_abi(expr, dict_type)
            if not force_legacy_callable
            else None
        )
        dict_metadata = self._project_dict_value_callable_metadata(
            None,
            dict_storage_abi,
        )
        dict_metadata = self._merge_callable_storage_metadata(
            dict_metadata,
            metadata.as_legacy_fields(),
        )
        dict_var = self._current_func.new_var("dict")
        dict_var.type = expr.resolved_type
        dict_var.callable_storage_abi = dict_storage_abi
        self._apply_projected_callable_storage_metadata(
            dict_var,
            dict_type,
            dict_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_NEW,
                dest=dict_var,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "key_type": dict_type.key,
                        "value_type": dict_type.value,
                        "entries": entries,
                        **dict_metadata,
                        "callable_storage_abi": dict_storage_abi,
                    },
                ),
            )
        )
        dict_var._dict_owned = True
        return dict_var, expr.resolved_type

    def _build_dict_literal_metadata(
        self,
        expr: HirDictLiteral,
        dict_type: HirDictType,
        *,
        force_legacy_callable: bool,
    ) -> _DictLiteralMetadata:
        """从静态 value type 建立候选，并按 literal 实际形态裁剪。"""

        metadata = _DictLiteralMetadata(
            allows_direct_callable=(
                not force_legacy_callable
                and isinstance(self._canonical_type(dict_type.value), HirFuncType)
            ),
            value_list_element_callable_abi=(
                None
                if force_legacy_callable
                else self._dict_value_list_elem_callable_abi_for_clean_signature(dict_type)
            ),
            value_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_callable_abis_for_clean_signature(dict_type)
            ),
            value_tuple_element_list_element_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                    dict_type
                )
            ),
            value_tuple_element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                    dict_type
                )
            ),
            value_tuple_element_dict_value_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                    dict_type
                )
            ),
        )
        if not expr.entries:
            return metadata

        if (
            metadata.value_tuple_element_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_callable_abis = None
        if (
            metadata.value_tuple_element_list_element_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_list_elem_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_list_element_callable_abis = None
        if (
            metadata.value_tuple_element_tuple_element_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_tuple_element_callable_abis = None
        if (
            metadata.value_tuple_element_dict_value_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_dict_value_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_dict_value_callable_abis = None
        return metadata

    def _reconcile_dict_literal_metadata(
        self,
        metadata: _DictLiteralMetadata,
        entries: list[tuple[MirVar, MirVar]],
        dict_type: HirDictType,
    ) -> None:
        """用已降低 value 的实际 metadata 完成共识推导并撤销不兼容候选。"""

        values = [value for _, value in entries]
        if metadata.allows_direct_callable and (
            not values
            or all(getattr(value, "callable_abi", None) == "clean" for value in values)
        ):
            metadata.value_callable_abi = "clean"
        if metadata.value_tuple_element_callable_abis is None and values:
            metadata.value_tuple_element_callable_abis = _shared_non_none_attribute(
                values,
                "tuple_elem_callable_abis",
            )
        if metadata.value_tuple_element_list_element_callable_abis is None and values:
            metadata.value_tuple_element_list_element_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_list_elem_callable_abis",
                )
            )
        if metadata.value_tuple_element_tuple_element_callable_abis is None and values:
            metadata.value_tuple_element_tuple_element_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_tuple_elem_callable_abis",
                )
            )
        if metadata.value_tuple_element_dict_value_callable_abis is None and values:
            metadata.value_tuple_element_dict_value_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_dict_value_callable_abis",
                )
            )
        if (
            metadata.value_list_element_callable_abi is not None
            and values
            and not all(
                self._value_matches_dict_value_list_callable_abi(
                    value,
                    dict_type.value,
                )
                for value in values
            )
        ):
            metadata.value_list_element_callable_abi = None

    def _build_list_literal_metadata(
        self,
        expr: HirListLiteral,
        list_type: HirListType,
        *,
        force_legacy_callable: bool,
    ) -> _ListLiteralMetadata:
        """从静态 element type 建立候选，并按 literal 实际形态裁剪。"""

        metadata = _ListLiteralMetadata(
            allows_direct_callable=(
                not force_legacy_callable
                and isinstance(self._canonical_type(list_type.inner), HirFuncType)
            ),
            element_list_element_callable_abi=(
                None
                if force_legacy_callable
                else self._list_elem_list_elem_callable_abi_for_clean_signature(list_type)
            ),
            element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_callable_abis_for_clean_signature(list_type)
            ),
            element_tuple_element_list_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_tuple_element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_tuple_element_dict_value_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_callable_abi=(
                None
                if force_legacy_callable
                else (
                    self._dict_value_callable_abi_for_clean_signature(list_type.inner)
                    if isinstance(self._canonical_type(list_type.inner), HirDictType)
                    else None
                )
            ),
            element_dict_value_list_element_callable_abi=(
                None
                if force_legacy_callable
                else self._list_elem_dict_value_callable_abi_for_clean_signature(list_type)
            ),
            element_dict_value_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_callable_abis_for_clean_signature(list_type)
            ),
            element_dict_value_tuple_element_list_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_tuple_element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
                    list_type
                )
            ),
            element_dict_value_tuple_element_dict_value_callable_abis=(
                None
                if force_legacy_callable
                else self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
                    list_type
                )
            ),
        )
        if not expr.elements:
            return metadata

        inner_dict_type = self._canonical_type(list_type.inner)
        if (
            metadata.element_dict_value_tuple_element_list_element_callable_abis
            is not None
            and isinstance(inner_dict_type, HirDictType)
            and not all(
                isinstance(element, HirDictLiteral)
                and self._dict_literal_values_support_clean_tuple_list_elem_callable_abis(
                    element,
                    inner_dict_type,
                )
                for element in expr.elements
            )
        ):
            metadata.element_dict_value_tuple_element_list_element_callable_abis = None
        if (
            metadata.element_dict_value_tuple_element_tuple_element_callable_abis
            is not None
            and isinstance(inner_dict_type, HirDictType)
            and not all(
                isinstance(element, HirDictLiteral)
                and self._dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
                    element,
                    inner_dict_type,
                )
                for element in expr.elements
            )
        ):
            metadata.element_dict_value_tuple_element_tuple_element_callable_abis = None
        if (
            metadata.element_dict_value_tuple_element_dict_value_callable_abis is not None
            and isinstance(inner_dict_type, HirDictType)
            and not all(
                isinstance(element, HirDictLiteral)
                and self._dict_literal_values_support_clean_tuple_dict_value_callable_abis(
                    element,
                    inner_dict_type,
                )
                for element in expr.elements
            )
        ):
            metadata.element_dict_value_tuple_element_dict_value_callable_abis = None
        if (
            metadata.element_tuple_element_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_callable_abis = None
        if (
            metadata.element_tuple_element_list_element_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_list_elem_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_list_element_callable_abis = None
        if (
            metadata.element_tuple_element_tuple_element_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_tuple_element_callable_abis = None
        if (
            metadata.element_tuple_element_dict_value_callable_abis is not None
            and not self._list_literal_elements_support_clean_tuple_dict_value_callable_abis(
                expr,
                list_type,
            )
        ):
            metadata.element_tuple_element_dict_value_callable_abis = None
        return metadata

    def _reconcile_list_literal_metadata(
        self,
        metadata: _ListLiteralMetadata,
        values: list[MirVar],
        list_type: HirListType,
    ) -> None:
        """用已降低 element 的实际 metadata 完成共识推导并撤销不兼容候选。"""

        if metadata.allows_direct_callable and (
            not values
            or all(getattr(value, "callable_abi", None) == "clean" for value in values)
        ):
            metadata.element_callable_abi = "clean"
        if metadata.element_tuple_element_callable_abis is None and values:
            metadata.element_tuple_element_callable_abis = _shared_non_none_attribute(
                values,
                "tuple_elem_callable_abis",
            )
        if metadata.element_tuple_element_list_element_callable_abis is None and values:
            metadata.element_tuple_element_list_element_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_list_elem_callable_abis",
                )
            )
        if metadata.element_tuple_element_tuple_element_callable_abis is None and values:
            metadata.element_tuple_element_tuple_element_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_tuple_elem_callable_abis",
                )
            )
        if metadata.element_tuple_element_dict_value_callable_abis is None and values:
            metadata.element_tuple_element_dict_value_callable_abis = (
                _shared_non_none_attribute(
                    values,
                    "tuple_elem_dict_value_callable_abis",
                )
            )
        if (
            metadata.element_list_element_callable_abi is not None
            and values
            and not all(
                self._list_value_matches_elem_list_callable_abi(value, list_type.inner)
                for value in values
            )
        ):
            metadata.element_list_element_callable_abi = None
        if (
            metadata.element_dict_value_callable_abi is not None
            and values
            and not all(
                getattr(value, "dict_value_callable_abi", None) == "clean"
                for value in values
            )
        ):
            metadata.element_dict_value_callable_abi = None
        if (
            metadata.element_dict_value_list_element_callable_abi is not None
            and values
            and not all(
                self._value_matches_dict_value_list_callable_abi(value, list_type.inner)
                for value in values
            )
        ):
            metadata.element_dict_value_list_element_callable_abi = None
        nested_tuple_fields = (
            (
                "element_dict_value_tuple_element_callable_abis",
                "dict_value_tuple_elem_callable_abis",
            ),
            (
                "element_dict_value_tuple_element_list_element_callable_abis",
                "dict_value_tuple_elem_list_elem_callable_abis",
            ),
            (
                "element_dict_value_tuple_element_tuple_element_callable_abis",
                "dict_value_tuple_elem_tuple_elem_callable_abis",
            ),
            (
                "element_dict_value_tuple_element_dict_value_callable_abis",
                "dict_value_tuple_elem_dict_value_callable_abis",
            ),
        )
        for metadata_field, value_attribute in nested_tuple_fields:
            candidate = getattr(metadata, metadata_field)
            if candidate is not None and values and not all(
                getattr(value, value_attribute, None) == candidate for value in values
            ):
                setattr(metadata, metadata_field, None)

    def _lower_tuple_literal(
        self,
        expr: HirTupleLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """降低 tuple literal，并按元素位置传播递归 callable metadata。"""

        mir_function = self._current_func
        tuple_type = self._canonical_type(expr.resolved_type)
        expected_stack = getattr(self, "_expected_clean_container_type_stack", [])
        expected_type = self._canonical_type(expected_stack[-1]) if expected_stack else None
        if isinstance(expected_type, HirTupleType) and repr(expected_type) == repr(tuple_type):
            tuple_type = expected_type
        force_legacy_callable = self._force_legacy_callable_value_active()

        # 1. 从静态 tuple type 投影各层 callable ABI，再用 literal 实际形态收窄。
        tuple_element_callable_abis = (
            self._tuple_literal_callable_abis(expr, tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_list_element_callable_abis = (
            self._tuple_type_list_elem_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_tuple_element_callable_abis = (
            self._tuple_type_tuple_elem_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_dict_value_callable_abis = (
            self._tuple_type_dict_value_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_ref_inner_callable_abis = (
            self._tuple_type_ref_inner_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        expected_tuple_stack = getattr(self, "_expected_tuple_elem_callable_abis_stack", [])
        if expected_tuple_stack and not force_legacy_callable:
            expected_tuple_abis = expected_tuple_stack[-1]
            if self._tuple_literal_supports_clean_callable_abis(
                expr,
                tuple_type,
                expected_tuple_abis,
            ):
                tuple_element_callable_abis = expected_tuple_abis
            else:
                tuple_element_callable_abis = None
        if (
            tuple_element_list_element_callable_abis is not None
            and not self._tuple_literal_supports_clean_list_elem_callable_abis(
                expr,
                tuple_type,
                tuple_element_list_element_callable_abis,
            )
        ):
            tuple_element_list_element_callable_abis = None
        if (
            tuple_element_tuple_element_callable_abis is not None
            and not self._tuple_literal_supports_clean_tuple_elem_callable_abis(
                expr,
                tuple_type,
                tuple_element_tuple_element_callable_abis,
            )
        ):
            tuple_element_tuple_element_callable_abis = None
        if (
            tuple_element_dict_value_callable_abis is not None
            and not self._tuple_literal_supports_clean_dict_value_callable_abis(
                expr,
                tuple_type,
                tuple_element_dict_value_callable_abis,
            )
        ):
            tuple_element_dict_value_callable_abis = None

        tuple_storage_abi = (
            self._literal_callable_storage_abi(expr, tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_metadata = self._merge_callable_storage_metadata(
            project_callable_storage_fields_for_abi(tuple_storage_abi),
            {
                "tuple_elem_callable_abis": tuple_element_callable_abis,
                "tuple_elem_list_elem_callable_abis": (
                    tuple_element_list_element_callable_abis
                ),
                "tuple_elem_tuple_elem_callable_abis": (
                    tuple_element_tuple_element_callable_abis
                ),
                "tuple_elem_dict_value_callable_abis": (
                    tuple_element_dict_value_callable_abis
                ),
                "tuple_elem_ref_inner_callable_abis": (
                    tuple_element_ref_inner_callable_abis
                ),
            },
        )
        tuple_element_callable_abis = tuple_metadata.get("tuple_elem_callable_abis")
        tuple_element_list_element_callable_abis = tuple_metadata.get(
            "tuple_elem_list_elem_callable_abis"
        )
        tuple_element_tuple_element_callable_abis = tuple_metadata.get(
            "tuple_elem_tuple_elem_callable_abis"
        )
        tuple_element_dict_value_callable_abis = tuple_metadata.get(
            "tuple_elem_dict_value_callable_abis"
        )
        tuple_element_ref_inner_callable_abis = tuple_metadata.get(
            "tuple_elem_ref_inner_callable_abis"
        )

        # 2. tuple 本体是 address value；需要析构的元素由该临时值承担所有权。
        tuple_var = mir_function.new_var("tuple")
        tuple_var.type = expr.resolved_type
        tuple_var.callable_storage_abi = tuple_storage_abi
        self._apply_projected_callable_storage_metadata(
            tuple_var,
            tuple_type,
            tuple_metadata,
        )
        tuple_var._address_value = True
        if self._tuple_needs_cleanup(expr.resolved_type):
            tuple_var._tuple_env_owned = True
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=tuple_var)
        )

        # 3. 每个元素在对应 ABI context 中 lowering，再写入稳定的 tuple field。
        element_types = (
            expr.resolved_type.elements
            if isinstance(expr.resolved_type, HirTupleType)
            else []
        )
        for index, element in enumerate(expr.elements):
            element_type = (
                element_types[index]
                if index < len(element_types)
                else getattr(element, "resolved_type", None)
            )
            element_storage_abi = self._tuple_child_callable_storage_abi(
                tuple_storage_abi,
                index,
            )
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=element_type,
                allow_clean_callable=(
                    element_storage_abi is not None
                    and element_storage_abi.has_clean_callable()
                )
                or (
                    tuple_element_callable_abis is not None
                    and index < len(tuple_element_callable_abis)
                    and tuple_element_callable_abis[index] == "clean"
                )
                or (
                    tuple_element_list_element_callable_abis is not None
                    and index < len(tuple_element_list_element_callable_abis)
                    and tuple_element_list_element_callable_abis[index] == "clean"
                )
                or (
                    tuple_element_tuple_element_callable_abis is not None
                    and index < len(tuple_element_tuple_element_callable_abis)
                    and tuple_element_tuple_element_callable_abis[index] is not None
                )
                or (
                    tuple_element_dict_value_callable_abis is not None
                    and index < len(tuple_element_dict_value_callable_abis)
                    and tuple_element_dict_value_callable_abis[index] == "clean"
                )
                or (
                    tuple_element_ref_inner_callable_abis is not None
                    and index < len(tuple_element_ref_inner_callable_abis)
                    and tuple_element_ref_inner_callable_abis[index] == "clean"
                ),
            )
            element_address = self._current_func.new_var("tup_gep")
            element_address.type = element_type
            element_address.callable_storage_abi = element_storage_abi
            element_metadata = self._project_tuple_element_callable_metadata(
                tuple_var,
                index,
                tuple_storage_abi,
            )
            self._apply_projected_callable_storage_metadata(
                element_address,
                element_type,
                element_metadata,
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=element_address,
                    lhs=MirOperand(kind="var", value=tuple_var),
                    rhs=MirOperand(kind="const", value=index),
                )
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=element_var),
                    rhs=MirOperand(kind="var", value=element_address),
                )
            )
        return tuple_var, expr.resolved_type

    def _lower_set_literal(
        self,
        expr: HirSetLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """降低 set literal，并把元素 callable ABI 固化到容器 metadata。"""

        set_type = self._canonical_type(expr.resolved_type)
        expected_stack = getattr(self, "_expected_clean_container_type_stack", [])
        expected_type = self._canonical_type(expected_stack[-1]) if expected_stack else None
        if isinstance(expected_type, HirSetType) and repr(expected_type) == repr(set_type):
            set_type = expected_type
        if not isinstance(set_type, HirSetType):
            raise TypeError(f"Expected set type, got {set_type}")

        element_callable_abi = self._set_elem_callable_abi_for_clean_signature(set_type)
        set_storage_abi = (
            self._literal_callable_storage_abi(expr, set_type)
            if not self._force_legacy_callable_value_active()
            else None
        )
        element_storage_abi = self._set_element_callable_storage_abi(
            None,
            set_storage_abi,
        )
        values: list[MirVar] = []
        for element in expr.elements:
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=set_type.inner,
                allow_clean_callable=(
                    element_callable_abi == "clean" or element_storage_abi is not None
                ),
            )
            values.append(element_var)

        set_var = self._current_func.new_var("set")
        set_var.type = expr.resolved_type
        set_var.callable_storage_abi = set_storage_abi
        set_metadata = self._project_set_element_callable_metadata(None, set_storage_abi)
        set_metadata = self._merge_callable_storage_metadata(
            set_metadata,
            {
                "elem_callable_abi": element_callable_abi,
                "elem_list_elem_callable_abi": None,
                "elem_tuple_elem_callable_abis": None,
                "elem_tuple_elem_list_elem_callable_abis": None,
                "elem_tuple_elem_tuple_elem_callable_abis": None,
                "elem_tuple_elem_dict_value_callable_abis": None,
                "elem_dict_value_callable_abi": None,
                "elem_dict_value_list_elem_callable_abi": None,
                "elem_dict_value_tuple_elem_callable_abis": None,
                "elem_dict_value_tuple_elem_list_elem_callable_abis": None,
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis": None,
                "elem_dict_value_tuple_elem_dict_value_callable_abis": None,
            },
        )
        self._apply_projected_callable_storage_metadata(set_var, set_type, set_metadata)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.SET_NEW,
                dest=set_var,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": set_type.inner,
                        "values": values,
                        **set_metadata,
                        "callable_storage_abi": set_storage_abi,
                    },
                ),
            )
        )
        set_var._set_owned = True
        return set_var, expr.resolved_type

    def _lower_array_constructor(
        self,
        expr: HirArrayConsExpr,
    ) -> tuple[MirVar, HirType | None]:
        """构造固定长度数组并为每个元素传播 callable storage metadata。"""

        mir_function = self._current_func
        array_type = self._canonical_type(expr.resolved_type)
        array_storage_abi = self._callable_storage_abi_for_clean_signature(array_type)
        force_legacy_callable = self._force_legacy_callable_value_active()
        allow_clean_element = (
            not force_legacy_callable
            and self._type_can_use_clean_callable_storage_context(expr.element_type)
        )

        # 1. 先建立数组地址及整体 ABI；元素地址必须从该 ABI 投影，不能单独猜测。
        array_var = mir_function.new_var("array")
        array_var.type = expr.resolved_type
        array_var.callable_storage_abi = (
            None if force_legacy_callable else array_storage_abi
        )
        array_var._address_value = True
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=array_var)
        )

        # 2. 显式元素沿用表达式 lowering；默认初始化则按静态长度生成零值。
        for index, element in enumerate(expr.elements):
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=expr.element_type,
                allow_clean_callable=allow_clean_element,
            )
            self._emit_array_element_store(
                array_var,
                expr.element_type,
                index,
                element_var,
            )
        if expr.default_initialized:
            for index in range(self._array_size(expr.resolved_type)):
                element_var = self._zero_value(mir_function, expr.element_type)
                self._emit_array_element_store(
                    array_var,
                    expr.element_type,
                    index,
                    element_var,
                )
        return array_var, expr.resolved_type

    def _emit_array_element_store(
        self,
        array_var: MirVar,
        element_type: HirType,
        index: int,
        element_var: MirVar,
    ) -> None:
        """向数组元素地址写值，并保持地址侧 callable metadata 与数组一致。"""

        element_address = self._current_func.new_var("arr_gep")
        element_address.type = element_type
        self._apply_array_element_callable_storage_metadata(
            element_address,
            element_type,
            array_var,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=element_address,
                lhs=MirOperand(kind="var", value=array_var),
                rhs=MirOperand(kind="const", value=index),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=element_var),
                rhs=MirOperand(kind="var", value=element_address),
            )
        )

    def _lower_variant_constructor(
        self,
        expr: HirVariantConsExpr,
    ) -> tuple[MirVar, HirType | None]:
        """把已选择的 variant case 封装为 MIR value。"""

        value_var, _ = self._lower_expr(expr.value)
        variant_var = self._current_func.new_var("variant")
        variant_var.type = expr.resolved_type
        if self._class_name_from_type(expr.value.resolved_type) is not None:
            self._discard_class_cleanup_for_var(value_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=variant_var,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": expr.variant_type,
                        "selected_index": expr.selected_index,
                        "value_type": expr.value.resolved_type,
                        "callable_storage_abi": getattr(
                            value_var,
                            "callable_storage_abi",
                            None,
                        ),
                        "callable_abi": getattr(value_var, "callable_abi", None),
                        "tuple_elem_callable_abis": getattr(
                            value_var,
                            "tuple_elem_callable_abis",
                            None,
                        ),
                        "tuple_elem_tuple_elem_callable_abis": getattr(
                            value_var,
                            "tuple_elem_tuple_elem_callable_abis",
                            None,
                        ),
                    },
                ),
            )
        )
        self._mark_clean_callable_storage_abi(variant_var, expr.resolved_type)
        return variant_var, expr.resolved_type

    def _lower_ref_constructor(
        self,
        expr: HirRefExpr,
    ) -> tuple[MirVar, HirType | None]:
        """构造可写引用，并按期望 base class 调整地址。"""

        address = self._lower_lvalue_addr(expr.target)
        address = self._adjust_reference_base_addr(
            address,
            getattr(expr.target, "resolved_type", None),
            getattr(expr, "_expected_ref_type", None),
        )
        return self._ref_like_address_value(address, expr.resolved_type), expr.resolved_type

    def _lower_cref_constructor(
        self,
        expr: HirCrefExpr,
    ) -> tuple[MirVar, HirType | None]:
        """构造只读引用，并按期望 base class 调整地址。"""

        address = self._lower_lvalue_addr(expr.target)
        address = self._adjust_reference_base_addr(
            address,
            getattr(expr.target, "resolved_type", None),
            getattr(expr, "_expected_cref_type", None) or expr.resolved_type,
        )
        return self._ref_like_address_value(address, expr.resolved_type), expr.resolved_type

    def _lower_cref_load(
        self,
        expr: HirCrefLoadExpr,
    ) -> tuple[MirVar, HirType | None]:
        """从只读引用加载值并传播其内部 callable ABI。"""

        reference_var, _ = self._lower_expr(expr.source)
        value_var = self._current_func.new_var("cref_load")
        value_var.type = expr.resolved_type
        self._apply_ref_inner_callable_storage_abi(
            value_var,
            expr.resolved_type,
            reference_var,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=reference_var),
            )
        )
        return value_var, expr.resolved_type

    def _lower_vref_constructor(
        self,
        expr: HirVrefExpr,
    ) -> tuple[MirVar, HirType | None]:
        """按 owned result、现有 slot、普通表达式的优先级构造 vref。"""

        target_expr = expr.target

        # 1. type-object constructor 的 owned result 必须先走闭合 ABI table。
        if getattr(expr, "_type_object_owned_result_vref", False) and isinstance(
            target_expr,
            HirCall,
        ):
            return self._lower_owned_type_object_vref(expr, target_expr)

        # 2. 名称引用优先复用已有 address slot，避免把 class value 再复制一次。
        if isinstance(target_expr, HirNameRef):
            object_var = self._var_map.get(target_expr.name)
            if object_var:
                actual_type = target_expr.resolved_type
                if isinstance(actual_type, HirRefType):
                    actual_type = actual_type.inner
                return self._emit_vref_construct(expr, object_var, actual_type)

        # 3. 其他表达式先正常 lowering，再用表达式的静态实际类型建立 witness。
        object_var, _ = self._lower_expr(target_expr)
        return self._emit_vref_construct(
            expr,
            object_var,
            target_expr.resolved_type,
        )

    def _lower_owned_type_object_vref(
        self,
        expr: HirVrefExpr,
        target_call: HirCall,
    ) -> tuple[MirVar, HirType | None]:
        """通过闭合 constructor table 构造由 vref 持有的动态对象。"""

        cases = getattr(target_call, "_interface_type_object_constructor_cases", None) or []
        target_name = getattr(
            target_call,
            "_interface_type_object_constructor_target_name",
            None,
        )
        type_object_value, _ = self._lower_expr(target_call.callee)
        table_symbol = None
        if target_name is not None:
            table_symbol = self._register_type_object_constructor_table(
                target_name=target_name,
                cases=cases,
            )
            target_call._interface_type_object_constructor_table_symbol = table_symbol
        if not self._can_emit_interface_type_object_constructor_table_call(
            target_call,
            cases,
            table_symbol,
            owned_result=True,
        ):
            target_label = target_name or "interface"
            raise TypeError(
                f"vref[{target_label}](type-object constructor call) cannot be lowered to "
                "the required closed ABI constructor table: all possible actual constructors "
                "must share the same normalized closed argument list; multi-actual default "
                "arguments are supported only when every default is the same literal at the "
                "same ABI position; constructors that require the legacy explicit "
                "exception-state ABI are not supported on this owned-result vref path"
            )
        owned_slot, _ = self._emit_interface_type_object_owned_constructor_local(
            target_call,
            type_object_value,
            cases,
            table_symbol,
            target_call.resolved_type,
        )
        vref_var = self._current_func.new_var("vref")
        vref_var.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_VREF,
                dest=vref_var,
                lhs=MirOperand(kind="var", value=owned_slot),
                rhs=MirOperand(
                    kind="const",
                    value={"target_type": expr.target_type},
                ),
            )
        )
        return vref_var, expr.resolved_type

    def _emit_vref_construct(
        self,
        expr: HirVrefExpr,
        object_var: MirVar,
        actual_type: HirType | None,
    ) -> tuple[MirVar, HirType | None]:
        """发出普通 vref 构造指令并记录实际 witness 类型。"""

        vref_var = self._current_func.new_var("vref")
        vref_var.type = expr.resolved_type
        vref_var.vref_actual_type = actual_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VREF_CONSTRUCT,
                dest=vref_var,
                lhs=MirOperand(kind="var", value=object_var),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "target_type": expr.target_type,
                        "actual_type": actual_type,
                    },
                ),
            )
        )
        return vref_var, expr.resolved_type

    def _lower_unsafe_cast(
        self,
        expr: HirUnsafeCastExpr,
    ) -> tuple[MirVar, HirType | None]:
        """降低已由 HIR 验证的 unsafe cast；vref 需要显式提取对象地址。"""

        source_var, _ = self._lower_expr(expr.value)
        if isinstance(getattr(expr.value, "resolved_type", None), HirVrefType):
            result_var = self._current_func.new_var("vref_obj")
            result_var.type = expr.resolved_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=result_var,
                    lhs=MirOperand(kind="var", value=source_var),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "extract_object": True,
                            "target_type": expr.target_type,
                            "target_type_ids": self._vref_unsafe_cast_type_ids(
                                expr.target_type.inner
                            ),
                        },
                    ),
                )
            )
            return result_var, expr.resolved_type
        source_var.type = expr.resolved_type
        return source_var, expr.resolved_type

    def _literal_callable_storage_abi(
        self,
        expr: HirExpression,
        typ: HirType | None,
    ) -> CallableStorageAbi | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            return (
                CallableStorageAbi.callable()
                if self._expr_lowers_to_clean_callable(expr)
                else None
            )
        if isinstance(expr, HirNameRef):
            source = self._var_map.get(expr.name)
            source_abi = getattr(source, "callable_storage_abi", None)
            expected = self._callable_storage_abi_for_clean_signature(typ)
            if (
                source_abi is not None
                and expected is not None
                and source_abi.describe() == expected.describe()
            ):
                return source_abi
            return None
        if isinstance(typ, (HirRefType, HirCrefType)):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None or not isinstance(expr, (HirRefExpr, HirCrefExpr)):
                return None
            child = self._literal_callable_storage_abi(expr.target, typ.inner)
            if child is None or child.describe() != expected_child.describe():
                return None
            return CallableStorageAbi.ref(child)
        if isinstance(typ, HirTupleType):
            if not isinstance(expr, HirTupleLiteral):
                return None
            children: list[CallableStorageAbi | None] = []
            for index, elem_type in enumerate(typ.elements):
                expected_child = self._callable_storage_abi_for_clean_signature(elem_type)
                if expected_child is None:
                    children.append(None)
                    continue
                if index >= len(expr.elements):
                    return None
                child = self._literal_callable_storage_abi(expr.elements[index], elem_type)
                if child is None:
                    return None
                children.append(child)
            return (
                CallableStorageAbi.tuple(tuple(children))
                if any(child is not None for child in children)
                else None
            )
        if isinstance(typ, HirListType):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None:
                return None
            if not isinstance(expr, HirListLiteral):
                return None
            for element in expr.elements:
                child = self._literal_callable_storage_abi(element, typ.inner)
                if child is None or child.describe() != expected_child.describe():
                    return None
            return CallableStorageAbi.list(expected_child)
        if isinstance(typ, HirDictType):
            expected_value = self._callable_storage_abi_for_clean_signature(typ.value)
            if expected_value is None:
                return None
            if not isinstance(expr, HirDictLiteral):
                return None
            for _key, value in expr.entries:
                child = self._literal_callable_storage_abi(value, typ.value)
                if child is None or child.describe() != expected_value.describe():
                    return None
            return CallableStorageAbi.dict_value(expected_value)
        if isinstance(typ, HirSetType):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None:
                return None
            if not isinstance(expr, HirSetLiteral):
                return None
            for element in expr.elements:
                child = self._literal_callable_storage_abi(element, typ.inner)
                if child is None or child.describe() != expected_child.describe():
                    return None
            return CallableStorageAbi.set(expected_child)
        return None

    def _tuple_literal_supports_clean_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_callable_abis: tuple[str | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, abi in enumerate(tuple_elem_callable_abis):
            if abi != "clean":
                continue
            if index >= len(expr.elements):
                return False
            elem_type = tuple_type.elements[index] if index < len(tuple_type.elements) else None
            if not isinstance(self._canonical_type(elem_type), HirFuncType):
                return False
            if not self._expr_lowers_to_clean_callable(expr.elements[index]):
                return False
        return True

    def _tuple_literal_supports_clean_list_elem_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_list_elem_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, abi in enumerate(tuple_elem_list_elem_callable_abis):
            if abi != "clean":
                continue
            if index >= len(expr.elements):
                return False
            elem_type = self._canonical_type(tuple_type.elements[index] if index < len(tuple_type.elements) else None)
            if not (
                isinstance(elem_type, HirListType)
                and isinstance(self._canonical_type(elem_type.inner), HirFuncType)
            ):
                return False
            element = expr.elements[index]
            if isinstance(element, HirListLiteral):
                if not all(self._expr_lowers_to_clean_callable(item) for item in element.elements):
                    return False
                continue
            if isinstance(element, HirNameRef):
                source = self._var_map.get(element.name)
                if getattr(source, "list_elem_callable_abi", None) == "clean":
                    continue
            return False
        return True

    def _tuple_literal_supports_clean_tuple_elem_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_tuple_elem_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, inner_abis in enumerate(tuple_elem_tuple_elem_callable_abis):
            if inner_abis is None:
                continue
            if index >= len(expr.elements):
                return False
            elem_type = self._canonical_type(tuple_type.elements[index] if index < len(tuple_type.elements) else None)
            if not isinstance(elem_type, HirTupleType):
                return False
            element = expr.elements[index]
            if isinstance(element, HirTupleLiteral):
                if self._tuple_literal_supports_clean_callable_abis(element, elem_type, inner_abis):
                    continue
                return False
            if isinstance(element, HirNameRef):
                source = self._var_map.get(element.name)
                if getattr(source, "tuple_elem_callable_abis", None) == inner_abis:
                    continue
            return False
        return True

    def _tuple_literal_supports_clean_dict_value_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_dict_value_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, abi in enumerate(tuple_elem_dict_value_callable_abis):
            if abi != "clean":
                continue
            if index >= len(expr.elements):
                return False
            elem_type = self._canonical_type(tuple_type.elements[index] if index < len(tuple_type.elements) else None)
            if not (
                isinstance(elem_type, HirDictType)
                and (
                    self._dict_value_callable_abi_for_clean_signature(elem_type) == "clean"
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(elem_type) is not None
                )
            ):
                return False
            element = expr.elements[index]
            if isinstance(element, HirDictLiteral):
                if self._dict_value_callable_abi_for_clean_signature(elem_type) == "clean":
                    clean_values = all(self._expr_lowers_to_clean_callable(value) for _, value in element.entries)
                else:
                    clean_values = self._expr_is_clean_callable_dict_value(element)
                if not clean_values:
                    return False
                continue
            if isinstance(element, HirNameRef):
                source = self._var_map.get(element.name)
                if (
                    getattr(source, "dict_value_callable_abi", None) == "clean"
                    or getattr(source, "dict_value_list_elem_callable_abi", None) == "clean"
                    or getattr(source, "dict_value_tuple_elem_callable_abis", None) is not None
                    or getattr(source, "dict_value_tuple_elem_list_elem_callable_abis", None) is not None
                    or getattr(source, "dict_value_tuple_elem_tuple_elem_callable_abis", None) is not None
                    or getattr(source, "dict_value_tuple_elem_dict_value_callable_abis", None) is not None
                ):
                    continue
            return False
        return True

    def _list_literal_elements_support_clean_tuple_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_callable_abis_for_clean_signature(inner_type),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False

    def _list_literal_elements_support_clean_tuple_list_elem_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_list_elem_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_list_elem_callable_abis_for_clean_signature(inner_type),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_list_elem_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False

    def _list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_tuple_elem_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_tuple_elem_callable_abis_for_clean_signature(inner_type),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False

    def _list_literal_elements_support_clean_tuple_dict_value_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_dict_value_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_dict_value_callable_abis_for_clean_signature(inner_type),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_dict_value_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False

    def _dict_literal_values_support_clean_tuple_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_callable_abis_for_clean_signature(value_type),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False

    def _dict_literal_values_support_clean_tuple_list_elem_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_list_elem_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_list_elem_callable_abis_for_clean_signature(value_type),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_list_elem_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False

    def _dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_tuple_elem_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_tuple_elem_callable_abis_for_clean_signature(value_type),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_tuple_elem_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False

    def _dict_literal_values_support_clean_tuple_dict_value_callable_abis(
        self,
        expr: HirDictLiteral,
        dict_type,
    ) -> bool:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return False
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirTupleType):
            return all(
                isinstance(value, HirTupleLiteral)
                and self._tuple_literal_supports_clean_dict_value_callable_abis(
                    value,
                    value_type,
                    self._tuple_type_dict_value_callable_abis_for_clean_signature(value_type),
                )
                for _, value in expr.entries
            )
        if isinstance(value_type, HirListType):
            return all(
                isinstance(value, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_dict_value_callable_abis(
                    value,
                    value_type,
                )
                for _, value in expr.entries
            )
        return False

    def _adjust_reference_base_addr(self, addr: MirVar, actual_type, expected_ref_type) -> MirVar:
        expected_ref_type = self._canonical_type(expected_ref_type)
        if not isinstance(expected_ref_type, (HirRefType, HirCrefType)):
            return addr
        target_type = self._canonical_type(expected_ref_type.inner)
        actual_type = self._canonical_type(actual_type)
        if isinstance(actual_type, (HirRefType, HirCrefType)):
            actual_type = self._canonical_type(actual_type.inner)
        if not isinstance(actual_type, HirUnresolvedType) or not isinstance(target_type, HirUnresolvedType):
            return addr
        if actual_type.name == target_type.name:
            return addr
        actual_cls = self._classes.get(actual_type.name)
        if actual_cls is None:
            return addr
        offset = class_base_field_offset(actual_cls, target_type.name, self._classes)
        if offset is None or offset == 0:
            return addr
        base_addr = self._current_func.new_var("ref_base_addr")
        base_addr.type = target_type
        base_addr.type_hint = target_type.name
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CLASS_BASE_ADDR,
            dest=base_addr,
            lhs=MirOperand(kind="var", value=addr),
            rhs=MirOperand(kind="const", value={
                "actual_type": actual_type,
                "target_type": target_type,
                "field_offset": offset,
            }),
        ))
        return base_addr

    def _ref_like_address_value(self, addr: MirVar, ref_type) -> MirVar:
        result = self._current_func.new_var("ref_addr")
        result.type = ref_type
        if (
            isinstance(ref_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(ref_type.inner), HirFuncType)
            and getattr(addr, "callable_abi", None) == "clean"
        ):
            result.ref_inner_callable_abi = "clean"
        self._mark_ref_inner_clean_callable_storage_abi(result, ref_type)
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        zero = self._current_func.new_var("ref_zero")
        zero.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=zero,
            lhs=MirOperand(kind="const", value=0, type=int64_type),
            rhs=MirOperand(kind="const", value=0, type=int64_type),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.PTR_ADD,
            dest=result,
            lhs=MirOperand(kind="var", value=addr),
            rhs=MirOperand(kind="var", value=zero),
        ))
        return result

    def _vref_unsafe_cast_type_ids(self, target_inner_type) -> list[int]:
        target_inner_type = self._canonical_type(target_inner_type)
        if not isinstance(target_inner_type, HirUnresolvedType):
            return [self._type_id(target_inner_type)]
        target_name = target_inner_type.name
        ids = [self._type_id(target_inner_type)]
        for class_name in sorted(getattr(self, "_classes", {})):
            if class_name == target_name:
                continue
            if self._is_subclass_name(class_name, target_name):
                ids.append(self._type_id(HirUnresolvedType(name=class_name)))
        return ids
