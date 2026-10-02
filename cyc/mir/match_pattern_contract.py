"""MIR match pattern fragments 共享的强类型协作契约。"""

from __future__ import annotations

from typing import TYPE_CHECKING, NotRequired, Protocol, TypedDict, cast, overload

from cyc.hir.class_layout import ordered_class_field_types
from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirMatchCase,
    HirNameRef,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = [
    "ClassBaseAddressMetadata",
    "MatchPatternLoweringContext",
    "VariantMemberMetadata",
    "VariantTagMetadata",
    "VrefExtractMetadata",
    "VrefExtractTypeCheckMetadata",
    "VrefTypeCheckMetadata",
    "match_pattern_elements",
    "match_pattern_fields",
    "match_pattern_matches_arity",
    "match_pattern_rest_index",
    "match_pattern_rest_type",
    "required_pattern_expr",
    "required_pattern_field_name",
    "required_pattern_type",
    "resolved_class_field_types",
    "typed_tuple_pattern_fixed_element_indexes",
]


class VariantTagMetadata(TypedDict):
    """描述读取 variant tag 所需的 MIR metadata。"""

    variant_type: HirVariantType


class VariantMemberMetadata(TypedDict):
    """描述访问 variant member 所需的 MIR metadata。"""

    variant_type: HirVariantType
    member_index: int
    member_type: HirType


class ClassBaseAddressMetadata(TypedDict):
    """描述 class value 调整到 base subobject 的 metadata。"""

    actual_type: HirUnresolvedType
    target_type: HirUnresolvedType
    field_offset: int


class VrefExtractTypeCheckMetadata(TypedDict):
    """描述 vref object 提取时可选的 runtime type check。"""

    target_type_id: NotRequired[int]


class VrefExtractMetadata(TypedDict):
    """描述从 vref 提取 object address 的 metadata。"""

    extract_object: bool
    target_type: HirUnresolvedType
    target_type_id: NotRequired[int]


class VrefTypeCheckMetadata(TypedDict):
    """描述独立 vref runtime type check 的 metadata。"""

    check_type_id: int


def match_pattern_elements(case: HirMatchCase) -> tuple[HirMatchCase, ...]:
    """返回已由 builder 约束为 match case 的 tuple pattern 元素。"""

    return tuple(case.pattern_elements)


def match_pattern_fields(case: HirMatchCase) -> tuple[HirMatchCase, ...]:
    """返回已由 builder 约束为 match case 的 class pattern 字段。"""

    return tuple(case.pattern_fields)


def match_pattern_rest_index(case: HirMatchCase) -> int | None:
    """返回 tuple pattern 中唯一 rest 元素的索引。"""

    result: int | None = None
    for index, element in enumerate(match_pattern_elements(case)):
        if not element.is_rest:
            continue
        if result is not None:
            raise ValueError("tuple match pattern can contain only one rest element")
        result = index
    return result


def match_pattern_matches_arity(case: HirMatchCase, arity: int) -> bool:
    """判断 tuple pattern 的固定/rest 结构能否接受目标 arity。"""

    elements = match_pattern_elements(case)
    rest_index = match_pattern_rest_index(case)
    if rest_index is None:
        return arity == len(elements)
    return arity >= len(elements) - 1


def match_pattern_rest_type(
    case: HirMatchCase,
    tuple_type: HirTupleType,
) -> HirTupleType | None:
    """构造 tuple rest 绑定对应的 tuple 类型。"""

    rest_index = match_pattern_rest_index(case)
    if rest_index is None:
        return None
    elements = match_pattern_elements(case)
    suffix_count = len(elements) - rest_index - 1
    end = len(tuple_type.elements) - suffix_count
    return HirTupleType(elements=list(tuple_type.elements[rest_index:end]))


def required_pattern_expr(case: HirMatchCase) -> HirExpression:
    """返回 literal pattern 必须携带的表达式。"""

    if case.pattern_expr is None:
        raise TypeError("literal match pattern requires pattern_expr metadata")
    return case.pattern_expr


def required_pattern_type(case: HirMatchCase) -> HirType:
    """返回 type/class pattern 必须携带的类型。"""

    if case.pattern_type is None:
        raise TypeError(f"{case.kind} match pattern requires pattern_type metadata")
    return case.pattern_type


def required_pattern_field_name(case: HirMatchCase) -> str:
    """返回 class field pattern 必须携带的字段名。"""

    if case.field_name is None:
        raise TypeError("class field match pattern requires field_name metadata")
    return case.field_name


def resolved_class_field_types(
    cls: HirClass,
    classes: dict[str, HirClass],
) -> dict[str, HirType]:
    """读取语义分析已经解析完成的 class field 类型表。"""

    result: dict[str, HirType] = {}
    for field_name, field_type in ordered_class_field_types(cls, classes).items():
        if not isinstance(field_type, HirType):
            raise TypeError(
                f"class field {cls.name}.{field_name} requires resolved HIR type metadata"
            )
        result[field_name] = field_type
    return result


