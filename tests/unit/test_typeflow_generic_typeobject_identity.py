"""覆盖泛型类型对象和运行期类型对象变量的适配身份。"""

from __future__ import annotations

import unittest
from typing import cast

from cyc.hir import nodes as hir
from cyc.hir.scope_contract import SemanticScopeView
from typeflow.adapters import CyHIRAdapter
from typeflow.domain import AbstractValue, TypeEnv
from typeflow.engine import TypeFlowEngine
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Deref,
    IndexAccess,
    Invoke,
    Literal,
    Name,
    NewObject,
    TypeLiteral,
)


class GenericTypeObjectIdentityTests(unittest.TestCase):
    """具体泛型绑定高于同名变量，而普通类型对象变量仍按运行期值调用。"""

    def test_explicit_generic_binding_precedes_shadowed_variable(self) -> None:
        ref = hir.HirNameRef("T", resolved_def=hir.HirVarDecl("T"))
        ref.generic_type_object_type = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        call = hir.HirCall(callee=ref, args=[])

        self.assertEqual(CyHIRAdapter().adapt_expr(ref), TypeLiteral("int64"))
        self.assertEqual(CyHIRAdapter().adapt_expr(call), Invoke(TypeLiteral("int64")))

    def test_generic_binding_precedes_local_class_alias_on_call(self) -> None:
        declaration = hir.HirVarDecl("T")
        declaration.class_alias_target = hir.HirClass("Box")
        ref = hir.HirNameRef("T", resolved_def=declaration)
        call = hir.HirCall(callee=ref, args=[])

        self.assertEqual(CyHIRAdapter().adapt_expr(call), NewObject("Box"))
        ref.generic_type_object_type = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        self.assertEqual(CyHIRAdapter().adapt_expr(call), Invoke(TypeLiteral("int64")))

    def test_bound_value_subscript_does_not_mutate_hir(self) -> None:
        """值下标适配不改变原始 HIR。"""
        index = hir.HirLiteral(0)
        node = hir.HirGenericClassTypeObjectExpr(
            "values",
            [cast(hir.HirType, cast(object, index))],
            resolved_def=hir.HirVarDecl("values"),
        )
        node.scope = cast(
            "SemanticScopeView[hir.HirNode, hir.HirNode]",
            cast(object, hir.HirScope(parent=None)),
        )

        self.assertEqual(
            CyHIRAdapter().adapt_expr(node), IndexAccess(Name("values"), Literal(0))
        )
        self.assertIsNone(node.subscript_fallback)
        self.assertIsNone(index.scope)

    def test_nested_value_subscript_uses_bound_scope(self) -> None:
        """嵌套值下标沿已绑定作用域还原。"""
        scope = hir.HirScope(parent=None)
        scope.define("keys", hir.HirVarDecl("keys"))
        scope.define("index", hir.HirVarDecl("index"))
        node = hir.HirGenericClassTypeObjectExpr(
            "values",
            [hir.HirGenericClassType("keys", [hir.HirUnresolvedType("index")])],
            resolved_def=hir.HirVarDecl("values"),
        )
        node.scope = cast(
            "SemanticScopeView[hir.HirNode, hir.HirNode]", cast(object, scope)
        )
        self.assertEqual(
            CyHIRAdapter().adapt_expr(node),
            IndexAccess(Name("values"), IndexAccess(Name("keys"), Name("index"))),
        )
        self.assertIsNone(node.subscript_fallback)

    def test_existing_subscript_fallback_takes_precedence(self) -> None:
        """已推导的下标 fallback 保持优先。"""
        fallback = hir.HirSubscript(hir.HirNameRef("other"), hir.HirLiteral(1))
        node = hir.HirGenericClassTypeObjectExpr(
            "values",
            [hir.HirUnresolvedType("key")],
            subscript_fallback=fallback,
            resolved_def=hir.HirVarDecl("values"),
        )
        self.assertEqual(
            CyHIRAdapter().adapt_expr(node), IndexAccess(Name("other"), Literal(1))
        )
        self.assertIs(node.subscript_fallback, fallback)

    def test_existing_call_fallback_takes_precedence(self) -> None:
        """已解析的调用 fallback 保持优先。"""
        node = hir.HirGenericClassTypeObjectExpr(
            "values",
            [hir.HirUnresolvedType("key")],
            resolved_def=hir.HirVarDecl("values"),
        )
        call = hir.HirCall(hir.HirNameRef("answer"), [])
        node.call_metadata.fallback = call
        adapter = CyHIRAdapter()
        self.assertEqual(adapter.adapt_expr(node), adapter.adapt_expr(call))
        self.assertIs(node.call_metadata.fallback, call)
        self.assertIsNone(node.subscript_fallback)

    def test_bound_generic_shaped_call_uses_indexed_value(self) -> None:
        """推断前保留已绑定值的下标和零参调用歧义。"""
        index = hir.HirLiteral(0)
        node = hir.HirGenericClassConsExpr(
            "values",
            [cast(hir.HirType, cast(object, index))],
            args=[],
            resolved_def=hir.HirVarDecl("values"),
        )
        node.scope = cast(
            "SemanticScopeView[hir.HirNode, hir.HirNode]",
            cast(object, hir.HirScope(parent=None)),
        )
        self.assertEqual(
            CyHIRAdapter().adapt_expr(node),
            Invoke(IndexAccess(Name("values"), Literal(0)), allow_ref_deref=True),
        )
        self.assertIsNone(node.call_metadata.fallback)
        self.assertIsNone(index.scope)

    def test_bound_index_call_preserves_ambiguity(self) -> None:
        """表达式索引的已绑定值也按下标结果判定零参操作。"""
        values = hir.HirNameRef("values", resolved_def=hir.HirVarDecl("values"))
        call = hir.HirCall(hir.HirSubscript(values, hir.HirLiteral(0)), [])
        self.assertEqual(
            CyHIRAdapter().adapt_expr(call),
            Invoke(IndexAccess(Name("values"), Literal(0)), allow_ref_deref=True),
        )

    def test_nested_bound_index_call_preserves_ambiguity(self) -> None:
        """嵌套下标沿绑定到值的泛型形状根保留零参歧义。"""
        root = hir.HirGenericClassTypeObjectExpr(
            "values",
            [cast(hir.HirType, cast(object, hir.HirLiteral(0)))],
            resolved_def=hir.HirVarDecl("values"),
        )
        call = hir.HirCall(hir.HirSubscript(root, hir.HirLiteral(0)), [])
        self.assertEqual(
            CyHIRAdapter().adapt_expr(call),
            Invoke(
                IndexAccess(IndexAccess(Name("values"), Literal(0)), Literal(0)),
                allow_ref_deref=True,
            ),
        )

    def test_nested_index_respects_resolved_fallback_and_type_object(self) -> None:
        """泛型形状节点应以已解析 fallback 和类型身份为准。"""
        adapter = CyHIRAdapter()
        values = hir.HirNameRef("values", resolved_def=hir.HirVarDecl("values"))
        root = hir.HirGenericClassTypeObjectExpr(
            "values",
            [hir.HirUnresolvedType("key")],
            resolved_def=hir.HirVarDecl("values"),
            subscript_fallback=hir.HirSubscript(values, hir.HirLiteral(0)),
        )
        call = hir.HirCall(hir.HirSubscript(root, hir.HirLiteral(0)), [])
        self.assertEqual(
            adapter.adapt_expr(call),
            Invoke(
                IndexAccess(IndexAccess(Name("values"), Literal(0)), Literal(0)),
                allow_ref_deref=True,
            ),
        )
        root.subscript_fallback = None
        root.resolved_type = hir.HirTypeObjectType(hir.HirUnresolvedType("Box__Item"))
        self.assertIsInstance(adapter.adapt_expr(call), Deref)

    def test_unconvertible_generic_index_does_not_enable_ambiguous_call(self) -> None:
        """不能还原为值下标的类型参数不能被判为已绑定下标链。"""
        root = hir.HirGenericClassTypeObjectExpr(
            "values",
            [hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
            resolved_def=hir.HirVarDecl("values"),
        )
        call = hir.HirCall(hir.HirSubscript(root, hir.HirLiteral(0)), [])
        self.assertIsInstance(CyHIRAdapter().adapt_expr(call), Deref)

    def test_generic_type_object_root_is_not_a_value_index_chain(self) -> None:
        """具体泛型类型对象优先于同名值绑定。"""
        root = hir.HirNameRef("T", resolved_def=hir.HirVarDecl("T"))
        root.generic_type_object_type = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        call = hir.HirCall(hir.HirSubscript(root, hir.HirLiteral(0)), [])
        self.assertIsInstance(CyHIRAdapter().adapt_expr(call), Deref)

    def test_unbound_complex_index_keeps_deref_context(self) -> None:
        """未知临时索引不丢失已有解引用期望类型传播。"""
        callee = hir.HirSubscript(hir.HirListLiteral([]), hir.HirLiteral(0))
        self.assertIsInstance(CyHIRAdapter().adapt_expr(hir.HirCall(callee, [])), Deref)

    def test_ambiguous_ref_deref_does_not_invoke_callable_effects(self) -> None:
        """解引用 callable 引用不会执行被引用的函数。"""
        value = AbstractValue.of_type(
            "ref[callable[[], int64]]", callable_ids=("missing-callable",)
        )
        env = TypeEnv().assign("p", value, initialized=True)
        engine = TypeFlowEngine()  # pyright: ignore[reportGeneralTypeIssues]  # 引擎 mixin 的宿主协议尚未统一
        dereference = Deref(Name("p"))
        ambiguous = Invoke(Name("p"), allow_ref_deref=True)
        self.assertEqual(
            engine._expr_may_raise_stop_iteration(dereference, env),  # pyright: ignore[reportPrivateUsage]  # 验证异常效果语义
            engine._expr_may_raise_stop_iteration(ambiguous, env),  # pyright: ignore[reportPrivateUsage]  # 验证消歧后的等价语义
        )
        self.assertFalse(
            engine._expr_may_raise_stop_iteration(ambiguous, env)  # pyright: ignore[reportPrivateUsage]  # 解引用不触发 callable
        )

    def test_variant_of_refs_is_not_a_direct_ref(self) -> None:
        """类型归一化不应将 variant 展平为可直接解引用的引用。"""
        value = AbstractValue.of_type("variant[ref[int64], cref[int64]]")
        env = TypeEnv().assign("p", value, initialized=True)
        engine = TypeFlowEngine()  # pyright: ignore[reportGeneralTypeIssues]  # 引擎 mixin 的宿主协议尚未统一
        ambiguous = Invoke(Name("p"), allow_ref_deref=True)
        with self.assertRaises(TypeFlowError):
            _ = engine.infer_expr(ambiguous, env)

    def test_existing_generic_call_fallback_takes_precedence(self) -> None:
        """已解析的泛型形状 fallback 不被 bootstrap 重写。"""
        node = hir.HirGenericClassConsExpr(
            "values",
            [hir.HirUnresolvedType("key")],
            args=[],
            resolved_def=hir.HirVarDecl("values"),
        )
        fallback = hir.HirCall(hir.HirNameRef("answer"), [])
        node.call_metadata.fallback = fallback
        adapter = CyHIRAdapter()
        self.assertEqual(adapter.adapt_expr(node), adapter.adapt_expr(fallback))
        self.assertIs(node.call_metadata.fallback, fallback)

    def test_resolved_type_object_takes_precedence(self) -> None:
        """已解析的类型对象不应被当作值下标。"""
        declaration = hir.HirVarDecl("Alias")
        declaration.class_alias_target = hir.HirClass("Box")
        node = hir.HirGenericClassTypeObjectExpr(
            "Alias", [hir.HirUnresolvedType("Item")], resolved_def=declaration
        )
        node.resolved_type = hir.HirTypeObjectType(hir.HirUnresolvedType("Box__Item"))
        self.assertEqual(CyHIRAdapter().adapt_expr(node), TypeLiteral("Box__Item"))
        self.assertIsNone(node.subscript_fallback)

    def test_unbound_or_class_name_is_not_a_value_subscript(self) -> None:
        """真实 class 或未绑定名称不应被当作值下标。"""
        for target in (None, hir.HirClass("Box")):
            with self.subTest(target=target):
                node = hir.HirGenericClassTypeObjectExpr(
                    "Box", [hir.HirUnresolvedType("key")], resolved_def=target
                )
                self.assertNotIsInstance(CyHIRAdapter().adapt_expr(node), IndexAccess)
                self.assertIsNone(node.subscript_fallback)

    def test_runtime_type_object_variable_remains_dynamic(self) -> None:
        declaration = hir.HirVarDecl(
            "T", type_annotation=hir.HirTypeObjectType(hir.HirUnresolvedType("Box"))
        )
        ref = hir.HirNameRef("T", resolved_def=declaration)
        ref.resolved_type = declaration.type_annotation
        self.assertEqual(CyHIRAdapter().adapt_expr(ref), Name("T"))
