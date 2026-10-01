"""MIR lowering helpers for variant-specific operations."""

from __future__ import annotations

from typing import cast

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

    _externalize_imported_dependencies: bool = False

    @property
    def _module_name(self) -> str | None:
        """返回独立 variant probe 的兼容模块名。"""

        return cast(str | None, self.__dict__.get("_module_name"))

    @_module_name.setter
    def _module_name(self, value: str | None) -> None:
        self.__dict__["_module_name"] = value