def typed_tuple_pattern_fixed_element_indexes(
    case: HirMatchCase,
    tuple_type: HirTupleType,
) -> tuple[tuple[int, HirMatchCase], ...]:
    """返回具有具体 match-case 类型的固定 tuple pattern 索引。"""

    elements = match_pattern_elements(case)
    rest_index = match_pattern_rest_index(case)
    if rest_index is None:
        return tuple(enumerate(elements))

    suffix_count = len(elements) - rest_index - 1
    suffix_start = len(tuple_type.elements) - suffix_count
    result: list[tuple[int, HirMatchCase]] = []
    for pattern_index, element in enumerate(elements):
        if pattern_index == rest_index:
            continue
        tuple_index = (
            pattern_index
            if pattern_index < rest_index
            else suffix_start + pattern_index - rest_index - 1
        )
        result.append((tuple_index, element))
    return tuple(result)


if TYPE_CHECKING:

    class MatchPatternLoweringContext(Protocol):
        """声明 match pattern fragments 从宿主 lowerer 消费的强类型能力。"""

        _current_func: MirFunction = cast(MirFunction, object())
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        def _var_map(self) -> dict[str, MirVar]: ...
        @_var_map.setter
        def _var_map(self, value: dict[str, MirVar]) -> None: ...
        _class_fields: dict[str, dict[str, int]] = cast(
            dict[str, dict[str, int]],
            object(),
        )
        _classes: dict[str, HirClass] = cast(dict[str, HirClass], object())

        @overload
        def _canonical_type(self, _typ: None) -> None: ...

        @overload
        def _canonical_type(self, _typ: HirType) -> HirType: ...

        def _canonical_type(self, _typ: HirType | None) -> HirType | None: ...

        def _type_matches(
            self,
            _actual: HirType | None,
            _expected: HirType | None,
        ) -> bool: ...

        def _const_bool_var(self, _value: bool, _name: str) -> MirVar: ...

        def _lower_expr(
            self,
            _expr: HirExpression,
        ) -> tuple[MirVar, HirType | None]: ...

        def _lower_match_binding_value_for_subject_type(
            self,
            _subject_type: HirType,
            _subject_value: MirVar,
            _bind_type: HirType,
        ) -> MirVar: ...

        def _ensure_i1(self, _value: MirVar) -> MirVar: ...

        def _and_bool_vars(
            self,
            _left: MirVar,
            _right: MirVar,
            _name: str,
        ) -> MirVar: ...

        def _combine_variant_tag_matches(
            self,
            _tag_var: MirVar,
            _target_indexes: list[int],
            _result_type: HirType,
        ) -> MirVar: ...

        def _is_none_type(self, _typ: HirType | None) -> bool: ...

        def _variant_member_index(
            self,
            _variant_type: HirVariantType,
            _target_type: HirType,
        ) -> int | None: ...

        def _variant_member_indexes(
            self,
            _variant_type: HirVariantType,
            _target_type: HirType,
        ) -> list[int]: ...

        def _class_name_from_type(self, _typ: HirType | None) -> str | None: ...

        def _type_id(self, _typ: HirType | None) -> int: ...

        def _tuple_elem_addr(
            self,
            _tuple_ptr: MirVar,
            _elem_type: HirType,
            _index: int,
            _name: str,
        ) -> MirVar: ...

        def _lower_literal_pattern_condition(
            self,
            _value_addr: MirVar,
            _value_type: HirType,
            _literal_expr: HirExpression,
            _subject_expr: HirNameRef | None = None,
        ) -> MirVar: ...

        def _lower_variant_literal_pattern_condition(
            self,
            _value_addr: MirVar,
            _variant_type: HirVariantType,
            _literal_expr: HirExpression,
            _literal_type: HirType,
        ) -> MirVar: ...

        def _literal_match_variant_member_indexes(
            self,
            _subject_type: HirVariantType,
            _literal_type: HirType,
        ) -> list[int]: ...

        def _lower_tuple_match_case_condition(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _case: HirMatchCase,
        ) -> MirVar: ...

        def _lower_tuple_pattern_condition(
            self,
            _tuple_addr: MirVar,
            _tuple_type: HirTupleType,
            _case: HirMatchCase,
        ) -> MirVar: ...

        def _lower_tuple_match_variant_tag_condition(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _tuple_type: HirTupleType,
        ) -> MirVar | None: ...

        def _lower_tuple_match_element_condition(
            self,
            _tuple_addr: MirVar,
            _elem_type: HirType,
            _index: int,
            _element_case: HirMatchCase,
        ) -> MirVar: ...

        def _tuple_match_case_type(
            self,
            _subject_type: HirType,
            _case: HirMatchCase,
        ) -> HirTupleType | None: ...

        def _tuple_match_subject_addr(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _tuple_type: HirTupleType,
        ) -> MirVar: ...

        def _lower_class_match_case_condition(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _case: HirMatchCase,
        ) -> MirVar: ...

        def _class_match_case_type(
            self,
            _subject_type: HirType,
            _case: HirMatchCase,
        ) -> HirUnresolvedType | None: ...

        def _class_match_needs_vref_runtime_type_check(
            self,
            _subject_type: HirType,
            _class_type: HirUnresolvedType,
        ) -> bool: ...

        def _lower_vref_runtime_class_pattern_condition(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _class_type: HirUnresolvedType,
            _case: HirMatchCase,
        ) -> MirVar: ...

        def _lower_class_pattern_condition(
            self,
            _class_addr: MirVar,
            _class_type: HirUnresolvedType,
            _case: HirMatchCase,
        ) -> MirVar: ...

        def _lower_class_match_variant_tag_condition(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _class_type: HirUnresolvedType,
        ) -> MirVar | None: ...

        def _class_pattern_type_matches(
            self, _subject_type: HirType, _pattern_type: HirType
        ) -> bool: ...

        def _class_variant_member_indexes(
            self,
            _subject_type: HirVariantType,
            _class_type: HirUnresolvedType,
        ) -> list[int]: ...

        def _adjust_class_pattern_addr(
            self,
            _class_addr: MirVar,
            _actual_type: HirType,
            _pattern_type: HirUnresolvedType,
        ) -> MirVar: ...

        def _vref_extract_type_check_meta(
            self,
            _inner_type: HirType,
            _class_type: HirUnresolvedType,
        ) -> VrefExtractTypeCheckMetadata: ...

        def _lower_class_match_vref_runtime_type_condition(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _class_type: HirUnresolvedType,
        ) -> MirVar: ...

        def _class_match_subject_addr(
            self,
            _subject_slot: MirVar,
            _subject_type: HirType,
            _class_type: HirUnresolvedType,
        ) -> MirVar: ...

        def _lower_match_subpattern_condition(
            self,
            _value_addr: MirVar,
            _value_type: HirType,
            _subcase: HirMatchCase,
        ) -> MirVar: ...

        def _lower_type_subpattern_condition(
            self,
            _value_addr: MirVar,
            _value_type: HirType,
            _pattern_type: HirType,
        ) -> MirVar: ...

        def _class_match_field_type(
            self,
            _class_type: HirUnresolvedType,
            _field_case: HirMatchCase,
        ) -> HirType: ...

        def _class_match_field_cases(
            self,
            _case: HirMatchCase,
        ) -> list[HirMatchCase]: ...

        def _class_field_addr(
            self,
            _class_addr: MirVar,
            _class_type: HirUnresolvedType,
            _field_name: str,
            _field_type: HirType,
            _prefix: str,
        ) -> MirVar: ...

        def _load_tuple_match_element(
            self,
            _tuple_addr: MirVar,
            _elem_type: HirType,
            _index: int,
        ) -> MirVar: ...

        def _bind_tuple_pattern_values(
            self,
            _tuple_addr: MirVar,
            _tuple_type: HirTupleType,
            _case: HirMatchCase,
        ) -> None: ...

        def _bind_tuple_rest_pattern_value(
            self,
            _tuple_addr: MirVar,
            _tuple_type: HirTupleType,
            _case: HirMatchCase,
        ) -> None: ...

        def _bind_tuple_pattern_value(
            self,
            _tuple_addr: MirVar,
            _tuple_type: HirTupleType,
            _case: HirMatchCase,
        ) -> None: ...

        def _bind_class_pattern_values(
            self,
            _class_addr: MirVar,
            _class_type: HirUnresolvedType,
            _case: HirMatchCase,
        ) -> None: ...

        def _bind_match_subpattern_value(
            self,
            _value_addr: MirVar,
            _value_type: HirType,
            _subcase: HirMatchCase,
        ) -> None: ...

        def _bind_tuple_subpattern_values(
            self,
            _value_addr: MirVar,
            _value_type: HirType,
            _subcase: HirMatchCase,
        ) -> None: ...

        def _bind_class_subpattern_values(
            self,
            _value_addr: MirVar,
            _value_type: HirType,
            _subcase: HirMatchCase,
        ) -> None: ...

        def _bind_scalar_match_pattern_value(
            self,
            _value_addr: MirVar,
            _bind_type: HirType,
            _bind_name: str,
        ) -> None: ...

        def _bind_variant_scalar_match_pattern_value(
            self,
            _value_addr: MirVar,
            _value_type: HirVariantType,
            _bind_type: HirType,
            _bind_name: str,
        ) -> None: ...

else:

    class MatchPatternLoweringContext:
        """提供不影响 lowerer MRO 的运行时空基类。"""
