import json
import unittest
from pathlib import Path

from typeflow.fixtures import run_fixture


class TypeFlowFixtureTests(unittest.TestCase):
    def test_module_import_symbol_fixture_does_not_require_duplicate_imports(self):
        outcome = run_fixture(
            {
                "name": "module-import-symbol-no-duplicate-imports",
                "modules": [
                    {
                        "name": "lib",
                        "functions": [
                            {
                                "name": "make",
                                "return": "str",
                                "body": [{"kind": "return", "value": "ready"}],
                            }
                        ],
                    },
                    {"name": "app", "import_symbols": {"make": "lib.make"}},
                ],
                "module": "app",
                "statements": [
                    {"kind": "return", "value": {"kind": "call", "name": "make"}},
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_module_import_symbol_fixture_uses_known_module_prefix_for_dotted_symbol(self):
        outcome = run_fixture(
            {
                "name": "module-import-symbol-dotted-export",
                "modules": [
                    {
                        "name": "lib",
                        "functions": [
                            {
                                "name": "nested.make",
                                "return": "str",
                                "body": [{"kind": "return", "value": "ready"}],
                            }
                        ],
                    },
                    {"name": "app", "import_symbols": {"make": "lib.nested.make"}},
                ],
                "module": "app",
                "statements": [
                    {"kind": "return", "value": {"kind": "call", "name": "make"}},
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_pass_statement_fixture_is_noop(self):
        outcome = run_fixture(
            {
                "name": "pass-noop",
                "statements": [
                    {"kind": "pass"},
                    {"kind": "return", "value": 1},
                ],
            }
        )

        self.assertEqual(outcome.return_type, "int64")

    def test_function_generic_bindings_fixture_materializes_type_parameter(self):
        outcome = run_fixture(
            {
                "name": "function-generic-bindings",
                "functions": [
                    {
                        "name": "materialized_type",
                        "generic_bindings": {"T": "int64"},
                        "body": [
                            {"kind": "return", "value": {"kind": "name", "name": "T"}},
                        ],
                    }
                ],
                "statements": [
                    {"kind": "return", "value": {"kind": "call", "name": "materialized_type"}},
                ],
            }
        )

        self.assertEqual(outcome.return_type, "type[int64]")

    def test_function_param_child_delete_fixture_accepts_string_shorthand(self):
        outcome = run_fixture(
            {
                "name": "delete-shorthand",
                "classes": [
                    {"name": "Box", "fields": [{"name": "slot", "annotation": "int64"}]},
                ],
                "functions": [
                    {
                        "name": "delete_slot",
                        "params": [{"name": "box", "annotation": "Box"}],
                        "return": "NoneType",
                        "external": True,
                        "param_field_deletes": ["box.slot"],
                    }
                ],
                "statements": [
                    {"kind": "var", "name": "box", "initializer": {"kind": "new", "class": "Box"}},
                    {
                        "kind": "expr",
                        "expr": {"kind": "call", "name": "delete_slot", "args": [{"kind": "name", "name": "box"}]},
                    },
                    {
                        "kind": "return",
                        "value": {"kind": "field", "receiver": {"kind": "name", "name": "box"}, "field": "slot"},
                    },
                ],
                "error_contains": "field slot has been deleted",
            }
        )

        self.assertEqual(outcome.diagnostics, ("field slot has been deleted",))

    def test_function_param_child_delete_fixture_accepts_dynamic_index_param_shorthand(self):
        outcome = run_fixture(
            {
                "name": "delete-dynamic-index-param-shorthand",
                "classes": [
                    {"name": "Box", "fields": []},
                ],
                "functions": [
                    {
                        "name": "delete_at",
                        "params": [
                            {"name": "refs", "annotation": "list[ref[Box]]"},
                            {"name": "index", "annotation": "int64"},
                        ],
                        "return": "NoneType",
                        "external": True,
                        "param_index_deletes": ["refs[param:index]"],
                    }
                ],
                "statements": [
                    {"kind": "var", "name": "first", "initializer": {"kind": "new", "class": "Box"}},
                    {"kind": "var", "name": "second", "initializer": {"kind": "new", "class": "Box"}},
                    {
                        "kind": "var",
                        "name": "refs",
                        "annotation": "list[ref[Box]]",
                        "initializer": {
                            "kind": "list",
                            "elements": [
                                {"kind": "ref", "target": {"kind": "name", "name": "first"}},
                                {"kind": "ref", "target": {"kind": "name", "name": "second"}},
                            ],
                        },
                    },
                    {
                        "kind": "expr",
                        "expr": {"kind": "call", "name": "delete_at", "args": [{"kind": "name", "name": "refs"}, 1]},
                    },
                    {
                        "kind": "return",
                        "value": {
                            "kind": "index",
                            "receiver": {"kind": "name", "name": "refs"},
                            "index": 1,
                        },
                    },
                ],
                "error_contains": "index slot has been deleted",
            }
        )

        self.assertEqual(outcome.diagnostics, ("index slot has been deleted",))

    def test_function_param_index_write_fixture_accepts_dynamic_index_param_shorthand(self):
        outcome = run_fixture(
            {
                "name": "write-dynamic-index-param-shorthand",
                "functions": [
                    {
                        "name": "write_at",
                        "params": [
                            {"name": "items", "annotation": "list[variant[int64, str]]"},
                            {"name": "index", "annotation": "int64"},
                        ],
                        "return": "NoneType",
                        "external": True,
                        "effects": {"mutates_params": ["items"]},
                        "param_index_writes": {"items[param:index]": "str"},
                    }
                ],
                "statements": [
                    {
                        "kind": "var",
                        "name": "items",
                        "initializer": {"kind": "list", "elements": [1, "old"]},
                    },
                    {
                        "kind": "expr",
                        "expr": {"kind": "call", "name": "write_at", "args": [{"kind": "name", "name": "items"}, 0]},
                    },
                    {
                        "kind": "return",
                        "value": {
                            "kind": "index",
                            "receiver": {"kind": "name", "name": "items"},
                            "index": 0,
                        },
                    },
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_function_param_index_write_fixture_accepts_static_index_shorthand(self):
        outcome = run_fixture(
            {
                "name": "write-static-index-shorthand",
                "functions": [
                    {
                        "name": "write_second",
                        "params": [{"name": "items", "annotation": "list[variant[int64, str]]"}],
                        "return": "NoneType",
                        "external": True,
                        "effects": {"mutates_params": ["items"]},
                        "param_index_writes": {"items[1]": "str"},
                    }
                ],
                "statements": [
                    {
                        "kind": "var",
                        "name": "items",
                        "initializer": {"kind": "list", "elements": [1, "old"]},
                    },
                    {
                        "kind": "expr",
                        "expr": {"kind": "call", "name": "write_second", "args": [{"kind": "name", "name": "items"}]},
                    },
                    {
                        "kind": "return",
                        "value": {
                            "kind": "index",
                            "receiver": {"kind": "name", "name": "items"},
                            "index": 1,
                        },
                    },
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_function_param_index_write_fixture_accepts_dynamic_index_param_dict_item(self):
        outcome = run_fixture(
            {
                "name": "write-dynamic-index-param-dict-item",
                "functions": [
                    {
                        "name": "write_at",
                        "params": [
                            {"name": "items", "annotation": "list[variant[int64, str]]"},
                            {"name": "index", "annotation": "int64"},
                        ],
                        "return": "NoneType",
                        "external": True,
                        "effects": {"mutates_params": ["items"]},
                        "param_index_writes": [
                            {"param_name": "items", "index": "param:index", "annotation": "str"}
                        ],
                    }
                ],
                "statements": [
                    {
                        "kind": "var",
                        "name": "items",
                        "initializer": {"kind": "list", "elements": [1, "old"]},
                    },
                    {
                        "kind": "expr",
                        "expr": {"kind": "call", "name": "write_at", "args": [{"kind": "name", "name": "items"}, 1]},
                    },
                    {
                        "kind": "return",
                        "value": {
                            "kind": "index",
                            "receiver": {"kind": "name", "name": "items"},
                            "index": 1,
                        },
                    },
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_function_param_index_field_write_fixture_accepts_dynamic_index_param_shorthand(self):
        outcome = run_fixture(
            {
                "name": "write-dynamic-index-param-field-shorthand",
                "classes": [
                    {"name": "Inner", "fields": [{"name": "value", "annotation": "variant[int64, str]"}]},
                    {"name": "Box", "fields": [{"name": "inner", "annotation": "Inner"}]},
                ],
                "functions": [
                    {
                        "name": "write_inner",
                        "params": [
                            {"name": "items", "annotation": "list[Box]"},
                            {"name": "index", "annotation": "int64"},
                        ],
                        "return": "NoneType",
                        "external": True,
                        "effects": {"mutates_params": ["items"]},
                        "param_index_field_writes": {"items[param:index].inner.value": "str"},
                    }
                ],
                "statements": [
                    {"kind": "var", "name": "first_inner", "initializer": {"kind": "new", "class": "Inner"}},
                    {"kind": "var", "name": "second_inner", "initializer": {"kind": "new", "class": "Inner"}},
                    {"kind": "var", "name": "first", "initializer": {"kind": "new", "class": "Box"}},
                    {"kind": "var", "name": "second", "initializer": {"kind": "new", "class": "Box"}},
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "first_inner"},
                        "field": "value",
                        "value": 1,
                    },
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "second_inner"},
                        "field": "value",
                        "value": 2,
                    },
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "first"},
                        "field": "inner",
                        "value": {"kind": "name", "name": "first_inner"},
                    },
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "second"},
                        "field": "inner",
                        "value": {"kind": "name", "name": "second_inner"},
                    },
                    {
                        "kind": "var",
                        "name": "items",
                        "initializer": {
                            "kind": "list",
                            "elements": [
                                {"kind": "name", "name": "first"},
                                {"kind": "name", "name": "second"},
                            ],
                        },
                    },
                    {
                        "kind": "expr",
                        "expr": {
                            "kind": "call",
                            "name": "write_inner",
                            "args": [{"kind": "name", "name": "items"}, 1],
                        },
                    },
                    {
                        "kind": "return",
                        "value": {
                            "kind": "field",
                            "receiver": {
                                "kind": "field",
                                "receiver": {
                                    "kind": "index",
                                    "receiver": {"kind": "name", "name": "items"},
                                    "index": 1,
                                },
                                "field": "inner",
                            },
                            "field": "value",
                        },
                    },
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_function_return_summary_fixture_accepts_dynamic_index_param_dict_item(self):
        outcome = run_fixture(
            {
                "name": "return-dynamic-index-param-dict-item",
                "functions": [
                    {
                        "name": "pick",
                        "params": [
                            {"name": "items", "annotation": "list[variant[int64, str]]"},
                            {"name": "index", "annotation": "int64"},
                        ],
                        "return": "variant[int64, str]",
                        "external": True,
                        "return_param_index": {"param_name": "items", "index": "param:index"},
                    }
                ],
                "statements": [
                    {
                        "kind": "var",
                        "name": "items",
                        "initializer": {"kind": "list", "elements": [1, "two"]},
                    },
                    {
                        "kind": "return",
                        "value": {
                            "kind": "call",
                            "name": "pick",
                            "args": [{"kind": "name", "name": "items"}, 1],
                        },
                    },
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_function_return_summary_fixture_accepts_string_shorthand(self):
        outcome = run_fixture(
            {
                "name": "return-shorthand",
                "classes": [
                    {"name": "Box", "fields": [{"name": "slot", "annotation": "variant[int64, str]"}]},
                ],
                "functions": [
                    {
                        "name": "read_slot",
                        "params": [{"name": "box", "annotation": "Box"}],
                        "return": "variant[int64, str]",
                        "external": True,
                        "return_param_field": "box.slot",
                    }
                ],
                "statements": [
                    {"kind": "var", "name": "box", "initializer": {"kind": "new", "class": "Box"}},
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "box"},
                        "field": "slot",
                        "value": "s",
                    },
                    {
                        "kind": "return",
                        "value": {"kind": "call", "name": "read_slot", "args": [{"kind": "name", "name": "box"}]},
                    },
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_function_return_summary_fixture_accepts_dynamic_index_param_shorthand(self):
        outcome = run_fixture(
            {
                "name": "return-dynamic-index-param-shorthand",
                "classes": [
                    {"name": "Holder", "fields": [{"name": "value", "annotation": "variant[int64, str]"}]},
                    {"name": "Box", "fields": [{"name": "items", "annotation": "list[Holder]"}]},
                ],
                "functions": [
                    {
                        "name": "read_at_value",
                        "params": [
                            {"name": "box", "annotation": "Box"},
                            {"name": "index", "annotation": "int64"},
                        ],
                        "return": "variant[int64, str]",
                        "external": True,
                        "return_param_field_index_param_field": "box.items[param:index].value",
                    }
                ],
                "statements": [
                    {"kind": "var", "name": "first", "initializer": {"kind": "new", "class": "Holder"}},
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "first"},
                        "field": "value",
                        "value": 1,
                    },
                    {"kind": "var", "name": "second", "initializer": {"kind": "new", "class": "Holder"}},
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "second"},
                        "field": "value",
                        "value": "ready",
                    },
                    {"kind": "var", "name": "box", "initializer": {"kind": "new", "class": "Box"}},
                    {
                        "kind": "field_assign",
                        "receiver": {"kind": "name", "name": "box"},
                        "field": "items",
                        "value": {
                            "kind": "list",
                            "elements": [
                                {"kind": "name", "name": "first"},
                                {"kind": "name", "name": "second"},
                            ],
                        },
                    },
                    {
                        "kind": "return",
                        "value": {
                            "kind": "call",
                            "name": "read_at_value",
                            "args": [{"kind": "name", "name": "box"}, 1],
                        },
                    },
                ],
            }
        )

        self.assertEqual(outcome.return_type, "str")

    def test_typeflow_golden_fixtures(self):
        fixture_dir = Path(__file__).resolve().parents[1] / "fixtures" / "typeflow"
        for path in sorted(fixture_dir.glob("*.json")):
            cases = json.loads(path.read_text())
            for case in cases:
                with self.subTest(fixture=path.name, case=case["name"]):
                    run_fixture(case)


if __name__ == "__main__":
    unittest.main()
