"""Structural protocol helpers used by HIR type inference."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirCall,
    HirFunction,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirRefType,
    HirCrefType,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)


class ProtocolInferenceMixin:
    """Resolve currently supported structural sequence/iterator protocols."""

    def _infer_protocol(self, protocol: HirProtocol) -> None:
        if id(protocol) in getattr(self, "_inferred_protocols", set()):
            return
        if id(protocol) in getattr(self, "_inferring_protocols", set()):
            raise self._type_error_cls(f"protocol inheritance cycle involving {protocol.name}")
        self._inferring_protocols.add(id(protocol))
        try:
            protocol.base_types = [self._resolve_protocol_base_type(protocol, base) for base in getattr(protocol, "base_types", [])]
            seen: set[str] = set()
            interface_methods = []
            all_methods: list[HirProtocolMethod] = []
            for base_type in protocol.base_types:
                base_protocol = self._protocols[base_type.name]
                self._infer_protocol(base_protocol)
                for method in self._protocol_all_methods(base_protocol):
                    self._add_protocol_requirement(protocol, method, seen, all_methods)
            local_seen: set[str] = set()
            for method in protocol.methods:
                if method.name in local_seen:
                    raise self._type_error_cls(f"protocol {protocol.name} defines duplicate method {method.name}")
                local_seen.add(method.name)
                self._infer_protocol_method(protocol, method)
                self._add_protocol_requirement(protocol, method, seen, all_methods)
            for method in all_methods:
                interface_methods.append(self._protocol_method_function(protocol, method))
            protocol._all_methods = all_methods
            protocol._vref_interface_methods = interface_methods
            self._inferred_protocols.add(id(protocol))
        finally:
            self._inferring_protocols.discard(id(protocol))

    def _infer_protocol_method(self, protocol: HirProtocol, method: HirProtocolMethod) -> None:
        for param in method.params:
            if param.type_annotation is not None:
                param.type_annotation = self._resolve_type(param.type_annotation)
            if param.default is not None:
                raise self._type_error_cls(f"protocol method {protocol.name}.{method.name} cannot define default values")
            if param.is_args or param.is_kwargs:
                raise self._type_error_cls(f"protocol method {protocol.name}.{method.name} cannot use *args or **kwargs")
        if method.return_type is not None:
            method.return_type = self._resolve_type(method.return_type)

    def _resolve_protocol_base_type(self, protocol: HirProtocol, base_type: HirType) -> HirUnresolvedType:
        base_type = self._resolve_type(base_type)
        if not isinstance(base_type, HirUnresolvedType) or base_type.name not in getattr(self, "_protocols", {}):
            name = getattr(base_type, "name", base_type)
            raise self._type_error_cls(f"protocol {protocol.name} base {name} must be a protocol")
        if base_type.name == protocol.name:
            raise self._type_error_cls(f"protocol inheritance cycle involving {protocol.name}")
        return base_type

    def _add_protocol_requirement(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        seen: set[str],
        all_methods: list[HirProtocolMethod],
    ) -> None:
        if method.name in seen:
            existing = next(existing for existing in all_methods if existing.name == method.name)
            if not self._protocol_method_signatures_match(existing, method):
                raise self._type_error_cls(f"protocol {protocol.name} defines conflicting method {method.name}")
            return
        seen.add(method.name)
        all_methods.append(method)

    def _protocol_method_signatures_match(self, left: HirProtocolMethod, right: HirProtocolMethod) -> bool:
        if len(left.params) != len(right.params):
            return False
        for lparam, rparam in zip(left.params, right.params):
            if lparam.name != rparam.name:
                return False
            if repr(self._resolve_type(lparam.type_annotation)) != repr(self._resolve_type(rparam.type_annotation)):
                return False
        left_return = left.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        right_return = right.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return repr(self._resolve_type(left_return)) == repr(self._resolve_type(right_return))

    def _normalize_class_protocol_impls(self, cls) -> None:
        if getattr(cls, "_protocol_impls_normalized", False):
            return
        base_type = self._resolve_type(getattr(cls, "base_type", None))
        protocol_impls = [
            self._resolve_type(protocol_type)
            for protocol_type in getattr(cls, "protocol_impls", [])
        ]
        if self._is_protocol_type(base_type):
            protocol_impls.insert(0, base_type)
            base_type = None
        if isinstance(base_type, HirUnresolvedType) and base_type.name in getattr(self, "_protocols", {}):
            protocol_impls.insert(0, base_type)
            base_type = None
        if (
            isinstance(base_type, HirUnresolvedType)
            and base_type.name not in self._classes
            and base_type.name not in BUILTIN_EXCEPTIONS
        ):
            raise self._type_error_cls(f"Unknown base class {base_type.name} for class {cls.name}")
        seen: set[str] = set()
        normalized_impls = []
        for protocol_type in protocol_impls:
            protocol_type = self._resolve_type(protocol_type)
            if not self._is_protocol_type(protocol_type):
                name = getattr(protocol_type, "name", protocol_type)
                raise self._type_error_cls(
                    f"class {cls.name} can inherit at most one class; additional base {name} must be a protocol"
                )
            if protocol_type.name in seen:
                continue
            seen.add(protocol_type.name)
            normalized_impls.append(protocol_type)
        cls.base_type = base_type
        cls.protocol_impls = normalized_impls
        cls._protocol_impls_normalized = True

    def _check_explicit_protocol_impls(self, cls) -> None:
        self._normalize_class_protocol_impls(cls)
        for protocol_type in getattr(cls, "protocol_impls", []):
            if not self._class_satisfies_protocol(HirUnresolvedType(name=cls.name), protocol_type):
                raise self._type_error_cls(f"class {cls.name} does not satisfy protocol {protocol_type.name}")

    def _cache_protocol_runtime_classes(self) -> None:
        for protocol in getattr(self, "_protocols", {}).values():
            protocol_type = HirUnresolvedType(name=protocol.name)
            protocol._runtime_class_names = [
                class_name
                for class_name in sorted(getattr(self, "_classes", {}))
                if self._class_satisfies_protocol(HirUnresolvedType(name=class_name), protocol_type)
            ]

    def _is_protocol_type(self, typ: HirType) -> bool:
        typ = self._resolve_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_protocols", {})

    def _protocol_storage_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if self._is_protocol_type(typ):
            return HirVrefType(inner=typ)
        return typ

    def _coerce_protocol_value(self, expected_type: HirType, expr):
        expected_type = self._resolve_type(expected_type)
        if not self._is_protocol_type(expected_type):
            return expr
        if isinstance(self._resolve_type(getattr(expr, "resolved_type", None)), HirVrefType):
            return expr
        wrapped = HirVrefExpr(target=expr, target_type=expected_type)
        self._infer_vref_expr(wrapped)
        return wrapped

    def _check_protocol_return_value(self, protocol_type: HirType, expr) -> None:
        protocol_type = self._resolve_type(protocol_type)
        if not self._is_protocol_type(protocol_type):
            return
        expr_type = self._resolve_type(getattr(expr, "resolved_type", None))
        if isinstance(expr_type, HirVrefType):
            return
        raise self._type_error_cls(
            f"Cannot return {expr_type} as protocol {protocol_type.name}; return an existing vref[{protocol_type.name}] value"
        )

    def _class_satisfies_protocol(self, cls_type: HirUnresolvedType, protocol_type: HirUnresolvedType) -> bool:
        protocol = getattr(self, "_protocols", {}).get(protocol_type.name)
        cls = self._classes.get(cls_type.name)
        if protocol is None or cls is None:
            return False
        self._infer_class(cls)
        self._infer_protocol(protocol)
        for requirement in self._protocol_all_methods(protocol):
            if self._resolve_protocol_requirement(cls, requirement) is None:
                return False
        return True

    def _protocol_interface_methods(self, protocol_type: HirUnresolvedType) -> list[HirFunction]:
        protocol = getattr(self, "_protocols", {}).get(protocol_type.name)
        if protocol is None:
            return []
        self._infer_protocol(protocol)
        return list(getattr(protocol, "_vref_interface_methods", []))

    def _protocol_all_methods(self, protocol: HirProtocol) -> list[HirProtocolMethod]:
        return list(getattr(protocol, "_all_methods", protocol.methods))

    def _protocol_method_function(self, protocol: HirProtocol, method: HirProtocolMethod) -> HirFunction:
        signatures = getattr(method, "_function_signatures", None)
        if signatures is None:
            signatures = {}
            method._function_signatures = signatures
        existing = signatures.get(protocol.name)
        if isinstance(existing, HirFunction):
            return existing
        func = HirFunction(
            name=f"{protocol.name}__{method.name}",
            generic_params=list(method.generic_params),
            params=list(method.params),
            return_type=method.return_type,
            body=[],
        )
        func.source_name = method.name
        func._owner_protocol_name = protocol.name
        signatures[protocol.name] = func
        return func

    def _resolve_protocol_requirement(self, cls, requirement: HirProtocolMethod) -> HirFunction | None:
        call = HirCall(
            callee=HirNameRef(name=requirement.name),
            args=[
                self._protocol_dummy_arg(param)
                for param in requirement.params
                if param.name != "self"
            ],
        )
        method = self._resolve_method_by_call(cls, requirement.name, call)
        if method is None:
            return None
        expected_return = requirement.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        actual_return = method.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        try:
            self._check_assignable(expected_return, actual_return)
        except Exception:
            return None
        return method

    def _protocol_dummy_arg(self, param) -> HirNameRef:
        arg = HirNameRef(name=f"__protocol_arg_{param.name}")
        arg.resolved_type = self._resolve_type(param.type_annotation) if param.type_annotation is not None else HirUnresolvedType(name="?")
        return arg

    def _sequence_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        len_method = self._resolve_method_by_call(cls, "__len__", HirCall(callee=HirNameRef(name="__len__"), args=[]))
        getitem_call = HirCall(
            callee=HirNameRef(name="__getitem__"),
            args=[HirLiteral(value=0, kind="int")],
        )
        getitem_call.args[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        getitem = self._resolve_method_by_call(cls, "__getitem__", getitem_call)
        if len_method is None or getitem is None:
            return None
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), self._resolve_type(len_method.return_type))
        return len_method, getitem

    def _resolve_sequence_getitem(self, obj_type: HirType, expr: HirSubscript) -> HirFunction | None:
        owner_type = self._protocol_owner_type(obj_type)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), expr.index.resolved_type)
        call = HirCall(callee=HirNameRef(name="__getitem__"), args=[expr.index])
        return self._resolve_method_by_call(cls, "__getitem__", call)

    def _iterator_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        iter_method = self._resolve_method_by_call(cls, "__iter__", HirCall(callee=HirNameRef(name="__iter__"), args=[]))
        next_method = self._resolve_method_by_call(cls, "__next__", HirCall(callee=HirNameRef(name="__next__"), args=[]))
        if iter_method is None or next_method is None:
            return None
        iter_return = self._resolve_type(iter_method.return_type) if iter_method.return_type else None
        if iter_return is None:
            raise self._type_error_cls(f"{cls.name}.__iter__ must return an iterator value")
        return iter_method, next_method

    def _protocol_owner_type(self, typ: HirType) -> HirType | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            typ = self._resolve_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._classes:
            return typ
        return None
