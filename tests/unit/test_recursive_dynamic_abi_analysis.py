"""Verify dynamic exception ABI analysis on recursive types."""

from __future__ import annotations

import unittest
from typing import cast

from cyc.hir.nodes import (
    HirClass,
    HirFuncType,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.lower import MirLowerer


def _make_std_container_class(
    name: str,
    template_name: str,
    type_args: list[HirType],
    field_name: str,
    field_type: HirType,
) -> HirClass:
    """Create a synthetic stdlib container class specialization for ABI probes."""

    template = HirClass(name=template_name)
    template.provenance.is_std_prelude = True
    cls = HirClass(name=name)
    cls.provenance.is_std_prelude = True
    cls.is_generic_class_instance = True
    cls.generic_class_template = template
    cls.generic_type_args = tuple(type_args)
    cls.direct_field_types = {field_name: field_type}
    cls.field_types = {field_name: field_type}
    return cls


class RecursiveDynamicAbiAnalysisTests(unittest.TestCase):
    """Cyclic references should terminate without missing dynamic callables on other fields."""

    def test_recursive_class_reference_without_dynamic_storage_is_clean(self) -> None:
        lowerer = MirLowerer()
        node = HirClass(name="Node")
        node_ref = HirRefType(inner=HirUnresolvedType(name="Node"))
        node.field_types = {"next": node_ref}
        list_cls = _make_std_container_class(
            "std_list__ref_Node",
            "list",
            [node_ref],
            "__data",
            HirPtrType(inner=node_ref),
        )
        lowerer._classes = {"Node": node, list_cls.name: list_cls}  # pyright: ignore[reportPrivateUsage]  # Verify analyzer type environment
        host = cast(FunctionLoweringHost, cast(object, lowerer))
        self.assertFalse(
            host._type_contains_explicit_dynamic_exception_abi(
                HirUnresolvedType(name=list_cls.name)
            )
        )

    def test_recursive_class_still_detects_callable_field(self) -> None:
        lowerer = MirLowerer()
        node = HirClass(name="Node")
        node.field_types = {
            "next": HirRefType(inner=HirUnresolvedType(name="Node")),
            "handler": HirFuncType(
                params=[], return_type=HirPrimitiveType(kind=PrimitiveKind.INT64)
            ),
        }
        lowerer._classes = {"Node": node}  # pyright: ignore[reportPrivateUsage]  # Verify analyzer type environment
        host = cast(FunctionLoweringHost, cast(object, lowerer))
        self.assertTrue(
            host._type_contains_explicit_dynamic_exception_abi(
                HirUnresolvedType(name="Node")
            )
        )

    def test_mutually_recursive_classes_do_not_hide_dynamic_fields(self) -> None:
        lowerer = MirLowerer()
        first = HirClass(name="First")
        second = HirClass(name="Second")
        first.field_types = {"next": HirRefType(inner=HirUnresolvedType(name="Second"))}
        second.field_types = {
            "next": HirRefType(inner=HirUnresolvedType(name="First")),
            "handler": HirFuncType(
                params=[], return_type=HirPrimitiveType(kind=PrimitiveKind.INT64)
            ),
        }
        lowerer._classes = {"First": first, "Second": second}  # pyright: ignore[reportPrivateUsage]  # Verify mutually recursive type environment
        host = cast(FunctionLoweringHost, cast(object, lowerer))
        self.assertTrue(
            host._type_contains_explicit_dynamic_exception_abi(
                HirUnresolvedType(name="First")
            )
        )

    def test_callable_dict_with_recursive_key_terminates(self) -> None:
        lowerer = MirLowerer()
        node = HirClass(name="Node")
        node_ref = HirRefType(inner=HirUnresolvedType(name="Node"))
        node.field_types = {"next": node_ref}
        callable_type = HirFuncType(
            params=[], return_type=HirPrimitiveType(kind=PrimitiveKind.INT64)
        )
        dict_cls = _make_std_container_class(
            "std_dict__ref_Node_fn",
            "dict",
            [node_ref, callable_type],
            "__values",
            HirPtrType(inner=callable_type),
        )
        lowerer._classes = {"Node": node, dict_cls.name: dict_cls}  # pyright: ignore[reportPrivateUsage]  # Verify recursive dict keys
        host = cast(FunctionLoweringHost, cast(object, lowerer))
        dictionary = HirUnresolvedType(name=dict_cls.name)
        self.assertFalse(
            host._type_contains_explicit_dynamic_exception_abi(
                dictionary
            )
        )
