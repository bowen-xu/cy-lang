"""Tests for HIR monomorphized instance registration and call-site rebinding."""

import unittest

from cyc.hir.nodes import (
    HirCall,
    HirExprStmt,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirGenericParam,
    HirKwStarArg,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirReturn,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer

INT64 = HirPrimitiveType(PrimitiveKind.INT64)


def _call(target: HirFunction, *args: HirLiteral) -> HirCall:
    callee = HirNameRef(target.name, resolved_def=target)
    return HirCall(callee=callee, args=list(args), resolved_func=target)


class MonomorphizerInstanceTests(unittest.TestCase):
    """Verify that each specialization is registered only once and all call sites are rebound."""

    def test_reuses_one_generic_instance_for_repeated_call_sites(self) -> None:
        template = HirFunction(
            "identity",
            generic_params=[HirGenericParam("T")],
            params=[HirParam("value", type_annotation=HirUnresolvedType("T"))],
            return_type=HirUnresolvedType("T"),
            body=[HirReturn(HirNameRef("value"))],
            is_template=True,
        )
        first_call = _call(template, HirLiteral(1, "int"))
        second_call = _call(template, HirLiteral(2, "int"))
        caller = HirFunction(
            "main",
            body=[HirExprStmt(first_call), HirExprStmt(second_call)],
        )
        module = HirModule("generic", declarations=[template, caller])

        Monomorphizer().process(module)

        instances = [
            declaration
            for declaration in module.declarations
            if isinstance(declaration, HirFunction) and declaration.name == "identity_int64"
        ]
        self.assertEqual(len(instances), 1)
        self.assertIs(first_call.resolved_func, instances[0])
        self.assertIs(second_call.resolved_func, instances[0])
        self.assertEqual(first_call.callee.name, "identity_int64")
        self.assertEqual(second_call.callee.name, "identity_int64")

    def test_generic_instance_substitutes_defaults_without_mutating_template(
        self,
    ) -> None:
        default = HirCall(callee=HirNameRef("T"), args=[])
        template = HirFunction(
            "zero",
            generic_params=[HirGenericParam("T")],
            params=[
                HirParam("seed", type_annotation=HirUnresolvedType("T")),
                HirParam(
                    "value", type_annotation=HirUnresolvedType("T"), default=default
                ),
            ],
            return_type=HirUnresolvedType("T"),
            body=[HirReturn(HirNameRef("value"))],
            is_template=True,
        )
        assert isinstance(default.callee, HirNameRef)
        default.callee.resolved_def = template.generic_params[0]
        first = _call(template, HirLiteral(3, "int"))
        second = _call(template, HirLiteral(4, "int"))
        caller = HirFunction("main", body=[HirExprStmt(first), HirExprStmt(second)])
        module = HirModule("generic", declarations=[template, caller])

        _ = Monomorphizer().process(module)

        instance = first.resolved_func
        self.assertIs(instance, second.resolved_func)
        self.assertIsInstance(instance, HirFunction)
        assert isinstance(instance, HirFunction)
        concrete_default = instance.params[1].default
        self.assertIsInstance(concrete_default, HirCall)
        assert isinstance(concrete_default, HirCall)
        self.assertIsInstance(concrete_default.callee, HirNameRef)
        assert isinstance(concrete_default.callee, HirNameRef)
        self.assertEqual(concrete_default.callee.generic_type_object_type, INT64)
        self.assertIs(template.params[1].default, default)
        self.assertIsInstance(default.callee, HirNameRef)
        assert isinstance(default.callee, HirNameRef)
        self.assertIsNone(default.callee.generic_type_object_type)

    def test_generic_default_traverses_constructed_type_and_unpack(self) -> None:
        default = HirGenericClassConsExpr(
            class_name="Box",
            type_args=[HirUnresolvedType("T")],
            args=[HirCall(callee=HirNameRef("T"), args=[])],
            kw_unpack_args=[HirKwStarArg(value=HirNameRef("settings"))],
        )
        template = HirFunction(
            "wrap",
            generic_params=[HirGenericParam("T")],
            params=[
                HirParam("seed", type_annotation=HirUnresolvedType("T")),
                HirParam("value", default=default),
            ],
            is_template=True,
        )
        assert isinstance(default.args[0], HirCall)
        assert isinstance(default.args[0].callee, HirNameRef)
        default.args[0].callee.resolved_def = template.generic_params[0]
        call = _call(template, HirLiteral(3, "int"))
        module = HirModule(
            "generic",
            declarations=[template, HirFunction("main", body=[HirExprStmt(call)])],
        )
        _ = Monomorphizer().process(module)
        instance = call.resolved_func
        assert isinstance(instance, HirFunction)
        concrete = instance.params[1].default
        self.assertIsInstance(concrete, HirGenericClassConsExpr)
        assert isinstance(concrete, HirGenericClassConsExpr)
        self.assertEqual(concrete.type_args, [INT64])
        self.assertIsInstance(concrete.args[0], HirCall)
        assert isinstance(concrete.args[0], HirCall)
        self.assertIsInstance(concrete.args[0].callee, HirNameRef)
        assert isinstance(concrete.args[0].callee, HirNameRef)
        self.assertEqual(concrete.args[0].callee.generic_type_object_type, INT64)
        self.assertIsInstance(concrete.kw_unpack_args[0], HirKwStarArg)
        self.assertIsInstance(default.type_args[0], HirUnresolvedType)
        self.assertIsInstance(default.args[0], HirCall)
        assert isinstance(default.args[0], HirCall)
        self.assertIsInstance(default.args[0].callee, HirNameRef)
        assert isinstance(default.args[0].callee, HirNameRef)
        self.assertIsNone(default.args[0].callee.generic_type_object_type)

    def test_generic_default_substitutes_type_object_arguments(self) -> None:
        default = HirGenericClassTypeObjectExpr(
            class_name="Box", type_args=[HirUnresolvedType("T")]
        )
        template = HirFunction(
            "type_for",
            generic_params=[HirGenericParam("T")],
            params=[
                HirParam("seed", type_annotation=HirUnresolvedType("T")),
                HirParam("value", default=default),
            ],
            is_template=True,
        )
        call = _call(template, HirLiteral(3, "int"))
        module = HirModule(
            "generic",
            declarations=[template, HirFunction("main", body=[HirExprStmt(call)])],
        )
        _ = Monomorphizer().process(module)
        instance = call.resolved_func
        assert isinstance(instance, HirFunction)
        concrete = instance.params[1].default
        self.assertIsInstance(concrete, HirGenericClassTypeObjectExpr)
        assert isinstance(concrete, HirGenericClassTypeObjectExpr)
        self.assertEqual(concrete.type_args, [INT64])
        self.assertIsInstance(default.type_args[0], HirUnresolvedType)

    def test_reuses_one_varargs_instance_and_consumes_keywords(self) -> None:
        template = HirFunction(
            "collect",
            params=[
                HirParam("values", is_args=True),
                HirParam("separator", default=HirLiteral(0, "int")),
            ],
            body=[],
            is_template=True,
        )
        first_arg = HirLiteral(1, "int")
        first_arg.resolved_type = INT64
        second_arg = HirLiteral(2, "int")
        second_arg.resolved_type = INT64
        first_call = _call(template, first_arg)
        second_call = _call(template, second_arg)
        first_call.kwargs = {"separator": HirLiteral(0, "int")}
        second_call.kwargs = {"separator": HirLiteral(0, "int")}
        caller = HirFunction(
            "main",
            body=[HirExprStmt(first_call), HirExprStmt(second_call)],
        )
        module = HirModule("varargs", declarations=[template, caller])

        Monomorphizer().process(module)

        instances = [
            declaration
            for declaration in module.declarations
            if isinstance(declaration, HirFunction)
            and declaration.name.startswith("collect__va_1_int64__kw_separator_")
        ]
        self.assertEqual(len(instances), 1)
        self.assertIs(first_call.resolved_func, instances[0])
        self.assertIs(second_call.resolved_func, instances[0])
        self.assertEqual(first_call.kwargs, {})
        self.assertEqual(second_call.kwargs, {})

    def test_generic_instance_name_does_not_depend_on_type_repr(self) -> None:
        class DiagnosticType(HirUnresolvedType):
            def __repr__(self) -> str:
                return "unstable diagnostic spelling"

        template = HirFunction(
            "identity",
            generic_params=[HirGenericParam("T")],
            params=[HirParam("value", type_annotation=HirUnresolvedType("T"))],
            return_type=HirUnresolvedType("T"),
            body=[HirReturn(HirNameRef("value"))],
            is_template=True,
        )
        declaration = HirVarDecl("box")
        declaration.resolved_type = DiagnosticType("Box")
        argument = HirNameRef("box", resolved_def=declaration)
        call = HirCall(
            callee=HirNameRef(template.name, resolved_def=template),
            args=[argument],
            resolved_func=template,
        )
        caller = HirFunction("main", body=[HirExprStmt(call)])
        module = HirModule("generic", declarations=[template, caller])

        Monomorphizer().process(module)

        self.assertEqual(call.resolved_func.name, "identity_Unresolved(Box)")


if __name__ == "__main__":
    unittest.main()
