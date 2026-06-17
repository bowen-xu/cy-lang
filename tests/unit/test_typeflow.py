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
    Match,
    MatchCase,
    MatchPattern,
    MethodCall,
    ModuleDef,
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
)
from typeflow.domain import AbstractValue
from typeflow.functions import EffectSet
from typeflow.types import parse_type


class TypeFlowEngineTests(unittest.TestCase):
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

    def test_mixed_signed_unsigned_operator_promotes_to_signed_covering_width(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("left", Literal(255), annotation="uint8"),
                VarDecl("right", Literal(1), annotation="int8"),
                Return(BinOp("+", Name("left"), Name("right"))),
            ]
        )

        self.assertEqual(result.return_type, "int16")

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
        left = ModuleDef(name="left", imports=("right",))
        right = ModuleDef(name="right", imports=("left",))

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

        self.assertEqual(result.return_type, "variant[int64, tuple[int64, str]]")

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

        self.assertEqual(result.return_type, "variant[int64, tuple[int64, int64]]")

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

    def test_str_methods_check_argument_types(self):
        with self.assertRaisesRegex(TypeFlowError, "str.startswith cannot accept int64"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal("abc"), "startswith", (Literal(1),)))])

        with self.assertRaisesRegex(TypeFlowError, "str.replace expects 2 arguments"):
            TypeFlowEngine().analyze_cfg([Return(MethodCall(Literal("abc"), "replace", (Literal("a"),)))])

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

    def test_ref_pointer_arithmetic_returns_ref_type(self):
        result = TypeFlowEngine().analyze_cfg(
            [
                VarDecl("value", Literal(1)),
                VarDecl("p", RefOf(Name("value"))),
                Return(BinOp("+", Name("p"), Literal(1))),
            ]
        )

        self.assertEqual(result.return_type, "ref[int64]")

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

        self.assertEqual(result.return_type, "variant[bool, int64]")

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

        self.assertEqual(result.return_type, "variant[bool, int64, str]")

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

        self.assertEqual(result.return_type, "variant[bool, int64, str]")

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

        self.assertEqual(result.return_type, "variant[bool, int64, str]")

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

        self.assertEqual(result.return_type, "variant[NoneType, bool, int64]")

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

        self.assertEqual(result.return_type, "variant[NoneType, bool, int64]")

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

        with self.assertRaisesRegex(TypeFlowError, "cannot assign list\\[int64\\] to list\\[variant\\[int64, str\\]\\]"):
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

    def test_tuple_ordering_requires_comparable_element_types(self):
        with self.assertRaisesRegex(TypeFlowError, r"tuple\[int64, bool\] < tuple\[int64, bool\]"):
            TypeFlowEngine().analyze_cfg(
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
                Return(TupleLiteral((Name("x"), Name("y")))),
            ]
        )

        self.assertEqual(result.return_type, "tuple[float64, float64]")

    def test_mixed_numeric_arithmetic_promotes_to_float(self):
        result = TypeFlowEngine().analyze_cfg([Return(BinOp("/", Literal(1), Literal(2.0)))])

        self.assertEqual(result.return_type, "float64")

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

        self.assertEqual(result.return_type, "variant[int64, tuple[str, int64]]")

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
