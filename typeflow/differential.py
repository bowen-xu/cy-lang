"""Differential comparison helpers for TypeFlow adoption experiments."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping

from typeflow.types import TypeKey, TypeKind, parse_type


class DifferentialCategory(str, Enum):
    SAME = "same"
    TYPEFLOW_MORE_PRECISE = "typeflow_more_precise"
    CURRENT_MORE_PRECISE = "current_more_precise"
    POLICY_DIFFERENCE = "policy_difference"
    BUG = "bug"


@dataclass(frozen=True)
class DifferentialResult:
    current_type: TypeKey
    typeflow_type: TypeKey
    category: DifferentialCategory
    reason: str


@dataclass(frozen=True)
class DifferentialEntry:
    label: str
    result: DifferentialResult


@dataclass(frozen=True)
class DifferentialReport:
    entries: tuple[DifferentialEntry, ...]

    def counts(self) -> dict[DifferentialCategory, int]:
        counts = {category: 0 for category in DifferentialCategory}
        for entry in self.entries:
            counts[entry.result.category] += 1
        return counts

    def by_category(self, category: DifferentialCategory) -> tuple[DifferentialEntry, ...]:
        return tuple(entry for entry in self.entries if entry.result.category == category)


def classify_type_difference(
    current_type: TypeKey | str,
    typeflow_type: TypeKey | str,
    *,
    expected_runtime_type: TypeKey | str | None = None,
) -> DifferentialResult:
    """Classify a current-inferrer vs TypeFlow type difference.

    The comparison is intentionally conservative.  It understands top-level
    variants/unions plus `unknown` and `never`; other structured types are only
    considered subsets when they are exactly equal.
    """

    current = parse_type(current_type)
    typeflow = parse_type(typeflow_type)
    expected = parse_type(expected_runtime_type) if expected_runtime_type is not None else None

    if expected is not None:
        current_covers = _type_subset(expected, current)
        typeflow_covers = _type_subset(expected, typeflow)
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
        return DifferentialResult(current, typeflow, DifferentialCategory.SAME, "types are identical")
    typeflow_subset_current = _type_subset(typeflow, current)
    current_subset_typeflow = _type_subset(current, typeflow)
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
        f"results are incomparable under top-level variant comparison: current={current}, TypeFlow={typeflow}",
    )


def classify_type_map_differences(
    current_types: Mapping[str, TypeKey | str],
    typeflow_types: Mapping[str, TypeKey | str],
    *,
    expected_runtime_types: Mapping[str, TypeKey | str] | None = None,
) -> DifferentialReport:
    current_labels = set(current_types)
    typeflow_labels = set(typeflow_types)
    if current_labels != typeflow_labels:
        missing_current = sorted(typeflow_labels - current_labels)
        missing_typeflow = sorted(current_labels - typeflow_labels)
        details = []
        if missing_current:
            details.append(f"missing current labels: {', '.join(missing_current)}")
        if missing_typeflow:
            details.append(f"missing TypeFlow labels: {', '.join(missing_typeflow)}")
        raise ValueError("; ".join(details))
    expected_runtime_types = expected_runtime_types or {}
    unknown_expected = sorted(set(expected_runtime_types) - current_labels)
    if unknown_expected:
        raise ValueError(f"expected runtime labels not present in comparison: {', '.join(unknown_expected)}")
    entries = tuple(
        DifferentialEntry(
            label,
            classify_type_difference(
                current_types[label],
                typeflow_types[label],
                expected_runtime_type=expected_runtime_types.get(label),
            ),
        )
        for label in sorted(current_labels)
    )
    return DifferentialReport(entries)


def hir_type_to_typeflow_type(typ: object) -> str:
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
        primitive = getattr(getattr(typ, "kind"), "name", "").lower()
        return "NoneType" if primitive in {"nonetype", "void"} else primitive
    if kind == "HirUnresolvedType":
        return getattr(typ, "name")
    if kind == "HirRefType":
        return f"ref[{hir_type_to_typeflow_type(getattr(typ, 'inner'))}]"
    if kind == "HirCrefType":
        return f"cref[{hir_type_to_typeflow_type(getattr(typ, 'inner'))}]"
    if kind == "HirUrefType":
        return "uref"
    if kind == "HirVrefType":
        return f"vref[{hir_type_to_typeflow_type(getattr(typ, 'inner'))}]"
    if kind == "HirConstType":
        return hir_type_to_typeflow_type(getattr(typ, "inner"))
    if kind == "HirTypeObjectType":
        return f"type[{hir_type_to_typeflow_type(getattr(typ, 'inner'))}]"
    if kind == "HirFuncType":
        params = ", ".join(hir_type_to_typeflow_type(param) for param in getattr(typ, "params"))
        return_type = getattr(typ, "return_type")
        return f"callable[[{params}], {hir_type_to_typeflow_type(return_type) if return_type is not None else 'NoneType'}]"
    if kind in {"HirListType", "HirIListType"}:
        return f"list[{hir_type_to_typeflow_type(getattr(typ, 'inner'))}]"
    if kind == "HirDictType":
        return f"dict[{hir_type_to_typeflow_type(getattr(typ, 'key'))}, {hir_type_to_typeflow_type(getattr(typ, 'value'))}]"
    if kind == "HirSetType":
        return f"set[{hir_type_to_typeflow_type(getattr(typ, 'inner'))}]"
    if kind == "HirArrayType":
        return f"array[{hir_type_to_typeflow_type(getattr(typ, 'inner'))}, {_hir_array_size(getattr(typ, 'size'))}]"
    if kind == "HirTupleType":
        return f"tuple[{', '.join(hir_type_to_typeflow_type(element) for element in getattr(typ, 'elements'))}]"
    if kind == "HirVariantType":
        return f"variant[{', '.join(hir_type_to_typeflow_type(member) for member in getattr(typ, 'members'))}]"
    if kind == "HirUnionType":
        return " | ".join(hir_type_to_typeflow_type(member) for member in getattr(typ, "members"))
    if kind == "HirAssociatedTypeRef":
        return f"{getattr(typ, 'protocol_name')}.{getattr(typ, 'name')}"
    if kind == "HirConstrainedProtocolType":
        associated_types = getattr(typ, "associated_types")
        if not associated_types:
            return getattr(typ, "name")
        bindings = ", ".join(
            f"{name}={hir_type_to_typeflow_type(value)}"
            for name, value in sorted(associated_types.items())
        )
        return f"{getattr(typ, 'name')}[{bindings}]"
    if kind == "HirGenericClassType":
        type_args = getattr(typ, "type_args")
        if not type_args:
            return getattr(typ, "name")
        return f"{getattr(typ, 'name')}[{', '.join(hir_type_to_typeflow_type(arg) for arg in type_args)}]"
    raise ValueError(f"unsupported HIR type object: {typ!r}")


def resolved_hir_type_map(nodes: Mapping[str, object]) -> dict[str, str]:
    """Extract normalized ``resolved_type`` values from labeled HIR nodes."""

    result: dict[str, str] = {}
    for label, node in nodes.items():
        resolved_type = getattr(node, "resolved_type", None)
        if resolved_type is None:
            raise ValueError(f"HIR node '{label}' has no resolved_type")
        result[label] = hir_type_to_typeflow_type(resolved_type)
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


def _type_subset(left: TypeKey, right: TypeKey) -> bool:
    left_top, left_members = _top_level_members(left)
    right_top, right_members = _top_level_members(right)
    if not left_top and not left_members:
        return True
    if right_top:
        return True
    if left_top:
        return False
    return left_members <= right_members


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
    if size is None or size == "...":
        return size
    if isinstance(size, int):
        return size
    if type(size).__name__ == "HirLiteral" and isinstance(getattr(size, "value", None), int):
        return int(getattr(size, "value"))
    return str(size)
