"""Static condition evaluation and type-relation checks for control-flow name resolution."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirBinOp,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirIsinstance,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirRefType,
    HirType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.name_resolution_flow_contract import (
        FlowNameResolutionContext,
    )

    class _FlowNameResolutionMixinBase(FlowNameResolutionContext, ABC):
        pass
else:

    class _FlowNameResolutionMixinBase:
        pass


__all__: list[str] = ["StaticConditionNameResolutionMixin"]


class StaticConditionNameResolutionMixin(_FlowNameResolutionMixinBase, ABC):
    """Evaluate provable conditions and nominal type relations during name resolution."""

    @override
    def _const_bool(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> bool | None:
        static_value = self._static_condition_bool(expr)
        if static_value is not None:
            return static_value
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

    @override
    def _static_condition_bool(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> bool | None:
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

    @override
    def _static_isinstance_bool(
        self: FlowNameResolutionContext,
        expr: HirExpression,
    ) -> bool | None:
        if not isinstance(expr, HirIsinstance):
            return None
        subject_type = self._static_expr_type(expr.expr)
        target_type = self._static_type_annotation(expr.type)
        if subject_type is None or target_type is None:
            return None
        return self._static_type_matches_isinstance(subject_type, target_type)

    @override
    def _static_type_matches_isinstance(
        self: FlowNameResolutionContext,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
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
        if isinstance(subject_type, HirPrimitiveType) and isinstance(
            target_type, HirPrimitiveType
        ):
            return subject_type.kind == target_type.kind
        if isinstance(subject_type, HirUnresolvedType) and isinstance(
            target_type, HirUnresolvedType
        ):
            if subject_type.name == target_type.name:
                return True
            if self._is_static_subclass(subject_type.name, target_type.name):
                return True
            protocol_result = self._static_class_satisfies_protocol(
                subject_type.name, target_type.name
            )
            if protocol_result is not None:
                return protocol_result
            if subject_type.name in self._classes and target_type.name in self._classes:
                interface_result = self._static_class_satisfies_class_interface(
                    subject_type.name,
                    target_type.name,
                )
                if interface_result is not None:
                    return interface_result
                if self._static_class_has_interface_surface(
                    self._classes[target_type.name],
                    seen=set(),
                ):
                    return None
                return False
        return None

    @override
    def _is_static_subclass(
        self: FlowNameResolutionContext,
        cls_name: str,
        base_name: str,
    ) -> bool:
        if cls_name == base_name:
            return True
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = self._classes.get(current_name)
            if current is None:
                continue
            for parent in direct_nominal_base_names(current):
                if parent == base_name:
                    return True
                stack.append(parent)
        return False

    @override
    def _static_class_satisfies_protocol(
        self: FlowNameResolutionContext,
        cls_name: str,
        protocol_name: str,
    ) -> bool | None:
        cls = self._classes.get(cls_name)
        protocol = self._protocols.get(protocol_name)
        if cls is None or protocol is None:
            return None
        if not self._is_static_protocol_simple(protocol, seen=set()):
            return None
        for method in self._static_protocol_methods(protocol, seen=set()):
            if method.body:
                continue
            if not self._static_class_has_method(cls, method.name, seen=set()):
                return False
        return True

    @override
    def _static_class_has_method(
        self: FlowNameResolutionContext,
        cls: HirClass,
        method_name: str,
        seen: set[str],
    ) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        for member in cls.members:
            if (
                isinstance(member, HirFunction)
                and (member.source_name or member.name) == method_name
            ):
                return True
        for base_name in direct_nominal_base_names(cls):
            base = self._classes.get(base_name)
            if base is not None and self._static_class_has_method(
                base, method_name, seen
            ):
                return True
        return False

    @override
    def _static_class_satisfies_class_interface(
        self: FlowNameResolutionContext,
        cls_name: str,
        interface_name: str,
    ) -> bool | None:
        cls = self._classes.get(cls_name)
        interface = self._classes.get(interface_name)
        if cls is None or interface is None:
            return None
        if not self._is_static_class_interface_simple(interface, seen=set()):
            return None
        methods = self._static_class_interface_methods(interface, seen=set())
        if not methods:
            return None
        for method in methods:
            if not self._static_class_has_method(
                cls, method.source_name or method.name, seen=set()
            ):
                return False
        return True

    @override
    def _static_class_has_interface_surface(
        self: FlowNameResolutionContext,
        cls: HirClass,
        seen: set[str],
    ) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        for member in cls.members:
            if isinstance(member, HirFunction) and member.is_interface_abi:
                return True
        for base_name in direct_nominal_base_names(cls):
            base = self._classes.get(base_name)
            if base is not None and self._static_class_has_interface_surface(
                base, seen
            ):
                return True
        return False

    @override
    def _is_static_class_interface_simple(
        self: FlowNameResolutionContext,
        cls: HirClass,
        seen: set[str],
    ) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        if cls.generic_params:
            return False
        for member in cls.members:
            if isinstance(member, HirAssociatedTypeDecl):
                return False
            if (
                isinstance(member, HirFunction)
                and member.is_interface_abi
                and member.generic_params
            ):
                return False
        for base_name in direct_nominal_base_names(cls):
            base = self._classes.get(base_name)
            if base is None:
                return False
            if not self._is_static_class_interface_simple(base, seen):
                return False
        return True

    @override
    def _static_class_interface_methods(
        self: FlowNameResolutionContext,
        cls: HirClass,
        seen: set[str],
    ) -> list[HirFunction]:
        if cls.name in seen:
            return []
        seen.add(cls.name)
        methods: list[HirFunction] = []
        seen_methods: set[str] = set()
        for base_name in direct_nominal_base_names(cls):
            base = self._classes.get(base_name)
            if base is None:
                continue
            for method in self._static_class_interface_methods(base, seen):
                method_name = method.source_name or method.name
                if method_name not in seen_methods:
                    seen_methods.add(method_name)
                    methods.append(method)
        for member in cls.members:
            if not isinstance(member, HirFunction):
                continue
            if not member.is_interface_abi:
                continue
            if any(
                decorator.name == "staticmethod" for decorator in member.decorator_calls
            ):
                continue
            method_name = member.source_name or member.name
            if method_name in seen_methods:
                continue
            seen_methods.add(method_name)
            methods.append(member)
        return methods

    @override
    def _is_static_protocol_simple(
        self: FlowNameResolutionContext,
        protocol: HirProtocol,
        seen: set[str],
    ) -> bool:
        if protocol.name in seen:
            return False
        seen.add(protocol.name)
        if protocol.generic_params or protocol.associated_types:
            return False
        for method in protocol.methods:
            if method.generic_params:
                return False
        for base_type in protocol.base_types:
            if not isinstance(base_type, HirUnresolvedType):
                return False
            base_protocol = self._protocols.get(base_type.name)
            if base_protocol is None or not self._is_static_protocol_simple(
                base_protocol, seen
            ):
                return False
        return True

    @override
    def _static_protocol_methods(
        self: FlowNameResolutionContext,
        protocol: HirProtocol,
        seen: set[str],
    ) -> list[HirProtocolMethod]:
        if protocol.name in seen:
            return []
        seen.add(protocol.name)
        methods: list[HirProtocolMethod] = []
        seen_methods: set[str] = set()
        for base_type in protocol.base_types:
            base_protocol = (
                self._protocols.get(base_type.name)
                if isinstance(base_type, HirUnresolvedType)
                else None
            )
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
