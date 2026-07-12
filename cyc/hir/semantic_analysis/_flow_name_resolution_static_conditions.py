"""Flow name resolution 的 static_conditions 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.name_resolution_flow import (
    ConstEvalError,
    HirAssociatedTypeDecl,
    HirBinOp,
    HirClass,
    HirCrefType,
    HirFunction,
    HirIsinstance,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirRefType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    decorators_mark_staticmethod,
    direct_nominal_base_names,
    eval_const_expr,
)


class _FlowNameResolutionStaticConditions:
    """封装名称解析控制流的 static_conditions 阶段。"""

    def _const_bool(self, expr) -> bool | None:
        static_value = self._static_condition_bool(expr)
        if static_value is not None:
            return static_value
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

    def _static_condition_bool(self, expr) -> bool | None:
        isinstance_value = self._static_isinstance_bool(expr)
        if isinstance_value is not None:
            return isinstance_value
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            operand_value = self._static_condition_bool(expr.operand)
            if operand_value is not None:
                return not operand_value
            return None
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left = self._static_condition_bool(expr.left)
            if expr.op == "and":
                if left is False:
                    return False
                if left is True:
                    return self._static_condition_bool(expr.right)
                return None
            if left is True:
                return True
            if left is False:
                return self._static_condition_bool(expr.right)
            return None
        return None

    def _static_isinstance_bool(self, expr) -> bool | None:
        if not isinstance(expr, HirIsinstance):
            return None
        subject_type = self._static_expr_type(expr.expr)
        target_type = self._static_type_annotation(expr.type)
        if subject_type is None or target_type is None:
            return None
        return self._static_type_matches_isinstance(subject_type, target_type)

    def _static_type_matches_isinstance(self, subject_type, target_type) -> bool | None:
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            subject_type = subject_type.inner
        if isinstance(target_type, (HirUnionType, HirVariantType)):
            saw_static = False
            for member in target_type.members:
                result = self._static_type_matches_isinstance(subject_type, member)
                if result is True:
                    return True
                if result is not None:
                    saw_static = True
            return False if saw_static else None
        if isinstance(subject_type, HirPrimitiveType) and isinstance(target_type, HirPrimitiveType):
            return subject_type.kind == target_type.kind
        if isinstance(subject_type, HirUnresolvedType) and isinstance(target_type, HirUnresolvedType):
            if subject_type.name == target_type.name:
                return True
            if self._is_static_subclass(subject_type.name, target_type.name):
                return True
            protocol_result = self._static_class_satisfies_protocol(subject_type.name, target_type.name)
            if protocol_result is not None:
                return protocol_result
            classes = getattr(self, "_classes", {})
            if subject_type.name in classes and target_type.name in classes:
                interface_result = self._static_class_satisfies_class_interface(
                    subject_type.name,
                    target_type.name,
                )
                if interface_result is not None:
                    return interface_result
                if self._static_class_has_interface_surface(classes[target_type.name], seen=set()):
                    return None
                return False
        return None

    def _is_static_subclass(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        classes = getattr(self, "_classes", {})
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = classes.get(current_name)
            if current is None:
                continue
            for parent in direct_nominal_base_names(current):
                if parent == base_name:
                    return True
                stack.append(parent)
        return False

    def _static_class_satisfies_protocol(self, cls_name: str, protocol_name: str) -> bool | None:
        classes = getattr(self, "_classes", {})
        protocols = getattr(self, "_protocols", {})
        cls = classes.get(cls_name)
        protocol = protocols.get(protocol_name)
        if cls is None or protocol is None:
            return None
        if not self._is_static_protocol_simple(protocol, seen=set()):
            return None
        for method in self._static_protocol_methods(protocol, seen=set()):
            if getattr(method, "body", None):
                continue
            if not self._static_class_has_method(cls, method.name, seen=set()):
                return False
        return True

    def _static_class_has_method(self, cls: HirClass, method_name: str, seen: set[str]) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        for member in cls.members:
            if isinstance(member, HirFunction) and (member.source_name or member.name) == method_name:
                return True
        classes = getattr(self, "_classes", {})
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is not None and self._static_class_has_method(base, method_name, seen):
                return True
        return False

    def _static_class_satisfies_class_interface(self, cls_name: str, interface_name: str) -> bool | None:
        classes = getattr(self, "_classes", {})
        cls = classes.get(cls_name)
        interface = classes.get(interface_name)
        if cls is None or interface is None:
            return None
        if not self._is_static_class_interface_simple(interface, seen=set()):
            return None
        methods = self._static_class_interface_methods(interface, seen=set())
        if not methods:
            return None
        for method in methods:
            if not self._static_class_has_method(cls, method.source_name or method.name, seen=set()):
                return False
        return True

    def _static_class_has_interface_surface(self, cls: HirClass, seen: set[str]) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        for member in cls.members:
            if isinstance(member, HirFunction) and getattr(member, "is_interface_abi", False):
                return True
        classes = getattr(self, "_classes", {})
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is not None and self._static_class_has_interface_surface(base, seen):
                return True
        return False

    def _is_static_class_interface_simple(self, cls: HirClass, seen: set[str]) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        if getattr(cls, "generic_params", None):
            return False
        for member in getattr(cls, "members", []):
            if isinstance(member, HirAssociatedTypeDecl):
                return False
            if isinstance(member, HirFunction) and getattr(member, "is_interface_abi", False):
                if getattr(member, "generic_params", None):
                    return False
        classes = getattr(self, "_classes", {})
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is None:
                return False
            if not self._is_static_class_interface_simple(base, seen):
                return False
        return True

    def _static_class_interface_methods(self, cls: HirClass, seen: set[str]) -> list[HirFunction]:
        if cls.name in seen:
            return []
        seen.add(cls.name)
        classes = getattr(self, "_classes", {})
        methods: list[HirFunction] = []
        seen_methods: set[str] = set()
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is None:
                continue
            for method in self._static_class_interface_methods(base, seen):
                method_name = method.source_name or method.name
                if method_name not in seen_methods:
                    seen_methods.add(method_name)
                    methods.append(method)
        for member in getattr(cls, "members", []):
            if not isinstance(member, HirFunction):
                continue
            if not getattr(member, "is_interface_abi", False):
                continue
            if decorators_mark_staticmethod(getattr(member, "decorator_calls", [])):
                continue
            method_name = member.source_name or member.name
            if method_name in seen_methods:
                continue
            seen_methods.add(method_name)
            methods.append(member)
        return methods

    def _is_static_protocol_simple(self, protocol: HirProtocol, seen: set[str]) -> bool:
        if protocol.name in seen:
            return False
        seen.add(protocol.name)
        if protocol.generic_params or protocol.associated_types:
            return False
        protocols = getattr(self, "_protocols", {})
        for method in protocol.methods:
            if method.generic_params:
                return False
        for base_type in getattr(protocol, "base_types", []) or []:
            if not isinstance(base_type, HirUnresolvedType):
                return False
            base_protocol = protocols.get(base_type.name)
            if base_protocol is None or not self._is_static_protocol_simple(base_protocol, seen):
                return False
        return True

    def _static_protocol_methods(self, protocol: HirProtocol, seen: set[str]) -> list[HirProtocolMethod]:
        if protocol.name in seen:
            return []
        seen.add(protocol.name)
        protocols = getattr(self, "_protocols", {})
        methods: list[HirProtocolMethod] = []
        seen_methods: set[str] = set()
        for base_type in getattr(protocol, "base_types", []) or []:
            base_protocol = protocols.get(base_type.name) if isinstance(base_type, HirUnresolvedType) else None
            if base_protocol is None:
                continue
            for method in self._static_protocol_methods(base_protocol, seen):
                if method.name not in seen_methods:
                    seen_methods.add(method.name)
                    methods.append(method)
        for method in protocol.methods:
            if method.name not in seen_methods:
                seen_methods.add(method.name)
                methods.append(method)
        return methods
