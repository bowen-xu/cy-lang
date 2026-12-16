"""Differential comparison helpers for TypeFlow adoption experiments."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, cast

from typeflow.types import TypeKey, TypeKind, parse_type


class _NamedKindLike(Protocol):
    name: str


class _PrimitiveHirTypeLike(Protocol):
    kind: _NamedKindLike


class _HirLiteralLike(Protocol):
    value: object


class _ResolvedTypeNodeLike(Protocol):
    resolved_type: object


class _NamedHirTypeLike(Protocol):
    name: str


class _InnerHirTypeLike(Protocol):
    inner: object


class _FunctionHirTypeLike(Protocol):
    params: tuple[object, ...]
    return_type: object | None


class _DictHirTypeLike(Protocol):
    key: object
    value: object


class _ArrayHirTypeLike(Protocol):
    inner: object
    size: object


class _ElementsHirTypeLike(Protocol):
    elements: tuple[object, ...]


class _MembersHirTypeLike(Protocol):
    members: tuple[object, ...]


class _AssociatedTypeRefLike(Protocol):
    protocol_name: str
    name: str


class _ConstrainedProtocolTypeLike(Protocol):
    name: str
    associated_types: Mapping[str, object]


class _GenericClassTypeLike(Protocol):
    name: str
    type_args: tuple[object, ...]


__all__: list[str] = [
    "DifferentialCategory",
    "DifferentialEntry",
    "DifferentialReport",
    "DifferentialResult",
    "TypeRelation",
    "classify_hir_resolved_type_differences",
    "classify_type_difference",
    "classify_type_map_differences",
    "hir_type_to_typeflow_type",
    "resolved_hir_type_map",
]


class DifferentialCategory(str, Enum):
    """Classify how current and TypeFlow type results differ."""

    SAME = "same"
    TYPEFLOW_MORE_PRECISE = "typeflow_more_precise"
    CURRENT_MORE_PRECISE = "current_more_precise"
    POLICY_DIFFERENCE = "policy_difference"
    BUG = "bug"


@dataclass(frozen=True)
class DifferentialResult:
    """Store normalized types and the category assigned to their difference."""

    current_type: TypeKey
    typeflow_type: TypeKey
    category: DifferentialCategory
    reason: str


@dataclass(frozen=True)
class DifferentialEntry:
    """Associate a stable label with one differential result."""

    label: str
    result: DifferentialResult


@dataclass(frozen=True)
class DifferentialReport:
    """Aggregate labeled differential entries for one comparison batch."""

    entries: tuple[DifferentialEntry, ...]

    def counts(self) -> dict[DifferentialCategory, int]:
        """Count entries by differential category."""

        counts = {category: 0 for category in DifferentialCategory}
        for entry in self.entries:
            counts[entry.result.category] += 1
        return counts

    def by_category(
        self, category: DifferentialCategory
    ) -> tuple[DifferentialEntry, ...]:
        """Return entries belonging to one differential category."""

        return tuple(
            entry for entry in self.entries if entry.result.category == category
        )


class TypeRelation:
    """Optional semantic relation used by differential comparison.

    The core subset relation remains structural by default.  Adapters can pass
    a relation object when they know that two class names denote the same class,
    an inherited class, or an interface implementation.
    """

    def class_is_subtype(self, actual_name: str, expected_name: str) -> bool:
        """Return whether one class name is a subtype of another."""

        return actual_name == expected_name


def classify_type_difference(
    current_type: TypeKey | str,
    typeflow_type: TypeKey | str,
    *,
    expected_runtime_type: TypeKey | str | None = None,
    type_relation: TypeRelation | None = None,
) -> DifferentialResult:
    """Classify a current-inferrer vs TypeFlow type difference.

    The comparison is intentionally conservative.  It understands variants,
    unions, `unknown`, `never`, and covariant structural containers well enough
    to separate TypeFlow precision gains from genuine policy differences.
    """

    current = parse_type(current_type)
    typeflow = parse_type(typeflow_type)
    expected = (
        parse_type(expected_runtime_type) if expected_runtime_type is not None else None
    )
    relation = type_relation or TypeRelation()

    if expected is not None:
        current_covers = _type_subset(expected, current, type_relation=relation)
        typeflow_covers = _type_subset(expected, typeflow, type_relation=relation)
        if not current_covers and not typeflow_covers:
            return DifferentialResult(
                current,
                typeflow,
                DifferentialCategory.BUG,
                f"both results miss expected runtime type {expected}",
            )
        if not current_covers:
            return DifferentialResult(
                current,
                typeflow,
                DifferentialCategory.BUG,
                f"current inferrer result {current} misses expected runtime type {expected}",
            )
        if not typeflow_covers:
            return DifferentialResult(
                current,
                typeflow,
                DifferentialCategory.BUG,
                f"TypeFlow result {typeflow} misses expected runtime type {expected}",
            )

    if current == typeflow:
        return DifferentialResult(
            current, typeflow, DifferentialCategory.SAME, "types are identical"
        )
    typeflow_subset_current = _type_subset(typeflow, current, type_relation=relation)
    current_subset_typeflow = _type_subset(current, typeflow, type_relation=relation)
    if typeflow_subset_current and current_subset_typeflow:
        return DifferentialResult(
            current,
            typeflow,
            DifferentialCategory.SAME,
            f"types cover the same top-level members: current={current}, TypeFlow={typeflow}",
        )
    if typeflow_subset_current and not current_subset_typeflow:
        return DifferentialResult(
            current,
            typeflow,
            DifferentialCategory.TYPEFLOW_MORE_PRECISE,
            f"TypeFlow result {typeflow} is a strict subset of current result {current}",
        )
    if current_subset_typeflow and not typeflow_subset_current:
        return DifferentialResult(
            current,
            typeflow,
            DifferentialCategory.CURRENT_MORE_PRECISE,
            f"current result {current} is a strict subset of TypeFlow result {typeflow}",
        )
    return DifferentialResult(
        current,
        typeflow,
        DifferentialCategory.POLICY_DIFFERENCE,
        (
            f"results are incomparable under top-level variant comparison: current={current}, "
            f"TypeFlow={typeflow}"
        ),
    )


def classify_type_map_differences(
    current_types: Mapping[str, TypeKey | str],
    typeflow_types: Mapping[str, TypeKey | str],
    *,
    expected_runtime_types: Mapping[str, TypeKey | str] | None = None,
    type_relation: TypeRelation | None = None,
) -> DifferentialReport:
    """Compare labeled current and TypeFlow maps with consistent labels."""

    current_labels = set(current_types)
    typeflow_labels = set(typeflow_types)
    if current_labels != typeflow_labels:
        missing_current = sorted(typeflow_labels - current_labels)
        missing_typeflow = sorted(current_labels - typeflow_labels)
        details: list[str] = []
        if missing_current:
            details.append(f"missing current labels: {', '.join(missing_current)}")
        if missing_typeflow:
            details.append(f"missing TypeFlow labels: {', '.join(missing_typeflow)}")
        raise ValueError("; ".join(details))
    expected_runtime_types = expected_runtime_types or {}
    unknown_expected = sorted(set(expected_runtime_types) - current_labels)
    if unknown_expected:
        raise ValueError(
            f"expected runtime labels not present in comparison: {', '.join(unknown_expected)}"
        )
    entries = tuple(
        DifferentialEntry(
            label,
            classify_type_difference(
                current_types[label],
                typeflow_types[label],
                expected_runtime_type=expected_runtime_types.get(label),
                type_relation=type_relation,
            ),
        )
        for label in sorted(current_labels)
    )
    return DifferentialReport(entries)


def _get_attr_obj(obj: object, name: str) -> object:
    return cast(object, getattr(obj, name, None))


def _lookup_std_class_in_scope(typ: object, name: str) -> object | None:
    scope: object = _get_attr_obj(typ, "scope")
    while scope is not None:
        symbols = _get_attr_obj(scope, "symbols")
        if isinstance(symbols, Mapping):
            symbol_map = cast(Mapping[object, object], symbols)
            if name in symbol_map:
                return symbol_map[name]
        scope = _get_attr_obj(scope, "parent")
    return None


def _std_class_to_typeflow_type(
    cls: object,
    classes: Mapping[str, object] | None,
) -> str | None:
    if type(cls).__name__ != "HirClass":
        return None
    provenance = _get_attr_obj(cls, "provenance")
    is_std = bool(_get_attr_obj(provenance, "is_std_prelude")) or (
        _get_attr_obj(provenance, "origin_module_name") == "std"
    )
    if not is_std or not bool(_get_attr_obj(cls, "is_generic_class_instance")):
        return None
    template = _get_attr_obj(cls, "generic_class_template")
    template_name = _get_attr_obj(template, "name")
    raw_args = _get_attr_obj(cls, "generic_type_args")
    if not isinstance(template_name, str) or not isinstance(raw_args, (list, tuple)):
        return None
    args = cast(Sequence[object], raw_args)
    if template_name == "list" and len(args) == 1:
        return f"list[{hir_type_to_typeflow_type(args[0], classes=classes)}]"
    if template_name == "dict" and len(args) == 2:
        k_text = hir_type_to_typeflow_type(args[0], classes=classes)
        v_text = hir_type_to_typeflow_type(args[1], classes=classes)
        return f"dict[{k_text}, {v_text}]"
    if template_name == "set" and len(args) == 1:
        return f"set[{hir_type_to_typeflow_type(args[0], classes=classes)}]"
    if template_name == "dict_values" and len(args) == 2:
        return f"dict_values[{hir_type_to_typeflow_type(args[1], classes=classes)}]"
    if template_name == "dict_items" and len(args) == 2:
        k_text = hir_type_to_typeflow_type(args[0], classes=classes)
        v_text = hir_type_to_typeflow_type(args[1], classes=classes)
        return f"dict_items[{k_text}, {v_text}]"
    if template_name in {"list_iterator", "set_iterator"} and len(args) == 1:
        return f"iter[{hir_type_to_typeflow_type(args[0], classes=classes)}]"
    if template_name == "dict_key_iterator" and len(args) == 2:
        return f"iter[{hir_type_to_typeflow_type(args[0], classes=classes)}]"
    if template_name == "dict_value_iterator" and len(args) == 2:
        return f"iter[{hir_type_to_typeflow_type(args[1], classes=classes)}]"
    if template_name == "dict_item_iterator" and len(args) == 2:
        k_text = hir_type_to_typeflow_type(args[0], classes=classes)
        v_text = hir_type_to_typeflow_type(args[1], classes=classes)
        return f"iter[tuple[{k_text}, {v_text}]]"
    return None


def _collect_classes_from_nodes(nodes: Mapping[str, object]) -> dict[str, object]:
    classes: dict[str, object] = {}
    for node in nodes.values():
        scope: object = _get_attr_obj(node, "scope")
        while scope is not None:
            symbols = _get_attr_obj(scope, "symbols")
            if isinstance(symbols, Mapping):
                symbol_map = cast(Mapping[object, object], symbols)
                for name, decl in symbol_map.items():
                    if isinstance(name, str) and type(decl).__name__ == "HirClass":
                        _ = classes.setdefault(name, decl)
            scope = _get_attr_obj(scope, "parent")
    return classes


def hir_type_to_typeflow_type(
    typ: object,
    *,
    classes: Mapping[str, object] | None = None,
) -> str:
    """Normalize a Cy HIR type-like object into TypeFlow's textual type syntax.

    This helper deliberately uses structural checks instead of importing
    ``cyc``.  It can therefore be used on semantic HIR produced by the current
    compiler without coupling the independent TypeFlow package to
    ``TypeInferrer`` internals.
    """

    if typ is None:
        raise ValueError("HIR type is missing")
    if isinstance(typ, str):
        return typ
    kind = type(typ).__name__
    if kind == "HirPrimitiveType":
        primitive = cast(_PrimitiveHirTypeLike, typ).kind.name.lower()
        return "NoneType" if primitive in {"nonetype", "void"} else primitive
    if kind == "HirUnresolvedType":
        name = cast(_NamedHirTypeLike, typ).name
        cls_obj = (
            classes.get(name) if classes is not None else None
        ) or _lookup_std_class_in_scope(typ, name)
        if cls_obj is not None:
            mapped = _std_class_to_typeflow_type(cls_obj, classes)
            if mapped is not None:
                return mapped
        return name
    if kind == "HirPtrType":
        return f"ptr[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirRefType":
        return f"ref[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirCrefType":
        return f"cref[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirUrefType":
        return "uref"
    if kind == "HirVrefType":
        return f"vref[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirConstType":
        return hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)
    if kind == "HirTypeObjectType":
        return f"type[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirFuncType":
        function_type = cast(_FunctionHirTypeLike, typ)
        params = ", ".join(
            hir_type_to_typeflow_type(param, classes=classes)
            for param in function_type.params
        )
        return_type = function_type.return_type
        result_type = (
            hir_type_to_typeflow_type(return_type, classes=classes)
            if return_type is not None
            else "NoneType"
        )
        return f"callable[[{params}], {result_type}]"
    if kind == "HirListType":
        return f"list[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirIListType":
        return f"ilist[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirDictType":
        dict_type = cast(_DictHirTypeLike, typ)
        key_type = hir_type_to_typeflow_type(dict_type.key, classes=classes)
        value_type = hir_type_to_typeflow_type(dict_type.value, classes=classes)
        return f"dict[{key_type}, {value_type}]"
    if kind == "HirSetType":
        return f"set[{hir_type_to_typeflow_type(cast(_InnerHirTypeLike, typ).inner, classes=classes)}]"
    if kind == "HirArrayType":
        array_type = cast(_ArrayHirTypeLike, typ)
        element_type = hir_type_to_typeflow_type(array_type.inner, classes=classes)
        return f"array[{element_type}, {_hir_array_size(array_type.size)}]"
    if kind == "HirTupleType":
        elements = cast(_ElementsHirTypeLike, typ).elements
        return f"tuple[{', '.join(hir_type_to_typeflow_type(element, classes=classes) for element in elements)}]"
    if kind == "HirVariantType":
        members = cast(_MembersHirTypeLike, typ).members
        return f"variant[{', '.join(hir_type_to_typeflow_type(member, classes=classes) for member in members)}]"
    if kind == "HirUnionType":
        members = cast(_MembersHirTypeLike, typ).members
        return " | ".join(
            hir_type_to_typeflow_type(member, classes=classes) for member in members
        )
    if kind == "HirAssociatedTypeRef":
        associated = cast(_AssociatedTypeRefLike, typ)
        return f"{associated.protocol_name}.{associated.name}"
    if kind == "HirConstrainedProtocolType":
        constrained = cast(_ConstrainedProtocolTypeLike, typ)
        associated_types = constrained.associated_types
        if not associated_types:
            return constrained.name
        bindings = ", ".join(
            f"{name}={hir_type_to_typeflow_type(value, classes=classes)}"
            for name, value in sorted(associated_types.items())
        )
        return f"{constrained.name}[{bindings}]"
    if kind == "HirGenericClassType":
        generic = cast(_GenericClassTypeLike, typ)
        type_args = generic.type_args
        if not type_args:
            return generic.name
        if generic.name == "dict_values" and len(type_args) == 2:
            return f"dict_values[{hir_type_to_typeflow_type(type_args[1], classes=classes)}]"
        return f"{generic.name}[{', '.join(hir_type_to_typeflow_type(arg, classes=classes) for arg in type_args)}]"
    raise ValueError(f"unsupported HIR type object: {typ!r}")


def resolved_hir_type_map(
    nodes: Mapping[str, object],
    *,
    classes: Mapping[str, object] | None = None,
) -> dict[str, str]:
    """Extract normalized ``resolved_type`` values from labeled HIR nodes."""

    resolved_classes = (
        classes if classes is not None else _collect_classes_from_nodes(nodes)
    )
    result: dict[str, str] = {}
    for label, node in nodes.items():
        try:
            resolved_type = cast(_ResolvedTypeNodeLike, node).resolved_type
        except AttributeError:
            resolved_type = None
        if resolved_type is None:
            raise ValueError(f"HIR node '{label}' has no resolved_type")
        result[label] = hir_type_to_typeflow_type(
            resolved_type, classes=resolved_classes
        )
    return result


def classify_hir_resolved_type_differences(
    current_hir_nodes: Mapping[str, object],
    typeflow_types: Mapping[str, TypeKey | str],
    *,
    expected_runtime_types: Mapping[str, TypeKey | str] | None = None,
) -> DifferentialReport:
    """Compare current semantic HIR resolved types against TypeFlow outputs."""

    return classify_type_map_differences(
        resolved_hir_type_map(current_hir_nodes),
        typeflow_types,
        expected_runtime_types=expected_runtime_types,
    )


def _type_subset(left: TypeKey, right: TypeKey, *, type_relation: TypeRelation) -> bool:
    left_top, left_members = _top_level_members(left)
    right_top, right_members = _top_level_members(right)
    if not left_top and not left_members:
        return True
    if right_top:
        return True
    if left_top:
        return False
    return all(
        any(
            _type_member_subset(left_member, right_member, type_relation=type_relation)
            for right_member in right_members
        )
        for left_member in left_members
    )


_STRUCTURAL_SUBSET_KINDS = {
    TypeKind.REF,
    TypeKind.CREF,
    TypeKind.VREF,
    TypeKind.UREF,
    TypeKind.LIST,
    TypeKind.ILIST,
    TypeKind.DICT,
    TypeKind.SET,
    TypeKind.TUPLE,
    TypeKind.ARRAY,
    TypeKind.ITER,
    TypeKind.DICT_KEYS,
    TypeKind.DICT_VALUES,
    TypeKind.DICT_ITEMS,
    TypeKind.TYPE_OBJECT,
}


def _type_member_subset(
    left: TypeKey, right: TypeKey, *, type_relation: TypeRelation
) -> bool:
    if left == right:
        return True
    if left.kind == TypeKind.NEVER:
        return True
    if right.kind == TypeKind.UNKNOWN:
        return True
    if left.kind == TypeKind.UNKNOWN:
        return False
    if left.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT} or right.kind in {
        TypeKind.VARIANT,
        TypeKind.UNION_CONSTRAINT,
    }:
        return _type_subset(left, right, type_relation=type_relation)
    if (
        left.kind == TypeKind.CLASS
        and right.kind == TypeKind.CLASS
        and left.name is not None
        and right.name is not None
    ):
        return type_relation.class_is_subtype(left.name, right.name)
    if left.kind != right.kind or left.kind not in _STRUCTURAL_SUBSET_KINDS:
        return False
    if left.kind == TypeKind.ARRAY and left.name != right.name:
        return False
    if len(left.args) != len(right.args):
        return False
    return all(
        _type_subset(left_arg, right_arg, type_relation=type_relation)
        for left_arg, right_arg in zip(left.args, right.args, strict=True)
    )


def _top_level_members(typ: TypeKey) -> tuple[bool, frozenset[TypeKey]]:
    if typ.kind == TypeKind.UNKNOWN:
        return True, frozenset()
    if typ.kind == TypeKind.NEVER:
        return False, frozenset()
    if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
        members: set[TypeKey] = set()
        for arg in typ.args:
            arg_top, arg_members = _top_level_members(arg)
            if arg_top:
                return True, frozenset()
            members.update(arg_members)
        return False, frozenset(members)
    return False, frozenset({typ})


def _hir_array_size(size: object) -> int | str | None:
    if size is None:
        return size
    if size == "...":
        return "..."
    if isinstance(size, int):
        return size
    if type(size).__name__ == "HirLiteral":
        literal = cast(_HirLiteralLike, size)
        if isinstance(literal.value, int):
            return literal.value
    return str(size)
