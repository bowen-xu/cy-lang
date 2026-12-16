import unittest

from cyc.hir.candidate_outcomes import CandidateMismatch
from cyc.hir.nodes import (
    HirDecorator,
    HirFunction,
    HirGenericParam,
    HirParam,
    HirPrimitiveType,
    HirScope,
    HirUnionType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.overloader import ImportBinding, ImportBindingGroup, ScopeBinding, apply_binding_to_scope


I64 = HirPrimitiveType(PrimitiveKind.INT64)
I32 = HirPrimitiveType(PrimitiveKind.INT32)
F64 = HirPrimitiveType(PrimitiveKind.FLOAT64)
BOOL = HirPrimitiveType(PrimitiveKind.BOOL)
STR = HirUnresolvedType("str")


def resolve_type(t):
    if isinstance(t, HirUnresolvedType):
        return {
            "int64": I64,
            "int32": I32,
            "float64": F64,
            "bool": BOOL,
            "str": STR,
        }.get(t.name, t)
    return t


def check_exact_assignable(declared, inferred):
    declared = resolve_type(declared)
    inferred = resolve_type(inferred)
    if repr(declared) != repr(inferred):
        raise CandidateMismatch(f"{inferred} is not assignable to {declared}")


_NO_PARAM = object()


def overload_decorators(enabled: bool):
    return [HirDecorator("overload")] if enabled else []


def func(name, typ=_NO_PARAM, *, overload=False, returns=None, default=False):
    params = []
    if typ is not _NO_PARAM:
        params.append(HirParam(
            name="x",
            type_annotation=None if typ is None else typ,
            default=object() if default else None,
        ))
    f = HirFunction(
        name=name,
        params=params,
        return_type=returns or I64,
        decorators=["overload"] if overload else [],
        decorator_calls=overload_decorators(overload),
    )
    return f


def func_with_params(name, params, *, overload=False):
    return HirFunction(
        name=name,
        params=[
            HirParam(
                name=param_name,
                type_annotation=param_type,
                default=object() if has_default else None,
            )
            for param_name, param_type, has_default in params
        ],
        return_type=I64,
        decorators=["overload"] if overload else [],
        decorator_calls=overload_decorators(overload),
    )


def resolve(scope, name, args):
    overloads = scope.lookup_overloads(name)
    if overloads is None:
        return None
    return overloads.resolve(
        args,
        resolve_type=resolve_type,
        check_assignable=check_exact_assignable,
    )


class ScopeOverloaderTests(unittest.TestCase):
    def test_internal_assignability_failures_are_not_candidate_mismatches(self) -> None:
        scope = HirScope(parent=None)
        candidate = func("pick", I64)
        scope.add_definition(candidate)
        overloads = scope.lookup_overloads("pick")

        for internal_error in (AttributeError, RuntimeError):
            with self.subTest(internal_error=internal_error.__name__):
                def broken_assignability(_declared: object, _inferred: object) -> None:
                    raise internal_error("broken semantic state")

                with self.assertRaises(internal_error):
                    overloads.resolve(
                        [I64],
                        resolve_type=resolve_type,
                        check_assignable=broken_assignability,
                    )

    def test_plain_def_overwrites_previous_overload_set(self):
        scope = HirScope(parent=None)

        add_i64 = func("add", I64, overload=True)
        add_f64 = func("add", F64, overload=True)
        add_any = func("add", None)
        add_i32 = func("add", I32, overload=True)

        scope.add_definition(add_i64)
        scope.add_definition(add_f64)
        self.assertIs(resolve(scope, "add", [F64]), add_f64)

        scope.add_definition(add_any)
        self.assertIs(resolve(scope, "add", [F64]), add_any)
        self.assertIs(resolve(scope, "add", [I64]), add_any)

        scope.add_definition(add_i32)
        self.assertIs(resolve(scope, "add", [I32]), add_i32)
        self.assertIs(resolve(scope, "add", [F64]), add_any)
        self.assertEqual(scope.lookup_overloads("add").funcs, [add_any, add_i32])

    def test_plain_def_can_start_fresh_overload_set(self):
        scope = HirScope(parent=None)

        old_i64 = func("pick", I64, overload=True)
        fresh_f64 = func("pick", F64)
        fresh_bool = func("pick", BOOL, overload=True)

        scope.add_definition(old_i64)
        scope.add_definition(fresh_f64)
        scope.add_definition(fresh_bool)

        overloads = scope.lookup_overloads("pick")
        self.assertEqual(overloads.kind, "overwrite")
        self.assertEqual(overloads.funcs, [fresh_f64, fresh_bool])

        self.assertIsNone(resolve(scope, "pick", [I64]))
        self.assertIs(resolve(scope, "pick", [F64]), fresh_f64)
        self.assertIs(resolve(scope, "pick", [BOOL]), fresh_bool)

    def test_last_matching_candidate_wins_inside_final_set(self):
        scope = HirScope(parent=None)
        broad = func("pick", I64, overload=True, default=True)
        exact = func("pick", I64, overload=True)

        scope.add_definition(broad)
        scope.add_definition(exact)

        self.assertIs(resolve(scope, "pick", [I64]), exact)

    def test_ambiguous_default_parameter_matches_use_latest_candidate(self):
        scope = HirScope(parent=None)
        first = func_with_params("foo", [("x", I64, False), ("y", F64, True)])
        second = func_with_params("foo", [("x", I64, False)], overload=True)
        third = func_with_params("foo", [("x", I64, False), ("y", BOOL, True)], overload=True)

        scope.add_definition(first)
        scope.add_definition(second)
        scope.add_definition(third)

        self.assertIs(resolve(scope, "foo", [I64]), third)

    def test_generic_constraints_filter_candidates_before_latest_match(self):
        scope = HirScope(parent=None)
        broad = HirFunction(
            name="pick",
            generic_params=[HirGenericParam(name="T")],
            params=[HirParam(name="x", type_annotation=HirUnresolvedType("T"))],
            return_type=I64,
            decorators=["overload"],
            decorator_calls=overload_decorators(True),
        )
        constrained = HirFunction(
            name="pick",
            generic_params=[HirGenericParam(
                name="T",
                constraint=HirUnionType(members=[
                    HirUnresolvedType("int64"),
                    HirUnresolvedType("float64"),
                ]),
            )],
            params=[HirParam(name="x", type_annotation=HirUnresolvedType("T"))],
            return_type=I64,
            decorators=["overload"],
            decorator_calls=overload_decorators(True),
        )

        scope.add_definition(broad)
        scope.add_definition(constrained)

        self.assertIs(resolve(scope, "pick", [I64]), constrained)
        self.assertIs(resolve(scope, "pick", [STR]), broad)

    def test_resolution_uses_final_overload_set(self):
        scope = HirScope(parent=None)
        early = func("pick", I64, overload=True)
        later = func("pick", F64, overload=True)

        scope.add_definition(early)
        scope.add_definition(later)

        self.assertIs(resolve(scope, "pick", [I64]), early)
        self.assertIs(resolve(scope, "pick", [F64]), later)

    def test_child_scope_name_shadows_parent_overload_set(self):
        parent = HirScope(parent=None)
        child = HirScope(parent=parent)

        parent_i64 = func("f", I64, overload=True)
        child_f64 = func("f", F64, overload=True)
        parent.add_definition(parent_i64)
        child.add_definition(child_f64)

        self.assertIs(resolve(child, "f", [F64]), child_f64)
        self.assertIsNone(resolve(child, "f", [I64]))
        self.assertIs(resolve(parent, "f", [I64]), parent_i64)

    def test_child_definition_shadows_parent_for_all_calls(self):
        parent = HirScope(parent=None)
        child = HirScope(parent=parent)

        parent_i64 = func("f", I64, overload=True)
        child_f64 = func("f", F64, overload=True)
        parent.add_definition(parent_i64)
        child.add_definition(child_f64)

        self.assertIs(resolve(child, "f", [F64]), child_f64)
        self.assertIsNone(resolve(child, "f", [I64]))

    def test_import_materialization_clones_final_set_per_importer(self):
        source = HirScope(parent=None)
        source_f64 = func("add", F64, overload=True)
        source.add_definition(source_f64)

        importer_a = HirScope(parent=None)
        importer_b = HirScope(parent=None)
        source_overloads = source.lookup_overloads("add")
        importer_a.imports["add"] = ImportBinding("add", source_overloads)
        importer_b.imports["add"] = ImportBinding("add", source_overloads)

        add_str = func("add", STR, overload=True)
        add_bool = func("add", BOOL, overload=True)
        importer_a.add_definition(add_str)
        importer_b.add_definition(add_bool)

        imported_a = resolve(importer_a, "add", [F64])
        self.assertIsNot(imported_a, source_f64)
        self.assertEqual(imported_a.source_name, source_f64.source_name)
        self.assertIs(resolve(importer_a, "add", [STR]), add_str)
        self.assertIsNone(resolve(importer_a, "add", [BOOL]))

        imported_b = resolve(importer_b, "add", [F64])
        self.assertIsNot(imported_b, source_f64)
        self.assertEqual(imported_b.source_name, source_f64.source_name)
        self.assertIsNot(imported_a, imported_b)
        self.assertIs(resolve(importer_b, "add", [BOOL]), add_bool)
        self.assertIsNone(resolve(importer_b, "add", [STR]))

        self.assertIsNone(resolve(source, "add", [STR]))
        self.assertIsNone(resolve(source, "add", [BOOL]))

    def test_plain_def_on_imported_name_overwrites_import_for_all_calls(self):
        source = HirScope(parent=None)
        source_f64 = func("add", F64, overload=True)
        source.add_definition(source_f64)

        importer = HirScope(parent=None)
        importer.imports["add"] = ImportBinding("add", source.lookup_overloads("add"))

        local_any = func("add", None)
        importer.add_definition(local_any)

        self.assertIs(resolve(importer, "add", [F64]), local_any)

    def test_plain_def_on_imported_name_does_not_materialize_import(self):
        source = HirScope(parent=None)
        source_f64 = func("add", F64, overload=True)
        source.add_definition(source_f64)

        importer = HirScope(parent=None)
        importer.imports["add"] = ImportBinding("add", source.lookup_overloads("add"))

        local_any = func("add", None)
        importer.add_definition(local_any)

        overloads = importer.lookup_overloads("add")
        self.assertEqual(overloads.imported_from, [])
        self.assertIs(resolve(importer, "add", [F64]), local_any)
        self.assertEqual(overloads.funcs, [local_any])

    def test_plain_def_on_imported_name_starts_local_overload_set(self):
        source = HirScope(parent=None)
        source_f64 = func("add", F64, overload=True)
        source.add_definition(source_f64)

        importer = HirScope(parent=None)
        importer.imports["add"] = ImportBinding("add", source.lookup_overloads("add"))

        local_str = func("add", STR)
        local_bool = func("add", BOOL, overload=True)
        importer.add_definition(local_str)
        importer.add_definition(local_bool)

        overloads = importer.lookup_overloads("add")
        self.assertEqual(overloads.imported_from, [])
        self.assertEqual(overloads.funcs, [local_str, local_bool])

        self.assertIsNone(resolve(importer, "add", [F64]))
        self.assertIs(resolve(importer, "add", [STR]), local_str)
        self.assertIs(resolve(importer, "add", [BOOL]), local_bool)

    def test_import_binding_group_preserves_all_materialized_sources(self):
        source_a = HirScope(parent=None)
        source_b = HirScope(parent=None)
        source_a.add_definition(func("add", STR, overload=True))
        source_b.add_definition(func("add", BOOL, overload=True))

        importer = HirScope(parent=None)
        importer.imports["add"] = ImportBindingGroup(
            "add",
            [
                ImportBinding("add", source_a.lookup_overloads("add"), source_name="add"),
                ImportBinding("add", source_b.lookup_overloads("add"), source_name="add"),
            ],
        )

        overloads = importer.lookup_overloads("add")

        self.assertEqual([source.source_name for source in overloads.imported_from], ["add", "add"])
        self.assertEqual([repr(f.params[0].type_annotation) for f in overloads.funcs], ["Unresolved(str)", "bool"])
        self.assertIsNot(resolve(importer, "add", [STR]), source_a.lookup_overloads("add").funcs[0])
        self.assertIsNot(resolve(importer, "add", [BOOL]), source_b.lookup_overloads("add").funcs[0])

    def test_scope_binding_unifies_local_and_imported_overload_order(self):
        source = HirScope(parent=None)
        source.add_definition(func("pick", I64, default=True))

        importer = HirScope(parent=None)
        local_i64 = func("pick", I64)
        local_bool = func("pick", BOOL, overload=True)
        import_binding = ImportBinding("pick", source.lookup_overloads("pick"), source_name="pick")

        apply_binding_to_scope(importer, ScopeBinding("pick", "replace", local_i64))
        apply_binding_to_scope(importer, ScopeBinding("pick", "append", import_binding))
        apply_binding_to_scope(importer, ScopeBinding("pick", "append", local_bool))

        overloads = importer.lookup_overloads("pick")
        self.assertEqual([repr(f.params[0].type_annotation) for f in overloads.funcs], ["int64", "int64", "bool"])
        self.assertEqual(len(overloads.funcs[1].params), 1)
        self.assertIs(resolve(importer, "pick", [BOOL]), local_bool)
        self.assertIs(resolve(importer, "pick", [I64]), overloads.funcs[1])


if __name__ == "__main__":
    unittest.main()
