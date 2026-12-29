"""Protocol runtime interface surface and ABI metadata."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import override

from cyc.hir.class_layout import class_linearization, is_interface_only_class
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirConstrainedProtocolType,
    HirExpression,
    HirFunction,
    HirProtocol,
    HirProtocolMethod,
    HirType,
    HirUnresolvedType,
    HirVrefExpr,
    HirVrefType,
)
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase
from cyc.hir.symbol_identity import set_function_source_name
from cyc.hir.type_identity import (
    semantic_type_key,
    semantic_type_spelling,
    semantic_types_equal,
)

__all__: list[str] = ["ProtocolRuntimeSurfaceMixin"]


class ProtocolRuntimeSurfaceMixin(ProtocolInferenceMixinBase):
    """Build the protocol runtime interface surface and cache ABI metadata."""

    @override
    def _cache_protocol_runtime_classes(self) -> None:
        for protocol in self._protocols.values():
            protocol_type = HirUnresolvedType(name=protocol.name)
            protocol.runtime_class_names = [
                class_name
                for class_name in sorted(self._classes)
                if self._class_satisfies_protocol_runtime(
                    HirUnresolvedType(name=class_name), protocol_type
                )
            ]
            runtime_class_names_by_key: dict[str, list[str]] = {}
            protocol_types_by_key = protocol.vref_protocol_types_by_key
            for key, keyed_protocol_type in sorted(protocol_types_by_key.items()):
                runtime_class_names_by_key[key] = [
                    class_name
                    for class_name in sorted(self._classes)
                    if self._class_satisfies_protocol_runtime(
                        HirUnresolvedType(name=class_name), keyed_protocol_type
                    )
                ]
            protocol.runtime_class_names_by_key = runtime_class_names_by_key
        self._cache_class_interface_runtime_classes()

    @override
    def _cache_class_interface_runtime_classes(self) -> None:
        candidates = _ClassInterfaceCandidates.read(self)
        for cls in list(self._classes.values()):
            interface_type = HirUnresolvedType(name=cls.name)
            cls.runtime_class_names = self._classes_satisfying_class_interface(
                interface_type, candidates.names_for(self, interface_type)
            )
            keyed_types = cls.vref_interface_types_by_key
            cls.runtime_class_names_by_key = {
                key: self._classes_satisfying_class_interface(
                    keyed_type, candidates.names_for(self, keyed_type)
                )
                for key, keyed_type in sorted(keyed_types.items())
            }

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._protocol_type_name(typ) in self._protocols

    @override
    def _protocol_type_name(self, typ: HirType | None) -> str | None:
        if typ is None:
            return None
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirConstrainedProtocolType):
            return typ.name
        typ = self._resolve_type(typ)
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirConstrainedProtocolType):
            return typ.name
        return None

    @override
    def _protocol_runtime_key(self, protocol_type: HirType) -> str:
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            protocol_type = self._resolve_type(protocol_type)
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            if isinstance(protocol_type, HirUnresolvedType):
                return protocol_type.name
            return semantic_type_key(protocol_type).stable_text()
        parts = [
            f"{name}_{self._protocol_type_key(typ)}"
            for name, typ in sorted(protocol_type.associated_types.items())
        ]
        return protocol_type.name + "__" + "__".join(parts)

    @override
    def _protocol_type_key(self, typ: HirType) -> str:
        text = semantic_type_spelling(self._resolve_type(typ))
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

    @override
    def _protocol_runtime_bindings(self, protocol_type: HirType) -> dict[str, HirType]:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = (
            self._protocols.get(protocol_name) if protocol_name is not None else None
        )
        if protocol is None:
            return {}
        self._infer_protocol(protocol)
        bindings = self._protocol_associated_type_defaults(protocol)
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            protocol_type = self._resolve_type(protocol_type)
        if isinstance(protocol_type, HirConstrainedProtocolType):
            allowed = {
                decl.name for decl in self._protocol_all_associated_types(protocol)
            }
            for name, typ in protocol_type.associated_types.items():
                if name not in allowed:
                    raise self._type_error_cls(
                        f"protocol {protocol.name} has no associated type {name}"
                    )
                bindings[name] = self._resolve_type(typ)
        return bindings

    @override
    def _protocol_explicit_bindings(self, protocol_type: HirType) -> dict[str, HirType]:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = (
            self._protocols.get(protocol_name) if protocol_name is not None else None
        )
        if protocol is None:
            return {}
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            protocol_type = self._resolve_type(protocol_type)
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            return {}
        self._infer_protocol(protocol)
        allowed = {decl.name for decl in self._protocol_all_associated_types(protocol)}
        bindings: dict[str, HirType] = {}
        for name, typ in protocol_type.associated_types.items():
            if name not in allowed:
                raise self._type_error_cls(
                    f"protocol {protocol.name} has no associated type {name}"
                )
            bindings[name] = self._resolve_type(typ)
        return bindings

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if self._is_protocol_type(typ):
            self._ensure_protocol_can_be_runtime_vref(typ)
            return HirVrefType(inner=typ)
        return typ

    @override
    def _coerce_protocol_value(
        self,
        expected_type: HirType,
        expr: HirExpression,
    ) -> HirExpression:
        expected_type = self._resolve_type(expected_type)
        if not self._is_protocol_type(expected_type):
            return expr
        self._ensure_protocol_can_be_runtime_vref(expected_type)
        if expr.resolved_type is not None and isinstance(
            self._resolve_type(expr.resolved_type),
            HirVrefType,
        ):
            return expr
        wrapped = HirVrefExpr(target=expr, target_type=expected_type)
        self._infer_vref_expr(wrapped)
        return wrapped

    @override
    def _check_protocol_return_value(
        self,
        protocol_type: HirType,
        expr: HirExpression,
    ) -> None:
        protocol_type = self._resolve_type(protocol_type)
        if not self._is_protocol_type(protocol_type):
            return
        self._ensure_protocol_can_be_runtime_vref(protocol_type)
        expr_type = (
            self._resolve_type(expr.resolved_type)
            if expr.resolved_type is not None
            else None
        )
        if isinstance(expr_type, HirVrefType):
            return
        protocol_name = self._protocol_type_name(protocol_type)
        message = (
            f"Cannot return {expr_type} as protocol {protocol_name}; return an "
            + f"existing vref[{protocol_name}] value"
        )
        raise self._type_error_cls(message)

    @override
    def _class_satisfies_protocol(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = (
            self._protocols.get(protocol_name) if protocol_name is not None else None
        )
        cls = self._classes.get(cls_type.name)
        if protocol is None or cls is None:
            return False
        self._infer_class(cls)
        self._infer_protocol(protocol)
        bindings = self._protocol_associated_type_bindings_for_class(protocol, cls)
        required_bindings = self._protocol_explicit_bindings(protocol_type)
        for name, required in required_bindings.items():
            actual = bindings.get(name)
            if actual is None or not semantic_types_equal(
                self._resolve_type(actual),
                self._resolve_type(required),
            ):
                return False
        for associated_type in self._protocol_all_associated_types(protocol):
            if associated_type.name not in bindings:
                return False
        for requirement in self._protocol_all_methods(protocol):
            if (
                self._resolve_protocol_requirement(cls, requirement, bindings) is None
                and self._protocol_default_target(protocol, requirement) is None
            ):
                return False
        return True

    @override
    def _class_satisfies_protocol_runtime(
        self, cls_type: HirUnresolvedType, protocol_type: HirType
    ) -> bool:
        if not self._class_satisfies_protocol(cls_type, protocol_type):
            return False
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = (
            self._protocols.get(protocol_name) if protocol_name is not None else None
        )
        cls = self._classes.get(cls_type.name)
        if protocol is None or cls is None:
            return False
        signature_names = self._protocol_signature_associated_type_names(protocol)
        if not signature_names:
            return True
        runtime_bindings = self._protocol_runtime_bindings(protocol_type)
        if not signature_names <= set(runtime_bindings):
            return False
        bindings = self._protocol_associated_type_bindings_for_class(protocol, cls)
        for name in signature_names:
            binding = bindings.get(name)
            expected = runtime_bindings.get(name)
            if binding is None or expected is None:
                return False
            if not semantic_types_equal(
                self._resolve_type(binding),
                self._resolve_type(expected),
            ):
                return False
        return True

    @override
    def _protocol_all_associated_types(
        self, protocol: HirProtocol
    ) -> list[HirAssociatedTypeDecl]:
        return list(
            protocol.all_associated_types
            if protocol.inference_complete
            else protocol.associated_types
        )

    @override
    def _protocol_associated_type_bindings_for_class(
        self,
        protocol: HirProtocol,
        cls: HirClass,
    ) -> dict[str, HirType]:
        bindings = self._protocol_associated_type_defaults(protocol)
        bindings.update(cls.associated_type_bindings)
        return bindings

    @override
    def _protocol_associated_type_defaults(
        self, protocol: HirProtocol
    ) -> dict[str, HirType]:
        defaults: dict[str, HirType] = {}
        for associated_type in self._protocol_all_associated_types(protocol):
            if associated_type.type_annotation is not None:
                defaults[associated_type.name] = self._resolve_type(
                    associated_type.type_annotation
                )
        return defaults

    @override
    def _protocol_has_signature_associated_types(self, protocol: HirProtocol) -> bool:
        return bool(self._protocol_signature_associated_type_names(protocol))

    @override
    def _protocol_signature_associated_type_names(
        self, protocol: HirProtocol
    ) -> set[str]:
        self._infer_protocol(protocol)
        names: set[str] = set()
        for method in self._protocol_all_methods(protocol):
            for param in method.params:
                names.update(
                    self._type_associated_type_ref_names(param.type_annotation)
                )
            names.update(self._type_associated_type_ref_names(method.return_type))
        return names

    @override
    def _protocol_has_complete_associated_type_defaults(
        self, protocol: HirProtocol
    ) -> bool:
        signature_names = self._protocol_signature_associated_type_names(protocol)
        if not signature_names:
            return True
        defaults = self._protocol_associated_type_defaults(protocol)
        return all(name in defaults for name in signature_names)

    @override
    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = (
            self._protocols.get(protocol_name) if protocol_name is not None else None
        )
        if (
            protocol is not None
            and self._protocol_has_signature_associated_types(protocol)
            and not self._protocol_signature_associated_type_names(protocol)
            <= set(self._protocol_runtime_bindings(protocol_type))
        ):
            message = (
                f"protocol {protocol.name} uses associated types in method "
                + "signatures without complete defaults or explicit runtime bindings"
            )
            raise self._type_error_cls(message)
        if protocol is not None:
            _ = self._protocol_interface_methods(protocol_type)

    @override
    def _protocol_interface_methods(self, protocol_type: HirType) -> list[HirFunction]:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = (
            self._protocols.get(protocol_name) if protocol_name is not None else None
        )
        if protocol is None:
            return []
        self._infer_protocol(protocol)
        key = self._protocol_runtime_key(protocol_type)
        if key == protocol.name:
            return list(protocol.vref_interface_methods)
        methods_by_key = protocol.vref_interface_methods_by_key
        if key not in methods_by_key:
            bindings = self._protocol_runtime_bindings(protocol_type)
            methods_by_key[key] = [
                self._protocol_method_function(
                    protocol,
                    method,
                    runtime_bindings=bindings,
                    interface_key=key,
                )
                for method in self._protocol_all_methods(protocol)
            ]
            protocol_types_by_key = protocol.vref_protocol_types_by_key
            protocol_types_by_key[key] = copy.deepcopy(
                self._resolve_type(protocol_type)
            )
        return list(methods_by_key[key])

    @override
    def _protocol_all_methods(self, protocol: HirProtocol) -> list[HirProtocolMethod]:
        return list(
            protocol.all_methods if protocol.inference_complete else protocol.methods
        )

    @override
    def _protocol_method_function(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        *,
        runtime_bindings: dict[str, HirType] | None = None,
        interface_key: str | None = None,
    ) -> HirFunction:
        signatures = method.function_signatures
        key = interface_key or protocol.name
        existing = signatures.get(key)
        if isinstance(existing, HirFunction):
            return existing
        runtime_bindings = runtime_bindings or self._protocol_associated_type_defaults(
            protocol
        )
        func = HirFunction(
            name=f"{key}__{method.name}",
            generic_params=list(method.generic_params),
            params=[
                self._protocol_runtime_interface_param(param, runtime_bindings)
                for param in method.params
            ],
            return_type=(
                self._substitute_associated_types(method.return_type, runtime_bindings)
                if (
                    method.return_type is not None
                    and self._type_associated_type_ref_names(method.return_type)
                    <= set(runtime_bindings)
                )
                else method.return_type
            ),
            body=[],
        )
        set_function_source_name(func, method.name)
        func.owner_protocol_name = key
        func.owner_protocol_base_name = protocol.name
        signatures[key] = func
        return func


@dataclass(slots=True)
class _ClassInterfaceCandidates:
    """The classes of a class table that a class interface is checked against.

    A class satisfies the interface of a class that is not an interface only by being that
    class or a subclass of it, so that interface is checked against those classes only. Any
    class can satisfy an interface structurally, so an interface is checked against every
    class of the table.

    The candidates are read only while every class of the table is already inferred. A check
    that is skipped would then have resolved a class name and found the class in the inference
    memo, which changes nothing.

    Attributes:
        table_size: Size of the class table the candidates were read from, or ``-1`` while
            every class of the table has to be checked.
        by_target: For each class name, the names of the table's classes that have it as
            their own name or the name of a base, in name order.
    """

    table_size: int = -1
    by_target: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def read(cls, host: ProtocolInferenceMixinBase) -> _ClassInterfaceCandidates:
        """Read the candidates of the class table of ``host``."""

        candidates = cls()
        candidates.reread(host)
        return candidates

    def reread(self, host: ProtocolInferenceMixinBase) -> None:
        """Read the candidates again, for a class table that may have changed."""

        classes = host._classes
        self.table_size = -1
        if not host._class_table_inferred():
            return
        by_target: dict[str, list[str]] = {}
        for name in sorted(classes):
            actual = host._class_of_type(HirUnresolvedType(name=name))
            if actual is None:
                continue
            for ancestor in class_linearization(actual, classes):
                by_target.setdefault(ancestor.name, []).append(name)
        self.by_target = by_target
        self.table_size = len(classes)

    def names_for(
        self, host: ProtocolInferenceMixinBase, interface_type: HirType
    ) -> list[str] | None:
        """Return the classes to check against an interface type, or ``None`` for all of them.

        The table is read again when a class was added since: a list that starts later
        checks the new class too, as it does when every class is checked.

        Args:
            host: The inference mixin that owns the class table.
            interface_type: The class interface a class has to satisfy.

        Returns:
            The names of the classes that can satisfy the interface, in name order, or
            ``None`` when every class of the table can.
        """

        if self.table_size != len(host._classes):
            self.reread(host)
        if self.table_size < 0:
            return None
        classes = host._classes
        class_name = host._class_interface_type_name(interface_type)
        target = classes.get(class_name) if class_name is not None else None
        # Whether the class is an interface is decided here instead of at the first class
        # that is not its subclass. Nothing in between changes the answer from no to yes:
        # every class is inferred, and a class added meanwhile can only give the target a
        # base that has storage. A change from yes to no is read again by the check against
        # each class.
        if target is None or is_interface_only_class(target, classes):
            return None
        return self.by_target.get(target.name, [])
