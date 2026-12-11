"""Validate closed ABI signatures for class interface overloads."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast, override

import cyc.hir.decorators as hir_decorators
from cyc.hir import interface_keys
from cyc.hir.nodes import (
    HirClass,
    HirConstrainedProtocolType,
    HirFunction,
    HirGenericClassType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.semantic_analysis.name_resolution_body_host import (
    BodyNameResolutionMixinBase,
)

__all__: list[str] = ["InterfaceOverloadNameResolutionMixin"]


_InterfaceSignatureKey = tuple[object, ...]


class _MethodKeyBuilder(Protocol):
    def __call__(self, method: HirFunction) -> _InterfaceSignatureKey: ...


class _TypeKeyBuilder(Protocol):
    def __call__(self, typ: HirType | None) -> _InterfaceSignatureKey: ...


_marks_interface = cast(
    Callable[[object], bool],
    hir_decorators.decorators_mark_interface,
)
_marks_overload = cast(
    Callable[[object], bool],
    hir_decorators.decorators_mark_overload,
)
_method_call_key = cast(
    _MethodKeyBuilder,
    interface_keys.interface_method_call_key,
)
_method_slot_key = cast(
    _MethodKeyBuilder,
    interface_keys.interface_method_slot_key,
)
_type_signature_key = cast(
    _TypeKeyBuilder,
    interface_keys.interface_type_signature_key,
)


def _nominal_base_name(typ: HirType) -> str | None:
    if isinstance(
        typ,
        (HirConstrainedProtocolType, HirGenericClassType, HirUnresolvedType),
    ):
        return typ.name
    return None


def _message(*parts: str) -> str:
    return "".join(parts)


class InterfaceOverloadNameResolutionMixin(BodyNameResolutionMixinBase):
    """Verify local and inherited interface overload signature sets."""

    @override
    def _validate_class_interface_overloads(self, cls: HirClass) -> None:
        inherited_signatures, inherited_returns = (
            self._inherited_interface_signatures_by_name(cls)
        )
        seen_signatures: dict[str, set[_InterfaceSignatureKey]] = {}
        local_returns: dict[
            str,
            dict[_InterfaceSignatureKey, _InterfaceSignatureKey],
        ] = {}
        for member in cls.members:
            if not isinstance(member, HirFunction):
                continue
            if member.specialization.interface_slot is not None:
                continue
            if not _marks_interface(member.decorator_calls):
                continue
            source_name = member.source_name or member.name
            signature = self._interface_declaration_signature_key(member)
            call_signature = self._interface_declaration_call_signature_key(member)
            return_signature = _type_signature_key(member.return_type)
            inherited_return = inherited_returns.get(source_name, {}).get(
                call_signature,
            )
            if inherited_return is not None and inherited_return != return_signature:
                raise self._name_error(
                    _message(
                        f"class {cls.name} interface method {source_name} cannot ",
                        "overload by return type only",
                    )
                )
            returns_for_name = local_returns.setdefault(source_name, {})
            local_return = returns_for_name.get(call_signature)
            if local_return is not None and local_return != return_signature:
                raise self._name_error(
                    _message(
                        f"class {cls.name} interface method {source_name} cannot ",
                        "overload by return type only",
                    )
                )
            if local_return is not None and local_return == return_signature:
                raise self._name_error(
                    _message(
                        f"class {cls.name} interface method {source_name} has ",
                        "duplicate closed ABI signature",
                    )
                )
            local_seen = seen_signatures.setdefault(source_name, set())
            inherited_seen = inherited_signatures.get(source_name, set())
            overload_required = bool(local_seen)
            overload_required = overload_required or (
                bool(inherited_seen) and signature not in inherited_seen
            )
            if overload_required and not _marks_overload(member.decorator_calls):
                raise self._name_error(
                    _message(
                        f"class {cls.name} interface method {source_name} overload ",
                        "must be marked @overload",
                    )
                )
            local_seen.add(signature)
            returns_for_name[call_signature] = return_signature

    def _inherited_interface_signatures_by_name(
        self,
        cls: HirClass,
    ) -> tuple[
        dict[str, set[_InterfaceSignatureKey]],
        dict[str, dict[_InterfaceSignatureKey, _InterfaceSignatureKey]],
    ]:
        signatures: dict[str, set[_InterfaceSignatureKey]] = {}
        returns_by_call: dict[
            str,
            dict[_InterfaceSignatureKey, _InterfaceSignatureKey],
        ] = {}
        for base_type in cls.base_types:
            base_name = _nominal_base_name(base_type)
            if base_name is None:
                continue
            base_class = self._classes.get(base_name)
            if base_class is None:
                continue
            self._collect_interface_signatures_by_name(
                base_class,
                signatures,
                returns_by_call,
                owner_name=cls.name,
                inherited=True,
                seen={cls.name},
            )
        return signatures, returns_by_call

    def _collect_interface_signatures_by_name(
        self,
        cls: HirClass,
        signatures: dict[str, set[_InterfaceSignatureKey]],
        returns_by_call: dict[
            str,
            dict[_InterfaceSignatureKey, _InterfaceSignatureKey],
        ],
        *,
        owner_name: str,
        inherited: bool,
        seen: set[str] | None = None,
    ) -> None:
        visited = seen or set()
        if cls.name in visited:
            return
        visited.add(cls.name)
        for base_type in cls.base_types:
            base_name = _nominal_base_name(base_type)
            if base_name is None:
                continue
            base_class = self._classes.get(base_name)
            if base_class is not None:
                self._collect_interface_signatures_by_name(
                    base_class,
                    signatures,
                    returns_by_call,
                    owner_name=owner_name,
                    inherited=inherited,
                    seen=visited,
                )
        for member in cls.members:
            if not isinstance(member, HirFunction):
                continue
            if member.specialization.interface_slot is not None:
                continue
            if not _marks_interface(member.decorator_calls):
                continue
            source_name = member.source_name or member.name
            signature = self._interface_declaration_signature_key(member)
            call_signature = self._interface_declaration_call_signature_key(member)
            return_signature = _type_signature_key(member.return_type)
            returns_for_name = returns_by_call.setdefault(source_name, {})
            previous_return = returns_for_name.get(call_signature)
            if previous_return is not None and previous_return != return_signature:
                qualifier = "inherited " if inherited else ""
                raise self._name_error(
                    _message(
                        f"class {owner_name} {qualifier}interface method ",
                        f"{source_name} cannot overload by return type only",
                    )
                )
            existing_signatures = signatures.setdefault(source_name, set())
            if (
                inherited
                and existing_signatures
                and signature not in existing_signatures
                and not _marks_overload(member.decorator_calls)
            ):
                raise self._name_error(
                    _message(
                        f"class {owner_name} inherited interface method ",
                        f"{source_name} overload must be marked @overload",
                    )
                )
            existing_signatures.add(signature)
            returns_for_name[call_signature] = return_signature

    def _interface_declaration_signature_key(
        self,
        method: HirFunction,
    ) -> _InterfaceSignatureKey:
        return _method_slot_key(method)

    def _interface_declaration_call_signature_key(
        self,
        method: HirFunction,
    ) -> _InterfaceSignatureKey:
        return _method_call_key(method)
