"""Body name resolution 的 interface_overloads 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.name_resolution_bodies import (
    HirClass,
    HirFunction,
    decorators_mark_interface,
    decorators_mark_overload,
    interface_method_call_key,
    interface_method_slot_key,
    interface_type_signature_key,
)


class _BodyNameResolutionInterfaceOverloads:
    """封装 body 名称解析的 interface_overloads 阶段。"""

    def _validate_class_interface_overloads(self, cls: HirClass) -> None:
        inherited_interface_signatures, inherited_returns_by_call = self._inherited_interface_signatures_by_name(cls)
        seen_interface_signatures: dict[str, set[tuple]] = {}
        local_returns_by_call: dict[str, dict[tuple, tuple]] = {}
        for member in cls.members:
            if not isinstance(member, HirFunction):
                continue
            if getattr(member, "_interface_slot_instance", False):
                continue
            if not decorators_mark_interface(getattr(member, "decorator_calls", [])):
                continue
            source_name = member.source_name or member.name
            signature = self._interface_declaration_signature_key(member)
            call_signature = self._interface_declaration_call_signature_key(member)
            return_signature = interface_type_signature_key(member.return_type)
            inherited_return = inherited_returns_by_call.get(source_name, {}).get(call_signature)
            if inherited_return is not None and inherited_return != return_signature:
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} cannot overload by return type only"
                )
            local_returns = local_returns_by_call.setdefault(source_name, {})
            local_return = local_returns.get(call_signature)
            if local_return is not None and local_return != return_signature:
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} cannot overload by return type only"
                )
            if local_return is not None and local_return == return_signature:
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} has duplicate closed ABI signature"
                )
            local_seen = seen_interface_signatures.setdefault(source_name, set())
            inherited_seen = inherited_interface_signatures.get(source_name, set())
            overload_required = source_name in seen_interface_signatures and bool(local_seen)
            overload_required = overload_required or (
                bool(inherited_seen)
                and signature not in inherited_seen
            )
            if overload_required and not decorators_mark_overload(getattr(member, "decorator_calls", [])):
                raise self._name_error(
                    f"class {cls.name} interface method {source_name} overload must be marked @overload"
                )
            local_seen.add(signature)
            local_returns[call_signature] = return_signature

    def _inherited_interface_signatures_by_name(
        self,
        cls: HirClass,
    ) -> tuple[dict[str, set[tuple]], dict[str, dict[tuple, tuple]]]:
        signatures: dict[str, set[tuple]] = {}
        returns_by_call: dict[str, dict[tuple, tuple]] = {}
        for base_type in getattr(cls, "base_types", []) or []:
            base_name = getattr(base_type, "name", None)
            base_cls = getattr(self, "_classes", {}).get(base_name)
            if base_cls is None:
                continue
            self._collect_interface_signatures_by_name(
                base_cls,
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
        signatures: dict[str, set[tuple]],
        returns_by_call: dict[str, dict[tuple, tuple]],
        *,
        owner_name: str,
        inherited: bool,
        seen: set[str] | None = None,
    ) -> None:
        seen = seen or set()
        if cls.name in seen:
            return
        seen.add(cls.name)
        for base_type in getattr(cls, "base_types", []) or []:
            base_name = getattr(base_type, "name", None)
            base_cls = getattr(self, "_classes", {}).get(base_name)
            if base_cls is not None:
                self._collect_interface_signatures_by_name(
                    base_cls,
                    signatures,
                    returns_by_call,
                    owner_name=owner_name,
                    inherited=inherited,
                    seen=seen,
                )
        for member in getattr(cls, "members", []):
            if not isinstance(member, HirFunction):
                continue
            if getattr(member, "_interface_slot_instance", False):
                continue
            if not decorators_mark_interface(getattr(member, "decorator_calls", [])):
                continue
            source_name = member.source_name or member.name
            signature = self._interface_declaration_signature_key(member)
            call_signature = self._interface_declaration_call_signature_key(member)
            return_signature = interface_type_signature_key(member.return_type)
            previous_return = returns_by_call.setdefault(source_name, {}).get(call_signature)
            if previous_return is not None and previous_return != return_signature:
                qualifier = "inherited " if inherited else ""
                raise self._name_error(
                    f"class {owner_name} {qualifier}interface method {source_name} cannot overload by return type only"
                )
            existing_signatures = signatures.setdefault(source_name, set())
            if (
                inherited
                and existing_signatures
                and signature not in existing_signatures
                and not decorators_mark_overload(getattr(member, "decorator_calls", []))
            ):
                raise self._name_error(
                    f"class {owner_name} inherited interface method {source_name} overload must be marked @overload"
                )
            existing_signatures.add(signature)
            returns_by_call[source_name][call_signature] = return_signature

    def _interface_declaration_signature_key(self, method: HirFunction) -> tuple:
        return interface_method_slot_key(method)

    def _interface_declaration_call_signature_key(self, method: HirFunction) -> tuple:
        return interface_method_call_key(method)
