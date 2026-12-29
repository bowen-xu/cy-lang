"""HIR type identity independent of diagnostic text."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING

from cyc.hir.expression_nodes import HirLiteral, HirNameRef
from cyc.hir.type_nodes import (
    HirArrayIteratorType,
    HirArrayType,
    HirAssociatedTypeRef,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirGenericClassType,
    HirNode,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirTupleIteratorType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
)

if TYPE_CHECKING:
    from cyc.hir.declaration_nodes import HirClass

__all__: list[str] = [
    "CanonicalTypeKey",
    "format_cy_source_type",
    "format_cy_source_type_with_classes",
    "is_std_prelude_class",
    "is_str_hir_type",
    "reference_indirection_depth",
    "semantic_type_key",
    "semantic_type_spelling",
    "semantic_types_equal",
    "std_class_template_name",
    "std_container_type_args",
    "storage_abi_type_key",
    "storage_abi_types_equal",
    "structural_type_key",
]


def reference_indirection_depth(typ: HirType | None) -> int:
    """Count outer ``ref`` and ``cref`` wrapper layers, unwrapping ``const`` modifiers.

    Args:
        typ: HIR type to inspect.

    Returns:
        Number of outer ``HirRefType`` or ``HirCrefType`` layers wrapping the referent.
    """

    depth = 0
    current = typ
    while current is not None:
        if isinstance(current, HirConstType):
            current = current.inner
            continue
        if isinstance(current, (HirRefType, HirCrefType)):
            depth += 1
            current = current.inner
            continue
        break
    return depth


def is_str_hir_type(typ: object) -> bool:
    """Return whether ``typ`` denotes the Cy string type (``std.str``)."""

    return isinstance(typ, HirUnresolvedType) and typ.name == "str"


def is_std_prelude_class(cls: HirClass) -> bool:
    """Return whether ``cls`` originates from the standard library prelude."""

    return (
        cls.provenance.is_std_prelude
        or cls.provenance.origin_module_name == "std"
    )


def std_class_template_name(cls: HirClass) -> str | None:
    """Return the source template/class name when ``cls`` is a stdlib prelude class."""

    if not is_std_prelude_class(cls):
        return None
    if cls.is_generic_class_instance and cls.generic_class_template is not None:
        return cls.generic_class_template.name
    return cls.name


def std_container_type_args(
    typ: HirType | None,
    classes: Mapping[str, HirClass],
    template_name: str,
) -> tuple[HirType, ...] | None:
    """Return generic type arguments when ``typ`` is an instantiated stdlib container class."""

    if not isinstance(typ, HirUnresolvedType):
        return None
    cls = classes.get(typ.name)
    if cls is None or not cls.is_generic_class_instance:
        return None
    if std_class_template_name(cls) != template_name:
        return None
    if not cls.generic_type_args:
        return None
    return tuple(cls.generic_type_args)


@dataclass(frozen=True, slots=True)
class CanonicalTypeKey:
    """Hashable, deterministically serializable recursive type identity."""

    kind: str
    parts: tuple[str | int | CanonicalTypeKey, ...] = ()

    def stable_text(self) -> str:
        """Return stable text independent of Python `repr()` or hash randomization."""

        return json.dumps(
            self._json_value(),
            ensure_ascii=True,
            separators=(",", ":"),
        )

    def stable_digest(self, *, length: int = 16) -> str:
        """Return a deterministic hexadecimal digest for helper symbol/cache keys."""

        if length <= 0:
            raise ValueError("type identity digest length must be positive")
        return sha256(self.stable_text().encode("utf-8")).hexdigest()[:length]

    def _json_value(self) -> list[object]:
        return [
            self.kind,
            *(
                part._json_value() if isinstance(part, CanonicalTypeKey) else part
                for part in self.parts
            ),
        ]


def semantic_type_key(typ: HirType) -> CanonicalTypeKey:
    """Construct a canonical key preserving language-level type distinctions."""

    return _type_key(typ, storage_abi=False)


def structural_type_key(typ: HirType | None) -> tuple[object, ...]:
    """Return a hashable structural identity of ``typ`` for per-type memo tables.

    ``semantic_type_key`` is the identity behind symbol mangling and diagnostics.
    This variant serves walks that ask about the same type many times: it builds
    plain tuples, keeps every type constructor distinct, and spells out an array
    extent instead of rejecting it. Type nodes compare structurally but are not
    hashable, and one type is usually many equal objects (every generic instance
    owns copies of its type arguments), so neither equality nor ``id()`` keys a
    memo well.

    Args:
        typ: Type to identify; may be unresolved.

    Returns:
        A tuple that is equal for structurally equal types and differs for any
        two types that a structural walk could tell apart.

    Raises:
        TypeError: If ``typ`` is of a type node kind this function does not know.
    """

    if typ is None:
        return ("none",)
    if isinstance(typ, HirUnresolvedType):
        return ("nominal", typ.name)
    if isinstance(typ, HirPrimitiveType):
        return ("primitive", typ.kind)
    if isinstance(typ, HirPtrType):
        return ("ptr", structural_type_key(typ.inner))
    if isinstance(typ, HirRefType):
        return ("ref", structural_type_key(typ.inner))
    if isinstance(typ, HirCrefType):
        return ("cref", structural_type_key(typ.inner))
    if isinstance(typ, HirVrefType):
        return ("vref", structural_type_key(typ.inner))
    if isinstance(typ, HirConstType):
        return ("const", structural_type_key(typ.inner))
    if isinstance(typ, HirTypeObjectType):
        return ("type_object", structural_type_key(typ.inner))
    if isinstance(typ, HirArrayType):
        return ("array", structural_type_key(typ.inner), _structural_size_key(typ.size))
    if isinstance(typ, HirTupleType):
        return ("tuple", *map(structural_type_key, typ.elements))
    if isinstance(typ, HirVariantType):
        return ("variant", *map(structural_type_key, typ.members))
    if isinstance(typ, HirUnionType):
        return ("union", *map(structural_type_key, typ.members))
    if isinstance(typ, HirFuncType):
        return (
            "callable",
            tuple(map(structural_type_key, typ.params)),
            structural_type_key(typ.return_type),
        )
    if isinstance(typ, HirUrefType):
        return ("uref",)
    if isinstance(typ, HirArrayIteratorType):
        return (
            "array_iterator",
            typ.is_storage,
            typ.array_size,
            structural_type_key(typ.inner),
        )
    if isinstance(typ, HirTupleIteratorType):
        return (
            "tuple_iterator",
            typ.is_storage,
            tuple(map(structural_type_key, typ.elements)),
            structural_type_key(typ.value_type),
        )
    if isinstance(typ, HirAssociatedTypeRef):
        return ("associated", typ.protocol_name, typ.name)
    if isinstance(typ, HirConstrainedProtocolType):
        bindings = tuple(
            (name, structural_type_key(bound))
            for name, bound in sorted(typ.associated_types.items())
        )
        return ("protocol", typ.name, bindings)
    if isinstance(typ, HirGenericClassType):
        return ("generic_class", typ.name, *map(structural_type_key, typ.type_args))
    raise TypeError(f"unsupported HIR type identity: {type(typ).__name__}")


def _structural_size_key(size: HirNode | int | str | None) -> object:
    """Return a hashable identity for an array extent without rejecting any node kind."""

    if size is None or isinstance(size, (int, str)):
        return size
    return ("node", type(size).__name__, repr(size))


def format_cy_source_type(typ: HirType | None) -> str:
    """Format an HIR type as pure user-facing Cy source type syntax (for IDEs / debuggers)."""

    if typ is None:
        return "None"
    if isinstance(typ, HirPrimitiveType):
        name = typ.kind.name.lower()
        return "None" if name == "nonetype" else name
    if isinstance(typ, HirUnresolvedType):
        return typ.name
    if isinstance(typ, HirPtrType):
        return f"ptr[{format_cy_source_type(typ.inner)}]"
    if isinstance(typ, HirRefType):
        return f"ref[{format_cy_source_type(typ.inner)}]"
    if isinstance(typ, HirCrefType):
        return f"cref[{format_cy_source_type(typ.inner)}]"
    if isinstance(typ, HirUrefType):
        return "uref"
    if isinstance(typ, HirVrefType):
        return f"vref[{format_cy_source_type(typ.inner)}]"
    if isinstance(typ, HirConstType):
        return f"const[{format_cy_source_type(typ.inner)}]"
    if isinstance(typ, HirTypeObjectType):
        return f"type[{format_cy_source_type(typ.inner)}]"
    if isinstance(typ, HirFuncType):
        params = ", ".join(format_cy_source_type(param) for param in typ.params)
        return_type = format_cy_source_type(typ.return_type)
        return f"callable[[{params}], {return_type}]"
    if isinstance(typ, HirTupleType):
        elements = ", ".join(format_cy_source_type(item) for item in typ.elements)
        return f"tuple[{elements}]"
    if isinstance(typ, HirArrayType):
        return (
            f"array[{format_cy_source_type(typ.inner)}, "
            f"{_array_size_spelling(typ.size)}]"
        )
    if isinstance(typ, HirArrayIteratorType):
        suffix = ".storage" if typ.is_storage else ""
        return (
            f"array.iterator{suffix}[{format_cy_source_type(typ.inner)}, "
            f"{typ.array_size}]"
        )
    if isinstance(typ, HirTupleIteratorType):
        suffix = ".storage" if typ.is_storage else ""
        elements = ", ".join(format_cy_source_type(item) for item in typ.elements)
        return f"tuple.iterator{suffix}[{elements}]"
    if isinstance(typ, HirVariantType):
        members = ", ".join(format_cy_source_type(item) for item in typ.members)
        return f"variant[{members}]"
    if isinstance(typ, HirUnionType):
        return " | ".join(format_cy_source_type(item) for item in typ.members)
    if isinstance(typ, HirAssociatedTypeRef):
        return f"{typ.protocol_name}.{typ.name}"
    if isinstance(typ, HirConstrainedProtocolType):
        bindings = ", ".join(
            f"{name} = {format_cy_source_type(value)}"
            for name, value in typ.associated_types.items()
        )
        return f"{typ.name}[{bindings}]"
    if isinstance(typ, HirGenericClassType):
        args = ", ".join(format_cy_source_type(arg) for arg in typ.type_args)
        return f"{typ.name}[{args}]"
    return semantic_type_spelling(typ)


def format_cy_source_type_with_classes(
    typ: HirType | None,
    classes: Mapping[str, HirClass],
) -> str:
    """Format an HIR type using source generic syntax for instantiated generic classes."""

    if typ is None:
        return "None"
    if isinstance(typ, HirPrimitiveType):
        name = typ.kind.name.lower()
        return "None" if name == "nonetype" else name
    if isinstance(typ, HirUnresolvedType):
        cls = classes.get(typ.name)
        if (
            cls is not None
            and cls.is_generic_class_instance
            and cls.generic_class_template is not None
            and cls.generic_type_args
        ):
            args = ", ".join(
                format_cy_source_type_with_classes(arg, classes)
                for arg in cls.generic_type_args
            )
            return f"{cls.generic_class_template.name}[{args}]"
        return typ.name
    if isinstance(typ, HirPtrType):
        return f"ptr[{format_cy_source_type_with_classes(typ.inner, classes)}]"
    if isinstance(typ, HirRefType):
        return f"ref[{format_cy_source_type_with_classes(typ.inner, classes)}]"
    if isinstance(typ, HirCrefType):
        return f"cref[{format_cy_source_type_with_classes(typ.inner, classes)}]"
    if isinstance(typ, HirUrefType):
        return "uref"
    if isinstance(typ, HirVrefType):
        return f"vref[{format_cy_source_type_with_classes(typ.inner, classes)}]"
    if isinstance(typ, HirConstType):
        return f"const[{format_cy_source_type_with_classes(typ.inner, classes)}]"
    if isinstance(typ, HirTypeObjectType):
        return f"type[{format_cy_source_type_with_classes(typ.inner, classes)}]"
    if isinstance(typ, HirFuncType):
        params = ", ".join(
            format_cy_source_type_with_classes(param, classes) for param in typ.params
        )
        return_type = format_cy_source_type_with_classes(typ.return_type, classes)
        return f"callable[[{params}], {return_type}]"
    if isinstance(typ, HirTupleType):
        elements = ", ".join(
            format_cy_source_type_with_classes(item, classes) for item in typ.elements
        )
        return f"tuple[{elements}]"
    if isinstance(typ, HirArrayType):
        return (
            f"array[{format_cy_source_type_with_classes(typ.inner, classes)}, "
            f"{_array_size_spelling(typ.size)}]"
        )
    if isinstance(typ, HirArrayIteratorType):
        suffix = ".storage" if typ.is_storage else ""
        return (
            f"array.iterator{suffix}"
            f"[{format_cy_source_type_with_classes(typ.inner, classes)}, "
            f"{typ.array_size}]"
        )
    if isinstance(typ, HirTupleIteratorType):
        suffix = ".storage" if typ.is_storage else ""
        elements = ", ".join(
            format_cy_source_type_with_classes(item, classes) for item in typ.elements
        )
        return f"tuple.iterator{suffix}[{elements}]"
    if isinstance(typ, HirVariantType):
        members = ", ".join(
            format_cy_source_type_with_classes(item, classes) for item in typ.members
        )
        return f"variant[{members}]"
    if isinstance(typ, HirUnionType):
        return " | ".join(
            format_cy_source_type_with_classes(item, classes) for item in typ.members
        )
    if isinstance(typ, HirAssociatedTypeRef):
        return f"{typ.protocol_name}.{typ.name}"
    if isinstance(typ, HirConstrainedProtocolType):
        bindings = ", ".join(
            f"{name} = {format_cy_source_type_with_classes(value, classes)}"
            for name, value in typ.associated_types.items()
        )
        return f"{typ.name}[{bindings}]"
    if isinstance(typ, HirGenericClassType):
        args = ", ".join(
            format_cy_source_type_with_classes(arg, classes) for arg in typ.type_args
        )
        return f"{typ.name}[{args}]"
    return semantic_type_spelling(typ)


def semantic_type_spelling(typ: HirType) -> str:
    """Return a type spelling compatible with legacy symbol mangling without relying on `__repr__`."""

    if isinstance(typ, HirPrimitiveType):
        return typ.kind.name.lower()
    if isinstance(typ, HirUnresolvedType):
        return f"Unresolved({typ.name})"
    if isinstance(typ, HirPtrType):
        return f"ptr[{semantic_type_spelling(typ.inner)}]"
    if isinstance(typ, HirRefType):
        return f"ref[{semantic_type_spelling(typ.inner)}]"
    if isinstance(typ, HirCrefType):
        return f"cref[{semantic_type_spelling(typ.inner)}]"
    if isinstance(typ, HirUrefType):
        return "uref"
    if isinstance(typ, HirVrefType):
        return f"vref[{semantic_type_spelling(typ.inner)}]"
    if isinstance(typ, HirConstType):
        return f"const[{semantic_type_spelling(typ.inner)}]"
    if isinstance(typ, HirTypeObjectType):
        return f"type[{semantic_type_spelling(typ.inner)}]"
    if isinstance(typ, HirFuncType):
        params = ", ".join(semantic_type_spelling(param) for param in typ.params)
        return_type = (
            "None"
            if typ.return_type is None
            else semantic_type_spelling(typ.return_type)
        )
        return f"HirFuncType(params=[{params}], return_type={return_type})"
    if isinstance(typ, HirTupleType):
        elements = ", ".join(semantic_type_spelling(item) for item in typ.elements)
        return f"tuple[{elements}]"
    if isinstance(typ, HirArrayType):
        return f"array[{semantic_type_spelling(typ.inner)}, {_array_size_spelling(typ.size)}]"
    if isinstance(typ, HirArrayIteratorType):
        suffix = ".storage" if typ.is_storage else ""
        return f"array.iterator{suffix}[{semantic_type_spelling(typ.inner)}, {typ.array_size}]"
    if isinstance(typ, HirTupleIteratorType):
        suffix = ".storage" if typ.is_storage else ""
        elements = ", ".join(semantic_type_spelling(item) for item in typ.elements)
        return f"tuple.iterator{suffix}[{elements}]"
    if isinstance(typ, HirVariantType):
        members = ", ".join(semantic_type_spelling(item) for item in typ.members)
        return f"variant[{members}]"
    if isinstance(typ, HirUnionType):
        return " | ".join(semantic_type_spelling(item) for item in typ.members)
    if isinstance(typ, HirAssociatedTypeRef):
        return f"{typ.protocol_name}.{typ.name}"
    if isinstance(typ, HirConstrainedProtocolType):
        bindings = ", ".join(
            f"{name} = {semantic_type_spelling(value)}"
            for name, value in typ.associated_types.items()
        )
        return f"{typ.name}[{bindings}]"
    if isinstance(typ, HirGenericClassType):
        args = ", ".join(semantic_type_spelling(arg) for arg in typ.type_args)
        return f"{typ.name}[{args}]"
    raise TypeError(f"unsupported HIR type spelling: {type(typ).__name__}")


def storage_abi_type_key(typ: HirType) -> CanonicalTypeKey:
    """Construct a canonical key for storage layout/helper identity."""

    return _type_key(typ, storage_abi=True)


def semantic_types_equal(left: HirType | None, right: HirType | None) -> bool:
    """Compare two nullable HIR types by language-level identity."""

    if left is None or right is None:
        return left is right
    return semantic_type_key(left) == semantic_type_key(right)


def storage_abi_types_equal(left: HirType | None, right: HirType | None) -> bool:
    """Compare two nullable HIR types by storage ABI identity."""

    if left is None or right is None:
        return left is right
    return storage_abi_type_key(left) == storage_abi_type_key(right)


def _type_key(typ: HirType, *, storage_abi: bool) -> CanonicalTypeKey:
    if isinstance(typ, HirPrimitiveType):
        return CanonicalTypeKey("primitive", (typ.kind.name.lower(),))
    if isinstance(typ, HirUnresolvedType):
        return CanonicalTypeKey("nominal", (typ.name,))
    if isinstance(typ, HirPtrType):
        return _unary_key("ptr", typ.inner, storage_abi=storage_abi)
    if isinstance(typ, HirRefType):
        return _unary_key("ref", typ.inner, storage_abi=storage_abi)
    if isinstance(typ, HirCrefType):
        return _unary_key("cref", typ.inner, storage_abi=storage_abi)
    if isinstance(typ, HirUrefType):
        return CanonicalTypeKey("uref")
    if isinstance(typ, HirVrefType):
        return _unary_key("vref", typ.inner, storage_abi=storage_abi)
    if isinstance(typ, HirConstType):
        inner = _type_key(typ.inner, storage_abi=storage_abi)
        return inner if storage_abi else CanonicalTypeKey("const", (inner,))
    if isinstance(typ, HirTypeObjectType):
        return _unary_key("type_object", typ.inner, storage_abi=storage_abi)
    if isinstance(typ, HirFuncType):
        params = tuple(
            _type_key(param, storage_abi=storage_abi) for param in typ.params
        )
        return_type = (
            CanonicalTypeKey("implicit_none")
            if typ.return_type is None
            else _type_key(typ.return_type, storage_abi=storage_abi)
        )
        return CanonicalTypeKey(
            "callable", (*params, CanonicalTypeKey("returns", (return_type,)))
        )
    if isinstance(typ, HirTupleType):
        return CanonicalTypeKey(
            "tuple",
            tuple(
                _type_key(element, storage_abi=storage_abi) for element in typ.elements
            ),
        )
    if isinstance(typ, HirArrayType):
        return CanonicalTypeKey(
            "array",
            (
                _type_key(typ.inner, storage_abi=storage_abi),
                _array_size_key(typ.size),
            ),
        )
    if isinstance(typ, HirArrayIteratorType):
        return CanonicalTypeKey(
            "array_iterator_storage" if typ.is_storage else "array_iterator",
            (
                _type_key(typ.inner, storage_abi=storage_abi),
                typ.array_size,
            ),
        )
    if isinstance(typ, HirTupleIteratorType):
        return CanonicalTypeKey(
            "tuple_iterator_storage" if typ.is_storage else "tuple_iterator",
            (
                *(
                    _type_key(element, storage_abi=storage_abi)
                    for element in typ.elements
                ),
                CanonicalTypeKey(
                    "value", (_type_key(typ.value_type, storage_abi=storage_abi),)
                ),
            ),
        )
    if isinstance(typ, HirVariantType):
        return CanonicalTypeKey(
            "variant",
            tuple(_type_key(member, storage_abi=storage_abi) for member in typ.members),
        )
    if isinstance(typ, HirUnionType):
        members = {_type_key(member, storage_abi=storage_abi) for member in typ.members}
        return CanonicalTypeKey(
            "union",
            tuple(sorted(members, key=CanonicalTypeKey.stable_text)),
        )
    if isinstance(typ, HirAssociatedTypeRef):
        return CanonicalTypeKey("associated", (typ.protocol_name, typ.name))
    if isinstance(typ, HirConstrainedProtocolType):
        bindings = tuple(
            CanonicalTypeKey(
                "binding",
                (name, _type_key(value, storage_abi=storage_abi)),
            )
            for name, value in sorted(typ.associated_types.items())
        )
        return CanonicalTypeKey("protocol", (typ.name, *bindings))
    if isinstance(typ, HirGenericClassType):
        return CanonicalTypeKey(
            "generic_class",
            (
                typ.name,
                *(_type_key(arg, storage_abi=storage_abi) for arg in typ.type_args),
            ),
        )
    raise TypeError(f"unsupported HIR type identity: {type(typ).__name__}")


def _unary_key(kind: str, inner: HirType, *, storage_abi: bool) -> CanonicalTypeKey:
    return CanonicalTypeKey(kind, (_type_key(inner, storage_abi=storage_abi),))


def _array_size_key(size: object) -> str | int | CanonicalTypeKey:
    if size is None:
        return CanonicalTypeKey("unspecified_size")
    if isinstance(size, (str, int)):
        return size
    if isinstance(size, HirLiteral):
        value = size.value
        if isinstance(value, (str, int)):
            return CanonicalTypeKey("literal_size", (size.kind, value))
    if isinstance(size, HirNameRef):
        return CanonicalTypeKey("named_size", (size.name,))
    raise TypeError(f"unsupported array size identity: {type(size).__name__}")


def _array_size_spelling(size: object) -> str:
    if size is None:
        return "None"
    if isinstance(size, (str, int)):
        return str(size)
    if isinstance(size, HirLiteral):
        return str(size.value)
    if isinstance(size, HirNameRef):
        return f"Name({size.name})"
    raise TypeError(f"unsupported array size spelling: {type(size).__name__}")
