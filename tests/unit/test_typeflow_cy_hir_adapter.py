import unittest

from cyc.hir import nodes as hir

from typeflow import AbstractValue, NonlocalDecl, TypeEnv, TypeFlowEngine, TypeFlowError
from typeflow.adapters import CyHIRAdapter, UnsupportedHIRNode


class CyHIRAdapterTests(unittest.TestCase):
    def test_adapts_core_control_flow_into_typeflow_statements(self):
        adapter = CyHIRAdapter()
        body = [
            hir.HirVarDecl("x"),
            hir.HirIf(
                hir.HirNameRef("cond"),
                [hir.HirAssign(hir.HirNameRef("x"), hir.HirLiteral(1, "int"))],
                else_body=[hir.HirAssign(hir.HirNameRef("x"), hir.HirLiteral("s", "str"))],
            ),
            hir.HirReturn(hir.HirNameRef("x")),
        ]

        result = TypeFlowEngine().analyze_cfg(
            adapter.adapt_module_body(body),
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_adapts_generic_function_with_nested_container_annotation(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="first",
            generic_params=[hir.HirGenericParam("T")],
            params=[hir.HirParam("items", hir.HirListType(hir.HirUnresolvedType("T")))],
            return_type=hir.HirUnresolvedType("T"),
            body=[
                hir.HirReturn(
                    hir.HirSubscript(
                        hir.HirNameRef("items"),
                        hir.HirLiteral(0, "int"),
                    )
                )
            ],
        )
        statements = [
            hir.HirReturn(
                hir.HirCall(
                    hir.HirNameRef("first"),
                    [hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")])],
                )
            )
        ]

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(
            adapter.adapt_module_body(statements)
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_generic_method(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            members=[
                hir.HirFunction(
                    name="identity",
                    generic_params=[hir.HirGenericParam("T")],
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Box")),
                        hir.HirParam("value", hir.HirUnresolvedType("T")),
                    ],
                    return_type=hir.HirUnresolvedType("T"),
                    body=[hir.HirReturn(hir.HirNameRef("value"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirAttr(hir.HirNewExpr(hir.HirUnresolvedType("Box")), "identity"),
                        [hir.HirLiteral("item", "str")],
                    )
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_keyword_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [],
                        kwargs={"right": hir.HirLiteral("r", "str"), "left": hir.HirLiteral(1, "int")},
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_non_default_primitive_width_annotations(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("u", hir.HirPrimitiveType(hir.PrimitiveKind.UINT8), initializer=hir.HirLiteral(1, "int")),
                hir.HirVarDecl("v", hir.HirPrimitiveType(hir.PrimitiveKind.UINT8), initializer=hir.HirLiteral(2, "int")),
                hir.HirVarDecl("f", hir.HirPrimitiveType(hir.PrimitiveKind.FLOAT32), initializer=hir.HirLiteral(1.5, "float")),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirBinOp("+", hir.HirNameRef("u"), hir.HirNameRef("v")),
                        hir.HirNameRef("f"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[uint8, float32]")

    def test_adapts_default_function_argument(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam(
                    "right",
                    hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    default=hir.HirLiteral("default", "str"),
                ),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [hir.HirLiteral(1, "int")],
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_nonlocal_declaration(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body([hir.HirNonlocal(["x"])])

        self.assertEqual(statements, [NonlocalDecl(("x",))])

    def test_adapts_ternary_expression(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirTernary(
                        hir.HirNameRef("cond"),
                        hir.HirLiteral(1, "int"),
                        hir.HirLiteral("fallback", "str"),
                    )
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(
            statements,
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_adapts_tuple_assignment_target(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirAssign(
                    hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]),
                    hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("s", "str")]),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_short_circuit_boolop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirBinOp(
                        "and",
                        hir.HirLiteral(False, "bool"),
                        hir.HirNameRef("missing"),
                    )
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "bool")

    def test_adapts_membership_binop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirBinOp(
                        "in",
                        hir.HirLiteral(1, "int"),
                        hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")]),
                    )
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "bool")

    def test_adapts_static_membership_branch(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirIf(
                    hir.HirBinOp(
                        "in",
                        hir.HirLiteral("b", "str"),
                        hir.HirListLiteral([hir.HirLiteral("a", "str"), hir.HirLiteral("b", "str")]),
                    ),
                    [hir.HirReturn(hir.HirLiteral("known", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_integer_arithmetic_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "q",
                    initializer=hir.HirBinOp(
                        "//",
                        hir.HirLiteral(17, "int"),
                        hir.HirLiteral(5, "int"),
                    ),
                ),
                hir.HirVarDecl(
                    "r",
                    initializer=hir.HirBinOp(
                        "%",
                        hir.HirLiteral(17, "int"),
                        hir.HirLiteral(5, "int"),
                    ),
                ),
                hir.HirVarDecl(
                    "p",
                    initializer=hir.HirBinOp(
                        "**",
                        hir.HirLiteral(2, "int"),
                        hir.HirLiteral(3, "int"),
                    ),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirNameRef("q"),
                        hir.HirNameRef("r"),
                        hir.HirNameRef("p"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")

    def test_adapts_integer_bitwise_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "and_bits",
                    initializer=hir.HirBinOp("&", hir.HirLiteral(6, "int"), hir.HirLiteral(3, "int")),
                ),
                hir.HirVarDecl(
                    "or_bits",
                    initializer=hir.HirBinOp("|", hir.HirLiteral(4, "int"), hir.HirLiteral(1, "int")),
                ),
                hir.HirVarDecl(
                    "xor_bits",
                    initializer=hir.HirBinOp("^", hir.HirLiteral(5, "int"), hir.HirLiteral(2, "int")),
                ),
                hir.HirVarDecl(
                    "left_shift",
                    initializer=hir.HirBinOp("<<", hir.HirLiteral(1, "int"), hir.HirLiteral(3, "int")),
                ),
                hir.HirVarDecl(
                    "right_shift",
                    initializer=hir.HirBinOp(">>", hir.HirLiteral(8, "int"), hir.HirLiteral(1, "int")),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirNameRef("and_bits"),
                        hir.HirNameRef("or_bits"),
                        hir.HirNameRef("xor_bits"),
                        hir.HirNameRef("left_shift"),
                        hir.HirNameRef("right_shift"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64, int64, int64, int64]")

    def test_adapts_tuple_comparison_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "same",
                    initializer=hir.HirBinOp(
                        "==",
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                    ),
                ),
                hir.HirVarDecl(
                    "ordered",
                    initializer=hir.HirBinOp(
                        "<",
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                        hir.HirTupleLiteral([hir.HirLiteral(2, "int"), hir.HirLiteral("b", "str")]),
                    ),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("same"), hir.HirNameRef("ordered")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[bool, bool]")

    def test_adapts_class_binary_operator_overload(self):
        adapter = CyHIRAdapter()
        point = hir.HirClass(
            name="Point",
            members=[
                hir.HirFunction(
                    name="__add__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Point")),
                        hir.HirParam("other", hir.HirUnresolvedType("Point")),
                    ],
                    return_type=hir.HirUnresolvedType("Point"),
                    body=[hir.HirReturn(hir.HirNewExpr(hir.HirUnresolvedType("Point")))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirBinOp(
                        "+",
                        hir.HirNewExpr(hir.HirUnresolvedType("Point")),
                        hir.HirNewExpr(hir.HirUnresolvedType("Point")),
                    )
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(point),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Point")

    def test_adapts_unary_operator_surface(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "i",
                    initializer=hir.HirUnaryOp("+", hir.HirLiteral(1, "int")),
                ),
                hir.HirVarDecl(
                    "bits",
                    initializer=hir.HirUnaryOp("~", hir.HirLiteral(1, "int")),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("i"), hir.HirNameRef("bits")])),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64]")

    def test_adapts_del_statement(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(name="Box")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirVarDecl("p", initializer=hir.HirRefExpr(hir.HirNameRef("box"))),
                hir.HirDel(hir.HirNameRef("p")),
                hir.HirReturn(hir.HirNameRef("p")),
            ]
        )

        with self.assertRaisesRegex(TypeFlowError, "ref variable p has already been deleted"):
            TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

    def test_adapts_ref_pointer_arithmetic(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("value", initializer=hir.HirLiteral(1, "int")),
                hir.HirVarDecl("p", initializer=hir.HirRefExpr(hir.HirNameRef("value"))),
                hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("p"), hir.HirLiteral(1, "int"))),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "ref[int64]")

    def test_adapts_cref_read_through_arithmetic(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("value", initializer=hir.HirLiteral(1, "int")),
                hir.HirVarDecl("p", initializer=hir.HirCrefExpr(hir.HirNameRef("value"))),
                hir.HirReturn(hir.HirBinOp("+", hir.HirNameRef("p"), hir.HirLiteral(1, "int"))),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_static_tuple_starargs_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [hir.HirStarArg(hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("r", "str")]))],
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_dynamic_tuple_starargs_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "args",
                    initializer=hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("r", "str")]),
                ),
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [hir.HirStarArg(hir.HirNameRef("args"))],
                    )
                ),
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_static_dict_kwstar_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [],
                        kw_unpack_args=[
                            hir.HirKwStarArg(
                                hir.HirDictLiteral([
                                    (hir.HirLiteral("right", "str"), hir.HirLiteral("r", "str")),
                                    (hir.HirLiteral("left", "str"), hir.HirLiteral(1, "int")),
                                ])
                            )
                        ],
                    )
                )
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_dynamic_dict_kwstar_function_call(self):
        adapter = CyHIRAdapter()
        function = hir.HirFunction(
            name="pair",
            params=[
                hir.HirParam("left", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirParam("right", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
            ],
            return_type=hir.HirTupleType([
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]),
            body=[hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]))],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "kwargs",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("right", "str"), hir.HirLiteral("r", "str")),
                        (hir.HirLiteral("left", "str"), hir.HirLiteral(1, "int")),
                    ]),
                ),
                hir.HirReturn(
                    hir.HirCall(
                        hir.HirNameRef("pair"),
                        [],
                        kw_unpack_args=[hir.HirKwStarArg(hir.HirNameRef("kwargs"))],
                    )
                ),
            ]
        )

        result = TypeFlowEngine(functions=(adapter.adapt_function(function),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_class_fields_methods_and_protocol_surface(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(
            name="Readable",
            methods=[
                hir.HirProtocolMethod(
                    name="read",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                )
            ],
        )
        file_class = hir.HirClass(
            name="File",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirVarDecl("data", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                hir.HirFunction(
                    name="read",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("File"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirAttr(hir.HirNameRef("self"), "data"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("f", initializer=hir.HirNewExpr(hir.HirUnresolvedType("File"))),
                hir.HirAssign(hir.HirAttr(hir.HirNameRef("f"), "data"), hir.HirLiteral("payload", "str")),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("f"), "read"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(file_class),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_new_expr_constructor_arguments(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            members=[
                hir.HirFunction(
                    name="__init__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Box")),
                        hir.HirParam("value", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
                    body=[hir.HirReturn(hir.HirLiteral(None, "none"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirReturn(
                    hir.HirNewExpr(
                        hir.HirUnresolvedType("Box"),
                        args=[hir.HirLiteral(1, "int")],
                    )
                )
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Box")

    def test_adapts_constrained_protocol_associated_type_binding(self):
        adapter = CyHIRAdapter()
        readable = hir.HirProtocol(
            name="Readable",
            associated_types=[hir.HirAssociatedTypeDecl("Item")],
            methods=[
                hir.HirProtocolMethod(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Readable"))],
                    return_type=hir.HirAssociatedTypeRef("Readable", "Item"),
                )
            ],
        )
        int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirAssociatedTypeDecl("Item", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "reader",
                    hir.HirConstrainedProtocolType(
                        "Readable",
                        associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                    ),
                    initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox")),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(int_box),),
            interfaces=(adapter.adapt_protocol(readable),),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_module_functions_imports_and_globals(self):
        adapter = CyHIRAdapter()
        module = hir.HirModule(
            name="app",
            body=[
                hir.HirImport("lib"),
                hir.HirFunction(
                    name="answer",
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(42, "int"))],
                ),
                hir.HirVarDecl("global_value", initializer=hir.HirLiteral(1, "int")),
            ],
        )

        adapted = adapter.adapt_module(module)

        self.assertEqual(adapted.name, "app")
        self.assertEqual(adapted.imports, ("lib",))
        self.assertEqual(adapted.functions[0].name, "answer")
        self.assertEqual(adapted.globals[0].name, "global_value")

    def test_adapts_global_declaration(self):
        adapter = CyHIRAdapter()
        module = hir.HirModule(
            name="app",
            body=[
                hir.HirVarDecl(
                    "counter",
                    hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    initializer=hir.HirLiteral(0, "int"),
                ),
                hir.HirFunction(
                    name="bump",
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[
                        hir.HirGlobal(["counter"]),
                        hir.HirAssign(hir.HirNameRef("counter"), hir.HirLiteral(1, "int")),
                        hir.HirReturn(hir.HirNameRef("counter")),
                    ],
                ),
            ],
        )
        adapted = adapter.adapt_module(module)

        result = TypeFlowEngine(modules=(adapted,)).analyze_module(
            "app",
            adapter.adapt_module_body([hir.HirReturn(hir.HirCall(hir.HirNameRef("app.bump"), []))]),
        )

        self.assertEqual(result.return_type, "int64")

    def test_adapts_protocol_inheritance_with_associated_default(self):
        adapter = CyHIRAdapter()
        base = hir.HirProtocol(
            name="BaseReadable",
            associated_types=[hir.HirAssociatedTypeDecl("Item", hir.HirPrimitiveType(hir.PrimitiveKind.INT64))],
            methods=[
                hir.HirProtocolMethod(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("BaseReadable"))],
                    return_type=hir.HirAssociatedTypeRef("BaseReadable", "Item"),
                )
            ],
        )
        readable = hir.HirProtocol(
            name="Readable",
            base_types=[hir.HirUnresolvedType("BaseReadable")],
        )
        int_box = hir.HirClass(
            name="IntBox",
            protocol_impls=[hir.HirUnresolvedType("Readable")],
            members=[
                hir.HirFunction(
                    name="get",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("IntBox"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(1, "int"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "reader",
                    hir.HirConstrainedProtocolType(
                        "BaseReadable",
                        associated_types={"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                    ),
                    initializer=hir.HirNewExpr(hir.HirUnresolvedType("IntBox")),
                ),
                hir.HirReturn(hir.HirCall(hir.HirAttr(hir.HirNameRef("reader"), "get"), [])),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(int_box),),
            interfaces=(adapter.adapt_protocol(base), adapter.adapt_protocol(readable)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_subscript_assignment(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("xs", initializer=hir.HirListLiteral([hir.HirLiteral(1, "int")])),
                hir.HirAssign(
                    hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(0, "int")),
                    hir.HirLiteral(2, "int"),
                ),
                hir.HirReturn(hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(0, "int"))),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_slice_subscript(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("xs", initializer=hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")])),
                hir.HirReturn(
                    hir.HirSubscript(
                        hir.HirNameRef("xs"),
                        hir.HirSlice(hir.HirLiteral(0, "int"), hir.HirLiteral(1, "int")),
                    )
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "list[int64]")

    def test_adapts_slice_assignment_updates_position_facts(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "xs",
                    initializer=hir.HirListLiteral([
                        hir.HirLiteral(1, "int"),
                        hir.HirLiteral("old", "str"),
                        hir.HirLiteral(False, "bool"),
                        hir.HirLiteral(2, "int"),
                    ]),
                ),
                hir.HirAssign(
                    hir.HirSubscript(
                        hir.HirNameRef("xs"),
                        hir.HirSlice(hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")),
                    ),
                    hir.HirListLiteral([hir.HirLiteral("new", "str"), hir.HirLiteral(False, "bool")]),
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(1, "int")),
                        hir.HirSubscript(hir.HirNameRef("xs"), hir.HirLiteral(2, "int")),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[str, bool]")

    def test_adapts_array_constructor_type_and_iteration(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "arr",
                    hir.HirArrayType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64), 3),
                    initializer=hir.HirArrayConsExpr(
                        hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                        3,
                        [hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int"), hir.HirLiteral(3, "int")],
                    ),
                ),
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="item",
                    iterable=hir.HirNameRef("arr"),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("item"))],
                ),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("arr")]),
                        hir.HirSubscript(hir.HirNameRef("arr"), hir.HirLiteral(1, "int")),
                        hir.HirNameRef("out"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")

    def test_adapts_explicit_variant_constructor(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "value",
                    initializer=hir.HirVariantConsExpr(
                        hir.HirVariantType([
                            hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                            hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                        ]),
                        hir.HirLiteral(1, "int"),
                        selected_index=0,
                    ),
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)
        value = result.env.lookup("value")

        self.assertIsNotNone(value)
        self.assertEqual(value.storage_type, "variant[int64, str]")
        self.assertEqual(value.value.type_set.member_names(), frozenset({"int64"}))
        self.assertEqual(value.value.variant.tag_state, "known")

        returned = TypeFlowEngine().analyze_cfg(
            adapter.adapt_module_body(
                [
                    hir.HirReturn(
                        hir.HirVariantConsExpr(
                            hir.HirVariantType([
                                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                            ]),
                            hir.HirLiteral(1, "int"),
                            selected_index=0,
                        )
                    )
                ]
            )
        )
        self.assertEqual(returned.return_value.storage_type, "variant[int64, str]")

    def test_adapts_uref_annotation_and_unsafe_cast_expression(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(name="Box")
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirVarDecl(
                    "raw",
                    hir.HirUrefType(),
                    initializer=hir.HirRefExpr(hir.HirNameRef("box")),
                ),
                hir.HirVarDecl(
                    "typed",
                    hir.HirRefType(hir.HirUnresolvedType("Box")),
                    initializer=hir.HirUnsafeCastExpr(
                        hir.HirRefType(hir.HirUnresolvedType("Box")),
                        hir.HirNameRef("raw"),
                    ),
                ),
                hir.HirReturn(hir.HirCrefLoadExpr(hir.HirNameRef("typed"))),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "Box")

    def test_adapts_type_expr_over_vref_runtime_target(self):
        adapter = CyHIRAdapter()
        animal = hir.HirClass(name="Animal")
        dog = hir.HirClass(name="Dog", base_types=[hir.HirUnresolvedType("Animal")])
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("dog", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Dog"))),
                hir.HirVarDecl(
                    "animal",
                    hir.HirVrefType(hir.HirUnresolvedType("Animal")),
                    initializer=hir.HirVrefExpr(
                        hir.HirUnresolvedType("Animal"),
                        hir.HirNameRef("dog"),
                    ),
                ),
                hir.HirReturn(hir.HirTypeExpr(hir.HirNameRef("animal"))),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(animal), adapter.adapt_class(dog)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "type[Dog]")

    def test_adapts_isinstance_over_vref_runtime_target(self):
        adapter = CyHIRAdapter()
        animal = hir.HirClass(name="Animal")
        dog = hir.HirClass(name="Dog", base_types=[hir.HirUnresolvedType("Animal")])
        cat = hir.HirClass(name="Cat", base_types=[hir.HirUnresolvedType("Animal")])
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("dog", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Dog"))),
                hir.HirVarDecl(
                    "animal",
                    hir.HirVrefType(hir.HirUnresolvedType("Animal")),
                    initializer=hir.HirVrefExpr(
                        hir.HirUnresolvedType("Animal"),
                        hir.HirNameRef("dog"),
                    ),
                ),
                hir.HirIf(
                    hir.HirIsinstance(hir.HirNameRef("animal"), hir.HirUnresolvedType("Dog")),
                    [hir.HirReturn(hir.HirLiteral("dog", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                ),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(animal), adapter.adapt_class(dog), adapter.adapt_class(cat)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_hasattr_over_vref_declared_surface(self):
        adapter = CyHIRAdapter()
        animal = hir.HirClass(name="Animal")
        dog = hir.HirClass(
            name="Dog",
            base_types=[hir.HirUnresolvedType("Animal")],
            members=[
                hir.HirFunction(
                    name="bark",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Dog"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("woof", "str"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("dog", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Dog"))),
                hir.HirVarDecl(
                    "animal",
                    hir.HirVrefType(hir.HirUnresolvedType("Animal")),
                    initializer=hir.HirVrefExpr(
                        hir.HirUnresolvedType("Animal"),
                        hir.HirNameRef("dog"),
                    ),
                ),
                hir.HirIf(
                    hir.HirHasattr(hir.HirNameRef("animal"), "bark"),
                    [hir.HirReturn(hir.HirLiteral("bad", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                ),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(animal), adapter.adapt_class(dog)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_sequence_protocol_len_and_subscript(self):
        adapter = CyHIRAdapter()
        seq = hir.HirClass(
            name="Seq",
            members=[
                hir.HirFunction(
                    name="__len__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Seq"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(3, "int"))],
                ),
                hir.HirFunction(
                    name="__getitem__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Seq")),
                        hir.HirParam("index", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("item", "str"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("seq", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Seq"))),
                hir.HirVarDecl("n", initializer=hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("seq")])),
                hir.HirVarDecl(
                    "item",
                    initializer=hir.HirSubscript(hir.HirNameRef("seq"), hir.HirLiteral(0, "int")),
                ),
                hir.HirReturn(hir.HirTupleLiteral([hir.HirNameRef("n"), hir.HirNameRef("item")])),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(seq),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_adapts_sequence_protocol_for_loop(self):
        adapter = CyHIRAdapter()
        seq = hir.HirClass(
            name="Seq",
            members=[
                hir.HirFunction(
                    name="__len__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Seq"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                    body=[hir.HirReturn(hir.HirLiteral(2, "int"))],
                ),
                hir.HirFunction(
                    name="__getitem__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Seq")),
                        hir.HirParam("index", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("item", "str"))],
                ),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirFor(
                    target="item",
                    iterable=hir.HirNewExpr(hir.HirUnresolvedType("Seq")),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("item"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(seq),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_sequence_protocol_subscript_assignment(self):
        adapter = CyHIRAdapter()
        seq = hir.HirClass(
            name="Seq",
            members=[
                hir.HirFunction(
                    name="__setitem__",
                    params=[
                        hir.HirParam("self", hir.HirUnresolvedType("Seq")),
                        hir.HirParam("index", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                        hir.HirParam("value", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                    ],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.NONETYPE),
                    body=[hir.HirReturn(hir.HirLiteral(None, "none"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("seq", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Seq"))),
                hir.HirAssign(
                    hir.HirSubscript(hir.HirNameRef("seq"), hir.HirLiteral(0, "int")),
                    hir.HirLiteral("item", "str"),
                ),
                hir.HirReturn(hir.HirLiteral(None, "none")),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(seq),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "NoneType")

    def test_adapts_iterator_protocol_for_loop(self):
        adapter = CyHIRAdapter()
        source = hir.HirClass(
            name="Source",
            members=[
                hir.HirFunction(
                    name="__iter__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("Source"))],
                    return_type=hir.HirUnresolvedType("SourceIter"),
                    body=[hir.HirReturn(hir.HirNewExpr(hir.HirUnresolvedType("SourceIter")))],
                )
            ],
        )
        iterator = hir.HirClass(
            name="SourceIter",
            members=[
                hir.HirFunction(
                    name="__next__",
                    params=[hir.HirParam("self", hir.HirUnresolvedType("SourceIter"))],
                    return_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    body=[hir.HirReturn(hir.HirLiteral("item", "str"))],
                )
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirFor(
                    target="item",
                    iterable=hir.HirNewExpr(hir.HirUnresolvedType("Source")),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("item"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine(
            classes=(adapter.adapt_class(source), adapter.adapt_class(iterator)),
        ).analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_tuple_target_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="left",
                    targets=["left", "right"],
                    iterable=hir.HirListLiteral([
                        hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("a", "str")]),
                        hir.HirTupleLiteral([hir.HirLiteral(2, "int"), hir.HirLiteral("b", "str")]),
                    ]),
                    body=[
                        hir.HirAssign(
                            hir.HirNameRef("out"),
                            hir.HirTupleLiteral([hir.HirNameRef("left"), hir.HirNameRef("right")]),
                        )
                    ],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "variant[int64, tuple[int64, str]]")

    def test_adapts_range_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="i",
                    iterable=hir.HirCall(hir.HirNameRef("range"), [hir.HirLiteral(3, "int")]),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("i"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_enumerate_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirFor(
                    target="index",
                    targets=["index", "item"],
                    iterable=hir.HirCall(
                        hir.HirNameRef("enumerate"),
                        [hir.HirListLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral(2, "int")])],
                    ),
                    body=[
                        hir.HirAssign(
                            hir.HirNameRef("out"),
                            hir.HirTupleLiteral([hir.HirNameRef("index"), hir.HirNameRef("item")]),
                        )
                    ],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "variant[int64, tuple[int64, int64]]")

    def test_adapts_dict_items_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral(0, "int")),
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirFor(
                    target="key",
                    targets=["key", "value"],
                    iterable=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "items"), []),
                    body=[
                        hir.HirAssign(
                            hir.HirNameRef("out"),
                            hir.HirTupleLiteral([hir.HirNameRef("key"), hir.HirNameRef("value")]),
                        )
                    ],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "variant[int64, tuple[str, int64]]")

    def test_adapts_dict_key_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirFor(
                    target="key",
                    iterable=hir.HirNameRef("d"),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("key"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_dict_keys_view_for_loop(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("out", initializer=hir.HirLiteral("", "str")),
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirFor(
                    target="key",
                    iterable=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "keys"), []),
                    body=[hir.HirAssign(hir.HirNameRef("out"), hir.HirNameRef("key"))],
                ),
                hir.HirReturn(hir.HirNameRef("out")),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_saved_dict_values_view_len_membership_and_iter(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirVarDecl("view", initializer=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "values"), [])),
                hir.HirVarDecl("it", initializer=hir.HirCall(hir.HirNameRef("iter"), [hir.HirNameRef("view")])),
                hir.HirReturn(
                    hir.HirTupleLiteral([
                        hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("view")]),
                        hir.HirBinOp("in", hir.HirLiteral(1, "int"), hir.HirNameRef("view")),
                        hir.HirNameRef("it"),
                    ])
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[int64, bool, iter[int64]]")

    def test_adapts_saved_dict_view_static_len_branch(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl(
                    "d",
                    initializer=hir.HirDictLiteral([
                        (hir.HirLiteral("a", "str"), hir.HirLiteral(1, "int")),
                        (hir.HirLiteral("b", "str"), hir.HirLiteral(2, "int")),
                    ]),
                ),
                hir.HirVarDecl("view", initializer=hir.HirCall(hir.HirAttr(hir.HirNameRef("d"), "values"), [])),
                hir.HirIf(
                    hir.HirBinOp("==", hir.HirCall(hir.HirNameRef("len"), [hir.HirNameRef("view")]), hir.HirLiteral(2, "int")),
                    [hir.HirReturn(hir.HirLiteral("known", "str"))],
                    else_body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                ),
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_literal_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirLiteral(1, "int"),
                    [
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            body=[hir.HirReturn(hir.HirLiteral("one", "str"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_tuple_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirTupleLiteral([hir.HirLiteral(1, "int"), hir.HirLiteral("s", "str")]),
                    [
                        hir.HirMatchCase(
                            kind="tuple",
                            pattern_elements=[
                                hir.HirMatchCase(kind="literal", pattern_expr=hir.HirLiteral(1, "int"), body=[]),
                                hir.HirMatchCase(kind="type", pattern_type=hir.HirPrimitiveType(hir.PrimitiveKind.STR), body=[]),
                            ],
                            body=[hir.HirReturn(hir.HirLiteral("matched", "str"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral(0, "int"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "str")

    def test_adapts_tuple_rest_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirTupleLiteral([
                        hir.HirLiteral(1, "int"),
                        hir.HirLiteral("s", "str"),
                        hir.HirLiteral(True, "bool"),
                    ]),
                    [
                        hir.HirMatchCase(
                            kind="tuple",
                            pattern_elements=[
                                hir.HirMatchCase(kind="type", pattern_type=hir.HirPrimitiveType(hir.PrimitiveKind.INT64), body=[]),
                                hir.HirMatchCase(kind="wildcard", bind_name="middle", is_rest=True, body=[]),
                                hir.HirMatchCase(kind="type", pattern_type=hir.HirPrimitiveType(hir.PrimitiveKind.BOOL), body=[]),
                            ],
                            body=[hir.HirReturn(hir.HirNameRef("middle"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirTupleLiteral([]))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "tuple[str]")

    def test_adapts_guarded_match_case(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirLiteral(1, "int"),
                    [
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            guard=hir.HirLiteral(False, "bool"),
                            body=[hir.HirReturn(hir.HirLiteral("guarded", "str"))],
                        ),
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            body=[hir.HirReturn(hir.HirLiteral(2, "int"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_match_pattern_binding(self):
        adapter = CyHIRAdapter()
        statements = adapter.adapt_module_body(
            [
                hir.HirMatch(
                    hir.HirLiteral(1, "int"),
                    [
                        hir.HirMatchCase(
                            kind="literal",
                            pattern_expr=hir.HirLiteral(1, "int"),
                            bind_name="n",
                            guard=hir.HirBinOp("==", hir.HirNameRef("n"), hir.HirLiteral(1, "int")),
                            body=[hir.HirReturn(hir.HirNameRef("n"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral("miss", "str"))],
                        ),
                    ],
                )
            ]
        )

        result = TypeFlowEngine().analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_adapts_class_match_case(self):
        adapter = CyHIRAdapter()
        box = hir.HirClass(
            name="Box",
            members=[
                hir.HirVarDecl("tag", hir.HirPrimitiveType(hir.PrimitiveKind.STR)),
                hir.HirVarDecl("value", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
            ],
        )
        statements = adapter.adapt_module_body(
            [
                hir.HirVarDecl("box", initializer=hir.HirNewExpr(hir.HirUnresolvedType("Box"))),
                hir.HirAssign(hir.HirAttr(hir.HirNameRef("box"), "tag"), hir.HirLiteral("ok", "str")),
                hir.HirMatch(
                    hir.HirNameRef("box"),
                    [
                        hir.HirMatchCase(
                            kind="class",
                            pattern_type=hir.HirUnresolvedType("Box"),
                            pattern_fields=[
                                hir.HirMatchCase(
                                    kind="literal",
                                    pattern_expr=hir.HirLiteral("ok", "str"),
                                    field_name="tag",
                                    body=[],
                                )
                            ],
                            body=[hir.HirReturn(hir.HirAttr(hir.HirNameRef("box"), "value"))],
                        ),
                        hir.HirMatchCase(
                            kind="wildcard",
                            body=[hir.HirReturn(hir.HirLiteral("miss", "str"))],
                        ),
                    ],
                ),
            ]
        )

        result = TypeFlowEngine(classes=(adapter.adapt_class(box),)).analyze_cfg(statements)

        self.assertEqual(result.return_type, "int64")

    def test_rejects_unsupported_assignment_target(self):
        adapter = CyHIRAdapter()

        with self.assertRaises(UnsupportedHIRNode):
            adapter.adapt_stmt(
                hir.HirAssign(
                    hir.HirCall(hir.HirNameRef("make_ref"), []),
                    hir.HirLiteral(1, "int"),
                )
            )


if __name__ == "__main__":
    unittest.main()
