"""Shared type resolution and assignability checks for HIR analysis."""

from __future__ import annotations

import copy

from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.type_normalization import normalize_union_type, normalize_variant_type


class TypeCheckSupportMixin:
    """Type shape helpers used by ``TypeInferrer`` and semantic mixins."""

    _type_error_cls = TypeError

    def _resolve_type(self, t: HirType) -> HirType:
        """Resolve a type node to its concrete form."""
        if isinstance(t, HirUnresolvedType):
            primitives = {
                'int8': PrimitiveKind.INT8, 'int16': PrimitiveKind.INT16,
                'int32': PrimitiveKind.INT32, 'int64': PrimitiveKind.INT64,
                'uint8': PrimitiveKind.UINT8, 'uint16': PrimitiveKind.UINT16,
                'uint32': PrimitiveKind.UINT32, 'uint64': PrimitiveKind.UINT64,
                'float32': PrimitiveKind.FLOAT32, 'float64': PrimitiveKind.FLOAT64,
                'bool': PrimitiveKind.BOOL, 'str': PrimitiveKind.STR,
                'None': PrimitiveKind.NONETYPE, 'NoneType': PrimitiveKind.NONETYPE,
            }
            if t.name in primitives:
                return HirPrimitiveType(kind=primitives[t.name])
            scoped_alias = self._scoped_class_alias_target(t)
            if scoped_alias is not None:
                return HirUnresolvedType(name=scoped_alias.name)
            scoped_type_alias = self._scoped_type_alias_target(t)
            if scoped_type_alias is not None:
                return self._resolve_type_alias_target(t.name, scoped_type_alias)
            class_alias = getattr(self, "_class_aliases", {}).get(t.name)
            if class_alias is not None:
                return HirUnresolvedType(name=class_alias.name)
            type_alias = getattr(self, "_type_aliases", {}).get(t.name)
            if type_alias is not None:
                return self._resolve_type_alias_target(t.name, type_alias)
            return t
        if isinstance(t, HirAssociatedTypeRef):
            return t
        if isinstance(t, HirConstrainedProtocolType):
            t.associated_types = {
                name: self._resolve_type(typ)
                for name, typ in t.associated_types.items()
            }
            return t
        if isinstance(t, HirRefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirCrefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirVrefType):
            t.inner = self._resolve_type(t.inner)
            if self._is_protocol_type(t.inner):
                self._ensure_protocol_can_be_runtime_vref(t.inner)
            return t
        if isinstance(t, HirUrefType):
            return t
        if isinstance(t, HirFuncType):
            t.params = [self._resolve_type(param) for param in t.params]
            t.return_type = self._resolve_type(t.return_type) if t.return_type else None
            return t
        if isinstance(t, HirConstType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirTypeObjectType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirListType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirDictType):
            t.key = self._resolve_type(t.key)
            t.value = self._resolve_type(t.value)
            return t
        if isinstance(t, HirSetType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirTupleType):
            t.elements = [self._resolve_type(e) for e in t.elements]
            return t
        if isinstance(t, HirArrayType):
            t.inner = self._resolve_type(t.inner)
            t.size = self._resolve_array_size(t.size)
            return t
        if isinstance(t, HirVariantType):
            t.members = [self._resolve_type(m) for m in t.members]
            return normalize_variant_type(t, self._resolve_type)
        if isinstance(t, HirUnionType):
            t.members = [self._resolve_type(m) for m in t.members]
            return normalize_union_type(t, self._resolve_type)
        return t

    def _scoped_class_alias_target(self, t: HirUnresolvedType) -> HirClass | None:
        scope = getattr(t, "scope", None)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_class_alias", None)
            if isinstance(alias, HirClass):
                return alias
        return None

    def _scoped_type_alias_target(self, t: HirUnresolvedType) -> HirType | None:
        scope = getattr(t, "scope", None)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirTypeAlias):
            return target.target_type
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_type_alias", None)
            if isinstance(alias, HirTypeAlias):
                return alias.target_type
        return None

    def _resolve_type_alias_target(self, alias_name: str, target_type: HirType) -> HirType:
        resolving = getattr(self, "_resolving_type_aliases", set())
        if alias_name in resolving:
            raise self._type_error_cls(f"cyclic type alias involving {alias_name}")
        resolving.add(alias_name)
        self._resolving_type_aliases = resolving
        try:
            return self._resolve_type(copy.deepcopy(target_type))
        finally:
            resolving.remove(alias_name)

    def _check_assignable(self, declared: HirType, inferred: HirType):
        """Check if inferred type is assignable to declared type."""
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if self._is_none_type(inferred):
            if self._is_none_type(declared) or isinstance(declared, (HirRefType, HirUrefType, HirVrefType)):
                return
            raise self._type_error_cls(f"Cannot assign None to {declared}")
        if isinstance(declared, HirConstType):
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(inferred, HirConstType):
            self._check_assignable(declared, inferred.inner)
            return
        if isinstance(declared, HirTypeObjectType):
            if isinstance(inferred, HirTypeObjectType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUrefType):
            if isinstance(inferred, (HirUrefType, HirRefType)):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to uref")
        if isinstance(declared, HirRefType):
            if isinstance(inferred, HirRefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirCrefType):
            if isinstance(inferred, HirCrefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(declared, HirVrefType):
            if isinstance(inferred, HirVrefType):
                if repr(self._resolve_type(declared.inner)) == repr(self._resolve_type(inferred.inner)):
                    return
                self._check_assignable(declared.inner, inferred.inner)
                return
            declared_inner = self._resolve_type(declared.inner)
            if (
                self._is_protocol_type(declared_inner)
                and isinstance(inferred, HirUnresolvedType)
                and self._class_satisfies_protocol(inferred, declared_inner)
            ):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}; construct it with vref[{declared.inner}](...)")
        if isinstance(declared, HirListType) and isinstance(inferred, HirListType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirDictType) and isinstance(inferred, HirDictType):
            if isinstance(inferred.key, HirUnresolvedType) and inferred.key.name == '?':
                return
            self._check_hashable_runtime_type(declared.key, "dict key")
            self._check_assignable(declared.key, inferred.key)
            self._check_assignable(declared.value, inferred.value)
            return
        if isinstance(declared, HirSetType) and isinstance(inferred, HirSetType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_hashable_runtime_type(declared.inner, "set element")
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirArrayType) and isinstance(inferred, HirArrayType):
            self._check_assignable(declared.inner, inferred.inner)
            declared_size = self._resolve_array_size(declared.size)
            inferred_size = self._resolve_array_size(inferred.size)
            if declared_size == '...' or inferred_size == '...' or declared_size == inferred_size:
                if declared_size == '...' and inferred_size != '...':
                    declared.size = inferred_size
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirVariantType):
            if isinstance(inferred, HirVariantType):
                if len(declared.members) != len(inferred.members):
                    raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
                for declared_member, inferred_member in zip(declared.members, inferred.members):
                    if repr(self._resolve_type(declared_member)) != repr(self._resolve_type(inferred_member)):
                        raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
                return
            if self._select_variant_member(declared, inferred) is not None:
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUnionType):
            self._check_assignable(HirVariantType(members=declared.members), inferred)
            return
        if self._is_protocol_type(declared):
            if isinstance(inferred, HirUnresolvedType) and self._class_satisfies_protocol(inferred, declared):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to protocol {declared.name}")
        if isinstance(declared, HirPrimitiveType) and isinstance(inferred, HirPrimitiveType):
            if declared.kind == inferred.kind:
                return
            integer_kinds = {
                PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
                PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            }
            if declared.kind in integer_kinds and inferred.kind in integer_kinds:
                return
            if declared.kind in (PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64) and inferred.kind in (PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64):
                return
            if declared.kind == PrimitiveKind.FLOAT64 and inferred.kind in (PrimitiveKind.INT64, PrimitiveKind.INT32):
                return
            raise self._type_error_cls(
                f"Cannot assign {self._kind_name(inferred)} to {self._kind_name(declared)}"
            )
        if isinstance(declared, HirUnresolvedType) and isinstance(inferred, HirUnresolvedType):
            if declared.name == inferred.name or self._is_subclass(inferred.name, declared.name):
                return
            raise self._type_error_cls(f"Cannot assign {inferred.name} to {declared.name}")
        if repr(self._resolve_type(declared)) == repr(self._resolve_type(inferred)):
            return
        if isinstance(declared, HirTupleType) and isinstance(inferred, HirTupleType):
            if len(declared.elements) != len(inferred.elements):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            for d, i in zip(declared.elements, inferred.elements):
                self._check_assignable(d, i)
            return
        raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")

    def _check_function_value_runtime_escape(self, declared: HirType, value, *, context: str = "assignment") -> None:
        declared = self._resolve_type(declared)
        if isinstance(declared, HirConstType):
            self._check_function_value_runtime_escape(declared.inner, value, context=context)
            return
        if isinstance(declared, HirListType) and isinstance(value, HirListLiteral):
            for element in value.elements:
                self._check_function_value_runtime_escape(declared.inner, element, context="container")
            return
        if isinstance(declared, HirTupleType) and isinstance(value, HirTupleLiteral):
            for element_type, element in zip(declared.elements, value.elements):
                nested_context = "return" if context == "return" else "container"
                self._check_function_value_runtime_escape(element_type, element, context=nested_context)
            return
        if isinstance(declared, HirDictType) and isinstance(value, HirDictLiteral):
            for key, item in value.entries:
                self._check_function_value_runtime_escape(declared.key, key, context="container")
                self._check_function_value_runtime_escape(declared.value, item, context="container")
            return
        if isinstance(declared, HirSetType) and isinstance(value, HirSetLiteral):
            for element in value.elements:
                self._check_function_value_runtime_escape(declared.inner, element, context="container")
            return
        if not isinstance(declared, HirFuncType):
            return
        func = self._function_value_target(value)
        if func is None:
            return
        self._ensure_function_inferred(func)
        if not getattr(func, "captured_by_ref", None):
            return
        if context not in {"return", "container"}:
            return
        captured = ", ".join(decl.name for decl in func.captured_by_ref)
        if context == "return":
            raise self._type_error_cls(
                f"Cannot return runtime callable {func.name}; it captures local variable(s) by reference: {captured}"
            )
        raise self._type_error_cls(
            f"Cannot store runtime callable {func.name} in a container; it captures local variable(s) by reference: {captured}"
        )

    def _function_value_target(self, value) -> HirFunction | None:
        if not isinstance(value, HirNameRef):
            return None
        if isinstance(value.resolved_def, HirFunction):
            return value.resolved_def
        if isinstance(value.resolved_def, HirVarDecl):
            target = getattr(value.resolved_def, "_function_alias", None)
            if isinstance(target, HirFunction):
                return target
        return None

    def _is_none_type(self, t: HirType) -> bool:
        t = self._resolve_type(t)
        return isinstance(t, HirPrimitiveType) and t.kind == PrimitiveKind.NONETYPE

    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        t = self._resolve_type(t)
        supported = {
            PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
            PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64, PrimitiveKind.BOOL, PrimitiveKind.STR,
        }
        if isinstance(t, HirUnresolvedType) and t.name == '?':
            return
        if isinstance(t, HirPrimitiveType) and t.kind in supported:
            return
        if isinstance(t, HirFuncType):
            raise self._type_error_cls(
                f"{role} callable type {t} is not hashable; runtime callable uses std::function-style copied closure values"
            )
        if isinstance(t, HirUnresolvedType) and t.name in self._classes:
            self._check_hashable_class_type(t, role)
            return
        raise self._type_error_cls(f"{role} type {t} is not supported by the current raw-buffer hash runtime")

    def _check_hashable_class_type(self, typ: HirUnresolvedType, role: str) -> None:
        cls = self._classes.get(typ.name)
        if cls is None:
            raise self._type_error_cls(f"{role} type {typ} is not a known class")

        hash_overloads = lookup_method_overloads(cls, "__hash__", self._classes)
        if hash_overloads is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __hash__(self) -> int64")
        hash_func = hash_overloads.resolve(
            [],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if hash_func is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __hash__(self) -> int64")
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), hash_func.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))

        eq_overloads = lookup_method_overloads(cls, "__eq__", self._classes)
        if eq_overloads is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __eq__(self, other: cref[{typ.name}]) -> bool")
        eq_func = eq_overloads.resolve(
            [HirCrefType(inner=typ)],
            {},
            resolve_type=self._resolve_type,
            check_assignable=self._check_assignable,
            skip_self=True,
        )
        if eq_func is None:
            raise self._type_error_cls(f"{role} type {typ.name} must define __eq__(self, other: cref[{typ.name}]) -> bool")
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.BOOL), eq_func.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))

    def _resolve_array_size(self, size):
        if size == '...' or size is None:
            return size
        if isinstance(size, int):
            return size
        if isinstance(size, HirLiteral) and size.kind == 'int':
            return int(size.value)
        if isinstance(size, HirExpression):
            try:
                value = eval_const_expr(size)
            except ConstEvalError as exc:
                raise self._type_error_cls("Array size must be a compile-time integer") from exc
            if isinstance(value, bool) or not isinstance(value, int):
                raise self._type_error_cls("Array size must be a compile-time integer")
            return int(value)
        raise self._type_error_cls("Array size must be a compile-time integer")

    def _is_subclass(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        seen = {cls_name}
        current = self._classes.get(cls_name)
        while current and isinstance(getattr(current, "base_type", None), HirUnresolvedType):
            parent = current.base_type.name
            if parent == base_name:
                return True
            if parent in seen:
                return False
            seen.add(parent)
            current = self._classes.get(parent)
        return False
