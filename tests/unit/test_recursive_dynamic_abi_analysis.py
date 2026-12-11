"""Verify dynamic exception ABI analysis on recursive types."""

from __future__ import annotations

import unittest
from typing import cast

from cyc.hir.nodes import (
    HirClass,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.lower import MirLowerer


class RecursiveDynamicAbiAnalysisTests(unittest.TestCase):
    """Cyclic references should terminate without missing dynamic callables on other fields."""

    def test_recursive_class_reference_without_dynamic_storage_is_clean(self) -> None:
        lowerer = MirLowerer()
        node = HirClass(name="Node")
        node.field_types = {"next": HirRefType(inner=HirUnresolvedType(name="Node"))}
        lowerer._classes = {"Node": node}  # pyright: ignore[reportPrivateUsage]  # Verify analyzer type environment
        host = cast(FunctionLoweringHost, cast(object, lowerer))
        self.assertFalse(
            host._type_contains_explicit_dynamic_exception_abi(
                HirListType(inner=HirRefType(inner=HirUnresolvedType(name="Node")))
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
        node.field_types = {"next": HirRefType(inner=HirUnresolvedType(name="Node"))}
        lowerer._classes = {"Node": node}  # pyright: ignore[reportPrivateUsage]  # Verify recursive dict keys
        host = cast(FunctionLoweringHost, cast(object, lowerer))
        dictionary = HirDictType(
            key=HirRefType(inner=HirUnresolvedType(name="Node")),
            value=HirFuncType(
                params=[], return_type=HirPrimitiveType(kind=PrimitiveKind.INT64)
            ),
        )
        self.assertFalse(
            host._type_contains_explicit_dynamic_exception_abi(
                dictionary
            )
        )
