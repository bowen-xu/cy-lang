"""Verify that HIR structural traversal descends only along syntactic child nodes."""

from __future__ import annotations

import unittest
from typing import cast

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCall,
    HirCrefExpr,
    HirDel,
    HirFunction,
    HirGenericClassConsExpr,
    HirHasattr,
    HirIsinstance,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNode,
    HirParam,
    HirPrimitiveType,
    HirRefExpr,
    HirSlice,
    HirSubscript,
    HirTypeExpr,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.overloader import HirScope
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.semantic_analysis.generic_variadic_body_rewrite import (
    VariadicBodyRewriteMixin,
)
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer
from cyc.hir.traversal import direct_hir_children, walk_hir


class HirTraversalSyntaxTests(unittest.TestCase):
    """Structural scanning should completely discover references, subscripts, reflections, and type expressions."""

    def test_reference_targets_are_walked_without_following_resolved_definitions(
        self,
    ) -> None:
        declaration = HirVarDecl(name="item")
        reference = HirNameRef(name="item", resolved_def=declaration)
        declaration.initializer = HirRefExpr(target=reference)
        self.assertEqual(
            list(walk_hir([declaration])),
            [declaration, declaration.initializer, reference],
        )
        readonly = HirCrefExpr(target=reference)
        self.assertEqual(direct_hir_children(readonly), [reference])

    def test_slice_bounds_and_reference_target_retain_source_order(self) -> None:
        target = HirNameRef(name="values")
        start = HirNameRef(name="start")
        stop = HirNameRef(name="stop")
        step = HirNameRef(name="step")
        expression = HirRefExpr(
            target=HirSubscript(
                obj=target, index=HirSlice(start=start, stop=stop, step=step)
            )
        )
        names = [
            item.name for item in walk_hir([expression]) if isinstance(item, HirNameRef)
        ]
        self.assertEqual(names, ["values", "start", "stop", "step"])

    def test_delete_reflection_and_array_elements_have_runtime_children(self) -> None:
        value = HirNameRef(name="item")
        size = HirNameRef(name="size")
        element = HirLiteral(value=42)
        primitive = HirPrimitiveType(kind=PrimitiveKind.INT64)
        nodes = [
            (HirDel(target=value), [value]),
            (HirIsinstance(expr=value, type=primitive), [value]),
            (HirHasattr(obj=value, name="field"), [value]),
            (HirTypeExpr(expr=value), [value]),
            (
                HirArrayConsExpr(element_type=primitive, size=size, elements=[element]),
                [element],
            ),
        ]
        for node, expected in nodes:
            with self.subTest(node=type(node).__name__):
                self.assertEqual(direct_hir_children(node), expected)

    def test_call_does_not_follow_resolved_function_link(self) -> None:
        callee = HirNameRef(name="work")
        call = HirCall(callee=callee, args=[])
        call.resolved_func = call
        self.assertEqual(list(walk_hir([call])), [call, callee])

    def test_function_defaults_and_match_guards_keep_existing_scope(self) -> None:
        default = HirNameRef(name="default")
        body = HirDel(target=HirNameRef(name="target"))
        function = HirFunction(
            name="f", params=[HirParam(name="p", default=default)], body=[body]
        )
        self.assertEqual(direct_hir_children(function), [body])
        pattern = HirLiteral(value=1)
        guard = HirNameRef(name="guard")
        subject = HirNameRef(name="subject")
        match = HirMatch(
            subject=subject,
            cases=[
                HirMatchCase(
                    kind="literal", body=[body], pattern_expr=pattern, guard=guard
                )
            ],
        )
        self.assertEqual(direct_hir_children(match), [subject, pattern, guard, body])

    def test_variadic_clone_preserves_binding_identity_in_newly_walked_nodes(
        self,
    ) -> None:
        declaration = HirVarDecl(name="outer")
        primitive = HirPrimitiveType(kind=PrimitiveKind.INT64)
        expressions = [
            HirRefExpr(target=HirNameRef(name="outer", resolved_def=declaration)),
            HirCrefExpr(target=HirNameRef(name="outer", resolved_def=declaration)),
            HirSlice(start=HirNameRef(name="outer", resolved_def=declaration)),
            HirGenericClassConsExpr(
                class_name="Box",
                args=[HirNameRef(name="outer", resolved_def=declaration)],
            ),
            HirArrayConsExpr(
                element_type=primitive,
                size=1,
                elements=[HirNameRef(name="outer", resolved_def=declaration)],
            ),
        ]
        for expression in expressions:
            with self.subTest(expression=type(expression).__name__):
                scope = HirScope(parent=None)
                for item in walk_hir([expression]):
                    if isinstance(item, HirNameRef):
                        item.scope = cast(
                            SemanticScopeView[HirNode, HirNode], cast(object, scope)
                        )
                clone = VariadicBodyRewriteMixin()._clone_vararg_template(expression)  # pyright: ignore[reportPrivateUsage]  # Verify binding identity contract for variadic cloning
                self.assertIsNot(clone, expression)
                names = [
                    node for node in walk_hir([clone]) if isinstance(node, HirNameRef)
                ]
                self.assertEqual(len(names), 1)
                self.assertIs(names[0].resolved_def, declaration)
                self.assertIs(names[0].scope, scope)

    def test_specialization_clears_runtime_names_but_keeps_nested_defaults(
        self,
    ) -> None:
        declaration = HirVarDecl(name="outer")
        default = HirNameRef(name="outer", resolved_def=declaration)
        target = HirNameRef(name="outer", resolved_def=declaration)
        body = HirDel(target=HirRefExpr(target=target))
        function = HirFunction(
            name="nested", params=[HirParam(name="p", default=default)], body=[body]
        )
        Monomorphizer()._clear_inferred(function)  # pyright: ignore[reportPrivateUsage]  # Verify rebinding scope for instantiation
        self.assertIs(default.resolved_def, declaration)
        self.assertIsNone(target.resolved_def)
