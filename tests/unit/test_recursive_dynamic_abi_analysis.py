"""验证递归类型上的动态异常 ABI 分析。"""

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
    """循环引用应终止，且不能漏掉其他字段的动态 callable。"""

    def test_recursive_class_reference_without_dynamic_storage_is_clean(self) -> None:
        lowerer = MirLowerer()
        node = HirClass(name="Node")
        node.field_types = {"next": HirRefType(inner=HirUnresolvedType(name="Node"))}
        lowerer._classes = {"Node": node}  # pyright: ignore[reportPrivateUsage]  # 验证分析器的类型环境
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
        lowerer._classes = {"Node": node}  # pyright: ignore[reportPrivateUsage]  # 验证分析器的类型环境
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
        lowerer._classes = {"First": first, "Second": second}  # pyright: ignore[reportPrivateUsage]  # 验证互递归类型环境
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
        lowerer._classes = {"Node": node}  # pyright: ignore[reportPrivateUsage]  # 验证递归字典 key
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
