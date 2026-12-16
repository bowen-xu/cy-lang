"""Type/class helper methods shared by MIR lowering."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

from cyc.grounding.grounded import GroundedFunction
from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.class_layout import direct_nominal_base_names, is_interface_only_class
from cyc.hir.nodes import (
    HirArrayType,
    HirBinOp,
    HirClass,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirIteratorTypeMetadata,
    HirListType,
    HirPrimitiveType,
    HirProtocol,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnaryOp,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import (
    semantic_type_spelling,
    semantic_types_equal,
)
from cyc.hir.type_normalization import (
    is_variant_family_type,
    normalize_variant_family_type,
)
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.ir import MirVar

__all__: list[str] = ["MirTypeHelperMixin"]


def _canonical_type_for_field(typ: HirType | None) -> HirType:
    """Narrow field types while preserving existing in-place assignment semantics at runtime."""

    return cast(HirType, typ)


if TYPE_CHECKING:

    class _TypeHelperHost(Protocol):
        """Declare composition-root capabilities consumed by the type-helper fragment."""

        _classes: dict[str, HirClass]
        _protocols: dict[str, HirProtocol]
        _class_fields: dict[str, dict[str, int]]
        _class_methods: dict[str, set[str]]
        _grounding: GroundingSpace

        def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
        def _is_list_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_array_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_dict_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_set_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_dict_view_iterator_type(self, typ: HirType | None) -> bool: ...
        def _is_tuple_iterator_type(self, typ: HirType | None) -> bool: ...
        def _iterator_type_metadata(self, typ: HirType) -> HirIteratorTypeMetadata: ...
        def _array_size(self, typ: HirType | None) -> int: ...
        def _protocol_has_member(self, protocol_name: str, member_name: str) -> bool: ...
        def _vref_class_interface_methods_for_target_name(
            self, target_name: str
        ) -> list[HirFunction]: ...
        def _is_subclass_name(self, cls_name: str, base_name: str) -> bool: ...
        def _get_operator_method(self, op: str) -> str | None: ...

        def _type_matches(
            self, actual: HirType | None, expected: HirType | None
        ) -> bool: ...
        def _types_match(
            self, left: HirType | None, right: HirType | None
        ) -> bool: ...
        def _is_none_type(self, typ: HirType | None) -> bool: ...
        def _class_ancestor_names(self, cls_name: str) -> list[str]: ...
        def _class_has_member(self, cls_name: str, member_name: str) -> bool: ...
        def _type_has_member(self, typ: HirType | None, member_name: str) -> bool: ...
        def _is_runtime_protocol_type(self, typ: HirType | None) -> bool: ...
        def _protocol_type_name(self, typ: HirType | None) -> str | None: ...
        def _protocol_runtime_key(self, typ: HirType | None) -> str | None: ...
        def _protocol_type_key(self, typ: HirType | None) -> str: ...
        def _runtime_protocol_class_names(self, typ: HirType | None) -> list[str]: ...
        def _type_satisfies_runtime_protocol(
            self, actual: HirType | None, protocol_type: HirType
        ) -> bool: ...
        def _is_runtime_class_interface_type(self, typ: HirType | None) -> bool: ...
        def _is_runtime_class_type(self, typ: HirType | None) -> bool: ...
        def _runtime_class_interface_class_names(
            self, typ: HirType | None
        ) -> list[str]: ...
        def _type_satisfies_runtime_class_interface(
            self, actual: HirType | None, interface_type: HirType
        ) -> bool | None: ...
        def _class_interface_explicit_bindings_match_actual(
            self, actual_name: str, interface_type: HirType
        ) -> bool: ...
        def _type_id(self, typ: HirType | None) -> int: ...
        def _runtime_type_id(self, typ: HirType | None) -> int: ...
        def _variant_member_index(
            self, variant_type: HirVariantType, target_type: HirType
        ) -> int | None: ...
        def _variant_member_indexes(
            self, variant_type: HirVariantType, target_type: HirType
        ) -> list[int]: ...
        def _list_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _array_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _array_iterator_array_type(self, typ: HirType) -> HirArrayType: ...
        def _array_iterator_size(self, typ: HirType) -> int: ...
        def _is_hash_iterator_type(self, typ: HirType | None) -> bool: ...
        def _dict_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _set_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _dict_view_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _tuple_iterator_tuple_type(self, typ: HirType) -> HirTupleType: ...
        def _tuple_iterator_value_type(self, typ: HirType) -> HirType: ...
        def _primitive_method_target(
            self, obj_type: HirType | None, method_name: str
        ) -> str | bool | None: ...
        def _primitive_binop_target(
            self,
            expr: HirBinOp,
            left_value: MirVar | None = None,
            right_value: MirVar | None = None,
        ) -> GroundedFunction | None: ...
        def _primitive_unary_target(self, expr: HirUnaryOp) -> GroundedFunction | None: ...
        def _primitive_type_name(self, typ: HirType | None) -> str | None: ...

else:

    class _TypeHelperHost:
        """Empty runtime base class; replaced by the type-helper contract during static type checking."""


class MirTypeHelperMixin:
    """Pure-ish type helpers for ``MirLowerer``.

    The host lowerer owns ``_classes``, ``_class_fields``, ``_class_methods``,
    and ``_grounding``.
    """

    def _type_matches(
        self: _TypeHelperHost, actual: HirType | None, expected: HirType | None
    ) -> bool:
        """Static type compatibility used by the current isinstance implementation."""
        if actual is None or expected is None:
            return False
        actual = self._canonical_type(actual)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        expected = self._canonical_type(expected)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if isinstance(actual, (HirRefType, HirCrefType, HirVrefType)):
            actual = self._canonical_type(actual.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if isinstance(expected, (HirRefType, HirCrefType, HirVrefType)):
            expected = self._canonical_type(expected.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if isinstance(expected, HirVariantType):
            return any(
                self._type_matches(actual, member) for member in expected.members  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            )
        if isinstance(actual, HirTupleType) and isinstance(expected, HirTupleType):
            if len(actual.elements) != len(expected.elements):
                return False
            return all(
                self._types_match(actual_element, expected_element)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
                for actual_element, expected_element in zip(
                    actual.elements, expected.elements
                )
            )
        if actual is None or expected is None:
            return False
        if isinstance(actual, HirPrimitiveType) and isinstance(
            expected, HirPrimitiveType
        ):
            return actual.kind == expected.kind
        if self._is_runtime_protocol_type(expected):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            return self._type_satisfies_runtime_protocol(actual, expected)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if self._is_runtime_class_interface_type(expected):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            class_interface_result = self._type_satisfies_runtime_class_interface(  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
                actual, expected
            )
            if class_interface_result is not None:
                return class_interface_result
        if isinstance(actual, HirUnresolvedType) and isinstance(
            expected, HirUnresolvedType
        ):
            if actual.name == expected.name:
                return True
            return self._is_subclass_name(actual.name, expected.name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        return semantic_types_equal(actual, expected)

    def _canonical_type(
        self: _TypeHelperHost, typ: HirType | None
    ) -> HirType | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType) and typ.name in ("None", "NoneType"):
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        if self._is_list_iterator_type(typ):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata = self._iterator_type_metadata(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata.inner = _canonical_type_for_field(self._canonical_type(metadata.inner))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            return typ
        if self._is_array_iterator_type(typ):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata = self._iterator_type_metadata(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata.inner = _canonical_type_for_field(self._canonical_type(metadata.inner))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            return typ
        if self._is_dict_iterator_type(typ):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata = self._iterator_type_metadata(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata.key = _canonical_type_for_field(self._canonical_type(metadata.key))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata.value = _canonical_type_for_field(
                self._canonical_type(metadata.value)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            )
            return typ
        if self._is_set_iterator_type(typ):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata = self._iterator_type_metadata(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata.inner = _canonical_type_for_field(self._canonical_type(metadata.inner))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            return typ
        if self._is_dict_view_iterator_type(typ):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata = self._iterator_type_metadata(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            metadata.key = _canonical_type_for_field(self._canonical_type(metadata.key))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            metadata.value = _canonical_type_for_field(
                self._canonical_type(metadata.value)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            )
            return typ
        if self._is_tuple_iterator_type(typ):  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            metadata = self._iterator_type_metadata(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            if metadata.elements is None:
                raise TypeError("tuple.iterator is missing its element types")
            canonical_elements: list[HirType] = []
            for item in metadata.elements:
                element = self._canonical_type(item)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
                if element is None:
                    raise TypeError(
                        "tuple.iterator contains an unresolved empty element"
                    )
                canonical_elements.append(element)
            metadata.elements = tuple(canonical_elements)
            metadata.value_type = _canonical_type_for_field(
                self._canonical_type(metadata.value_type)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            )
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = _canonical_type_for_field(self._canonical_type(typ.inner))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            return typ
        if isinstance(typ, HirListType):
            typ.inner = _canonical_type_for_field(self._canonical_type(typ.inner))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            return typ
        if isinstance(typ, HirDictType):
            typ.key = _canonical_type_for_field(self._canonical_type(typ.key))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            typ.value = _canonical_type_for_field(self._canonical_type(typ.value))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            return typ
        if isinstance(typ, HirSetType):
            typ.inner = _canonical_type_for_field(self._canonical_type(typ.inner))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            return typ
        if isinstance(typ, HirVrefType):
            typ.inner = _canonical_type_for_field(self._canonical_type(typ.inner))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            return typ
        if is_variant_family_type(typ):
            def normalize_member(member: HirType) -> HirType:
                return _canonical_type_for_field(self._canonical_type(member))  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract

            return normalize_variant_family_type(typ, normalize_member)
        return typ

    def _is_none_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        return isinstance(typ, HirPrimitiveType) and typ.kind == PrimitiveKind.NONETYPE

    def _is_subclass_name(self: _TypeHelperHost, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = self._classes.get(current_name)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            if current is None:
                continue
            for parent_name in direct_nominal_base_names(current):
                if parent_name == base_name:
                    return True
                stack.append(parent_name)
        return False

    def _class_ancestor_names(self: _TypeHelperHost, cls_name: str) -> list[str]:
        names: list[str] = []
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            names.append(current_name)
            current = self._classes.get(current_name)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            if current is not None:
                stack.extend(reversed(direct_nominal_base_names(current)))
        return names

    def _class_has_member(
        self: _TypeHelperHost, cls_name: str, member_name: str
    ) -> bool:
        for current_name in self._class_ancestor_names(cls_name):  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            fields = self._class_fields.get(current_name, {})  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            if member_name in fields:
                return True
            methods = self._class_methods.get(current_name, set())  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            if member_name in methods or f"{current_name}__{member_name}" in methods:
                return True
        return False

    def _protocol_has_member(
        self: _TypeHelperHost, protocol_name: str, member_name: str
    ) -> bool:
        protocol = self._protocols.get(protocol_name)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if protocol is None:
            return False
        for method in protocol.all_methods or protocol.methods:
            if method.name == member_name:
                return True
        return False

    def _type_has_member(
        self: _TypeHelperHost, typ: HirType | None, member_name: str
    ) -> bool:
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            return self._type_has_member(typ.inner, member_name)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if isinstance(typ, HirPrimitiveType):
            if member_name == "__str__":
                return True
            return self._primitive_method_target(typ, member_name) is not False  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        protocol_name = self._protocol_type_name(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if protocol_name in self._protocols:  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            return self._protocol_has_member(protocol_name, member_name)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if self._is_runtime_class_interface_type(typ):  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            target_key = self._protocol_runtime_key(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
            methods = self._vref_class_interface_methods_for_target_name(  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
                target_key or protocol_name or ""
            )
            return any(
                (method.source_name or method.name) == member_name for method in methods
            )
        if isinstance(typ, HirUnresolvedType):
            return self._class_has_member(typ.name, member_name)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        return False

    def _is_runtime_protocol_type(
        self: _TypeHelperHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        return self._protocol_type_name(typ) in self._protocols  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract

    def _protocol_type_name(
        self: _TypeHelperHost, typ: HirType | None
    ) -> str | None:
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirConstrainedProtocolType):
            return typ.name
        return None

    def _protocol_runtime_key(
        self: _TypeHelperHost, typ: HirType | None
    ) -> str | None:
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirConstrainedProtocolType):
            parts = [
                f"{name}_{self._protocol_type_key(associated_type)}"  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
                for name, associated_type in sorted(typ.associated_types.items())
            ]
            return typ.name + "__" + "__".join(parts)
        return None

    def _protocol_type_key(self: _TypeHelperHost, typ: HirType | None) -> str:
        canonical = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if canonical is None:
            return "none"
        text = semantic_type_spelling(canonical)
        for old, new in (
            ("[", "_"),
            ("]", "_"),
            (", ", "_"),
            (" ", ""),
            ("=", "_"),
            ("|", "_or_"),
            (".", "_"),
        ):
            text = text.replace(old, new)
        return text

    def _runtime_protocol_class_names(
        self: _TypeHelperHost, protocol_type: HirType | None
    ) -> list[str]:
        protocol_name = self._protocol_type_name(protocol_type)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if protocol_name is None:
            return []
        protocol = self._protocols.get(protocol_name)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if protocol is None:
            return []
        key = self._protocol_runtime_key(protocol_type)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if key is not None and key != protocol_name:
            return list(protocol.runtime_class_names_by_key.get(key, []))
        return list(protocol.runtime_class_names)

    def _type_satisfies_runtime_protocol(
        self: _TypeHelperHost, actual: HirType | None, protocol_type: HirType
    ) -> bool:
        actual = self._canonical_type(actual)  # pyright: ignore[reportPrivateUsage]  # narrow type-helper host contract
        if isinstance(actual, (HirRefType, HirCrefType, HirVrefType)):
            actual = self._canonical_type(actual.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if not isinstance(actual, HirUnresolvedType):
            return False
        protocol_name = self._protocol_type_name(protocol_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if protocol_name is None:
            return False
        if actual.name == protocol_name:
            return True
        protocol = self._protocols.get(protocol_name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if protocol is None:
            return False
        return actual.name in self._runtime_protocol_class_names(protocol_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract

    def _is_runtime_class_interface_type(
        self: _TypeHelperHost, typ: HirType | None
    ) -> bool:
        class_name = self._protocol_type_name(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if class_name is None:
            return False
        cls = self._classes.get(class_name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if cls is None:
            return False
        return is_interface_only_class(cls, self._classes)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract

    def _is_runtime_class_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        class_name = self._protocol_type_name(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        return class_name in self._classes  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract

    def _runtime_class_interface_class_names(
        self: _TypeHelperHost, interface_type: HirType | None
    ) -> list[str]:
        class_name = self._protocol_type_name(interface_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if class_name is None:
            return []
        cls = self._classes.get(class_name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if cls is None:
            return []
        key = self._protocol_runtime_key(interface_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if key is not None and key != class_name:
            return list(cls.runtime_class_names_by_key.get(key, []))
        return list(cls.runtime_class_names)

    def _type_satisfies_runtime_class_interface(
        self: _TypeHelperHost, actual: HirType | None, interface_type: HirType
    ) -> bool | None:
        actual = self._canonical_type(actual)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if isinstance(actual, (HirRefType, HirCrefType, HirVrefType)):
            actual = self._canonical_type(actual.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if not isinstance(actual, HirUnresolvedType):
            return False
        class_name = self._protocol_type_name(interface_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if class_name not in self._classes:  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            return None
        if actual.name == class_name or self._is_subclass_name(actual.name, class_name):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            return self._class_interface_explicit_bindings_match_actual(  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
                actual.name, interface_type
            )
        if not self._is_runtime_class_interface_type(interface_type):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            return None
        runtime_names = self._runtime_class_interface_class_names(interface_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if runtime_names:
            return actual.name in runtime_names
        target_cls = self._classes.get(class_name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if target_cls is not None:
            surface = self._vref_class_interface_methods_for_target_name(class_name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            if surface:
                return False
        return None

    def _class_interface_explicit_bindings_match_actual(
        self: _TypeHelperHost, actual_name: str, interface_type: HirType
    ) -> bool:
        interface_type = cast(HirType, self._canonical_type(interface_type))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if not isinstance(interface_type, HirConstrainedProtocolType):
            return True
        actual_cls = self._classes.get(actual_name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if actual_cls is None:
            return False
        actual_bindings = actual_cls.associated_type_bindings
        for name, required in interface_type.associated_types.items():
            actual = actual_bindings.get(name)
            if actual is None:
                return False
            if not semantic_types_equal(
                self._canonical_type(actual),  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
                self._canonical_type(required),  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            ):
                return False
        return True

    def _type_id(self: _TypeHelperHost, typ: HirType | None) -> int:
        """Stable compile-time type id for the current static type model."""
        if typ is None:
            name = "unknown"
        elif isinstance(typ, HirPrimitiveType):
            name = typ.kind.name.lower()
        elif isinstance(typ, HirUnresolvedType):
            name = typ.name
        else:
            name = semantic_type_spelling(typ)
        result = 1469598103934665603
        for ch in name:
            result ^= ord(ch)
            result *= 1099511628211
            result &= 0x7FFFFFFFFFFFFFFF
        return result

    def _runtime_type_id(self: _TypeHelperHost, typ: HirType | None) -> int:
        """Type id exposed by ``type(expr)`` for runtime wrapper types."""
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            return self._type_id(self._canonical_type(typ.inner))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        return self._type_id(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract

    def _variant_member_index(
        self: _TypeHelperHost, variant_type: HirVariantType, target_type: HirType
    ) -> int | None:
        indexes = self._variant_member_indexes(variant_type, target_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        return indexes[0] if indexes else None

    def _variant_member_indexes(
        self: _TypeHelperHost, variant_type: HirVariantType, target_type: HirType
    ) -> list[int]:
        target_type = cast(HirType, self._canonical_type(target_type))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        indexes: list[int] = []
        for index, member in enumerate(variant_type.members):
            if self._type_matches(member, target_type):  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
                indexes.append(index)
        return indexes

    def _types_match(
        self: _TypeHelperHost, left: HirType | None, right: HirType | None
    ) -> bool:
        return semantic_types_equal(
            self._canonical_type(left),  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            self._canonical_type(right),  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        )

    def _is_list_iterator_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "list.iterator"

    def _is_array_iterator_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "array.iterator"

    def _iterator_type_metadata(
        self: _TypeHelperHost, typ: HirType
    ) -> HirIteratorTypeMetadata:
        if not isinstance(typ, HirUnresolvedType):
            raise TypeError(f"Expected an iterator type, got {typ}")
        return typ.iterator_metadata

    def _list_iterator_value_type(self: _TypeHelperHost, typ: HirType) -> HirType:
        inner = self._iterator_type_metadata(typ).inner  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if inner is None:
            raise TypeError("list.iterator is missing its element type")
        return inner

    def _array_iterator_value_type(self: _TypeHelperHost, typ: HirType) -> HirType:
        inner = self._iterator_type_metadata(typ).inner  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if inner is None:
            raise TypeError("array.iterator is missing its element type")
        return inner

    def _array_iterator_array_type(
        self: _TypeHelperHost, typ: HirType
    ) -> HirArrayType:
        inner = self._array_iterator_value_type(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        size = self._iterator_type_metadata(typ).array_size  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if size is None:
            raise TypeError("array.iterator is missing its array size")
        return HirArrayType(inner=inner, size=size)

    def _array_iterator_size(self: _TypeHelperHost, typ: HirType) -> int:
        return self._array_size(self._array_iterator_array_type(typ))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract

    def _is_dict_iterator_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "dict.iterator"

    def _is_set_iterator_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "set.iterator"

    def _is_hash_iterator_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        return self._is_dict_iterator_type(typ) or self._is_set_iterator_type(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract

    def _is_dict_view_iterator_type(
        self: _TypeHelperHost, typ: HirType | None
    ) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name in {
            "dict.values.iterator",
            "dict.items.iterator",
        }

    def _is_dict_view_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name in {
            "dict.values",
            "dict.items",
            "dict.values.storage",
            "dict.items.storage",
        }

    def _is_tuple_iterator_type(self: _TypeHelperHost, typ: HirType | None) -> bool:
        return isinstance(typ, HirUnresolvedType) and typ.name == "tuple.iterator"

    def _dict_iterator_value_type(self: _TypeHelperHost, typ: HirType) -> HirType:
        key = self._iterator_type_metadata(typ).key  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if key is None:
            raise TypeError("dict.iterator is missing its key type")
        return key

    def _set_iterator_value_type(self: _TypeHelperHost, typ: HirType) -> HirType:
        inner = self._iterator_type_metadata(typ).inner  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if inner is None:
            raise TypeError("set.iterator is missing its element type")
        return inner

    def _dict_view_iterator_value_type(
        self: _TypeHelperHost, typ: HirType
    ) -> HirType:
        metadata = self._iterator_type_metadata(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        key = metadata.key
        value = metadata.value
        if key is None or value is None:
            iterator_name = (
                typ.name if isinstance(typ, HirUnresolvedType) else "dict view iterator"
            )
            raise TypeError(f"{iterator_name} is missing its key/value type")
        if isinstance(typ, HirUnresolvedType) and typ.name == "dict.values.iterator":
            return value
        return HirTupleType(elements=[key, value])

    def _tuple_iterator_tuple_type(
        self: _TypeHelperHost, typ: HirType
    ) -> HirTupleType:
        elements = self._iterator_type_metadata(typ).elements  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if elements is None:
            raise TypeError("tuple.iterator is missing its element types")
        return HirTupleType(elements=list(elements))

    def _tuple_iterator_value_type(self: _TypeHelperHost, typ: HirType) -> HirType:
        value_type = self._iterator_type_metadata(typ).value_type  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if value_type is None:
            raise TypeError("tuple.iterator is missing its value type")
        return value_type

    def _primitive_method_target(
        self: _TypeHelperHost,
        obj_type: HirType | None,
        method_name: str,
    ) -> str | bool | None:
        if not isinstance(obj_type, HirPrimitiveType):
            return False
        return self._grounding.primitive_method(obj_type.kind.name.lower(), method_name)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract

    def _primitive_binop_target(
        self: _TypeHelperHost,
        expr: HirBinOp,
        left_value: MirVar | None = None,
        right_value: MirVar | None = None,
    ) -> GroundedFunction | None:
        method_name = self._get_operator_method(expr.op)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if method_name not in {
            "__add__",
            "__sub__",
            "__mul__",
            "__truncdiv__",
            "__div__",
            "__mod__",
            "__and__",
            "__or__",
            "__xor__",
            "__lshift__",
            "__rshift__",
            "__eq__",
            "__ne__",
            "__lt__",
            "__le__",
            "__gt__",
            "__ge__",
        }:
            return None
        left_type = self._primitive_type_name(expr.left.resolved_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        right_type = self._primitive_type_name(expr.right.resolved_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if left_type is None and left_value is not None:
            left_type = self._primitive_type_name(mir_hir_type(left_value))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if right_type is None and right_value is not None:
            right_type = self._primitive_type_name(mir_hir_type(right_value))  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if left_type is None or right_type is None:
            return None
        if left_type == "str" or right_type == "str":
            return None
        target = self._grounding.primitive_method_function(  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            left_type, method_name, (right_type,)
        )
        if target is False or target is None:
            return None
        return target if isinstance(target, GroundedFunction) else None

    def _primitive_unary_target(
        self: _TypeHelperHost, expr: HirUnaryOp
    ) -> GroundedFunction | None:
        method_name = {
            "+": "__pos__",
            "-": "__neg__",
            "~": "__invert__",
        }.get(expr.op)
        if method_name is None:
            return None
        operand_type = self._primitive_type_name(expr.operand.resolved_type)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if operand_type is None or operand_type == "str":
            return None
        if method_name == "__neg__" and operand_type == "bool":
            return None
        if method_name == "__invert__" and operand_type.startswith("float"):
            return None
        target = self._grounding.primitive_method_function(  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
            operand_type, method_name, ()
        )
        if target is False or target is None:
            return None
        return target if isinstance(target, GroundedFunction) else None

    def _primitive_type_name(
        self: _TypeHelperHost, typ: HirType | None
    ) -> str | None:
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if isinstance(typ, HirConstType):
            typ = self._canonical_type(typ.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow type-helper host contract
        if isinstance(typ, HirPrimitiveType):
            return typ.kind.name.lower()
        return None
