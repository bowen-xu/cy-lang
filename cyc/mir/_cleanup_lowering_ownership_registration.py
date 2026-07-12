"""Cleanup lowering 的 ownership_registration 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_types_equal

from cyc.mir.cleanup import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirUnresolvedType,
    is_variant_family_type,
)


class _CleanupLoweringOwnershipRegistration:
    """封装 MIR cleanup 的 ownership_registration 阶段。"""

    def _alloc_for_name(self, name: str):
        alloc = self._var_map.get(name)
        if alloc is not None:
            return alloc
        if self._current_func is None:
            return None
        for local in self._current_func.locals:
            if local.name == name:
                return local
        return None

    def _alloc_for_cleanup_name(self, name: str, expected_type):
        alloc = self._alloc_for_name(name)
        if self._cleanup_alloc_matches_type(alloc, expected_type):
            return alloc
        if self._current_func is None or name.startswith("%"):
            return alloc
        for local_name in (f"%{name}_addr", f"%{name}"):
            for local in self._current_func.locals:
                if local.name == local_name and self._cleanup_alloc_matches_type(local, expected_type):
                    return local
        return alloc

    def _cleanup_alloc_matches_type(self, alloc, expected_type) -> bool:
        if alloc is None or expected_type is None:
            return True
        alloc_type = getattr(alloc, "type", None)
        if alloc_type is None:
            return True
        return semantic_types_equal(
            self._canonical_type(alloc_type),
            self._canonical_type(expected_type),
        )

    def _register_owned_container(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            self._cleanup_vars.append(("list", name, typ))
        elif isinstance(typ, HirDictType):
            self._cleanup_vars.append(("dict", name, typ))
        elif isinstance(typ, HirSetType):
            self._cleanup_vars.append(("set", name, typ))

    def _register_owned_array(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirArrayType) and self._type_needs_cleanup(typ):
            self._cleanup_vars.append(("array", name, typ))

    def _register_owned_variant(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if self._variant_needs_cleanup(typ):
            self._cleanup_vars.append(("variant", name, typ))

    def _register_owned_tuple(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirTupleType) and self._tuple_needs_cleanup(typ):
            self._cleanup_vars.append(("tuple", name, typ))

    def _register_owned_callable(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            self._cleanup_vars.append(("callable", name, typ))

    def _register_owned_iterator(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if (
            self._is_list_iterator_type(typ)
            or self._is_hash_iterator_type(typ)
            or self._is_dict_view_iterator_type(typ)
        ):
            self._cleanup_vars.append(("iterator", name, typ))

    def _register_owned_dict_view(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if self._is_dict_view_type(typ):
            self._cleanup_vars.append(("dict_view", name, typ))

    def _register_owned_type_object_result(self, name: str, typ) -> None:
        if self._is_type_object_owned_result_type(typ):
            self._cleanup_vars.append(("type_object_owned_result", name, None))

    def _is_type_object_owned_result_type(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name == "__cy_type_object_owned_result"

    def _variant_has_class_value_member(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if not is_variant_family_type(typ):
            return False
        for member in typ.members:
            member = self._canonical_type(member)
            if isinstance(member, HirUnresolvedType) and member.name in self._class_fields:
                return True
        return False

    def _variant_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if not is_variant_family_type(typ):
            return False
        for member in typ.members:
            if self._type_needs_cleanup(member):
                return True
        return False

    def _type_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return True
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_external_dependency_value_type_names", set()):
            return True
        if isinstance(typ, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if self._is_type_object_owned_result_type(typ):
            return True
        if isinstance(typ, HirArrayType):
            return self._type_needs_cleanup(typ.inner)
        if isinstance(typ, HirTupleType):
            return any(self._type_needs_cleanup(element) for element in typ.elements)
        if is_variant_family_type(typ):
            return self._variant_needs_cleanup(typ)
        return False

    def _tuple_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirTupleType) and any(self._type_needs_cleanup(element) for element in typ.elements)

    def _tuple_member_needs_cleanup(self, typ) -> bool:
        return self._type_needs_cleanup(typ)

    def _discard_class_cleanup_for_var(self, var) -> None:
        var_name = getattr(var, "name", None)
        if var_name is None:
            return
        self._discard_class_cleanup_for_name(var_name)

    def _discard_class_cleanup_for_name(self, var_name: str) -> None:
        for idx in range(len(self._cleanup_vars) - 1, -1, -1):
            kind, name, _ = self._cleanup_vars[idx]
            if kind == "class" and name == var_name:
                del self._cleanup_vars[idx]
                return
