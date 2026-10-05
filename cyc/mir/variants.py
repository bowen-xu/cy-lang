"""MIR lowering helpers for variant-specific operations."""

from __future__ import annotations

from cyc.mir.exception_context import ExceptionAbiContextMixin
from cyc.mir.interface_type_object_constructors import (
    InterfaceTypeObjectConstructorLoweringMixin,
)
from cyc.mir.type_object_constructor_dispatch import (
    TypeObjectConstructorDispatchLoweringMixin,
)
from cyc.mir.type_object_static_calls import TypeObjectStaticCallLoweringMixin
from cyc.mir.type_object_static_dispatch import TypeObjectStaticDispatchLoweringMixin
from cyc.mir.variant_member_calls import VariantMemberCallLoweringMixin
from cyc.mir.variant_method_calls import VariantMethodCallLoweringMixin
from cyc.mir.variant_type_object_constructors import (
    VariantTypeObjectConstructorLoweringMixin,
)

__all__: list[str] = ["VariantLoweringMixin"]


class VariantLoweringMixin(
    InterfaceTypeObjectConstructorLoweringMixin,
    TypeObjectConstructorDispatchLoweringMixin,
    VariantTypeObjectConstructorLoweringMixin,
    VariantMethodCallLoweringMixin,
    TypeObjectStaticCallLoweringMixin,
    TypeObjectStaticDispatchLoweringMixin,
    VariantMemberCallLoweringMixin,
    ExceptionAbiContextMixin,
):
    """组合 type-object、variant constructor、method 与 member dispatch。"""

    _variant_externalize_imported_dependencies: bool = False
    _variant_module_name: str | None = None

    @property
    def _externalize_imported_dependencies(self) -> bool:
        """Return the standalone variant probe's dependency policy."""

        return self._variant_externalize_imported_dependencies

    @_externalize_imported_dependencies.setter
    def _externalize_imported_dependencies(self, value: bool) -> None:
        self._variant_externalize_imported_dependencies = value

    @property
    def _module_name(self) -> str | None:
        """返回独立 variant probe 的兼容模块名。"""

        return self._variant_module_name

    @_module_name.setter
    def _module_name(self, value: str | None) -> None:
        self._variant_module_name = value
