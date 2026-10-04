"""MIR cleanup 所有权登记与 storage 查找。"""

from __future__ import annotations

from typing import cast

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import (
    CleanupEntry,
    CleanupLoweringContext,
    mir_hir_type,
    required_current_function,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirFunction, MirVar

__all__: list[str] = ["CleanupOwnershipRegistrationLoweringMixin"]


class CleanupOwnershipRegistrationLoweringMixin:
    """登记需要按作用域逆序释放的 owned MIR storage。"""

    def _alloc_for_name(self: CleanupLoweringContext, name: str) -> MirVar | None:
        allocation = self._var_map.get(name)
        if allocation is not None:
            return allocation
        current_function = cast(MirFunction | None, self._current_func)
        if current_function is None:
            return None
        return next(
            (local for local in current_function.locals if local.name == name),
            None,
        )

    def _alloc_for_cleanup_name(
        self: CleanupLoweringContext,
        name: str,
        expected_type: HirType | None,
    ) -> MirVar | None:
        allocation = self._alloc_for_name(name)
        if self._cleanup_alloc_matches_type(allocation, expected_type):
            return allocation
        if name.startswith("%"):
            return allocation

        current_function = required_current_function(self._current_func)
        candidate_names = {f"%{name}_addr", f"%{name}"}
        return next(
            (
                local
                for local in current_function.locals
                if local.name in candidate_names
                and self._cleanup_alloc_matches_type(local, expected_type)
            ),
            allocation,
        )

    def _cleanup_alloc_matches_type(
        self: CleanupLoweringContext,
        allocation: MirVar | None,
        expected_type: HirType | None,
    ) -> bool:
        if allocation is None or expected_type is None:
            return True
        allocation_type = mir_hir_type(allocation)
        if allocation_type is None:
            return True
        return semantic_types_equal(
            self._canonical_type(allocation_type),
            self._canonical_type(expected_type),
        )

    def _register_owned_container(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirListType):
            self._cleanup_vars.append(CleanupEntry("list", name, canonical_type))
        elif isinstance(canonical_type, HirDictType):
            self._cleanup_vars.append(CleanupEntry("dict", name, canonical_type))
        elif isinstance(canonical_type, HirSetType):
            self._cleanup_vars.append(CleanupEntry("set", name, canonical_type))

    def _register_owned_array(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirArrayType) and self._type_needs_cleanup(
            canonical_type
        ):
            self._cleanup_vars.append(CleanupEntry("array", name, canonical_type))

    def _register_owned_variant(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if self._variant_needs_cleanup(canonical_type):
            self._cleanup_vars.append(CleanupEntry("variant", name, canonical_type))

    def _register_owned_tuple(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirTupleType) and self._tuple_needs_cleanup(
            canonical_type
        ):
            self._cleanup_vars.append(CleanupEntry("tuple", name, canonical_type))

    def _register_owned_callable(
        self: FunctionLoweringHost,
        name: str,
        value_type: HirType | None,
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if isinstance(canonical_type, HirFuncType):
            self._cleanup_vars.append(CleanupEntry("callable", name, canonical_type))

    def _register_owned_iterator(
        self: CleanupLoweringContext, name: str, value_type: HirType | None
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if (
            self._is_list_iterator_type(canonical_type)
            or self._is_hash_iterator_type(canonical_type)
            or self._is_dict_view_iterator_type(canonical_type)
        ):
            self._cleanup_vars.append(CleanupEntry("iterator", name, canonical_type))

    def _register_owned_dict_view(
        self: CleanupLoweringContext, name: str, value_type: HirType | None
    ) -> None:
        canonical_type = self._canonical_type(value_type)
        if self._is_dict_view_type(canonical_type):
            self._cleanup_vars.append(CleanupEntry("dict_view", name, canonical_type))

    def _register_owned_type_object_result(
        self: CleanupLoweringContext,
        name: str,
        value_type: HirType | None,
    ) -> None:
        if self._is_type_object_owned_result_type(value_type):
            self._cleanup_vars.append(
                CleanupEntry("type_object_owned_result", name, None)
            )

    def _is_type_object_owned_result_type(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)
        return (
            isinstance(canonical_type, HirUnresolvedType)
            and canonical_type.name == "__cy_type_object_owned_result"
        )

    def _variant_has_class_value_member(
        self: CleanupLoweringContext, value_type: HirType
    ) -> bool:
        canonical_type = self._canonical_type(value_type)
        if not is_variant_family_type(canonical_type):
            return False
        variant_type = cast(HirVariantType | HirUnionType, canonical_type)
        return any(
            member_type.name in self._class_fields
            for member in variant_type.members
            if isinstance(
                member_type := self._canonical_type(member),
                HirUnresolvedType,
            )
        )

    def _variant_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)
        if not is_variant_family_type(canonical_type):
            return False
        variant_type = cast(HirVariantType | HirUnionType, canonical_type)
        return any(self._type_needs_cleanup(member) for member in variant_type.members)

    def _type_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)
        if canonical_type is None:
            return False
        if isinstance(canonical_type, HirUnresolvedType):
            return (
                canonical_type.name in self._class_fields
                or canonical_type.name in self._external_dependency_value_type_names
                or self._is_type_object_owned_result_type(canonical_type)
            )
        if isinstance(
            canonical_type,
            (HirListType, HirDictType, HirSetType, HirFuncType),
        ):
            return True
        if isinstance(canonical_type, HirArrayType):
            return self._type_needs_cleanup(canonical_type.inner)
        if isinstance(canonical_type, HirTupleType):
            return any(
                self._type_needs_cleanup(element) for element in canonical_type.elements
            )
        if is_variant_family_type(canonical_type):
            return self._variant_needs_cleanup(canonical_type)
        return False

    def _tuple_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        canonical_type = self._canonical_type(value_type)
        return isinstance(canonical_type, HirTupleType) and any(
            self._type_needs_cleanup(element) for element in canonical_type.elements
        )

    def _tuple_member_needs_cleanup(
        self: CleanupLoweringContext, value_type: HirType | None
    ) -> bool:
        return self._type_needs_cleanup(value_type)

    def _discard_class_cleanup_for_var(
        self: CleanupLoweringContext, variable: MirVar
    ) -> None:
        self._discard_class_cleanup_for_name(variable.name)

    def _discard_class_cleanup_for_name(
        self: CleanupLoweringContext, variable_name: str
    ) -> None:
        for index in range(len(self._cleanup_vars) - 1, -1, -1):
            entry = self._cleanup_vars[index]
            if entry.kind == "class" and entry.variable_name == variable_name:
                del self._cleanup_vars[index]
                return
