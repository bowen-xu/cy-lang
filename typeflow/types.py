"""Stable type identities used by the independent typeflow engine."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from functools import total_ordering
from typing import override

__all__: list[str] = [
    "TypeAliasResolver",
    "TypeKey",
    "TypeKind",
    "parse_type",
    "storage_type_from_members",
    "type_members_from_storage_type",
    "variant_members_in_source_order",
]


class TypeKind(str, Enum):
    """Enumerate normalized TypeFlow storage and semantic type categories."""

    PRIMITIVE = "primitive"
    CLASS = "class"
    VARIANT = "variant"
    UNION_CONSTRAINT = "union_constraint"
    REF = "ref"
    CREF = "cref"
    VREF = "vref"
    UREF = "uref"
    LIST = "list"
    ILIST = "ilist"
    DICT = "dict"
    SET = "set"
    TUPLE = "tuple"
    ARRAY = "array"
    ITER = "iter"
    DICT_KEYS = "dict_keys"
    DICT_VALUES = "dict_values"
    DICT_ITEMS = "dict_items"
    CALLABLE = "callable"
    TYPE_OBJECT = "type_object"
    UNKNOWN = "unknown"
    NEVER = "never"


_PRIMITIVE_NAMES = frozenset(
    {
        "int8",
        "int16",
        "int32",
        "int64",
        "uint8",
        "uint16",
        "uint32",
        "uint64",
        "float32",
        "float64",
        "bool",
        "str",
        "NoneType",
    }
)


@total_ordering
@dataclass(frozen=True)
class TypeKey:
    """Hashable normalized type identity.

    This is intentionally independent from Cy HIR type nodes.  A later adapter
    can map HIR types into TypeKey without forcing the algorithm core to import
    compiler internals.
    """

    kind: TypeKind
    name: str | None = None
    args: tuple[TypeKey, ...] = ()
    module: str | None = None

    @classmethod
    def primitive(cls, name: str) -> TypeKey:
        """Create a canonical primitive type identity."""

        name = _canonical_type_name(name)
        return cls(TypeKind.PRIMITIVE, name=name)

    @classmethod
    def class_type(cls, name: str, *, module: str | None = None) -> TypeKey:
        """Create a class type identity with an optional module qualifier."""

        return cls(TypeKind.CLASS, name=name.strip(), module=module)

    @classmethod
    def variant(cls, members: Iterable[TypeKey | str]) -> TypeKey:
        """Create a deduplicated variant type identity."""

        return cls(
            TypeKind.VARIANT,
            args=tuple(_dedupe_in_order(_flatten_variant_members(members))),
        )

    @classmethod
    def union_constraint(cls, members: Iterable[TypeKey | str]) -> TypeKey:
        """Create a deduplicated union-constraint type identity."""

        return cls(
            TypeKind.UNION_CONSTRAINT,
            args=tuple(_dedupe_in_order(_flatten_variant_members(members))),
        )

    @classmethod
    def unknown(cls) -> TypeKey:
        """Create the top/unknown type identity."""

        return cls(TypeKind.UNKNOWN, name="unknown")

    @classmethod
    def never(cls) -> TypeKey:
        """Create the unreachable/never type identity."""

        return cls(TypeKind.NEVER, name="never")

    @override
    def __str__(self) -> str:
        if self.kind in {
            TypeKind.PRIMITIVE,
            TypeKind.CLASS,
            TypeKind.UNKNOWN,
            TypeKind.NEVER,
        }:
            return self.name or self.kind.value
        if self.kind == TypeKind.VARIANT:
            return f"variant[{', '.join(str(arg) for arg in self.args)}]"
        if self.kind == TypeKind.UNION_CONSTRAINT:
            return " | ".join(str(arg) for arg in self.args)
        if self.kind == TypeKind.UREF:
            return f"uref[{self.args[0]}]" if self.args else "uref"
        if self.kind in {
            TypeKind.REF,
            TypeKind.CREF,
            TypeKind.VREF,
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
        }:
            return f"{self.kind.value}[{self.args[0]}]"
        if self.kind == TypeKind.ARRAY:
            return (
                f"array[{self.args[0]}, {self.name}]"
                if self.name
                else f"array[{self.args[0]}]"
            )
        if self.kind == TypeKind.DICT_ITEMS:
            return f"dict_items[{self.args[0]}, {self.args[1]}]"
        if self.kind == TypeKind.TYPE_OBJECT:
            return f"type[{self.args[0]}]"
        if self.kind == TypeKind.DICT:
            return f"dict[{self.args[0]}, {self.args[1]}]"
        if self.kind == TypeKind.TUPLE:
            return f"tuple[{', '.join(str(arg) for arg in self.args)}]"
        if self.kind == TypeKind.CALLABLE:
            params = ", ".join(str(arg) for arg in self.args[:-1])
            effect = f", effects[{self.name}]" if self.name else ""
            return f"callable[[{params}], {self.args[-1]}{effect}]"
        return self.name or self.kind.value

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, TypeKey):
            return NotImplemented
        return str(self) < str(other)


def parse_type(value: TypeKey | str) -> TypeKey:
    """Parse a textual TypeFlow type into its normalized identity."""

    if isinstance(value, TypeKey):
        return value
    text = value.strip()
    if text == "None":
        text = "NoneType"
    if text == "unknown":
        return TypeKey.unknown()
    if text == "never":
        return TypeKey.never()
    if text == "uref":
        return TypeKey(TypeKind.UREF)
    if text in _PRIMITIVE_NAMES:
        return TypeKey.primitive(text)
    union_parts = _parse_union_parts(text)
    if len(union_parts) > 1:
        return TypeKey.union_constraint(union_parts)
    if text.startswith("variant[") and text.endswith("]"):
        return TypeKey.variant(_parse_type_list(text[len("variant[") : -1]))
    if text.startswith("optional[") and text.endswith("]"):
        members = _parse_type_list(text[len("optional[") : -1])
        if not members:
            raise ValueError(f"optional type expects at least 1 argument: {text}")
        return TypeKey.variant((*members, "NoneType"))
    if text.startswith("callable[") and text.endswith("]"):
        args = _parse_type_list(text[len("callable[") : -1])
        if len(args) not in {2, 3}:
            raise ValueError(
                f"callable type expects parameter list, return type, and optional effects: {text}"
            )
        params_text = args[0].strip()
        if not (params_text.startswith("[") and params_text.endswith("]")):
            raise ValueError(f"callable parameter list must be bracketed: {text}")
        params = tuple(parse_type(arg) for arg in _parse_type_list(params_text[1:-1]))
        effect_spec = None
        if len(args) == 3:
            effect_spec = _parse_callable_effect_spec(args[2].strip(), text)
        return TypeKey(
            TypeKind.CALLABLE, name=effect_spec, args=(*params, parse_type(args[1]))
        )
    for prefix, kind in (
        ("ref[", TypeKind.REF),
        ("cref[", TypeKind.CREF),
        ("vref[", TypeKind.VREF),
        ("uref[", TypeKind.UREF),
        ("list[", TypeKind.LIST),
        ("ilist[", TypeKind.ILIST),
        ("set[", TypeKind.SET),
        ("iter[", TypeKind.ITER),
        ("dict_keys[", TypeKind.DICT_KEYS),
        ("dict_values[", TypeKind.DICT_VALUES),
        ("type[", TypeKind.TYPE_OBJECT),
    ):
        if text.startswith(prefix) and text.endswith("]"):
            return TypeKey(kind, args=(parse_type(text[len(prefix) : -1]),))
    if text.startswith("dict_items[") and text.endswith("]"):
        args = _parse_type_list(text[len("dict_items[") : -1])
        if len(args) != 2:
            raise ValueError(f"dict_items type expects 2 arguments: {text}")
        return TypeKey(TypeKind.DICT_ITEMS, args=tuple(parse_type(arg) for arg in args))
    if text.startswith("array[") and text.endswith("]"):
        args = _parse_type_list(text[len("array[") : -1])
        if len(args) not in {1, 2}:
            raise ValueError(f"array type expects 1 or 2 arguments: {text}")
        size = args[1].strip() if len(args) == 2 else None
        return TypeKey(TypeKind.ARRAY, name=size, args=(parse_type(args[0]),))
    if text.startswith("dict[") and text.endswith("]"):
        args = _parse_type_list(text[len("dict[") : -1])
        if len(args) != 2:
            raise ValueError(f"dict type expects 2 arguments: {text}")
        return TypeKey(TypeKind.DICT, args=tuple(parse_type(arg) for arg in args))
    if text.startswith("tuple[") and text.endswith("]"):
        return TypeKey(
            TypeKind.TUPLE,
            args=tuple(
                parse_type(arg) for arg in _parse_type_list(text[len("tuple[") : -1])
            ),
        )
    return TypeKey.class_type(text)


def type_members_from_storage_type(value: TypeKey | str) -> tuple[TypeKey, ...]:
    """Return the member identities represented by a storage type."""

    typ = parse_type(value)
    if typ.kind == TypeKind.VARIANT:
        return typ.args
    if typ.kind == TypeKind.UNION_CONSTRAINT:
        return typ.args
    return (typ,)


def variant_members_in_source_order(value: TypeKey | str) -> tuple[TypeKey, ...]:
    """Return variant members without changing their declared order."""

    typ = parse_type(value)
    if typ.kind != TypeKind.VARIANT:
        return ()
    return typ.args


def storage_type_from_members(members: Iterable[TypeKey]) -> TypeKey:
    """Build the smallest storage type that contains the given members."""

    unique = tuple(sorted(_dedupe_in_order(members)))
    if not unique:
        return TypeKey.never()
    if len(unique) == 1:
        return unique[0]
    return TypeKey.variant(unique)


def _flatten_variant_members(members: Iterable[TypeKey | str]) -> tuple[TypeKey, ...]:
    result: list[TypeKey] = []
    for member in members:
        typ = parse_type(member)
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            result.extend(typ.args)
        else:
            result.append(typ)
    return tuple(result)


class TypeAliasResolver:
    """Normalize type aliases without coupling the core parser to a module graph."""

    def __init__(self, aliases: dict[str, str] | None = None) -> None:
        self.aliases: dict[str, str] = dict(aliases or {})

    def resolve(self, value: TypeKey | str, *, module: str | None = None) -> TypeKey:
        """Resolve aliases recursively while preserving module qualification."""

        return self._resolve_value(value, stack=(), module=module)

    def _resolve_value(
        self, value: TypeKey | str, stack: tuple[str, ...], module: str | None
    ) -> TypeKey:
        if isinstance(value, TypeKey):
            alias_key = self._alias_key_for_type(value, module)
            if alias_key is not None:
                if alias_key in stack:
                    cycle = " -> ".join((*stack, alias_key))
                    raise ValueError(f"cyclic type alias: {cycle}")
                return self._resolve_text(
                    self.aliases[alias_key],
                    (*stack, alias_key),
                    self._alias_module(alias_key),
                )
            if value.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                return TypeKey(
                    value.kind,
                    args=tuple(
                        self._resolve_value(arg, stack, module) for arg in value.args
                    ),
                )
            if value.args:
                return TypeKey(
                    value.kind,
                    name=value.name,
                    args=tuple(
                        self._resolve_value(arg, stack, module) for arg in value.args
                    ),
                    module=value.module,
                )
            return value
        return self._resolve_text(value, stack=stack, module=module)

    def members(
        self, value: TypeKey | str, *, module: str | None = None
    ) -> tuple[TypeKey, ...]:
        """Return the resolved members of a type or alias."""

        typ = self.resolve(value, module=module)
        if typ.kind == TypeKind.VARIANT:
            return typ.args
        if typ.kind == TypeKind.UNION_CONSTRAINT:
            return typ.args
        return (typ,)

    def storage_type(self, value: TypeKey | str, *, module: str | None = None) -> str:
        """Return the canonical string form of a resolved type."""

        return str(self.resolve(value, module=module))

    def _resolve_text(
        self, value: str, stack: tuple[str, ...], module: str | None
    ) -> TypeKey:
        text = value.strip()
        alias_key = self._alias_key(text, module)
        if alias_key is not None:
            if alias_key in stack:
                cycle = " -> ".join((*stack, alias_key))
                raise ValueError(f"cyclic type alias: {cycle}")
            return self._resolve_text(
                self.aliases[alias_key],
                (*stack, alias_key),
                self._alias_module(alias_key),
            )
        parsed = parse_type(text)
        if parsed.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            return TypeKey(
                parsed.kind,
                args=tuple(
                    self._resolve_value(arg, stack, module) for arg in parsed.args
                ),
            )
        if parsed.args:
            return TypeKey(
                parsed.kind,
                name=parsed.name,
                args=tuple(
                    self._resolve_value(arg, stack, module) for arg in parsed.args
                ),
                module=parsed.module,
            )
        return parsed

    def _alias_key(self, name: str, module: str | None) -> str | None:
        if name in self.aliases:
            return name
        if module is not None and "." not in name:
            qualified = f"{module}.{name}"
            if qualified in self.aliases:
                return qualified
        return None

    def _alias_key_for_type(self, typ: TypeKey, module: str | None) -> str | None:
        if typ.kind != TypeKind.CLASS or not typ.name or typ.args:
            return None
        return self._alias_key(typ.name, module)

    def _alias_module(self, alias_key: str) -> str | None:
        if "." not in alias_key:
            return None
        return alias_key.rsplit(".", 1)[0]


def _canonical_type_name(name: str) -> str:
    name = name.strip()
    return "NoneType" if name == "None" else name


def _parse_type_list(text: str) -> tuple[str, ...]:
    parts: list[str] = []
    depth = 0
    start = 0
    for index, ch in enumerate(text):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return tuple(parts)


def _parse_callable_effect_spec(text: str, original: str) -> str:
    if not (text.startswith("effects[") and text.endswith("]")):
        raise ValueError(f"callable effect spec must be effects[...]: {original}")
    body = text[len("effects[") : -1].strip()
    if not body:
        return ""
    entries: dict[str, tuple[int, ...]] = {}
    raises_stop_iteration = False
    for raw_part in body.split(";"):
        part = raw_part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(f"callable effect entry expects key=value: {original}")
        key, raw_values = part.split("=", 1)
        key = key.strip()
        if key == "raises":
            raise_values = tuple(
                value.strip() for value in raw_values.split("|") if value.strip()
            )
            if raise_values != ("StopIteration",):
                raise ValueError(
                    f"callable raises effect only supports StopIteration: {original}"
                )
            raises_stop_iteration = True
            continue
        if key not in {"mutates", "escapes", "consumes", "deletes"}:
            raise ValueError(f"unknown callable effect key '{key}' in {original}")
        values: list[int] = []
        for raw_value in raw_values.split("|"):
            value = raw_value.strip()
            if not value:
                continue
            if not value.isdigit():
                raise ValueError(
                    f"callable effect index must be a non-negative integer: {original}"
                )
            values.append(int(value))
        entries[key] = tuple(sorted(set(values)))
    parts: list[str] = []
    for key in ("mutates", "escapes", "consumes", "deletes"):
        if key in entries:
            serialized_values = "|".join(str(value) for value in entries[key])
            parts.append(f"{key}={serialized_values}")
    if raises_stop_iteration:
        parts.append("raises=StopIteration")
    return ";".join(parts)


def _parse_union_parts(text: str) -> tuple[str, ...]:
    parts: list[str] = []
    depth = 0
    start = 0
    for index, ch in enumerate(text):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        elif ch == "|" and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return tuple(part for part in parts if part)


def _dedupe_in_order(items: Iterable[TypeKey]) -> tuple[TypeKey, ...]:
    result: list[TypeKey] = []
    for item in items:
        if item not in result:
            result.append(item)
    return tuple(result)
