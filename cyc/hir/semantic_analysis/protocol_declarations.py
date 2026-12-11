"""Protocol declaration normalization and inheritance merging."""

from __future__ import annotations

from typing import cast, override

from cyc.hir.interface_keys import interface_type_signature_key
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirAssociatedTypeRef,
    HirFunction,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase
from cyc.hir.type_identity import semantic_types_equal

__all__: list[str] = ["ProtocolDeclarationMixin"]


class ProtocolDeclarationMixin(ProtocolInferenceMixinBase):
    """Resolve protocol declarations and merge inherited associated types and methods."""

    @override
    def _infer_protocol(self, protocol: HirProtocol) -> None:
        if id(protocol) in self._inferred_protocols:
            return
        if id(protocol) in self._inferring_protocols:
            if protocol.inference_complete:
                return
            raise self._type_error_cls(
                f"protocol inheritance cycle involving {protocol.name}"
            )
        self._inferring_protocols.add(id(protocol))
        try:
            protocol.base_types = [
                self._resolve_protocol_base_type(protocol, base)
                for base in protocol.base_types
            ]
            associated_type_seen: set[str] = set()
            all_associated_types: list[HirAssociatedTypeDecl] = []
            seen: set[str] = set()
            interface_methods: list[HirFunction] = []
            all_methods: list[HirProtocolMethod] = []
            for base_type in protocol.base_types:
                if not isinstance(base_type, HirUnresolvedType):
                    raise self._type_error_cls(
                        f"protocol {protocol.name} has an invalid resolved base type"
                    )
                base_protocol = self._protocols[base_type.name]
                self._infer_protocol(base_protocol)
                for associated_type in self._protocol_all_associated_types(
                    base_protocol
                ):
                    self._add_protocol_associated_type(
                        protocol,
                        associated_type,
                        associated_type_seen,
                        all_associated_types,
                    )
                for method in self._protocol_all_methods(base_protocol):
                    self._add_protocol_requirement(protocol, method, seen, all_methods)
            local_associated_types: set[str] = set()
            for associated_type in protocol.associated_types:
                if associated_type.name in local_associated_types:
                    message = (
                        f"protocol {protocol.name} defines duplicate associated type "
                        + f"{associated_type.name}"
                    )
                    raise self._type_error_cls(message)
                local_associated_types.add(associated_type.name)
                if associated_type.type_annotation is not None:
                    associated_names = {
                        decl.name
                        for decl in [*all_associated_types, *protocol.associated_types]
                    }
                    if self._type_mentions_associated_name(
                        associated_type.type_annotation, associated_names
                    ):
                        message = (
                            f"protocol {protocol.name} associated type "
                            + f"{associated_type.name} default cannot reference "
                            + "another associated type"
                        )
                        raise self._type_error_cls(message)
                    associated_type.type_annotation = self._resolve_type(
                        associated_type.type_annotation
                    )
                    if self._type_contains_associated_type_ref(
                        associated_type.type_annotation
                    ):
                        message = (
                            f"protocol {protocol.name} associated type "
                            + f"{associated_type.name} default cannot reference "
                            + "another associated type"
                        )
                        raise self._type_error_cls(message)
                self._add_protocol_associated_type(
                    protocol,
                    associated_type,
                    associated_type_seen,
                    all_associated_types,
                    prefer_incoming=True,
                )
            self._check_unresolved_associated_type_default_conflicts(
                protocol, all_associated_types
            )
            protocol.all_associated_types = all_associated_types
            local_seen: set[str] = set()
            for method in protocol.methods:
                if method.name in local_seen:
                    raise self._type_error_cls(
                        f"protocol {protocol.name} defines duplicate method {method.name}"
                    )
                local_seen.add(method.name)
                method.declaring_protocol_name = protocol.name
                self._infer_protocol_method(protocol, method)
                self._add_protocol_requirement(protocol, method, seen, all_methods)
            for method in all_methods:
                interface_methods.append(
                    self._protocol_method_function(protocol, method)
                )
            protocol.all_methods = all_methods
            protocol.vref_interface_methods = interface_methods
            for method in all_methods:
                default_func = self._protocol_default_target(protocol, method)
                if default_func is not None:
                    self._infer_function(default_func)
            protocol.inference_complete = True
            self._inferred_protocols.add(id(protocol))
        finally:
            self._inferring_protocols.discard(id(protocol))

    @override
    def _infer_protocol_method(
        self, protocol: HirProtocol, method: HirProtocolMethod
    ) -> None:
        for param in method.params:
            if param.type_annotation is not None:
                param.type_annotation = self._resolve_protocol_signature_type(
                    protocol, param.type_annotation
                )
            if param.default is not None:
                raise self._type_error_cls(
                    f"protocol method {protocol.name}.{method.name} cannot define default values"
                )
            if param.is_args or param.is_kwargs:
                raise self._type_error_cls(
                    f"protocol method {protocol.name}.{method.name} cannot use *args or **kwargs"
                )
        if method.return_type is not None:
            method.return_type = self._resolve_protocol_signature_type(
                protocol, method.return_type
            )

    @override
    def _resolve_protocol_signature_type(
        self, protocol: HirProtocol, typ: HirType
    ) -> HirType:
        associated_names = {
            decl.name for decl in self._protocol_all_associated_types(protocol)
        }
        return self._map_type(
            typ,
            lambda item: self._resolve_protocol_signature_type_leaf(
                protocol, item, associated_names
            ),
        )

    @override
    def _resolve_protocol_signature_type_leaf(
        self,
        protocol: HirProtocol,
        typ: HirType,
        associated_names: set[str],
    ) -> HirType:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            if typ.protocol_name not in {"Self", protocol.name}:
                return typ
            if typ.name not in associated_names:
                raise self._type_error_cls(
                    f"protocol {protocol.name} has no associated type {typ.name}"
                )
            return HirAssociatedTypeRef(protocol_name=protocol.name, name=typ.name)
        if isinstance(typ, HirUnresolvedType) and typ.name in associated_names:
            return HirAssociatedTypeRef(protocol_name=protocol.name, name=typ.name)
        return typ

    @override
    def _resolve_protocol_base_type(
        self, protocol: HirProtocol, base_type: HirType
    ) -> HirUnresolvedType:
        base_type = self._resolve_type(base_type)
        if (
            not isinstance(base_type, HirUnresolvedType)
            or base_type.name not in self._protocols
        ):
            name = (
                base_type.name
                if isinstance(base_type, HirUnresolvedType)
                else type(base_type).__name__
            )
            raise self._type_error_cls(
                f"protocol {protocol.name} base {name} must be a protocol"
            )
        if base_type.name == protocol.name:
            raise self._type_error_cls(
                f"protocol inheritance cycle involving {protocol.name}"
            )
        return base_type

    @override
    def _add_protocol_associated_type(
        self,
        protocol: HirProtocol,
        associated_type: HirAssociatedTypeDecl,
        seen: set[str],
        all_associated_types: list[HirAssociatedTypeDecl],
        *,
        prefer_incoming: bool = False,
    ) -> None:
        if associated_type.name in seen:
            existing_index = next(
                index
                for index, existing in enumerate(all_associated_types)
                if existing.name == associated_type.name
            )
            existing = all_associated_types[existing_index]
            merged = self._merge_associated_type_decl(
                protocol,
                existing,
                associated_type,
                prefer_incoming=prefer_incoming,
            )
            all_associated_types[existing_index] = merged
            return
        seen.add(associated_type.name)
        all_associated_types.append(associated_type)

    @override
    def _merge_associated_type_decl(
        self,
        protocol: HirProtocol,
        existing: HirAssociatedTypeDecl,
        incoming: HirAssociatedTypeDecl,
        *,
        prefer_incoming: bool = False,
    ) -> HirAssociatedTypeDecl:
        existing_default = existing.type_annotation
        incoming_default = incoming.type_annotation
        existing_conflict = existing.default_conflict
        incoming_conflict = incoming.default_conflict
        if prefer_incoming:
            return incoming
        if existing_conflict:
            return existing
        if incoming_conflict:
            return incoming
        if existing_default is None:
            return incoming
        if incoming_default is None:
            return existing
        if not semantic_types_equal(
            self._resolve_type(existing_default),
            self._resolve_type(incoming_default),
        ):
            conflict = HirAssociatedTypeDecl(name=existing.name)
            conflict.default_conflict = True
            return conflict
        return existing

    @override
    def _check_unresolved_associated_type_default_conflicts(
        self,
        protocol: HirProtocol,
        associated_types: list[HirAssociatedTypeDecl],
    ) -> None:
        for associated_type in associated_types:
            if associated_type.default_conflict:
                message = (
                    f"protocol {protocol.name} defines conflicting associated type "
                    + f"default {associated_type.name}"
                )
                raise self._type_error_cls(message)

    @override
    def _add_protocol_requirement(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        seen: set[str],
        all_methods: list[HirProtocolMethod],
    ) -> None:
        if method.name in seen:
            existing_index = next(
                index
                for index, existing in enumerate(all_methods)
                if existing.name == method.name
            )
            existing = all_methods[existing_index]
            if not self._protocol_method_signatures_match(existing, method):
                raise self._type_error_cls(
                    f"protocol {protocol.name} defines conflicting method {method.name}"
                )
            if method.body:
                all_methods[existing_index] = method
            return
        seen.add(method.name)
        all_methods.append(method)

    @override
    def _protocol_method_signatures_match(
        self, left: HirProtocolMethod, right: HirProtocolMethod
    ) -> bool:
        if len(left.params) != len(right.params):
            return False
        for lparam, rparam in zip(left.params, right.params):
            if lparam.name != rparam.name:
                return False
            if self._protocol_declaration_signature_key(
                lparam.type_annotation
            ) != self._protocol_declaration_signature_key(rparam.type_annotation):
                return False
        left_return = left.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        right_return = right.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        return self._protocol_declaration_signature_key(
            left_return
        ) == self._protocol_declaration_signature_key(right_return)

    @override
    def _protocol_declaration_signature_key(self, typ: HirType | None) -> object:
        return self._normalize_protocol_declaration_key(
            self._protocol_signature_key(typ)
        )

    @override
    def _normalize_protocol_declaration_key(self, key: object) -> object:
        if isinstance(key, tuple):
            parts = cast(tuple[object, ...], key)
            if len(parts) == 3 and parts[0] == "associated":
                return ("associated", parts[2])
            return tuple(
                self._normalize_protocol_declaration_key(part) for part in parts
            )
        return key

    @override
    def _protocol_signature_key(self, typ: HirType | None) -> object:
        return interface_type_signature_key(typ, resolve_type=self._resolve_type)
