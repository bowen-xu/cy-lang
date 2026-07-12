"""HIR 单态化实例登记与调用点重绑定测试。"""

import unittest

from cyc.hir.nodes import (
    HirCall,
    HirExprStmt,
    HirFunction,
    HirGenericParam,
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
    """验证同一 specialization 只登记一次且所有调用点均被重绑定。"""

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
