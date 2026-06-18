import unittest

from typeflow import (
    Assign,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Break,
    Call,
    ClassDef,
    ConditionalExpr,
    Continue,
    Del,
    DictLiteral,
    DifferentialCategory,
    Deref,
    Escape,
    ExceptHandler,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    FieldDef,
    For,
    FunctionDef,
    FunctionParam,
    GlobalDecl,
    HasAttr,
    HIRAdapter,
    InterfaceDef,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    KwStarArg,
    LambdaExpr,
    Literal,
    ListLiteral,
    LocalFunctionExpr,
    Match,
    MatchCase,
    MatchPattern,
    MethodCall,
    ModuleDef,
    ModuleSummary,
    Move,
    Name,
    NewObject,
    NonlocalDecl,
    Raise,
    RefAssign,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Try,
    TupleAssign,
    TupleLiteral,
    TypeIs,
    TypeLiteral,
    TypeOf,
    TypeEnv,
    TypeFlowEngine,
    TypeFlowError,
    TypeFlowPolicy,
    TypeSet,
    UnaryOp,
    UnsafeCast,
    UnsupportedHIRNode,
    VariantPolicy,
    VariantCons,
    VarDecl,
    While,
    If,
    classify_hir_resolved_type_differences,
    classify_type_difference,
    classify_type_map_differences,
    hir_type_to_typeflow_type,
    resolved_hir_type_map,
)
from typeflow.domain import AbstractValue, UNKNOWN_CONST
from typeflow.functions import EffectSet, SummaryStatus
from typeflow.types import parse_type
from cyc.hir import nodes as hir


class TypeFlowEngineTests(unittest.TestCase):
    def test_differential_type_classifier_categorizes_precision_and_bugs(self):
        self.assertEqual(
            classify_type_difference("int64", "int64").category,
            DifferentialCategory.SAME,
        )
        self.assertEqual(
            classify_type_difference("variant[int64, str]", "int64").category,
            DifferentialCategory.TYPEFLOW_MORE_PRECISE,
        )
        self.assertEqual(
            classify_type_difference("str", "variant[int64, str]").category,
            DifferentialCategory.CURRENT_MORE_PRECISE,
        )
        self.assertEqual(
            classify_type_difference("variant[int64, str]", "variant[int64, bool]").category,
            DifferentialCategory.POLICY_DIFFERENCE,
        )

        typeflow_bug = classify_type_difference(
            "variant[int64, str]",
            "int64",
            expected_runtime_type="str",
        )
        current_bug = classify_type_difference(
            "int64",
            "variant[int64, str]",
            expected_runtime_type="str",
        )

        self.assertEqual(typeflow_bug.category, DifferentialCategory.BUG)
        self.assertIn("TypeFlow result int64 misses expected runtime type str", typeflow_bug.reason)
        self.assertEqual(current_bug.category, DifferentialCategory.BUG)
        self.assertIn("current inferrer result int64 misses expected runtime type str", current_bug.reason)

    def test_differential_type_map_classifier_reports_counts_and_filters(self):
        report = classify_type_map_differences(
            {
                "same": "int64",
                "typeflow_precise": "variant[int64, str]",
                "current_precise": "str",
                "policy": "variant[int64, str]",
                "bug": "variant[int64, str]",
            },
            {
                "same": "int64",
                "typeflow_precise": "int64",
                "current_precise": "variant[int64, str]",
                "policy": "variant[int64, bool]",
                "bug": "int64",
            },
            expected_runtime_types={"bug": "str"},
        )

        counts = report.counts()
        self.assertEqual(counts[DifferentialCategory.SAME], 1)
        self.assertEqual(counts[DifferentialCategory.TYPEFLOW_MORE_PRECISE], 1)
        self.assertEqual(counts[DifferentialCategory.CURRENT_MORE_PRECISE], 1)
        self.assertEqual(counts[DifferentialCategory.POLICY_DIFFERENCE], 1)
        self.assertEqual(counts[DifferentialCategory.BUG], 1)
        self.assertEqual(
            [entry.label for entry in report.by_category(DifferentialCategory.BUG)],
            ["bug"],
        )

        with self.assertRaisesRegex(ValueError, "missing TypeFlow labels: missing"):
            classify_type_map_differences({"missing": "int64"}, {})
        with self.assertRaisesRegex(ValueError, "expected runtime labels not present"):
            classify_type_map_differences({"x": "int64"}, {"x": "int64"}, expected_runtime_types={"y": "int64"})

    def test_differential_normalizes_cy_hir_type_objects(self):
        self.assertEqual(
            hir_type_to_typeflow_type(
                hir.HirVariantType(
                    [
                        hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                        hir.HirPrimitiveType(hir.PrimitiveKind.STR),
                    ]
                )
            ),
            "variant[int64, str]",
        )
        self.assertEqual(
            hir_type_to_typeflow_type(
                hir.HirFuncType(
                    params=[
                        hir.HirRefType(hir.HirUnresolvedType("Box")),
                        hir.HirIListType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                    ],
                    return_type=hir.HirTypeObjectType(
                        hir.HirGenericClassType("Pair", [hir.HirPrimitiveType(hir.PrimitiveKind.STR)])
                    ),
                )
            ),
            "callable[[ref[Box], list[int64]], type[Pair[str]]]",
        )
        self.assertEqual(
            hir_type_to_typeflow_type(
                hir.HirConstrainedProtocolType(
                    "Readable",
                    {"Item": hir.HirPrimitiveType(hir.PrimitiveKind.INT64)},
                )
            ),
            "Readable[Item=int64]",
        )

    def test_differential_compares_hir_resolved_types_to_typeflow_results(self):
        current_same = hir.HirNameRef("same")
        current_same.resolved_type = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        current_precise = hir.HirNameRef("current_precise")
        current_precise.resolved_type = hir.HirPrimitiveType(hir.PrimitiveKind.STR)
        typeflow_precise = hir.HirNameRef("typeflow_precise")
        typeflow_precise.resolved_type = hir.HirVariantType(
            [
                hir.HirPrimitiveType(hir.PrimitiveKind.INT64),
                hir.HirPrimitiveType(hir.PrimitiveKind.STR),
            ]
        )

        current_map = resolved_hir_type_map(
            {
                "same": current_same,
                "current_precise": current_precise,
                "typeflow_precise": typeflow_precise,
            }
        )
        self.assertEqual(
            current_map,
            {
                "same": "int64",
                "current_precise": "str",
                "typeflow_precise": "variant[int64, str]",
            },
        )

        report = classify_hir_resolved_type_differences(
            {
                "same": current_same,
                "current_precise": current_precise,
                "typeflow_precise": typeflow_precise,
            },
            {
                "same": "int64",
                "current_precise": "variant[int64, str]",
                "typeflow_precise": "int64",
            },
        )

        counts = report.counts()
        self.assertEqual(counts[DifferentialCategory.SAME], 1)
        self.assertEqual(counts[DifferentialCategory.CURRENT_MORE_PRECISE], 1)
        self.assertEqual(counts[DifferentialCategory.TYPEFLOW_MORE_PRECISE], 1)

        unresolved = hir.HirNameRef("x")
        with self.assertRaisesRegex(ValueError, "has no resolved_type"):
            resolved_hir_type_map({"x": unresolved})

    def test_branch_join_infers_variant_candidate(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("a"))],
                ),
            ],
            initial_env=env,
        )

        x = result.env.lookup("x")
        self.assertIsNotNone(x)
        self.assertTrue(x.initialized)
        self.assertEqual(x.storage_type, "variant[int64, str]")
        self.assertEqual(x.value.type_set.member_names(), frozenset({"int64", "str"}))
        self.assertIsNotNone(x.value.variant)
        self.assertEqual(x.value.variant.tag_state, "one_of")

    def test_isinstance_narrowing_makes_variant_member_static(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("a"))],
                ),
                If(
                    IsInstance(Name("x"), "int64"),
                    [VarDecl("y", BinOp("+", Name("x"), Literal(1)))],
                    [VarDecl("y", Call("len", (Name("x"),)))],
                ),
            ],
            initial_env=env,
        )

        y = result.env.lookup("y")
        self.assertIsNotNone(y)
        self.assertTrue(y.initialized)
        self.assertEqual(y.value.type_set.member_names(), frozenset({"int64"}))
        self.assertEqual(y.storage_type, "int64")

    def test_chained_elif_negative_isinstance_narrowing_removes_prior_members(self):
        env = TypeEnv().assign(
            "x",
            AbstractValue.from_type_set(
                TypeSet.of("int64", "str", "bool"),
                storage_type="variant[bool, int64, str]",
            ),
            declared_type="variant[bool, int64, str]",
            storage_type="variant[bool, int64, str]",
        )

        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    IsInstance(Name("x"), "int64"),
                    [Return(BinOp("+", Name("x"), Literal(1)))],
                    [
                        If(
                            IsInstance(Name("x"), "str"),
                            [Return(Call("len", (Name("x"),)))],
                            [Return(UnaryOp("not", Name("x")))],
                        )
                    ],
                )
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[bool, int64]")

    def test_repeated_assignment_invalidates_prior_isinstance_narrowing(self):
        env = TypeEnv().assign(
            "x",
            AbstractValue.from_type_set(
                TypeSet.of("int64", "str"),
                storage_type="variant[int64, str]",
            ),
            declared_type="variant[int64, str]",
            storage_type="variant[int64, str]",
        )

        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    IsInstance(Name("x"), "int64"),
                    [
                        Assign("x", Literal("first")),
                        Assign("x", Literal(1)),
                        Assign("x", Literal("final")),
                        Return(Call("len", (Name("x"),))),
                    ],
                    [Return(Call("len", (Name("x"),)))],
                )
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_none_inequality_narrows_optional_variant(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", VariantCons("variant[int64, NoneType]", Literal(1)))],
                    [Assign("x", VariantCons("variant[int64, NoneType]", Literal(None)))],
                ),
                If(
                    BinOp("!=", Name("x"), Literal(None)),
                    [Return(BinOp("+", Name("x"), Literal(1)))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_none_equality_narrows_optional_variant_else_branch(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", VariantCons("variant[int64, NoneType]", Literal(1)))],
                    [Assign("x", VariantCons("variant[int64, NoneType]", Literal(None)))],
                ),
                If(
                    BinOp("==", Name("x"), Literal(None)),
                    [Return(Literal("none"))],
                    [Return(BinOp("+", Name("x"), Literal(1)))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_nullable_ref_none_check_narrows_before_deref(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze(
            [
                VarDecl("target", Literal(1)),
                VarDecl("p", annotation="ref[int64]"),
                If(
                    Name("cond"),
                    [Assign("p", Literal(None))],
                    [Assign("p", RefOf(Name("target")))],
                ),
                If(
                    BinOp("!=", Name("p"), Literal(None)),
                    [Return(Deref(Name("p")))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_unnarrowed_variant_rejects_invalid_operator_pair(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        engine = TypeFlowEngine()
        with self.assertRaisesRegex(TypeFlowError, "str \\+ int64"):
            engine.analyze(
                [
                    VarDecl("x"),
                    If(
                        Name("cond"),
                        [Assign("x", Literal(1))],
                        [Assign("x", Literal("a"))],
                    ),
                    VarDecl("y", BinOp("+", Name("x"), Literal(1))),
                ],
                initial_env=env,
            )

    def test_primitive_width_type_identity_and_numeric_literal_check_mode(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("small", Literal(255), annotation="uint8"),
                VarDecl("wide", Literal(-128), annotation="int8"),
                VarDecl("single", Literal(1.5), annotation="float32"),
                Return(TupleLiteral((Name("small"), Name("wide"), Name("single")))),
            ]
        )

        self.assertEqual(str(parse_type("uint8")), "uint8")
        self.assertEqual(result.return_type, "tuple[uint8, int8, float32]")

    def test_unsigned_and_small_integer_operators_preserve_exact_width(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("a", Literal(1), annotation="uint32"),
                VarDecl("b", Literal(2), annotation="uint32"),
                VarDecl("c", Literal(3), annotation="int16"),
                Return(
                    TupleLiteral((
                        BinOp("+", Name("a"), Name("b")),
                        BinOp("&", Name("a"), Name("b")),
                        UnaryOp("~", Name("c")),
                    ))
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[uint32, uint32, int16]")

    def test_float32_arithmetic_preserves_float32(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(1.0), annotation="float32"),
                VarDecl("right", Literal(2.0), annotation="float32"),
                Return(BinOp("*", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(result.return_type, "float32")

    def test_mixed_numeric_width_operator_promotes_primitive_width(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(1), annotation="int8"),
                VarDecl("right", Literal(2), annotation="int16"),
                Return(BinOp("+", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(result.return_type, "int16")

    def test_mixed_signed_unsigned_operator_matches_cy_primitive_width(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(255), annotation="uint8"),
                VarDecl("right", Literal(1), annotation="int8"),
                Return(BinOp("+", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(result.return_type, "int8")

        division = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(20), annotation="uint16"),
                VarDecl("right", Literal(8), annotation="int8"),
                Return(BinOp("//", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(division.return_type, "int16")

    def test_bool_numeric_operators_match_cy_primitive_surface(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("flag", BoolLiteral(True)),
                VarDecl("small", Literal(8), annotation="int8"),
                VarDecl("wide", Literal(20), annotation="uint16"),
                Return(
                    TupleLiteral((
                        BinOp("+", Name("flag"), Name("small")),
                        BinOp("+", Name("flag"), Name("wide")),
                        BinOp("*", Name("flag"), Name("flag")),
                        BinOp("/", Name("flag"), Name("small")),
                        BinOp("&", Name("flag"), Name("flag")),
                        BinOp("<<", Name("flag"), Name("small")),
                        UnaryOp("~", Name("flag")),
                    ))
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int8, uint16, int8, float64, bool, bool, bool]")

    def test_primitive_binop_constants_prune_control_flow(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("==", BinOp("+", Literal(1), BinOp("*", Literal(2), Literal(3))), Literal(7)),
                    [Return(Literal("folded"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_primitive_unary_and_string_constants_are_preserved(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    TupleLiteral(
                        (
                            UnaryOp("not", BoolLiteral(False)),
                            UnaryOp("-", Literal(5)),
                            UnaryOp("~", Literal(2)),
                            BinOp("+", Literal("cy"), Literal("lang")),
                            BinOp("<", Literal(1), Literal(2)),
                        )
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "tuple[bool, int64, int64, str, bool]")
        self.assertEqual(result.return_value.const_value, (True, -5, -3, "cylang", True))

    def test_primitive_constant_folding_keeps_runtime_traps_and_overflow_unknown(self):
        overflow = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(255), annotation="uint8"),
                VarDecl("right", Literal(1), annotation="uint8"),
                Return(BinOp("+", Name("left"), Name("right"))),
            ]
        )
        division = TypeFlowEngine().analyze_cfg([Return(BinOp("//", Literal(1), Literal(0)))])

        self.assertEqual(overflow.return_type, "uint8")
        self.assertIs(overflow.return_value.const_value, UNKNOWN_CONST)
        self.assertEqual(division.return_type, "int64")
        self.assertIs(division.return_value.const_value, UNKNOWN_CONST)

    def test_numeric_literal_check_mode_rejects_out_of_range_integer(self):
        with self.assertRaisesRegex(TypeFlowError, "does not fit uint8"):
            TypeFlowEngine().analyze_cfg([VarDecl("small", Literal(256), annotation="uint8")])
        with self.assertRaisesRegex(TypeFlowError, "does not fit uint64"):
            TypeFlowEngine().analyze_cfg([VarDecl("small", Literal(-1), annotation="uint64")])

    def test_loop_fixpoint_joins_possible_assignment_types(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze(
            [
                VarDecl("x", Literal(0)),
                While(
                    Name("cond"),
                    [Assign("x", Literal("last"))],
                ),
            ],
            initial_env=env,
        )

        x = result.env.lookup("x")
        self.assertIsNotNone(x)
        self.assertEqual(x.value.type_set.member_names(), frozenset({"int64", "str"}))
        self.assertEqual(x.storage_type, "variant[int64, str]")

        return_result = TypeFlowEngine().analyze(
            [
                VarDecl("x", Literal(0)),
                While(
                    Name("cond"),
                    [Assign("x", Literal("last"))],
                ),
                Return(Name("x")),
            ],
            initial_env=env,
        )
        self.assertEqual(return_result.return_type, "variant[int64, str]")

    def test_loop_type_set_growth_is_bounded_by_variant_member_cap(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        env = env.assign("flag", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(max_variant_members=2).analyze_cfg(
            [
                VarDecl("x", Literal(0), annotation="variant[bool, int64, str]"),
                While(
                    Name("cond"),
                    [
                        If(
                            Name("flag"),
                            [Assign("x", Literal("s"))],
                            [Assign("x", BoolLiteral(True))],
                        )
                    ],
                ),
            ],
            initial_env=env,
        )

        x = result.env.lookup("x")
        self.assertIsNotNone(x)
        self.assertTrue(x.value.type_set.is_top)
        self.assertEqual(x.value.type_set.top_bound, parse_type("variant[bool, int64, str]"))
        self.assertEqual(x.storage_type, "variant[bool, int64, str]")
        self.assertIn(
            ("x", "type is unresolved top/unknown"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

        return_result = TypeFlowEngine(max_variant_members=2).analyze_cfg(
            [
                VarDecl("x", Literal(0), annotation="variant[bool, int64, str]"),
                While(
                    Name("cond"),
                    [
                        If(
                            Name("flag"),
                            [Assign("x", Literal("s"))],
                            [Assign("x", BoolLiteral(True))],
                        )
                    ],
                ),
                Return(Name("x")),
            ],
            initial_env=env,
        )
        self.assertTrue(return_result.return_value.type_set.is_top)
        self.assertEqual(return_result.return_value.type_set.top_bound, parse_type("variant[bool, int64, str]"))

    def test_bounded_top_preserves_declared_storage_after_variant_member_cap(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(max_variant_members=1).analyze_cfg(
            [
                VarDecl("x", annotation="variant[int64, str]"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("last"))],
                ),
            ],
            initial_env=env,
        )

        x = result.env.lookup("x")
        self.assertIsNotNone(x)
        self.assertTrue(x.value.type_set.is_top)
        self.assertEqual(x.value.type_set.top_bound, parse_type("variant[int64, str]"))
        self.assertEqual(x.storage_type, "variant[int64, str]")
        self.assertIn(
            ("x", "type is unresolved top/unknown"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

        return_result = TypeFlowEngine(max_variant_members=1).analyze_cfg(
            [
                VarDecl("x", annotation="variant[int64, str]"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("last"))],
                ),
                Return(Name("x")),
            ],
            initial_env=env,
        )
        self.assertTrue(return_result.return_value.type_set.is_top)
        self.assertEqual(return_result.return_value.type_set.top_bound, parse_type("variant[int64, str]"))

    def test_typeset_bounded_top_join_keeps_matching_bound(self):
        bounded = TypeSet.top("Animal")
        joined = bounded.join(TypeSet.top("Animal"))

        self.assertTrue(joined.is_top)
        self.assertEqual(joined.top_bound, parse_type("Animal"))
        self.assertIsNone(joined.join(TypeSet.top("Token")).top_bound)

    def test_explicit_annotation_blocks_implicit_variant_widening(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        with self.assertRaisesRegex(TypeFlowError, "cannot assign str to int64"):
            TypeFlowEngine().analyze(
                [
                    VarDecl("x", Literal(0), annotation="int64"),
                    If(
                        Name("cond"),
                        [Assign("x", Literal(1))],
                        [Assign("x", Literal("a"))],
                    ),
                ],
                initial_env=env,
            )

    def test_explicit_variant_constructor_preserves_known_storage_tag(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", VariantCons("variant[int64, str]", Literal(1))),
            ]
        )

        value = result.env.lookup("value")
        self.assertIsNotNone(value)
        self.assertEqual(value.storage_type, "variant[int64, str]")
        self.assertEqual(value.value.type_set.member_names(), frozenset({"int64"}))
        self.assertIsNotNone(value.value.variant)
        self.assertEqual(value.value.variant.tag_state, "known")
        self.assertEqual(str(value.value.variant.known_type), "int64")

        returned = TypeFlowEngine().analyze_cfg(
            [Return(VariantCons("variant[int64, str]", Literal(1)))]
        )
        self.assertEqual(returned.return_value.storage_type, "variant[int64, str]")

    def test_explicit_variant_constructor_rejects_non_member_payload(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot assign bool to variant\\[int64, str\\]"):
            TypeFlowEngine().analyze_cfg(
                [Return(VariantCons("variant[int64, str]", BoolLiteral(True)))]
            )

    def test_explicit_variant_constructor_checks_selected_index(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot assign int64 to str"):
            TypeFlowEngine().analyze_cfg(
                [Return(VariantCons("variant[int64, str]", Literal(1), selected_index=1))]
            )

    def test_explicit_variant_constructor_selected_index_uses_source_order(self):
        result = TypeFlowEngine().analyze_cfg(
            [Return(VariantCons("variant[int64, float64]", Literal(1), selected_index=0))]
        )

        self.assertEqual(result.return_type, "int64")

    def test_constant_condition_prunes_unreachable_variant_member(self):
        result = TypeFlowEngine().analyze(
            [
                VarDecl("x"),
                If(
                    BoolLiteral(True),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("a"))],
                ),
            ],
        )

        x = result.env.lookup("x")
        self.assertIsNotNone(x)
        self.assertEqual(x.storage_type, "int64")
        self.assertEqual(x.value.type_set.member_names(), frozenset({"int64"}))

    def test_cfg_worklist_branch_join_infers_variant_candidate(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("a"))],
                ),
            ],
            initial_env=env,
        )

        x = result.env.lookup("x")
        self.assertIsNotNone(x)
        self.assertTrue(x.initialized)
        self.assertEqual(x.storage_type, "variant[int64, str]")
        self.assertEqual(x.value.type_set.member_names(), frozenset({"int64", "str"}))
        self.assertIsNotNone(x.value.variant)
        self.assertEqual(x.value.variant.tag_state, "one_of")

    def test_nested_independent_branches_do_not_enumerate_runtime_paths(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        body = [VarDecl("x", Literal(0))]
        for _ in range(24):
            body.append(
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("s"))],
                )
            )
        body.append(Return(Name("x")))

        result = TypeFlowEngine().analyze_cfg(body, initial_env=env)

        self.assertEqual(result.return_type, "variant[int64, str]")
        self.assertEqual(result.diagnostics, [])

    def test_generated_small_control_flow_programs_overapproximate_runtime_return_types(self):
        class _Returned(Exception):
            def __init__(self, value):
                self.value = value

        def eval_expr(expr, env):
            if isinstance(expr, BoolLiteral):
                return expr.value
            if isinstance(expr, Literal):
                return expr.value
            if isinstance(expr, Name):
                return env[expr.name]
            raise AssertionError(f"unsupported generated expression: {expr!r}")

        def exec_block(stmts, env):
            for stmt in stmts:
                if isinstance(stmt, VarDecl):
                    env[stmt.name] = None if stmt.initializer is None else eval_expr(stmt.initializer, env)
                    continue
                if isinstance(stmt, Assign):
                    env[stmt.name] = eval_expr(stmt.value, env)
                    continue
                if isinstance(stmt, If):
                    exec_block(stmt.then_body if eval_expr(stmt.condition, env) else stmt.else_body, env)
                    continue
                if isinstance(stmt, While):
                    iterations = 0
                    while eval_expr(stmt.condition, env):
                        iterations += 1
                        if iterations > 8:
                            raise AssertionError("generated loop did not terminate")
                        exec_block(stmt.body, env)
                    continue
                if isinstance(stmt, Return):
                    raise _Returned(None if stmt.value is None else eval_expr(stmt.value, env))
                raise AssertionError(f"unsupported generated statement: {stmt!r}")

        def runtime_type_name(value):
            if value is None:
                return "NoneType"
            if isinstance(value, bool):
                return "bool"
            if isinstance(value, int):
                return "int64"
            if isinstance(value, str):
                return "str"
            raise AssertionError(f"unsupported generated value: {value!r}")

        programs = [
            (
                ("a",),
                [
                    If(Name("a"), [Return(Literal(1))], [Return(Literal("s"))]),
                ],
            ),
            (
                ("a", "b"),
                [
                    If(
                        Name("a"),
                        [If(Name("b"), [Return(Literal(1))], [Return(Literal("s"))])],
                        [Return(Literal(None))],
                    ),
                ],
            ),
            (
                ("a", "b"),
                [
                    VarDecl("x", Literal(None)),
                    If(Name("a"), [Assign("x", Literal(1))], [Assign("x", Literal("s"))]),
                    If(Name("b"), [Assign("x", BoolLiteral(True))], []),
                    Return(Name("x")),
                ],
            ),
            (
                ("a",),
                [
                    VarDecl("x", Literal(None)),
                    While(Name("a"), [Assign("x", Literal(1)), Assign("a", BoolLiteral(False))]),
                    Return(Name("x")),
                ],
            ),
            (
                ("a", "b"),
                [
                    VarDecl("x", Literal(None)),
                    While(
                        Name("a"),
                        [
                            If(Name("b"), [Assign("x", Literal(1))], [Assign("x", Literal("s"))]),
                            Assign("a", BoolLiteral(False)),
                        ],
                    ),
                    Return(Name("x")),
                ],
            ),
        ]
        generated_values = (Literal(1), Literal("s"), BoolLiteral(True), Literal(None))
        for depth in range(1, 5):
            flags = tuple(chr(ord("a") + index) for index in range(depth))
            nested = Return(Literal(None))
            for index in reversed(range(depth)):
                nested = If(
                    Name(flags[index]),
                    [Return(generated_values[index % len(generated_values)])],
                    [nested],
                )
            programs.append((flags, [nested]))
        for value in generated_values:
            programs.append(
                (
                    ("a", "b"),
                    [
                        VarDecl("x", Literal(None)),
                        While(
                            Name("a"),
                            [
                                If(Name("b"), [Assign("x", value)], [Assign("x", Literal("fallback"))]),
                                Assign("a", BoolLiteral(False)),
                            ],
                        ),
                        Return(Name("x")),
                    ],
                )
            )

        for flags, body in programs:
            concrete_types = set()
            for mask in range(1 << len(flags)):
                runtime_env = {
                    flag: bool(mask & (1 << index))
                    for index, flag in enumerate(flags)
                }
                try:
                    exec_block(body, runtime_env)
                except _Returned as returned:
                    concrete_types.add(runtime_type_name(returned.value))
            typeflow_env = TypeEnv()
            for flag in flags:
                typeflow_env = typeflow_env.assign(flag, AbstractValue.of_type("bool"))
            result = TypeFlowEngine().analyze_cfg(body, initial_env=typeflow_env)
            self.assertFalse(result.return_value.type_set.is_top)
            self.assertLessEqual(concrete_types, result.return_value.type_set.member_names())

    def test_generated_small_function_programs_overapproximate_runtime_return_types(self):
        functions = (
            FunctionDef(
                name="choose",
                params=(FunctionParam("flag", "bool"),),
                body=(
                    If(Name("flag"), [Return(Literal(1))], [Return(Literal("s"))]),
                ),
            ),
            FunctionDef(
                name="loop_once",
                params=(FunctionParam("flag", "bool"), FunctionParam("alt", "bool")),
                body=(
                    VarDecl("x", Literal(None)),
                    While(
                        Name("flag"),
                        [
                            If(Name("alt"), [Assign("x", Literal(1))], [Assign("x", Literal("s"))]),
                            Assign("flag", BoolLiteral(False)),
                        ],
                    ),
                    Return(Name("x")),
                ),
            ),
            FunctionDef(
                name="recursive_pick",
                params=(FunctionParam("flag", "bool"),),
                body=(
                    If(
                        Name("flag"),
                        [Return(Literal(1))],
                        [Return(Call("recursive_pick", (BoolLiteral(True),)))],
                    ),
                ),
            ),
        )
        functions_by_name = {function.name: function for function in functions}

        class _Returned(Exception):
            def __init__(self, value):
                self.value = value

        def runtime_type_name(value):
            if value is None:
                return "NoneType"
            if isinstance(value, bool):
                return "bool"
            if isinstance(value, int):
                return "int64"
            if isinstance(value, str):
                return "str"
            raise AssertionError(f"unsupported generated value: {value!r}")

        def eval_expr(expr, env, depth=0):
            if depth > 8:
                raise AssertionError("generated call recursion did not terminate")
            if isinstance(expr, BoolLiteral):
                return expr.value
            if isinstance(expr, Literal):
                return expr.value
            if isinstance(expr, Name):
                return env[expr.name]
            if isinstance(expr, Call):
                function = functions_by_name[expr.name]
                local_env = {
                    param.name: eval_expr(arg, env, depth=depth + 1)
                    for param, arg in zip(function.params, expr.args, strict=True)
                }
                try:
                    exec_block(function.body, local_env, depth=depth + 1)
                except _Returned as returned:
                    return returned.value
                return None
            raise AssertionError(f"unsupported generated expression: {expr!r}")

        def exec_block(stmts, env, depth=0):
            for stmt in stmts:
                if isinstance(stmt, VarDecl):
                    env[stmt.name] = None if stmt.initializer is None else eval_expr(stmt.initializer, env, depth=depth)
                    continue
                if isinstance(stmt, Assign):
                    env[stmt.name] = eval_expr(stmt.value, env, depth=depth)
                    continue
                if isinstance(stmt, If):
                    exec_block(stmt.then_body if eval_expr(stmt.condition, env, depth=depth) else stmt.else_body, env, depth=depth)
                    continue
                if isinstance(stmt, While):
                    iterations = 0
                    while eval_expr(stmt.condition, env, depth=depth):
                        iterations += 1
                        if iterations > 8:
                            raise AssertionError("generated loop did not terminate")
                        exec_block(stmt.body, env, depth=depth)
                    continue
                if isinstance(stmt, Return):
                    raise _Returned(None if stmt.value is None else eval_expr(stmt.value, env, depth=depth))
                raise AssertionError(f"unsupported generated statement: {stmt!r}")

        programs = (
            (("a",), [Return(Call("choose", (Name("a"),)))]),
            (
                ("a", "b"),
                [
                    If(
                        Name("b"),
                        [Return(Call("choose", (Name("a"),)))],
                        [Return(Literal(None))],
                    ),
                ],
            ),
            (("a", "b"), [Return(Call("loop_once", (Name("a"), Name("b"))))]),
            (("a",), [Return(Call("recursive_pick", (Name("a"),)))]),
        )

        for flags, body in programs:
            concrete_types = set()
            for mask in range(1 << len(flags)):
                runtime_env = {
                    flag: bool(mask & (1 << index))
                    for index, flag in enumerate(flags)
                }
                try:
                    exec_block(body, runtime_env)
                except _Returned as returned:
                    concrete_types.add(runtime_type_name(returned.value))
            typeflow_env = TypeEnv()
            for flag in flags:
                typeflow_env = typeflow_env.assign(flag, AbstractValue.of_type("bool"))
            result = TypeFlowEngine(functions=functions).analyze_cfg(body, initial_env=typeflow_env)
            self.assertFalse(result.return_value.type_set.is_top)
            self.assertLessEqual(concrete_types, result.return_value.type_set.member_names())

    def test_cfg_worklist_loop_reaches_header_fixpoint(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                While(
                    Name("cond"),
                    [Assign("x", Literal("last"))],
                ),
                Return(Name("x")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_constant_condition_prunes_unreachable_variant_member(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x"),
                If(
                    BoolLiteral(True),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("a"))],
                ),
            ],
        )

        x = result.env.lookup("x")
        self.assertIsNotNone(x)
        self.assertEqual(x.storage_type, "int64")
        self.assertEqual(x.value.type_set.member_names(), frozenset({"int64"}))

    def test_cfg_break_flows_to_loop_exit(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                While(
                    Name("cond"),
                    [
                        Assign("x", Literal("break-value")),
                        Break(),
                        Assign("x", Literal(1)),
                    ],
                ),
                Return(Name("x")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_continue_flows_to_loop_header(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                While(
                    Name("cond"),
                    [
                        Assign("x", Literal("continue-value")),
                        Continue(),
                        Assign("x", Literal(1)),
                    ],
                ),
                Return(Name("x")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_function_summary_infers_return_type(self):
        pick = FunctionDef(
            name="pick",
            params=(FunctionParam("cond", "bool"),),
            body=(
                If(
                    Name("cond"),
                    [Return(Literal(1))],
                    [Return(Literal("fallback"))],
                ),
            ),
        )
        result = TypeFlowEngine(functions=(pick,)).analyze_cfg(
            [Return(Call("pick", (Literal(True),)))]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_function_call_accepts_keyword_arguments_by_param_name(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "str")),
            body=(Return(TupleLiteral((Name("left"), Name("right")))),),
        )

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [Return(Call("choose", kwargs=(("right", Literal("r")), ("left", Literal(1)))))]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_function_call_uses_default_argument_when_omitted(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "str", Literal("default"))),
            body=(Return(TupleLiteral((Name("left"), Name("right")))),),
        )

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [Return(Call("choose", (Literal(1),)))]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_function_call_autobinds_lvalue_to_cref_param(self):
        read = FunctionDef(
            name="read",
            params=(FunctionParam("value", "cref[int64]"),),
            body=(Return(BinOp("+", Name("value"), Literal(1))),),
            return_annotation="int64",
        )

        result = TypeFlowEngine(functions=(read,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Call("read", (Name("x"),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_function_call_autobinds_field_lvalue_to_cref_param(self):
        box = ClassDef(name="Box", fields=(FieldDef("value", "int64"),))
        read = FunctionDef(
            name="read",
            params=(FunctionParam("value", "cref[int64]"),),
            body=(Return(BinOp("+", Name("value"), Literal(1))),),
            return_annotation="int64",
        )

        result = TypeFlowEngine(classes=(box,), functions=(read,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                Return(Call("read", (FieldAccess(Name("box"), "value"),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_function_call_autobinds_index_lvalue_to_cref_param(self):
        read = FunctionDef(
            name="read",
            params=(FunctionParam("value", "cref[int64]"),),
            body=(Return(BinOp("+", Name("value"), Literal(1))),),
            return_annotation="int64",
        )

        result = TypeFlowEngine(functions=(read,)).analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                Return(Call("read", (IndexAccess(Name("xs"), Literal(0)),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_function_call_rejects_non_lvalue_for_cref_param(self):
        read = FunctionDef(
            name="read",
            params=(FunctionParam("value", "cref[int64]"),),
            body=(Return(BinOp("+", Name("value"), Literal(1))),),
            return_annotation="int64",
        )

        with self.assertRaisesRegex(TypeFlowError, "no overload of function 'read' accepts argument type"):
            TypeFlowEngine(functions=(read,)).analyze_cfg(
                [Return(Call("read", (Literal(1),)))]
            )

    def test_method_call_autobinds_lvalue_to_cref_param(self):
        reader = ClassDef(
            name="Reader",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Reader"), FunctionParam("value", "cref[int64]")),
                    body=(Return(BinOp("+", Name("value"), Literal(1))),),
                    return_annotation="int64",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(reader,)).analyze_cfg(
            [
                VarDecl("reader", NewObject("Reader")),
                VarDecl("x", Literal(1)),
                Return(MethodCall(Name("reader"), "read", (Name("x"),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_constructor_autobinds_lvalue_to_cref_param(self):
        holder = ClassDef(
            name="Holder",
            fields=(FieldDef("value", "int64"),),
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Holder"), FunctionParam("value", "cref[int64]")),
                    body=(FieldAssign(Name("self"), "value", BinOp("+", Name("value"), Literal(0))),),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("holder", NewObject("Holder", (Name("x"),))),
                Return(FieldAccess(Name("holder"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_invoke_autobinds_lvalue_to_cref_param(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl(
                    "read",
                    LambdaExpr(
                        params=(FunctionParam("value", "cref[int64]"),),
                        body=(Return(BinOp("+", Name("value"), Literal(1))),),
                    ),
                ),
                VarDecl("x", Literal(1)),
                Return(Invoke(Name("read"), (Name("x"),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_function_call_rejects_default_argument_with_wrong_type(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "str", Literal(2))),
            body=(Return(TupleLiteral((Name("left"), Name("right")))),),
        )

        with self.assertRaisesRegex(TypeFlowError, "default argument for parameter 'right'"):
            TypeFlowEngine(functions=(choose,)).analyze_cfg(
                [Return(Call("choose", (Literal(1),)))]
            )

    def test_function_call_expands_dynamic_tuple_starargs(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "str")),
            body=(Return(TupleLiteral((Name("left"), Name("right")))),),
        )

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [
                VarDecl("args", TupleLiteral((Literal(1), Literal("r")))),
                Return(Call("choose", (StarArg(Name("args")),))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_function_call_rejects_non_tuple_starargs(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"),),
            body=(Return(Name("left")),),
        )

        with self.assertRaisesRegex(TypeFlowError, "\\*args expects tuple value"):
            TypeFlowEngine(functions=(choose,)).analyze_cfg(
                [Return(Call("choose", (StarArg(Literal(1)),)))]
            )

    def test_function_call_expands_dynamic_dict_kwstar(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "str")),
            body=(Return(TupleLiteral((Name("left"), Name("right")))),),
        )

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [
                VarDecl(
                    "kwargs",
                    DictLiteral(
                        (
                            (Literal("right"), Literal("r")),
                            (Literal("left"), Literal(1)),
                        )
                    ),
                ),
                Return(Call("choose", kwarg_unpacks=(KwStarArg(Name("kwargs")),))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_function_call_expands_index_built_dict_kwstar_with_annotation(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "str")),
            body=(Return(TupleLiteral((Name("left"), Name("right")))),),
        )

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [
                VarDecl("kwargs", DictLiteral(()), annotation="dict[str, variant[int64, str]]"),
                IndexAssign(Name("kwargs"), Literal("left"), Literal(1)),
                IndexAssign(Name("kwargs"), Literal("right"), Literal("r")),
                Return(Call("choose", kwarg_unpacks=(KwStarArg(Name("kwargs")),))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_method_call_expands_index_built_dict_kwstar_with_annotation(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="pair",
                    params=(
                        FunctionParam("self", "Box"),
                        FunctionParam("left", "int64"),
                        FunctionParam("right", "str"),
                    ),
                    body=(Return(TupleLiteral((Name("left"), Name("right")))),),
                    return_annotation="tuple[int64, str]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("kwargs", DictLiteral(()), annotation="dict[str, variant[int64, str]]"),
                IndexAssign(Name("kwargs"), Literal("left"), Literal(1)),
                IndexAssign(Name("kwargs"), Literal("right"), Literal("r")),
                Return(MethodCall(Name("box"), "pair", kwarg_unpacks=(KwStarArg(Name("kwargs")),))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_empty_container_literals_check_against_explicit_annotations(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral(()), annotation="list[int64]"),
                VarDecl("seen", SetLiteral(()), annotation="set[str]"),
                VarDecl("mapping", DictLiteral(()), annotation="dict[str, int64]"),
                Return(TupleLiteral((Name("xs"), Name("seen"), Name("mapping")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[list[int64], set[str], dict[str, int64]]")

    def test_function_call_accepts_unknown_shape_dict_kwstar(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"),),
            body=(Return(Name("left")),),
        )
        env = TypeEnv().assign("kwargs", AbstractValue.of_type("dict[str, int64]"))

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [Return(Call("choose", kwarg_unpacks=(KwStarArg(Name("kwargs")),)))],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_method_call_accepts_unknown_shape_variant_dict_kwstar(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="pair",
                    params=(
                        FunctionParam("self", "Box"),
                        FunctionParam("left", "int64"),
                        FunctionParam("right", "str"),
                    ),
                    body=(Return(TupleLiteral((Name("left"), Name("right")))),),
                    return_annotation="tuple[int64, str]",
                ),
            ),
        )
        env = TypeEnv().assign(
            "kwargs",
            AbstractValue.of_type("dict[str, variant[int64, str]]"),
            declared_type="dict[str, variant[int64, str]]",
            storage_type="dict[str, variant[int64, str]]",
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                Return(MethodCall(Name("box"), "pair", kwarg_unpacks=(KwStarArg(Name("kwargs")),))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_method_call_accepts_unknown_shape_kwstar_mixed_with_explicit_argument(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="pair",
                    params=(
                        FunctionParam("self", "Box"),
                        FunctionParam("left", "int64"),
                        FunctionParam("right", "str"),
                    ),
                    body=(Return(TupleLiteral((Name("left"), Name("right")))),),
                    return_annotation="tuple[int64, str]",
                ),
            ),
        )
        env = TypeEnv().assign("kwargs", AbstractValue.of_type("dict[str, str]"))

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                Return(MethodCall(Name("box"), "pair", (Literal(1),), kwarg_unpacks=(KwStarArg(Name("kwargs")),))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")
        self.assertIn("dynamic **kwargs may overlap explicit argument(s): left", result.diagnostics)

    def test_method_call_joins_multiple_unknown_shape_kwstars(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="pick",
                    params=(
                        FunctionParam("self", "Box"),
                        FunctionParam("value", "variant[int64, str]"),
                    ),
                    body=(Return(Name("value")),),
                    return_annotation="variant[int64, str]",
                ),
            ),
        )
        env = TypeEnv().assign("left", AbstractValue.of_type("dict[str, int64]"))
        env = env.assign("right", AbstractValue.of_type("dict[str, str]"))

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                Return(
                    MethodCall(
                        Name("box"),
                        "pick",
                        kwarg_unpacks=(KwStarArg(Name("left")), KwStarArg(Name("right"))),
                    )
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")
        self.assertIn(
            "multiple dynamic **kwargs may overlap; value types were joined conservatively",
            result.diagnostics,
        )

    def test_function_call_accepts_unknown_shape_kwstar_mixed_with_positional_argument(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "int64")),
            body=(Return(Name("right")),),
        )
        env = TypeEnv().assign("kwargs", AbstractValue.of_type("dict[str, int64]"))

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [Return(Call("choose", (Literal(1),), kwarg_unpacks=(KwStarArg(Name("kwargs")),)))],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")
        self.assertIn("dynamic **kwargs may overlap explicit argument(s): left", result.diagnostics)

    def test_function_call_accepts_unknown_shape_kwstar_mixed_with_named_argument(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"), FunctionParam("right", "str")),
            body=(Return(TupleLiteral((Name("left"), Name("right")))),),
        )
        env = TypeEnv().assign("kwargs", AbstractValue.of_type("dict[str, str]"))

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [Return(Call("choose", kwargs=(("left", Literal(1)),), kwarg_unpacks=(KwStarArg(Name("kwargs")),)))],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")
        self.assertIn("dynamic **kwargs may overlap explicit argument(s): left", result.diagnostics)

    def test_function_call_joins_multiple_unknown_shape_kwstars(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("value", "variant[int64, str]"),),
            body=(Return(Name("value")),),
        )
        env = TypeEnv().assign("left", AbstractValue.of_type("dict[str, int64]"))
        env = env.assign("right", AbstractValue.of_type("dict[str, str]"))

        result = TypeFlowEngine(functions=(choose,)).analyze_cfg(
            [
                Return(
                    Call(
                        "choose",
                        kwarg_unpacks=(KwStarArg(Name("left")), KwStarArg(Name("right"))),
                    )
                )
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")
        self.assertIn(
            "multiple dynamic **kwargs may overlap; value types were joined conservatively",
            result.diagnostics,
        )

    def test_function_call_rejects_non_string_key_kwstar(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"),),
            body=(Return(Name("left")),),
        )

        with self.assertRaisesRegex(TypeFlowError, "statically known string-key dict literal"):
            TypeFlowEngine(functions=(choose,)).analyze_cfg(
                [
                    Return(
                        Call(
                            "choose",
                            kwarg_unpacks=(KwStarArg(DictLiteral(((Literal(1), Literal("value")),))),),
                        )
                    )
                ]
            )

    def test_function_call_rejects_unknown_keyword_argument(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "int64"),),
            body=(Return(Name("left")),),
        )

        with self.assertRaisesRegex(TypeFlowError, "no overload of function 'choose' accepts"):
            TypeFlowEngine(functions=(choose,)).analyze_cfg(
                [Return(Call("choose", kwargs=(("missing", Literal(1)),)))]
            )

    def test_conditional_expr_joins_branch_types(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        result = TypeFlowEngine().analyze_cfg(
            [Return(ConditionalExpr(Name("cond"), Literal(1), Literal("fallback")))],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_conditional_expr_uses_condition_narrowing(self):
        env = TypeEnv().assign(
            "x",
            AbstractValue.from_type_set(TypeSet.of("int64", "str"), storage_type="variant[int64, str]"),
            declared_type="variant[int64, str]",
            storage_type="variant[int64, str]",
        )

        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    ConditionalExpr(
                        IsInstance(Name("x"), "int64"),
                        BinOp("+", Name("x"), Literal(1)),
                        Call("len", (Name("x"),)),
                    )
                )
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_bool_and_short_circuits_unreachable_rhs(self):
        result = TypeFlowEngine().analyze_cfg(
            [Return(BinOp("and", BoolLiteral(False), Name("missing")))]
        )

        self.assertEqual(result.return_type, "bool")

    def test_bool_or_short_circuits_unreachable_rhs(self):
        result = TypeFlowEngine().analyze_cfg(
            [Return(BinOp("or", BoolLiteral(True), Name("missing")))]
        )

        self.assertEqual(result.return_type, "bool")

    def test_bool_and_rhs_uses_left_condition_narrowing(self):
        env = TypeEnv().assign(
            "x",
            AbstractValue.from_type_set(TypeSet.of("int64", "str"), storage_type="variant[int64, str]"),
            declared_type="variant[int64, str]",
            storage_type="variant[int64, str]",
        )

        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    BinOp(
                        "and",
                        IsInstance(Name("x"), "int64"),
                        BinOp("==", BinOp("+", Name("x"), Literal(1)), Literal(2)),
                    )
                )
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "bool")

    def test_conditional_expr_condition_effect_updates_branch_env(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(BoolLiteral(True)),
            ),
            return_annotation="bool",
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("value", ConditionalExpr(Call("mutate", (Name("box"),)), FieldAccess(Name("box"), "value"), Literal("miss"))),
                Return(Name("value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_statement_bool_and_short_circuit_skips_rhs_effect(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(BoolLiteral(True)),
            ),
            return_annotation="bool",
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("flag", BinOp("and", BoolLiteral(False), Call("mutate", (Name("box"),)))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_membership_accepts_core_containers(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("a", BinOp("in", Literal(1), ListLiteral((Literal(1), Literal(2))))),
                VarDecl("b", BinOp("not in", Literal("x"), DictLiteral(((Literal("x"), Literal(1)),)))),
                VarDecl("c", BinOp("in", Literal("x"), TupleLiteral((Literal(1), Literal("x"))))),
                VarDecl("d", BinOp("in", Literal("x"), Literal("xyz"))),
                VarDecl("e", BinOp("in", Literal(1), MethodCall(DictLiteral(((Literal("a"), Literal(1)),)), "values"))),
            ]
        )

        self.assertEqual(result.env.lookup("a").storage_type, "bool")
        self.assertEqual(result.env.lookup("b").storage_type, "bool")
        self.assertEqual(result.env.lookup("c").storage_type, "bool")
        self.assertEqual(result.env.lookup("d").storage_type, "bool")
        self.assertEqual(result.env.lookup("e").storage_type, "bool")

    def test_static_membership_prunes_container_branches(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("in", Literal("b"), ListLiteral((Literal("a"), Literal("b")))),
                    [Return(Literal("list"))],
                    [Return(Literal(0))],
                )
            ]
        )
        self.assertEqual(result.return_type, "str")

        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("not in", Literal("missing"), DictLiteral(((Literal("a"), Literal(1)),))),
                    [Return(Literal("dict"))],
                    [Return(Literal(0))],
                )
            ]
        )
        self.assertEqual(result.return_type, "str")

        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("not in", Literal(1), TupleLiteral(())),
                    [Return(Literal("empty"))],
                    [Return(Literal(0))],
                )
            ]
        )
        self.assertEqual(result.return_type, "str")

    def test_static_dict_view_membership_prunes_branches(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                VarDecl("values", MethodCall(Name("d"), "values")),
                VarDecl("items", MethodCall(Name("d"), "items")),
                If(
                    BinOp("in", Literal(2), Name("values")),
                    [
                        If(
                            BinOp("in", TupleLiteral((Literal("a"), Literal(1))), Name("items")),
                            [Return(Literal("views"))],
                            [Return(Literal(0))],
                        )
                    ],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_membership_rejects_incompatible_element_type(self):
        with self.assertRaisesRegex(TypeFlowError, "operator 'in' is not valid for membership"):
            TypeFlowEngine().analyze_cfg(
                [Return(BinOp("in", Literal("x"), ListLiteral((Literal(1), Literal(2)))))]
            )

    def test_contains_method_accepts_core_containers(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("a", MethodCall(ListLiteral((Literal(1), Literal(2))), "contains", (Literal(1),))),
                VarDecl("b", MethodCall(DictLiteral(((Literal("x"), Literal(1)),)), "contains", (Literal("x"),))),
                VarDecl("c", MethodCall(TupleLiteral((Literal(1), Literal("x"))), "contains", (Literal("x"),))),
                VarDecl("d", MethodCall(MethodCall(DictLiteral(((Literal("a"), Literal(1)),)), "values"), "contains", (Literal(1),))),
            ]
        )

        self.assertEqual(result.env.lookup("a").storage_type, "bool")
        self.assertEqual(result.env.lookup("b").storage_type, "bool")
        self.assertEqual(result.env.lookup("c").storage_type, "bool")
        self.assertEqual(result.env.lookup("d").storage_type, "bool")

    def test_static_contains_method_prunes_branch(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    MethodCall(SetLiteral((Literal(1), Literal(2))), "contains", (Literal(2),)),
                    [Return(Literal("set"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_recursive_function_summary_reaches_fixed_point(self):
        loopish = FunctionDef(
            name="loopish",
            params=(FunctionParam("cond", "bool"),),
            body=(
                If(
                    Name("cond"),
                    [Return(Literal(1))],
                    [Return(Call("loopish", (Name("cond"),)))],
                ),
            ),
        )
        result = TypeFlowEngine(functions=(loopish,)).analyze_cfg(
            [Return(Call("loopish", (Literal(True),)))]
        )

        self.assertEqual(result.return_type, "int64")

    def test_recursive_function_summary_reports_non_convergence(self):
        loopish = FunctionDef(
            name="loopish",
            params=(FunctionParam("cond", "bool"),),
            body=(
                If(
                    Name("cond"),
                    [Return(Literal(1))],
                    [Return(Call("loopish", (Name("cond"),)))],
                ),
            ),
        )
        engine = TypeFlowEngine(functions=(loopish,), max_summary_iterations=1)

        with self.assertRaisesRegex(TypeFlowError, "function summary 'loopish' did not converge"):
            engine.analyze_cfg([Return(Call("loopish", (Literal(True),)))])

        self.assertTrue(any(summary.status == SummaryStatus.FAILED for summary in engine._summaries.values()))

    def test_recursive_function_summary_checks_explicit_return_annotation_without_widening(self):
        pick = FunctionDef(
            name="pick",
            params=(FunctionParam("cond", "bool"),),
            body=(
                If(
                    Name("cond"),
                    [Return(Call("pick", (BoolLiteral(False),)))],
                    [Return(Literal(1))],
                ),
            ),
            return_annotation="variant[int64, str]",
        )

        result = TypeFlowEngine(functions=(pick,)).analyze_cfg(
            [Return(Call("pick", (Literal(True),)))]
        )

        self.assertEqual(result.return_type, "int64")

    def test_recursive_function_return_annotation_rejects_incompatible_branch(self):
        bad = FunctionDef(
            name="bad",
            params=(FunctionParam("cond", "bool"),),
            body=(
                If(
                    Name("cond"),
                    [Return(Call("bad", (BoolLiteral(False),)))],
                    [Return(Literal("not-int"))],
                ),
            ),
            return_annotation="int64",
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot assign str to int64"):
            TypeFlowEngine(functions=(bad,)).analyze_cfg(
                [Return(Call("bad", (Literal(True),)))]
            )

    def test_recursive_generic_function_summary_specializes_return_type(self):
        echo = FunctionDef(
            name="echo",
            params=(FunctionParam("cond", "bool"), FunctionParam("value", "T")),
            body=(
                If(
                    Name("cond"),
                    [Return(Call("echo", (BoolLiteral(False), Name("value"))))],
                    [Return(Name("value"))],
                ),
            ),
            return_annotation="T",
            type_params=("T",),
        )
        engine = TypeFlowEngine(functions=(echo,))

        int_result = engine.analyze_cfg([Return(Call("echo", (Literal(True), Literal(1))))])
        str_result = engine.analyze_cfg([Return(Call("echo", (Literal(True), Literal("s"))))])

        self.assertEqual(int_result.return_type, "int64")
        self.assertEqual(str_result.return_type, "str")

    def test_mutually_recursive_function_summaries_reach_fixed_point(self):
        left = FunctionDef(
            name="left",
            params=(FunctionParam("cond", "bool"),),
            body=(
                If(
                    Name("cond"),
                    [Return(Call("right", (Name("cond"),)))],
                    [Return(Literal(1))],
                ),
            ),
        )
        right = FunctionDef(
            name="right",
            params=(FunctionParam("cond", "bool"),),
            body=(
                If(
                    Name("cond"),
                    [Return(Call("left", (Name("cond"),)))],
                    [Return(Literal("done"))],
                ),
            ),
        )

        engine = TypeFlowEngine(functions=(left, right))
        left_result = engine.analyze_cfg([Return(Call("left", (Literal(True),)))])
        right_result = engine.analyze_cfg([Return(Call("right", (Literal(True),)))])

        self.assertEqual(left_result.return_type, "variant[int64, str]")
        self.assertEqual(right_result.return_type, "variant[int64, str]")

    def test_function_return_annotation_rejects_incompatible_summary(self):
        bad = FunctionDef(
            name="bad",
            params=(),
            body=(Return(Literal("not-int")),),
            return_annotation="int64",
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot assign str to int64"):
            TypeFlowEngine(functions=(bad,)).analyze_cfg([Return(Call("bad"))])

    def test_cross_module_call_consumes_function_summary(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="describe",
                    params=(FunctionParam("value", "int64"),),
                    body=(Return(Literal("number")),),
                ),
            ),
        )
        result = TypeFlowEngine(modules=(lib,)).analyze_cfg(
            [Return(Call("lib.describe", (Literal(1),)))]
        )

        self.assertEqual(result.return_type, "str")

    def test_external_summary_uses_declared_return_type(self):
        external = FunctionDef(
            name="sidecar_describe",
            params=(FunctionParam("value", "int64"),),
            body=(),
            return_annotation="str",
            external=True,
        )

        result = TypeFlowEngine(functions=(external,)).analyze_cfg(
            [Return(Call("sidecar_describe", (Literal(1),)))]
        )

        self.assertEqual(result.return_type, "str")

    def test_external_summary_applies_declared_effects(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="sidecar_mutate",
            params=(FunctionParam("box", "Box"),),
            body=(),
            return_annotation="NoneType",
            declared_effects=EffectSet(mutates_params=frozenset({0})),
            external=True,
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                ExprStmt(Call("sidecar_mutate", (Name("box"),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cross_module_external_generic_summary_specializes_return_type(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="identity",
                    params=(FunctionParam("value", "T"),),
                    body=(),
                    return_annotation="T",
                    type_params=("T",),
                    external=True,
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("lib.identity", (Literal("x"),)))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_function_body_resolves_sibling_generic_call_relative_to_declaring_module(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="identity",
                    params=(FunctionParam("value", "T"),),
                    body=(Return(Name("value")),),
                    return_annotation="T",
                    type_params=("T",),
                ),
                FunctionDef(
                    name="main",
                    params=(),
                    body=(Return(Call("identity", (Literal("x"),))),),
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("lib.main"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_function_body_keeps_same_short_name_siblings_separate(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="identity",
                    params=(FunctionParam("value", "T"),),
                    body=(Return(Name("value")),),
                    return_annotation="T",
                    type_params=("T",),
                ),
                FunctionDef(
                    name="main",
                    params=(),
                    body=(Return(Call("identity", (Literal(1),))),),
                ),
            ),
        )
        other = ModuleDef(
            name="other",
            functions=(
                FunctionDef(
                    name="identity",
                    params=(FunctionParam("value", "T"),),
                    body=(Return(Name("value")),),
                    return_annotation="T",
                    type_params=("T",),
                ),
                FunctionDef(
                    name="main",
                    params=(),
                    body=(Return(Call("identity", (Literal("s"),))),),
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib", "other"))

        result = TypeFlowEngine(modules=(lib, other, app)).analyze_module(
            "app",
            [Return(TupleLiteral((Call("lib.main"), Call("other.main"))))],
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_module_function_body_applies_sibling_call_field_write_effects(self):
        box = ClassDef(
            name="Box",
            module="lib",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="write",
                    params=(FunctionParam("box", "Box"),),
                    body=(FieldAssign(Name("box"), "value", Literal("updated")),),
                    return_annotation="NoneType",
                ),
                FunctionDef(
                    name="main",
                    params=(),
                    body=(
                        VarDecl("box", NewObject("Box")),
                        FieldAssign(Name("box"), "value", Literal(1)),
                        ExprStmt(Call("write", (Name("box"),))),
                        Return(FieldAccess(Name("box"), "value")),
                    ),
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(classes=(box,), modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("lib.main"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_external_summary_resolves_return_annotation_in_declaring_module(self):
        dep = ModuleDef(name="dep")
        lib = ModuleDef(
            name="lib",
            imports=("dep",),
            functions=(
                FunctionDef(
                    name="make",
                    params=(),
                    body=(),
                    return_annotation="dep.Token",
                    external=True,
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(
            classes=(ClassDef(name="dep.Token"),),
            modules=(dep, lib, app),
        ).analyze_module(
            "app",
            [Return(Call("lib.make", ()))],
        )

        self.assertEqual(result.return_type, "dep.Token")

    def test_cross_module_recursive_calls_reach_fixed_point_across_import_cycle(self):
        left = ModuleDef(
            name="left",
            imports=("right",),
            functions=(
                FunctionDef(
                    name="f",
                    params=(FunctionParam("cond", "bool"),),
                    body=(
                        If(
                            Name("cond"),
                            [Return(Call("right.g", (Name("cond"),)))],
                            [Return(Literal(1))],
                        ),
                    ),
                ),
            ),
        )
        right = ModuleDef(
            name="right",
            imports=("left",),
            functions=(
                FunctionDef(
                    name="g",
                    params=(FunctionParam("cond", "bool"),),
                    body=(
                        If(
                            Name("cond"),
                            [Return(Call("left.f", (Name("cond"),)))],
                            [Return(Literal("done"))],
                        ),
                    ),
                ),
            ),
        )

        engine = TypeFlowEngine(modules=(left, right))
        result = engine.analyze_module(
            "left",
            [Return(Call("left.f", (Literal(True),)))],
        )

        self.assertEqual(result.return_type, "variant[int64, str]")
        solved = {
            (summary.key.module, summary.key.name): summary
            for summary in engine._summaries.values()
            if summary.status == SummaryStatus.SOLVED
        }
        self.assertEqual(solved[("left", "f")].return_value.type_set.to_storage_type(), "variant[int64, str]")
        self.assertEqual(solved[("right", "g")].return_value.type_set.to_storage_type(), "variant[int64, str]")

    def test_module_import_allows_qualified_summary_call(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="describe",
                    params=(FunctionParam("value", "int64"),),
                    body=(Return(Literal("number")),),
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("lib.describe", (Literal(1),)))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_summary_exposes_globals_imports_and_solved_function_summaries(self):
        dep = ModuleDef(name="dep")
        lib = ModuleDef(
            name="lib",
            imports=("dep",),
            globals=(VarDecl("seed", Literal("ready"), annotation="str"),),
            functions=(
                FunctionDef(
                    name="read",
                    params=(),
                    body=(Return(Name("seed")),),
                    return_annotation="str",
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",))
        engine = TypeFlowEngine(modules=(dep, lib, app))

        result = engine.analyze_module("app", [Return(Call("lib.read", ()))])
        summary = engine.module_summary("lib")

        self.assertIsInstance(summary, ModuleSummary)
        self.assertEqual(result.return_type, "str")
        self.assertEqual(summary.imports, ("dep",))
        self.assertEqual(summary.globals["seed"].storage_type, "str")
        self.assertEqual(summary.globals["seed"].value.type_set.to_storage_type(), "str")
        self.assertEqual(
            [(item.key.module, item.key.name, item.status) for item in summary.function_summaries],
            [("lib", "read", SummaryStatus.SOLVED)],
        )

    def test_module_import_graph_rejects_unimported_qualified_call(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="describe",
                    params=(FunctionParam("value", "int64"),),
                    body=(Return(Literal("number")),),
                ),
            ),
        )
        app = ModuleDef(name="app")

        with self.assertRaisesRegex(TypeFlowError, "without import"):
            TypeFlowEngine(modules=(lib, app)).analyze_module(
                "app",
                [Return(Call("lib.describe", (Literal(1),)))],
            )

    def test_module_globals_initialize_before_module_body(self):
        app = ModuleDef(
            name="app",
            globals=(VarDecl("answer", Literal(42)),),
        )
        result = TypeFlowEngine(modules=(app,)).analyze_module(
            "app",
            [Return(Name("answer"))],
        )

        self.assertEqual(result.return_type, "int64")

    def test_imported_module_globals_initialize_before_importer(self):
        lib = ModuleDef(
            name="lib",
            globals=(VarDecl("seed", Literal("ready")),),
        )
        app = ModuleDef(
            name="app",
            imports=("lib",),
            globals=(VarDecl("local", Name("seed")),),
        )
        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Name("local"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_function_reads_module_global(self):
        module = ModuleDef(
            name="main",
            globals=(VarDecl("seed", Literal("ready")),),
            functions=(
                FunctionDef(
                    name="read",
                    params=(),
                    body=(Return(Name("seed")),),
                    module="main",
                ),
            ),
        )

        result = TypeFlowEngine(modules=(module,)).analyze_module(
            "main",
            [Return(Call("main.read"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_class_method_inherits_declaring_module_environment(self):
        reader = ClassDef(
            name="Reader",
            module="main",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Reader"),),
                    body=(Return(Name("seed")),),
                    return_annotation="str",
                ),
            ),
        )
        module = ModuleDef(
            name="main",
            globals=(VarDecl("seed", Literal("ready"), annotation="str"),),
        )

        result = TypeFlowEngine(classes=(reader,), modules=(module,)).analyze_module(
            "main",
            [
                VarDecl("reader", NewObject("Reader")),
                Return(MethodCall(Name("reader"), "read")),
            ],
        )

        self.assertEqual(result.return_type, "str")

    def test_imported_class_method_uses_declaring_module_global_environment(self):
        reader = ClassDef(
            name="Reader",
            module="lib",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Reader"),),
                    body=(Return(Name("seed")),),
                    return_annotation="str",
                ),
            ),
        )
        lib = ModuleDef(
            name="lib",
            globals=(VarDecl("seed", Literal("ready"), annotation="str"),),
        )
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(classes=(reader,), modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("reader", NewObject("lib.Reader")),
                Return(MethodCall(Name("reader"), "read")),
            ],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_interface_method_inherits_declaring_module_metadata(self):
        interface = InterfaceDef(
            name="Readable",
            module="main",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Readable"),),
                    body=(),
                    return_annotation="str",
                ),
            ),
        )
        engine = TypeFlowEngine(interfaces=(interface,), modules=(ModuleDef(name="main"),))

        self.assertEqual(engine.interfaces["Readable"].methods[0].module, "main")

    def test_global_declaration_allows_module_global_assignment_inside_function(self):
        module = ModuleDef(
            name="main",
            globals=(VarDecl("counter", Literal(0), annotation="int64"),),
            functions=(
                FunctionDef(
                    name="bump",
                    params=(),
                    body=(
                        GlobalDecl(("counter",)),
                        Assign("counter", Literal(1)),
                        Return(Name("counter")),
                    ),
                    module="main",
                ),
            ),
        )

        result = TypeFlowEngine(modules=(module,)).analyze_module(
            "main",
            [Return(Call("main.bump"))],
        )

        self.assertEqual(result.return_type, "int64")

    def test_global_write_effect_updates_caller_visible_module_global(self):
        module = ModuleDef(
            name="main",
            globals=(VarDecl("state", Literal(0), annotation="variant[int64, str]"),),
            functions=(
                FunctionDef(
                    name="set_text",
                    params=(),
                    body=(
                        GlobalDecl(("state",)),
                        Assign("state", Literal("done")),
                        Return(Literal(None)),
                    ),
                    module="main",
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(modules=(module,)).analyze_module(
            "main",
            [
                ExprStmt(Call("main.set_text")),
                Return(Name("state")),
            ],
        )

        self.assertEqual(result.return_type, "str")

    def test_assignment_without_global_declaration_shadows_module_global(self):
        module = ModuleDef(
            name="main",
            globals=(VarDecl("value", Literal("global"), annotation="str"),),
            functions=(
                FunctionDef(
                    name="shadow",
                    params=(),
                    body=(
                        Assign("value", Literal(1)),
                        Return(Name("value")),
                    ),
                    module="main",
                ),
            ),
        )

        result = TypeFlowEngine(modules=(module,)).analyze_module(
            "main",
            [Return(Call("main.shadow"))],
        )

        self.assertEqual(result.return_type, "int64")

    def test_global_declaration_requires_existing_module_global(self):
        module = ModuleDef(
            name="main",
            functions=(
                FunctionDef(
                    name="bad",
                    params=(),
                    body=(GlobalDecl(("missing",)), Return(Literal(None))),
                    module="main",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "global 'missing' is not declared"):
            TypeFlowEngine(modules=(module,)).analyze_module(
                "main",
                [Return(Call("main.bad"))],
            )

    def test_cyclic_module_initialization_is_rejected(self):
        left = ModuleDef(name="left", imports=("right",), globals=(VarDecl("left_state", Literal(1)),))
        right = ModuleDef(name="right", imports=("left",), globals=(VarDecl("right_state", Literal(2)),))

        with self.assertRaisesRegex(TypeFlowError, "cyclic module initialization"):
            TypeFlowEngine(modules=(left, right)).analyze_module("left", [])

    def test_type_alias_annotation_is_normalized(self):
        result = TypeFlowEngine(type_aliases={"Text": "str"}).analyze_cfg(
            [
                VarDecl("x", Literal("hello"), annotation="Text"),
            ]
        )

        self.assertEqual(result.env.lookup("x").storage_type, "str")

    def test_type_alias_can_name_variant_storage(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(type_aliases={"Value": "variant[int64, str]"}).analyze_cfg(
            [
                VarDecl("x", annotation="Value"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("s"))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.env.lookup("x").storage_type, "variant[int64, str]")

    def test_cyclic_type_alias_is_rejected(self):
        with self.assertRaisesRegex(TypeFlowError, "cyclic type alias"):
            TypeFlowEngine(type_aliases={"A": "B", "B": "A"})

    def test_module_import_allows_qualified_type_annotation(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))
        result = TypeFlowEngine(
            modules=(lib, app),
            classes=(ClassDef(name="lib.Box"),),
        ).analyze_module(
            "app",
            [VarDecl("x", NewObject("lib.Box"), annotation="lib.Box")],
        )

        self.assertEqual(result.env.lookup("x").storage_type, "lib.Box")

    def test_module_import_controls_qualified_constructor_visibility(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))
        allowed = TypeFlowEngine(
            modules=(lib, app),
            classes=(ClassDef(name="lib.Box"),),
        ).analyze_module(
            "app",
            [Return(NewObject("lib.Box"))],
        )

        self.assertEqual(allowed.return_type, "lib.Box")

        with self.assertRaisesRegex(TypeFlowError, "cannot use type 'lib.Box' without import"):
            TypeFlowEngine(
                modules=(lib, ModuleDef(name="app")),
                classes=(ClassDef(name="lib.Box"),),
            ).analyze_module(
                "app",
                [Return(NewObject("lib.Box"))],
            )

    def test_module_import_alias_allows_qualified_constructor_and_annotation(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",), import_aliases={"L": "lib"})

        result = TypeFlowEngine(
            modules=(lib, app),
            classes=(ClassDef(name="lib.Box"),),
        ).analyze_module(
            "app",
            [VarDecl("box", NewObject("L.Box"), annotation="L.Box")],
        )

        self.assertEqual(result.env.lookup("box").storage_type, "lib.Box")

    def test_module_import_alias_allows_qualified_function_call(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="make",
                    params=(),
                    body=(Return(Literal("ready")),),
                    return_annotation="str",
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",), import_aliases={"L": "lib"})

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("L.make"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_import_alias_allows_qualified_type_alias(self):
        lib = ModuleDef(name="lib", type_aliases={"Value": "variant[int64, str]"})
        app = ModuleDef(name="app", imports=("lib",), import_aliases={"L": "lib"})
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("value", annotation="L.Value"),
                If(
                    Name("cond"),
                    [Assign("value", Literal(1))],
                    [Assign("value", Literal("s"))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.env.lookup("value").storage_type, "variant[int64, str]")

    def test_module_from_import_alias_allows_constructor_and_annotation(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",), import_symbols={"B": "lib.Box"})

        result = TypeFlowEngine(
            modules=(lib, app),
            classes=(ClassDef(name="lib.Box"),),
        ).analyze_module(
            "app",
            [VarDecl("box", NewObject("B"), annotation="B")],
        )

        self.assertEqual(result.env.lookup("box").storage_type, "lib.Box")

    def test_module_from_import_alias_allows_function_call(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="make",
                    params=(),
                    body=(Return(Literal("ready")),),
                    return_annotation="str",
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",), import_symbols={"make": "lib.make"})

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("make"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_from_import_alias_allows_type_alias(self):
        lib = ModuleDef(name="lib", type_aliases={"Value": "variant[int64, str]"})
        app = ModuleDef(name="app", imports=("lib",), import_symbols={"V": "lib.Value"})
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("value", annotation="V"),
                If(
                    Name("cond"),
                    [Assign("value", Literal(1))],
                    [Assign("value", Literal("s"))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.env.lookup("value").storage_type, "variant[int64, str]")

    def test_module_wildcard_import_allows_constructor_and_annotation(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",), import_wildcards=("lib",))

        result = TypeFlowEngine(
            modules=(lib, app),
            classes=(ClassDef(name="lib.Box"),),
        ).analyze_module(
            "app",
            [VarDecl("box", NewObject("Box"), annotation="Box")],
        )

        self.assertEqual(result.env.lookup("box").storage_type, "lib.Box")

    def test_module_wildcard_import_allows_function_call(self):
        lib = ModuleDef(
            name="lib",
            functions=(
                FunctionDef(
                    name="make",
                    params=(),
                    body=(Return(Literal("ready")),),
                    return_annotation="str",
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",), import_wildcards=("lib",))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("make"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_wildcard_import_allows_type_alias(self):
        lib = ModuleDef(name="lib", type_aliases={"Value": "variant[int64, str]"})
        app = ModuleDef(name="app", imports=("lib",), import_wildcards=("lib",))
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("value", annotation="Value"),
                If(
                    Name("cond"),
                    [Assign("value", Literal(1))],
                    [Assign("value", Literal("s"))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.env.lookup("value").storage_type, "variant[int64, str]")

    def test_module_wildcard_import_rejects_ambiguous_symbol(self):
        left = ModuleDef(name="left", type_aliases={"Value": "int64"})
        right = ModuleDef(name="right", type_aliases={"Value": "str"})
        app = ModuleDef(name="app", imports=("left", "right"), import_wildcards=("left", "right"))

        with self.assertRaisesRegex(TypeFlowError, "wildcard import name 'Value' is ambiguous"):
            TypeFlowEngine(modules=(left, right, app)).analyze_module(
                "app",
                [VarDecl("value", Literal(1), annotation="Value")],
            )

    def test_module_scoped_class_can_be_constructed_by_qualified_name(self):
        box = ClassDef(
            name="Box",
            module="lib",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(Literal("ready")),),
                    return_annotation="str",
                ),
            ),
        )
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(classes=(box,), modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("box", NewObject("lib.Box")),
                Return(MethodCall(Name("box"), "read")),
            ],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_import_graph_rejects_unimported_type_annotation(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app")

        with self.assertRaisesRegex(TypeFlowError, "cannot use type 'lib.Box' without import"):
            TypeFlowEngine(
                modules=(lib, app),
                classes=(ClassDef(name="lib.Box"),),
            ).analyze_module(
                "app",
                [VarDecl("x", NewObject("lib.Box"), annotation="lib.Box")],
            )

    def test_module_import_allows_qualified_type_alias_target(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))
        result = TypeFlowEngine(
            modules=(lib, app),
            classes=(ClassDef(name="lib.Box"),),
            type_aliases={"BoxAlias": "lib.Box"},
        ).analyze_module(
            "app",
            [VarDecl("x", NewObject("lib.Box"), annotation="BoxAlias")],
        )

        self.assertEqual(result.env.lookup("x").storage_type, "lib.Box")

    def test_module_function_body_resolves_local_type_alias(self):
        lib = ModuleDef(
            name="lib",
            type_aliases={"Text": "str"},
            functions=(
                FunctionDef(
                    name="make",
                    params=(),
                    body=(VarDecl("value", Literal("ready"), annotation="Text"), Return(Name("value"))),
                    return_annotation="Text",
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [Return(Call("lib.make"))],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_import_allows_qualified_module_type_alias(self):
        lib = ModuleDef(name="lib", type_aliases={"Value": "variant[int64, str]"})
        app = ModuleDef(name="app", imports=("lib",))
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        result = TypeFlowEngine(modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("value", annotation="lib.Value"),
                If(
                    Name("cond"),
                    [Assign("value", Literal(1))],
                    [Assign("value", Literal("s"))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.env.lookup("value").storage_type, "variant[int64, str]")

    def test_module_type_alias_requires_import_when_qualified(self):
        lib = ModuleDef(name="lib", type_aliases={"Text": "str"})

        with self.assertRaisesRegex(TypeFlowError, "cannot use type alias 'lib.Text' without import"):
            TypeFlowEngine(modules=(lib, ModuleDef(name="app"))).analyze_module(
                "app",
                [VarDecl("value", Literal("x"), annotation="lib.Text")],
            )

    def test_module_type_aliases_keep_same_short_names_separate(self):
        lib = ModuleDef(
            name="lib",
            type_aliases={"Value": "int64"},
            functions=(
                FunctionDef(
                    name="make",
                    params=(),
                    body=(VarDecl("value", Literal(1), annotation="Value"), Return(Name("value"))),
                    return_annotation="Value",
                ),
            ),
        )
        other = ModuleDef(
            name="other",
            type_aliases={"Value": "str"},
            functions=(
                FunctionDef(
                    name="make",
                    params=(),
                    body=(VarDecl("value", Literal("s"), annotation="Value"), Return(Name("value"))),
                    return_annotation="Value",
                ),
            ),
        )
        app = ModuleDef(name="app", imports=("lib", "other"))

        result = TypeFlowEngine(modules=(lib, other, app)).analyze_module(
            "app",
            [Return(TupleLiteral((Call("lib.make"), Call("other.make"))))],
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_cfg_for_loop_binds_iterated_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For(
                    "item",
                    ListLiteral((Literal(1), Literal("a"))),
                    [Assign("x", Name("item"))],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_for_loop_static_non_empty_prunes_zero_iteration_path(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For("item", ListLiteral((Literal("a"),)), [Assign("x", Name("item"))]),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_for_loop_static_empty_skips_body(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For("item", ListLiteral(()), [Assign("x", Literal("bad"))]),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_for_loop_unknown_length_keeps_zero_and_body_paths(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For("item", Name("items"), [Assign("x", Name("item"))]),
                Return(Name("x")),
            ],
            initial_env=TypeEnv().assign("items", AbstractValue.of_type("list[str]")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_for_loop_tuple_targets_destructure_tuple_elements(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For(
                    ("left", "right"),
                    ListLiteral((
                        TupleLiteral((Literal(1), Literal("a"))),
                        TupleLiteral((Literal(2), Literal("b"))),
                    )),
                    [Assign("x", TupleLiteral((Name("left"), Name("right"))))],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_cfg_for_loop_tuple_targets_reject_non_tuple_elements(self):
        with self.assertRaisesRegex(TypeFlowError, "tuple-target for expects tuple\\[2\\]"):
            TypeFlowEngine().analyze_cfg(
                [
                    For(
                        ("left", "right"),
                        ListLiteral((Literal(1),)),
                        [ExprStmt(Name("left"))],
                    )
                ]
            )

    def test_tuple_assignment_destructures_tuple_value(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                TupleAssign((Name("left"), Name("right")), TupleLiteral((Literal(1), Literal("s")))),
                Return(TupleLiteral((Name("left"), Name("right")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_tuple_assignment_checks_existing_declared_targets(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot assign str to int64"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("left", annotation="int64"),
                    VarDecl("right", annotation="str"),
                    TupleAssign((Name("left"), Name("right")), TupleLiteral((Literal("bad"), Literal("ok")))),
                ]
            )

    def test_tuple_assignment_supports_field_index_and_ref_targets(self):
        box = ClassDef(name="Box", fields=(FieldDef("value", "int64"),))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("xs", ListLiteral((Literal(0), Literal(1))), annotation="list[int64]"),
                VarDecl("slot", Literal(0)),
                VarDecl("p", RefOf(Name("slot"))),
                TupleAssign(
                    (
                        FieldAccess(Name("box"), "value"),
                        IndexAccess(Name("xs"), Literal(1)),
                        Deref(Name("p")),
                    ),
                    TupleLiteral((Literal(7), Literal(8), Literal(9))),
                ),
                Return(TupleLiteral((FieldAccess(Name("box"), "value"), IndexAccess(Name("xs"), Literal(1)), Name("slot")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")

    def test_tuple_assignment_rejects_non_tuple_rhs(self):
        with self.assertRaisesRegex(TypeFlowError, "tuple-target assignment expects tuple\\[2\\]"):
            TypeFlowEngine().analyze_cfg(
                [
                    TupleAssign((Name("left"), Name("right")), Literal(1)),
                ]
            )

    def test_tuple_literal_constant_index_returns_precise_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(IndexAccess(TupleLiteral((Literal(1), Literal("s"))), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_tuple_literal_dynamic_index_returns_union_of_element_types(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(IndexAccess(TupleLiteral((Literal(1), Literal("s"))), Name("i"))),
            ],
            initial_env=TypeEnv().assign("i", AbstractValue.of_type("int64")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_tuple_literal_constant_negative_index_returns_precise_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(IndexAccess(TupleLiteral((Literal(1), Literal("s"))), Literal(-1))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_tuple_literal_constant_index_rejects_out_of_range(self):
        with self.assertRaisesRegex(TypeFlowError, "tuple index 2 is out of range"):
            TypeFlowEngine().analyze_cfg(
                [
                    Return(IndexAccess(TupleLiteral((Literal(1), Literal("s"))), Literal(2))),
                ]
            )

    def test_list_literal_constant_index_returns_precise_value_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(IndexAccess(ListLiteral((Literal(1), Literal("s"))), Literal(1))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_list_constant_index_assignment_updates_alias_position_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old")))),
                VarDecl("ys", Name("xs")),
                IndexAssign(Name("xs"), Literal(0), Literal("new")),
                Return(IndexAccess(Name("ys"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_list_append_updates_precise_position_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old")))),
                ExprStmt(MethodCall(Name("xs"), "append", (Literal(2),))),
                Return(TupleLiteral((IndexAccess(Name("xs"), Literal(1)), IndexAccess(Name("xs"), Literal(2))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, int64]")

    def test_list_append_coerces_static_numeric_literal_to_declared_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral(()), annotation="list[int8]"),
                ExprStmt(MethodCall(Name("xs"), "append", (Literal(7),))),
                Return(IndexAccess(Name("xs"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int8")

    def test_list_concat_preserves_static_position_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", ListLiteral((Literal(1), Literal(2))), annotation="list[int64]"),
                VarDecl("right", ListLiteral((Literal(3), Literal(4))), annotation="list[int64]"),
                VarDecl("values", BinOp("+", Name("left"), Name("right")), annotation="list[int64]"),
                Return(
                    BinOp(
                        "+",
                        Call("len", (Name("values"),)),
                        IndexAccess(Name("values"), Literal(3)),
                    )
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 8)

    def test_list_pop_updates_precise_position_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old"), Literal(False)))),
                ExprStmt(MethodCall(Name("xs"), "pop", (Literal(0),))),
                Return(IndexAccess(Name("xs"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dynamic_list_pop_preserves_safe_position_variants_and_len(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old"), Literal(False)))),
                VarDecl("alias", Name("xs")),
                ExprStmt(MethodCall(Name("xs"), "pop", (Name("i"),))),
                If(
                    BinOp("==", Call("len", (Name("alias"),)), Literal(2)),
                    [Return(TupleLiteral((IndexAccess(Name("alias"), Literal(0)), IndexAccess(Name("alias"), Literal(1)))) )],
                    [Return(Literal("bad-len"))],
                ),
            ],
            initial_env=TypeEnv().assign("i", AbstractValue.of_type("int64")),
        )

        self.assertEqual(result.return_type, "tuple[variant[int64, str], variant[bool, str]]")

    def test_dynamic_list_extend_preserves_prefix_position_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old")))),
                VarDecl("alias", Name("xs")),
                ExprStmt(MethodCall(Name("xs"), "extend", (Name("ys"),))),
                IndexAssign(Name("alias"), Literal(1), Literal("new")),
                Return(TupleLiteral((IndexAccess(Name("xs"), Literal(0)), IndexAccess(Name("xs"), Literal(1))))),
            ],
            initial_env=TypeEnv().assign("ys", AbstractValue.of_type("list[int64]")),
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_dynamic_list_extend_does_not_create_static_len_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old")))),
                ExprStmt(MethodCall(Name("xs"), "extend", (Name("ys"),))),
                If(
                    BinOp("==", Call("len", (Name("xs"),)), Literal(2)),
                    [Return(Literal("maybe"))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=TypeEnv().assign("ys", AbstractValue.of_type("list[int64]")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_array_type_parses_size_as_type_identity(self):
        self.assertEqual(str(parse_type("array[int64, 3]")), "array[int64, 3]")
        self.assertNotEqual(parse_type("array[int64, 3]"), parse_type("array[int64, 4]"))

    def test_array_literal_supports_static_len_index_membership_and_iteration(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("out", Literal(0)),
                VarDecl("arr", ArrayLiteral("int64", (Literal(1), Literal(2), Literal(3)), 3)),
                For("item", Name("arr"), [Assign("out", Name("item"))]),
                If(
                    BinOp("in", Literal(2), Name("arr")),
                    [Return(TupleLiteral((Call("len", (Name("arr"),)), IndexAccess(Name("arr"), Literal(1)), Name("out"))))],
                    [Return(Literal("miss"))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")

    def test_array_literal_checks_initializer_length_and_size_assignability(self):
        with self.assertRaisesRegex(TypeFlowError, "array initializer length 2 does not match size 3"):
            TypeFlowEngine().analyze_cfg(
                [Return(ArrayLiteral("int64", (Literal(1), Literal(2)), 3))]
            )

        with self.assertRaisesRegex(TypeFlowError, "cannot assign array\\[int64, 3\\] to array\\[int64, 4\\]"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("arr", ArrayLiteral("int64", (Literal(1), Literal(2), Literal(3)), 3), annotation="array[int64, 4]"),
                ]
            )

    def test_default_initialized_array_has_static_len(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("arr", ArrayLiteral("float64", (), 4, default_initialized=True)),
                If(
                    BinOp("==", Call("len", (Name("arr"),)), Literal(4)),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_len_of_tuple_literal_prunes_constant_branch(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("==", Call("len", (TupleLiteral((Literal(1), Literal("s"))),)), Literal(2)),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_len_of_mutated_list_prunes_constant_branch(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                ExprStmt(MethodCall(Name("xs"), "append", (Literal(3),))),
                ExprStmt(MethodCall(Name("xs"), "pop", (Literal(0),))),
                If(
                    BinOp("==", Call("len", (Name("xs"),)), Literal(2)),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_literal_index_returns_value_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(IndexAccess(DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2)))), Literal("a"))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_dict_literal_constant_key_index_returns_precise_value_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal("s"))))),
                Return(IndexAccess(Name("d"), Literal("b"))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_literal_duplicate_constant_key_uses_last_value(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(IndexAccess(DictLiteral(((Literal("a"), Literal(1)), (Literal("a"), Literal("s")))), Literal("a"))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_literal_integer_key_returns_precise_value_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal(1), Literal("one")), (Literal(2), Literal(False))))),
                Return(TupleLiteral((IndexAccess(Name("d"), Literal(1)), MethodCall(Name("d"), "get", (Literal(3), Literal("missing")))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, str]")

    def test_dict_constant_index_assignment_updates_alias_key_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("old"), Literal("x"))))),
                VarDecl("alias", Name("d")),
                IndexAssign(Name("d"), Literal("b"), Literal("s")),
                Return(MethodCall(Name("alias"), "get", (Literal("b"), Literal(False)))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_update_builtin_updates_precise_key_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("old"), Literal("x"))))),
                ExprStmt(MethodCall(Name("d"), "update", (DictLiteral(((Literal("a"), Literal("s")), (Literal("b"), Literal("t")))),))),
                Return(TupleLiteral((MethodCall(Name("d"), "get", (Literal("a"), Literal(False))), MethodCall(Name("d"), "get", (Literal("b"), Literal(False)))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, str]")

    def test_dict_remove_builtin_updates_precise_key_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("old"), Literal("x"))))),
                ExprStmt(MethodCall(Name("d"), "remove", (Literal("old"),))),
                Return(MethodCall(Name("d"), "get", (Literal("old"), Literal(False)))),
            ]
        )

        self.assertEqual(result.return_type, "bool")

    def test_dict_integer_key_update_remove_and_items_membership_are_static(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal(1), Literal("old")), (Literal(2), Literal("two"))))),
                ExprStmt(MethodCall(Name("d"), "update", (DictLiteral(((Literal(1), Literal("new")), (Literal(3), Literal("three")))),))),
                ExprStmt(MethodCall(Name("d"), "remove", (Literal(2),))),
                If(
                    BinOp("in", TupleLiteral((Literal(1), Literal("new"))), MethodCall(Name("d"), "items")),
                    [Return(TupleLiteral((MethodCall(Name("d"), "get", (Literal(1), Literal("missing"))), MethodCall(Name("d"), "get", (Literal(2), Literal("missing"))))))],
                    [Return(Literal(False))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, str]")

    def test_sequence_protocol_len_uses_class_len_method(self):
        sized = ClassDef(
            name="Sized",
            methods=(
                FunctionDef(
                    name="__len__",
                    params=(FunctionParam("self", "Sized"),),
                    body=(Return(Literal(3)),),
                    return_annotation="int64",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(sized,)).analyze_cfg(
            [Return(Call("len", (NewObject("Sized"),)))]
        )

        self.assertEqual(result.return_type, "int64")

    def test_sequence_protocol_len_requires_int64_return(self):
        bad = ClassDef(
            name="BadSized",
            methods=(
                FunctionDef(
                    name="__len__",
                    params=(FunctionParam("self", "BadSized"),),
                    body=(Return(Literal("bad")),),
                    return_annotation="str",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "sequence __len__ must return int64"):
            TypeFlowEngine(classes=(bad,)).analyze_cfg(
                [Return(Call("len", (NewObject("BadSized"),)))]
            )

    def test_sequence_protocol_index_access_uses_getitem_method(self):
        seq = ClassDef(
            name="Seq",
            methods=(
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "Seq"), FunctionParam("index", "int64")),
                    body=(Return(Literal("item")),),
                    return_annotation="str",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(seq,)).analyze_cfg(
            [Return(IndexAccess(NewObject("Seq"), Literal(0)))]
        )

        self.assertEqual(result.return_type, "str")

    def test_sequence_protocol_for_loop_uses_getitem_element_type(self):
        seq = ClassDef(
            name="Seq",
            methods=(
                FunctionDef(
                    name="__len__",
                    params=(FunctionParam("self", "Seq"),),
                    body=(Return(Literal(2)),),
                    return_annotation="int64",
                ),
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "Seq"), FunctionParam("index", "int64")),
                    body=(Return(Literal("item")),),
                    return_annotation="str",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(seq,)).analyze_cfg(
            [
                VarDecl("out", Literal("")),
                For("item", NewObject("Seq"), [Assign("out", Name("item"))]),
                Return(Name("out")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_sequence_protocol_enumerate_iter_and_membership_use_getitem_element_type(self):
        seq = ClassDef(
            name="Seq",
            methods=(
                FunctionDef(
                    name="__len__",
                    params=(FunctionParam("self", "Seq"),),
                    body=(Return(Literal(2)),),
                    return_annotation="int64",
                ),
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "Seq"), FunctionParam("index", "int64")),
                    body=(Return(Literal("item")),),
                    return_annotation="str",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(seq,)).analyze_cfg(
            [
                VarDecl("pair", TupleLiteral((Literal(0), Literal("")))),
                For(
                    ("index", "item"),
                    Call("enumerate", (NewObject("Seq"),)),
                    [Assign("pair", TupleLiteral((Name("index"), Name("item"))))],
                ),
                VarDecl("it", Call("iter", (NewObject("Seq"),))),
                VarDecl("has_item", BinOp("in", Literal("item"), NewObject("Seq"))),
                Return(TupleLiteral((Name("pair"), Name("it"), Name("has_item")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[tuple[int64, str], iter[str], bool]")

    def test_iterator_protocol_for_enumerate_iter_and_membership_use_next_type(self):
        source = ClassDef(
            name="Source",
            methods=(
                FunctionDef(
                    name="__iter__",
                    params=(FunctionParam("self", "Source"),),
                    body=(Return(NewObject("SourceIter")),),
                    return_annotation="SourceIter",
                ),
            ),
        )
        iterator = ClassDef(
            name="SourceIter",
            methods=(
                FunctionDef(
                    name="__next__",
                    params=(FunctionParam("self", "SourceIter"),),
                    body=(Return(Literal("item")),),
                    return_annotation="str",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(source, iterator)).analyze_cfg(
            [
                VarDecl("out", Literal("")),
                For("item", NewObject("Source"), [Assign("out", Name("item"))]),
                VarDecl("pair", TupleLiteral((Literal(0), Literal("")))),
                For(
                    ("index", "item"),
                    Call("enumerate", (NewObject("Source"),)),
                    [Assign("pair", TupleLiteral((Name("index"), Name("item"))))],
                ),
                VarDecl("it", Call("iter", (NewObject("Source"),))),
                VarDecl("has_item", BinOp("in", Literal("item"), NewObject("Source"))),
                Return(TupleLiteral((Name("out"), Name("pair"), Name("it"), Name("has_item")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, tuple[int64, str], SourceIter, bool]")

    def test_for_loop_over_tuple_uses_union_of_element_types(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For(
                    "item",
                    TupleLiteral((Literal(1), Literal("a"))),
                    [Assign("x", Name("item"))],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_for_loop_over_set_uses_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For(
                    "item",
                    SetLiteral((Literal(1), Literal("a"))),
                    [Assign("x", Name("item"))],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_for_loop_over_range_binds_int64(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For(
                    "item",
                    Call("range", (Literal(0), Literal(10), Literal(2))),
                    [Assign("x", Name("item"))],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_for_loop_over_singleton_static_iterable_preserves_item_constant(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                For(
                    "item",
                    ListLiteral((Literal(2),)),
                    [
                        If(
                            BinOp("==", Name("item"), Literal(2)),
                            [Return(Literal("known"))],
                            [Return(Literal(0))],
                        )
                    ],
                ),
                Return(Literal("empty")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_for_loop_over_static_enumerate_preserves_tuple_target_constants(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("it", Call("enumerate", (ListLiteral((Literal("a"),)),))),
                For(
                    ("index", "item"),
                    Name("it"),
                    [
                        If(
                            BinOp("==", Name("index"), Literal(0)),
                            [Return(Name("item"))],
                            [Return(Literal(0))],
                        )
                    ],
                ),
                Return(Literal("empty")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_for_loop_over_static_empty_list_prunes_body(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                For("item", ListLiteral(()), [Assign("x", Literal("body"))]),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_for_loop_over_static_empty_range_prunes_body_return(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                For("item", Call("range", (Literal(0),)), [Return(Literal("body"))]),
                Return(Literal(1)),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_range_static_length_prunes_control_flow(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("==", Call("len", (Call("range", (Literal(0), Literal(10), Literal(2))),)), Literal(5)),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_range_static_membership_prunes_control_flow(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("in", Literal(6), Call("range", (Literal(0), Literal(10), Literal(2)))),
                    [Return(Literal("hit"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_range_dynamic_or_zero_step_keeps_static_facts_unknown(self):
        dynamic_env = TypeEnv().assign("n", AbstractValue.of_type("int64"))
        dynamic = TypeFlowEngine().analyze_cfg(
            [Return(Call("len", (Call("range", (Name("n"),)),)))],
            initial_env=dynamic_env,
        )
        zero_step = TypeFlowEngine().analyze_cfg(
            [Return(Call("len", (Call("range", (Literal(0), Literal(10), Literal(0))),)))]
        )

        self.assertEqual(dynamic.return_type, "int64")
        self.assertIs(dynamic.return_value.const_value, UNKNOWN_CONST)
        self.assertEqual(zero_step.return_type, "int64")
        self.assertIs(zero_step.return_value.const_value, UNKNOWN_CONST)

    def test_for_loop_over_enumerate_binds_index_and_item(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                For(
                    ("index", "item"),
                    Call("enumerate", (ListLiteral((Literal(1), Literal(2))),)),
                    [Assign("x", TupleLiteral((Name("index"), Name("item"))))],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64]")

    def test_iter_over_static_list_preserves_length_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("==", Call("len", (Call("iter", (ListLiteral((Literal(1), Literal(2))),)),)), Literal(2)),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_iter_over_static_list_preserves_membership_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("in", Literal(2), Call("iter", (ListLiteral((Literal(1), Literal(2), Literal(3))),))),
                    [Return(Literal("hit"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_iter_static_entries_are_capped_but_length_is_preserved(self):
        engine = TypeFlowEngine(policy=TypeFlowPolicy(max_union_combinations=2))
        length = engine.analyze_cfg(
            [
                VarDecl("it", Call("iter", (Call("range", (Literal(0), Literal(5))),))),
                Return(Call("len", (Name("it"),))),
            ]
        )
        membership = engine.analyze_cfg(
            [
                VarDecl("it", Call("iter", (Call("range", (Literal(0), Literal(5))),))),
                If(BinOp("in", Literal(3), Name("it")), [Return(Literal("hit"))], [Return(Literal(0))]),
            ]
        )

        self.assertEqual(length.return_type, "int64")
        self.assertEqual(length.return_value.const_value, 5)
        self.assertEqual(membership.return_type, "variant[int64, str]")

    def test_enumerate_over_static_list_preserves_membership_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp(
                        "in",
                        TupleLiteral((Literal(1), Literal("b"))),
                        Call("enumerate", (ListLiteral((Literal("a"), Literal("b"))),)),
                    ),
                    [Return(Literal("hit"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_enumerate_over_static_range_preserves_length_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    BinOp("==", Call("len", (Call("enumerate", (Call("range", (Literal(0), Literal(6), Literal(2))),)),)), Literal(3)),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_iter_over_dynamic_range_keeps_length_unknown(self):
        env = TypeEnv().assign("n", AbstractValue.of_type("int64"))
        result = TypeFlowEngine().analyze_cfg(
            [Return(Call("len", (Call("iter", (Call("range", (Name("n"),)),)),)))],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")
        self.assertIs(result.return_value.const_value, UNKNOWN_CONST)

    def test_enumerate_rejects_non_iterable(self):
        with self.assertRaisesRegex(TypeFlowError, "for-loop iterable has non-iterable"):
            TypeFlowEngine().analyze_cfg(
                [Return(Call("enumerate", (Literal(1),)))]
            )

    def test_range_rejects_non_int_argument(self):
        with self.assertRaisesRegex(TypeFlowError, "range\\(\\.\\.\\.\\) expects int64"):
            TypeFlowEngine().analyze_cfg(
                [Return(Call("range", (Literal("bad"),)))]
            )

    def test_len_accepts_core_containers(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Call("len", (ListLiteral((Literal(1),)),))),
                VarDecl("y", Call("len", (TupleLiteral((Literal(1), Literal("a"))),))),
                VarDecl("z", Call("len", (DictLiteral(((Literal("a"), Literal(1)),)),))),
                VarDecl("w", Call("len", (MethodCall(DictLiteral(((Literal("a"), Literal(1)),)), "values"),))),
                Return(Call("len", (SetLiteral((Literal(1),)),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_list_slice_access_returns_list_of_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    IndexAccess(
                        ListLiteral((Literal(1), Literal(2))),
                        SliceExpr(Literal(0), Literal(1)),
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "list[int64]")

    def test_str_slice_access_returns_str(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(IndexAccess(Literal("hello"), SliceExpr(Literal(1), Literal(3)))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_str_predicate_and_search_methods_produce_static_results(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                If(
                    MethodCall(Literal("hello.py"), "endswith", (Literal(".py"),)),
                    [
                        If(
                            BinOp("==", MethodCall(Literal("hello.py"), "find", (Literal("lo"),)), Literal(3)),
                            [
                                If(
                                    BinOp("==", MethodCall(Literal("banana"), "count", (Literal("na"),)), Literal(2)),
                                    [Return(Literal("known"))],
                                    [Return(Literal(0))],
                                )
                            ],
                            [Return(Literal(False))],
                        )
                    ],
                    [Return(Literal(1))],
                )
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_str_transform_methods_preserve_static_constants(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    TupleLiteral(
                        (
                            MethodCall(Literal(" Hi "), "strip"),
                            MethodCall(Literal("abc"), "upper"),
                            MethodCall(Literal("A-B"), "replace", (Literal("-"), Literal("_"))),
                        )
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, str, str]")
        self.assertEqual(result.return_value.const_value, ("Hi", "ABC", "A_B"))

    def test_primitive_dunder_str_returns_string(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(TupleLiteral((MethodCall(Literal("Hello"), "__str__"), MethodCall(Literal(42), "__str__")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, str]")
        self.assertEqual(result.return_value.const_value, ("Hello", "42"))

    def test_str_split_returns_static_list_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("parts", MethodCall(Literal("a,b,c"), "split", (Literal(","),))),
                If(
                    BinOp("==", Call("len", (Name("parts"),)), Literal(3)),
                    [Return(IndexAccess(Name("parts"), Literal(1)))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_str_join_checks_iterable_and_preserves_static_result(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("parts", MethodCall(Literal("a,b,c"), "split", (Literal(","),))),
                If(
                    BinOp("==", MethodCall(Literal("|"), "join", (Name("parts"),)), Literal("a|b|c")),
                    [Return(MethodCall(Literal("-"), "join", (TupleLiteral((Literal("x"), Literal("y"))),)))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")
        self.assertEqual(result.return_value.const_value, "x-y")

    def test_str_join_rejects_non_string_iterable_elements(self):
        with self.assertRaisesRegex(TypeFlowError, "str.join cannot accept element type int64"):
            TypeFlowEngine().analyze_cfg(
                [
                    Return(MethodCall(Literal(","), "join", (ListLiteral((Literal(1), Literal(2))),))),
                ]
            )

    def test_str_byte_and_codepoint_methods_produce_static_results(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    TupleLiteral(
                        (
                            MethodCall(Literal("éx"), "byte_at", (Literal(0),)),
                            MethodCall(Literal("éx"), "byte_at", (Literal(1),)),
                            MethodCall(Literal("éx"), "byte_slice", (Literal(0), Literal(2))),
                            MethodCall(Literal("éx"), "codepoint_at", (Literal(0),)),
                            MethodCall(Literal("éx"), "codepoint_len"),
                            MethodCall(Literal("a\r\nb"), "grapheme_len"),
                        )
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "tuple[uint8, uint8, str, int64, int64, int64]")
        self.assertEqual(result.return_value.const_value, (195, 169, "é", 233, 2, 3))

    def test_str_byte_and_codepoint_methods_keep_runtime_traps_unknown(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    TupleLiteral(
                        (
                            MethodCall(Literal("é"), "byte_at", (Literal(99),)),
                            MethodCall(Literal("é"), "byte_slice", (Literal(0), Literal(1))),
                            MethodCall(Literal("é"), "codepoint_at", (Literal(1),)),
                            MethodCall(Literal("é"), "grapheme_len"),
                        )
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "tuple[uint8, str, int64, int64]")
        self.assertIs(result.return_value.const_value, UNKNOWN_CONST)

    def test_str_unicode_methods_check_argument_shapes(self):
        with self.assertRaisesRegex(TypeFlowError, "str.byte_at expects int64 index, got str"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal("abc"), "byte_at", (Literal("0"),)))])

        with self.assertRaisesRegex(TypeFlowError, "str.byte_slice expects 2 arguments"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal("abc"), "byte_slice", (Literal(0),)))])

        with self.assertRaisesRegex(TypeFlowError, "str.grapheme_len expects 0 arguments"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal("abc"), "grapheme_len", (Literal(0),)))])

    def test_hasattr_reports_str_unicode_method_surface(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    TupleLiteral(
                        (
                            HasAttr(Literal("abc"), "byte_at"),
                            HasAttr(Literal("abc"), "byte_slice"),
                            HasAttr(Literal("abc"), "codepoint_at"),
                            HasAttr(Literal("abc"), "grapheme_len"),
                            HasAttr(Literal("abc"), "join"),
                            HasAttr(Literal("abc"), "missing"),
                        )
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "tuple[bool, bool, bool, bool, bool, bool]")
        self.assertEqual(result.return_value.const_value, (True, True, True, True, True, False))

    def test_hasattr_reports_supported_container_builtin_method_surface(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),)), annotation="list[int64]"),
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),)), annotation="dict[str, int64]"),
                VarDecl("s", SetLiteral((Literal(1),)), annotation="set[int64]"),
                Return(
                    TupleLiteral(
                        (
                            HasAttr(Name("xs"), "copy"),
                            HasAttr(Name("d"), "pop"),
                            HasAttr(Name("d"), "setdefault"),
                            HasAttr(Name("d"), "copy"),
                            HasAttr(Name("s"), "update"),
                            HasAttr(Name("s"), "union"),
                            HasAttr(Name("s"), "intersection"),
                            HasAttr(Name("s"), "difference"),
                            HasAttr(Name("s"), "issubset"),
                            HasAttr(Name("s"), "isdisjoint"),
                            HasAttr(Name("s"), "copy"),
                            HasAttr(Name("s"), "missing"),
                        )
                    )
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[bool, bool, bool, bool, bool, bool, bool, bool, bool, bool, bool, bool]")
        self.assertEqual(result.return_value.const_value, (True, True, True, True, True, True, True, True, True, True, True, False))

    def test_str_methods_check_argument_types(self):
        with self.assertRaisesRegex(TypeFlowError, "str.startswith cannot accept int64"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal("abc"), "startswith", (Literal(1),)))])

        with self.assertRaisesRegex(TypeFlowError, "str.replace expects 2 arguments"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal("abc"), "replace", (Literal("a"),)))])

        with self.assertRaisesRegex(TypeFlowError, "str.join expects 1 argument"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal(","), "join"))])

    def test_tuple_constant_slice_access_returns_precise_tuple_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    IndexAccess(
                        TupleLiteral((Literal(1), Literal("s"), BoolLiteral(True))),
                        SliceExpr(Literal(1), None),
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, bool]")

    def test_saved_slice_value_indexes_list_with_static_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("sl", SliceExpr(Literal(1), Literal(3))),
                VarDecl("items", IndexAccess(ListLiteral((Literal(1), Literal(2), Literal(3), Literal(4))), Name("sl"))),
                Return(TupleLiteral((Call("len", (Name("items"),)), IndexAccess(Name("items"), Literal(0))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64]")
        self.assertEqual(result.return_value.const_value, (2, 2))

    def test_saved_slice_value_indexes_tuple_precisely(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("sl", SliceExpr(Literal(1), Literal(3))),
                Return(IndexAccess(TupleLiteral((Literal(1), Literal("two"), BoolLiteral(True))), Name("sl"))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, bool]")
        self.assertEqual(result.return_value.const_value, ("two", True))

    def test_saved_slice_value_is_rejected_for_non_sliceable_receiver(self):
        with self.assertRaisesRegex(TypeFlowError, "index access is not valid"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("sl", SliceExpr(Literal(0), Literal(1))),
                    Return(IndexAccess(DictLiteral(((Literal("a"), Literal(1)),)), Name("sl"))),
                ]
            )

    def test_slice_call_indexes_list_with_static_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("items", IndexAccess(ListLiteral((Literal(1), Literal(2), Literal(3), Literal(4))), Call("slice", (Literal(1), Literal(3))))),
                Return(TupleLiteral((Call("len", (Name("items"),)), IndexAccess(Name("items"), Literal(1))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64]")
        self.assertEqual(result.return_value.const_value, (2, 3))

    def test_slice_call_accepts_none_bounds_and_step(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    IndexAccess(
                        TupleLiteral((Literal(1), Literal("two"), BoolLiteral(True))),
                        Call("slice", (Literal(None), Literal(None), Literal(2))),
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, bool]")
        self.assertEqual(result.return_value.const_value, (1, True))

    def test_slice_call_checks_arity_and_argument_types(self):
        with self.assertRaisesRegex(TypeFlowError, r"slice\(\.\.\.\) expects 1 to 3 arguments"):
            TypeFlowEngine().analyze_cfg([Return(Call("slice"))])

        with self.assertRaisesRegex(TypeFlowError, r"slice\(\.\.\.\) argument 1 expects int64 or NoneType, got str"):
            TypeFlowEngine().analyze_cfg([Return(Call("slice", (Literal("bad"),)))])

    def test_slice_bounds_require_int64(self):
        with self.assertRaisesRegex(TypeFlowError, "slice start expects int64"):
            TypeFlowEngine().analyze_cfg(
                [
                    Return(IndexAccess(ListLiteral((Literal(1),)), SliceExpr(Literal("bad"), None))),
                ]
            )

    def test_ref_creation_and_deref_reads_target_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("r", RefOf(Name("x"))),
                Return(Deref(Name("r"))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_ref_to_index_lvalue_deref_reads_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("item")))),
                VarDecl("p", RefOf(IndexAccess(Name("xs"), Literal(1)))),
                Return(Deref(Name("p"))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cref_to_index_lvalue_read_through_allows_arithmetic(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                VarDecl("p", RefOf(IndexAccess(Name("xs"), Literal(0)), kind="cref")),
                Return(BinOp("+", Name("p"), Literal(1))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_ref_to_field_lvalue_deref_reads_field_type(self):
        box = ClassDef(name="Box", fields=(FieldDef("value", "int64"),))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("p", RefOf(FieldAccess(Name("box"), "value"))),
                Return(Deref(Name("p"))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_ref_to_index_lvalue_borrows_owner_binding(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot move binding 'xs' while borrowed by p"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    VarDecl("p", RefOf(IndexAccess(Name("xs"), Literal(0)))),
                    VarDecl("owned", Move(Name("xs"))),
                ]
            )

    def test_ref_to_dynamic_heterogeneous_tuple_index_is_rejected(self):
        env = TypeEnv().assign("i", AbstractValue.of_type("int64"))

        with self.assertRaisesRegex(TypeFlowError, "indexed reference target is not addressable"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("items", TupleLiteral((Literal(1), Literal("s")))),
                    Return(RefOf(IndexAccess(Name("items"), Name("i")))),
                ],
                initial_env=env,
            )

    def test_ref_assignment_to_index_lvalue_updates_element_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("item")))),
                VarDecl("p", RefOf(IndexAccess(Name("xs"), Literal(0)))),
                RefAssign(Name("p"), Literal(3)),
                Return(IndexAccess(Name("xs"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 3)

    def test_ref_assignment_to_index_lvalue_checks_element_type(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot assign str through ref\\[int64\\]"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    VarDecl("p", RefOf(IndexAccess(Name("xs"), Literal(0)))),
                    RefAssign(Name("p"), Literal("bad")),
                ]
            )

    def test_ref_assignment_to_dynamic_index_lvalue_clears_position_fact(self):
        env = TypeEnv().assign("i", AbstractValue.of_type("int64"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                VarDecl("p", RefOf(IndexAccess(Name("xs"), Name("i")))),
                RefAssign(Name("p"), Literal(3)),
                Return(IndexAccess(Name("xs"), Literal(0))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")
        self.assertIs(result.return_value.const_value, UNKNOWN_CONST)

    def test_ref_assignment_to_field_lvalue_updates_field_fact(self):
        box = ClassDef(name="Box", fields=(FieldDef("value", "int64"),))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("p", RefOf(FieldAccess(Name("box"), "value"))),
                RefAssign(Name("p"), Literal(4)),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 4)

    def test_ref_assignment_to_dict_index_lvalue_updates_key_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                VarDecl("p", RefOf(IndexAccess(Name("d"), Literal("a")))),
                RefAssign(Name("p"), Literal(3)),
                Return(MethodCall(Name("d"), "get", (Literal("a"), Literal(False)))),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 3)

    def test_ref_assignment_to_dict_index_lvalue_checks_value_type(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot assign str through ref\\[int64\\]"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                    VarDecl("p", RefOf(IndexAccess(Name("d"), Literal("a")))),
                    RefAssign(Name("p"), Literal("bad")),
                ]
            )

    def test_ref_assignment_to_dynamic_dict_key_clears_key_fact(self):
        env = TypeEnv().assign("key", AbstractValue.of_type("str"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                VarDecl("p", RefOf(IndexAccess(Name("d"), Name("key")))),
                RefAssign(Name("p"), Literal(3)),
                Return(MethodCall(Name("d"), "get", (Literal("a"), Literal(False)))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[bool, int64]")

    def test_ref_assignment_to_array_index_lvalue_updates_element_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("arr", ArrayLiteral("int64", (Literal(1), Literal(2), Literal(3)), 3)),
                VarDecl("p", RefOf(IndexAccess(Name("arr"), Literal(1)))),
                RefAssign(Name("p"), Literal(4)),
                Return(IndexAccess(Name("arr"), Literal(1))),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 4)

    def test_ref_to_tuple_static_index_lvalue_deref_reads_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("items", TupleLiteral((Literal(1), Literal("s")))),
                VarDecl("p", RefOf(IndexAccess(Name("items"), Literal(1)))),
                Return(Deref(Name("p"))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cref_to_homogeneous_tuple_dynamic_index_lvalue_reads_element_type(self):
        env = TypeEnv().assign("i", AbstractValue.of_type("int64"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("items", TupleLiteral((Literal(1), Literal(2)))),
                VarDecl("p", RefOf(IndexAccess(Name("items"), Name("i")), kind="cref")),
                Return(BinOp("+", Name("p"), Literal(1))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_ref_assignment_to_tuple_index_lvalue_updates_static_element(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("items", TupleLiteral((Literal(1), Literal(2)))),
                VarDecl("p", RefOf(IndexAccess(Name("items"), Literal(0)))),
                RefAssign(Name("p"), Literal(3)),
                Return(IndexAccess(Name("items"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 3)

    def test_uref_type_is_bare_erased_reference(self):
        self.assertEqual(str(parse_type("uref")), "uref")

    def test_uref_erases_ref_and_cannot_deref_directly(self):
        box = ClassDef(name="Box")
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("raw", RefOf(Name("box"), kind="uref")),
            ]
        )
        raw = result.env.lookup("raw")

        self.assertIsNotNone(raw)
        self.assertEqual(raw.storage_type, "uref")
        self.assertEqual(raw.value.type_set.member_names(), frozenset({"uref"}))

        with self.assertRaisesRegex(TypeFlowError, "deref is not valid.*uref"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("raw", RefOf(Name("box"), kind="uref")),
                    Return(Deref(Name("raw"))),
                ]
            )

    def test_unsafe_cast_recovers_static_ref_from_uref_boundary(self):
        box = ClassDef(name="Box")
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("raw", UnsafeCast("uref", RefOf(Name("box")))),
                VarDecl("typed", UnsafeCast("ref[Box]", Name("raw"))),
                Return(Deref(Name("typed"))),
            ]
        )

        self.assertEqual(result.return_type, "Box")

    def test_uref_cannot_implicitly_restore_ref_type(self):
        box = ClassDef(name="Box")
        with self.assertRaisesRegex(TypeFlowError, "cannot assign uref to ref\\[Box\\]"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("raw", RefOf(Name("box"), kind="uref")),
                    VarDecl("typed", Name("raw"), annotation="ref[Box]"),
                ]
            )

    def test_new_object_can_initialize_ref_storage_and_read_fields(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "int64"),),
            methods=(
                FunctionDef(
                    "__init__",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "int64")),
                    body=(FieldAssign(Name("self"), "value", Name("value")),),
                ),
            ),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box", (Literal(7),)), annotation="ref[Box]"),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_array_value_can_initialize_ref_storage_and_deref_static_entries(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl(
                    "values",
                    ArrayLiteral("int64", (Literal(1), Literal(2), Literal(3)), 3),
                    annotation="ref[array[int64, 3]]",
                ),
                Return(IndexAccess(Deref(Name("values")), Literal(1))),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 2)

    def test_ref_pointer_arithmetic_returns_ref_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", Literal(1)),
                VarDecl("p", RefOf(Name("value"))),
                Return(BinOp("+", Name("p"), Literal(1))),
            ]
        )

        self.assertEqual(result.return_type, "ref[int64]")

    def test_ref_parameter_mutation_writes_back_to_named_ref_target(self):
        increment = FunctionDef(
            "increment",
            params=(FunctionParam("x", "ref[int64]"),),
            body=(RefAssign(Name("x"), BinOp("+", Deref(Name("x")), Literal(1))),),
        )
        result = TypeFlowEngine(functions=(increment,)).analyze_cfg(
            [
                VarDecl("value", Literal(41)),
                VarDecl("r", RefOf(Name("value"))),
                ExprStmt(Call("increment", (Name("r"),))),
                Return(Name("value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertIs(result.return_value.const_value, UNKNOWN_CONST)

    def test_ref_parameter_mutation_writes_back_to_direct_ref_argument(self):
        increment = FunctionDef(
            "increment",
            params=(FunctionParam("x", "ref[int64]"),),
            body=(RefAssign(Name("x"), BinOp("+", Deref(Name("x")), Literal(1))),),
        )
        result = TypeFlowEngine(functions=(increment,)).analyze_cfg(
            [
                VarDecl("value", Literal(41)),
                ExprStmt(Call("increment", (RefOf(Name("value")),))),
                Return(Name("value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertIs(result.return_value.const_value, UNKNOWN_CONST)

    def test_ref_pointer_arithmetic_then_index_reads_inner_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", Literal(1)),
                VarDecl("p", RefOf(Name("value"))),
                VarDecl("next", BinOp("+", Name("p"), Literal(1))),
                Return(IndexAccess(Name("next"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_ref_pointer_difference_returns_int64(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left_value", Literal(1)),
                VarDecl("right_value", Literal(2)),
                VarDecl("left", RefOf(Name("left_value"))),
                VarDecl("right", RefOf(Name("right_value"))),
                Return(BinOp("-", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_alloc_type_object_returns_ref_and_dealloc_returns_none(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("values", Call("alloc", (TypeLiteral("int64"), Literal(3))), annotation="ref[int64]"),
                ExprStmt(Call("dealloc", (Name("values"),))),
                Return(IndexAccess(Name("values"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cref_read_through_allows_arithmetic(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", Literal(1)),
                VarDecl("p", RefOf(Name("value"), kind="cref")),
                Return(BinOp("+", Name("p"), Literal(1))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cref_read_through_preserves_invalid_inner_operation(self):
        with self.assertRaisesRegex(TypeFlowError, "operator '\\+' is not valid"):
            TypeFlowEngine(classes=(ClassDef("Box"),)).analyze_cfg(
                [
                    VarDecl("value", NewObject("Box")),
                    VarDecl("p", RefOf(Name("value"), kind="cref")),
                    Return(BinOp("+", Name("p"), Literal(1))),
                ]
            )

    def test_cref_read_through_allows_unary_operator(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", Literal(1)),
                VarDecl("p", RefOf(Name("value"), kind="cref")),
                Return(UnaryOp("-", Name("p"))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_ref_assignment_writes_back_to_target(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1), annotation="variant[int64, str]"),
                VarDecl("r", RefOf(Name("x"))),
                RefAssign(Name("r"), Literal("changed")),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cref_assignment_is_rejected(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot assign through cref"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("x", Literal(1), annotation="variant[int64, str]"),
                    VarDecl("r", RefOf(Name("x"), kind="cref")),
                    RefAssign(Name("r"), Literal("changed")),
                ]
            )

    def test_cref_container_read_operations_deref_target_container(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                VarDecl("r", RefOf(Name("xs"), kind="cref")),
                VarDecl("out", Literal(0)),
                For("item", Name("r"), [Assign("out", Name("item"))]),
                If(
                    BinOp("in", Literal(1), Name("r")),
                    [Return(TupleLiteral((Call("len", (Name("r"),)), MethodCall(Name("r"), "contains", (Literal(2),)), Name("out"))))],
                    [Return(Literal("miss"))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, bool, int64]")

    def test_ref_readonly_builtin_methods_deref_target_values(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                VarDecl("rxs", RefOf(Name("xs"), kind="ref")),
                VarDecl("text", Literal("a,b")),
                VarDecl("rtext", RefOf(Name("text"), kind="ref")),
                VarDecl("s", SetLiteral((Literal(1), Literal(2)))),
                VarDecl("rs", RefOf(Name("s"), kind="ref")),
                VarDecl("copied", MethodCall(Name("rxs"), "copy")),
                VarDecl("parts", MethodCall(Name("rtext"), "split", (Literal(","),))),
                Return(
                    TupleLiteral(
                        (
                            Call("len", (Name("copied"),)),
                            MethodCall(Name("rxs"), "count", (Literal(2),)),
                            IndexAccess(Name("parts"), Literal(1)),
                            MethodCall(Name("rtext"), "startswith", (Literal("a"),)),
                            MethodCall(Name("rs"), "isdisjoint", (SetLiteral((Literal(3),)),)),
                        )
                    )
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64, str, bool, bool]")
        self.assertEqual(result.return_value.const_value, (2, 1, "b", True, True))

    def test_cref_container_mutating_method_is_rejected(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot call mutating method 'append' through cref receiver"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    VarDecl("r", RefOf(Name("xs"), kind="cref")),
                    Return(MethodCall(Name("r"), "append", (Literal(2),))),
                ]
            )

    def test_cref_allows_readonly_class_method(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "int64"),),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(FieldAccess(Name("self"), "value")),),
                    return_annotation="int64",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("r", RefOf(Name("box"), kind="cref")),
                Return(MethodCall(Name("r"), "get")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cref_selects_readonly_overload_when_mutating_overload_is_first(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
            methods=(
                FunctionDef(
                    name="value",
                    params=(FunctionParam("self", "Box"), FunctionParam("next", "str")),
                    body=(
                        FieldAssign(Name("self"), "value", Name("next")),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
                FunctionDef(
                    name="value",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(FieldAccess(Name("self"), "value")),),
                    return_annotation="variant[int64, str]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("r", RefOf(Name("box"), kind="cref")),
                Return(MethodCall(Name("r"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cref_rejects_mutating_class_method(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
            methods=(
                FunctionDef(
                    name="set",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "str")),
                    body=(
                        FieldAssign(Name("self"), "value", Name("value")),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot call mutating method 'set' through cref receiver"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("r", RefOf(Name("box"), kind="cref")),
                    Return(MethodCall(Name("r"), "set", (Literal("changed"),))),
                ]
            )

    def test_ref_to_non_container_is_not_iterable_by_readthrough(self):
        with self.assertRaisesRegex(TypeFlowError, "non-iterable possible type\\(s\\): int64"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("r", RefOf(Name("x"))),
                    For("item", Name("r"), [Return(Name("item"))]),
                ]
            )

    def test_vref_deref_preserves_interface_dispatch(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("data")),),
                    return_annotation="str",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("x", NewObject("File"), annotation="Readable"),
                VarDecl("r", RefOf(Name("x"), kind="vref")),
                Return(MethodCall(Deref(Name("r")), "read")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_vref_annotation_uses_declared_interface_surface(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("data")),),
                    return_annotation="str",
                ),
                FunctionDef(
                    name="secret",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("x", NewObject("File")),
                VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[Readable]"),
                Return(MethodCall(Name("r"), "read")),
            ]
        )

        self.assertEqual(result.return_type, "str")

        with self.assertRaisesRegex(TypeFlowError, "method 'secret' is not available"):
            TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
                [
                    VarDecl("x", NewObject("File")),
                    VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[Readable]"),
                    Return(MethodCall(Name("r"), "secret")),
                ]
            )

    def test_vref_expr_explicit_target_uses_interface_surface_without_annotation(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("data")),),
                    return_annotation="str",
                ),
                FunctionDef(
                    name="secret",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("x", NewObject("File")),
                VarDecl("r", RefOf(Name("x"), kind="vref", target_type="Readable")),
                Return(MethodCall(Name("r"), "read")),
            ]
        )

        self.assertEqual(result.return_type, "str")

        with self.assertRaisesRegex(TypeFlowError, "method 'secret' is not available"):
            TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
                [
                    VarDecl("x", NewObject("File")),
                    VarDecl("r", RefOf(Name("x"), kind="vref", target_type="Readable")),
                    Return(MethodCall(Name("r"), "secret")),
                ]
            )

    def test_vref_expr_explicit_target_checks_target_assignability(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        box = ClassDef(name="Box")

        with self.assertRaisesRegex(TypeFlowError, "cannot assign Box to Readable"):
            TypeFlowEngine(classes=(box,), interfaces=(readable,)).analyze_cfg(
                [
                    VarDecl("x", NewObject("Box")),
                    Return(RefOf(Name("x"), kind="vref", target_type="Readable")),
                ]
            )

    def test_vref_temporary_object_uses_declared_surface(self):
        animal = ClassDef(
            name="Animal",
            methods=(
                FunctionDef(
                    name="speak",
                    params=(FunctionParam("self", "Animal"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        dog = ClassDef(
            name="Dog",
            bases=("Animal",),
            methods=(
                FunctionDef(
                    name="speak",
                    params=(FunctionParam("self", "Dog"),),
                    body=(Return(Literal(2)),),
                    return_annotation="int64",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(animal, dog)).analyze_cfg(
            [
                VarDecl("v", RefOf(NewObject("Dog"), kind="vref", target_type="Animal"), annotation="vref[Animal]"),
                Return(MethodCall(Name("v"), "speak")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_vref_rejects_non_surface_target(self):
        with self.assertRaisesRegex(TypeFlowError, "vref target 'int64' must be a class or interface surface"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("r", RefOf(Name("x"), kind="vref")),
                    Return(Name("r")),
                ]
            )

    def test_vref_interface_target_requires_closed_associated_types(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="int64"),),
            associated_types={"Item": None},
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable[Item = int64]",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "vref target 'Readable' is not closed"):
            TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
                [
                    VarDecl("x", NewObject("File")),
                    VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[Readable]"),
                    Return(Name("r")),
                ]
            )

        result = TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("x", NewObject("File")),
                VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[Readable[Item = int64]]"),
                Return(MethodCall(Name("r"), "read")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_vref_interface_target_rejects_unknown_associated_key(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="int64"),),
            associated_types={"Item": "int64"},
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "has no associated type binding\\(s\\): Missing"):
            TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
                [
                    VarDecl("x", NewObject("File")),
                    VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[Readable[Missing = int64]]"),
                    Return(Name("r")),
                ]
            )

    def test_vref_interface_target_uses_associated_type_defaults_for_closed_surface(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="int64"),),
            associated_types={"Item": "int64"},
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("x", NewObject("File")),
                VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[Readable]"),
                Return(MethodCall(Name("r"), "read")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_imported_vref_interface_bound_uses_qualified_surface(self):
        readable = InterfaceDef(
            name="lib.Readable",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "lib.Readable"),),
                    body=(),
                    return_annotation="lib.Readable.Item",
                ),
            ),
            associated_types={"Item": None},
        )
        file_class = ClassDef(
            name="lib.File",
            implements=("lib.Readable[Item = int64]",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "lib.File"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(
            modules=(lib, app),
            classes=(file_class,),
            interfaces=(readable,),
        ).analyze_module(
            "app",
            [
                VarDecl("x", NewObject("lib.File")),
                VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[lib.Readable[Item = int64]]"),
                Return(MethodCall(Name("r"), "read")),
            ],
        )

        self.assertEqual(result.return_type, "int64")

        local_file = ClassDef(
            name="LocalFile",
            implements=("lib.Readable[Item = int64]",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "LocalFile"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        with self.assertRaisesRegex(TypeFlowError, r"cannot use type 'lib\.Readable\[Item\s*=\s*int64\]' without import"):
            TypeFlowEngine(
                modules=(lib, ModuleDef(name="app")),
                classes=(local_file,),
                interfaces=(readable,),
            ).analyze_module(
                "app",
                [
                    VarDecl("x", NewObject("LocalFile")),
                    VarDecl("r", RefOf(Name("x"), kind="vref"), annotation="vref[lib.Readable[Item = int64]]"),
                    Return(Name("r")),
                ],
            )

    def test_module_scoped_interface_can_be_used_by_qualified_vref_surface(self):
        readable = InterfaceDef(
            name="Readable",
            module="lib",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Readable"),),
                    body=(),
                    return_annotation="str",
                ),
            ),
        )
        file_class = ClassDef(
            name="File",
            module="lib",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("ready")),),
                    return_annotation="str",
                ),
            ),
        )
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(classes=(file_class,), interfaces=(readable,), modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("file", NewObject("lib.File")),
                VarDecl("reader", RefOf(Name("file"), kind="vref"), annotation="vref[lib.Readable]"),
                Return(MethodCall(Name("reader"), "read")),
            ],
        )

        self.assertEqual(result.return_type, "str")

    def test_module_scoped_interface_substitutes_qualified_associated_type_refs(self):
        readable = InterfaceDef(
            name="Readable",
            module="lib",
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "lib.Readable"),),
                    body=(),
                    return_annotation="lib.Readable.Item",
                ),
            ),
            associated_types={"Item": None},
        )
        int_box = ClassDef(
            name="IntBox",
            module="lib",
            implements=("Readable[Item = int64]",),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "IntBox"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(classes=(int_box,), interfaces=(readable,), modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("box", NewObject("lib.IntBox")),
                VarDecl("reader", RefOf(Name("box"), kind="vref"), annotation="vref[lib.Readable[Item = int64]]"),
                Return(MethodCall(Name("reader"), "get")),
            ],
        )

        self.assertEqual(result.return_type, "int64")

    def test_module_scoped_interface_inherits_default_associated_type_through_qualified_vref(self):
        base = InterfaceDef(
            name="BaseReadable",
            module="lib",
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "lib.BaseReadable"),),
                    body=(),
                    return_annotation="lib.BaseReadable.Item",
                ),
            ),
        )
        readable = InterfaceDef(name="Readable", module="lib", bases=("BaseReadable",))
        int_box = ClassDef(
            name="IntBox",
            module="lib",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "IntBox"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(classes=(int_box,), interfaces=(base, readable), modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("box", NewObject("lib.IntBox")),
                VarDecl("reader", RefOf(Name("box"), kind="vref"), annotation="vref[lib.Readable]"),
                Return(MethodCall(Name("reader"), "get")),
            ],
        )

        self.assertEqual(result.return_type, "int64")

    def test_module_scoped_interface_inheritance_keeps_same_short_names_separate(self):
        lib_base = InterfaceDef(
            name="BaseReadable",
            module="lib",
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "lib.BaseReadable"),),
                    body=(),
                    return_annotation="lib.BaseReadable.Item",
                ),
            ),
        )
        lib_readable = InterfaceDef(name="Readable", module="lib", bases=("BaseReadable",))
        lib_box = ClassDef(
            name="Box",
            module="lib",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        other_base = InterfaceDef(
            name="BaseReadable",
            module="other",
            associated_types={"Item": "str"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "other.BaseReadable"),),
                    body=(),
                    return_annotation="other.BaseReadable.Item",
                ),
            ),
        )
        other_readable = InterfaceDef(name="Readable", module="other", bases=("BaseReadable",))
        other_box = ClassDef(
            name="Box",
            module="other",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(Literal("s")),),
                    return_annotation="str",
                ),
            ),
        )
        lib = ModuleDef(name="lib")
        other = ModuleDef(name="other")
        app = ModuleDef(name="app", imports=("lib", "other"))

        result = TypeFlowEngine(
            classes=(lib_box, other_box),
            interfaces=(lib_base, lib_readable, other_base, other_readable),
            modules=(lib, other, app),
        ).analyze_module(
            "app",
            [
                VarDecl("box", NewObject("lib.Box")),
                VarDecl("reader", RefOf(Name("box"), kind="vref"), annotation="vref[lib.Readable]"),
                Return(MethodCall(Name("reader"), "get")),
            ],
        )

        self.assertEqual(result.return_type, "int64")

    def test_del_marks_ref_name_deleted_and_rejects_later_use(self):
        box = ClassDef(name="Box")

        with self.assertRaisesRegex(TypeFlowError, "ref variable p has already been deleted"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("p", RefOf(Name("box"))),
                    Del(Name("p")),
                    Return(Name("p")),
                ]
            )

    def test_del_rejects_repeat_delete_until_ref_reassigned(self):
        box = ClassDef(name="Box")
        engine = TypeFlowEngine(classes=(box,))

        with self.assertRaisesRegex(TypeFlowError, "ref variable p has already been deleted"):
            engine.analyze_cfg(
                [
                    VarDecl("left", NewObject("Box")),
                    VarDecl("right", NewObject("Box")),
                    VarDecl("p", RefOf(Name("left"))),
                    Del(Name("p")),
                    Del(Name("p")),
                ]
            )

        result = engine.analyze_cfg(
            [
                VarDecl("left", NewObject("Box")),
                VarDecl("right", NewObject("Box")),
                VarDecl("p", RefOf(Name("left"))),
                Del(Name("p")),
                Assign("p", RefOf(Name("right"))),
                Return(Name("p")),
            ]
        )

        self.assertEqual(result.return_type, "ref[Box]")

    def test_del_requires_ref_to_class_or_array(self):
        with self.assertRaisesRegex(TypeFlowError, "del target must be ref\\[class\\] or ref\\[array\\]"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("p", RefOf(Name("x"))),
                    Del(Name("p")),
                ]
            )

    def test_del_deleted_state_joins_only_when_all_branches_delete(self):
        box = ClassDef(name="Box")
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        with self.assertRaisesRegex(TypeFlowError, "ref variable p has already been deleted"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("p", RefOf(Name("box"))),
                    If(Name("cond"), [Del(Name("p"))], [Del(Name("p"))]),
                    Return(Name("p")),
                ],
                initial_env=env,
            )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("p", RefOf(Name("box"))),
                If(Name("cond"), [Del(Name("p"))], []),
                Return(Name("p")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "ref[Box]")

    def test_del_inside_loop_does_not_propagate_definite_deleted_state_after_loop(self):
        box = ClassDef(name="Box")
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("p", RefOf(Name("box"))),
                While(Name("cond"), [Del(Name("p")), Break()]),
                Return(Name("p")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "ref[Box]")

    def test_cfg_match_type_cases_narrow_subject(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("text"))],
                ),
                Match(
                    Name("x"),
                    [
                        MatchCase(
                            type_name="int64",
                            body=[VarDecl("y", BinOp("+", Name("x"), Literal(1)))],
                        ),
                        MatchCase(
                            body=[VarDecl("y", Call("len", (Name("x"),)))],
                        ),
                    ],
                ),
                Return(Name("y")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_inside_loop_joins_abrupt_loop_exit_state(self):
        env = TypeEnv().assign(
            "x",
            AbstractValue.from_type_set(
                TypeSet.of("int64", "str"),
                storage_type="variant[int64, str]",
            ),
            declared_type="variant[int64, str]",
            storage_type="variant[int64, str]",
        )
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("y", Literal(None)),
                While(
                    BoolLiteral(True),
                    [
                        Match(
                            Name("x"),
                            [
                                MatchCase(type_name="int64", body=[Assign("y", Literal(1))]),
                                MatchCase(type_name="str", body=[Assign("y", Literal("s"))]),
                            ],
                        ),
                        Break(),
                    ],
                ),
                Return(Name("y")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_match_literal_cases_route_by_constant_pattern(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Literal(2),
                    [
                        MatchCase(literal=Literal(1), body=[VarDecl("x", Literal("one"))]),
                        MatchCase(literal=Literal(2), body=[VarDecl("x", Literal(2))]),
                        MatchCase(body=[VarDecl("x", BoolLiteral(True))]),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_literal_cases_join_unknown_subject_paths(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Name("x"),
                    [
                        MatchCase(literal=Literal(1), body=[Return(Literal("one"))]),
                        MatchCase(literal=Literal(2), body=[Return(Literal(2))]),
                        MatchCase(body=[Return(BoolLiteral(True))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign("x", AbstractValue.of_type("int64")),
        )

        self.assertEqual(result.return_type, "variant[bool, int64, str]")

    def test_cfg_match_literal_pattern_filters_variant_without_cross_type_equality_error(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Name("x"),
                    [
                        MatchCase(
                            literal=Literal(1),
                            bind_name="n",
                            body=[Return(BinOp("+", Name("n"), Literal(1)))],
                        ),
                        MatchCase(body=[Return(Literal("miss"))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(
                    TypeSet.of("int64", "str"),
                    storage_type="variant[int64, str]",
                ),
                declared_type="variant[int64, str]",
                storage_type="variant[int64, str]",
            ),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_match_reports_non_exhaustive_finite_residual(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Name("x"),
                    [
                        MatchCase(type_name="int64", body=[ExprStmt(Literal(None))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(
                    TypeSet.of("int64", "str"),
                    storage_type="variant[int64, str]",
                ),
                declared_type="variant[int64, str]",
                storage_type="variant[int64, str]",
            ),
        )

        self.assertIn(
            "match may be non-exhaustive; unmatched possible type(s): str",
            result.diagnostics,
        )

    def test_cfg_match_default_case_suppresses_non_exhaustive_diagnostic(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Name("x"),
                    [
                        MatchCase(type_name="int64", body=[ExprStmt(Literal(None))]),
                        MatchCase(body=[ExprStmt(Literal(None))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(
                    TypeSet.of("int64", "str"),
                    storage_type="variant[int64, str]",
                ),
                declared_type="variant[int64, str]",
                storage_type="variant[int64, str]",
            ),
        )

        self.assertFalse(any("match may be non-exhaustive" in item for item in result.diagnostics))

    def test_cfg_match_guard_false_continues_to_later_case(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Literal(1),
                    [
                        MatchCase(
                            literal=Literal(1),
                            guard=BoolLiteral(False),
                            body=[Return(Literal("guarded"))],
                        ),
                        MatchCase(
                            literal=Literal(1),
                            body=[Return(Literal(2))],
                        ),
                        MatchCase(body=[Return(BoolLiteral(True))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_type_pattern_binding_is_case_local(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("text"))],
                ),
                Match(
                    Name("x"),
                    [
                        MatchCase(
                            type_name="int64",
                            bind_name="n",
                            body=[Return(BinOp("+", Name("n"), Literal(1)))],
                        ),
                        MatchCase(body=[Return(Call("len", (Name("x"),)))]),
                    ],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_binding_is_visible_to_guard(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Literal(1),
                    [
                        MatchCase(
                            literal=Literal(1),
                            bind_name="n",
                            guard=BinOp("==", Name("n"), Literal(1)),
                            body=[Return(Name("n"))],
                        ),
                        MatchCase(body=[Return(Literal("miss"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_binding_does_not_leak_after_match(self):
        with self.assertRaisesRegex(TypeFlowError, "name 'n' is not definitely initialized"):
            TypeFlowEngine().analyze_cfg(
                [
                    Match(
                        Literal(1),
                        [
                            MatchCase(
                                literal=Literal(1),
                                bind_name="n",
                                body=[ExprStmt(Name("n"))],
                            ),
                        ],
                    ),
                    Return(Name("n")),
                ]
            )

    def test_cfg_match_tuple_pattern_binds_nested_elements(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    TupleLiteral((Literal(1), Literal("s"))),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("type", type_name="int64", bind_name="n"),
                                MatchPattern("type", type_name="str", bind_name="text"),
                            ),
                            body=[Return(TupleLiteral((Name("n"), Name("text"))))],
                        ),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_cfg_match_tuple_rest_pattern_matches_variable_arity(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    TupleLiteral((Literal(1), Literal("middle"), Literal(True))),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("type", type_name="int64"),
                                MatchPattern("rest"),
                                MatchPattern("type", type_name="bool"),
                            ),
                            body=[Return(Literal("matched"))],
                        ),
                        MatchCase(body=[Return(Literal(0))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_match_tuple_rest_pattern_binds_slice(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    TupleLiteral((Literal(1), Literal("middle"), Literal(True))),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("type", type_name="int64", bind_name="head"),
                                MatchPattern("rest", bind_name="middle"),
                                MatchPattern("type", type_name="bool", bind_name="tail"),
                            ),
                            body=[Return(TupleLiteral((Name("head"), Name("middle"), Name("tail"))))],
                        ),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, tuple[str], bool]")

    def test_cfg_match_tuple_rest_pattern_narrows_variant_tuple_arity(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Name("x"),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("type", type_name="int64"),
                                MatchPattern("rest"),
                                MatchPattern("type", type_name="bool"),
                            ),
                            body=[Return(IndexAccess(Name("x"), Literal(-1)))],
                        ),
                        MatchCase(body=[Return(Literal("miss"))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(
                    TypeSet.of("tuple[int64, str, bool]", "tuple[int64]", "tuple[str, bool]"),
                    storage_type="variant[tuple[int64, str, bool], tuple[int64], tuple[str, bool]]",
                ),
                declared_type="variant[tuple[int64, str, bool], tuple[int64], tuple[str, bool]]",
                storage_type="variant[tuple[int64, str, bool], tuple[int64], tuple[str, bool]]",
            ),
        )

        self.assertEqual(result.return_type, "variant[bool, str]")

    def test_cfg_match_tuple_pattern_routes_by_arity_and_literal_elements(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    TupleLiteral((Literal(1), Literal("s"))),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("literal", literal=Literal(0)),
                                MatchPattern("wildcard"),
                            ),
                            body=[Return(Literal("miss"))],
                        ),
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("literal", literal=Literal(1)),
                                MatchPattern("type", type_name="str"),
                            ),
                            body=[Return(Literal(2))],
                        ),
                        MatchCase(body=[Return(BoolLiteral(True))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_tuple_literal_pattern_filters_variant_without_cross_type_error(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Name("x"),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("literal", literal=Literal(1)),
                                MatchPattern("wildcard"),
                            ),
                            body=[Return(IndexAccess(Name("x"), Literal(1)))],
                        ),
                        MatchCase(body=[Return(BoolLiteral(False))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(
                    TypeSet.of("tuple[int64, str]", "tuple[str, int64]"),
                    storage_type="variant[tuple[int64, str], tuple[str, int64]]",
                ),
                declared_type="variant[tuple[int64, str], tuple[str, int64]]",
                storage_type="variant[tuple[int64, str], tuple[str, int64]]",
            ),
        )

        self.assertEqual(result.return_type, "variant[bool, str]")

    def test_cfg_match_tuple_pattern_narrows_variant_tuple_subject(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    Name("x"),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("type", type_name="int64"),
                                MatchPattern("type", type_name="str"),
                            ),
                            body=[Return(IndexAccess(Name("x"), Literal(1)))],
                        ),
                        MatchCase(body=[Return(BoolLiteral(False))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(
                    TypeSet.of("tuple[int64, str]", "tuple[str, int64]"),
                    storage_type="variant[tuple[int64, str], tuple[str, int64]]",
                ),
                declared_type="variant[tuple[int64, str], tuple[str, int64]]",
                storage_type="variant[tuple[int64, str], tuple[str, int64]]",
            ),
        )

        self.assertEqual(result.return_type, "variant[bool, str]")

    def test_cfg_match_class_pattern_routes_by_field_literal(self):
        box = ClassDef(
            "Box",
            fields=(FieldDef("tag", "str"), FieldDef("value", "int64")),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "tag", Literal("ok")),
                Match(
                    Name("box"),
                    [
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Box",
                                fields=(("tag", MatchPattern("literal", literal=Literal("bad"))),),
                            ),
                            body=[Return(Literal("bad"))],
                        ),
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Box",
                                fields=(("tag", MatchPattern("literal", literal=Literal("ok"))),),
                            ),
                            body=[Return(FieldAccess(Name("box"), "value"))],
                        ),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_class_field_literal_pattern_reads_nested_subject_field_fact(self):
        box = ClassDef(
            "Box",
            fields=(FieldDef("tag", "variant[int64, str]"), FieldDef("value", "variant[int64, str]")),
        )
        holder = ClassDef("Holder", fields=(FieldDef("box", "Box"),))
        subject = FieldAccess(Name("holder"), "box")
        result = TypeFlowEngine(classes=(box, holder)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "tag", Literal("ok")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "box", Name("box")),
                Match(
                    subject,
                    [
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Box",
                                fields=(("tag", MatchPattern("literal", literal=Literal("bad"))),),
                            ),
                            body=[Return(Literal("bad"))],
                        ),
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Box",
                                fields=(("tag", MatchPattern("literal", literal=Literal("ok"))),),
                            ),
                            body=[Return(FieldAccess(subject, "value"))],
                        ),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertNotIn("match may be non-exhaustive", "\n".join(result.diagnostics))

    def test_cfg_match_class_field_literal_pattern_filters_variant_without_cross_type_error(self):
        box = ClassDef(
            "Box",
            fields=(FieldDef("tag", "variant[int64, str]"), FieldDef("value", "int64")),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "tag", Literal("ok")),
                Match(
                    Name("box"),
                    [
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Box",
                                fields=(("tag", MatchPattern("literal", literal=Literal(1))),),
                            ),
                            body=[Return(Literal("bad"))],
                        ),
                        MatchCase(body=[Return(FieldAccess(Name("box"), "value"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_class_pattern_binds_field(self):
        box = ClassDef("Box", fields=(FieldDef("value", "str"),))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal("payload")),
                Match(
                    Name("box"),
                    [
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Box",
                                fields=(("value", MatchPattern("wildcard", bind_name="v")),),
                            ),
                            body=[Return(Call("len", (Name("v"),)))],
                        ),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_class_pattern_narrows_variant_subject(self):
        dog = ClassDef("Dog", fields=(FieldDef("bark", "str"),))
        cat = ClassDef("Cat", fields=(FieldDef("meow", "int64"),))
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        result = TypeFlowEngine(classes=(dog, cat)).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", NewObject("Dog"))],
                    [Assign("x", NewObject("Cat"))],
                ),
                Match(
                    Name("x"),
                    [
                        MatchCase(
                            class_pattern=MatchPattern("class", type_name="Dog"),
                            body=[Return(FieldAccess(Name("x"), "bark"))],
                        ),
                        MatchCase(body=[Return(Literal(0))]),
                    ],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_match_class_pattern_accepts_base_field_on_derived_subject(self):
        base = ClassDef("Base", fields=(FieldDef("id", "int64"),))
        derived = ClassDef("Derived", bases=("Base",))

        result = TypeFlowEngine(classes=(base, derived)).analyze_cfg(
            [
                VarDecl("item", NewObject("Derived")),
                Match(
                    Name("item"),
                    [
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Base",
                                fields=(("id", MatchPattern("type", type_name="int64")),),
                            ),
                            body=[Return(FieldAccess(Name("item"), "id"))],
                        ),
                        MatchCase(body=[Return(Literal("miss"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_class_pattern_supports_positional_fields(self):
        pair = ClassDef("Pair", fields=(FieldDef("left", "int64"), FieldDef("right", "str")))

        result = TypeFlowEngine(classes=(pair,)).analyze_cfg(
            [
                VarDecl("pair", NewObject("Pair")),
                FieldAssign(Name("pair"), "right", Literal("ok")),
                Match(
                    Name("pair"),
                    [
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Pair",
                                elements=(
                                    MatchPattern("type", type_name="int64"),
                                    MatchPattern("literal", literal=Literal("ok")),
                                ),
                            ),
                            body=[Return(FieldAccess(Name("pair"), "left"))],
                        ),
                        MatchCase(body=[Return(Literal("miss"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_match_nested_tuple_pattern(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Match(
                    TupleLiteral((TupleLiteral((Literal(1), Literal("s"))), Literal(True))),
                    [
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern(
                                    "tuple",
                                    elements=(
                                        MatchPattern("type", type_name="int64"),
                                        MatchPattern("literal", literal=Literal("s")),
                                    ),
                                ),
                                MatchPattern("type", type_name="bool"),
                            ),
                            body=[Return(Literal("matched"))],
                        ),
                        MatchCase(body=[Return(Literal(0))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_try_handler_catches_raise(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                Try(
                    try_body=[
                        Raise(Literal("boom")),
                        Assign("x", Literal(1)),
                    ],
                    handlers=[
                        ExceptHandler(body=[Assign("x", Literal("handled"))]),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_typed_except_handler_binds_exception_value(self):
        error = ClassDef(name="Error")
        result = TypeFlowEngine(classes=(error,)).analyze_cfg(
            [
                Try(
                    try_body=[Raise(NewObject("Error"))],
                    handlers=[
                        ExceptHandler(type_name="Error", name="exc", body=[Return(Name("exc"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "Error")

    def test_cfg_typed_except_routes_to_matching_handler(self):
        error = ClassDef(name="Error")
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                Try(
                    try_body=[Raise(NewObject("OtherError"))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(Literal("wrong"))]),
                        ExceptHandler(type_name="OtherError", body=[Return(Literal(1))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_typed_except_routes_constructor_call_with_arguments(self):
        error = ClassDef(
            name="Error",
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Error"), FunctionParam("message", "str")),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                Try(
                    try_body=[Raise(Call("Error", (Literal("boom"),)))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(Literal(1))]),
                        ExceptHandler(type_name="OtherError", body=[Return(Literal("wrong"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_annotated_function_with_only_raise_keeps_call_expression_type(self):
        error = ClassDef(name="Error")
        fail = FunctionDef(
            name="fail",
            params=(),
            body=(Raise(NewObject("Error")),),
            return_annotation="int64",
        )

        result = TypeFlowEngine(classes=(error,), functions=(fail,)).analyze_cfg(
            [
                VarDecl("value", Call("fail")),
                Return(Name("value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_typed_except_routes_import_alias_constructor_call(self):
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",), import_aliases={"L": "lib"})
        error = ClassDef(
            name="Error",
            module="lib",
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Error"), FunctionParam("message", "str")),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        other = ClassDef(name="OtherError", module="lib")

        result = TypeFlowEngine(modules=(lib, app), classes=(error, other)).analyze_module(
            "app",
            [
                Try(
                    try_body=[Raise(Call("L.Error", (Literal("boom"),)))],
                    handlers=[
                        ExceptHandler(type_name="L.Error", body=[Return(Literal(1))]),
                        ExceptHandler(type_name="L.OtherError", body=[Return(Literal("wrong"))]),
                    ],
                ),
            ],
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_typed_except_routes_raise_variable_from_environment_type(self):
        error = ClassDef(name="Error")
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                VarDecl("e", NewObject("Error")),
                Try(
                    try_body=[Raise(Name("e"))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(Literal(1))]),
                        ExceptHandler(type_name="OtherError", body=[Return(Literal("wrong"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_typed_except_refines_raise_variable_inside_handler(self):
        error = ClassDef(name="Error")
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                VarDecl("e", annotation="variant[Error, OtherError]"),
                Assign("e", NewObject("Error")),
                Try(
                    try_body=[Raise(Name("e"))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(Name("e"))]),
                        ExceptHandler(type_name="OtherError", body=[Return(Literal("wrong"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "Error")

    def test_cfg_bare_except_binding_uses_raise_variable_environment_type(self):
        error = ClassDef(name="Error")
        result = TypeFlowEngine(classes=(error,)).analyze_cfg(
            [
                VarDecl("e", NewObject("Error")),
                Try(
                    try_body=[Raise(Name("e"))],
                    handlers=[
                        ExceptHandler(name="exc", body=[Return(Name("exc"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "Error")

    def test_cfg_unhandled_exception_edge_refines_raise_variable_to_remaining_type(self):
        error = ClassDef(name="Error")
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                VarDecl("e", annotation="variant[Error, OtherError]"),
                If(
                    Name("cond"),
                    [Assign("e", NewObject("Error"))],
                    [Assign("e", NewObject("OtherError"))],
                ),
                Try(
                    try_body=[
                        Try(
                            try_body=[Raise(Name("e"))],
                            handlers=[
                                ExceptHandler(type_name="Error", body=[Return(Literal("handled"))]),
                            ],
                        )
                    ],
                    handlers=[
                        ExceptHandler(type_name="OtherError", body=[Return(Name("e"))]),
                    ],
                ),
            ],
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[OtherError, str]")

    def test_cfg_typed_except_routes_to_base_class_handler(self):
        base = ClassDef(name="BaseError")
        child = ClassDef(name="ChildError", bases=("BaseError",))
        result = TypeFlowEngine(classes=(base, child)).analyze_cfg(
            [
                Try(
                    try_body=[Raise(NewObject("ChildError"))],
                    handlers=[
                        ExceptHandler(type_name="BaseError", name="exc", body=[Return(Name("exc"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "BaseError")

    def test_cfg_environment_sensitive_except_respects_first_matching_handler_order(self):
        base = ClassDef(name="BaseError")
        child = ClassDef(name="ChildError", bases=("BaseError",))
        result = TypeFlowEngine(classes=(base, child)).analyze_cfg(
            [
                VarDecl("e", NewObject("ChildError")),
                Try(
                    try_body=[Raise(Name("e"))],
                    handlers=[
                        ExceptHandler(type_name="BaseError", body=[Return(Literal("base"))]),
                        ExceptHandler(type_name="ChildError", body=[Return(Literal(1))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_raise_payload_expression_applies_constructor_effects_before_handler(self):
        box = ClassDef(name="Box", fields=(FieldDef("value", "variant[int64, str]"),))
        error = ClassDef(
            name="Error",
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Error"), FunctionParam("box", "Box")),
                    body=(FieldAssign(Name("box"), "value", Literal("mutated")),),
                    return_annotation="NoneType",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(box, error)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                Try(
                    try_body=[Raise(NewObject("Error", (Name("box"),)))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(FieldAccess(Name("box"), "value"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_typed_except_unmatched_handler_keeps_raise_unhandled(self):
        error = ClassDef(name="Error")
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                Try(
                    try_body=[Raise(NewObject("OtherError"))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(Literal("wrong"))]),
                    ],
                ),
                Return(Literal(1)),
            ]
        )

        self.assertIsNone(result.return_type)

    def test_stop_iteration_raise_inside_for_breaks_without_except_dispatch(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                For(
                    "item",
                    Call("range", (Literal(3),)),
                    [
                        Try(
                            try_body=[
                                Assign("x", Literal(1)),
                                Raise(Name("StopIteration")),
                            ],
                            handlers=[
                                ExceptHandler(body=[Assign("x", Literal("caught"))]),
                            ],
                        ),
                        Assign("x", Literal("after")),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_stop_iteration_raise_outside_for_is_normal_exception(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                Try(
                    try_body=[
                        Raise(Call("StopIteration")),
                        Assign("x", Literal(1)),
                    ],
                    handlers=[
                        ExceptHandler(body=[Assign("x", Literal("caught"))]),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_stop_iteration_raise_inside_while_is_normal_exception(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                Try(
                    try_body=[
                        While(
                            BoolLiteral(True),
                            [
                                Assign("x", Literal(1)),
                                Raise(Name("StopIteration")),
                            ],
                        ),
                    ],
                    handlers=[
                        ExceptHandler(body=[Assign("x", Literal("caught"))]),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_stop_iteration_effect_is_inferred_from_function_body(self):
        stop = FunctionDef(
            name="stop",
            params=(),
            body=(Raise(Name("StopIteration")),),
        )
        engine = TypeFlowEngine(functions=(stop,))

        engine.analyze_cfg([ExprStmt(Call("stop"))])

        self.assertTrue(any(summary.effects.raises_stop_iteration for summary in engine._summaries.values()))

    def test_stop_iteration_effect_call_inside_for_adds_break_edge(self):
        stop = FunctionDef(
            name="stop",
            params=(),
            body=(Raise(Name("StopIteration")),),
        )
        result = TypeFlowEngine(functions=(stop,)).analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                For(
                    "item",
                    Call("range", (Literal(3),)),
                    [
                        Assign("x", Literal(1)),
                        ExprStmt(Call("stop")),
                        Assign("x", Literal("after")),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_declared_stop_iteration_effect_call_inside_for_adds_break_edge(self):
        maybe_stop = FunctionDef(
            name="maybe_stop",
            params=(),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(raises_stop_iteration=True),
        )
        result = TypeFlowEngine(functions=(maybe_stop,)).analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                For(
                    "item",
                    Call("range", (Literal(3),)),
                    [
                        Assign("x", Literal(1)),
                        ExprStmt(Call("maybe_stop")),
                        Assign("x", Literal("after")),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_stop_iteration_effect_initializer_inside_for_adds_break_edge_before_declaration(self):
        maybe_stop = FunctionDef(
            name="maybe_stop",
            params=(),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(raises_stop_iteration=True),
        )
        result = TypeFlowEngine(functions=(maybe_stop,)).analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                For(
                    "item",
                    Call("range", (Literal(3),)),
                    [
                        Assign("x", Literal(1)),
                        VarDecl("value", Call("maybe_stop")),
                        Assign("x", Literal("after")),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_stop_iteration_effect_assignment_inside_for_adds_break_edge_before_write(self):
        maybe_stop = FunctionDef(
            name="maybe_stop",
            params=(),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(raises_stop_iteration=True),
        )
        result = TypeFlowEngine(functions=(maybe_stop,)).analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                For(
                    "item",
                    Call("range", (Literal(3),)),
                    [
                        Assign("x", Literal(1)),
                        Assign("x", Call("maybe_stop")),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[NoneType, int64]")

    def test_stop_iteration_effect_return_expression_inside_for_can_break_or_return(self):
        maybe_stop = FunctionDef(
            name="maybe_stop",
            params=(),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(raises_stop_iteration=True),
        )
        result = TypeFlowEngine(functions=(maybe_stop,)).analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                For(
                    "item",
                    Call("range", (Literal(3),)),
                    [
                        Assign("x", Literal(1)),
                        Return(Call("maybe_stop")),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[NoneType, int64]")

    def test_stop_iteration_effect_initializer_dispatches_to_try_handler_outside_for(self):
        maybe_stop = FunctionDef(
            name="maybe_stop",
            params=(),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(raises_stop_iteration=True),
        )
        result = TypeFlowEngine(functions=(maybe_stop,)).analyze_cfg(
            [
                VarDecl("x", BoolLiteral(False)),
                Try(
                    try_body=[
                        VarDecl("value", Call("maybe_stop")),
                        Assign("x", Literal(1)),
                    ],
                    handlers=[
                        ExceptHandler(body=[Assign("x", Literal("caught"))]),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_cfg_try_finally_updates_normal_flow(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                Try(
                    try_body=[Assign("x", Literal("body"))],
                    finally_body=[Assign("x", Literal(True))],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "bool")

    def test_cfg_try_finally_preserves_pending_return_value(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                Try(
                    try_body=[
                        Assign("x", Literal(1)),
                        Return(Name("x")),
                    ],
                    finally_body=[
                        Assign("x", Literal("changed")),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_try_finally_runs_for_branch_return_and_preserves_value(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                Try(
                    try_body=[
                        If(
                            BoolLiteral(True),
                            [
                                Assign("x", Literal(1)),
                                Return(Name("x")),
                            ],
                            [],
                        )
                    ],
                    finally_body=[
                        Assign("x", Literal("changed")),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_cfg_try_finally_return_overrides_branch_return(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Try(
                    try_body=[
                        If(
                            BoolLiteral(True),
                            [Return(Literal(1))],
                            [],
                        )
                    ],
                    finally_body=[
                        Return(Literal("override")),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_try_except_finally_return_overrides_try_return(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Try(
                    try_body=[Return(Literal(1))],
                    handlers=[
                        ExceptHandler(body=[Return(Literal(True))]),
                    ],
                    finally_body=[Return(Literal("override"))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_try_except_finally_return_overrides_handler_return(self):
        error = ClassDef(name="Error")
        result = TypeFlowEngine(classes=(error,)).analyze_cfg(
            [
                Try(
                    try_body=[Raise(NewObject("Error"))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(Literal(1))]),
                    ],
                    finally_body=[Return(Literal("override"))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_try_except_finally_return_overrides_unmatched_try_raise(self):
        error = ClassDef(name="Error")
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                Try(
                    try_body=[Raise(NewObject("OtherError"))],
                    handlers=[
                        ExceptHandler(type_name="Error", body=[Return(Literal("wrong"))]),
                    ],
                    finally_body=[Return(Literal("override"))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_try_except_finally_runs_before_unmatched_raise_reaches_outer_handler(self):
        error = ClassDef(name="Error")
        other = ClassDef(name="OtherError")
        result = TypeFlowEngine(classes=(error, other)).analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                Try(
                    try_body=[
                        Try(
                            try_body=[Raise(NewObject("OtherError"))],
                            handlers=[
                                ExceptHandler(type_name="Error", body=[Return(Literal("wrong"))]),
                            ],
                            finally_body=[Assign("x", Literal("cleanup"))],
                        )
                    ],
                    handlers=[
                        ExceptHandler(type_name="OtherError", body=[Return(Name("x"))]),
                    ],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_try_finally_preserves_pending_raise(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                Try(
                    try_body=[
                        Assign("x", Literal(1)),
                        Raise(Literal("boom")),
                    ],
                    finally_body=[
                        Assign("x", Literal("cleanup")),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertIsNone(result.return_type)

    def test_cfg_try_finally_runs_before_break(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                While(
                    BoolLiteral(True),
                    [
                        Try(
                            try_body=[Break()],
                            finally_body=[Assign("x", Literal("cleanup"))],
                        ),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_cfg_try_finally_runs_before_continue(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0)),
                While(
                    BoolLiteral(True),
                    [
                        Try(
                            try_body=[Continue()],
                            finally_body=[
                                Assign("x", Literal("cleanup")),
                                Break(),
                            ],
                        ),
                    ],
                ),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_policy_rejects_implicit_local_variant(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        with self.assertRaisesRegex(TypeFlowError, "explicit variant annotation required"):
            TypeFlowEngine(policy=TypeFlowPolicy.cy_strict()).analyze_cfg(
                [
                    VarDecl("x"),
                    If(
                        Name("cond"),
                        [Assign("x", Literal(1))],
                        [Assign("x", Literal("a"))],
                    ),
                ],
                initial_env=env,
            )

    def test_policy_suggests_implicit_variant_annotation(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(
            policy=TypeFlowPolicy(
                implicit_local_variant=VariantPolicy.SUGGEST,
                implicit_return_variant=VariantPolicy.ALLOW,
            )
        ).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("a"))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.env.lookup("x").storage_type, "variant[int64, str]")
        self.assertIn("add an explicit variant annotation", result.diagnostics[0])

    def test_class_field_write_and_read_are_flow_sensitive(self):
        point = ClassDef(
            name="Point",
            fields=(FieldDef("x", "int64"),),
        )
        result = TypeFlowEngine(classes=(point,)).analyze_cfg(
            [
                VarDecl("p", NewObject("Point")),
                FieldAssign(Name("p"), "x", Literal(42)),
                Return(FieldAccess(Name("p"), "x")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_class_field_assignment_checks_declared_type(self):
        point = ClassDef(
            name="Point",
            fields=(FieldDef("x", "int64"),),
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot assign str to int64"):
            TypeFlowEngine(classes=(point,)).analyze_cfg(
                [
                    VarDecl("p", NewObject("Point")),
                    FieldAssign(Name("p"), "x", Literal("bad")),
                ]
            )

    def test_constructor_checks_init_positional_arguments(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "int64")),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [Return(NewObject("Box", (Literal(1),)))]
        )

        self.assertEqual(result.return_type, "Box")

    def test_constructor_rejects_wrong_argument_type(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "int64")),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "constructor 'Box' does not accept argument type"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [Return(NewObject("Box", (Literal("bad"),)))]
            )

    def test_constructor_accepts_keyword_and_default_arguments(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(
                        FunctionParam("self", "Box"),
                        FunctionParam("left", "int64"),
                        FunctionParam("right", "str", Literal("default")),
                    ),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [Return(NewObject("Box", kwargs=(("left", Literal(1)),)))]
        )

        self.assertEqual(result.return_type, "Box")

    def test_constructor_field_write_materializes_on_new_object(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
            methods=(
                FunctionDef(
                    name="__init__",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "int64")),
                    body=(
                        FieldAssign(Name("self"), "value", Name("value")),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box", (Literal(7),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_constructor_without_init_rejects_arguments(self):
        box = ClassDef(name="Box")

        with self.assertRaisesRegex(TypeFlowError, "constructor 'Box' does not accept arguments"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [Return(NewObject("Box", (Literal(1),)))]
            )

    def test_method_call_uses_function_summary_with_receiver(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "int64"),),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(FieldAccess(Name("self"), "value")),),
                    return_annotation="int64",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("b", NewObject("Box")),
                FieldAssign(Name("b"), "value", Literal(7)),
                Return(MethodCall(Name("b"), "get")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_method_field_write_materializes_on_receiver(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
            methods=(
                FunctionDef(
                    name="set_value",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "str")),
                    body=(
                        FieldAssign(Name("self"), "value", Name("value")),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(MethodCall(Name("box"), "set_value", (Literal("ready"),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_method_call_accepts_keyword_arguments_by_param_name(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="pair",
                    params=(
                        FunctionParam("self", "Box"),
                        FunctionParam("left", "int64"),
                        FunctionParam("right", "str"),
                    ),
                    body=(Return(TupleLiteral((Name("left"), Name("right")))),),
                    return_annotation="tuple[int64, str]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("b", NewObject("Box")),
                Return(MethodCall(Name("b"), "pair", kwargs=(("right", Literal("r")), ("left", Literal(1))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_method_call_uses_default_argument_when_omitted(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="pair",
                    params=(
                        FunctionParam("self", "Box"),
                        FunctionParam("left", "int64"),
                        FunctionParam("right", "str", Literal("default")),
                    ),
                    body=(Return(TupleLiteral((Name("left"), Name("right")))),),
                    return_annotation="tuple[int64, str]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("b", NewObject("Box")),
                Return(MethodCall(Name("b"), "pair", (Literal(1),))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_branch_field_fact_is_not_kept_when_assignment_is_not_definite(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("b", NewObject("Box")),
                If(
                    Name("cond"),
                    [FieldAssign(Name("b"), "value", Literal(1))],
                    [],
                ),
                Return(FieldAccess(Name("b"), "value")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_rebinding_object_invalidates_field_fact(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("b", NewObject("Box")),
                FieldAssign(Name("b"), "value", Literal(1)),
                Assign("b", NewObject("Box")),
                Return(FieldAccess(Name("b"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_alias_field_write_is_visible_through_original_binding(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                VarDecl("b", Name("a")),
                FieldAssign(Name("b"), "value", Literal("via-alias")),
                Return(FieldAccess(Name("a"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_alias_field_facts_join_across_branches_by_object_identity(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                VarDecl("b", Name("a")),
                If(
                    Name("cond"),
                    [FieldAssign(Name("a"), "value", Literal(1))],
                    [FieldAssign(Name("b"), "value", Literal("s"))],
                ),
                Return(FieldAccess(Name("a"), "value")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_nested_field_assignment_updates_referenced_object_field_fact(self):
        inner = ClassDef(name="Inner", fields=(FieldDef("value", "variant[int64, str]"),))
        outer = ClassDef(name="Outer", fields=(FieldDef("inner", "Inner"),))

        result = TypeFlowEngine(classes=(inner, outer)).analyze_cfg(
            [
                VarDecl("inner", NewObject("Inner")),
                VarDecl("outer", NewObject("Outer")),
                FieldAssign(Name("outer"), "inner", Name("inner")),
                FieldAssign(FieldAccess(Name("outer"), "inner"), "value", Literal("changed")),
                Return(FieldAccess(Name("inner"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_field_container_index_assignment_updates_field_fact(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("items", "list[ref[int64]]"),))
        initial_env = TypeEnv().assign(
            "global_value",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("holder", NewObject("Holder")),
                VarDecl("global_ref", RefOf(Name("global_value"))),
                VarDecl("items", ListLiteral((Name("global_ref"),)), annotation="list[ref[int64]]"),
                FieldAssign(Name("holder"), "items", Name("items")),
                VarDecl("x", Literal(1)),
                IndexAssign(FieldAccess(Name("holder"), "items"), Literal(0), RefOf(Name("x"))),
                Return(IndexAccess(FieldAccess(Name("holder"), "items"), Literal(0))),
            ],
            initial_env=initial_env,
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_field_container_method_mutation_updates_field_fact(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("items", "list[ref[int64]]"),))

        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("holder", NewObject("Holder")),
                VarDecl("items", ListLiteral(()), annotation="list[ref[int64]]"),
                FieldAssign(Name("holder"), "items", Name("items")),
                VarDecl("x", Literal(1)),
                ExprStmt(MethodCall(FieldAccess(Name("holder"), "items"), "append", (RefOf(Name("x")),))),
                Return(MethodCall(FieldAccess(Name("holder"), "items"), "pop")),
            ]
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_field_dict_index_and_update_mutations_update_field_fact(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("mapping", "dict[str, ref[int64]]"),))

        index_assign = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("holder", NewObject("Holder")),
                VarDecl("mapping", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                FieldAssign(Name("holder"), "mapping", Name("mapping")),
                VarDecl("x", Literal(1)),
                IndexAssign(FieldAccess(Name("holder"), "mapping"), Literal("slot"), RefOf(Name("x"))),
                Return(IndexAccess(FieldAccess(Name("holder"), "mapping"), Literal("slot"))),
            ]
        )
        update = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("holder", NewObject("Holder")),
                VarDecl("mapping", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                FieldAssign(Name("holder"), "mapping", Name("mapping")),
                VarDecl("x", Literal(1)),
                ExprStmt(MethodCall(FieldAccess(Name("holder"), "mapping"), "update", (DictLiteral(((Literal("slot"), RefOf(Name("x"))),)),))),
                Return(MethodCall(FieldAccess(Name("holder"), "mapping"), "get", (Literal("slot"),))),
            ]
        )

        for result in (index_assign, update):
            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_field_set_mutation_updates_field_fact(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("refs", "set[ref[int64]]"),))

        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("holder", NewObject("Holder")),
                VarDecl("refs", SetLiteral(()), annotation="set[ref[int64]]"),
                FieldAssign(Name("holder"), "refs", Name("refs")),
                VarDecl("x", Literal(1)),
                ExprStmt(MethodCall(FieldAccess(Name("holder"), "refs"), "add", (RefOf(Name("x")),))),
                Return(MethodCall(FieldAccess(Name("holder"), "refs"), "pop")),
            ]
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_partial_object_field_facts_fall_back_to_declared_field_type(self):
        box = ClassDef(name="Box", fields=(FieldDef("value", "variant[int64, str]"),))
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                FieldAssign(Name("a"), "value", Literal(1)),
                VarDecl("b", NewObject("Box")),
                If(Name("cond"), [Assign("b", Name("a"))], []),
                Return(FieldAccess(Name("b"), "value")),
            ],
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_function_getter_materializes_argument_field_fact(self):
        box = ClassDef(name="Box", fields=(FieldDef("value", "variant[int64, str]"),))
        read_value = FunctionDef(
            name="read_value",
            params=(FunctionParam("box", "Box"),),
            body=(Return(FieldAccess(Name("box"), "value")),),
            return_annotation="variant[int64, str]",
        )

        result = TypeFlowEngine(classes=(box,), functions=(read_value,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                Return(Call("read_value", (Name("box"),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_method_getter_materializes_field_receiver_field_fact(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(FieldAccess(Name("self"), "value")),),
                    return_annotation="variant[int64, str]",
                ),
            ),
        )
        holder = ClassDef(name="Holder", fields=(FieldDef("box", "Box"),))

        result = TypeFlowEngine(classes=(box, holder)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "box", Name("box")),
                Return(MethodCall(FieldAccess(Name("holder"), "box"), "read")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_getter_materialization_preserves_partial_object_field_fallback(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(FieldAccess(Name("self"), "value")),),
                    return_annotation="variant[int64, str]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                FieldAssign(Name("a"), "value", Literal(1)),
                VarDecl("b", NewObject("Box")),
                If(Name("cond"), [Assign("b", Name("a"))], []),
                Return(MethodCall(Name("b"), "read")),
            ],
            initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_function_returning_parameter_preserves_alias_identity(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        identity = FunctionDef(
            name="identity_box",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Name("box")),),
            return_annotation="Box",
        )

        result = TypeFlowEngine(classes=(box,), functions=(identity,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("alias", Call("identity_box", (Name("box"),))),
                FieldAssign(Name("alias"), "value", Literal("changed")),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_method_returning_self_preserves_alias_identity(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
            methods=(
                FunctionDef(
                    name="self_ref",
                    params=(FunctionParam("self", "Box"),),
                    body=(Return(Name("self")),),
                    return_annotation="Box",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("alias", MethodCall(Name("box"), "self_ref")),
                FieldAssign(Name("alias"), "value", Literal("changed")),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_escape_invalidates_field_fact_for_object_identity(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                FieldAssign(Name("a"), "value", Literal(1)),
                Escape(Name("a")),
                Return(FieldAccess(Name("a"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_escape_marks_all_alias_bindings_as_escaped(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "int64"),),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                VarDecl("b", Name("a")),
                Escape(Name("b")),
            ]
        )

        self.assertTrue(result.env.lookup("a").escaped)
        self.assertTrue(result.env.lookup("b").escaped)

    def test_ownership_fact_tracks_unique_shared_and_escaped_heap_origins(self):
        box = ClassDef(name="Box")
        unique = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
            ]
        )
        self.assertTrue(unique.env.unique_owned_object_ids("a"))
        self.assertTrue(unique.env.ownership_for("a")[0].unique)

        shared = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                VarDecl("b", Name("a")),
            ]
        )
        self.assertFalse(shared.env.unique_owned_object_ids("a"))
        self.assertEqual(shared.env.ownership_for("a")[0].owners, frozenset({"a", "b"}))

        escaped = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                Escape(Name("a")),
            ]
        )
        self.assertFalse(escaped.env.unique_owned_object_ids("a"))
        self.assertTrue(escaped.env.ownership_for("a")[0].escaped)

    def test_ownership_fact_distinguishes_container_copy_from_alias(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                VarDecl("alias", Name("xs")),
                VarDecl("copied", MethodCall(Name("xs"), "copy")),
            ]
        )

        self.assertFalse(result.env.unique_owned_object_ids("xs"))
        self.assertFalse(result.env.unique_owned_object_ids("alias"))
        self.assertTrue(result.env.unique_owned_object_ids("copied"))
        self.assertNotEqual(
            next(iter(result.env.ownership_for("xs"))).object_id,
            next(iter(result.env.ownership_for("copied"))).object_id,
        )

    def test_move_transfers_unique_ownership_and_marks_source_moved(self):
        box = ClassDef(name="Box")
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("a", NewObject("Box")),
                VarDecl("b", Move(Name("a"))),
            ]
        )

        self.assertTrue(result.env.lookup("a").moved)
        self.assertFalse(result.env.unique_owned_object_ids("a"))
        self.assertTrue(result.env.unique_owned_object_ids("b"))

        with self.assertRaisesRegex(TypeFlowError, "binding 'a' has been moved"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("a", NewObject("Box")),
                    VarDecl("b", Move(Name("a"))),
                    Return(Name("a")),
                ]
            )

    def test_move_rejects_shared_escaped_or_non_heap_bindings(self):
        box = ClassDef(name="Box")
        with self.assertRaisesRegex(TypeFlowError, "cannot move non-unique or escaped binding 'a'"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("a", NewObject("Box")),
                    VarDecl("alias", Name("a")),
                    VarDecl("b", Move(Name("a"))),
                ]
            )

        with self.assertRaisesRegex(TypeFlowError, "cannot move non-unique or escaped binding 'a'"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("a", NewObject("Box")),
                    Escape(Name("a")),
                    VarDecl("b", Move(Name("a"))),
                ]
            )

        with self.assertRaisesRegex(TypeFlowError, "move requires heap-owned binding 'x'"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("y", Move(Name("x"))),
                ]
            )

    def test_move_rejects_live_ref_borrow_and_allows_after_borrow_ends(self):
        box = ClassDef(name="Box")

        with self.assertRaisesRegex(TypeFlowError, "cannot move binding 'box' while borrowed by p"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("p", RefOf(Name("box"))),
                    VarDecl("owned", Move(Name("box"))),
                ]
            )

        result_after_del = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("p", RefOf(Name("box"))),
                Del(Name("p")),
                VarDecl("owned", Move(Name("box"))),
            ]
        )
        self.assertTrue(result_after_del.env.lookup("box").moved)
        self.assertTrue(result_after_del.env.unique_owned_object_ids("owned"))

        result_after_reassign = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("other", NewObject("Box")),
                VarDecl("p", RefOf(Name("box"))),
                Assign("p", RefOf(Name("other"))),
                VarDecl("owned", Move(Name("box"))),
            ]
        )
        self.assertTrue(result_after_reassign.env.lookup("box").moved)
        self.assertTrue(result_after_reassign.env.unique_owned_object_ids("owned"))

    def test_declared_consume_effect_rejects_live_ref_borrow(self):
        box = ClassDef(name="Box")
        consume = FunctionDef(
            name="consume",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(consumes_params=frozenset({0})),
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot consume binding 'box' while borrowed by p"):
            TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("p", RefOf(Name("box"))),
                    ExprStmt(Call("consume", (Name("box"),))),
                ]
            )

    def test_declared_function_consume_effect_moves_unique_argument(self):
        box = ClassDef(name="Box")
        consume = FunctionDef(
            name="consume",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(consumes_params=frozenset({0})),
        )
        result = TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(Call("consume", (Name("box"),))),
            ]
        )

        self.assertTrue(result.env.lookup("box").moved)
        self.assertFalse(result.env.unique_owned_object_ids("box"))

        with self.assertRaisesRegex(TypeFlowError, "binding 'box' has been moved"):
            TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    ExprStmt(Call("consume", (Name("box"),))),
                    Return(Name("box")),
                ]
            )

    def test_declared_function_consume_effect_rejects_shared_or_escaped_argument(self):
        box = ClassDef(name="Box")
        consume = FunctionDef(
            name="consume",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(consumes_params=frozenset({0})),
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot consume non-unique or escaped binding 'box'"):
            TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("alias", Name("box")),
                    ExprStmt(Call("consume", (Name("box"),))),
                ]
            )

        with self.assertRaisesRegex(TypeFlowError, "cannot consume non-unique or escaped binding 'box'"):
            TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    Escape(Name("box")),
                    ExprStmt(Call("consume", (Name("box"),))),
                ]
            )

    def test_function_body_move_infers_consume_effect(self):
        box = ClassDef(name="Box")
        take = FunctionDef(
            name="take",
            params=(FunctionParam("box", "Box"),),
            body=(
                VarDecl("owned", Move(Name("box"))),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        engine = TypeFlowEngine(classes=(box,), functions=(take,))
        result = engine.analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(Call("take", (Name("box"),))),
            ]
        )

        self.assertTrue(result.env.lookup("box").moved)
        self.assertTrue(
            any(summary.effects.consumes_params == frozenset({0}) for summary in engine._summaries.values())
        )

    def test_method_body_move_infers_receiver_consume_effect(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="take",
                    params=(FunctionParam("self", "Box"),),
                    body=(
                        VarDecl("owned", Move(Name("self"))),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(MethodCall(Name("box"), "take")),
            ]
        )

        self.assertTrue(result.env.lookup("box").moved)

    def test_tuple_expression_applies_call_effects_left_to_right(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(mutates_params=frozenset({0})),
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                Return(TupleLiteral((Call("mutate", (Name("box"),)), FieldAccess(Name("box"), "value")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[NoneType, variant[int64, str]]")

    def test_tuple_expression_consume_effect_rejects_later_read(self):
        box = ClassDef(name="Box")
        consume = FunctionDef(
            name="consume",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(consumes_params=frozenset({0})),
        )

        with self.assertRaisesRegex(TypeFlowError, "binding 'box' has been moved"):
            TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    Return(TupleLiteral((Call("consume", (Name("box"),)), Name("box")))),
                ]
            )

    def test_field_access_rejects_moved_binding_even_with_field_fact(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "int64"),),
        )
        consume = FunctionDef(
            name="consume",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(consumes_params=frozenset({0})),
        )

        with self.assertRaisesRegex(TypeFlowError, "binding 'box' has been moved"):
            TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    FieldAssign(Name("box"), "value", Literal(1)),
                    ExprStmt(Call("consume", (Name("box"),))),
                    Return(FieldAccess(Name("box"), "value")),
                ]
            )

    def test_overload_resolution_selects_matching_annotation(self):
        stringify_int = FunctionDef(
            name="stringify",
            params=(FunctionParam("value", "int64"),),
            body=(Return(Literal("int")),),
        )
        stringify_str = FunctionDef(
            name="stringify",
            params=(FunctionParam("value", "str"),),
            body=(Return(Literal(1)),),
        )
        result = TypeFlowEngine(functions=(stringify_int, stringify_str)).analyze_cfg(
            [Return(Call("stringify", (Literal(10),)))]
        )

        self.assertEqual(result.return_type, "str")

    def test_overload_resolution_splits_variant_argument(self):
        stringify_int = FunctionDef(
            name="stringify",
            params=(FunctionParam("value", "int64"),),
            body=(Return(Literal("int")),),
        )
        stringify_str = FunctionDef(
            name="stringify",
            params=(FunctionParam("value", "str"),),
            body=(Return(Literal(1)),),
        )
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(functions=(stringify_int, stringify_str)).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(10))],
                    [Assign("x", Literal("s"))],
                ),
                Return(Call("stringify", (Name("x"),))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_generic_function_is_specialized_by_argument_type(self):
        identity = FunctionDef(
            name="identity",
            params=(FunctionParam("value", "T"),),
            body=(Return(Name("value")),),
            return_annotation="T",
            type_params=("T",),
        )

        int_result = TypeFlowEngine(functions=(identity,)).analyze_cfg(
            [Return(Call("identity", (Literal(1),)))]
        )
        str_result = TypeFlowEngine(functions=(identity,)).analyze_cfg(
            [Return(Call("identity", (Literal("s"),)))]
        )

        self.assertEqual(int_result.return_type, "int64")
        self.assertEqual(str_result.return_type, "str")

    def test_generic_function_specialization_limit_is_enforced_incrementally(self):
        identity = FunctionDef(
            name="identity",
            params=(FunctionParam("value", "T"),),
            body=(Return(Name("value")),),
            return_annotation="T",
            type_params=("T",),
        )
        engine = TypeFlowEngine(functions=(identity,), max_generic_specializations=1)

        result = engine.analyze_cfg([Return(Call("identity", (Literal(1),)))])

        self.assertEqual(result.return_type, "int64")
        with self.assertRaisesRegex(TypeFlowError, "generic specialization limit exceeded for 'identity'"):
            engine.analyze_cfg([Return(Call("identity", (Literal("s"),)))])

    def test_generic_function_preserves_variant_argument_type(self):
        identity = FunctionDef(
            name="identity",
            params=(FunctionParam("value", "T"),),
            body=(Return(Name("value")),),
            return_annotation="T",
            type_params=("T",),
        )
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(functions=(identity,)).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("s"))],
                ),
                Return(Call("identity", (Name("x"),))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_generic_function_binds_nested_list_element_type(self):
        first = FunctionDef(
            name="first",
            params=(FunctionParam("items", "list[T]"),),
            body=(Return(IndexAccess(Name("items"), Literal(0))),),
            return_annotation="T",
            type_params=("T",),
        )

        result = TypeFlowEngine(functions=(first,)).analyze_cfg(
            [Return(Call("first", (ListLiteral((Literal(1), Literal(2))),)))]
        )

        self.assertEqual(result.return_type, "int64")

    def test_generic_function_binds_multiple_nested_type_parameters(self):
        get_value = FunctionDef(
            name="get_value",
            params=(FunctionParam("items", "dict[K, V]"), FunctionParam("key", "K")),
            body=(Return(MethodCall(Name("items"), "get", (Name("key"),))),),
            return_annotation="variant[V, NoneType]",
            type_params=("K", "V"),
        )

        result = TypeFlowEngine(functions=(get_value,)).analyze_cfg(
            [
                Return(
                    Call(
                        "get_value",
                        (DictLiteral(((Literal("a"), Literal(1)),)), Literal("a")),
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "variant[NoneType, int64]")

    def test_generic_function_binds_tuple_elements_positionally(self):
        second = FunctionDef(
            name="second",
            params=(FunctionParam("pair", "tuple[T, U]"),),
            body=(Return(IndexAccess(Name("pair"), Literal(1))),),
            return_annotation="U",
            type_params=("T", "U"),
        )

        result = TypeFlowEngine(functions=(second,)).analyze_cfg(
            [Return(Call("second", (TupleLiteral((Literal(1), Literal("s"))),)))]
        )

        self.assertEqual(result.return_type, "str")

    def test_generic_function_repeated_nested_mutable_type_parameter_rejects_joined_binding(self):
        choose = FunctionDef(
            name="choose",
            params=(FunctionParam("left", "list[T]"), FunctionParam("right", "list[T]"), FunctionParam("cond", "bool")),
            body=(
                If(
                    Name("cond"),
                    [Return(IndexAccess(Name("left"), Literal(0)))],
                    [Return(IndexAccess(Name("right"), Literal(0)))],
                ),
            ),
            return_annotation="T",
            type_params=("T",),
        )

        with self.assertRaisesRegex(TypeFlowError, "no overload of function 'choose' accepts argument type\\(s\\): list\\[int64\\], list\\[str\\], bool"):
            TypeFlowEngine(functions=(choose,)).analyze_cfg(
                [
                    Return(
                        Call(
                            "choose",
                            (
                                ListLiteral((Literal(1),)),
                                ListLiteral((Literal("s"),)),
                                Name("cond"),
                            ),
                        )
                    )
                ],
                initial_env=TypeEnv().assign("cond", AbstractValue.of_type("bool")),
            )

    def test_generic_method_is_specialized_by_argument_type(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="identity",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "T")),
                    body=(Return(Name("value")),),
                    return_annotation="T",
                    type_params=("T",),
                ),
            ),
        )

        int_result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [Return(MethodCall(NewObject("Box"), "identity", (Literal(1),)))]
        )
        str_result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [Return(MethodCall(NewObject("Box"), "identity", (Literal("s"),)))]
        )

        self.assertEqual(int_result.return_type, "int64")
        self.assertEqual(str_result.return_type, "str")

    def test_generic_method_specialization_limit_is_enforced_incrementally(self):
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="identity",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "T")),
                    body=(Return(Name("value")),),
                    return_annotation="T",
                    type_params=("T",),
                ),
            ),
        )
        engine = TypeFlowEngine(classes=(box,), max_generic_specializations=1)

        result = engine.analyze_cfg([Return(MethodCall(NewObject("Box"), "identity", (Literal(1),)))])

        self.assertEqual(result.return_type, "int64")
        with self.assertRaisesRegex(TypeFlowError, "generic specialization limit exceeded for 'Box.identity'"):
            engine.analyze_cfg([Return(MethodCall(NewObject("Box"), "identity", (Literal("s"),)))])

    def test_generic_method_type_parameter_bound_rejects_non_assignable_argument(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("data")),),
                    return_annotation="str",
                ),
            ),
        )
        token_class = ClassDef(name="Token")
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="require_readable",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "T")),
                    body=(Return(Name("value")),),
                    return_annotation="T",
                    type_params=("T",),
                    type_param_bounds={"T": "Readable"},
                ),
            ),
        )

        good = TypeFlowEngine(classes=(file_class, token_class, box), interfaces=(readable,)).analyze_cfg(
            [Return(MethodCall(NewObject("Box"), "require_readable", (NewObject("File"),)))]
        )
        self.assertEqual(good.return_type, "File")

        with self.assertRaisesRegex(TypeFlowError, "method 'require_readable' is not available"):
            TypeFlowEngine(classes=(file_class, token_class, box), interfaces=(readable,)).analyze_cfg(
                [Return(MethodCall(NewObject("Box"), "require_readable", (NewObject("Token"),)))]
            )

    def test_generic_type_parameter_bound_accepts_assignable_argument(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("data")),),
                    return_annotation="str",
                ),
            ),
        )
        use_readable = FunctionDef(
            name="use_readable",
            params=(FunctionParam("value", "T"),),
            body=(Return(MethodCall(Name("value"), "read")),),
            return_annotation="str",
            type_params=("T",),
            type_param_bounds={"T": "Readable"},
        )

        result = TypeFlowEngine(functions=(use_readable,), classes=(file_class,), interfaces=(readable,)).analyze_cfg(
            [Return(Call("use_readable", (NewObject("File"),)))]
        )

        self.assertEqual(result.return_type, "str")

    def test_generic_type_parameter_bound_rejects_unassignable_argument(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        token = ClassDef(name="Token")
        use_readable = FunctionDef(
            name="use_readable",
            params=(FunctionParam("value", "T"),),
            body=(Return(Literal("unused")),),
            return_annotation="str",
            type_params=("T",),
            type_param_bounds={"T": "Readable"},
        )

        with self.assertRaisesRegex(TypeFlowError, "no overload"):
            TypeFlowEngine(functions=(use_readable,), classes=(token,), interfaces=(readable,)).analyze_cfg(
                [Return(Call("use_readable", (NewObject("Token"),)))]
            )

    def test_generic_type_parameter_union_bound(self):
        identity_scalar = FunctionDef(
            name="identity_scalar",
            params=(FunctionParam("value", "T"),),
            body=(Return(Name("value")),),
            return_annotation="T",
            type_params=("T",),
            type_param_bounds={"T": "int64 | str"},
        )

        result = TypeFlowEngine(functions=(identity_scalar,)).analyze_cfg(
            [Return(Call("identity_scalar", (Literal("s"),)))]
        )

        self.assertEqual(result.return_type, "str")

    def test_generic_type_parameter_call_constructs_primitive_zero_value(self):
        zero = FunctionDef(
            name="zero",
            params=(FunctionParam("x", "T"),),
            body=(Return(Call("T")),),
            return_annotation="T",
            type_params=("T",),
            type_param_bounds={"T": "int64 | float64"},
        )

        result = TypeFlowEngine(functions=(zero,)).analyze_cfg(
            [Return(Call("zero", (Literal(5),)))]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 0)

    def test_generic_type_parameter_call_constructs_class_default_value(self):
        make = FunctionDef(
            name="make",
            params=(FunctionParam("x", "T"),),
            body=(Return(Call("T")),),
            return_annotation="T",
            type_params=("T",),
            type_param_bounds={"T": "Box"},
        )
        box = ClassDef(name="Box")

        result = TypeFlowEngine(functions=(make,), classes=(box,)).analyze_cfg(
            [Return(Call("make", (NewObject("Box"),)))]
        )

        self.assertEqual(result.return_type, "Box")

    def test_mutable_generic_containers_are_invariant(self):
        base = ClassDef(name="Base")
        child = ClassDef(name="Child", bases=("Base",))
        engine = TypeFlowEngine(classes=(base, child))

        with self.assertRaisesRegex(TypeFlowError, "cannot assign list\\[Child\\] to list\\[Base\\]"):
            engine.analyze_cfg(
                [VarDecl("ys", Name("xs"), annotation="list[Base]")],
                initial_env=TypeEnv().assign("xs", AbstractValue.of_type("list[Child]")),
            )

        with self.assertRaisesRegex(TypeFlowError, "cannot assign dict\\[str, Child\\] to dict\\[str, Base\\]"):
            engine.analyze_cfg(
                [VarDecl("ys", Name("xs"), annotation="dict[str, Base]")],
                initial_env=TypeEnv().assign("xs", AbstractValue.of_type("dict[str, Child]")),
            )

        with self.assertRaisesRegex(TypeFlowError, "cannot assign ref\\[Child\\] to ref\\[Base\\]"):
            engine.analyze_cfg(
                [VarDecl("q", Name("p"), annotation="ref[Base]")],
                initial_env=TypeEnv().assign("p", AbstractValue.of_type("ref[Child]")),
            )

    def test_mutable_containers_accept_explicit_variant_storage_elements(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl(
                    "items",
                    ListLiteral((TupleLiteral((Literal(1), Literal(10))),)),
                    annotation="list[variant[tuple[int64, int64], tuple[str, int64]]]",
                ),
                VarDecl(
                    "mapping",
                    DictLiteral(((Literal("x"), TupleLiteral((Literal(1), Literal(10)))),)),
                    annotation="dict[str, variant[tuple[int64, int64], tuple[str, int64]]]",
                ),
            ]
        )

        self.assertEqual(
            result.env.lookup("items").storage_type,
            "list[variant[tuple[int64, int64], tuple[str, int64]]]",
        )
        self.assertEqual(
            result.env.lookup("mapping").storage_type,
            "dict[str, variant[tuple[int64, int64], tuple[str, int64]]]",
        )

    def test_readonly_generic_shapes_are_covariant(self):
        base = ClassDef(name="Base")
        child = ClassDef(name="Child", bases=("Base",))
        result = TypeFlowEngine(classes=(base, child)).analyze_cfg(
            [
                VarDecl("pair", Name("actual_pair"), annotation="tuple[Base]"),
                VarDecl("items", Name("actual_items"), annotation="iter[Base]"),
            ],
            initial_env=TypeEnv()
            .assign("actual_pair", AbstractValue.of_type("tuple[Child]"))
            .assign("actual_items", AbstractValue.of_type("iter[Child]")),
        )

        self.assertEqual(result.env.lookup("pair").storage_type, "tuple[Base]")
        self.assertEqual(result.env.lookup("items").storage_type, "iter[Base]")

    def test_callable_variance_is_contravariant_params_covariant_return(self):
        base = ClassDef(name="Base")
        child = ClassDef(name="Child", bases=("Base",))
        actual = "callable[[Base], Child]"
        expected = "callable[[Child], Base]"

        result = TypeFlowEngine(classes=(base, child)).analyze_cfg(
            [VarDecl("g", Name("f"), annotation=expected)],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(actual),
                declared_type=actual,
                storage_type=actual,
            ),
        )

        self.assertEqual(result.env.lookup("g").storage_type, expected)

    def test_callable_variance_rejects_narrower_parameter(self):
        base = ClassDef(name="Base")
        child = ClassDef(name="Child", bases=("Base",))
        actual = "callable[[Child], Base]"
        expected = "callable[[Base], Base]"

        with self.assertRaisesRegex(TypeFlowError, "cannot assign"):
            TypeFlowEngine(classes=(base, child)).analyze_cfg(
                [VarDecl("g", Name("f"), annotation=expected)],
                initial_env=TypeEnv().assign(
                    "f",
                    AbstractValue.of_type(actual),
                    declared_type=actual,
                    storage_type=actual,
                ),
            )

    def test_interface_annotation_accepts_implementing_class(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=()),),
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("data")),),
                    return_annotation="str",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("r", NewObject("File"), annotation="Readable"),
                Return(MethodCall(Name("r"), "read")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_constrained_interface_annotation_filters_associated_type_binding(self):
        readable = InterfaceDef(
            name="Readable",
            associated_types={"Item": None},
            methods=(FunctionDef(name="get", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="Readable.Item"),),
        )
        int_box = ClassDef(
            name="IntBox",
            implements=("Readable",),
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "IntBox"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(int_box,), interfaces=(readable,)).analyze_cfg(
            [VarDecl("reader", NewObject("IntBox"), annotation="Readable[Item=int64]")]
        )

        self.assertEqual(result.env.lookup("reader").storage_type, "Readable[Item=int64]")

    def test_constrained_interface_annotation_rejects_wrong_associated_type_binding(self):
        readable = InterfaceDef(
            name="Readable",
            associated_types={"Item": None},
            methods=(FunctionDef(name="get", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="Readable.Item"),),
        )
        str_box = ClassDef(
            name="StrBox",
            implements=("Readable",),
            associated_types={"Item": "str"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "StrBox"),),
                    body=(Return(Literal("s")),),
                    return_annotation="str",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot assign StrBox to Readable\\[Item=int64\\]"):
            TypeFlowEngine(classes=(str_box,), interfaces=(readable,)).analyze_cfg(
                [VarDecl("reader", NewObject("StrBox"), annotation="Readable[Item=int64]")]
            )

    def test_constrained_interface_annotation_rejects_unknown_associated_key(self):
        readable = InterfaceDef(
            name="Readable",
            associated_types={"Item": None},
            methods=(FunctionDef(name="get", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="Readable.Item"),),
        )
        int_box = ClassDef(
            name="IntBox",
            implements=("Readable",),
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "IntBox"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "has no associated type binding\\(s\\): Missing"):
            TypeFlowEngine(classes=(int_box,), interfaces=(readable,)).analyze_cfg(
                [VarDecl("reader", NewObject("IntBox"), annotation="Readable[Missing=int64]")]
            )

    def test_class_implements_rejects_unknown_associated_key(self):
        readable = InterfaceDef(
            name="Readable",
            associated_types={"Item": "int64"},
            methods=(FunctionDef(name="get", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="Readable.Item"),),
        )
        broken = ClassDef(
            name="Broken",
            implements=("Readable[Missing=int64]",),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "Broken"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "has no associated type binding\\(s\\): Missing"):
            TypeFlowEngine(classes=(broken,), interfaces=(readable,))

    def test_constrained_interface_isinstance_narrows_variant_members(self):
        readable = InterfaceDef(
            name="Readable",
            associated_types={"Item": None},
            methods=(FunctionDef(name="get", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="Readable.Item"),),
        )
        int_box = ClassDef(
            name="IntBox",
            implements=("Readable",),
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "IntBox"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )
        str_box = ClassDef(
            name="StrBox",
            implements=("Readable",),
            associated_types={"Item": "str"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "StrBox"),),
                    body=(Return(Literal("s")),),
                    return_annotation="str",
                ),
            ),
        )
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))

        result = TypeFlowEngine(classes=(int_box, str_box), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("reader"),
                If(
                    Name("cond"),
                    [Assign("reader", NewObject("IntBox"))],
                    [Assign("reader", NewObject("StrBox"))],
                ),
                If(
                    IsInstance(Name("reader"), "Readable[Item=int64]"),
                    [Return(MethodCall(Name("reader"), "get"))],
                    [Return(Literal(False))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[bool, int64]")

    def test_interface_inheritance_inherits_methods_and_associated_defaults(self):
        base = InterfaceDef(
            name="BaseReadable",
            associated_types={"Item": "int64"},
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "BaseReadable"),),
                    body=(),
                    return_annotation="BaseReadable.Item",
                ),
            ),
        )
        derived = InterfaceDef(name="Readable", bases=("BaseReadable",))
        int_box = ClassDef(
            name="IntBox",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="get",
                    params=(FunctionParam("self", "IntBox"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(int_box,), interfaces=(base, derived)).analyze_cfg(
            [
                VarDecl("reader", NewObject("IntBox"), annotation="BaseReadable[Item=int64]"),
                Return(MethodCall(Name("reader"), "get")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_interface_inheritance_requires_base_methods(self):
        base = InterfaceDef(
            name="BaseReadable",
            methods=(FunctionDef(name="get", params=(FunctionParam("self", "BaseReadable"),), body=(), return_annotation="int64"),),
        )
        derived = InterfaceDef(name="Readable", bases=("BaseReadable",))
        broken = ClassDef(name="Broken", implements=("Readable",))

        with self.assertRaisesRegex(TypeFlowError, "does not implement method 'get'"):
            TypeFlowEngine(classes=(broken,), interfaces=(base, derived))

    def test_interface_annotation_rejects_non_implementing_class(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=()),),
        )
        file_class = ClassDef(name="File")

        with self.assertRaisesRegex(TypeFlowError, "cannot assign File to Readable"):
            TypeFlowEngine(classes=(file_class,), interfaces=(readable,)).analyze_cfg(
                [VarDecl("r", NewObject("File"), annotation="Readable")]
            )

    def test_interface_conformance_requires_method(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=()),),
        )
        broken = ClassDef(name="Broken", implements=("Readable",))

        with self.assertRaisesRegex(TypeFlowError, "does not implement method 'read'"):
            TypeFlowEngine(classes=(broken,), interfaces=(readable,))

    def test_interface_conformance_rejects_incompatible_return_type(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "Readable"),),
                    body=(),
                    return_annotation="str",
                ),
            ),
        )
        bad = ClassDef(
            name="BadReader",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "BadReader"),),
                    body=(Return(Literal(1)),),
                    return_annotation="int64",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "return type is incompatible"):
            TypeFlowEngine(classes=(bad,), interfaces=(readable,))

    def test_interface_conformance_checks_non_self_parameters(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="write",
                    params=(FunctionParam("self", "Sink"), FunctionParam("value", "int64")),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        bad = ClassDef(
            name="BadSink",
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="write",
                    params=(FunctionParam("self", "BadSink"), FunctionParam("value", "str")),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "parameter 'value' is incompatible"):
            TypeFlowEngine(classes=(bad,), interfaces=(sink,))

    def test_interface_conformance_accepts_wider_parameter_type(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="write",
                    params=(FunctionParam("self", "Sink"), FunctionParam("value", "int64")),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        good = ClassDef(
            name="GoodSink",
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="write",
                    params=(FunctionParam("self", "GoodSink"), FunctionParam("value", "variant[int64, str]")),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        TypeFlowEngine(classes=(good,), interfaces=(sink,))

    def test_interface_conformance_rejects_unallowed_mutation_effect(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="touch",
                    params=(FunctionParam("self", "Sink"),),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        bad = ClassDef(
            name="BadSink",
            fields=(FieldDef("value", "int64"),),
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="touch",
                    params=(FunctionParam("self", "BadSink"),),
                    body=(FieldAssign(Name("self"), "value", Literal(1)), Return(Literal(None))),
                    return_annotation="NoneType",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "effects are incompatible"):
            TypeFlowEngine(classes=(bad,), interfaces=(sink,))

    def test_interface_conformance_accepts_declared_mutation_effect(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="touch",
                    params=(FunctionParam("self", "Sink"),),
                    body=(),
                    return_annotation="NoneType",
                    declared_effects=EffectSet(mutates_params=frozenset({0})),
                ),
            ),
        )
        good = ClassDef(
            name="GoodSink",
            fields=(FieldDef("value", "int64"),),
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="touch",
                    params=(FunctionParam("self", "GoodSink"),),
                    body=(FieldAssign(Name("self"), "value", Literal(1)), Return(Literal(None))),
                    return_annotation="NoneType",
                ),
            ),
        )

        TypeFlowEngine(classes=(good,), interfaces=(sink,))

    def test_interface_conformance_rejects_unallowed_consume_effect(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="take",
                    params=(FunctionParam("self", "Sink"),),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        bad = ClassDef(
            name="BadSink",
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="take",
                    params=(FunctionParam("self", "BadSink"),),
                    body=(
                        VarDecl("owned", Move(Name("self"))),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "effects are incompatible"):
            TypeFlowEngine(classes=(bad,), interfaces=(sink,))

    def test_interface_conformance_accepts_declared_consume_effect(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="take",
                    params=(FunctionParam("self", "Sink"),),
                    body=(),
                    return_annotation="NoneType",
                    declared_effects=EffectSet(consumes_params=frozenset({0})),
                ),
            ),
        )
        good = ClassDef(
            name="GoodSink",
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="take",
                    params=(FunctionParam("self", "GoodSink"),),
                    body=(
                        VarDecl("owned", Move(Name("self"))),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
            ),
        )

        TypeFlowEngine(classes=(good,), interfaces=(sink,))

    def test_interface_conformance_accepts_extra_default_parameter(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="write",
                    params=(FunctionParam("self", "Sink"), FunctionParam("value", "int64")),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        good = ClassDef(
            name="GoodSink",
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="write",
                    params=(
                        FunctionParam("self", "GoodSink"),
                        FunctionParam("value", "int64"),
                        FunctionParam("trace", "str", Literal("default")),
                    ),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        TypeFlowEngine(classes=(good,), interfaces=(sink,))

    def test_interface_conformance_rejects_extra_required_parameter(self):
        sink = InterfaceDef(
            name="Sink",
            methods=(
                FunctionDef(
                    name="write",
                    params=(FunctionParam("self", "Sink"), FunctionParam("value", "int64")),
                    body=(),
                    return_annotation="NoneType",
                ),
            ),
        )
        bad = ClassDef(
            name="BadSink",
            implements=("Sink",),
            methods=(
                FunctionDef(
                    name="write",
                    params=(
                        FunctionParam("self", "BadSink"),
                        FunctionParam("value", "int64"),
                        FunctionParam("trace", "str"),
                    ),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "incompatible arity"):
            TypeFlowEngine(classes=(bad,), interfaces=(sink,))

    def test_isinstance_interface_narrows_to_implementors(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=()),),
        )
        file_class = ClassDef(
            name="File",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "File"),),
                    body=(Return(Literal("data")),),
                    return_annotation="str",
                ),
            ),
        )
        token_class = ClassDef(name="Token")
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(classes=(file_class, token_class), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", NewObject("File"))],
                    [Assign("x", NewObject("Token"))],
                ),
                If(
                    IsInstance(Name("x"), "Readable"),
                    [Return(MethodCall(Name("x"), "read"))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_class_inheritance_allows_assignment_to_base(self):
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("a", NewObject("Dog"), annotation="Animal"),
            ]
        )

        self.assertEqual(result.env.lookup("a").storage_type, "Animal")
        self.assertEqual(result.env.lookup("a").value.type_set.member_names(), frozenset({"Dog"}))

    def test_class_inheritance_looks_up_base_field_and_method(self):
        animal = ClassDef(
            name="Animal",
            fields=(FieldDef("name", "str"),),
            methods=(
                FunctionDef(
                    name="speak",
                    params=(FunctionParam("self", "Animal"),),
                    body=(Return(FieldAccess(Name("self"), "name")),),
                    return_annotation="str",
                ),
            ),
        )
        dog = ClassDef(name="Dog", bases=("Animal",))
        result = TypeFlowEngine(classes=(animal, dog)).analyze_cfg(
            [
                VarDecl("d", NewObject("Dog")),
                FieldAssign(Name("d"), "name", Literal("fido")),
                Return(MethodCall(Name("d"), "speak")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_isinstance_base_class_narrows_to_subclasses(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
                ClassDef(name="Token"),
            )
        ).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", NewObject("Dog"))],
                    [Assign("x", NewObject("Token"))],
                ),
                If(
                    IsInstance(Name("x"), "Animal"),
                    [Return(Literal("animal"))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_type_of_returns_type_object_variant_fact(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(
            classes=(ClassDef(name="Dog"), ClassDef(name="Cat")),
        ).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", NewObject("Dog"))],
                    [Assign("x", NewObject("Cat"))],
                ),
                Return(TypeOf(Name("x"))),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_value.type_set.member_names(), frozenset({"type[Cat]", "type[Dog]"}))

    def test_type_of_ref_uses_annotation_surface(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", Literal(1)),
                VarDecl("p", RefOf(Name("value"))),
                Return(TypeOf(Name("p"))),
            ]
        )

        self.assertEqual(result.return_type, "type[int64]")

    def test_type_of_cref_uses_annotation_surface(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", Literal("item")),
                VarDecl("p", RefOf(Name("value"), kind="cref")),
                Return(TypeOf(Name("p"))),
            ]
        )

        self.assertEqual(result.return_type, "type[str]")

    def test_type_of_vref_uses_runtime_target_type_when_known(self):
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("dog", NewObject("Dog")),
                VarDecl("animal", RefOf(Name("dog"), kind="vref"), annotation="vref[Animal]"),
                Return(TypeOf(Name("animal"))),
            ]
        )

        self.assertEqual(result.return_type, "type[Dog]")

    def test_isinstance_ref_uses_annotation_surface(self):
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("dog", NewObject("Dog")),
                VarDecl("p", RefOf(Name("dog"))),
                If(
                    IsInstance(Name("p"), "Animal"),
                    [Return(Literal("animal"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_isinstance_cref_uses_annotation_surface(self):
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("dog", NewObject("Dog")),
                VarDecl("p", RefOf(Name("dog"), kind="cref")),
                If(
                    IsInstance(Name("p"), "Animal"),
                    [Return(Literal("animal"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_isinstance_vref_uses_runtime_target_type_when_known(self):
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
                ClassDef(name="Cat", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("dog", NewObject("Dog")),
                VarDecl("animal", RefOf(Name("dog"), kind="vref"), annotation="vref[Animal]"),
                If(
                    IsInstance(Name("animal"), "Dog"),
                    [Return(Literal("dog"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_type_literal_returns_single_type_object(self):
        result = TypeFlowEngine(classes=(ClassDef(name="Dog"),)).analyze_cfg(
            [Return(TypeLiteral("Dog"))]
        )

        self.assertEqual(result.return_type, "type[Dog]")

    def test_type_object_variable_call_constructs_known_class(self):
        result = TypeFlowEngine(classes=(ClassDef(name="Dog"),)).analyze_cfg(
            [
                VarDecl("ctor", TypeLiteral("Dog"), annotation="type[Dog]"),
                Return(Call("ctor")),
            ]
        )

        self.assertEqual(result.return_type, "Dog")

    def test_type_object_storage_coerces_bare_generic_class_to_closed_surface(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "T"),),
            methods=(
                FunctionDef(
                    "__init__",
                    params=(FunctionParam("self", "Box"), FunctionParam("value", "T")),
                    body=(),
                ),
            ),
            type_params=("T",),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("ctor", TypeLiteral("Box"), annotation="type[Box__int64]"),
                Return(FieldAccess(Call("ctor", (Literal(42),)), "value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_imported_type_object_interface_bound_constructs_actual_class(self):
        readable = InterfaceDef(name="Readable", module="lib")
        dog = ClassDef(name="Dog", module="lib", implements=("Readable",))
        lib = ModuleDef(name="lib")
        app = ModuleDef(name="app", imports=("lib",))

        result = TypeFlowEngine(classes=(dog,), interfaces=(readable,), modules=(lib, app)).analyze_module(
            "app",
            [
                VarDecl("ctor", TypeLiteral("lib.Dog"), annotation="type[lib.Readable]"),
                Return(Call("ctor")),
            ],
        )

        self.assertEqual(result.return_type, "lib.Dog")

    def test_type_object_variable_call_joins_possible_actual_classes(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
                ClassDef(name="Cat", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("ctor", annotation="type[Animal]"),
                If(
                    Name("cond"),
                    [Assign("ctor", TypeLiteral("Dog"))],
                    [Assign("ctor", TypeLiteral("Cat"))],
                ),
                Return(Call("ctor")),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[Cat, Dog]")

    def test_type_object_variable_call_constructs_primitive_zero_value(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("ctor", TypeLiteral("int64"), annotation="type[int64]"),
                Return(Call("ctor")),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertEqual(result.return_value.const_value, 0)

    def test_type_object_variable_call_rejects_non_constructible_type_object(self):
        with self.assertRaisesRegex(TypeFlowError, "non-constructible type object"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("ctor", TypeLiteral("list[int64]"), annotation="type[list[int64]]"),
                    Return(Call("ctor")),
                ]
            )

    def test_type_is_narrows_to_exact_runtime_type_without_subclasses(self):
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(
            classes=(
                ClassDef(name="Animal"),
                ClassDef(name="Dog", bases=("Animal",)),
                ClassDef(name="Cat", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", NewObject("Dog"))],
                    [Assign("x", NewObject("Cat"))],
                ),
                If(
                    TypeIs(Name("x"), "Animal"),
                    [Return(Literal("animal"))],
                    [Return(Name("x"))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[Cat, Dog]")

    def test_hasattr_narrows_variant_by_class_surface(self):
        dog = ClassDef(
            name="Dog",
            methods=(
                FunctionDef(
                    name="bark",
                    params=(FunctionParam("self", "Dog"),),
                    body=(Return(Literal("woof")),),
                    return_annotation="str",
                ),
            ),
        )
        token = ClassDef(name="Token")
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        result = TypeFlowEngine(classes=(dog, token)).analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", NewObject("Dog"))],
                    [Assign("x", NewObject("Token"))],
                ),
                If(
                    HasAttr(Name("x"), "bark"),
                    [Return(MethodCall(Name("x"), "bark"))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_hasattr_ref_uses_annotation_surface(self):
        result = TypeFlowEngine(
            classes=(
                ClassDef(
                    name="Animal",
                    methods=(
                        FunctionDef(
                            name="speak",
                            params=(FunctionParam("self", "Animal"),),
                            body=(Return(Literal("sound")),),
                            return_annotation="str",
                        ),
                    ),
                ),
                ClassDef(name="Dog", bases=("Animal",)),
            )
        ).analyze_cfg(
            [
                VarDecl("dog", NewObject("Dog")),
                VarDecl("p", RefOf(Name("dog"))),
                If(
                    HasAttr(Name("p"), "speak"),
                    [Return(Literal("yes"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_hasattr_cref_uses_annotation_surface(self):
        result = TypeFlowEngine(
            classes=(
                ClassDef(
                    name="Box",
                    fields=(FieldDef("value", "int64"),),
                ),
            )
        ).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("p", RefOf(Name("box"), kind="cref")),
                If(
                    HasAttr(Name("p"), "value"),
                    [Return(Literal("field"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_hasattr_vref_uses_declared_surface_not_runtime_target(self):
        dog = ClassDef(
            name="Dog",
            bases=("Animal",),
            methods=(
                FunctionDef(
                    name="bark",
                    params=(FunctionParam("self", "Dog"),),
                    body=(Return(Literal("woof")),),
                    return_annotation="str",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(ClassDef(name="Animal"), dog)).analyze_cfg(
            [
                VarDecl("dog", NewObject("Dog")),
                VarDecl("animal", RefOf(Name("dog"), kind="vref"), annotation="vref[Animal]"),
                If(
                    HasAttr(Name("animal"), "bark"),
                    [Return(Literal("bad"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_hasattr_ref_variant_surface_can_remain_unknown(self):
        dog = ClassDef(
            name="Dog",
            methods=(
                FunctionDef(
                    name="bark",
                    params=(FunctionParam("self", "Dog"),),
                    body=(Return(Literal("woof")),),
                    return_annotation="str",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(dog, ClassDef(name="Token"))).analyze_cfg(
            [
                If(
                    HasAttr(Name("p"), "bark"),
                    [Return(Literal("maybe"))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=TypeEnv().assign(
                "p",
                AbstractValue.of_type("ref[variant[Dog, Token]]"),
                declared_type="ref[variant[Dog, Token]]",
                storage_type="ref[variant[Dog, Token]]",
            ),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_hasattr_uses_interface_surface(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        result = TypeFlowEngine(interfaces=(readable,)).analyze_cfg(
            [
                If(
                    HasAttr(Name("x"), "read"),
                    [Return(Name("x"))],
                    [Return(Literal(0))],
                ),
            ],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(TypeSet.of("Readable", "int64"), storage_type="variant[Readable, int64]"),
                declared_type="variant[Readable, int64]",
                storage_type="variant[Readable, int64]",
            ),
        )

        self.assertEqual(result.return_value.type_set.member_names(), frozenset({"Readable", "int64"}))

    def test_cyclic_class_inheritance_is_rejected(self):
        with self.assertRaisesRegex(TypeFlowError, "cyclic class inheritance"):
            TypeFlowEngine(
                classes=(
                    ClassDef(name="A", bases=("B",)),
                    ClassDef(name="B", bases=("A",)),
                )
            )

    def test_subclass_inherits_interface_implementation(self):
        readable = InterfaceDef(
            name="Readable",
            methods=(FunctionDef(name="read", params=(FunctionParam("self", "Readable"),), body=(), return_annotation="str"),),
        )
        base = ClassDef(
            name="BaseReader",
            implements=("Readable",),
            methods=(
                FunctionDef(
                    name="read",
                    params=(FunctionParam("self", "BaseReader"),),
                    body=(Return(Literal("base")),),
                    return_annotation="str",
                ),
            ),
        )
        child = ClassDef(name="ChildReader", bases=("BaseReader",))
        result = TypeFlowEngine(classes=(base, child), interfaces=(readable,)).analyze_cfg(
            [
                VarDecl("r", NewObject("ChildReader"), annotation="Readable"),
                Return(MethodCall(Name("r"), "read")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_lambda_callable_invocation_infers_return_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl(
                    "f",
                    LambdaExpr(
                        params=(FunctionParam("x", "int64"),),
                        body=(Return(BinOp("+", Name("x"), Literal(1))),),
                        return_annotation="int64",
                    ),
                ),
                Return(Invoke(Name("f"), (Literal(41),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_lambda_closure_captures_outer_environment(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("base", Literal(10)),
                VarDecl(
                    "f",
                    LambdaExpr(
                        params=(FunctionParam("x", "int64"),),
                        body=(Return(BinOp("+", Name("x"), Name("base"))),),
                        return_annotation="int64",
                    ),
                ),
                Return(Invoke(Name("f"), (Literal(5),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_local_function_closure_captures_outer_environment(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("base", Literal(10)),
                VarDecl(
                    "f",
                    LocalFunctionExpr(
                        name="add_base",
                        params=(FunctionParam("x", "int64"),),
                        body=(Return(BinOp("+", Name("x"), Name("base"))),),
                        return_annotation="int64",
                    ),
                ),
                Return(Invoke(Name("f"), (Literal(5),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_local_function_nonlocal_assignment_updates_outer_binding(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0), annotation="variant[int64, str]"),
                VarDecl(
                    "set_x",
                    LocalFunctionExpr(
                        name="set_x",
                        params=(),
                        body=(
                            NonlocalDecl(("x",)),
                            Assign("x", Literal("updated")),
                            Return(Literal(None)),
                        ),
                        return_annotation="NoneType",
                    ),
                ),
                ExprStmt(Invoke(Name("set_x"))),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_local_function_self_recursion_reaches_fixed_point(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl(
                    "countdown",
                    LocalFunctionExpr(
                        name="countdown",
                        params=(FunctionParam("n", "int64"),),
                        body=(
                            If(
                                BinOp("==", Name("n"), Literal(0)),
                                [Return(Literal("done"))],
                                [
                                    Return(
                                        Invoke(
                                            Name("countdown"),
                                            (BinOp("-", Name("n"), Literal(1)),),
                                        )
                                    )
                                ],
                            ),
                        ),
                        return_annotation="str",
                    ),
                ),
                Return(Invoke(Name("countdown"), (Literal(3),))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_lambda_capture_blocks_move_until_callable_binding_reassigned(self):
        box = ClassDef(name="Box")

        with self.assertRaisesRegex(TypeFlowError, "cannot move binding 'box' while captured by f"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl(
                        "f",
                        LambdaExpr(
                            params=(),
                            body=(Return(Name("box")),),
                            return_annotation="Box",
                        ),
                    ),
                    VarDecl("owned", Move(Name("box"))),
                ]
            )

        unrelated = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl(
                    "f",
                    LambdaExpr(
                        params=(),
                        body=(Return(Literal(None)),),
                        return_annotation="NoneType",
                    ),
                ),
                VarDecl("owned", Move(Name("box"))),
            ]
        )
        self.assertTrue(unrelated.env.lookup("box").moved)
        self.assertTrue(unrelated.env.unique_owned_object_ids("owned"))

        reassigned = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl(
                    "f",
                    LambdaExpr(
                        params=(),
                        body=(Return(Name("box")),),
                        return_annotation="Box",
                    ),
                ),
                Assign(
                    "f",
                    LambdaExpr(
                        params=(),
                        body=(Return(Literal(None)),),
                        return_annotation="NoneType",
                    ),
                ),
                VarDecl("owned", Move(Name("box"))),
            ]
        )
        self.assertTrue(reassigned.env.lookup("box").moved)
        self.assertTrue(reassigned.env.unique_owned_object_ids("owned"))

    def test_nested_lambda_capture_blocks_move(self):
        box = ClassDef(name="Box")

        with self.assertRaisesRegex(TypeFlowError, "cannot move binding 'box' while captured by f"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl(
                        "f",
                        LambdaExpr(
                            params=(),
                            body=(
                                Return(
                                    LambdaExpr(
                                        params=(),
                                        body=(Return(Name("box")),),
                                        return_annotation="Box",
                                    )
                                ),
                            ),
                            return_annotation="callable[[], Box]",
                        ),
                    ),
                    VarDecl("owned", Move(Name("box"))),
                ]
            )

    def test_lambda_capture_blocks_consume_effect(self):
        box = ClassDef(name="Box")
        consume = FunctionDef(
            name="consume",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(consumes_params=frozenset({0})),
        )

        with self.assertRaisesRegex(TypeFlowError, "cannot consume binding 'box' while captured by f"):
            TypeFlowEngine(classes=(box,), functions=(consume,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl(
                        "f",
                        LambdaExpr(
                            params=(),
                            body=(Return(Name("box")),),
                            return_annotation="Box",
                        ),
                    ),
                    ExprStmt(Call("consume", (Name("box"),))),
                ]
            )

    def test_lambda_capture_of_ref_target_blocks_move_after_ref_reassign(self):
        box = ClassDef(name="Box")

        with self.assertRaisesRegex(TypeFlowError, "cannot move binding 'box' while captured by f"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("other", NewObject("Box")),
                    VarDecl("p", RefOf(Name("box"))),
                    VarDecl(
                        "f",
                        LambdaExpr(
                            params=(),
                            body=(Return(Deref(Name("p"))),),
                            return_annotation="Box",
                        ),
                    ),
                    Assign("p", RefOf(Name("other"))),
                    VarDecl("owned", Move(Name("box"))),
                ]
            )

    def test_lambda_nonlocal_assignment_updates_outer_binding(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(0), annotation="variant[int64, str]"),
                VarDecl(
                    "f",
                    LambdaExpr(
                        params=(),
                        body=(
                            NonlocalDecl(("x",)),
                            Assign("x", Literal("updated")),
                            Return(Literal(None)),
                        ),
                        return_annotation="NoneType",
                    ),
                ),
                ExprStmt(Invoke(Name("f"))),
                Return(Name("x")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_lambda_nonlocal_assignment_materializes_parameter_alias(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("slot", NewObject("Box")),
                VarDecl(
                    "store",
                    LambdaExpr(
                        params=(FunctionParam("item", "Box"),),
                        body=(
                            NonlocalDecl(("slot",)),
                            Assign("slot", Name("item")),
                            Return(Literal(None)),
                        ),
                        return_annotation="NoneType",
                    ),
                ),
                ExprStmt(Invoke(Name("store"), (Name("box"),))),
                FieldAssign(Name("slot"), "value", Literal("changed")),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_lambda_returning_parameter_preserves_alias_identity(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl(
                    "identity",
                    LambdaExpr(
                        params=(FunctionParam("item", "Box"),),
                        body=(Return(Name("item")),),
                        return_annotation="Box",
                    ),
                ),
                VarDecl("alias", Invoke(Name("identity"), (Name("box"),))),
                FieldAssign(Name("alias"), "value", Literal("changed")),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_escaping_lambda_marks_captured_object_escaped(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        statements = [
            VarDecl("box", NewObject("Box")),
            FieldAssign(Name("box"), "value", Literal(1)),
            VarDecl(
                "f",
                LambdaExpr(
                    params=(),
                    body=(Return(Name("box")),),
                    return_annotation="Box",
                ),
            ),
            Escape(Name("f")),
        ]
        env_result = TypeFlowEngine(classes=(box,)).analyze_cfg(statements)
        return_result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [*statements, Return(FieldAccess(Name("box"), "value"))]
        )

        self.assertTrue(env_result.env.lookup("box").escaped)
        self.assertEqual(return_result.return_type, "variant[int64, str]")

    def test_escaping_lambda_does_not_escape_uncaptured_object(self):
        box = ClassDef(name="Box")
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("other", NewObject("Box")),
                VarDecl(
                    "f",
                    LambdaExpr(
                        params=(),
                        body=(Return(Name("box")),),
                        return_annotation="Box",
                    ),
                ),
                Escape(Name("f")),
            ]
        )

        self.assertTrue(result.env.lookup("box").escaped)
        self.assertFalse(result.env.lookup("other").escaped)

    def test_escaping_lambda_marks_captured_ref_target_escaped(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        statements = [
            VarDecl("box", NewObject("Box")),
            FieldAssign(Name("box"), "value", Literal(1)),
            VarDecl("p", RefOf(Name("box"))),
            VarDecl(
                "f",
                LambdaExpr(
                    params=(),
                    body=(Return(Deref(Name("p"))),),
                    return_annotation="Box",
                ),
            ),
            Escape(Name("f")),
        ]
        env_result = TypeFlowEngine(classes=(box,)).analyze_cfg(statements)
        return_result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [*statements, Return(FieldAccess(Name("box"), "value"))]
        )

        self.assertTrue(env_result.env.lookup("box").escaped)
        self.assertEqual(return_result.return_type, "variant[int64, str]")

    def test_lambda_argument_type_is_checked(self):
        with self.assertRaisesRegex(TypeFlowError, "does not accept argument"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl(
                        "f",
                        LambdaExpr(
                            params=(FunctionParam("x", "int64"),),
                            body=(Return(Name("x")),),
                            return_annotation="int64",
                        ),
                    ),
                    Return(Invoke(Name("f"), (Literal("bad"),))),
                ]
            )

    def test_callable_annotation_invocation_uses_declared_return_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [Return(Invoke(Name("f"), (Literal(1),)))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type("callable[[int64], str]"),
                declared_type="callable[[int64], str]",
                storage_type="callable[[int64], str]",
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_callable_annotation_autobinds_lvalue_to_cref_param(self):
        callable_type = "callable[[cref[int64]], str]"
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Invoke(Name("f"), (Name("x"),))),
            ],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "str")

    def test_callable_annotation_autobinds_lvalue_to_generic_cref_param(self):
        callable_type = "callable[[cref[T]], T]"
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Invoke(Name("f"), (Name("x"),))),
            ],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "int64")

    def test_callable_annotation_rejects_non_lvalue_for_cref_param(self):
        callable_type = "callable[[cref[int64]], str]"
        with self.assertRaisesRegex(TypeFlowError, "callable invoke is not valid"):
            TypeFlowEngine().analyze_cfg(
                [Return(Invoke(Name("f"), (Literal(1),)))],
                initial_env=TypeEnv().assign(
                    "f",
                    AbstractValue.of_type(callable_type),
                    declared_type=callable_type,
                    storage_type=callable_type,
                ),
            )

    def test_callable_union_invocation_selects_matching_signature(self):
        callable_type = "callable[[int64], str] | callable[[str], int64]"
        result = TypeFlowEngine().analyze_cfg(
            [Return(Invoke(Name("f"), (Literal("s"),)))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "int64")

    def test_callable_union_invocation_joins_variant_argument_results(self):
        callable_type = "callable[[int64], str] | callable[[str], int64]"
        env = TypeEnv().assign("cond", AbstractValue.of_type("bool"))
        setup = TypeEnv().assign(
            "f",
            AbstractValue.of_type(callable_type),
            declared_type=callable_type,
            storage_type=callable_type,
        )
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x"),
                If(
                    Name("cond"),
                    [Assign("x", Literal(1))],
                    [Assign("x", Literal("s"))],
                ),
                Return(Invoke(Name("f"), (Name("x"),))),
            ],
            initial_env=env.overlay(setup),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_generic_callable_annotation_returns_bound_argument_type(self):
        callable_type = "callable[[T], T]"
        result = TypeFlowEngine().analyze_cfg(
            [Return(Invoke(Name("f"), (Literal(1),)))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "int64")

    def test_generic_callable_annotation_joins_multiple_same_type_parameter_arguments(self):
        callable_type = "callable[[T, T], T]"
        result = TypeFlowEngine().analyze_cfg(
            [Return(Invoke(Name("f"), (Literal(1), Literal("s"))))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_generic_callable_annotation_binds_nested_list_element_type(self):
        callable_type = "callable[[list[T]], T]"
        result = TypeFlowEngine().analyze_cfg(
            [Return(Invoke(Name("f"), (ListLiteral((Literal(1),)),)))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "int64")

    def test_generic_callable_annotation_binds_nested_dict_value_type(self):
        callable_type = "callable[[dict[K, V]], V]"
        result = TypeFlowEngine().analyze_cfg(
            [Return(Invoke(Name("f"), (DictLiteral(((Literal("a"), Literal(1)),)),)))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "int64")

    def test_callable_class_name_is_not_treated_as_generic_parameter(self):
        box = ClassDef(name="Box")
        callable_type = "callable[[Box], Box]"

        with self.assertRaisesRegex(TypeFlowError, "callable invoke is not valid"):
            TypeFlowEngine(classes=(box,)).analyze_cfg(
                [Return(Invoke(Name("f"), (Literal(1),)))],
                initial_env=TypeEnv().assign(
                    "f",
                    AbstractValue.of_type(callable_type),
                    declared_type=callable_type,
                    storage_type=callable_type,
                ),
            )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [Return(Invoke(Name("f"), (NewObject("Box"),)))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "Box")

    def test_higher_rank_callable_parameter_instantiates_per_invoke(self):
        poly = "callable[[T], T]"
        use_poly = FunctionDef(
            name="use_poly",
            params=(FunctionParam("f", poly),),
            body=(
                Return(
                    TupleLiteral(
                        (
                            Invoke(Name("f"), (Literal(1),)),
                            Invoke(Name("f"), (Literal("s"),)),
                        )
                    )
                ),
            ),
        )

        result = TypeFlowEngine(functions=(use_poly,)).analyze_cfg(
            [Return(Call("use_poly", (Name("f"),)))],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(poly),
                declared_type=poly,
                storage_type=poly,
            ),
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_concrete_callable_is_not_assignable_to_generic_callable_parameter(self):
        poly = "callable[[T], T]"
        concrete = "callable[[int64], int64]"
        use_poly = FunctionDef(
            name="use_poly",
            params=(FunctionParam("f", poly),),
            body=(Return(Invoke(Name("f"), (Literal("s"),))),),
        )

        with self.assertRaisesRegex(TypeFlowError, "no overload"):
            TypeFlowEngine(functions=(use_poly,)).analyze_cfg(
                [Return(Call("use_poly", (Name("f"),)))],
                initial_env=TypeEnv().assign(
                    "f",
                    AbstractValue.of_type(concrete),
                    declared_type=concrete,
                    storage_type=concrete,
                ),
            )

    def test_callable_effect_annotation_mutates_argument(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        callable_type = "callable[[Box], NoneType, effects[mutates=0]]"
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                ExprStmt(Invoke(Name("f"), (Name("box"),))),
                Return(FieldAccess(Name("box"), "value")),
            ],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_callable_effect_annotation_escapes_argument(self):
        box = ClassDef(name="Box")
        callable_type = "callable[[Box], NoneType, effects[escapes=0]]"
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(Invoke(Name("f"), (Name("box"),))),
            ],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertTrue(result.env.lookup("box").escaped)

    def test_callable_effect_annotation_consumes_argument(self):
        box = ClassDef(name="Box")
        callable_type = "callable[[Box], NoneType, effects[consumes=0]]"
        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(Invoke(Name("f"), (Name("box"),))),
            ],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertTrue(result.env.lookup("box").moved)

    def test_callable_effect_annotation_round_trips_canonically(self):
        callable_type = "callable[[Box], NoneType, effects[escapes=1|0;consumes=0;mutates=0]]"
        result = TypeFlowEngine().analyze_cfg(
            [],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(
            result.env.lookup("f").storage_type,
            "callable[[Box], NoneType, effects[mutates=0;escapes=0|1;consumes=0]]",
        )

    def test_callable_stop_iteration_effect_annotation_round_trips_canonically(self):
        callable_type = "callable[[], NoneType, effects[raises=StopIteration]]"
        result = TypeFlowEngine().analyze_cfg(
            [],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(callable_type),
                declared_type=callable_type,
                storage_type=callable_type,
            ),
        )

        self.assertEqual(result.env.lookup("f").storage_type, callable_type)

    def test_callable_effect_assignability_rejects_stronger_actual_effects(self):
        effectful = "callable[[Box], NoneType, effects[mutates=0]]"
        pure = "callable[[Box], NoneType]"
        with self.assertRaisesRegex(TypeFlowError, "cannot assign"):
            TypeFlowEngine().analyze_cfg(
                [VarDecl("g", Name("f"), annotation=pure)],
                initial_env=TypeEnv().assign(
                    "f",
                    AbstractValue.of_type(effectful),
                    declared_type=effectful,
                    storage_type=effectful,
                ),
            )

    def test_callable_stop_iteration_effect_assignability_requires_allowed_effect(self):
        raising = "callable[[], NoneType, effects[raises=StopIteration]]"
        pure = "callable[[], NoneType]"
        with self.assertRaisesRegex(TypeFlowError, "cannot assign"):
            TypeFlowEngine().analyze_cfg(
                [VarDecl("g", Name("f"), annotation=pure)],
                initial_env=TypeEnv().assign(
                    "f",
                    AbstractValue.of_type(raising),
                    declared_type=raising,
                    storage_type=raising,
                ),
            )

        result = TypeFlowEngine().analyze_cfg(
            [VarDecl("g", Name("f"), annotation=raising)],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(raising),
                declared_type=raising,
                storage_type=raising,
            ),
        )
        self.assertEqual(result.env.lookup("g").storage_type, raising)

    def test_callable_effect_assignability_accepts_allowed_effect_subset(self):
        actual = "callable[[Box], NoneType, effects[mutates=0;consumes=0]]"
        expected = "callable[[Box], NoneType, effects[mutates=0;escapes=0;consumes=0]]"
        result = TypeFlowEngine().analyze_cfg(
            [VarDecl("g", Name("f"), annotation=expected)],
            initial_env=TypeEnv().assign(
                "f",
                AbstractValue.of_type(actual),
                declared_type=actual,
                storage_type=actual,
            ),
        )

        self.assertEqual(result.env.lookup("g").storage_type, expected)

    def test_callable_union_assignability_rejects_incompatible_effect_candidate(self):
        mutating = "callable[[Box], NoneType, effects[mutates=0]]"
        escaping = "callable[[Box], NoneType, effects[escapes=0]]"
        expected = "callable[[Box], NoneType, effects[mutates=0]]"
        union_type = f"{mutating} | {escaping}"

        with self.assertRaisesRegex(TypeFlowError, "cannot assign"):
            TypeFlowEngine().analyze_cfg(
                [VarDecl("g", Name("f"), annotation=expected)],
                initial_env=TypeEnv().assign(
                    "f",
                    AbstractValue.of_type(union_type),
                    declared_type=union_type,
                    storage_type=union_type,
                ),
            )

    def test_lowering_validation_reports_unresolved_unknown_diagnostic_by_default(self):
        result = TypeFlowEngine().analyze_cfg(
            [],
            initial_env=TypeEnv().assign("x", AbstractValue.unknown(origin="external")),
        )

        self.assertTrue(result.lowering_issues())
        self.assertIn("lowering validation", result.diagnostics[0])

    def test_lowering_validation_can_be_enforced_by_policy(self):
        with self.assertRaisesRegex(TypeFlowError, "not ready for lowering"):
            TypeFlowEngine(
                policy=TypeFlowPolicy(validate_lowering_ready=True)
            ).analyze_cfg(
                [],
                initial_env=TypeEnv().assign("x", AbstractValue.unknown(origin="external")),
            )

    def test_result_validate_for_lowering_raises_for_unresolved_unknown(self):
        result = TypeFlowEngine().analyze_cfg(
            [],
            initial_env=TypeEnv().assign("x", AbstractValue.unknown(origin="external")),
        )

        with self.assertRaisesRegex(TypeFlowError, "not ready for lowering"):
            result.validate_for_lowering()

    def test_lowering_validation_reports_moved_and_deleted_bindings(self):
        box = ClassDef(name="Box")
        moved = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("owned", Move(Name("box"))),
            ]
        )
        deleted = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("p", RefOf(Name("box"))),
                Del(Name("p")),
            ]
        )

        self.assertIn(
            ("box", "binding has been moved"),
            [(issue.subject, issue.message) for issue in moved.lowering_issues()],
        )
        self.assertIn(
            ("p", "binding is deleted"),
            [(issue.subject, issue.message) for issue in deleted.lowering_issues()],
        )

    def test_lowering_validation_reports_returned_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(RefOf(Name("x"))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            issues,
        )
        self.assertTrue(
            any("return: value may outlive local reference/capture target(s): x" in item for item in result.diagnostics)
        )

    def test_lowering_validation_reports_returned_object_field_ref_to_local_lifetime(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "slot", RefOf(Name("x"))),
                Return(Name("holder")),
            ]
        )

        self.assertEqual(result.return_type, "Holder")
        self.assertIn(
            ("return.slot", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_returned_nested_object_field_ref_to_local_lifetime(self):
        inner = ClassDef(name="Inner", fields=(FieldDef("slot", "ref[int64]"),))
        outer = ClassDef(name="Outer", fields=(FieldDef("inner", "Inner"),))
        result = TypeFlowEngine(classes=(inner, outer)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("inner", NewObject("Inner")),
                FieldAssign(Name("inner"), "slot", RefOf(Name("x"))),
                VarDecl("outer", NewObject("Outer")),
                FieldAssign(Name("outer"), "inner", Name("inner")),
                Return(Name("outer")),
            ]
        )

        self.assertEqual(result.return_type, "Outer")
        self.assertIn(
            ("return.inner.slot", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_container_literal_preserves_nested_object_field_lifetime_after_field_facts_escape(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "slot", RefOf(Name("x"))),
                VarDecl("items", ListLiteral((Name("holder"),))),
                Escape(Name("holder")),
                Return(Name("items")),
            ]
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_static_container_literals_preserve_nested_object_field_lifetimes(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "slot", RefOf(Name("x"))),
                VarDecl("items", TupleLiteral((Name("holder"),))),
                VarDecl("arr", ArrayLiteral("Holder", (Name("holder"),), 1)),
                VarDecl("mapping", DictLiteral(((Literal("slot"), Name("holder")),))),
                VarDecl("set_items", SetLiteral((Name("holder"),))),
                Escape(Name("holder")),
                Return(TupleLiteral((Name("items"), Name("arr"), Name("mapping"), Name("set_items")))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[1]", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[2]", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[3]", "value may outlive local reference/capture target(s): x"), issues)

    def test_lowering_validation_reports_returned_list_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(ListLiteral((RefOf(Name("x")),))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)

    def test_lowering_validation_reports_returned_dict_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(DictLiteral(((Literal("slot"), RefOf(Name("x"))),))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return['slot']", "value may outlive local reference/capture target(s): x"), issues)

    def test_lowering_validation_does_not_report_dict_keys_view_value_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(MethodCall(DictLiteral(((Literal("slot"), RefOf(Name("x"))),)), "keys")),
            ]
        )

        self.assertEqual(result.return_type, "dict_keys[str]")
        self.assertFalse(
            any("outlive local reference/capture target" in issue.message for issue in result.lowering_issues())
        )

    def test_lowering_validation_reports_dict_values_view_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(MethodCall(DictLiteral(((Literal("slot"), RefOf(Name("x"))),)), "values")),
            ]
        )

        self.assertIn(
            ("return['slot']", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_dict_items_view_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(MethodCall(DictLiteral(((Literal("slot"), RefOf(Name("x"))),)), "items")),
            ]
        )

        self.assertIn(
            ("return['slot'][1]", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_returned_tuple_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(TupleLiteral((RefOf(Name("x")), Literal(2)))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)

    def test_tuple_static_index_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(IndexAccess(TupleLiteral((RefOf(Name("x")), Literal(2))), Literal(0))),
            ]
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_list_static_slice_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(IndexAccess(ListLiteral((Literal(0), RefOf(Name("x")))), SliceExpr(Literal(1), None))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)

    def test_tuple_static_slice_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(IndexAccess(TupleLiteral((Literal(0), RefOf(Name("x")))), SliceExpr(Literal(1), None))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)

    def test_for_loop_static_list_binding_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                For("item", ListLiteral((RefOf(Name("x")),)), [Return(Name("item"))]),
                Return(Literal(None)),
            ]
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_for_loop_static_enumerate_tuple_target_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                For(
                    ("index", "item"),
                    Call("enumerate", (ListLiteral((RefOf(Name("x")),)),)),
                    [Return(Name("item"))],
                ),
                Return(Literal(None)),
            ]
        )

        self.assertEqual(result.return_type, "ref[int64]")
        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_returned_static_iter_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Call("iter", (ListLiteral((RefOf(Name("x")),)),))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)

    def test_returned_static_enumerate_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Call("enumerate", (ListLiteral((RefOf(Name("x")),)),))),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0][1]", "value may outlive local reference/capture target(s): x"), issues)

    def test_escaped_static_iter_preserves_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("it", Call("iter", (ListLiteral((RefOf(Name("x")),)),))),
                Escape(Name("it")),
            ]
        )

        self.assertIn(
            ("it", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_set_binary_results_preserve_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", SetLiteral((RefOf(Name("x")),))),
                Return(
                    TupleLiteral(
                        (
                            MethodCall(Name("refs"), "union", (SetLiteral((RefOf(Name("x")),)),)),
                            MethodCall(Name("refs"), "intersection", (SetLiteral((RefOf(Name("x")),)),)),
                            MethodCall(Name("refs"), "difference", (SetLiteral((RefOf(Name("x")),)),)),
                        )
                    )
                ),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("return", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[0]", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[1]", "value may outlive local reference/capture target(s): x"), issues)
        self.assertIn(("return[2]", "value may outlive local reference/capture target(s): x"), issues)

    def test_pop_results_preserve_ref_to_local_lifetime(self):
        list_pop = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", ListLiteral((RefOf(Name("x")),))),
                Return(MethodCall(Name("refs"), "pop")),
            ]
        )
        set_pop = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", SetLiteral((RefOf(Name("x")),))),
                Return(MethodCall(Name("refs"), "pop")),
            ]
        )
        dynamic_list_pop = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", ListLiteral((RefOf(Name("x")), Literal(2)))),
                Return(MethodCall(Name("refs"), "pop", (Name("index"),))),
            ],
            initial_env=TypeEnv().assign("index", AbstractValue.of_type("int64")),
        )

        for result in (list_pop, set_pop, dynamic_list_pop):
            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_set_mutations_preserve_ref_to_local_lifetime(self):
        set_add = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", SetLiteral(()), annotation="set[ref[int64]]"),
                ExprStmt(MethodCall(Name("refs"), "add", (RefOf(Name("x")),))),
                Escape(Name("refs")),
            ]
        )
        set_update = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", SetLiteral(()), annotation="set[ref[int64]]"),
                ExprStmt(MethodCall(Name("refs"), "update", (SetLiteral((RefOf(Name("x")),)),))),
                Escape(Name("refs")),
            ]
        )

        for result in (set_add, set_update):
            self.assertIn(
                ("refs", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_unknown_container_mutation_pop_preserves_ref_to_local_lifetime(self):
        set_pop_after_add = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", SetLiteral(()), annotation="set[ref[int64]]"),
                ExprStmt(MethodCall(Name("refs"), "add", (RefOf(Name("x")),))),
                Return(MethodCall(Name("refs"), "pop")),
            ]
        )
        list_pop_after_dynamic_extend = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", ListLiteral(()), annotation="list[ref[int64]]"),
                ExprStmt(MethodCall(Name("refs"), "extend", (Name("source"),))),
                Return(MethodCall(Name("refs"), "pop")),
            ],
            initial_env=TypeEnv().assign(
                "source",
                AbstractValue.of_type("list[ref[int64]]", local_ref_targets=frozenset({"x"})),
            ),
        )

        for result in (set_pop_after_add, list_pop_after_dynamic_extend):
            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_dynamic_container_writes_preserve_ref_to_local_lifetime(self):
        cases = [
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                    Escape(Name("refs")),
                ],
                TypeEnv().assign("key", AbstractValue.of_type("str")),
                "refs",
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    ExprStmt(MethodCall(Name("refs"), "update", (Name("source"),))),
                    Escape(Name("refs")),
                ],
                TypeEnv().assign(
                    "source",
                    AbstractValue.of_type("dict[str, ref[int64]]", local_ref_targets=frozenset({"x"})),
                ),
                "refs",
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    ExprStmt(MethodCall(Name("refs"), "setdefault", (Name("key"), RefOf(Name("x"))))),
                    Escape(Name("refs")),
                ],
                TypeEnv().assign("key", AbstractValue.of_type("str")),
                "refs",
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", ListLiteral(()), annotation="list[ref[int64]]"),
                    ExprStmt(MethodCall(Name("refs"), "insert", (Name("index"), RefOf(Name("x"))))),
                    Escape(Name("refs")),
                ],
                TypeEnv().assign("index", AbstractValue.of_type("int64")),
                "refs",
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", ListLiteral(()), annotation="list[ref[int64]]"),
                    IndexAssign(Name("refs"), SliceExpr(None, None), Name("source")),
                    Escape(Name("refs")),
                ],
                TypeEnv().assign(
                    "source",
                    AbstractValue.of_type("list[ref[int64]]", local_ref_targets=frozenset({"x"})),
                ),
                "refs",
            ),
        ]

        for statements, initial_env, subject in cases:
            result = TypeFlowEngine().analyze_cfg(statements, initial_env=initial_env)
            self.assertIn(
                (subject, "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_dynamic_dict_value_reads_preserve_receiver_lifetime(self):
        cases = (
            Return(MethodCall(Name("refs"), "get", (Literal("slot"),))),
            Return(MethodCall(Name("refs"), "pop", (Literal("slot"),))),
            Return(MethodCall(Name("refs"), "setdefault", (Literal("slot"), RefOf(Name("y"))))),
        )

        for return_stmt in cases:
            result = TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("y", Literal(2)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                    return_stmt,
                ],
                initial_env=TypeEnv().assign("key", AbstractValue.of_type("str")),
            )

            self.assertTrue(
                any(
                    issue.subject == "return"
                    and "value may outlive local reference/capture target(s):" in issue.message
                    and "x" in issue.message
                    for issue in result.lowering_issues()
                )
            )

    def test_dynamic_container_index_reads_preserve_receiver_lifetime(self):
        cases = (
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", ListLiteral(()), annotation="list[ref[int64]]"),
                    ExprStmt(MethodCall(Name("refs"), "insert", (Name("index"), RefOf(Name("x"))))),
                    Return(IndexAccess(Name("refs"), Name("read_index"))),
                ],
                TypeEnv()
                .assign("index", AbstractValue.of_type("int64"))
                .assign("read_index", AbstractValue.of_type("int64")),
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                    Return(IndexAccess(Name("refs"), Name("read_key"))),
                ],
                TypeEnv()
                .assign("key", AbstractValue.of_type("str"))
                .assign("read_key", AbstractValue.of_type("str")),
            ),
        )

        for statements, initial_env in cases:
            result = TypeFlowEngine().analyze_cfg(statements, initial_env=initial_env)

            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_dynamic_container_iteration_reads_preserve_receiver_lifetime(self):
        cases = (
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", ListLiteral(()), annotation="list[ref[int64]]"),
                    ExprStmt(MethodCall(Name("refs"), "insert", (Name("index"), RefOf(Name("x"))))),
                    For("item", Name("refs"), [Return(Name("item"))]),
                ],
                TypeEnv().assign("index", AbstractValue.of_type("int64")),
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                    For("item", MethodCall(Name("refs"), "values"), [Return(Name("item"))]),
                ],
                TypeEnv().assign("key", AbstractValue.of_type("str")),
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                    For("item", MethodCall(Name("refs"), "items"), [Return(Name("item"))]),
                ],
                TypeEnv().assign("key", AbstractValue.of_type("str")),
            ),
        )

        for statements, initial_env in cases:
            result = TypeFlowEngine().analyze_cfg(statements, initial_env=initial_env)

            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

        dict_keys = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                For("item", Name("refs"), [Return(Name("item"))]),
            ],
            initial_env=TypeEnv().assign("key", AbstractValue.of_type("str")),
        )

        self.assertEqual(dict_keys.return_type, "str")
        self.assertNotIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in dict_keys.lowering_issues()],
        )

    def test_dynamic_tuple_target_iteration_distributes_receiver_lifetime(self):
        positive_cases = (
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                    For(("key_item", "value_item"), MethodCall(Name("refs"), "items"), [Return(Name("value_item"))]),
                ],
                TypeEnv().assign("key", AbstractValue.of_type("str")),
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", ListLiteral(()), annotation="list[ref[int64]]"),
                    ExprStmt(MethodCall(Name("refs"), "insert", (Name("index"), RefOf(Name("x"))))),
                    For(("index_item", "value_item"), Call("enumerate", (Name("refs"),)), [Return(Name("value_item"))]),
                ],
                TypeEnv().assign("index", AbstractValue.of_type("int64")),
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("pairs", ListLiteral(()), annotation="list[tuple[ref[int64], str]]"),
                    ExprStmt(
                        MethodCall(
                            Name("pairs"),
                            "insert",
                            (Name("index"), TupleLiteral((RefOf(Name("x")), Literal("label")))),
                        )
                    ),
                    For(("value_item", "label"), Name("pairs"), [Return(Name("value_item"))]),
                ],
                TypeEnv().assign("index", AbstractValue.of_type("int64")),
            ),
        )

        for statements, initial_env in positive_cases:
            result = TypeFlowEngine().analyze_cfg(statements, initial_env=initial_env)

            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

        negative_cases = (
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                    IndexAssign(Name("refs"), Name("key"), RefOf(Name("x"))),
                    For(("key_item", "value_item"), MethodCall(Name("refs"), "items"), [Return(Name("key_item"))]),
                ],
                TypeEnv().assign("key", AbstractValue.of_type("str")),
                "str",
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("refs", ListLiteral(()), annotation="list[ref[int64]]"),
                    ExprStmt(MethodCall(Name("refs"), "insert", (Name("index"), RefOf(Name("x"))))),
                    For(("index_item", "value_item"), Call("enumerate", (Name("refs"),)), [Return(Name("index_item"))]),
                ],
                TypeEnv().assign("index", AbstractValue.of_type("int64")),
                "int64",
            ),
            (
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("pairs", ListLiteral(()), annotation="list[tuple[ref[int64], str]]"),
                    ExprStmt(
                        MethodCall(
                            Name("pairs"),
                            "insert",
                            (Name("index"), TupleLiteral((RefOf(Name("x")), Literal("label")))),
                        )
                    ),
                    For(("value_item", "label"), Name("pairs"), [Return(Name("label"))]),
                ],
                TypeEnv().assign("index", AbstractValue.of_type("int64")),
                "str",
            ),
        )

        for statements, initial_env, return_type in negative_cases:
            result = TypeFlowEngine().analyze_cfg(statements, initial_env=initial_env)

            self.assertEqual(result.return_type, return_type)
            self.assertNotIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_dynamic_tuple_assignment_distributes_receiver_lifetime(self):
        positive = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("pairs", ListLiteral(()), annotation="list[tuple[ref[int64], str]]"),
                ExprStmt(
                    MethodCall(
                        Name("pairs"),
                        "insert",
                        (Name("index"), TupleLiteral((RefOf(Name("x")), Literal("label")))),
                    )
                ),
                TupleAssign((Name("value_item"), Name("label")), IndexAccess(Name("pairs"), Name("read_index"))),
                Return(Name("value_item")),
            ],
            initial_env=TypeEnv()
            .assign("index", AbstractValue.of_type("int64"))
            .assign("read_index", AbstractValue.of_type("int64")),
        )
        negative = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("pairs", ListLiteral(()), annotation="list[tuple[ref[int64], str]]"),
                ExprStmt(
                    MethodCall(
                        Name("pairs"),
                        "insert",
                        (Name("index"), TupleLiteral((RefOf(Name("x")), Literal("label")))),
                    )
                ),
                TupleAssign((Name("value_item"), Name("label")), IndexAccess(Name("pairs"), Name("read_index"))),
                Return(Name("label")),
            ],
            initial_env=TypeEnv()
            .assign("index", AbstractValue.of_type("int64"))
            .assign("read_index", AbstractValue.of_type("int64")),
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in positive.lowering_issues()],
        )
        self.assertEqual(negative.return_type, "str")
        self.assertNotIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in negative.lowering_issues()],
        )

    def test_dynamic_tuple_match_binding_distributes_receiver_lifetime(self):
        def statements(return_name: str) -> list:
            return [
                VarDecl("x", Literal(1)),
                VarDecl("pairs", ListLiteral(()), annotation="list[tuple[ref[int64], str]]"),
                ExprStmt(
                    MethodCall(
                        Name("pairs"),
                        "insert",
                        (Name("index"), TupleLiteral((RefOf(Name("x")), Literal("label")))),
                    )
                ),
                Match(
                    IndexAccess(Name("pairs"), Name("read_index")),
                    cases=[
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("wildcard", bind_name="value_item"),
                                MatchPattern("wildcard", bind_name="label"),
                            ),
                            body=[Return(Name(return_name))],
                        )
                    ],
                ),
            ]

        initial_env = (
            TypeEnv()
            .assign("index", AbstractValue.of_type("int64"))
            .assign("read_index", AbstractValue.of_type("int64"))
        )
        positive = TypeFlowEngine().analyze_cfg(statements("value_item"), initial_env=initial_env)
        negative = TypeFlowEngine().analyze_cfg(statements("label"), initial_env=initial_env)

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in positive.lowering_issues()],
        )
        self.assertEqual(negative.return_type, "str")
        self.assertNotIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in negative.lowering_issues()],
        )

    def test_dynamic_tuple_match_rest_binding_preserves_receiver_lifetime(self):
        def statements(return_name: str) -> list:
            return [
                VarDecl("x", Literal(1)),
                VarDecl("pairs", ListLiteral(()), annotation="list[tuple[int64, ref[int64], bool]]"),
                ExprStmt(
                    MethodCall(
                        Name("pairs"),
                        "insert",
                        (Name("index"), TupleLiteral((Literal(1), RefOf(Name("x")), BoolLiteral(True)))),
                    )
                ),
                Match(
                    IndexAccess(Name("pairs"), Name("read_index")),
                    cases=[
                        MatchCase(
                            tuple_pattern=(
                                MatchPattern("type", type_name="int64", bind_name="head"),
                                MatchPattern("rest", bind_name="middle"),
                                MatchPattern("type", type_name="bool", bind_name="tail"),
                            ),
                            body=[Return(Name(return_name))],
                        )
                    ],
                ),
            ]

        initial_env = (
            TypeEnv()
            .assign("index", AbstractValue.of_type("int64"))
            .assign("read_index", AbstractValue.of_type("int64"))
        )
        positive = TypeFlowEngine().analyze_cfg(statements("middle"), initial_env=initial_env)
        negative = TypeFlowEngine().analyze_cfg(statements("head"), initial_env=initial_env)

        self.assertEqual(positive.return_type, "tuple[ref[int64]]")
        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in positive.lowering_issues()],
        )
        self.assertEqual(negative.return_type, "int64")
        self.assertNotIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in negative.lowering_issues()],
        )

    def test_class_pattern_field_binding_reads_nested_subject_field_facts(self):
        box = ClassDef("Box", fields=(FieldDef("value", "ref[int64]"),))
        holder = ClassDef("Holder", fields=(FieldDef("box", "Box"),))
        result = TypeFlowEngine(classes=(box, holder)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", RefOf(Name("x"))),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "box", Name("box")),
                Match(
                    FieldAccess(Name("holder"), "box"),
                    cases=[
                        MatchCase(
                            class_pattern=MatchPattern(
                                "class",
                                type_name="Box",
                                fields=(("value", MatchPattern("wildcard", bind_name="v")),),
                            ),
                            body=[Return(Name("v"))],
                        )
                    ],
                ),
            ]
        )

        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_summary_field_container_mutations_preserve_ref_lifetime(self):
        holder = ClassDef(
            name="Holder",
            fields=(
                FieldDef("items", "list[ref[int64]]"),
                FieldDef("mapping", "dict[str, ref[int64]]"),
                FieldDef("refs", "set[ref[int64]]"),
            ),
        )
        append_item = FunctionDef(
            name="append_item",
            params=(FunctionParam("holder", "Holder"), FunctionParam("value", "ref[int64]")),
            body=(
                ExprStmt(MethodCall(FieldAccess(Name("holder"), "items"), "append", (Name("value"),))),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        set_mapping = FunctionDef(
            name="set_mapping",
            params=(FunctionParam("holder", "Holder"), FunctionParam("value", "ref[int64]")),
            body=(
                IndexAssign(FieldAccess(Name("holder"), "mapping"), Literal("slot"), Name("value")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        add_ref = FunctionDef(
            name="add_ref",
            params=(FunctionParam("holder", "Holder"), FunctionParam("value", "ref[int64]")),
            body=(
                ExprStmt(MethodCall(FieldAccess(Name("holder"), "refs"), "add", (Name("value"),))),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        cases = (
            (
                (append_item,),
                VarDecl("container", ListLiteral(()), annotation="list[ref[int64]]"),
                FieldAssign(Name("holder"), "items", Name("container")),
                ExprStmt(Call("append_item", (Name("holder"), RefOf(Name("x"))))),
                Return(MethodCall(FieldAccess(Name("holder"), "items"), "pop")),
            ),
            (
                (set_mapping,),
                VarDecl("container", DictLiteral(()), annotation="dict[str, ref[int64]]"),
                FieldAssign(Name("holder"), "mapping", Name("container")),
                ExprStmt(Call("set_mapping", (Name("holder"), RefOf(Name("x"))))),
                Return(MethodCall(FieldAccess(Name("holder"), "mapping"), "get", (Literal("slot"),))),
            ),
            (
                (add_ref,),
                VarDecl("container", SetLiteral(()), annotation="set[ref[int64]]"),
                FieldAssign(Name("holder"), "refs", Name("container")),
                ExprStmt(Call("add_ref", (Name("holder"), RefOf(Name("x"))))),
                Return(MethodCall(FieldAccess(Name("holder"), "refs"), "pop")),
            ),
        )

        for functions, container_decl, field_assign, call_stmt, return_stmt in cases:
            result = TypeFlowEngine(classes=(holder,), functions=functions).analyze_cfg(
                [
                    VarDecl("holder", NewObject("Holder")),
                    container_decl,
                    field_assign,
                    VarDecl("x", Literal(1)),
                    call_stmt,
                    return_stmt,
                ]
            )

            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_lowering_validation_policy_rejects_returned_ref_to_local_lifetime(self):
        with self.assertRaisesRegex(TypeFlowError, "outlive local reference/capture target"):
            TypeFlowEngine(policy=TypeFlowPolicy(validate_lowering_ready=True)).analyze_cfg(
                [
                    VarDecl("x", Literal(1)),
                    Return(RefOf(Name("x"))),
                ]
            )

    def test_lowering_validation_allows_returned_ref_to_global(self):
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        result = TypeFlowEngine().analyze_cfg(
            [Return(RefOf(Name("g")))],
            initial_env=initial_env,
        )

        self.assertEqual(result.return_type, "ref[int64]")
        self.assertFalse(
            any("outlive local reference/capture target" in issue.message for issue in result.lowering_issues())
        )

    def test_lowering_validation_reports_returned_lambda_capture_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(
                    LambdaExpr(
                        params=(),
                        body=(Return(Name("x")),),
                        return_annotation="int64",
                    )
                ),
            ]
        )

        self.assertEqual(result.return_type, "callable[[], int64]")
        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_returned_local_function_capture_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(
                    LocalFunctionExpr(
                        name="read_x",
                        params=(),
                        body=(Return(Name("x")),),
                        return_annotation="int64",
                    )
                ),
            ]
        )

        self.assertEqual(result.return_type, "callable[[], int64]")
        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_returned_lambda_capture_of_local_ref(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("p", RefOf(Name("x"))),
                Return(
                    LambdaExpr(
                        params=(),
                        body=(Return(Deref(Name("p"))),),
                        return_annotation="int64",
                    )
                ),
            ]
        )

        self.assertEqual(result.return_type, "callable[[], int64]")
        self.assertIn(
            ("return", "value may outlive local reference/capture target(s): p, x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_allows_returned_lambda_capture_of_global(self):
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    LambdaExpr(
                        params=(),
                        body=(Return(Name("g")),),
                        return_annotation="int64",
                    )
                ),
            ],
            initial_env=initial_env,
        )

        self.assertEqual(result.return_type, "callable[[], int64]")
        self.assertFalse(
            any("outlive local reference/capture target" in issue.message for issue in result.lowering_issues())
        )

    def test_lowering_validation_reports_escaped_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("p", RefOf(Name("x"))),
                Escape(Name("p")),
            ]
        )

        self.assertIn(
            ("p", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_escaped_object_field_ref_to_local_lifetime(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "slot", RefOf(Name("x"))),
                Escape(Name("holder")),
            ]
        )

        self.assertIn(
            ("holder", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_escaped_list_append_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", ListLiteral(), annotation="list[ref[int64]]"),
                ExprStmt(MethodCall(Name("refs"), "append", (RefOf(Name("x")),))),
                Escape(Name("refs")),
            ]
        )

        self.assertIn(
            ("refs", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_list_clear_removes_stale_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", ListLiteral((RefOf(Name("x")),))),
                ExprStmt(MethodCall(Name("refs"), "clear")),
                Escape(Name("refs")),
            ]
        )

        self.assertFalse(
            any("outlive local reference/capture target" in issue.message for issue in result.lowering_issues())
        )

    def test_lowering_validation_dict_pop_removes_stale_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", DictLiteral(((Literal("slot"), RefOf(Name("x"))),))),
                ExprStmt(MethodCall(Name("refs"), "pop", (Literal("slot"),))),
                Escape(Name("refs")),
            ]
        )

        self.assertFalse(
            any("outlive local reference/capture target" in issue.message for issue in result.lowering_issues())
        )

    def test_lowering_validation_dict_clear_removes_stale_ref_to_local_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", DictLiteral(((Literal("slot"), RefOf(Name("x"))),))),
                ExprStmt(MethodCall(Name("refs"), "clear")),
                Escape(Name("refs")),
            ]
        )

        self.assertFalse(
            any("outlive local reference/capture target" in issue.message for issue in result.lowering_issues())
        )

    def test_lowering_validation_dynamic_list_pop_conservatively_keeps_possible_ref_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", ListLiteral((RefOf(Name("x")), Literal(2)))),
                ExprStmt(MethodCall(Name("refs"), "pop", (Name("i"),))),
                Escape(Name("refs")),
            ],
            initial_env=TypeEnv().assign("i", AbstractValue.of_type("int64")),
        )

        self.assertIn(
            ("refs", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_dynamic_dict_pop_conservatively_keeps_possible_ref_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("refs", DictLiteral(((Literal("slot"), RefOf(Name("x"))),))),
                ExprStmt(MethodCall(Name("refs"), "pop", (Name("key"),))),
                Escape(Name("refs")),
            ],
            initial_env=TypeEnv().assign("key", AbstractValue.of_type("str")),
        )

        self.assertIn(
            ("refs", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_effect_escaped_object_field_ref_to_local_lifetime(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        external_escape = FunctionDef(
            name="escape_holder",
            params=(FunctionParam("holder", "Holder"),),
            body=(),
            return_annotation="NoneType",
            declared_effects=EffectSet(escapes_params=frozenset({0})),
            external=True,
        )
        result = TypeFlowEngine(classes=(holder,), functions=(external_escape,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "slot", RefOf(Name("x"))),
                ExprStmt(Call("escape_holder", (Name("holder"),))),
            ]
        )

        self.assertIn(
            ("holder", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_escaped_lambda_capture_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl(
                    "f",
                    LambdaExpr(
                        params=(),
                        body=(Return(Name("x")),),
                        return_annotation="int64",
                    ),
                ),
                Escape(Name("f")),
            ]
        )

        self.assertIn(
            ("f", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_escaped_local_function_capture_lifetime(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl(
                    "f",
                    LocalFunctionExpr(
                        name="read_x",
                        params=(),
                        body=(Return(Name("x")),),
                        return_annotation="int64",
                    ),
                ),
                Escape(Name("f")),
            ]
        )

        self.assertIn(
            ("f", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_function_returned_callable_materializes_param_lifetime_per_call(self):
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )
        make_reader = FunctionDef(
            name="make_reader",
            params=(FunctionParam("p", "ref[int64]"),),
            body=(
                Return(
                    LambdaExpr(
                        params=(),
                        body=(Return(Deref(Name("p"))),),
                        return_annotation="int64",
                    )
                ),
            ),
            return_annotation="callable[[], int64]",
        )

        result = TypeFlowEngine(functions=(make_reader,)).analyze_cfg(
            [
                VarDecl("global_f", Call("make_reader", (RefOf(Name("g")),))),
                Escape(Name("global_f")),
                VarDecl("x", Literal(1)),
                VarDecl("local_f", Call("make_reader", (RefOf(Name("x")),))),
                Escape(Name("local_f")),
            ],
            initial_env=initial_env,
        )

        issues = {issue.subject: issue.message for issue in result.lowering_issues()}
        self.assertIn("global_f", issues)
        self.assertNotIn("x", issues["global_f"])
        self.assertEqual(issues.get("local_f"), "value may outlive local reference/capture target(s): p, x")

    def test_function_returned_container_freshens_summary_object_per_call(self):
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )
        wrap = FunctionDef(
            name="wrap",
            params=(FunctionParam("p", "ref[int64]"),),
            body=(Return(ListLiteral((Name("p"),))),),
            return_annotation="list[ref[int64]]",
        )

        result = TypeFlowEngine(functions=(wrap,)).analyze_cfg(
            [
                VarDecl("global_refs", Call("wrap", (RefOf(Name("g")),))),
                Escape(Name("global_refs")),
                VarDecl("x", Literal(1)),
                VarDecl("local_refs", Call("wrap", (RefOf(Name("x")),))),
                Escape(Name("local_refs")),
            ],
            initial_env=initial_env,
        )

        issues = {issue.subject: issue.message for issue in result.lowering_issues()}
        self.assertNotIn("global_refs", issues)
        self.assertEqual(issues.get("local_refs"), "value may outlive local reference/capture target(s): x")
        global_refs = result.env.lookup("global_refs")
        local_refs = result.env.lookup("local_refs")
        self.assertIsNotNone(global_refs)
        self.assertIsNotNone(local_refs)
        self.assertTrue(global_refs.value.object_ids.isdisjoint(local_refs.value.object_ids))

    def test_method_returned_container_freshens_summary_object_per_call(self):
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="wrap",
                    params=(FunctionParam("self", "Box"), FunctionParam("p", "ref[int64]")),
                    body=(Return(ListLiteral((Name("p"),))),),
                    return_annotation="list[ref[int64]]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(box,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("global_refs", MethodCall(Name("box"), "wrap", (RefOf(Name("g")),))),
                Escape(Name("global_refs")),
                VarDecl("x", Literal(1)),
                VarDecl("local_refs", MethodCall(Name("box"), "wrap", (RefOf(Name("x")),))),
                Escape(Name("local_refs")),
            ],
            initial_env=initial_env,
        )

        issues = {issue.subject: issue.message for issue in result.lowering_issues()}
        self.assertNotIn("global_refs", issues)
        self.assertEqual(issues.get("local_refs"), "value may outlive local reference/capture target(s): x")
        global_refs = result.env.lookup("global_refs")
        local_refs = result.env.lookup("local_refs")
        self.assertIsNotNone(global_refs)
        self.assertIsNotNone(local_refs)
        self.assertTrue(global_refs.value.object_ids.isdisjoint(local_refs.value.object_ids))

    def test_callable_invoke_returned_container_freshens_summary_object_per_call(self):
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl(
                    "wrap",
                    LocalFunctionExpr(
                        name="wrap",
                        params=(FunctionParam("p", "ref[int64]"),),
                        body=(Return(ListLiteral((Name("p"),))),),
                        return_annotation="list[ref[int64]]",
                    ),
                ),
                VarDecl("global_refs", Invoke(Name("wrap"), (RefOf(Name("g")),))),
                Escape(Name("global_refs")),
                VarDecl("x", Literal(1)),
                VarDecl("local_refs", Invoke(Name("wrap"), (RefOf(Name("x")),))),
                Escape(Name("local_refs")),
            ],
            initial_env=initial_env,
        )

        issues = {issue.subject: issue.message for issue in result.lowering_issues()}
        self.assertNotIn("global_refs", issues)
        self.assertEqual(issues.get("local_refs"), "value may outlive local reference/capture target(s): x")
        global_refs = result.env.lookup("global_refs")
        local_refs = result.env.lookup("local_refs")
        self.assertIsNotNone(global_refs)
        self.assertIsNotNone(local_refs)
        self.assertTrue(global_refs.value.object_ids.isdisjoint(local_refs.value.object_ids))

    def test_function_returned_object_field_lifetime_materializes_per_call(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        make_holder = FunctionDef(
            name="make_holder",
            params=(FunctionParam("p", "ref[int64]"),),
            body=(
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "slot", Name("p")),
                Return(Name("holder")),
            ),
            return_annotation="Holder",
        )
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        returned = TypeFlowEngine(classes=(holder,), functions=(make_holder,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Call("make_holder", (RefOf(Name("x")),))),
            ],
            initial_env=initial_env,
        )
        escaped = TypeFlowEngine(classes=(holder,), functions=(make_holder,)).analyze_cfg(
            [
                VarDecl("global_holder", Call("make_holder", (RefOf(Name("g")),))),
                Escape(Name("global_holder")),
                VarDecl("x", Literal(1)),
                VarDecl("local_holder", Call("make_holder", (RefOf(Name("x")),))),
                Escape(Name("local_holder")),
            ],
            initial_env=initial_env,
        )

        self.assertIn(
            ("return.slot", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in returned.lowering_issues()],
        )
        issues = {issue.subject: issue.message for issue in escaped.lowering_issues()}
        self.assertNotIn("global_holder", issues)
        self.assertEqual(issues.get("local_holder"), "value may outlive local reference/capture target(s): x")

    def test_method_and_callable_returned_object_field_lifetime_materializes_per_call(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="make_holder",
                    params=(FunctionParam("self", "Box"), FunctionParam("p", "ref[int64]")),
                    body=(
                        VarDecl("holder", NewObject("Holder")),
                        FieldAssign(Name("holder"), "slot", Name("p")),
                        Return(Name("holder")),
                    ),
                    return_annotation="Holder",
                ),
            ),
        )
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        method_result = TypeFlowEngine(classes=(holder, box)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("global_holder", MethodCall(Name("box"), "make_holder", (RefOf(Name("g")),))),
                Escape(Name("global_holder")),
                VarDecl("x", Literal(1)),
                VarDecl("local_holder", MethodCall(Name("box"), "make_holder", (RefOf(Name("x")),))),
                Escape(Name("local_holder")),
            ],
            initial_env=initial_env,
        )
        callable_result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl(
                    "make_holder",
                    LocalFunctionExpr(
                        name="make_holder",
                        params=(FunctionParam("p", "ref[int64]"),),
                        body=(
                            VarDecl("holder", NewObject("Holder")),
                            FieldAssign(Name("holder"), "slot", Name("p")),
                            Return(Name("holder")),
                        ),
                        return_annotation="Holder",
                    ),
                ),
                VarDecl("global_holder", Invoke(Name("make_holder"), (RefOf(Name("g")),))),
                Escape(Name("global_holder")),
                VarDecl("x", Literal(1)),
                VarDecl("local_holder", Invoke(Name("make_holder"), (RefOf(Name("x")),))),
                Escape(Name("local_holder")),
            ],
            initial_env=initial_env,
        )

        for result in (method_result, callable_result):
            issues = {issue.subject: issue.message for issue in result.lowering_issues()}
            self.assertNotIn("global_holder", issues)
            self.assertEqual(issues.get("local_holder"), "value may outlive local reference/capture target(s): x")

    def test_function_returned_nested_object_field_lifetime_materializes_per_call(self):
        inner = ClassDef(name="Inner", fields=(FieldDef("slot", "ref[int64]"),))
        outer = ClassDef(name="Outer", fields=(FieldDef("inner", "Inner"),))
        make_outer = FunctionDef(
            name="make_outer",
            params=(FunctionParam("p", "ref[int64]"),),
            body=(
                VarDecl("inner", NewObject("Inner")),
                FieldAssign(Name("inner"), "slot", Name("p")),
                VarDecl("outer", NewObject("Outer")),
                FieldAssign(Name("outer"), "inner", Name("inner")),
                Return(Name("outer")),
            ),
            return_annotation="Outer",
        )
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        returned = TypeFlowEngine(classes=(inner, outer), functions=(make_outer,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Call("make_outer", (RefOf(Name("x")),))),
            ],
            initial_env=initial_env,
        )
        escaped = TypeFlowEngine(classes=(inner, outer), functions=(make_outer,)).analyze_cfg(
            [
                VarDecl("global_outer", Call("make_outer", (RefOf(Name("g")),))),
                Escape(Name("global_outer")),
                VarDecl("x", Literal(1)),
                VarDecl("local_outer", Call("make_outer", (RefOf(Name("x")),))),
                Escape(Name("local_outer")),
            ],
            initial_env=initial_env,
        )

        self.assertIn(
            ("return.inner.slot", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in returned.lowering_issues()],
        )
        issues = {issue.subject: issue.message for issue in escaped.lowering_issues()}
        self.assertNotIn("global_outer", issues)
        self.assertEqual(issues.get("local_outer"), "value may outlive local reference/capture target(s): x")

    def test_function_returned_nested_field_assignment_lifetime_materializes(self):
        inner = ClassDef(name="Inner", fields=(FieldDef("slot", "ref[int64]"),))
        outer = ClassDef(name="Outer", fields=(FieldDef("inner", "Inner"),))
        make_outer = FunctionDef(
            name="make_outer",
            params=(FunctionParam("p", "ref[int64]"),),
            body=(
                VarDecl("inner", NewObject("Inner")),
                VarDecl("outer", NewObject("Outer")),
                FieldAssign(Name("outer"), "inner", Name("inner")),
                FieldAssign(FieldAccess(Name("outer"), "inner"), "slot", Name("p")),
                Return(Name("outer")),
            ),
            return_annotation="Outer",
        )

        result = TypeFlowEngine(classes=(inner, outer), functions=(make_outer,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                Return(Call("make_outer", (RefOf(Name("x")),))),
            ]
        )

        self.assertIn(
            ("return.inner.slot", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_method_and_callable_returned_nested_object_field_lifetime_materializes_per_call(self):
        inner = ClassDef(name="Inner", fields=(FieldDef("slot", "ref[int64]"),))
        outer = ClassDef(name="Outer", fields=(FieldDef("inner", "Inner"),))
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="make_outer",
                    params=(FunctionParam("self", "Box"), FunctionParam("p", "ref[int64]")),
                    body=(
                        VarDecl("inner", NewObject("Inner")),
                        FieldAssign(Name("inner"), "slot", Name("p")),
                        VarDecl("outer", NewObject("Outer")),
                        FieldAssign(Name("outer"), "inner", Name("inner")),
                        Return(Name("outer")),
                    ),
                    return_annotation="Outer",
                ),
            ),
        )
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        method_result = TypeFlowEngine(classes=(inner, outer, box)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("global_outer", MethodCall(Name("box"), "make_outer", (RefOf(Name("g")),))),
                Escape(Name("global_outer")),
                VarDecl("x", Literal(1)),
                VarDecl("local_outer", MethodCall(Name("box"), "make_outer", (RefOf(Name("x")),))),
                Escape(Name("local_outer")),
            ],
            initial_env=initial_env,
        )
        callable_result = TypeFlowEngine(classes=(inner, outer)).analyze_cfg(
            [
                VarDecl(
                    "make_outer",
                    LocalFunctionExpr(
                        name="make_outer",
                        params=(FunctionParam("p", "ref[int64]"),),
                        body=(
                            VarDecl("inner", NewObject("Inner")),
                            FieldAssign(Name("inner"), "slot", Name("p")),
                            VarDecl("outer", NewObject("Outer")),
                            FieldAssign(Name("outer"), "inner", Name("inner")),
                            Return(Name("outer")),
                        ),
                        return_annotation="Outer",
                    ),
                ),
                VarDecl("global_outer", Invoke(Name("make_outer"), (RefOf(Name("g")),))),
                Escape(Name("global_outer")),
                VarDecl("x", Literal(1)),
                VarDecl("local_outer", Invoke(Name("make_outer"), (RefOf(Name("x")),))),
                Escape(Name("local_outer")),
            ],
            initial_env=initial_env,
        )

        for result in (method_result, callable_result):
            issues = {issue.subject: issue.message for issue in result.lowering_issues()}
            self.assertNotIn("global_outer", issues)
            self.assertEqual(issues.get("local_outer"), "value may outlive local reference/capture target(s): x")

    def test_function_param_field_write_nested_graph_materializes_per_call(self):
        inner = ClassDef(name="Inner", fields=(FieldDef("slot", "ref[int64]"),))
        outer = ClassDef(name="Outer", fields=(FieldDef("inner", "Inner"),))
        fill = FunctionDef(
            name="fill",
            params=(FunctionParam("outer", "Outer"), FunctionParam("p", "ref[int64]")),
            body=(
                VarDecl("inner", NewObject("Inner")),
                FieldAssign(Name("inner"), "slot", Name("p")),
                FieldAssign(Name("outer"), "inner", Name("inner")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        result = TypeFlowEngine(classes=(inner, outer), functions=(fill,)).analyze_cfg(
            [
                VarDecl("global_outer", NewObject("Outer")),
                ExprStmt(Call("fill", (Name("global_outer"), RefOf(Name("g"))))),
                Escape(Name("global_outer")),
                VarDecl("local_outer", NewObject("Outer")),
                VarDecl("x", Literal(1)),
                ExprStmt(Call("fill", (Name("local_outer"), RefOf(Name("x"))))),
                Escape(Name("local_outer")),
            ],
            initial_env=initial_env,
        )

        issues = {issue.subject: issue.message for issue in result.lowering_issues()}
        self.assertNotIn("global_outer", issues)
        self.assertEqual(issues.get("local_outer"), "value may outlive local reference/capture target(s): x")

    def test_method_and_callable_param_field_write_nested_graph_materializes_per_call(self):
        inner = ClassDef(name="Inner", fields=(FieldDef("slot", "ref[int64]"),))
        outer = ClassDef(name="Outer", fields=(FieldDef("inner", "Inner"),))
        box = ClassDef(
            name="Box",
            methods=(
                FunctionDef(
                    name="fill",
                    params=(FunctionParam("self", "Box"), FunctionParam("outer", "Outer"), FunctionParam("p", "ref[int64]")),
                    body=(
                        VarDecl("inner", NewObject("Inner")),
                        FieldAssign(Name("inner"), "slot", Name("p")),
                        FieldAssign(Name("outer"), "inner", Name("inner")),
                        Return(Literal(None)),
                    ),
                    return_annotation="NoneType",
                ),
            ),
        )
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )

        method_result = TypeFlowEngine(classes=(inner, outer, box)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                VarDecl("global_outer", NewObject("Outer")),
                ExprStmt(MethodCall(Name("box"), "fill", (Name("global_outer"), RefOf(Name("g"))))),
                Escape(Name("global_outer")),
                VarDecl("local_outer", NewObject("Outer")),
                VarDecl("x", Literal(1)),
                ExprStmt(MethodCall(Name("box"), "fill", (Name("local_outer"), RefOf(Name("x"))))),
                Escape(Name("local_outer")),
            ],
            initial_env=initial_env,
        )
        callable_result = TypeFlowEngine(classes=(inner, outer)).analyze_cfg(
            [
                VarDecl(
                    "fill",
                    LocalFunctionExpr(
                        name="fill",
                        params=(FunctionParam("outer", "Outer"), FunctionParam("p", "ref[int64]")),
                        body=(
                            VarDecl("inner", NewObject("Inner")),
                            FieldAssign(Name("inner"), "slot", Name("p")),
                            FieldAssign(Name("outer"), "inner", Name("inner")),
                            Return(Literal(None)),
                        ),
                        return_annotation="NoneType",
                    ),
                ),
                VarDecl("global_outer", NewObject("Outer")),
                ExprStmt(Invoke(Name("fill"), (Name("global_outer"), RefOf(Name("g"))))),
                Escape(Name("global_outer")),
                VarDecl("local_outer", NewObject("Outer")),
                VarDecl("x", Literal(1)),
                ExprStmt(Invoke(Name("fill"), (Name("local_outer"), RefOf(Name("x"))))),
                Escape(Name("local_outer")),
            ],
            initial_env=initial_env,
        )

        for result in (method_result, callable_result):
            issues = {issue.subject: issue.message for issue in result.lowering_issues()}
            self.assertNotIn("global_outer", issues)
            self.assertEqual(issues.get("local_outer"), "value may outlive local reference/capture target(s): x")

    def test_global_write_heap_field_graph_materializes_per_call(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))
        store_global = FunctionDef(
            name="store_global",
            params=(FunctionParam("p", "ref[int64]"),),
            body=(
                GlobalDecl(("global_holder",)),
                VarDecl("holder", NewObject("Holder")),
                FieldAssign(Name("holder"), "slot", Name("p")),
                Assign("global_holder", Name("holder")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
            module="main",
        )
        module = ModuleDef(
            name="main",
            functions=(store_global,),
            globals=(VarDecl("global_holder", NewObject("Holder"), annotation="Holder"),),
        )

        result = TypeFlowEngine(classes=(holder,), modules=(module,)).analyze_module(
            "main",
            [
                VarDecl("x", Literal(1)),
                ExprStmt(Call("main.store_global", (RefOf(Name("x")),))),
                Escape(Name("global_holder")),
            ],
        )

        self.assertIn(
            ("global_holder", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_captured_write_heap_field_graph_materializes_per_call(self):
        holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[int64]"),))

        result = TypeFlowEngine(classes=(holder,)).analyze_cfg(
            [
                VarDecl("target", NewObject("Holder")),
                VarDecl(
                    "store",
                    LocalFunctionExpr(
                        name="store",
                        params=(FunctionParam("p", "ref[int64]"),),
                        body=(
                            NonlocalDecl(("target",)),
                            VarDecl("holder", NewObject("Holder")),
                            FieldAssign(Name("holder"), "slot", Name("p")),
                            Assign("target", Name("holder")),
                            Return(Literal(None)),
                        ),
                        return_annotation="NoneType",
                    ),
                ),
                VarDecl("x", Literal(1)),
                ExprStmt(Invoke(Name("store"), (RefOf(Name("x")),))),
                Escape(Name("target")),
            ]
        )

        self.assertIn(
            ("target", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_keeps_escaped_lifetime_after_reassignment(self):
        initial_env = TypeEnv().assign(
            "g",
            AbstractValue.of_type("int64"),
            declared_type="int64",
            storage_type="int64",
            scope="global",
        )
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("p", RefOf(Name("x"))),
                Escape(Name("p")),
                Assign("p", RefOf(Name("g"))),
            ],
            initial_env=initial_env,
        )

        self.assertIn(
            ("p", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_reports_declared_escape_effect_lifetime(self):
        leak = FunctionDef(
            name="leak",
            params=(FunctionParam("p", "ref[int64]"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(escapes_params=frozenset({0})),
        )

        result = TypeFlowEngine(functions=(leak,)).analyze_cfg(
            [
                VarDecl("x", Literal(1)),
                VarDecl("p", RefOf(Name("x"))),
                ExprStmt(Call("leak", (Name("p"),))),
            ]
        )

        self.assertIn(
            ("p", "value may outlive local reference/capture target(s): x"),
            [(issue.subject, issue.message) for issue in result.lowering_issues()],
        )

    def test_lowering_validation_policy_raises_for_moved_binding(self):
        box = ClassDef(name="Box")
        with self.assertRaisesRegex(TypeFlowError, "binding has been moved"):
            TypeFlowEngine(classes=(box,), policy=TypeFlowPolicy(validate_lowering_ready=True)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    VarDecl("owned", Move(Name("box"))),
                ]
            )

    def test_lowering_validation_reports_nested_unknown_members(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral(())),
                VarDecl("mapping", DictLiteral(())),
            ]
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("xs", "type contains unresolved unknown member"), issues)
        self.assertIn(("xs", "storage type contains unresolved unknown member"), issues)
        self.assertIn(("mapping", "type contains unresolved unknown member"), issues)
        self.assertIn(("mapping", "storage type contains unresolved unknown member"), issues)

    def test_lowering_validation_allows_annotated_empty_containers(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral(()), annotation="list[int64]"),
                VarDecl("mapping", DictLiteral(()), annotation="dict[str, int64]"),
            ]
        )

        self.assertEqual(result.lowering_issues(), ())

    def test_lowering_validation_policy_rejects_nested_unknown_members(self):
        with self.assertRaisesRegex(TypeFlowError, "unresolved unknown member"):
            TypeFlowEngine(policy=TypeFlowPolicy(validate_lowering_ready=True)).analyze_cfg(
                [VarDecl("xs", ListLiteral(()))]
            )

    def test_lowering_validation_reports_unknown_members_inside_variant_storage(self):
        result = TypeFlowEngine().analyze_cfg(
            [],
            initial_env=TypeEnv().assign(
                "x",
                AbstractValue.from_type_set(
                    TypeSet.of("int64", "unknown"),
                    storage_type="variant[int64, unknown]",
                ),
            ),
        )

        issues = [(issue.subject, issue.message) for issue in result.lowering_issues()]
        self.assertIn(("x", "type contains unresolved unknown member"), issues)
        self.assertIn(("x", "storage type contains unresolved unknown member"), issues)

    def test_unknown_external_call_is_strict_by_default(self):
        with self.assertRaisesRegex(TypeFlowError, "unknown call target"):
            TypeFlowEngine().analyze_cfg([Return(Call("external", (Literal(1),)))])

    def test_unknown_external_call_allow_returns_unknown(self):
        result = TypeFlowEngine(
            policy=TypeFlowPolicy(unknown_external_calls="allow")
        ).analyze_cfg([Return(Call("external", (Literal(1),)))])

        self.assertTrue(result.return_value.type_set.is_top)
        self.assertTrue(result.lowering_issues())

    def test_unknown_external_expr_stmt_escapes_object_arguments(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        env_result = TypeFlowEngine(
            classes=(box,),
            policy=TypeFlowPolicy(unknown_external_calls="allow"),
        ).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                ExprStmt(Call("external_mutate", (Name("box"),))),
            ]
        )
        return_result = TypeFlowEngine(
            classes=(box,),
            policy=TypeFlowPolicy(unknown_external_calls="allow"),
        ).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                ExprStmt(Call("external_mutate", (Name("box"),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertTrue(env_result.env.lookup("box").escaped)
        self.assertEqual(return_result.return_type, "variant[int64, str]")

    def test_function_field_write_materializes_argument_field_fact(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                ExprStmt(Call("mutate", (Name("box"),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_function_field_write_applies_when_call_is_initializer(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                VarDecl("ignored", Call("mutate", (Name("box"),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_function_field_write_applies_when_call_is_condition(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(BoolLiteral(True)),
            ),
            return_annotation="bool",
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                If(Call("mutate", (Name("box"),)), [], []),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_bool_condition_short_circuit_skips_rhs_effect(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(BoolLiteral(True)),
            ),
            return_annotation="bool",
        )

        result = TypeFlowEngine(classes=(box,), functions=(mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                If(BinOp("and", BoolLiteral(False), Call("mutate", (Name("box"),))), [], []),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_function_field_write_propagates_through_call_chain(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        inner = FunctionDef(
            name="inner",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        outer = FunctionDef(
            name="outer",
            params=(FunctionParam("box", "Box"),),
            body=(
                ExprStmt(Call("inner", (Name("box"),))),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )

        result = TypeFlowEngine(classes=(box,), functions=(inner, outer)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                ExprStmt(Call("outer", (Name("box"),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_function_escape_effect_marks_argument_escaped(self):
        box = ClassDef(name="Box")
        leak = FunctionDef(
            name="leak",
            params=(FunctionParam("box", "Box"),),
            body=(
                Escape(Name("box")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )

        result = TypeFlowEngine(classes=(box,), functions=(leak,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(Call("leak", (Name("box"),))),
            ]
        )

        self.assertTrue(result.env.lookup("box").escaped)

    def test_declared_function_mutation_effect_invalidates_argument_field_fact(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        declared_mutate = FunctionDef(
            name="declared_mutate",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(mutates_params=frozenset({0})),
        )

        result = TypeFlowEngine(classes=(box,), functions=(declared_mutate,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                FieldAssign(Name("box"), "value", Literal(1)),
                ExprStmt(Call("declared_mutate", (Name("box"),))),
                Return(FieldAccess(Name("box"), "value")),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_declared_function_escape_effect_marks_argument_escaped(self):
        box = ClassDef(name="Box")
        declared_leak = FunctionDef(
            name="declared_leak",
            params=(FunctionParam("box", "Box"),),
            body=(Return(Literal(None)),),
            return_annotation="NoneType",
            declared_effects=EffectSet(escapes_params=frozenset({0})),
        )

        result = TypeFlowEngine(classes=(box,), functions=(declared_leak,)).analyze_cfg(
            [
                VarDecl("box", NewObject("Box")),
                ExprStmt(Call("declared_leak", (Name("box"),))),
            ]
        )

        self.assertTrue(result.env.lookup("box").escaped)

    def test_function_body_effect_must_not_exceed_declared_contract(self):
        box = ClassDef(
            name="Box",
            fields=(FieldDef("value", "variant[int64, str]"),),
        )
        undeclared_mutate = FunctionDef(
            name="undeclared_mutate",
            params=(FunctionParam("box", "Box"),),
            body=(
                FieldAssign(Name("box"), "value", Literal("changed")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
            declared_effects=EffectSet.empty(),
        )

        with self.assertRaisesRegex(TypeFlowError, "effects exceed declared effect contract"):
            TypeFlowEngine(classes=(box,), functions=(undeclared_mutate,)).analyze_cfg(
                [
                    VarDecl("box", NewObject("Box")),
                    ExprStmt(Call("undeclared_mutate", (Name("box"),))),
                ]
            )

    def test_hir_adapter_protocol_is_independent_stub(self):
        class EmptyAdapter:
            def adapt_stmt(self, node):
                raise UnsupportedHIRNode(node)

            def adapt_expr(self, node):
                raise UnsupportedHIRNode(node)

            def adapt_module_body(self, nodes):
                return []

        adapter = EmptyAdapter()
        self.assertIsInstance(adapter, HIRAdapter)
        self.assertEqual(adapter.adapt_module_body([]), [])
        with self.assertRaises(UnsupportedHIRNode):
            adapter.adapt_stmt(object())

    def test_bool_unary_and_binary_operators(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    BinOp(
                        "and",
                        UnaryOp("not", BoolLiteral(False)),
                        BinOp("or", BoolLiteral(True), BoolLiteral(False)),
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "bool")

    def test_class_bool_method_allows_bool_like_condition_and_not(self):
        flag = ClassDef(
            name="Flag",
            methods=(
                FunctionDef(
                    name="__bool__",
                    params=(FunctionParam("self", "Flag"),),
                    body=(Return(BoolLiteral(True)),),
                    return_annotation="bool",
                ),
            ),
        )

        condition_result = TypeFlowEngine(classes=(flag,)).analyze_cfg(
            [
                If(
                    NewObject("Flag"),
                    [Return(Literal(1))],
                    [Return(Literal("fallback"))],
                )
            ]
        )
        not_result = TypeFlowEngine(classes=(flag,)).analyze_cfg(
            [Return(UnaryOp("not", NewObject("Flag")))]
        )

        self.assertEqual(condition_result.return_type, "variant[int64, str]")
        self.assertEqual(not_result.return_type, "bool")

    def test_class_bool_method_requires_bool_return(self):
        flag = ClassDef(
            name="Flag",
            methods=(
                FunctionDef(
                    name="__bool__",
                    params=(FunctionParam("self", "Flag"),),
                    body=(Return(NewObject("Flag")),),
                    return_annotation="Flag",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "__bool__.*must return bool"):
            TypeFlowEngine(classes=(flag,)).analyze_cfg(
                [If(NewObject("Flag"), [Return(Literal(1))], [Return(Literal(0))])]
            )

    def test_integer_arithmetic_operators_cover_grammar_surface(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("q", BinOp("//", Literal(17), Literal(5))),
                VarDecl("r", BinOp("%", Literal(17), Literal(5))),
                VarDecl("p", BinOp("**", Literal(2), Literal(3))),
                Return(TupleLiteral((Name("q"), Name("r"), Name("p")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64, int64]")

    def test_integer_bitwise_operators_cover_grammar_surface(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("and_bits", BinOp("&", Literal(6), Literal(3))),
                VarDecl("or_bits", BinOp("|", Literal(4), Literal(1))),
                VarDecl("xor_bits", BinOp("^", Literal(5), Literal(2))),
                VarDecl("left_shift", BinOp("<<", Literal(1), Literal(3))),
                VarDecl("right_shift", BinOp(">>", Literal(8), Literal(1))),
                Return(
                    TupleLiteral((
                        Name("and_bits"),
                        Name("or_bits"),
                        Name("xor_bits"),
                        Name("left_shift"),
                        Name("right_shift"),
                    ))
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, int64, int64, int64, int64]")

    def test_class_unary_operator_overload_uses_special_method_summary(self):
        vector = ClassDef(
            name="Vector",
            methods=(
                FunctionDef(
                    name="__neg__",
                    params=(FunctionParam("self", "Vector"),),
                    body=(Return(NewObject("Vector")),),
                    return_annotation="Vector",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(vector,)).analyze_cfg(
            [Return(UnaryOp("-", NewObject("Vector")))]
        )

        self.assertEqual(result.return_type, "Vector")

    def test_class_unary_operator_overload_joins_variant_operands(self):
        vector = ClassDef(
            name="Vector",
            methods=(
                FunctionDef(
                    name="__neg__",
                    params=(FunctionParam("self", "Vector"),),
                    body=(Return(NewObject("Vector")),),
                    return_annotation="Vector",
                ),
            ),
        )
        env = TypeEnv().assign("x", AbstractValue.of_type("variant[int64, Vector]"))

        result = TypeFlowEngine(classes=(vector,)).analyze_cfg(
            [Return(UnaryOp("-", Name("x")))],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[Vector, int64]")

    def test_class_unary_bitwise_operator_overload_uses_invert(self):
        mask = ClassDef(
            name="Mask",
            methods=(
                FunctionDef(
                    name="__invert__",
                    params=(FunctionParam("self", "Mask"),),
                    body=(Return(NewObject("Mask")),),
                    return_annotation="Mask",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(mask,)).analyze_cfg(
            [Return(UnaryOp("~", NewObject("Mask")))]
        )

        self.assertEqual(result.return_type, "Mask")

    def test_bitwise_operators_require_int64_operands(self):
        with self.assertRaisesRegex(TypeFlowError, "float64 & int64"):
            TypeFlowEngine().analyze_cfg([Return(BinOp("&", Literal(1.0), Literal(1)))])

    def test_tuple_comparison_operators_return_bool(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl(
                    "same",
                    BinOp(
                        "==",
                        TupleLiteral((Literal(1), Literal("a"))),
                        TupleLiteral((Literal(1), Literal("a"))),
                    ),
                ),
                VarDecl(
                    "ordered",
                    BinOp(
                        "<",
                        TupleLiteral((Literal(1), Literal("a"))),
                        TupleLiteral((Literal(2), Literal("b"))),
                    ),
                ),
                Return(TupleLiteral((Name("same"), Name("ordered")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[bool, bool]")

    def test_ordering_comparison_rejects_unordered_containers(self):
        with self.assertRaisesRegex(TypeFlowError, r"list\[int64\] < list\[int64\]"):
            TypeFlowEngine().analyze_cfg(
                [
                    Return(
                        BinOp(
                            "<",
                            ListLiteral((Literal(1),)),
                            ListLiteral((Literal(2),)),
                        )
                    )
                ]
            )

    def test_tuple_ordering_allows_cy_comparable_primitive_elements(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                Return(
                    BinOp(
                        "<",
                        TupleLiteral((Literal(1), BoolLiteral(True))),
                        TupleLiteral((Literal(2), BoolLiteral(False))),
                    )
                )
            ]
        )

        self.assertEqual(result.return_type, "bool")

    def test_class_binary_operator_overload_uses_special_method_summary(self):
        point = ClassDef(
            name="Point",
            methods=(
                FunctionDef(
                    name="__add__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "Point")),
                    body=(Return(NewObject("Point")),),
                    return_annotation="Point",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(point,)).analyze_cfg(
            [Return(BinOp("+", NewObject("Point"), NewObject("Point")))]
        )

        self.assertEqual(result.return_type, "Point")

    def test_class_binary_operator_overload_selects_matching_signature(self):
        point = ClassDef(
            name="Point",
            methods=(
                FunctionDef(
                    name="__add__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "str")),
                    body=(Return(Literal("bad")),),
                    return_annotation="str",
                ),
                FunctionDef(
                    name="__add__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "Point")),
                    body=(Return(NewObject("Point")),),
                    return_annotation="Point",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(point,)).analyze_cfg(
            [Return(BinOp("+", NewObject("Point"), NewObject("Point")))]
        )

        self.assertEqual(result.return_type, "Point")

    def test_class_binary_operator_overload_joins_variant_argument_matches(self):
        point = ClassDef(
            name="Point",
            methods=(
                FunctionDef(
                    name="__add__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "int64")),
                    body=(Return(NewObject("Point")),),
                    return_annotation="Point",
                ),
                FunctionDef(
                    name="__add__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "str")),
                    body=(Return(Literal("label")),),
                    return_annotation="str",
                ),
            ),
        )
        env = TypeEnv().assign("other", AbstractValue.of_type("variant[int64, str]"))

        result = TypeFlowEngine(classes=(point,)).analyze_cfg(
            [Return(BinOp("+", NewObject("Point"), Name("other")))],
            initial_env=env,
        )

        self.assertEqual(result.return_type, "variant[Point, str]")

    def test_class_reflected_binary_operator_overload_uses_right_receiver(self):
        point = ClassDef(
            name="Point",
            methods=(
                FunctionDef(
                    name="__radd__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "int64")),
                    body=(Return(NewObject("Point")),),
                    return_annotation="Point",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(point,)).analyze_cfg(
            [Return(BinOp("+", Literal(1), NewObject("Point")))]
        )

        self.assertEqual(result.return_type, "Point")

    def test_class_reflected_comparison_operator_overload_swaps_direction(self):
        point = ClassDef(
            name="Point",
            methods=(
                FunctionDef(
                    name="__gt__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "int64")),
                    body=(Return(BoolLiteral(True)),),
                    return_annotation="bool",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(point,)).analyze_cfg(
            [Return(BinOp("<", Literal(1), NewObject("Point")))]
        )

        self.assertEqual(result.return_type, "bool")

    def test_class_reflected_comparison_operator_overload_requires_bool_return(self):
        point = ClassDef(
            name="Point",
            methods=(
                FunctionDef(
                    name="__gt__",
                    params=(FunctionParam("self", "Point"), FunctionParam("other", "int64")),
                    body=(Return(NewObject("Point")),),
                    return_annotation="Point",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "must return bool"):
            TypeFlowEngine(classes=(point,)).analyze_cfg(
                [Return(BinOp("<", Literal(1), NewObject("Point")))]
            )

    def test_class_comparison_operator_overload_requires_bool_return(self):
        good_point = ClassDef(
            name="GoodPoint",
            methods=(
                FunctionDef(
                    name="__lt__",
                    params=(FunctionParam("self", "GoodPoint"), FunctionParam("other", "GoodPoint")),
                    body=(Return(BoolLiteral(True)),),
                    return_annotation="bool",
                ),
            ),
        )
        result = TypeFlowEngine(classes=(good_point,)).analyze_cfg(
            [Return(BinOp("<", NewObject("GoodPoint"), NewObject("GoodPoint")))]
        )

        self.assertEqual(result.return_type, "bool")

        bad_point = ClassDef(
            name="BadPoint",
            methods=(
                FunctionDef(
                    name="__lt__",
                    params=(FunctionParam("self", "BadPoint"), FunctionParam("other", "BadPoint")),
                    body=(Return(NewObject("BadPoint")),),
                    return_annotation="BadPoint",
                ),
            ),
        )
        with self.assertRaisesRegex(TypeFlowError, "must return bool"):
            TypeFlowEngine(classes=(bad_point,)).analyze_cfg(
                [Return(BinOp("<", NewObject("BadPoint"), NewObject("BadPoint")))]
            )

    def test_float_arithmetic_operators_return_float64(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("x", BinOp("/", Literal(3.0), Literal(2.0))),
                VarDecl("y", BinOp("**", Literal(2.0), Literal(3.0))),
                VarDecl("z", BinOp("//", Literal(3.0), Literal(2.0))),
                Return(TupleLiteral((Name("x"), Name("y"), Name("z")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[float64, float64, float64]")

    def test_mixed_numeric_arithmetic_promotes_to_float(self):
        result = TypeFlowEngine().analyze_cfg([Return(BinOp("/", Literal(1), Literal(2.0)))])
        integer_division = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(-16), annotation="int16"),
                VarDecl("right", Literal(4), annotation="uint8"),
                Return(BinOp("/", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(result.return_type, "float64")
        self.assertEqual(integer_division.return_type, "float64")

    def test_mixed_numeric_comparison_returns_bool(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(1), annotation="int16"),
                VarDecl("right", Literal(2), annotation="uint32"),
                Return(BinOp("<", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(result.return_type, "bool")

    def test_unary_minus_preserves_numeric_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [Return(UnaryOp("-", Literal(1)))]
        )

        self.assertEqual(result.return_type, "int64")

    def test_unary_plus_preserves_numeric_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("i", UnaryOp("+", Literal(1))),
                VarDecl("f", UnaryOp("+", Literal(1.0))),
                Return(TupleLiteral((Name("i"), Name("f")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, float64]")

    def test_unary_bitwise_not_requires_int64(self):
        result = TypeFlowEngine().analyze_cfg([Return(UnaryOp("~", Literal(1)))])

        self.assertEqual(result.return_type, "int64")

        with self.assertRaisesRegex(TypeFlowError, "unary '~' is not valid"):
            TypeFlowEngine().analyze_cfg([Return(UnaryOp("~", Literal(1.0)))])

    def test_list_append_builtin_checks_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                Return(MethodCall(Name("xs"), "append", (Literal(2),))),
            ]
        )

        self.assertEqual(result.return_type, "NoneType")

    def test_list_append_builtin_rejects_wrong_element_type(self):
        with self.assertRaisesRegex(TypeFlowError, "list.append cannot accept str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    Return(MethodCall(Name("xs"), "append", (Literal("bad"),))),
                ]
            )

    def test_list_extend_builtin_checks_iterable_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                Return(MethodCall(Name("xs"), "extend", (ListLiteral((Literal(2), Literal(3))),))),
            ]
        )

        self.assertEqual(result.return_type, "NoneType")

    def test_list_insert_remove_and_reverse_update_static_position_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old")))),
                ExprStmt(MethodCall(Name("xs"), "insert", (Literal(1), Literal("mid")))),
                ExprStmt(MethodCall(Name("xs"), "remove", (Literal("old"),))),
                ExprStmt(MethodCall(Name("xs"), "reverse")),
                Return(TupleLiteral((IndexAccess(Name("xs"), Literal(0)), IndexAccess(Name("xs"), Literal(1))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, int64]")

    def test_list_sort_updates_static_position_facts_when_constants_are_orderable(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(3), Literal(1), Literal(2)))),
                ExprStmt(MethodCall(Name("xs"), "sort")),
                If(
                    BinOp(
                        "and",
                        BinOp("==", IndexAccess(Name("xs"), Literal(0)), Literal(1)),
                        BinOp("==", IndexAccess(Name("xs"), Literal(2)), Literal(3)),
                    ),
                    [Return(Literal("sorted"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_list_sort_clears_static_position_facts_when_constants_are_not_orderable(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("s")))),
                ExprStmt(MethodCall(Name("xs"), "sort")),
                Return(IndexAccess(Name("xs"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "variant[int64, str]")

    def test_list_sort_rejects_arguments(self):
        with self.assertRaisesRegex(TypeFlowError, "list.sort expects 0 arguments"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    Return(MethodCall(Name("xs"), "sort", (Literal(True),))),
                ]
            )

    def test_list_copy_preserves_static_facts_without_aliasing_original(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old")))),
                VarDecl("ys", MethodCall(Name("xs"), "copy")),
                IndexAssign(Name("xs"), Literal(0), Literal("new")),
                Return(TupleLiteral((IndexAccess(Name("ys"), Literal(0)), IndexAccess(Name("xs"), Literal(0))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_list_index_and_count_static_results_prune_branches(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal("a"), Literal("b"), Literal("a")))),
                If(
                    BinOp("==", MethodCall(Name("xs"), "count", (Literal("a"),)), Literal(2)),
                    [
                        If(
                            BinOp("==", MethodCall(Name("xs"), "index", (Literal("b"),)), Literal(1)),
                            [Return(Literal("known"))],
                            [Return(Literal(0))],
                        )
                    ],
                    [Return(Literal(False))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_list_insert_remove_index_and_count_check_element_types(self):
        with self.assertRaisesRegex(TypeFlowError, "list.insert cannot accept str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    Return(MethodCall(Name("xs"), "insert", (Literal(0), Literal("bad")))),
                ]
            )

        with self.assertRaisesRegex(TypeFlowError, "list.remove cannot accept str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    Return(MethodCall(Name("xs"), "remove", (Literal("bad"),))),
                ]
            )

        with self.assertRaisesRegex(TypeFlowError, "list.index cannot accept str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    Return(MethodCall(Name("xs"), "index", (Literal("bad"),))),
                ]
            )

    def test_list_insert_remove_and_reverse_mark_parameter_mutated(self):
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("xs", "list[int64]"),),
            body=(
                ExprStmt(MethodCall(Name("xs"), "insert", (Literal(0), Literal(1)))),
                ExprStmt(MethodCall(Name("xs"), "remove", (Literal(1),))),
                ExprStmt(MethodCall(Name("xs"), "reverse")),
                ExprStmt(MethodCall(Name("xs"), "sort")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        engine = TypeFlowEngine(functions=(mutate,))
        engine.analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                ExprStmt(Call("mutate", (Name("xs"),))),
            ]
        )

        self.assertTrue(any(summary.effects.mutates_params == frozenset({0}) for summary in engine._summaries.values()))

    def test_list_pop_builtin_returns_element_type_and_mutates_receiver(self):
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("xs", "list[int64]"),),
            body=(
                ExprStmt(MethodCall(Name("xs"), "pop")),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        engine = TypeFlowEngine(functions=(mutate,))
        result = engine.analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                Return(MethodCall(Name("xs"), "pop")),
            ]
        )
        engine.analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                ExprStmt(Call("mutate", (Name("xs"),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertTrue(any(summary.effects.mutates_params == frozenset({0}) for summary in engine._summaries.values()))

    def test_dict_get_builtin_returns_value_or_default_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                Return(MethodCall(Name("d"), "get", (Literal("missing"), Literal("fallback")))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_get_builtin_returns_precise_value_for_constant_key(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal("fallback"))))),
                Return(MethodCall(Name("d"), "get", (Literal("b"), Literal(False)))),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_get_builtin_returns_none_for_static_missing_key_without_default(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                Return(MethodCall(Name("d"), "get", (Literal("missing"),))),
            ]
        )

        self.assertEqual(result.return_type, "NoneType")

    def test_dict_dynamic_key_returns_preserve_static_value_lifetimes(self):
        env = TypeEnv().assign("key", AbstractValue.of_type("str"))
        expressions = (
            MethodCall(Name("d"), "get", (Name("key"),)),
            MethodCall(Name("d"), "pop", (Name("key"), Literal(None))),
            MethodCall(Name("d"), "setdefault", (Name("key"), RefOf(Name("x")))),
        )

        for expr in expressions:
            result = TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("x", Literal(1)),
                    VarDecl("d", DictLiteral(((Literal("a"), RefOf(Name("x"))), (Literal("b"), Literal(2))))),
                    Return(expr),
                ],
                initial_env=env,
            )
            self.assertIn(
                ("return", "value may outlive local reference/capture target(s): x"),
                [(issue.subject, issue.message) for issue in result.lowering_issues()],
            )

    def test_dict_copy_preserves_static_facts_without_aliasing_original(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal("old"))))),
                VarDecl("copied", MethodCall(Name("d"), "copy")),
                IndexAssign(Name("d"), Literal("a"), Literal("new")),
                Return(TupleLiteral((MethodCall(Name("copied"), "get", (Literal("a"), Literal(False))), MethodCall(Name("d"), "get", (Literal("a"), Literal(False)))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_dict_pop_static_key_returns_value_and_removes_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal("fallback"))))),
                VarDecl("removed", MethodCall(Name("d"), "pop", (Literal("a"), Literal(False)))),
                If(
                    BinOp("in", Literal("a"), Name("d")),
                    [Return(Literal("bad"))],
                    [Return(TupleLiteral((Name("removed"), MethodCall(Name("d"), "get", (Literal("b"), Literal(False))))))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str]")

    def test_dict_pop_missing_static_key_returns_default_without_insert(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                VarDecl("missing", MethodCall(Name("d"), "pop", (Literal("missing"), Literal(False)))),
                Return(TupleLiteral((Name("missing"), MethodCall(Name("d"), "get", (Literal("missing"), Literal("fallback")))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[bool, str]")

    def test_dict_setdefault_preserves_existing_or_inserts_default_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("old"), Literal("x"))))),
                VarDecl("existing", MethodCall(Name("d"), "setdefault", (Literal("a"), Literal("fallback")))),
                VarDecl("inserted", MethodCall(Name("d"), "setdefault", (Literal("b"), Literal("s")))),
                Return(TupleLiteral((Name("existing"), Name("inserted"), MethodCall(Name("d"), "get", (Literal("b"), Literal(False)))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, str, str]")

    def test_dict_setdefault_rejects_incompatible_default_type(self):
        with self.assertRaisesRegex(TypeFlowError, "dict.setdefault cannot accept default type str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                    Return(MethodCall(Name("d"), "setdefault", (Literal("b"), Literal("bad")))),
                ]
            )

    def test_dict_clear_preserves_static_len_and_membership_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                ExprStmt(MethodCall(Name("d"), "clear")),
                If(
                    BinOp("and", BinOp("==", Call("len", (Name("d"),)), Literal(0)), BinOp("not in", Literal("a"), Name("d"))),
                    [Return(Literal("empty"))],
                    [Return(Literal(1))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_update_builtin_checks_key_and_value_types(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                Return(MethodCall(Name("d"), "update", (DictLiteral(((Literal("b"), Literal(2)),)),))),
            ]
        )

        self.assertEqual(result.return_type, "NoneType")

    def test_dict_saved_values_view_has_len_membership_and_iter(self):
        env_result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                VarDecl("view", MethodCall(Name("d"), "values")),
            ]
        )
        view = env_result.env.lookup("view")
        self.assertIsNotNone(view)
        self.assertEqual(view.value.type_set.to_storage_type(), "dict_values[int64]")

        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                VarDecl("view", MethodCall(Name("d"), "values")),
                VarDecl("it", Call("iter", (Name("view"),))),
                VarDecl("has_value", BinOp("in", Literal(1), Name("view"))),
                Return(TupleLiteral((Call("len", (Name("view"),)), Name("it"), Name("has_value")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, iter[int64], bool]")

    def test_len_of_saved_dict_values_view_prunes_constant_branch(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                VarDecl("view", MethodCall(Name("d"), "values")),
                If(
                    BinOp("==", Call("len", (Name("view"),)), Literal(2)),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_saved_items_view_iterates_key_value_tuples(self):
        env_result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                VarDecl("view", MethodCall(Name("d"), "items")),
            ]
        )
        view = env_result.env.lookup("view")
        self.assertIsNotNone(view)
        self.assertEqual(view.value.type_set.to_storage_type(), "dict_items[str, int64]")

        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("out", TupleLiteral((Literal(""), Literal(0)))),
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                VarDecl("view", MethodCall(Name("d"), "items")),
                For(("key", "value"), Name("view"), [Assign("out", TupleLiteral((Name("key"), Name("value"))))]),
                Return(Name("out")),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, int64]")

    def test_dict_values_view_iterates_value_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("out", Literal(0)),
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                For(
                    "value",
                    MethodCall(Name("d"), "values"),
                    [Assign("out", Name("value"))],
                ),
                Return(Name("out")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_dict_keys_view_iterates_key_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("out", Literal("")),
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                For(
                    "key",
                    MethodCall(Name("d"), "keys"),
                    [Assign("out", Name("key"))],
                ),
                Return(Name("out")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_dict_keys_view_participates_in_len_and_membership(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                VarDecl("n", Call("len", (MethodCall(Name("d"), "keys"),))),
                VarDecl("has", BinOp("in", Literal("a"), MethodCall(Name("d"), "keys"))),
                Return(TupleLiteral((Name("n"), Name("has")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[int64, bool]")

    def test_dict_keys_view_rejects_arguments(self):
        with self.assertRaisesRegex(TypeFlowError, "dict.keys expects 0 arguments"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                    Return(MethodCall(Name("d"), "keys", (Literal(1),))),
                ]
            )

    def test_dict_items_view_iterates_key_value_tuples(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("out", Literal(0)),
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                For(
                    ("key", "value"),
                    MethodCall(Name("d"), "items"),
                    [Assign("out", TupleLiteral((Name("key"), Name("value"))))],
                ),
                Return(Name("out")),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, int64]")

    def test_dict_remove_builtin_returns_bool_and_checks_key_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                Return(MethodCall(Name("d"), "remove", (Literal("a"),))),
            ]
        )

        self.assertEqual(result.return_type, "bool")

        with self.assertRaisesRegex(TypeFlowError, "dict.remove cannot accept key type int64"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                    Return(MethodCall(Name("d"), "remove", (Literal(1),))),
                ]
            )

    def test_for_loop_over_dict_iterates_keys(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("out", Literal("")),
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)), (Literal("b"), Literal(2))))),
                For(
                    "key",
                    Name("d"),
                    [Assign("out", Name("key"))],
                ),
                Return(Name("out")),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_iter_builtin_returns_saved_iterator(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("out", Literal(0)),
                VarDecl("it", Call("iter", (ListLiteral((Literal(1), Literal(2))),))),
                For(
                    "item",
                    Name("it"),
                    [Assign("out", Name("item"))],
                ),
                Return(Name("out")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_set_add_and_pop_builtin_methods(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1),))),
                ExprStmt(MethodCall(Name("s"), "add", (Literal(2),))),
                Return(MethodCall(Name("s"), "pop")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_set_update_static_fact_and_mutation_effect(self):
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("s", "set[int64]"),),
            body=(
                ExprStmt(MethodCall(Name("s"), "update", (SetLiteral((Literal(2), Literal(3))),))),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        engine = TypeFlowEngine(functions=(mutate,))
        result = engine.analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1),))),
                ExprStmt(MethodCall(Name("s"), "update", (SetLiteral((Literal(2), Literal(3))),))),
                If(
                    BinOp("in", Literal(3), Name("s")),
                    [Return(Call("len", (Name("s"),)))],
                    [Return(Literal(False))],
                ),
            ]
        )
        engine.analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1),))),
                ExprStmt(Call("mutate", (Name("s"),))),
            ]
        )

        self.assertEqual(result.return_type, "int64")
        self.assertTrue(any(summary.effects.mutates_params == frozenset({0}) for summary in engine._summaries.values()))

    def test_set_copy_preserves_static_facts_without_aliasing_original(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1), Literal(2)))),
                VarDecl("copied", MethodCall(Name("s"), "copy")),
                ExprStmt(MethodCall(Name("s"), "add", (Literal(3),))),
                If(
                    BinOp("in", Literal(3), Name("copied")),
                    [Return(Literal("bad"))],
                    [Return(Call("len", (Name("copied"),)))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_set_union_intersection_and_difference_return_static_sets(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1), Literal(2)))),
                VarDecl("u", MethodCall(Name("s"), "union", (SetLiteral((Literal(2), Literal(3))),))),
                VarDecl("i", MethodCall(Name("u"), "intersection", (SetLiteral((Literal(3), Literal(4))),))),
                VarDecl("d", MethodCall(Name("u"), "difference", (SetLiteral((Literal(1), Literal(3))),))),
                Return(TupleLiteral((BinOp("in", Literal(3), Name("u")), BinOp("in", Literal(3), Name("i")), BinOp("in", Literal(2), Name("d"))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[bool, bool, bool]")

    def test_set_issubset_and_isdisjoint_static_results_prune_branches(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1), Literal(2)))),
                If(
                    MethodCall(Name("s"), "issubset", (SetLiteral((Literal(1), Literal(2), Literal(3))),)),
                    [
                        If(
                            MethodCall(Name("s"), "isdisjoint", (SetLiteral((Literal(4),)),)),
                            [Return(Literal("known"))],
                            [Return(Literal(0))],
                        )
                    ],
                    [Return(Literal(False))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_set_update_and_relation_methods_check_element_types(self):
        with self.assertRaisesRegex(TypeFlowError, "set.update cannot accept element type str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("s", SetLiteral((Literal(1),))),
                    Return(MethodCall(Name("s"), "update", (SetLiteral((Literal("bad"),)),))),
                ]
            )

        with self.assertRaisesRegex(TypeFlowError, "set.union cannot accept element type str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("s", SetLiteral((Literal(1),))),
                    Return(MethodCall(Name("s"), "union", (SetLiteral((Literal("bad"),)),))),
                ]
            )

    def test_set_remove_builtin_returns_bool(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1),))),
                Return(MethodCall(Name("s"), "remove", (Literal(1),))),
            ]
        )

        self.assertEqual(result.return_type, "bool")

    def test_set_add_preserves_static_membership_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1),))),
                ExprStmt(MethodCall(Name("s"), "add", (Literal(2),))),
                If(
                    BinOp("in", Literal(2), Name("s")),
                    [Return(Literal("known"))],
                    [Return(Literal(0))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_set_discard_updates_static_membership_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1), Literal(2)))),
                ExprStmt(MethodCall(Name("s"), "discard", (Literal(2),))),
                If(
                    BinOp("in", Literal(2), Name("s")),
                    [Return(Literal(0))],
                    [Return(Literal("gone"))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_set_clear_preserves_static_len_fact(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("s", SetLiteral((Literal(1), Literal(2)))),
                ExprStmt(MethodCall(Name("s"), "clear")),
                If(
                    BinOp("==", Call("len", (Name("s"),)), Literal(0)),
                    [Return(Literal("empty"))],
                    [Return(Literal(1))],
                ),
            ]
        )

        self.assertEqual(result.return_type, "str")

    def test_list_index_assignment_checks_value_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                IndexAssign(Name("xs"), Literal(0), Literal(2)),
                Return(IndexAccess(Name("xs"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_list_index_assignment_rejects_wrong_value_type(self):
        with self.assertRaisesRegex(TypeFlowError, "cannot assign str to indexed element type int64"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    IndexAssign(Name("xs"), Literal(0), Literal("bad")),
                ]
            )

    def test_dict_index_assignment_checks_key_and_value_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("d", DictLiteral(((Literal("a"), Literal(1)),))),
                IndexAssign(Name("d"), Literal("b"), Literal(2)),
                Return(IndexAccess(Name("d"), Literal("a"))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_list_slice_assignment_checks_iterable_element_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal(2)))),
                IndexAssign(Name("xs"), SliceExpr(Literal(0), Literal(1)), ListLiteral((Literal(3),))),
                Return(IndexAccess(Name("xs"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_list_slice_assignment_updates_precise_position_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("old"), Literal(False), Literal(2)))),
                VarDecl("alias", Name("xs")),
                IndexAssign(Name("xs"), SliceExpr(Literal(1), Literal(2)), ListLiteral((Literal("new"), Literal(False)))),
                Return(TupleLiteral((IndexAccess(Name("alias"), Literal(1)), IndexAccess(Name("alias"), Literal(2))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, bool]")

    def test_list_extended_slice_assignment_updates_precise_position_facts(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1), Literal("middle"), Literal(2)))),
                IndexAssign(Name("xs"), SliceExpr(Literal(0), Literal(3), Literal(2)), ListLiteral((Literal("left"), Literal("right")))),
                Return(TupleLiteral((IndexAccess(Name("xs"), Literal(0)), IndexAccess(Name("xs"), Literal(2))))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[str, str]")

    def test_list_slice_assignment_rejects_wrong_element_type(self):
        with self.assertRaisesRegex(TypeFlowError, "list slice assignment cannot accept element type str"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("xs", ListLiteral((Literal(1),))),
                    IndexAssign(Name("xs"), SliceExpr(None, None), ListLiteral((Literal("bad"),))),
                ]
            )

    def test_tuple_slice_assignment_is_rejected(self):
        with self.assertRaisesRegex(TypeFlowError, "slice assignment is not valid for tuple"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("t", TupleLiteral((Literal(1), Literal("s")))),
                    IndexAssign(Name("t"), SliceExpr(None, None), TupleLiteral((Literal(2),))),
                ]
            )

    def test_tuple_index_assignment_is_rejected(self):
        with self.assertRaisesRegex(TypeFlowError, "tuple index assignment"):
            TypeFlowEngine().analyze_cfg(
                [
                    VarDecl("t", TupleLiteral((Literal(1), Literal("s")))),
                    IndexAssign(Name("t"), Literal(0), Literal(2)),
                ]
            )

    def test_sequence_protocol_index_assignment_uses_setitem(self):
        seq = ClassDef(
            name="Seq",
            methods=(
                FunctionDef(
                    name="__setitem__",
                    params=(
                        FunctionParam("self", "Seq"),
                        FunctionParam("index", "int64"),
                        FunctionParam("value", "str"),
                    ),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(seq,)).analyze_cfg(
            [
                VarDecl("seq", NewObject("Seq")),
                IndexAssign(Name("seq"), Literal(0), Literal("item")),
                Return(Literal(None)),
            ]
        )

        self.assertEqual(result.return_type, "NoneType")

        with self.assertRaisesRegex(TypeFlowError, "index assignment is not valid"):
            TypeFlowEngine(classes=(seq,)).analyze_cfg(
                [
                    VarDecl("seq", NewObject("Seq")),
                    IndexAssign(Name("seq"), Literal(0), Literal(1)),
                ]
            )

    def test_sequence_protocol_index_assignment_falls_back_to_ref_getitem(self):
        seq = ClassDef(
            name="RefSeq",
            methods=(
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "RefSeq"), FunctionParam("index", "int64")),
                    body=(Return(RefOf(Name("self"))),),
                    return_annotation="ref[RefSeq]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(seq,)).analyze_cfg(
            [
                VarDecl("seq", NewObject("RefSeq")),
                IndexAssign(Name("seq"), Literal(0), NewObject("RefSeq")),
                Return(Literal(None)),
            ]
        )

        self.assertEqual(result.return_type, "NoneType")

    def test_sequence_getitem_returning_ref_is_addressable_lvalue(self):
        seq = ClassDef(
            name="Seq",
            fields=(FieldDef("value", "int64"),),
            methods=(
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "Seq"), FunctionParam("index", "int64")),
                    body=(Return(RefOf(FieldAccess(Name("self"), "value"))),),
                    return_annotation="ref[int64]",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(seq,)).analyze_cfg(
            [
                VarDecl("seq", NewObject("Seq")),
                VarDecl("item", RefOf(IndexAccess(Name("seq"), Literal(0)), target_type="ref[int64]")),
                Return(Literal(None)),
            ]
        )

        self.assertEqual(result.return_type, "NoneType")

    def test_sequence_protocol_slice_index_uses_getitem_and_setitem(self):
        window = ClassDef(
            name="Window",
            fields=(FieldDef("value", "int64"),),
            methods=(
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "Window"), FunctionParam("index", "slice")),
                    body=(Return(FieldAccess(Name("index"), "start")),),
                    return_annotation="int64",
                ),
                FunctionDef(
                    name="__setitem__",
                    params=(
                        FunctionParam("self", "Window"),
                        FunctionParam("index", "slice"),
                        FunctionParam("value", "int64"),
                    ),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(window,)).analyze_cfg(
            [
                VarDecl("window", NewObject("Window")),
                VarDecl("item", IndexAccess(Name("window"), SliceExpr(Literal(1), Literal(3)))),
                IndexAssign(Name("window"), SliceExpr(None, Literal(2)), Literal(9)),
                Return(Name("item")),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_ref_like_sequence_receiver_uses_referenced_object_protocol(self):
        seq = ClassDef(
            name="Seq",
            fields=(FieldDef("value", "int64"),),
            methods=(
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "Seq"), FunctionParam("index", "int64")),
                    body=(Return(FieldAccess(Name("self"), "value")),),
                    return_annotation="int64",
                ),
                FunctionDef(
                    name="__setitem__",
                    params=(
                        FunctionParam("self", "Seq"),
                        FunctionParam("index", "int64"),
                        FunctionParam("value", "int64"),
                    ),
                    body=(Return(Literal(None)),),
                    return_annotation="NoneType",
                ),
            ),
        )

        result = TypeFlowEngine(classes=(seq,)).analyze_cfg(
            [
                VarDecl("seq", NewObject("Seq")),
                VarDecl("seq_ref", RefOf(Name("seq"), target_type="ref[Seq]")),
                IndexAssign(Name("seq_ref"), Literal(0), Literal(4)),
                Return(IndexAccess(Name("seq_ref"), Literal(0))),
            ]
        )

        self.assertEqual(result.return_type, "int64")

    def test_sequence_protocol_index_assignment_requires_ref_getitem_without_setitem(self):
        seq = ClassDef(
            name="ReadSeq",
            methods=(
                FunctionDef(
                    name="__getitem__",
                    params=(FunctionParam("self", "ReadSeq"), FunctionParam("index", "int64")),
                    body=(Return(Literal("item")),),
                    return_annotation="str",
                ),
            ),
        )

        with self.assertRaisesRegex(TypeFlowError, "requires __getitem__ returning ref\\[T\\]"):
            TypeFlowEngine(classes=(seq,)).analyze_cfg(
                [
                    VarDecl("seq", NewObject("ReadSeq")),
                    IndexAssign(Name("seq"), Literal(0), Literal("new")),
                ]
            )

    def test_function_index_assignment_effect_marks_parameter_mutated(self):
        mutate = FunctionDef(
            name="mutate",
            params=(FunctionParam("xs", "list[int64]"),),
            body=(
                IndexAssign(Name("xs"), Literal(0), Literal(2)),
                Return(Literal(None)),
            ),
            return_annotation="NoneType",
        )
        engine = TypeFlowEngine(functions=(mutate,))

        engine.analyze_cfg(
            [
                VarDecl("xs", ListLiteral((Literal(1),))),
                ExprStmt(Call("mutate", (Name("xs"),))),
            ]
        )

        self.assertTrue(any(summary.effects.mutates_params == frozenset({0}) for summary in engine._summaries.values()))


if __name__ == "__main__":
    unittest.main()
