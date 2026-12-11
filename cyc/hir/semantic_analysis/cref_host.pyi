"""Declare class-binding capabilities consumed by the cref type support responsibility."""

from collections.abc import Callable

from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirTupleType,
    HirType,
    HirVarDecl,
)

__all__: list[str] = ["CrefTypeSupportHost"]


class CrefTypeSupportHost:
    """Declare mutable class indices required by cref type support."""

    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...

    @property
    def _const_method_self(self) -> bool: ...
    @_const_method_self.setter
    def _const_method_self(self, value: bool) -> None: ...
    _infer_expr: Callable[[HirExpression], None]
    _resolve_type: Callable[[HirType | None], HirType | None]
    _is_none_type: Callable[[HirType], bool]
    def _tuple_homogeneous_lvalue_type(
        self, typ: HirTupleType
    ) -> HirType | None: ...
    _is_slice_type: Callable[[HirType | None], bool]
    def _except_binding_has_object_field(
        self, except_decl: HirVarDecl, field_name: str
    ) -> bool: ...
