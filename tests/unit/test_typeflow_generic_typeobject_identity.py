"""Cover adapted identities of generic type objects and runtime type-object variables."""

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
    """Concrete generic bindings take precedence over same-named variables, while plain type-object variables are still called as runtime values."""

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
        """Value-subscript adaptation does not mutate the original HIR."""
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
        """Nested value subscripts resolve along bound scopes."""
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
        """Inferred subscript fallbacks retain precedence."""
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
        """Resolved call fallbacks retain precedence."""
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
        """Preserve subscript and zero-arg call ambiguity on bound values prior to inference."""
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
        """Bound values indexed by expressions also determine zero-arg operations based on the subscript result."""
        values = hir.HirNameRef("values", resolved_def=hir.HirVarDecl("values"))
        call = hir.HirCall(hir.HirSubscript(values, hir.HirLiteral(0)), [])
        self.assertEqual(
            CyHIRAdapter().adapt_expr(call),
            Invoke(IndexAccess(Name("values"), Literal(0)), allow_ref_deref=True),
        )

    def test_nested_bound_index_call_preserves_ambiguity(self) -> None:
        """Nested subscripts preserve zero-arg ambiguity along generic-shape roots bound to values."""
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
        """Generic-shape nodes should defer to resolved fallbacks and type identities."""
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
        """Type parameters that cannot resolve to value subscripts must not be treated as bound subscript chains."""
        root = hir.HirGenericClassTypeObjectExpr(
            "values",
            [hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
            resolved_def=hir.HirVarDecl("values"),
        )
        call = hir.HirCall(hir.HirSubscript(root, hir.HirLiteral(0)), [])
        self.assertIsInstance(CyHIRAdapter().adapt_expr(call), Deref)

    def test_generic_type_object_root_is_not_a_value_index_chain(self) -> None:
        """Concrete generic type objects take precedence over same-named value bindings."""
        root = hir.HirNameRef("T", resolved_def=hir.HirVarDecl("T"))
        root.generic_type_object_type = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        call = hir.HirCall(hir.HirSubscript(root, hir.HirLiteral(0)), [])
        self.assertIsInstance(CyHIRAdapter().adapt_expr(call), Deref)

    def test_unbound_complex_index_keeps_deref_context(self) -> None:
        """Unknown temporary indices preserve existing expected-type propagation for dereferencing."""
        callee = hir.HirSubscript(hir.HirListLiteral([]), hir.HirLiteral(0))
        self.assertIsInstance(CyHIRAdapter().adapt_expr(hir.HirCall(callee, [])), Deref)

    def test_ambiguous_ref_deref_does_not_invoke_callable_effects(self) -> None:
        """Dereferencing a callable reference does not invoke the referenced function."""
        value = AbstractValue.of_type(
            "ref[callable[[], int64]]", callable_ids=("missing-callable",)
        )
        env = TypeEnv().assign("p", value, initialized=True)
        engine = TypeFlowEngine()  # pyright: ignore[reportGeneralTypeIssues]  # Host protocol for engine mixins is not yet unified
        dereference = Deref(Name("p"))
        ambiguous = Invoke(Name("p"), allow_ref_deref=True)
        self.assertEqual(
            engine._expr_may_raise_stop_iteration(dereference, env),  # pyright: ignore[reportPrivateUsage]  # Verify exception effect semantics
            engine._expr_may_raise_stop_iteration(ambiguous, env),  # pyright: ignore[reportPrivateUsage]  # Verify equivalent semantics after disambiguation
        )
        self.assertFalse(
            engine._expr_may_raise_stop_iteration(ambiguous, env)  # pyright: ignore[reportPrivateUsage]  # Dereferencing does not trigger the callable
        )

    def test_variant_of_refs_is_not_a_direct_ref(self) -> None:
        """Type normalization should not flatten a variant into a directly dereferenceable reference."""
        value = AbstractValue.of_type("variant[ref[int64], cref[int64]]")
        env = TypeEnv().assign("p", value, initialized=True)
        engine = TypeFlowEngine()  # pyright: ignore[reportGeneralTypeIssues]  # Host protocol for engine mixins is not yet unified
        ambiguous = Invoke(Name("p"), allow_ref_deref=True)
        with self.assertRaises(TypeFlowError):
            _ = engine.infer_expr(ambiguous, env)

    def test_existing_generic_call_fallback_takes_precedence(self) -> None:
        """Resolved generic-shape fallbacks are not rewritten by bootstrap."""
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
        """Resolved type objects should not be treated as value subscripts."""
        declaration = hir.HirVarDecl("Alias")
        declaration.class_alias_target = hir.HirClass("Box")
        node = hir.HirGenericClassTypeObjectExpr(
            "Alias", [hir.HirUnresolvedType("Item")], resolved_def=declaration
        )
        node.resolved_type = hir.HirTypeObjectType(hir.HirUnresolvedType("Box__Item"))
        self.assertEqual(CyHIRAdapter().adapt_expr(node), TypeLiteral("Box__Item"))
        self.assertIsNone(node.subscript_fallback)

    def test_unbound_or_class_name_is_not_a_value_subscript(self) -> None:
        """Real classes or unbound names should not be treated as value subscripts."""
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
