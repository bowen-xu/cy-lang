import os
import tempfile
import textwrap
import unittest
from collections.abc import Callable
from typing import Final, cast
from unittest import mock

from cyc.codegen.callable_storage_meta import (
    bind_storage_value_metadata_from_meta,
    bind_tuple_metadata_from_meta,
    tuple_child_callable_storage_metadata,
)
from cyc.compiler import compile_file
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayIteratorType,
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefType,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirFuncType,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirReturn,
    HirSubscript,
    HirTupleIteratorType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_type_spelling
from cyc.mir import callable_storage_abi
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    CallableStorageAbiResolver,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.eh import (
    MirAggregateFreeInvokeTerminator,
    MirInvokeTerminator,
)
from cyc.mir.expression_helper_contract import callable_storage_metadata_for_abi
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirGlobalVar,
    MirInstr,
    MirModule,
    MirOperand,
    MirTypeObjectConstructorEntry,
    MirVar,
    Opcode,
)
from cyc.mir.lower import MirLowerer
from cyc.mir.module_abi import (
    ClassCallableFieldStorageMetadata,
    MirCallableAbiMetadata,
)
from cyc.vref_abi import type_object_constructor_argument_key
from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.unit import codegen_ir_helpers as ll
from tests.unit.codegen_ir_helpers import LLVMCodeGen

INT64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
CALLABLE_INT = HirFuncType(params=[INT64], return_type=INT64)
_STORAGE_WALK: Final[str] = "_walk_clean_callable_storage_abi"
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _lower_std_source_mir(source: str) -> tuple[HirModule, MirModule]:
    """Load, type-check with `std.cylib`, and lower a Cy snippet to MIR."""

    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(textwrap.dedent(source).lstrip())
        hir = load_semantic_hir(
            path,
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            include_entry_declarations=True,
        )
    mir = MirLowerer().lower_module(hir)
    return hir, mir


def _compile_std_source_ir(source: str) -> str:
    """Compile a Cy snippet using `std.cylib` through the full compiler pipeline."""

    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(textwrap.dedent(source).lstrip())
        return compile_file(
            path,
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            opt_level=0,
        )


def _called_function_names(function: MirFunction) -> set[str]:
    """Return all direct callee symbol names from both CALL instructions and invoke terminators."""

    names: set[str] = set()
    for block in function.blocks.values():
        for instr in block.instructions:
            if (
                instr.opcode == Opcode.CALL
                and instr.lhs is not None
                and isinstance(instr.lhs.value, str)
            ):
                names.add(instr.lhs.value)
        if isinstance(block.terminator, MirInvokeTerminator) and isinstance(
            block.terminator.callee.value, str
        ):
            names.add(block.terminator.callee.value)
    return names


def _cleanup_payloads(function: MirFunction, opcode: Opcode) -> list[dict[str, object]]:
    """Extract the same ABI metadata from normal cleanup instructions or cleanup terminators with exception edges."""

    aggregate_key = {
        Opcode.ARRAY_CTOR_CLEANUP: "array_type",
        Opcode.VARIANT_DESTROY: "variant_type",
    }.get(opcode)
    payloads: list[dict[str, object]] = []
    for block in function.blocks.values():
        for instruction in block.instructions:
            if not isinstance(instruction, MirInstr):
                continue
            if (
                instruction.opcode == opcode
                and instruction.rhs is not None
                and isinstance(instruction.rhs.value, dict)
            ):
                payloads.append(cast(dict[str, object], instruction.rhs.value))
        terminator = block.terminator
        if (
            aggregate_key is not None
            and isinstance(terminator, MirAggregateFreeInvokeTerminator)
            and aggregate_key in terminator.payload
        ):
            payloads.append(dict(terminator.payload))
    return payloads


def _class_field_storage_metadata(
    field_name: str,
    storage_abi: CallableStorageAbi | None,
) -> ClassCallableFieldStorageMetadata:
    """Construct recursive callable ABI metadata used by codegen class layout tests."""

    if storage_abi is None:
        raise AssertionError("test field must contain callable storage")
    return ClassCallableFieldStorageMetadata(
        clean_field_names=frozenset(),
        field_storage_abis={field_name: storage_abi},
    )


class CallableStorageAbiTests(unittest.TestCase):
    def _declare_cleanup_externs(self, codegen: LLVMCodeGen) -> None:
        i8_ptr = ll.create_pointer_type(codegen._int8)
        externs = {
            "cy_alloc": ll.create_function_type(i8_ptr, [codegen._int64, codegen._int64]),
            "cy_dealloc": ll.create_function_type(codegen._void, [i8_ptr]),
        }
        for name, fn_type in externs.items():
            if name not in codegen._llvm_module.globals:
                ll.create_function(codegen._llvm_module, fn_type, name)

    def _register_std_container_class(
        self,
        classes: dict[str, HirClass],
        name: str,
        template_name: str,
        type_args: list[HirType],
        fields: dict[str, HirType],
    ) -> HirUnresolvedType:
        members: list[HirVarDecl] = []
        for field_name, field_type in fields.items():
            decl = HirVarDecl(name=field_name, type_annotation=field_type)
            decl.resolved_type = field_type
            members.append(decl)
        cls = HirClass(name=name, members=members)
        cls.provenance.origin_module_name = "std"
        cls.provenance.is_std_prelude = True
        cls.is_generic_class_instance = True
        cls.generic_class_template = HirClass(name=template_name)
        cls.generic_type_args = list(type_args)
        cls.direct_field_types = dict(fields)
        cls.field_types = dict(fields)
        classes[name] = cls
        return HirUnresolvedType(name=name)

    def _std_list_type(
        self, classes: dict[str, HirClass], name: str, elem_type: HirType
    ) -> HirUnresolvedType:
        return self._register_std_container_class(
            classes,
            name,
            "list",
            [elem_type],
            {"__data": HirPtrType(inner=elem_type), "__len": INT64},
        )

    def _std_dict_type(
        self,
        classes: dict[str, HirClass],
        name: str,
        key_type: HirType,
        value_type: HirType,
    ) -> HirUnresolvedType:
        return self._register_std_container_class(
            classes,
            name,
            "dict",
            [key_type, value_type],
            {
                "__keys": HirPtrType(inner=key_type),
                "__values": HirPtrType(inner=value_type),
                "__len": INT64,
            },
        )

    def _std_set_type(
        self, classes: dict[str, HirClass], name: str, elem_type: HirType
    ) -> HirUnresolvedType:
        return self._register_std_container_class(
            classes,
            name,
            "set",
            [elem_type],
            {"__elems": HirPtrType(inner=elem_type), "__len": INT64},
        )

    def _deep_callable_storage_type(
        self,
    ) -> tuple[HirUnresolvedType, dict[str, HirClass]]:
        classes: dict[str, HirClass] = {}
        deep_tuple = HirTupleType(
            elements=[
                HirTupleType(
                    elements=[
                        HirTupleType(elements=[CALLABLE_INT]),
                    ]
                )
            ]
        )
        inner_dict = self._std_dict_type(classes, "dict__i64__deep_tuple", INT64, deep_tuple)
        outer_dict = self._std_dict_type(
            classes,
            "dict__i64__tuple_dict",
            INT64,
            HirTupleType(elements=[inner_dict]),
        )
        return outer_dict, classes

    def test_recursive_model_represents_deep_tuple_callable_storage(self):
        typ, classes = self._deep_callable_storage_type()

        abi = clean_callable_storage_abi_for_type(typ, classes=classes)

        self.assertIsNotNone(abi)
        self.assertEqual(
            abi.describe(),
            "fields(__values=ref(tuple(fields(__values=ref(tuple(tuple(tuple(callable(clean)))))))))",
        )
        self.assertTrue(abi.has_clean_callable())
        self.assertGreaterEqual(abi.legacy_field_depth(), 6)

    def test_recursive_model_represents_array_callable_storage(self):
        typ = HirArrayType(inner=CALLABLE_INT, size=2)

        abi = clean_callable_storage_abi_for_type(typ)

        self.assertIsNotNone(abi)
        self.assertEqual(abi.describe(), "array(callable(clean))")
        self.assertTrue(abi.has_clean_callable())

    def test_recursive_model_represents_nested_dict_callable_without_fixed_projection(self):
        classes: dict[str, HirClass] = {}
        inner_dict = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        typ = self._std_dict_type(classes, "dict__i64__dict_fn", INT64, inner_dict)

        abi = clean_callable_storage_abi_for_type(typ, classes=classes)

        self.assertIsNotNone(abi)
        self.assertEqual(
            abi.describe(),
            "fields(__values=ref(fields(__values=ref(callable(clean)))))",
        )
        self.assertTrue(abi.has_clean_callable())
        inner_ptr_abi = abi.field("__values")
        self.assertIsNotNone(inner_ptr_abi)
        self.assertEqual(
            inner_ptr_abi.child("ref").field("__values").child("ref").describe(),
            "callable(clean)",
        )

    def test_recursive_model_child_access_is_kind_checked(self):
        classes: dict[str, HirClass] = {}
        list_type = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        abi = clean_callable_storage_abi_for_type(list_type, classes=classes)

        self.assertIsNotNone(abi)
        self.assertEqual(abi.kind, "fields")
        data_ptr_abi = abi.field("__data")
        self.assertIsNotNone(data_ptr_abi)
        self.assertEqual(data_ptr_abi.child("ref").describe(), "callable(clean)")
        self.assertIsNone(abi.child("ref"))
        self.assertIsNone(abi.field("__missing"))
        self.assertIsNone(data_ptr_abi.child("array"))
        self.assertIsNone(clean_callable_storage_abi_for_type(CALLABLE_INT).child("callable"))
        self.assertIsNone(clean_callable_storage_abi_for_type(CALLABLE_INT).field("__data"))

    def test_recursive_model_indexed_child_access_is_kind_checked(self):
        classes: dict[str, HirClass] = {}
        list_type = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        typ = HirTupleType(elements=[CALLABLE_INT, INT64, list_type])
        abi = clean_callable_storage_abi_for_type(typ, classes=classes)

        self.assertIsNotNone(abi)
        self.assertEqual(
            [child.describe() if child is not None else None for child in abi.children_for("tuple")],
            ["callable(clean)", None, "fields(__data=ref(callable(clean)))"],
        )
        self.assertEqual(abi.child_at("tuple", 0).describe(), "callable(clean)")
        self.assertIsNone(abi.child_at("tuple", 1))
        self.assertEqual(
            abi.child_at("tuple", 2).describe(),
            "fields(__data=ref(callable(clean)))",
        )
        self.assertIsNone(abi.child_at("tuple", -1))
        self.assertIsNone(abi.child_at("tuple", 3))
        self.assertEqual(abi.children_for("variant"), ())
        self.assertIsNone(abi.child_at("variant", 0))

    def test_model_ignores_types_without_callable_storage(self):
        classes: dict[str, HirClass] = {}
        typ = self._std_list_type(classes, "list__tuple_i64", HirTupleType(elements=[INT64]))

        self.assertIsNone(clean_callable_storage_abi_for_type(typ, classes=classes))

    def test_recursive_model_projects_representable_fixed_fields(self):
        classes: dict[str, HirClass] = {}
        inner_dict = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        typ = self._std_dict_type(
            classes,
            "dict__i64__tuple_dict_tuple",
            INT64,
            HirTupleType(
                elements=[
                    inner_dict,
                    HirTupleType(elements=[CALLABLE_INT]),
                ]
            ),
        )
        abi = clean_callable_storage_abi_for_type(typ, classes=classes)

        self.assertIsNotNone(abi)
        values_tuple = abi.field("__values").child("ref")
        self.assertEqual(
            values_tuple.child_at("tuple", 0).describe(),
            "fields(__values=ref(callable(clean)))",
        )
        self.assertEqual(
            values_tuple.child_at("tuple", 1).describe(),
            "tuple(callable(clean))",
        )

    def test_recursive_model_projects_ref_callable_fixed_fields(self):
        classes: dict[str, HirClass] = {}
        ref_callable = HirRefType(inner=CALLABLE_INT)
        cref_callable = HirCrefType(inner=CALLABLE_INT)
        list_type = self._std_list_type(classes, "list__ref_fn", ref_callable)
        dict_type = self._std_dict_type(classes, "dict__i64__cref_fn", INT64, cref_callable)

        list_abi = clean_callable_storage_abi_for_type(list_type, classes=classes)
        dict_abi = clean_callable_storage_abi_for_type(dict_type, classes=classes)
        tuple_abi = clean_callable_storage_abi_for_type(
            HirTupleType(elements=[ref_callable, INT64, cref_callable]),
            classes=classes,
        )

        self.assertEqual(list_abi.describe(), "fields(__data=ref(ref(callable(clean))))")
        self.assertEqual(dict_abi.describe(), "fields(__values=ref(ref(callable(clean))))")
        self.assertEqual(
            tuple_abi.describe(),
            "tuple(ref(callable(clean)), none, ref(callable(clean)))",
        )
        ref_meta = callable_storage_metadata_for_abi(tuple_abi.child_at("tuple", 0))
        self.assertEqual(ref_meta["ref_inner_callable_abi"], "clean")
        self.assertEqual(ref_meta["ref_inner_callable_storage_abi"], CallableStorageAbi.callable())

    def test_mir_container_child_projection_applies_ref_inner_callable_metadata(self):
        classes: dict[str, HirClass] = {}
        lowerer = MirLowerer()
        ref_callable = HirRefType(inner=CALLABLE_INT)

        list_type = self._std_list_type(classes, "list__ref_fn", ref_callable)
        dict_type = self._std_dict_type(classes, "dict__i64__ref_fn", INT64, ref_callable)
        set_type = self._std_set_type(classes, "set__ref_fn", ref_callable)
        lowerer._classes = classes

        list_var = MirVar(name="%list", type=list_type)
        list_var.callable_storage_abi = clean_callable_storage_abi_for_type(list_type, classes=classes)
        list_elem_abi = lowerer._ref_inner_callable_storage_abi(
            None, lowerer._field_callable_storage_abi(list_var, "__data")
        )
        list_elem = MirVar(name="%list_elem", type=ref_callable)
        lowerer._apply_projected_callable_storage_metadata(
            list_elem,
            ref_callable,
            callable_storage_metadata_for_abi(list_elem_abi),
        )

        dict_var = MirVar(name="%dict", type=dict_type)
        dict_var.callable_storage_abi = clean_callable_storage_abi_for_type(dict_type, classes=classes)
        dict_val_abi = lowerer._ref_inner_callable_storage_abi(
            None, lowerer._field_callable_storage_abi(dict_var, "__values")
        )
        dict_value = MirVar(name="%dict_value", type=ref_callable)
        lowerer._apply_projected_callable_storage_metadata(
            dict_value,
            ref_callable,
            callable_storage_metadata_for_abi(dict_val_abi),
        )

        set_var = MirVar(name="%set", type=set_type)
        set_var.callable_storage_abi = clean_callable_storage_abi_for_type(set_type, classes=classes)
        set_elem_abi = lowerer._ref_inner_callable_storage_abi(
            None, lowerer._field_callable_storage_abi(set_var, "__elems")
        )
        set_elem = MirVar(name="%set_elem", type=ref_callable)
        lowerer._apply_projected_callable_storage_metadata(
            set_elem,
            ref_callable,
            callable_storage_metadata_for_abi(set_elem_abi),
        )

        self.assertEqual(list_elem.ref_inner_callable_abi, "clean")
        self.assertEqual(dict_value.ref_inner_callable_abi, "clean")
        self.assertEqual(set_elem.ref_inner_callable_abi, "clean")

    def test_mir_container_child_projection_applies_ref_inner_callable_storage_metadata(self):
        classes: dict[str, HirClass] = {}
        lowerer = MirLowerer()
        inner_dict = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        nested_dict = self._std_dict_type(classes, "dict__i64__dict_fn", INT64, inner_dict)
        ref_nested_dict = HirRefType(inner=nested_dict)
        cref_nested_dict = HirCrefType(inner=nested_dict)

        list_type = self._std_list_type(classes, "list__ref_nested_dict", ref_nested_dict)
        dict_type = self._std_dict_type(classes, "dict__i64__cref_nested_dict", INT64, cref_nested_dict)
        lowerer._classes = classes

        list_var = MirVar(name="%list", type=list_type)
        list_var.callable_storage_abi = clean_callable_storage_abi_for_type(list_type, classes=classes)
        list_elem_abi = lowerer._ref_inner_callable_storage_abi(
            None, lowerer._field_callable_storage_abi(list_var, "__data")
        )
        list_elem = MirVar(name="%list_elem", type=ref_nested_dict)
        lowerer._apply_projected_callable_storage_metadata(
            list_elem,
            ref_nested_dict,
            callable_storage_metadata_for_abi(list_elem_abi),
        )

        dict_var = MirVar(name="%dict", type=dict_type)
        dict_var.callable_storage_abi = clean_callable_storage_abi_for_type(dict_type, classes=classes)
        dict_val_abi = lowerer._ref_inner_callable_storage_abi(
            None, lowerer._field_callable_storage_abi(dict_var, "__values")
        )
        dict_value = MirVar(name="%dict_value", type=cref_nested_dict)
        lowerer._apply_projected_callable_storage_metadata(
            dict_value,
            cref_nested_dict,
            callable_storage_metadata_for_abi(dict_val_abi),
        )

        nested_desc = "fields(__values=ref(fields(__values=ref(callable(clean)))))"
        self.assertEqual(list_elem.callable_storage_abi.describe(), f"ref({nested_desc})")
        self.assertEqual(list_elem.ref_inner_callable_storage_abi.describe(), nested_desc)
        self.assertEqual(dict_value.callable_storage_abi.describe(), f"ref({nested_desc})")
        self.assertEqual(dict_value.ref_inner_callable_storage_abi.describe(), nested_desc)

    def test_mir_tuple_array_child_projection_applies_ref_inner_callable_storage_metadata(self):
        classes: dict[str, HirClass] = {}
        lowerer = MirLowerer()
        inner_dict = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        nested_dict = self._std_dict_type(classes, "dict__i64__dict_fn", INT64, inner_dict)
        ref_nested_dict = HirRefType(inner=nested_dict)
        lowerer._classes = classes

        tuple_type = HirTupleType(elements=[ref_nested_dict, INT64])
        tuple_var = MirVar(name="%tuple", type=tuple_type)
        tuple_var.callable_storage_abi = clean_callable_storage_abi_for_type(tuple_type, classes=classes)
        tuple_elem = MirVar(name="%tuple_elem", type=ref_nested_dict)
        lowerer._apply_projected_callable_storage_metadata(
            tuple_elem,
            ref_nested_dict,
            lowerer._project_tuple_element_callable_metadata(tuple_var, 0),
        )

        array_type = HirArrayType(inner=ref_nested_dict, size=1)
        array_var = MirVar(name="%array", type=array_type)
        array_var.callable_storage_abi = clean_callable_storage_abi_for_type(array_type, classes=classes)
        array_elem = MirVar(name="%array_elem", type=ref_nested_dict)
        lowerer._apply_array_element_callable_storage_metadata(
            array_elem,
            ref_nested_dict,
            array_var,
        )

        nested_desc = "fields(__values=ref(fields(__values=ref(callable(clean)))))"
        for child in (tuple_elem, array_elem):
            self.assertEqual(child.callable_storage_abi.describe(), f"ref({nested_desc})")
            self.assertEqual(child.ref_inner_callable_storage_abi.describe(), nested_desc)

    def test_dict_items_tuple_preserves_value_ref_inner_callable_metadata(self):
        source = """
def inc(x: int64) -> int64:
    return x + 1

def handle() -> int64:
    f: callable[[int64], int64] = inc
    mapping: dict[int64, callable[[int64], int64]] = {1: f}
    total: int64 = 0
    for k, fn in mapping.items():
        total = total + fn(k)
    return total
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        fn_local = next(local for local in handle.locals if local.name == "%fn_addr")
        self.assertEqual(fn_local.callable_abi, "clean")

    def test_recursive_model_projects_set_child_fixed_fields(self):
        classes: dict[str, HirClass] = {}
        typ = self._std_set_type(
            classes,
            "set__tuple_fn",
            HirTupleType(elements=[CALLABLE_INT]),
        )

        abi = clean_callable_storage_abi_for_type(typ, classes=classes)

        self.assertIsNotNone(abi)
        self.assertEqual(abi.describe(), "fields(__elems=ref(tuple(callable(clean))))")
        self.assertEqual(
            abi.field("__elems").child("ref").child_at("tuple", 0).describe(),
            "callable(clean)",
        )

    def test_top_level_callable_storage_classification_uses_recursive_model(self):
        classes: dict[str, HirClass] = {}
        dict_fn = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        list_tuple_dict_fn = self._std_list_type(
            classes, "list__tuple_dict_fn", HirTupleType(elements=[dict_fn])
        )
        list_fn = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        dict_tuple_fn = self._std_dict_type(
            classes, "dict__i64__tuple_fn", INT64, HirTupleType(elements=[CALLABLE_INT])
        )
        set_tuple_fn = self._std_set_type(
            classes, "set__tuple_fn", HirTupleType(elements=[CALLABLE_INT])
        )
        list_i64 = self._std_list_type(classes, "list__i64", INT64)
        dict_i64 = self._std_dict_type(classes, "dict__i64__i64", INT64, INT64)
        set_i64 = self._std_set_type(classes, "set__i64", INT64)

        lowerer = MirLowerer()
        lowerer._classes = classes

        self.assertTrue(lowerer._type_is_top_level_callable_list(list_tuple_dict_fn))
        self.assertTrue(
            lowerer._type_is_top_level_callable_tuple(HirTupleType(elements=[list_fn]))
        )
        self.assertTrue(lowerer._type_is_top_level_callable_dict_value(dict_tuple_fn))
        self.assertTrue(lowerer._type_is_top_level_callable_set(set_tuple_fn))
        self.assertFalse(lowerer._type_is_top_level_callable_list(list_i64))
        self.assertFalse(lowerer._type_is_top_level_callable_tuple(HirTupleType(elements=[INT64])))
        self.assertFalse(lowerer._type_is_top_level_callable_dict_value(dict_i64))
        self.assertFalse(lowerer._type_is_top_level_callable_set(set_i64))

    def test_copy_callable_storage_metadata_copies_recursive_and_projected_fields(self):
        classes: dict[str, HirClass] = {}
        list_type = self._std_list_type(
            classes, "list__tuple_fn", HirTupleType(elements=[CALLABLE_INT])
        )
        abi = clean_callable_storage_abi_for_type(list_type, classes=classes)
        inner_abi = CallableStorageAbi.callable()
        source = MirVar(name="%source")
        source.callable_storage_abi = abi
        source.callable_abi = "clean"
        source.ref_inner_callable_abi = "clean"
        source.ref_inner_callable_storage_abi = inner_abi
        target = MirVar(name="%target")

        MirLowerer()._copy_callable_storage_abi(target, source)

        self.assertIs(target.callable_storage_abi, abi)
        self.assertEqual(target.callable_abi, "clean")
        self.assertEqual(target.ref_inner_callable_abi, "clean")
        self.assertIs(target.ref_inner_callable_storage_abi, inner_abi)

    def test_copy_callable_storage_metadata_can_preserve_declared_fallback_fields(self):
        classes: dict[str, HirClass] = {}
        declared_abi = clean_callable_storage_abi_for_type(
            HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        )
        list_fn = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        source_abi = clean_callable_storage_abi_for_type(
            HirTupleType(elements=[list_fn]),
            classes=classes,
        )
        source = MirVar(name="%source")
        source.callable_storage_abi = source_abi
        target = MirVar(name="%target")
        target.callable_storage_abi = declared_abi
        target.ref_inner_callable_abi = "clean"
        target.ref_inner_callable_storage_abi = CallableStorageAbi.callable()

        MirLowerer()._copy_callable_storage_abi_preserving_existing(target, source)

        self.assertIs(target.callable_storage_abi, source_abi)
        self.assertEqual(target.ref_inner_callable_abi, "clean")
        self.assertEqual(target.ref_inner_callable_storage_abi, CallableStorageAbi.callable())

    def test_list_element_metadata_projection_prefers_recursive_abi_with_legacy_fallback(self):
        classes: dict[str, HirClass] = {}
        dict_fn = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        list_type = self._std_list_type(
            classes, "list__tuple_dict_fn", HirTupleType(elements=[dict_fn])
        )
        abi = clean_callable_storage_abi_for_type(list_type, classes=classes)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi

        fields = MirLowerer()._project_field_callable_metadata(source, "__data", abi)

        self.assertEqual(
            fields["callable_storage_abi"].describe(),
            "ref(tuple(fields(__values=ref(callable(clean)))))",
        )
        self.assertEqual(
            fields["ref_inner_callable_storage_abi"].describe(),
            "tuple(fields(__values=ref(callable(clean))))",
        )

    def test_dict_value_metadata_projection_prefers_recursive_abi_with_legacy_fallback(self):
        classes: dict[str, HirClass] = {}
        dict_fn = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        dict_type = self._std_dict_type(
            classes, "dict__i64__tuple_dict_fn", INT64, HirTupleType(elements=[dict_fn])
        )
        abi = clean_callable_storage_abi_for_type(dict_type, classes=classes)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi

        fields = MirLowerer()._project_field_callable_metadata(source, "__values", abi)

        self.assertEqual(
            fields["callable_storage_abi"].describe(),
            "ref(tuple(fields(__values=ref(callable(clean)))))",
        )
        self.assertEqual(
            fields["ref_inner_callable_storage_abi"].describe(),
            "tuple(fields(__values=ref(callable(clean))))",
        )

    def test_set_element_metadata_projection_prefers_recursive_abi_with_legacy_fallback(self):
        classes: dict[str, HirClass] = {}
        set_type = self._std_set_type(
            classes,
            "set__nested_tuple_fn",
            HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
        )
        abi = clean_callable_storage_abi_for_type(set_type, classes=classes)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi

        fields = MirLowerer()._project_field_callable_metadata(source, "__elems", abi)

        self.assertEqual(
            fields["callable_storage_abi"].describe(),
            "ref(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            fields["ref_inner_callable_storage_abi"].describe(),
            "tuple(tuple(callable(clean)))",
        )

    def test_codegen_metadata_expansion_prefers_recursive_abi_over_stale_fixed_fields(self):
        tuple_type = HirTupleType(
            elements=[
                CALLABLE_INT,
                HirRefType(inner=CALLABLE_INT),
                HirTupleType(elements=[CALLABLE_INT]),
            ]
        )
        abi = clean_callable_storage_abi_for_type(tuple_type)

        first = tuple_child_callable_storage_metadata(0, callable_storage_abi=abi)
        second = tuple_child_callable_storage_metadata(1, callable_storage_abi=abi)
        third = tuple_child_callable_storage_metadata(2, callable_storage_abi=abi)

        self.assertEqual(first["callable_abi"], "clean")
        self.assertEqual(first["callable_storage_abi"].describe(), "callable(clean)")
        self.assertIsNone(second["callable_abi"])
        self.assertEqual(second["ref_inner_callable_abi"], "clean")
        self.assertEqual(second["callable_storage_abi"].describe(), "ref(callable(clean))")
        self.assertIsNone(third["callable_abi"])
        self.assertEqual(third["callable_storage_abi"].describe(), "tuple(callable(clean))")

    def test_codegen_metadata_binders_project_recursive_abi_before_binding(self):
        classes: dict[str, HirClass] = {}
        dict_fn = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        list_elem_type = HirTupleType(elements=[dict_fn])
        list_type = self._std_list_type(classes, "list__tuple_dict_fn", list_elem_type)
        list_abi = clean_callable_storage_abi_for_type(list_type, classes=classes)
        list_var = MirVar(name="%list", type=list_type)
        bind_storage_value_metadata_from_meta(
            list_var, list_type, {"callable_storage_abi": list_abi}
        )
        self.assertIs(list_var.callable_storage_abi, list_abi)

        ref_tuple_type = HirTupleType(elements=[HirRefType(inner=CALLABLE_INT), INT64])
        ref_tuple_abi = clean_callable_storage_abi_for_type(ref_tuple_type)
        ref_tuple_var = MirVar(name="%ref_tuple", type=ref_tuple_type)
        bind_tuple_metadata_from_meta(
            ref_tuple_var,
            {"callable_storage_abi": ref_tuple_abi},
        )
        self.assertIs(ref_tuple_var.callable_storage_abi, ref_tuple_abi)

        ptr_fn_type = HirPtrType(inner=CALLABLE_INT)
        ptr_fn_abi = clean_callable_storage_abi_for_type(ptr_fn_type)
        ptr_fn_var = MirVar(name="%ptr_fn", type=ptr_fn_type)
        bind_storage_value_metadata_from_meta(
            ptr_fn_var, ptr_fn_type, {"callable_storage_abi": ptr_fn_abi}
        )
        self.assertIs(ptr_fn_var.callable_storage_abi, ptr_fn_abi)
        self.assertEqual(ptr_fn_var.ref_inner_callable_abi, "clean")
        self.assertEqual(ptr_fn_var.ref_inner_callable_storage_abi, CallableStorageAbi.callable())

        fn_var = MirVar(name="%fn", type=CALLABLE_INT)
        bind_storage_value_metadata_from_meta(
            fn_var, CALLABLE_INT, {"callable_storage_abi": CallableStorageAbi.callable()}
        )
        self.assertEqual(fn_var.callable_abi, "clean")
        self.assertEqual(fn_var.callable_storage_abi, CallableStorageAbi.callable())

    def test_tuple_element_metadata_projection_maps_child_storage_to_value_metadata(self):
        classes: dict[str, HirClass] = {}
        list_fn = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        dict_fn = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        tuple_type = HirTupleType(
            elements=[
                list_fn,
                dict_fn,
                HirTupleType(elements=[CALLABLE_INT]),
                CALLABLE_INT,
            ]
        )
        abi = clean_callable_storage_abi_for_type(tuple_type, classes=classes)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi

        lowerer = MirLowerer()
        list_fields = lowerer._project_tuple_element_callable_metadata(source, 0, abi)
        dict_fields = lowerer._project_tuple_element_callable_metadata(source, 1, abi)
        tuple_fields = lowerer._project_tuple_element_callable_metadata(source, 2, abi)
        fn_fields = lowerer._project_tuple_element_callable_metadata(source, 3, abi)

        self.assertEqual(
            list_fields["callable_storage_abi"].describe(),
            "fields(__data=ref(callable(clean)))",
        )
        self.assertNotIn("callable_abi", list_fields)
        self.assertEqual(
            dict_fields["callable_storage_abi"].describe(),
            "fields(__values=ref(callable(clean)))",
        )
        self.assertEqual(
            tuple_fields["callable_storage_abi"].describe(),
            "tuple(callable(clean))",
        )
        self.assertEqual(fn_fields["callable_abi"], "clean")

    def test_expression_helper_marks_recursive_storage_metadata_in_parallel(self):
        classes: dict[str, HirClass] = {}
        typ = self._std_list_type(
            classes,
            "list__nested_tuple_fn",
            HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
        )
        lowerer = MirLowerer()
        lowerer._classes = classes
        result = MirVar(name="%value", type=typ)

        lowerer._mark_clean_callable_storage_abi(result, typ)

        self.assertIsNotNone(result.callable_storage_abi)
        self.assertEqual(
            result.callable_storage_abi.describe(),
            "fields(__data=ref(tuple(tuple(callable(clean)))))",
        )

    def test_zero_cost_parameter_materialization_preserves_recursive_storage_metadata(self):
        deep_type, classes = self._deep_callable_storage_type()
        list_storage_type = self._std_list_type(
            classes,
            "list__nested_tuple_fn",
            HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
        )
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="values", type_annotation=deep_type),
                HirParam(name="items", type_annotation=list_storage_type),
            ],
            return_type=INT64,
            body=[HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[*classes.values(), func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        param = next(item for item in handle.params if item.name == "%values")
        list_param = next(item for item in handle.params if item.name == "%items")
        slot = next(item for item in handle.locals if item.name == "%values_addr")
        list_slot = next(item for item in handle.locals if item.name == "%items_addr")

        self.assertIsNotNone(param.callable_storage_abi)
        self.assertEqual(
            param.callable_storage_abi.describe(),
            "fields(__values=ref(tuple(fields(__values=ref(tuple(tuple(tuple(callable(clean)))))))))",
        )
        self.assertIs(slot.callable_storage_abi, param.callable_storage_abi)
        self.assertEqual(
            list_param.callable_storage_abi.describe(),
            "fields(__data=ref(tuple(tuple(callable(clean)))))",
        )
        self.assertIs(list_slot.callable_storage_abi, list_param.callable_storage_abi)

    def test_recursive_storage_metadata_survives_local_assignment_load_and_return_copy(self):
        storage_type = HirArrayType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
            size=1,
        )
        param_ref = HirNameRef(name="values")
        param_ref.resolved_type = storage_type
        local_decl = HirVarDecl(name="local", type_annotation=storage_type, initializer=param_ref)
        local_decl.resolved_type = storage_type
        return_ref = HirNameRef(name="local")
        return_ref.resolved_type = storage_type
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=storage_type)],
            return_type=storage_type,
            body=[local_decl, HirReturn(value=return_ref)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        local_slot = next(item for item in handle.locals if item.name == "%local_addr")
        return_copy = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_ret")
        )

        expected = "array(tuple(tuple(callable(clean))))"
        self.assertIsNotNone(local_slot.callable_storage_abi)
        self.assertEqual(local_slot.callable_storage_abi.describe(), expected)
        self.assertIsNotNone(return_copy.callable_storage_abi)
        self.assertEqual(return_copy.callable_storage_abi.describe(), expected)

    def test_class_field_load_applies_recursive_storage_metadata(self):
        classes: dict[str, HirClass] = {}
        storage_type = self._std_list_type(
            classes,
            "list__nested_tuple_fn",
            HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
        )
        box_type = HirUnresolvedType(name="Box")
        field_decl = HirVarDecl(name="values", type_annotation=storage_type)
        field_decl.resolved_type = storage_type
        self_param = HirParam(name="self", type_annotation=box_type)
        self_ref = HirNameRef(name="self", resolved_def=self_param)
        self_ref.resolved_type = box_type
        attr = HirAttr(obj=self_ref, name="values")
        attr.resolved_type = storage_type
        method = HirFunction(
            name="get",
            params=[self_param],
            return_type=storage_type,
            body=[HirReturn(value=attr)],
        )
        cls = HirClass(name="Box", members=[field_decl, method])
        cls.direct_field_types = {"values": storage_type}
        cls.field_types = {"values": storage_type}
        module = HirModule(name="case", declarations=[*classes.values(), cls])

        lowerer = MirLowerer()
        mir = lowerer.lower_module(module)
        field_storage_abis = mir.callable_abi_metadata.class_callable_field_storage[
            "Box"
        ].field_storage_abis
        expected = "fields(__data=ref(tuple(tuple(callable(clean)))))"
        self.assertEqual(field_storage_abis["values"].describe(), expected)
        get_func = next(item for item in mir.functions if item.name == "Box__get")
        field_gep = next(
            instr.dest
            for block in get_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.GEP
            and instr.dest is not None
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        field_load = next(
            instr.dest
            for block in get_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )

        self.assertEqual(field_gep.callable_storage_abi.describe(), expected)
        self.assertEqual(field_load.callable_storage_abi.describe(), expected)

    def test_class_array_field_load_applies_recursive_storage_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        storage_type = HirArrayType(inner=element_type, size=1)
        box_type = HirUnresolvedType(name="Box")
        field_decl = HirVarDecl(name="values", type_annotation=storage_type)
        field_decl.resolved_type = storage_type
        self_param = HirParam(name="self", type_annotation=box_type)
        self_ref = HirNameRef(name="self", resolved_def=self_param)
        self_ref.resolved_type = box_type
        attr = HirAttr(obj=self_ref, name="values")
        attr.resolved_type = storage_type
        method = HirFunction(
            name="get",
            params=[self_param],
            return_type=storage_type,
            body=[HirReturn(value=attr)],
        )
        cls = HirClass(name="Box", members=[field_decl, method])
        cls.direct_field_types = {"values": storage_type}
        cls.field_types = {"values": storage_type}
        module = HirModule(name="case", declarations=[cls])

        lowerer = MirLowerer()
        mir = lowerer.lower_module(module)
        field_storage_abis = lowerer.function_class_callable_storage[
            "Box"
        ].field_storage_abis
        self.assertEqual(
            field_storage_abis["values"].describe(),
            "array(tuple(callable(clean)))",
        )
        get_func = next(item for item in mir.functions if item.name == "Box__get")
        field_load = next(
            instr.dest
            for block in get_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )

        self.assertEqual(field_load.callable_storage_abi.describe(), "array(tuple(callable(clean)))")

    def test_class_ref_array_field_load_applies_ref_inner_recursive_storage_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        storage_type = HirRefType(inner=array_type)
        box_type = HirUnresolvedType(name="Box")
        field_decl = HirVarDecl(name="values", type_annotation=storage_type)
        field_decl.resolved_type = storage_type
        self_param = HirParam(name="self", type_annotation=box_type)
        self_ref = HirNameRef(name="self", resolved_def=self_param)
        self_ref.resolved_type = box_type
        attr = HirAttr(obj=self_ref, name="values")
        attr.resolved_type = storage_type
        method = HirFunction(
            name="get",
            params=[self_param],
            return_type=storage_type,
            body=[HirReturn(value=attr)],
        )
        cls = HirClass(name="Box", members=[field_decl, method])
        cls.direct_field_types = {"values": storage_type}
        cls.field_types = {"values": storage_type}
        module = HirModule(name="case", declarations=[cls])

        lowerer = MirLowerer()
        mir = lowerer.lower_module(module)
        field_storage_abis = lowerer.function_class_callable_storage[
            "Box"
        ].field_storage_abis
        self.assertEqual(
            field_storage_abis["values"].describe(),
            "ref(array(tuple(callable(clean))))",
        )
        get_func = next(item for item in mir.functions if item.name == "Box__get")
        field_load = next(
            instr.dest
            for block in get_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )

        self.assertEqual(field_load.callable_storage_abi.describe(), "ref(array(tuple(callable(clean))))")
        self.assertIsNotNone(field_load.ref_inner_callable_storage_abi)
        self.assertEqual(field_load.ref_inner_callable_storage_abi.describe(), "array(tuple(callable(clean)))")

    def test_class_ref_array_field_return_marks_ref_inner_recursive_storage_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        storage_type = HirRefType(inner=array_type)
        box_type = HirUnresolvedType(name="Box")
        field_decl = HirVarDecl(name="values", type_annotation=storage_type)
        field_decl.resolved_type = storage_type
        self_param = HirParam(name="self", type_annotation=box_type)
        self_ref = HirNameRef(name="self", resolved_def=self_param)
        self_ref.resolved_type = box_type
        attr = HirAttr(obj=self_ref, name="values")
        attr.resolved_type = storage_type
        method = HirFunction(
            name="get",
            params=[self_param],
            return_type=storage_type,
            body=[HirReturn(value=attr)],
        )
        cls = HirClass(name="Box", members=[field_decl, method])
        cls.direct_field_types = {"values": storage_type}
        cls.field_types = {"values": storage_type}
        module = HirModule(name="case", declarations=[cls])

        mir = MirLowerer().lower_module(module)
        get_func = next(item for item in mir.functions if item.name == "Box__get")

        self.assertIsNotNone(get_func.return_ref_inner_callable_storage_abi)
        self.assertEqual(
            get_func.return_ref_inner_callable_storage_abi.describe(),
            "array(tuple(callable(clean)))",
        )

    def test_class_field_legacy_maps_are_projected_from_recursive_storage_metadata(self):
        classes: dict[str, HirClass] = {}
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        funcs_type = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        mapping_type = self._std_dict_type(classes, "dict__i64__tuple_fn", INT64, tuple_type)
        fields = {
            "callback": CALLABLE_INT,
            "pair": tuple_type,
            "funcs": funcs_type,
            "mapping": mapping_type,
        }
        cls = HirClass(name="Box")
        cls.direct_field_types = fields
        cls.field_types = fields
        module = HirModule(name="case", declarations=[*classes.values(), cls])

        lowerer = MirLowerer()
        lowerer.lower_module(module)
        metadata = lowerer.function_class_callable_storage["Box"]

        self.assertEqual(metadata.clean_field_names, frozenset({"callback"}))
        self.assertEqual(
            metadata.field_storage_abis["callback"].describe(),
            "callable(clean)",
        )
        self.assertEqual(
            metadata.field_storage_abis["pair"].describe(),
            "tuple(callable(clean))",
        )
        self.assertEqual(
            metadata.field_storage_abis["funcs"].describe(),
            "fields(__data=ref(callable(clean)))",
        )
        self.assertEqual(
            metadata.field_storage_abis["mapping"].describe(),
            "fields(__values=ref(tuple(callable(clean))))",
        )

    def test_class_field_lvalue_applies_recursive_storage_metadata(self):
        classes: dict[str, HirClass] = {}
        storage_type = self._std_list_type(
            classes,
            "list__nested_tuple_fn",
            HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
        )
        box_type = HirUnresolvedType(name="Box")
        field_decl = HirVarDecl(name="values", type_annotation=storage_type)
        field_decl.resolved_type = storage_type
        self_param = HirParam(name="self", type_annotation=box_type)
        replacement_param = HirParam(name="replacement", type_annotation=storage_type)
        self_ref = HirNameRef(name="self", resolved_def=self_param)
        self_ref.resolved_type = box_type
        attr = HirAttr(obj=self_ref, name="values")
        attr.resolved_type = storage_type
        replacement_ref = HirNameRef(name="replacement", resolved_def=replacement_param)
        replacement_ref.resolved_type = storage_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        method = HirFunction(
            name="set",
            params=[self_param, replacement_param],
            return_type=INT64,
            body=[HirAssign(target=attr, value=replacement_ref), HirReturn(value=literal)],
        )
        cls = HirClass(name="Box", members=[field_decl, method])
        cls.direct_field_types = {"values": storage_type}
        cls.field_types = {"values": storage_type}
        module = HirModule(name="case", declarations=[*classes.values(), cls])

        mir = MirLowerer().lower_module(module)
        set_func = next(item for item in mir.functions if item.name == "Box__set")
        field_gep = next(
            instr.dest
            for block in set_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.GEP
            and instr.dest is not None
            and instr.dest.name.startswith("%lvalue_gep")
        )

        self.assertEqual(
            field_gep.callable_storage_abi.describe(),
            "fields(__data=ref(tuple(tuple(callable(clean)))))",
        )

    def test_class_field_cleanup_addr_applies_recursive_storage_metadata(self):
        storage_type = HirArrayType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
            size=1,
        )
        cls = HirClass(name="Box")
        cls.field_types = {"values": storage_type}
        lowerer = MirLowerer()
        lowerer._classes = {"Box": cls}
        lowerer._class_fields = {"Box": {"values": 0}}
        func = MirFunction(name="cleanup")
        entry = func.new_block("entry")
        func.entry_block = entry
        lowerer._current_func = func
        lowerer._current_block = entry
        obj_ref = MirVar(name="%obj", type=HirUnresolvedType(name="Box"), type_hint="Box")

        lowerer._emit_class_fields_cleanup_for_addr(obj_ref, "Box")

        field_addr = next(
            instr.dest
            for instr in entry.instructions
            if instr.opcode == Opcode.GEP
            and instr.dest is not None
            and instr.dest.name.startswith("%values_cleanup_addr")
        )
        cleanup = _cleanup_payloads(func, Opcode.ARRAY_CTOR_CLEANUP)[0]

        self.assertEqual(field_addr.callable_storage_abi.describe(), "array(tuple(tuple(callable(clean))))")
        self.assertEqual(cleanup["callable_storage_abi"].describe(), "array(tuple(tuple(callable(clean))))")

    def test_codegen_class_field_layout_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_child = HirVariantType(members=[tuple_child, INT64])
        field_type = HirTupleType(elements=[variant_child])
        field_decl = HirVarDecl(name="payload", type_annotation=field_type)
        field_decl.resolved_type = field_type
        cls = HirClass(name="Box", members=[field_decl])
        cls.direct_field_types = {"payload": field_type}
        cls.field_types = {"payload": field_type}
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("class_field_layout_recursive_metadata")
        codegen._hir_class_map = {"Box": cls}
        codegen._callable_abi_metadata = MirCallableAbiMetadata(
            class_callable_field_storage={
                "Box": _class_field_storage_metadata(
                    "payload",
                    clean_callable_storage_abi_for_type(field_type),
                )
            }
        )

        codegen._declare_class_type(cls)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_class_array_field_layout_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        field_type = HirArrayType(inner=tuple_child, size=1)
        field_decl = HirVarDecl(name="payload", type_annotation=field_type)
        field_decl.resolved_type = field_type
        cls = HirClass(name="Box", members=[field_decl])
        cls.direct_field_types = {"payload": field_type}
        cls.field_types = {"payload": field_type}
        seen_array_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_type_for_callable_storage_abi(self, hir_type, callable_storage_abi):
                if isinstance(hir_type, HirArrayType):
                    seen_array_abis.append(
                        callable_storage_abi.describe() if callable_storage_abi is not None else None
                    )
                return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

        codegen = RecordingCodeGen("class_array_field_layout_recursive_metadata")
        codegen._hir_class_map = {"Box": cls}
        codegen._callable_abi_metadata = MirCallableAbiMetadata(
            class_callable_field_storage={
                "Box": _class_field_storage_metadata(
                    "payload",
                    clean_callable_storage_abi_for_type(field_type),
                )
            }
        )

        codegen._declare_class_type(cls)

        self.assertIn("array(tuple(callable(clean)))", seen_array_abis)

    def test_codegen_class_layout_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_child = HirVariantType(members=[tuple_child, INT64])
        base_field_type = HirTupleType(elements=[variant_child])
        base_field = HirVarDecl(name="payload", type_annotation=base_field_type)
        base_field.resolved_type = base_field_type
        base_cls = HirClass(name="Base", members=[base_field])
        base_cls.direct_field_types = {"payload": base_field_type}
        base_cls.field_types = {"payload": base_field_type}
        child_field = HirVarDecl(name="value", type_annotation=INT64)
        child_field.resolved_type = INT64
        child_cls = HirClass(name="Child", members=[child_field])
        child_cls.base_types = [HirUnresolvedType(name="Base")]
        child_cls.direct_field_types = {"value": INT64}
        child_cls.field_types = {"payload": base_field_type, "value": INT64}
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("class_field_byte_offset_recursive_metadata")
        codegen._hir_class_map = {"Base": base_cls, "Child": child_cls}
        codegen._callable_abi_metadata = MirCallableAbiMetadata(
            class_callable_field_storage={
                "Base": _class_field_storage_metadata(
                    "payload",
                    clean_callable_storage_abi_for_type(base_field_type),
                )
            }
        )

        codegen._declare_class_type(child_cls)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_tuple_literal_records_recursive_storage_metadata(self):
        storage_type = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        inner = HirTupleLiteral(elements=[f_ref])
        inner.resolved_type = HirTupleType(elements=[CALLABLE_INT])
        middle = HirTupleLiteral(elements=[inner])
        middle.resolved_type = HirTupleType(elements=[inner.resolved_type])
        outer = HirTupleLiteral(elements=[middle])
        outer.resolved_type = storage_type
        local_decl = HirVarDecl(name="values", type_annotation=storage_type, initializer=outer)
        local_decl.resolved_type = storage_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[local_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        tuple_temps = [
            local
            for local in handle.locals
            if local.name.startswith("%tuple") and local.callable_storage_abi is not None
        ]

        self.assertTrue(tuple_temps)
        self.assertIn(
            "tuple(tuple(tuple(callable(clean))))",
            {temp.callable_storage_abi.describe() for temp in tuple_temps},
        )

    def test_static_tuple_subscript_load_projects_recursive_element_metadata(self):
        classes: dict[str, HirClass] = {}
        list_child = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        dict_child = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        tuple_type = HirTupleType(elements=[list_child, dict_child, tuple_child])

        def subscript(index: int, result_type):
            values = HirNameRef(name="values")
            values.resolved_type = tuple_type
            idx = HirLiteral(value=index, kind="int")
            idx.resolved_type = INT64
            expr = HirSubscript(obj=values, index=idx)
            expr.resolved_type = result_type
            return expr

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=tuple_type)],
            return_type=INT64,
            body=[
                HirExprStmt(expr=subscript(0, list_child)),
                HirExprStmt(expr=subscript(1, dict_child)),
                HirExprStmt(expr=subscript(2, tuple_child)),
                HirReturn(value=literal),
            ],
        )
        module = HirModule(name="case", declarations=[*classes.values(), func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        subscript_loads = [
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%subscript")
        ]

        self.assertEqual(len(subscript_loads), 3)
        list_value, dict_value, tuple_value = subscript_loads
        self.assertEqual(
            list_value.callable_storage_abi.describe(),
            "fields(__data=ref(callable(clean)))",
        )
        self.assertIsNone(getattr(list_value, "callable_abi", None))
        self.assertEqual(
            dict_value.callable_storage_abi.describe(),
            "fields(__values=ref(callable(clean)))",
        )
        self.assertIsNone(getattr(dict_value, "callable_abi", None))
        self.assertEqual(
            tuple_value.callable_storage_abi.describe(),
            "tuple(callable(clean))",
        )

    def test_dynamic_tuple_subscript_merge_projects_recursive_element_metadata(self):
        classes: dict[str, HirClass] = {}
        list_child = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        dict_child = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        list_tuple_type = HirTupleType(elements=[list_child, list_child])
        dict_tuple_type = HirTupleType(elements=[dict_child, dict_child])
        tuple_tuple_type = HirTupleType(elements=[tuple_child, tuple_child])

        def name_ref(name: str, typ):
            ref = HirNameRef(name=name)
            ref.resolved_type = typ
            return ref

        def dynamic_subscript(name: str, tuple_type, result_type):
            expr = HirSubscript(obj=name_ref(name, tuple_type), index=name_ref("i", INT64))
            expr.resolved_type = result_type
            return expr

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="lists", type_annotation=list_tuple_type),
                HirParam(name="dicts", type_annotation=dict_tuple_type),
                HirParam(name="tuples", type_annotation=tuple_tuple_type),
                HirParam(name="i", type_annotation=INT64),
            ],
            return_type=INT64,
            body=[
                HirExprStmt(expr=dynamic_subscript("lists", list_tuple_type, list_child)),
                HirExprStmt(expr=dynamic_subscript("dicts", dict_tuple_type, dict_child)),
                HirExprStmt(expr=dynamic_subscript("tuples", tuple_tuple_type, tuple_child)),
                HirReturn(value=literal),
            ],
        )
        module = HirModule(name="case", declarations=[*classes.values(), func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        dynamic_results = [
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_dyn_result")
        ]

        self.assertEqual(len(dynamic_results), 3)
        list_value, dict_value, tuple_value = dynamic_results
        self.assertEqual(
            list_value.callable_storage_abi.describe(),
            "fields(__data=ref(callable(clean)))",
        )
        self.assertIsNone(getattr(list_value, "callable_abi", None))
        self.assertEqual(
            dict_value.callable_storage_abi.describe(),
            "fields(__values=ref(callable(clean)))",
        )
        self.assertIsNone(getattr(dict_value, "callable_abi", None))
        self.assertEqual(
            tuple_value.callable_storage_abi.describe(),
            "tuple(callable(clean))",
        )

    def test_dynamic_tuple_subscript_addr_projects_recursive_element_metadata(self):
        classes: dict[str, HirClass] = {}
        list_child = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        dict_child = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        list_tuple_type = HirTupleType(elements=[list_child, list_child])
        dict_tuple_type = HirTupleType(elements=[dict_child, dict_child])
        tuple_tuple_type = HirTupleType(elements=[tuple_child, tuple_child])

        def name_ref(name: str, typ):
            ref = HirNameRef(name=name)
            ref.resolved_type = typ
            return ref

        def dynamic_target(name: str, tuple_type, result_type):
            expr = HirSubscript(obj=name_ref(name, tuple_type), index=name_ref("i", INT64))
            expr.resolved_type = result_type
            return expr

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="lists", type_annotation=list_tuple_type),
                HirParam(name="dicts", type_annotation=dict_tuple_type),
                HirParam(name="tuples", type_annotation=tuple_tuple_type),
                HirParam(name="list_value", type_annotation=list_child),
                HirParam(name="dict_value", type_annotation=dict_child),
                HirParam(name="tuple_value", type_annotation=tuple_child),
                HirParam(name="i", type_annotation=INT64),
            ],
            return_type=INT64,
            body=[
                HirAssign(
                    target=dynamic_target("lists", list_tuple_type, list_child),
                    value=name_ref("list_value", list_child),
                ),
                HirAssign(
                    target=dynamic_target("dicts", dict_tuple_type, dict_child),
                    value=name_ref("dict_value", dict_child),
                ),
                HirAssign(
                    target=dynamic_target("tuples", tuple_tuple_type, tuple_child),
                    value=name_ref("tuple_value", tuple_child),
                ),
                HirReturn(value=literal),
            ],
        )
        module = HirModule(name="case", declarations=[*classes.values(), func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        dynamic_addrs = [
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_dyn_addr")
        ]

        self.assertEqual(len(dynamic_addrs), 3)
        list_addr, dict_addr, tuple_addr = dynamic_addrs
        self.assertEqual(
            list_addr.callable_storage_abi.describe(),
            "fields(__data=ref(callable(clean)))",
        )
        self.assertEqual(
            dict_addr.callable_storage_abi.describe(),
            "fields(__values=ref(callable(clean)))",
        )
        self.assertEqual(
            tuple_addr.callable_storage_abi.describe(),
            "tuple(callable(clean))",
        )

    def test_list_concat_merges_recursive_storage_metadata(self):
        source = """
def handle(
    left: list[tuple[dict[int64, callable[[int64], int64]]]],
    right: list[tuple[dict[int64, callable[[int64], int64]]]]
) -> int64:
    values = left + right
    return len(values)
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        callees = _called_function_names(handle)
        self.assertTrue(any("____add__" in name for name in callees), callees)
        self.assertTrue(any("____len__" in name for name in callees), callees)

    def test_list_literal_records_recursive_storage_metadata(self):
        source = """
def handle(f: callable[[int64], int64]) -> int64:
    values: list[tuple[tuple[callable[[int64], int64]]]] = [((f,),)]
    return values[0][0][0](1)
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        self.assertTrue(
            any(
                instr.dest is not None
                and instr.dest.callable_storage_abi is not None
                and instr.dest.callable_storage_abi.describe()
                == "tuple(tuple(callable(clean)))"
                for block in handle.blocks.values()
                for instr in block.instructions
            )
        )
        callees = _called_function_names(handle)
        self.assertTrue(any("____init__" in name for name in callees), callees)
        self.assertTrue(any("__append" in name for name in callees), callees)

    def test_tuple_literal_gep_projects_recursive_child_metadata(self):
        array_child = HirArrayType(inner=CALLABLE_INT, size=1)
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        storage_type = HirTupleType(elements=[array_child, tuple_child, CALLABLE_INT])

        arr_ref = HirNameRef(name="arr")
        arr_ref.resolved_type = array_child
        tuple_ref = HirNameRef(name="tup")
        tuple_ref.resolved_type = tuple_child
        f_ref_direct = HirNameRef(name="f")
        f_ref_direct.resolved_type = CALLABLE_INT

        tuple_literal = HirTupleLiteral(elements=[arr_ref, tuple_ref, f_ref_direct])
        tuple_literal.resolved_type = storage_type
        local_decl = HirVarDecl(name="values", type_annotation=storage_type, initializer=tuple_literal)
        local_decl.resolved_type = storage_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="arr", type_annotation=array_child),
                HirParam(name="tup", type_annotation=tuple_child),
                HirParam(name="f", type_annotation=CALLABLE_INT),
            ],
            return_type=INT64,
            body=[local_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        outer_tuple = next(
            local
            for local in handle.locals
            if local.name.startswith("%tuple")
            and getattr(local, "callable_storage_abi", None) is not None
            and local.callable_storage_abi.describe()
            == "tuple(array(callable(clean)), tuple(callable(clean)), callable(clean))"
        )
        outer_geps = [
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.GEP
            and instr.lhs is not None
            and instr.lhs.value is outer_tuple
        ]

        self.assertEqual(len(outer_geps), 3)
        array_gep, tuple_gep, fn_gep = outer_geps
        self.assertEqual(array_gep.callable_storage_abi.describe(), "array(callable(clean))")
        self.assertEqual(tuple_gep.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(fn_gep.callable_storage_abi.describe(), "callable(clean)")
        self.assertEqual(fn_gep.callable_abi, "clean")

    def test_dict_literal_records_recursive_storage_metadata(self):
        source = """
def handle(f: callable[[int64], int64]) -> int64:
    values: dict[int64, tuple[tuple[callable[[int64], int64]]]] = {1: ((f,),)}
    return values[1][0][0](2)
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        self.assertTrue(
            any(
                instr.dest is not None
                and instr.dest.callable_storage_abi is not None
                and instr.dest.callable_storage_abi.describe()
                == "tuple(tuple(callable(clean)))"
                for block in handle.blocks.values()
                for instr in block.instructions
            )
        )
        callees = _called_function_names(handle)
        self.assertTrue(any("____setitem__" in name for name in callees), callees)
        self.assertTrue(any("____getitem__" in name for name in callees), callees)

    def test_set_literal_records_recursive_storage_metadata(self):
        source = """
def handle() -> int64:
    values: set[int64] = {1, 2}
    return len(values)
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        callees = _called_function_names(handle)
        self.assertTrue(any("set__int64____init__" in name for name in callees), callees)
        self.assertTrue(any("set__int64__add" in name for name in callees), callees)
        self.assertTrue(any("set__int64____len__" in name for name in callees), callees)

    def test_set_operations_lowering_propagates_recursive_storage_metadata(self):
        source = """
def handle() -> int64:
    values: set[int64] = set[int64]()
    values.add(10)
    has_item: bool = 10 in values
    removed: bool = values.remove(10)
    total: int64 = 0
    for item in values:
        total = total + item
    if has_item and removed:
        return total + 1
    return total
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        callees = _called_function_names(handle)
        self.assertTrue(any("__add" in name for name in callees), callees)
        self.assertTrue(any("____contains__" in name for name in callees), callees)
        self.assertTrue(any("__remove" in name for name in callees), callees)
        self.assertTrue(any("____next_opt__" in name for name in callees), callees)

    def test_list_and_dict_mutation_lowering_propagates_recursive_storage_metadata(self):
        source = """
def handle(f: callable[[int64], int64]) -> int64:
    values: list[tuple[tuple[callable[[int64], int64]]]] = []
    values.append(((f,),))
    mapping: dict[int64, tuple[tuple[callable[[int64], int64]]]] = {}
    mapping[1] = ((f,),)
    return len(values) + len(mapping)
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        values_local = next(local for local in handle.locals if local.name == "%values_addr")
        mapping_local = next(local for local in handle.locals if local.name == "%mapping_addr")
        self.assertIsNotNone(values_local.type_hint)
        self.assertIsNotNone(mapping_local.type_hint)
        self.assertTrue(
            any(
                instr.dest is not None
                and instr.dest.callable_storage_abi is not None
                and instr.dest.callable_storage_abi.describe() == "tuple(tuple(callable(clean)))"
                for block in handle.blocks.values()
                for instr in block.instructions
            )
        )

    def test_list_and_dict_subscript_addr_lowering_propagates_recursive_storage_metadata(self):
        source = """
def handle(f: callable[[int64], int64]) -> int64:
    values: list[tuple[tuple[callable[[int64], int64]]]] = []
    values.append(((f,),))
    from_list: tuple[tuple[callable[[int64], int64]]] = values[0]
    mapping: dict[int64, tuple[tuple[callable[[int64], int64]]]] = {}
    mapping[1] = ((f,),)
    from_dict: tuple[tuple[callable[[int64], int64]]] = mapping[1]
    return from_list[0][0](1) + from_dict[0][0](2)
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        from_list = next(local for local in handle.locals if local.name == "%from_list_addr")
        from_dict = next(local for local in handle.locals if local.name == "%from_dict_addr")
        self.assertIsNotNone(from_list.callable_storage_abi)
        self.assertIsNotNone(from_dict.callable_storage_abi)
        self.assertEqual(
            from_list.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertEqual(
            from_dict.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )

    def test_list_slice_lowering_propagates_recursive_storage_metadata(self):
        source = """
def handle(f: callable[[int64], int64]) -> int64:
    values: list[tuple[tuple[callable[[int64], int64]]]] = [((f,),)]
    part = values[0:1]
    values[0:1] = part
    return values[0][0][0](1)
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        opcodes = {
            instr.opcode
            for block in handle.blocks.values()
            for instr in block.instructions
        }
        callees = _called_function_names(handle)
        self.assertIn(Opcode.SLICE_NEW, opcodes)
        self.assertTrue(any("____getitem__" in name for name in callees), callees)
        self.assertTrue(any("____setitem__" in name for name in callees), callees)

    def test_dict_view_value_addr_lowering_propagates_recursive_storage_metadata(self):
        source = """
def handle(f: callable[[int64], int64]) -> int64:
    mapping: dict[int64, tuple[tuple[callable[[int64], int64]]]] = {1: ((f,),)}
    total: int64 = 0
    for item in mapping.values():
        total = total + item[0][0](1)
    it = iter(mapping.values())
    for saved_item in it:
        total = total + saved_item[0][0](2)
    return total
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        item_local = next(local for local in handle.locals if local.name == "%item_addr")
        saved_local = next(local for local in handle.locals if local.name == "%saved_item_addr")
        self.assertIsNotNone(item_local.callable_storage_abi)
        self.assertIsNotNone(saved_local.callable_storage_abi)
        self.assertEqual(item_local.callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")
        self.assertEqual(saved_local.callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")

    def test_saved_list_iterator_lowering_propagates_recursive_storage_metadata(self):
        source = """
def handle(f: callable[[int64], int64]) -> int64:
    values: list[tuple[tuple[callable[[int64], int64]]]] = [((f,),)]
    it = iter(values)
    total: int64 = 0
    for item in it:
        total = total + item[0][0](1)
    return total
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        item_local = next(local for local in handle.locals if local.name == "%item_addr")
        self.assertIsNotNone(item_local.callable_storage_abi)
        self.assertEqual(item_local.callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")

    def test_saved_set_iterator_lowering_propagates_recursive_storage_metadata(self):
        source = """
def handle() -> int64:
    values: set[int64] = {1, 2, 3}
    it = iter(values)
    total: int64 = 0
    for item in it:
        total = total + item
    return total
"""
        _, mir = _lower_std_source_mir(source)
        handle = next(item for item in mir.functions if item.name == "handle")
        callees = _called_function_names(handle)
        self.assertTrue(any("____iter__" in name for name in callees), callees)
        self.assertTrue(any("____next_opt__" in name for name in callees), callees)

    def test_tuple_loop_target_preserves_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[tuple_child, tuple_child])

        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = tuple_type
        item_ref = HirNameRef(name="item")
        item_ref.resolved_type = tuple_child
        loop = HirFor(target="item", iterable=values_ref, body=[HirExprStmt(expr=item_ref)])

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=tuple_type)],
            return_type=INT64,
            body=[loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        elem_addr = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.GEP
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_iter_elem")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        elem_load = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_iter_value")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        item_addr = next(local for local in handle.locals if local.name == "%item_addr")
        item_body_load = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%load")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )

        for value in (elem_addr, elem_load, item_addr, item_body_load):
            self.assertEqual(
                value.callable_storage_abi.describe(),
                "tuple(tuple(callable(clean)))",
            )

    def test_tuple_loop_projects_recursive_container_element_metadata(self):
        classes: dict[str, HirClass] = {}
        list_child = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        dict_child = self._std_dict_type(classes, "dict__i64__fn", INT64, CALLABLE_INT)
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        list_tuple_type = HirTupleType(elements=[list_child, list_child])
        dict_tuple_type = HirTupleType(elements=[dict_child, dict_child])
        tuple_tuple_type = HirTupleType(elements=[tuple_child, tuple_child])

        def name_ref(name: str, typ):
            ref = HirNameRef(name=name)
            ref.resolved_type = typ
            return ref

        loops = [
            HirFor(
                target="list_item",
                iterable=name_ref("lists", list_tuple_type),
                body=[HirExprStmt(expr=name_ref("list_item", list_child))],
            ),
            HirFor(
                target="dict_item",
                iterable=name_ref("dicts", dict_tuple_type),
                body=[HirExprStmt(expr=name_ref("dict_item", dict_child))],
            ),
            HirFor(
                target="tuple_item",
                iterable=name_ref("tuples", tuple_tuple_type),
                body=[HirExprStmt(expr=name_ref("tuple_item", tuple_child))],
            ),
        ]
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="lists", type_annotation=list_tuple_type),
                HirParam(name="dicts", type_annotation=dict_tuple_type),
                HirParam(name="tuples", type_annotation=tuple_tuple_type),
            ],
            return_type=INT64,
            body=[*loops, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[*classes.values(), func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        list_item = next(local for local in handle.locals if local.name == "%list_item_addr")
        dict_item = next(local for local in handle.locals if local.name == "%dict_item_addr")
        tuple_item = next(local for local in handle.locals if local.name == "%tuple_item_addr")
        elem_addrs = [
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.GEP
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_iter_elem")
        ]
        elem_values = [
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_iter_value")
        ]

        list_desc = "fields(__data=ref(callable(clean)))"
        dict_desc = "fields(__values=ref(callable(clean)))"
        tuple_desc = "tuple(callable(clean))"
        self.assertEqual(list_item.callable_storage_abi.describe(), list_desc)
        self.assertEqual(dict_item.callable_storage_abi.describe(), dict_desc)
        self.assertEqual(tuple_item.callable_storage_abi.describe(), tuple_desc)
        self.assertIn(list_desc, {value.callable_storage_abi.describe() for value in elem_addrs})
        self.assertIn(dict_desc, {value.callable_storage_abi.describe() for value in elem_addrs})
        self.assertIn(tuple_desc, {value.callable_storage_abi.describe() for value in elem_addrs})
        self.assertIn(list_desc, {value.callable_storage_abi.describe() for value in elem_values})
        self.assertIn(dict_desc, {value.callable_storage_abi.describe() for value in elem_values})
        self.assertIn(tuple_desc, {value.callable_storage_abi.describe() for value in elem_values})

    def test_saved_tuple_iterator_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[tuple_child, tuple_child])

        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = tuple_type
        iter_type = HirTupleIteratorType(
            elements=tuple(tuple_type.elements),
            value_type=tuple_child,
        )
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[values_ref])
        iter_call.resolved_type = iter_type
        iter_decl = HirVarDecl(name="it", type_annotation=iter_type, initializer=iter_call)
        iter_decl.resolved_type = iter_type

        iter_ref = HirNameRef(name="it")
        iter_ref.resolved_type = iter_type
        item_ref = HirNameRef(name="item")
        item_ref.resolved_type = tuple_child
        loop = HirFor(target="item", iterable=iter_ref, body=[HirExprStmt(expr=item_ref)])

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=tuple_type)],
            return_type=INT64,
            body=[iter_decl, loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        iterator_alloc = next(local for local in handle.locals if local.name.startswith("%tuple_iter"))
        tuple_slot = next(
            local for local in handle.locals
            if local.name.startswith("%tuple_iter_tuple_slot")
            and getattr(local, "callable_storage_abi", None) is not None
        )
        elem_addr = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.GEP
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_iter_elem")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        elem_load = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%tuple_iter_value")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        item_addr = next(local for local in handle.locals if local.name == "%item_addr")
        item_body_load = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%load")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
            and instr.dest.callable_storage_abi.describe() == "tuple(tuple(callable(clean)))"
        )

        self.assertEqual(
            iterator_alloc.callable_storage_abi.describe(),
            "tuple(tuple(tuple(callable(clean))), tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            tuple_slot.callable_storage_abi.describe(),
            "tuple(tuple(tuple(callable(clean))), tuple(tuple(callable(clean))))",
        )
        for value in (elem_addr, elem_load, item_addr, item_body_load):
            self.assertEqual(
                value.callable_storage_abi.describe(),
                "tuple(tuple(callable(clean)))",
            )

    def test_codegen_tuple_iterator_type_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        iter_storage_type = HirTupleIteratorType(
            elements=tuple(tuple_type.elements),
            value_type=tuple_type.elements[0],
            is_storage=True,
        )
        abi = clean_callable_storage_abi_for_type(tuple_type)
        var = MirVar(name="%it_storage", type=iter_storage_type)
        var.callable_storage_abi = abi
        codegen = LLVMCodeGen("tuple_iterator_recursive_layout")

        llvm_type = str(codegen._llvm_type_for_mir_var(var))

        self.assertIn("i64 (i8*, i64)*", llvm_type)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", llvm_type)

    def test_codegen_array_iterator_type_uses_recursive_storage_metadata(self):
        array_type = HirArrayType(inner=HirTupleType(elements=[CALLABLE_INT]), size=2)
        iter_storage_type = HirArrayIteratorType(
            inner=array_type.inner,
            array_size=cast(int, array_type.size),
            is_storage=True,
        )
        abi = clean_callable_storage_abi_for_type(array_type)
        var = MirVar(name="%it_storage", type=iter_storage_type)
        var.callable_storage_abi = abi
        codegen = LLVMCodeGen("array_iterator_recursive_layout")

        llvm_type = str(codegen._llvm_type_for_mir_var(var))

        self.assertIn("[2 x {{i64 (i8*, i64)*, i8*}}]*", llvm_type)
        self.assertNotIn("[2 x {{i64, {i64, {i8*, i64}, i8*}}*}]*", llvm_type)

    def test_codegen_array_type_consumes_recursive_element_storage_metadata(self):
        array_type = HirArrayType(inner=CALLABLE_INT, size=2)
        abi = clean_callable_storage_abi_for_type(array_type)
        codegen = LLVMCodeGen("array_callable_recursive_layout")

        llvm_type = str(codegen._llvm_type_for_callable_storage_abi(array_type, abi))

        self.assertIn("[2 x {i64 (i8*, i64)*, i8*}]", llvm_type)
        self.assertNotIn("__cy_legacy_exc_state", llvm_type)

    def test_codegen_array_lifecycle_uses_recursive_storage_layout(self):
        array_type = HirArrayType(inner=CALLABLE_INT, size=2)
        abi = clean_callable_storage_abi_for_type(array_type)
        seen_array_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_type_for_callable_storage_abi(self, hir_type, callable_storage_abi):
                if isinstance(hir_type, HirArrayType):
                    seen_array_abis.append(callable_storage_abi.describe() if callable_storage_abi is not None else None)
                return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

        codegen = RecordingCodeGen("array_callable_lifecycle_recursive_layout")
        self._declare_cleanup_externs(codegen)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        meta = {
            "array_type": array_type,
            "callable_storage_abi": abi,
            "skip_elem_ctor": True,
        }
        dest = MirVar(name="%array_value", type=array_type)
        codegen._emit_new_array(
            MirInstr(
                opcode=Opcode.NEW_ARRAY,
                dest=dest,
                rhs=MirOperand(kind="const", value=meta),
            )
        )
        placement_dest = MirVar(name="%placement_array", type=array_type)
        array_ptr_type = ll.create_pointer_type(codegen._llvm_type_for_callable_storage_abi(array_type, abi))
        codegen._bind_mir_var(placement_dest, codegen._builder.alloca(array_ptr_type.pointee, name="placement_array"))
        codegen._emit_placement_array(
            MirInstr(
                opcode=Opcode.PLACEMENT_ARRAY,
                lhs=MirOperand(kind="var", value=placement_dest),
                rhs=MirOperand(kind="const", value=meta),
            )
        )
        codegen._emit_delete_array(
            MirInstr(
                opcode=Opcode.DELETE_ARRAY,
                lhs=MirOperand(kind="var", value=dest),
                rhs=MirOperand(kind="const", value=meta),
            )
        )
        codegen._emit_array_ctor_cleanup(
            MirInstr(
                opcode=Opcode.ARRAY_CTOR_CLEANUP,
                lhs=MirOperand(kind="var", value=placement_dest),
                rhs=MirOperand(kind="const", value={
                    **meta,
                    "constructed_count": 0,
                    "owns_storage": False,
                }),
            )
        )
        codegen._builder.ret_void()

        self.assertGreaterEqual(seen_array_abis.count("array(callable(clean))"), 6)
        self.assertIn("[2 x {i64 (i8*, i64)*, i8*}]*", str(codegen._llvm_module))

    def test_codegen_array_cleanup_consumes_recursive_element_storage_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_type, size=2)
        abi = clean_callable_storage_abi_for_type(array_type)
        seen_cleanup_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _emit_owned_value_cleanup_from_ptr(self, typed_ptr, member_type, **kwargs):
                storage_abi = kwargs.get("callable_storage_abi")
                seen_cleanup_abis.append(storage_abi.describe() if storage_abi is not None else None)

        codegen = RecordingCodeGen("array_cleanup_recursive_layout")
        self._declare_cleanup_externs(codegen)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        array_var = MirVar(name="%values", type=array_type)
        llvm_array_type = codegen._llvm_type_for_callable_storage_abi(array_type, abi)
        codegen._bind_mir_var(array_var, codegen._builder.alloca(llvm_array_type, name="values"))
        meta = {
            "array_type": array_type,
            "callable_storage_abi": abi,
        }

        codegen._emit_delete_array(MirInstr(
            opcode=Opcode.DELETE_ARRAY,
            lhs=MirOperand(kind="var", value=array_var),
            rhs=MirOperand(kind="const", value=meta),
        ))
        codegen._emit_array_ctor_cleanup(MirInstr(
            opcode=Opcode.ARRAY_CTOR_CLEANUP,
            lhs=MirOperand(kind="var", value=array_var),
            rhs=MirOperand(kind="const", value={
                **meta,
                "constructed_count": 1,
                "owns_storage": False,
            }),
        ))
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()

        self.assertGreaterEqual(seen_cleanup_abis.count("tuple(callable(clean))"), 3)

    def test_mir_array_lifecycle_payload_preserves_recursive_storage_metadata(self):
        array_type = HirArrayType(inner=CALLABLE_INT, size=2)
        abi = clean_callable_storage_abi_for_type(array_type)
        ref_type = HirRefType(inner=array_type)
        lowerer = MirLowerer()
        func = MirFunction(name="array_lifecycle_payload")
        entry = func.new_block("entry")
        lowerer._current_func = func
        lowerer._current_block = entry

        target_ref = MirVar(name="%target", type=ref_type)
        target_ref.ref_inner_callable_storage_abi = abi
        lowerer._emit_delete(target_ref, array_type)
        delete_meta = entry.instructions[-1].rhs.value

        array_var = MirVar(name="%array", type=array_type)
        array_var.callable_storage_abi = abi
        cleanup = lowerer._build_zero_cost_array_ctor_cleanup_landing(
            array_var,
            array_type,
            "Item",
            constructed_count=1,
            owns_storage=False,
        )
        cleanup_meta = cleanup.instructions[0].rhs.value

        self.assertIs(delete_meta["callable_storage_abi"], abi)
        self.assertIs(cleanup_meta["callable_storage_abi"], abi)

    def test_array_subscript_projects_recursive_element_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=2)
        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = array_type
        index = HirLiteral(value=0, kind="int")
        index.resolved_type = INT64
        subscript = HirSubscript(obj=values_ref, index=index)
        subscript.resolved_type = element_type
        item_decl = HirVarDecl(name="item", type_annotation=element_type, initializer=subscript)
        item_decl.resolved_type = element_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=array_type)],
            return_type=INT64,
            body=[item_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        elem_addr = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%arr_elem")
        )
        subscript_value = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%subscript")
        )
        item_slot = next(item for item in handle.locals if item.name == "%item_addr")

        self.assertEqual(elem_addr.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(subscript_value.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(item_slot.callable_storage_abi.describe(), "tuple(callable(clean))")

    def test_array_index_loop_projects_recursive_element_metadata(self):
        array_type = HirArrayType(inner=CALLABLE_INT, size=2)
        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = array_type
        loop = HirFor(target="item", iterable=values_ref, body=[])
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=array_type)],
            return_type=INT64,
            body=[loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        elem_addr = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_iter_elem")
        )
        elem_value = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_iter_value")
        )
        target_slot = next(item for item in handle.locals if item.name == "%item_addr")

        self.assertEqual(elem_addr.callable_storage_abi.describe(), "callable(clean)")
        self.assertEqual(elem_value.callable_storage_abi.describe(), "callable(clean)")
        self.assertEqual(target_slot.callable_storage_abi.describe(), "callable(clean)")
        self.assertEqual(target_slot.callable_abi, "clean")

    def test_saved_array_iterator_projects_recursive_element_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=2)
        iter_type = HirArrayIteratorType(inner=element_type, array_size=2)
        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = array_type
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[values_ref])
        iter_call.resolved_type = iter_type
        iter_decl = HirVarDecl(name="it", type_annotation=iter_type, initializer=iter_call)
        iter_decl.resolved_type = iter_type
        iter_ref = HirNameRef(name="it")
        iter_ref.resolved_type = iter_type
        loop = HirFor(target="item", iterable=iter_ref, body=[])
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=array_type)],
            return_type=INT64,
            body=[iter_decl, loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        iterator_storage = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_iter")
            and isinstance(getattr(instr.dest, "type", None), HirArrayIteratorType)
            and instr.dest.type.is_storage
        )
        array_slot = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_iter_array_slot")
        )
        elem_value = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_iter_value")
        )
        target_slot = next(item for item in handle.locals if item.name == "%item_addr")

        self.assertEqual(iterator_storage.callable_storage_abi.describe(), "array(tuple(callable(clean)))")
        self.assertEqual(array_slot.callable_storage_abi.describe(), "array(tuple(callable(clean)))")
        self.assertEqual(elem_value.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(target_slot.callable_storage_abi.describe(), "tuple(callable(clean))")

    def test_array_membership_projects_recursive_element_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=2)
        needle_ref = HirNameRef(name="needle")
        needle_ref.resolved_type = element_type
        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = array_type
        contains = HirBinOp(op="in", left=needle_ref, right=values_ref)
        contains.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        contains_decl = HirVarDecl(name="has_item", type_annotation=contains.resolved_type, initializer=contains)
        contains_decl.resolved_type = contains.resolved_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="needle", type_annotation=element_type),
                HirParam(name="values", type_annotation=array_type),
            ],
            return_type=INT64,
            body=[contains_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        elem_addr = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_contains_elem_addr")
        )
        elem_value = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None and instr.dest.name.startswith("%array_contains_elem")
        )

        self.assertEqual(elem_addr.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(elem_value.callable_storage_abi.describe(), "tuple(callable(clean))")

    def test_array_constructor_expression_projects_recursive_element_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        tuple_value = HirTupleLiteral(elements=[f_ref])
        tuple_value.resolved_type = element_type
        array_expr = HirArrayConsExpr(element_type=element_type, size=1, elements=[tuple_value])
        array_expr.resolved_type = array_type
        values_decl = HirVarDecl(name="values", type_annotation=array_type, initializer=array_expr)
        values_decl.resolved_type = array_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[values_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        array_value = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith("%array")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        elem_addr = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith("%arr_gep")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        stored_value = next(
            instr.lhs.value
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.STORE
            and instr.rhs.kind == "var"
            and instr.rhs.value is elem_addr
            and instr.lhs.kind == "var"
        )

        self.assertEqual(array_value.callable_storage_abi.describe(), "array(tuple(callable(clean)))")
        self.assertEqual(elem_addr.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(stored_value.callable_storage_abi.describe(), "tuple(callable(clean))")

    def test_array_subscript_assignment_uses_element_clean_callable_context(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = array_type
        index = HirLiteral(value=0, kind="int")
        index.resolved_type = INT64
        target = HirSubscript(obj=values_ref, index=index)
        target.resolved_type = element_type
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        tuple_value = HirTupleLiteral(elements=[f_ref])
        tuple_value.resolved_type = element_type
        assign = HirAssign(target=target, value=tuple_value)
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="values", type_annotation=array_type),
                HirParam(name="f", type_annotation=CALLABLE_INT),
            ],
            return_type=INT64,
            body=[assign, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        elem_addr = next(
            instr.dest
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith("%arr_elem")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        )
        stored_value = next(
            instr.lhs.value
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.STORE
            and instr.rhs.kind == "var"
            and instr.rhs.value is elem_addr
            and instr.lhs.kind == "var"
        )

        self.assertEqual(elem_addr.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(stored_value.callable_storage_abi.describe(), "tuple(callable(clean))")

    def test_local_array_registers_recursive_scope_cleanup(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        tuple_value = HirTupleLiteral(elements=[f_ref])
        tuple_value.resolved_type = element_type
        array_expr = HirArrayConsExpr(element_type=element_type, size=1, elements=[tuple_value])
        array_expr.resolved_type = array_type
        values_decl = HirVarDecl(name="values", type_annotation=array_type, initializer=array_expr)
        values_decl.resolved_type = array_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[values_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        cleanup = _cleanup_payloads(handle, Opcode.ARRAY_CTOR_CLEANUP)[0]

        self.assertFalse(cleanup["owns_storage"])
        self.assertEqual(cleanup["constructed_count"], 1)
        self.assertEqual(
            cleanup["callable_storage_abi"].describe(),
            "array(tuple(callable(clean)))",
        )

    def test_array_parameter_registers_recursive_scope_cleanup(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=array_type)],
            return_type=INT64,
            body=[HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        cleanup = _cleanup_payloads(handle, Opcode.ARRAY_CTOR_CLEANUP)[0]

        self.assertFalse(cleanup["owns_storage"])
        self.assertEqual(cleanup["constructed_count"], 1)
        self.assertEqual(
            cleanup["callable_storage_abi"].describe(),
            "array(tuple(callable(clean)))",
        )

    def test_array_param_and_local_array_constructor_share_clean_recursive_context(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        tuple_value = HirTupleLiteral(elements=[f_ref])
        tuple_value.resolved_type = element_type
        array_expr = HirArrayConsExpr(element_type=element_type, size=1, elements=[tuple_value])
        array_expr.resolved_type = array_type
        values_decl = HirVarDecl(name="values", type_annotation=array_type, initializer=array_expr)
        values_decl.resolved_type = array_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="param_values", type_annotation=array_type),
                HirParam(name="f", type_annotation=CALLABLE_INT),
            ],
            return_type=INT64,
            body=[values_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        cleanups = _cleanup_payloads(handle, Opcode.ARRAY_CTOR_CLEANUP)

        self.assertGreaterEqual(len(cleanups), 2)
        self.assertTrue(all(not cleanup["owns_storage"] for cleanup in cleanups))
        self.assertGreaterEqual(
            sum(
                1
                for cleanup in cleanups
                if cleanup["callable_storage_abi"].describe()
                == "array(tuple(callable(clean)))"
            ),
            2,
        )

    def test_function_return_array_constructor_propagates_recursive_storage_metadata(self):
        element_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=element_type, size=1)
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        tuple_value = HirTupleLiteral(elements=[f_ref])
        tuple_value.resolved_type = element_type
        array_expr = HirArrayConsExpr(element_type=element_type, size=1, elements=[tuple_value])
        array_expr.resolved_type = array_type
        func = HirFunction(
            name="make_values",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=array_type,
            body=[HirReturn(value=array_expr)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        make_values = next(item for item in mir.functions if item.name == "make_values")

        self.assertIsNotNone(make_values.return_callable_storage_abi)
        self.assertEqual(
            make_values.return_callable_storage_abi.describe(),
            "array(tuple(callable(clean)))",
        )
        array_copy = next(
            instr
            for block in make_values.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.ARRAY_COPY
        )
        self.assertEqual(
            array_copy.rhs.value["callable_storage_abi"].describe(),
            "array(tuple(callable(clean)))",
        )
        self.assertEqual(
            array_copy.dest.callable_storage_abi.describe(),
            "array(tuple(callable(clean)))",
        )

    def test_codegen_array_copy_consumes_recursive_element_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_child, size=1)
        abi = clean_callable_storage_abi_for_type(array_type)
        seen_array_abis: list[str | None] = []
        seen_tuple_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _retain_array_for_value_boundary(self, value, array_type, source_var=None, **kwargs):
                storage_abi = kwargs.get("callable_storage_abi")
                seen_array_abis.append(storage_abi.describe() if storage_abi is not None else None)
                return super()._retain_array_for_value_boundary(value, array_type, source_var, **kwargs)

            def _emit_tuple_copy_value(self, tuple_value, tuple_type, **kwargs):
                storage_abi = kwargs.get("callable_storage_abi")
                seen_tuple_abis.append(storage_abi.describe() if storage_abi is not None else None)
                return tuple_value

        codegen = RecordingCodeGen("array_copy_recursive_layout")
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%source", type=array_type)
        source.callable_storage_abi = abi
        dest = MirVar(name="%dest", type=array_type)
        codegen._bind_mir_var(source, ll.create_constant(codegen._llvm_type_for_callable_storage_abi(array_type, abi), None))

        codegen._emit_array_copy(MirInstr(
            opcode=Opcode.ARRAY_COPY,
            dest=dest,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "type": array_type,
                "callable_storage_abi": abi,
            }),
        ))

        self.assertIn("array(tuple(callable(clean)))", seen_array_abis)
        self.assertIn("tuple(callable(clean))", seen_tuple_abis)

    def test_codegen_ref_variant_type_consumes_recursive_inner_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        ref_type = HirRefType(inner=variant_type)
        abi = clean_callable_storage_abi_for_type(ref_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("ref_variant_recursive_layout")
        codegen._llvm_type_for_callable_storage_abi(ref_type, abi)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_mir_ref_variant_type_consumes_recursive_inner_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        ref_type = HirRefType(inner=variant_type)
        inner_abi = clean_callable_storage_abi_for_type(variant_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("mir_ref_variant_recursive_layout")
        var = MirVar(name="%slot", type=ref_type)
        var.ref_inner_callable_storage_abi = inner_abi

        codegen._llvm_type_for_mir_var(var)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_function_ref_variant_signature_consumes_recursive_inner_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        ref_type = HirRefType(inner=variant_type)
        inner_abi = clean_callable_storage_abi_for_type(variant_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("function_ref_variant_recursive_layout")
        param = MirVar(name="%slot", type=ref_type)
        param.ref_inner_callable_storage_abi = inner_abi
        func = MirFunction(name="handle", params=[param], return_type=ref_type)
        func.return_ref_inner_callable_storage_abi = inner_abi

        codegen._declare_function(func)

        self.assertGreaterEqual(
            seen_variant_abis.count("variant(tuple(callable(clean)), none)"),
            2,
        )

    def test_codegen_vref_extract_object_uses_dest_recursive_ref_layout(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        ref_type = HirRefType(inner=variant_type)
        inner_abi = clean_callable_storage_abi_for_type(variant_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("vref_extract_object_recursive_ref_layout")
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%value", type=HirUnresolvedType(name="vref"))
        codegen._bind_mir_var(source, ll.create_constant(codegen._vref_type, None))
        dest = MirVar(name="%obj", type=ref_type)
        dest.ref_inner_callable_storage_abi = inner_abi

        codegen._emit_vref_instr(MirInstr(
            opcode=Opcode.VREF_CALL,
            lhs=MirOperand(kind="var", value=source),
            dest=dest,
            rhs=MirOperand(kind="const", value={"extract_object": True}),
        ))

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_ptr_add_uses_dest_recursive_ref_layout(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        ref_type = HirRefType(inner=variant_type)
        inner_abi = clean_callable_storage_abi_for_type(variant_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("ptr_add_recursive_ref_layout")
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        addr = MirVar(name="%addr", type=INT64)
        offset = MirVar(name="%offset", type=INT64)
        dest = MirVar(name="%next", type=ref_type)
        dest.ref_inner_callable_storage_abi = inner_abi
        codegen._bind_mir_var(addr, ll.create_constant(codegen._int64, 1024))
        codegen._bind_mir_var(offset, ll.create_constant(codegen._int64, 1))

        codegen._emit_memory_instr(MirInstr(
            opcode=Opcode.PTR_ADD,
            lhs=MirOperand(kind="var", value=addr),
            rhs=MirOperand(kind="var", value=offset),
            dest=dest,
        ))

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_raw_alloc_uses_dest_recursive_ref_layout(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        ref_type = HirRefType(inner=variant_type)
        inner_abi = clean_callable_storage_abi_for_type(variant_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("raw_alloc_recursive_ref_layout")
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        count = MirVar(name="%count", type=INT64)
        dest = MirVar(name="%items", type=ref_type)
        dest.ref_inner_callable_storage_abi = inner_abi
        codegen._bind_mir_var(count, ll.create_constant(codegen._int64, 1))

        codegen._emit_memory_instr(MirInstr(
            opcode=Opcode.RAW_ALLOC,
            lhs=MirOperand(kind="var", value=count),
            rhs=MirOperand(kind="const", value=variant_type),
            dest=dest,
        ))

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_function_variant_signature_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(variant_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("function_variant_recursive_layout")
        param = MirVar(name="%value", type=variant_type)
        param.callable_storage_abi = abi
        func = MirFunction(name="handle", params=[param], return_type=variant_type)
        func.return_callable_storage_abi = abi

        codegen._declare_function(func)

        self.assertGreaterEqual(
            seen_variant_abis.count("variant(tuple(callable(clean)), none)"),
            2,
        )

    def test_codegen_function_array_signature_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_child, size=1)
        abi = clean_callable_storage_abi_for_type(array_type)
        seen_array_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_type_for_callable_storage_abi(self, hir_type, callable_storage_abi):
                if isinstance(hir_type, HirArrayType):
                    seen_array_abis.append(callable_storage_abi.describe() if callable_storage_abi is not None else None)
                return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

        codegen = RecordingCodeGen("function_array_recursive_layout")
        param = MirVar(name="%value", type=array_type)
        param.callable_storage_abi = abi
        func = MirFunction(name="handle", params=[param], return_type=array_type)
        func.return_callable_storage_abi = abi

        codegen._declare_function(func)

        self.assertGreaterEqual(
            seen_array_abis.count("array(tuple(callable(clean)))"),
            2,
        )

    def test_codegen_array_value_boundary_consumes_recursive_element_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_child, size=1)
        abi = clean_callable_storage_abi_for_type(array_type)
        seen_tuple_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _emit_tuple_copy_value(self, tuple_value, tuple_type, **kwargs):
                storage_abi = kwargs.get("callable_storage_abi")
                seen_tuple_abis.append(storage_abi.describe() if storage_abi is not None else None)
                return tuple_value

        codegen = RecordingCodeGen("array_value_boundary_recursive_layout")
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        array_value = ll.create_constant(codegen._llvm_type_for_callable_storage_abi(array_type, abi), None)

        codegen._retain_value_for_container_boundary(
            array_value,
            array_type,
            callable_storage_abi=abi,
        )

        self.assertIn("tuple(callable(clean))", seen_tuple_abis)

    def test_codegen_clean_callable_signature_consumes_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        callable_type = HirFuncType(params=[tuple_type], return_type=tuple_type)
        codegen = LLVMCodeGen("clean_callable_signature_recursive")

        legacy_layout = str(codegen._llvm_legacy_callable_function_type(callable_type))
        clean_layout = str(codegen._llvm_clean_function_type(callable_type))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_param_type_rejects_unnamed_callable_abi_selection(self):
        codegen = LLVMCodeGen("param_type_rejects_unnamed_callable_abi")

        with self.assertRaisesRegex(TypeError, "explicit named callable ABI helper"):
            codegen._llvm_param_type(CALLABLE_INT)

        self.assertIn("i64 (i8*, i64)*", str(codegen._llvm_clean_callable_type(CALLABLE_INT)))
        self.assertIn("i64 (i8*, i64,", str(codegen._llvm_legacy_callable_type(CALLABLE_INT)))

    def test_codegen_mir_callable_var_requires_clean_metadata(self):
        codegen = LLVMCodeGen("mir_callable_var_requires_clean_metadata")
        legacy_var = MirVar(name="%callback", type=CALLABLE_INT)

        with self.assertRaisesRegex(TypeError, "legacy callable value generation is disabled for MIR callable value layout"):
            codegen._llvm_type_for_mir_var(legacy_var)

        clean_var = MirVar(name="%clean_callback", type=CALLABLE_INT)
        clean_var.callable_storage_abi = clean_callable_storage_abi_for_type(CALLABLE_INT)

        self.assertEqual(
            str(codegen._llvm_type_for_mir_var(clean_var)),
            str(codegen._llvm_clean_callable_type(CALLABLE_INT)),
        )

    def test_codegen_global_callable_requires_clean_metadata(self):
        codegen = LLVMCodeGen("global_callable_requires_clean_metadata")
        legacy_global = MirGlobalVar(name="callback", symbol="@callback", type=CALLABLE_INT)

        with self.assertRaisesRegex(TypeError, "legacy callable value generation is disabled for global callable declaration"):
            codegen._declare_global_var(legacy_global)

        clean_global = MirGlobalVar(name="clean_callback", symbol="@clean_callback", type=CALLABLE_INT)
        clean_global.callable_storage_abi = clean_callable_storage_abi_for_type(CALLABLE_INT)
        codegen._declare_global_var(clean_global)

        storage = codegen._var_cache["@clean_callback"]
        self.assertEqual(str(storage.type.pointee), str(codegen._llvm_clean_callable_type(CALLABLE_INT)))

    def test_function_return_set_propagates_recursive_storage_metadata(self):
        source = """
def make(values: set[int64]) -> set[int64]:
    return values

def handle(values: set[int64]) -> int64:
    local: set[int64] = make(values)
    total: int64 = 0
    for item in local:
        total = total + item
    return total
"""
        _, mir = _lower_std_source_mir(source)
        handle_mir = next(item for item in mir.functions if item.name == "handle")
        callees = _called_function_names(handle_mir)
        self.assertIn("make", callees)
        self.assertTrue(any("____next_opt__" in name for name in callees), callees)

    def test_function_return_set_literal_proves_recursive_storage_metadata(self):
        source = """
def make() -> set[int64]:
    return {1, 2}

def handle() -> int64:
    values: set[int64] = make()
    return len(values)
"""
        _, mir = _lower_std_source_mir(source)
        make_mir = next(item for item in mir.functions if item.name == "make")
        handle_mir = next(item for item in mir.functions if item.name == "handle")
        self.assertTrue(any("set__int64__add" in name for name in _called_function_names(make_mir)))
        self.assertIn("make", _called_function_names(handle_mir))
        self.assertTrue(any("set__int64____del__" in name for name in _called_function_names(handle_mir)))

    def test_variant_construction_payload_carries_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_child, INT64])

        func_ref = HirNameRef(name="f")
        func_ref.resolved_type = CALLABLE_INT
        inner_tuple = HirTupleLiteral(elements=[func_ref])
        inner_tuple.resolved_type = HirTupleType(elements=[CALLABLE_INT])
        outer_tuple = HirTupleLiteral(elements=[inner_tuple])
        outer_tuple.resolved_type = tuple_child
        variant_expr = HirVariantConsExpr(
            variant_type=variant_type,
            value=outer_tuple,
            selected_index=0,
        )
        variant_expr.resolved_type = variant_type

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[HirExprStmt(expr=variant_expr), HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        variant_new = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.VARIANT_NEW
        )

        self.assertEqual(
            variant_new.rhs.value["callable_storage_abi"].describe(),
            "tuple(tuple(callable(clean)))",
        )

    def test_codegen_variant_member_type_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        abi = clean_callable_storage_abi_for_type(tuple_child)
        codegen = LLVMCodeGen("variant_member_recursive_layout")

        legacy_layout = str(codegen._llvm_variant_member_value_type(tuple_child))
        clean_layout = str(
            codegen._llvm_variant_member_value_type(
                tuple_child,
                callable_storage_abi=abi,
            )
        )

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_variant_ref_member_type_uses_recursive_pointee_layout(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        inner_variant = HirVariantType(members=[tuple_child, INT64])
        ref_member = HirRefType(inner=inner_variant)
        abi = clean_callable_storage_abi_for_type(ref_member)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("variant_ref_member_recursive_layout")

        codegen._llvm_variant_member_value_type(ref_member)
        codegen._llvm_variant_member_value_type(ref_member, callable_storage_abi=abi)

        self.assertIn("variant(tuple(tuple(callable(clean))), none)", seen_variant_abis)

    def test_codegen_variant_unwrap_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(tuple_child)
        codegen = LLVMCodeGen("variant_unwrap_recursive_layout")
        fn_type = ll.create_function_type(ll.create_void_type(), [codegen._llvm_type(variant_type)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%value", type=variant_type)
        dest = MirVar(name="%member", type=tuple_child)
        codegen._bind_mir_var(source, fn.args[0])

        codegen._emit_variant_unwrap(MirInstr(
            opcode=Opcode.VARIANT_UNWRAP,
            dest=dest,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "member_index": 0,
                "member_type": tuple_child,
                "callable_storage_abi": abi,
            }),
        ))
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIs(dest.callable_storage_abi, abi)
        self.assertEqual(dest.callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_member_addr_preserves_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(tuple_child)
        codegen = LLVMCodeGen("variant_member_addr_recursive_metadata")
        fn_type = ll.create_function_type(ll.create_void_type(), [])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%value", type=variant_type)
        dest = MirVar(name="%member_addr", type=tuple_child)
        variant_slot = codegen._builder.alloca(codegen._llvm_type(variant_type), name="variant_slot")
        codegen._bind_mir_var(source, variant_slot)

        codegen._emit_variant_member_addr(MirInstr(
            opcode=Opcode.VARIANT_MEMBER_ADDR,
            dest=dest,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "member_index": 0,
                "member_type": tuple_child,
                "callable_storage_abi": abi,
            }),
        ))
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIs(dest.callable_storage_abi, abi)
        self.assertEqual(dest.callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_member_addr_value_fallback_slot_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(tuple_child)
        seen_variant_member_abis: list[tuple[str | None, ...] | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                member_abis = kwargs.get("member_callable_storage_abis")
                seen_variant_member_abis.append(
                    tuple(member_abi.describe() if member_abi is not None else None for member_abi in member_abis)
                    if member_abis is not None
                    else None
                )
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("variant_member_addr_value_fallback_recursive_metadata")
        fn_type = ll.create_function_type(ll.create_void_type(), [codegen._llvm_type(variant_type)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%value", type=variant_type)
        dest = MirVar(name="%member_addr", type=tuple_child)
        codegen._bind_mir_var(source, fn.args[0])

        codegen._emit_variant_member_addr(MirInstr(
            opcode=Opcode.VARIANT_MEMBER_ADDR,
            dest=dest,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "member_index": 0,
                "member_type": tuple_child,
                "callable_storage_abi": abi,
            }),
        ))
        codegen._builder.ret_void()

        self.assertIn(("tuple(callable(clean))", None), seen_variant_member_abis)
        self.assertIs(dest.callable_storage_abi, abi)

    def test_codegen_variant_new_uses_recursive_member_storage_layout(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(tuple_child)
        codegen = LLVMCodeGen("variant_new_recursive_member_layout")
        fn_type = ll.create_function_type(ll.create_void_type(), [])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        value_type = codegen._llvm_variant_member_value_type(
            tuple_child,
            callable_storage_abi=abi,
        )
        value_slot = codegen._builder.alloca(value_type, name="value_slot")
        value = MirVar(name="%value", type=tuple_child)
        codegen._bind_mir_var(value, codegen._builder.load(value_slot, name="value"))
        dest = MirVar(name="%dest", type=variant_type)

        codegen._emit_variant_new(MirInstr(
            opcode=Opcode.VARIANT_NEW,
            lhs=MirOperand(kind="var", value=value),
            dest=dest,
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "selected_index": 0,
                "value_type": tuple_child,
                "callable_storage_abi": abi,
            }),
        ))
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn('%"dest_slot" = alloca {i64, [16 x i8]}', ir)
        self.assertIn(
            '%"variant_value_ptr" = bitcast [16 x i8]* %"variant_data_ptr" to {{{i64 (i8*, i64)*, i8*}}}*',
            ir,
        )
        self.assertEqual(
            dest.callable_storage_abi.describe(),
            "variant(tuple(tuple(callable(clean))), none)",
        )
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_unwrap_list_member_preserves_recursive_storage_metadata(self):
        classes: dict[str, HirClass] = {}
        list_type = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        variant_type = HirVariantType(members=[list_type, INT64])
        abi = clean_callable_storage_abi_for_type(list_type, classes=classes)
        codegen = LLVMCodeGen("variant_unwrap_list_recursive_metadata")
        codegen._hir_class_map = dict(classes)
        for cls in classes.values():
            codegen._declare_class_type(cls)
        fn_type = ll.create_function_type(ll.create_void_type(), [codegen._llvm_type(variant_type)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%value", type=variant_type)
        dest = MirVar(name="%member", type=list_type)
        codegen._bind_mir_var(source, fn.args[0])

        codegen._emit_variant_unwrap(MirInstr(
            opcode=Opcode.VARIANT_UNWRAP,
            dest=dest,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "member_index": 0,
                "member_type": list_type,
                "callable_storage_abi": abi,
            }),
        ))
        codegen._builder.ret_void()

        self.assertIs(dest.callable_storage_abi, abi)
        self.assertEqual(
            dest.callable_storage_abi.describe(),
            "fields(__data=ref(callable(clean)))",
        )

    def test_codegen_variant_unwrap_nested_variant_preserves_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        inner_variant_type = HirVariantType(members=[tuple_child, INT64])
        outer_variant_type = HirVariantType(members=[inner_variant_type, INT64])
        abi = clean_callable_storage_abi_for_type(inner_variant_type)
        codegen = LLVMCodeGen("variant_unwrap_nested_variant_recursive_metadata")
        fn_type = ll.create_function_type(ll.create_void_type(), [codegen._llvm_type(outer_variant_type)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%value", type=outer_variant_type)
        dest = MirVar(name="%member", type=inner_variant_type)
        codegen._bind_mir_var(source, fn.args[0])

        codegen._emit_variant_unwrap(MirInstr(
            opcode=Opcode.VARIANT_UNWRAP,
            dest=dest,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": outer_variant_type,
                "member_index": 0,
                "member_type": inner_variant_type,
                "callable_storage_abi": abi,
            }),
        ))
        codegen._builder.ret_void()

        self.assertIs(dest.callable_storage_abi, abi)
        self.assertEqual(dest.callable_storage_abi.describe(), "variant(tuple(callable(clean)), none)")

    def test_codegen_nested_variant_layout_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        inner_variant_type = HirVariantType(members=[tuple_child, INT64])
        outer_variant_type = HirVariantType(members=[inner_variant_type, INT64])
        abi = clean_callable_storage_abi_for_type(outer_variant_type)
        seen_member_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_member_value_type(self, value_type, **kwargs):
                member_abi = kwargs.get("callable_storage_abi")
                seen_member_abis.append(member_abi.describe() if member_abi is not None else None)
                return super()._llvm_variant_member_value_type(value_type, **kwargs)

        codegen = RecordingCodeGen("nested_variant_layout_recursive_metadata")
        codegen._llvm_variant_type(outer_variant_type, callable_storage_abi=abi)

        self.assertIn("tuple(callable(clean))", seen_member_abis)

    def test_codegen_variant_mir_var_type_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        inner_variant_type = HirVariantType(members=[tuple_child, INT64])
        outer_variant_type = HirVariantType(members=[inner_variant_type, INT64])
        abi = clean_callable_storage_abi_for_type(outer_variant_type)
        seen_member_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_member_value_type(self, value_type, **kwargs):
                member_abi = kwargs.get("callable_storage_abi")
                seen_member_abis.append(member_abi.describe() if member_abi is not None else None)
                return super()._llvm_variant_member_value_type(value_type, **kwargs)

        codegen = RecordingCodeGen("variant_mir_var_type_recursive_metadata")
        var = MirVar(name="%value", type=outer_variant_type)
        var.callable_storage_abi = abi

        codegen._llvm_type_for_mir_var(var)

        self.assertIn("tuple(callable(clean))", seen_member_abis)

    def test_codegen_tuple_variant_child_layout_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_child = HirVariantType(members=[tuple_child, INT64])
        tuple_type = HirTupleType(elements=[variant_child])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("tuple_variant_child_layout_recursive_metadata")
        codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_callable_thunk_variant_return_consumes_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        callable_type = HirFuncType(params=[], return_type=variant_type)
        hir_func = HirFunction(name="make", params=[], return_type=tuple_child)
        seen_member_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_member_value_type(self, value_type, **kwargs):
                member_abi = kwargs.get("callable_storage_abi")
                seen_member_abis.append(member_abi.describe() if member_abi is not None else None)
                return super()._llvm_variant_member_value_type(value_type, **kwargs)

        codegen = RecordingCodeGen("callable_thunk_variant_return_recursive_metadata")
        fn_type = ll.create_function_type(ll.create_void_type(), [])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        tuple_abi = clean_callable_storage_abi_for_type(tuple_child)
        value = ll.create_constant(
            codegen._llvm_tuple_type_for_abi(tuple_child, callable_storage_abi=tuple_abi),
            None,
        )

        codegen._adapt_callable_thunk_return(value, hir_func, callable_type)
        codegen._builder.ret_void()

        self.assertIn("tuple(callable(clean))", seen_member_abis)

    def test_callable_thunk_variant_member_selection_uses_hir_type_key(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[INT64, tuple_child])
        codegen = LLVMCodeGen("callable_thunk_variant_member_hir_key")

        def fail_llvm_type(_):
            raise AssertionError("_variant_return_member_index must not depend on LLVM layout")

        codegen._llvm_type = fail_llvm_type

        self.assertEqual(codegen._variant_return_member_index(variant_type, tuple_child), 1)

    def test_callable_union_extract_arg_uses_member_recursive_storage_layout(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[tuple_child, INT64])
        union_abi = clean_callable_storage_abi_for_type(union_type)
        seen_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_type_for_callable_storage_abi(self, hir_type, callable_storage_abi):
                if repr(hir_type) == repr(tuple_child):
                    seen_abis.append(callable_storage_abi.describe() if callable_storage_abi is not None else None)
                return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

        codegen = RecordingCodeGen("callable_union_extract_recursive_layout")
        fn_type = ll.create_function_type(ll.create_void_type(), [])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        variant_value = ll.create_constant(
            codegen._llvm_variant_type(union_type, callable_storage_abi=union_abi),
            None,
        )
        seen_abis.clear()

        codegen._extract_callable_union_arg(variant_value, tuple_child)
        codegen._builder.ret_void()

        self.assertIn("tuple(callable(clean))", seen_abis)

    def test_tuple_loop_variant_coercion_payload_carries_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[tuple_child, tuple_child])
        variant_type = HirVariantType(members=[tuple_child, INT64])

        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = tuple_type
        loop = HirFor(target="item", iterable=values_ref, body=[])
        target_decl = HirVarDecl(name="item", type_annotation=variant_type, initializer=None)
        target_decl.resolved_type = variant_type
        loop.target_declarations = [target_decl]

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=tuple_type)],
            return_type=INT64,
            body=[loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        variant_new = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.VARIANT_NEW
        )

        self.assertEqual(
            variant_new.rhs.value["callable_storage_abi"].describe(),
            "tuple(tuple(callable(clean)))",
        )

    def test_variant_destroy_carries_member_recursive_storage_metadata(self):
        array_child = HirArrayType(inner=CALLABLE_INT, size=1)
        tuple_child = HirTupleType(elements=[array_child])
        variant_type = HirVariantType(members=[tuple_child, INT64])

        func_ref = HirNameRef(name="f")
        func_ref.resolved_type = CALLABLE_INT
        array_cons = HirArrayConsExpr(element_type=CALLABLE_INT, size=1, elements=[func_ref])
        array_cons.resolved_type = array_child
        tuple_literal = HirTupleLiteral(elements=[array_cons])
        tuple_literal.resolved_type = tuple_child
        variant_expr = HirVariantConsExpr(
            variant_type=variant_type,
            value=tuple_literal,
            selected_index=0,
        )
        variant_expr.resolved_type = variant_type
        local_decl = HirVarDecl(name="value", type_annotation=variant_type, initializer=variant_expr)
        local_decl.resolved_type = variant_type

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[local_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        cleanup = _cleanup_payloads(handle, Opcode.VARIANT_DESTROY)[0]
        member_abis = cleanup.get("member_callable_storage_abis")

        self.assertIsNotNone(member_abis)
        self.assertEqual(member_abis[0].describe(), "tuple(array(callable(clean)))")
        self.assertIsNone(member_abis[1])

    def test_recursive_model_represents_variant_container_callable_storage(self):
        classes: dict[str, HirClass] = {}
        list_fn = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        tuple_type = HirTupleType(elements=[list_fn])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        list_type = self._std_list_type(classes, "list__variant_tuple_list_fn", variant_type)

        abi = clean_callable_storage_abi_for_type(list_type, classes=classes)

        self.assertIsNotNone(abi)
        self.assertEqual(
            abi.describe(),
            "fields(__data=ref(variant(tuple(fields(__data=ref(callable(clean)))), none)))",
        )

    def test_cleanup_payload_carries_recursive_storage_metadata(self):
        inner = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        storage_type = HirArrayType(inner=HirTupleType(elements=[HirArrayType(inner=inner, size=1)]), size=1)
        param_ref = HirNameRef(name="values")
        param_ref.resolved_type = storage_type
        local_decl = HirVarDecl(name="local", type_annotation=storage_type, initializer=param_ref)
        local_decl.resolved_type = storage_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=storage_type)],
            return_type=INT64,
            body=[local_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        cleanup = _cleanup_payloads(handle, Opcode.ARRAY_CTOR_CLEANUP)[0]
        abi = cleanup.get("callable_storage_abi")

        self.assertIsNotNone(abi)
        self.assertEqual(abi.describe(), "array(tuple(array(tuple(tuple(tuple(callable(clean)))))))")

    def test_cleanup_payload_projects_recursive_list_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        storage_type = HirArrayType(inner=tuple_child, size=1)
        param_ref = HirNameRef(name="values")
        param_ref.resolved_type = storage_type
        local_decl = HirVarDecl(name="local", type_annotation=storage_type, initializer=param_ref)
        local_decl.resolved_type = storage_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=storage_type)],
            return_type=INT64,
            body=[local_decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        cleanup = _cleanup_payloads(handle, Opcode.ARRAY_CTOR_CLEANUP)[0]

        self.assertEqual(cleanup["callable_storage_abi"].describe(), "array(tuple(tuple(callable(clean))))")

    def test_codegen_tuple_layout_uses_recursive_storage_metadata(self):
        typ = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        abi = clean_callable_storage_abi_for_type(typ)
        codegen = LLVMCodeGen("tuple_recursive_layout")

        legacy_layout = str(codegen._llvm_tuple_type_for_abi(typ))
        clean_layout = str(codegen._llvm_tuple_type_for_abi(typ, callable_storage_abi=abi))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_legacy_signature_handles_variant_callable_explicitly(self):
        typ = HirVariantType(members=[CALLABLE_INT, INT64])
        seen = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_legacy_signature_type(self, hir_type):
                seen.append(hir_type)
                return super()._llvm_legacy_signature_type(hir_type)

        codegen = RecordingCodeGen("legacy_variant_callable_layout")

        legacy_layout = str(codegen._llvm_legacy_signature_type(typ))

        self.assertEqual(legacy_layout, "{i64, [16 x i8]}")
        self.assertTrue(any(isinstance(item, HirFuncType) for item in seen))
        with self.assertRaisesRegex(TypeError, "callable type requires explicit callable ABI"):
            codegen._llvm_type(CALLABLE_INT)

    def test_codegen_function_param_tuple_uses_recursive_storage_metadata(self):
        typ = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        abi = clean_callable_storage_abi_for_type(typ)
        param = MirVar(name="%values", type=typ)
        param.callable_storage_abi = abi
        func = MirFunction(name="handle", params=[param], return_type=INT64)
        codegen = LLVMCodeGen("function_param_recursive_layout")

        codegen._declare_function(func)
        ir = str(codegen._llvm_module)

        self.assertIn('@"handle"', ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_lowering_function_return_tuple_records_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        name_ref = HirNameRef(name="f")
        name_ref.resolved_type = CALLABLE_INT
        tuple_literal = HirTupleLiteral(elements=[name_ref])
        tuple_literal.resolved_type = tuple_type
        func = HirFunction(
            name="make",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=tuple_type,
            body=[HirReturn(value=tuple_literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        make = next(item for item in mir.functions if item.name == "make")

        self.assertIsNotNone(make.return_callable_storage_abi)
        self.assertEqual(make.return_callable_storage_abi.describe(), "tuple(callable(clean))")

    def test_function_return_list_gate_uses_recursive_storage_model(self):
        source = """
def make(values: list[tuple[callable[[int64], int64]]]) -> list[tuple[callable[[int64], int64]]]:
    return values
"""
        _, mir = _lower_std_source_mir(source)
        make = next(item for item in mir.functions if item.name == "make")
        opcodes = {
            instr.opcode
            for block in make.blocks.values()
            for instr in block.instructions
        }
        self.assertIn(Opcode.CLASS_COPY, opcodes)

    def test_codegen_function_return_tuple_uses_recursive_storage_metadata(self):
        typ = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        abi = clean_callable_storage_abi_for_type(typ)
        func = MirFunction(name="make", return_type=typ)
        func.return_callable_storage_abi = abi
        codegen = LLVMCodeGen("function_return_recursive_layout")

        codegen._declare_function(func)
        ir = str(codegen._llvm_module)

        self.assertIn('@"make"', ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_global_tuple_uses_recursive_storage_metadata(self):
        typ = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        abi = clean_callable_storage_abi_for_type(typ)
        global_var = MirGlobalVar(name="values", symbol="@values", type=typ)
        global_var.callable_storage_abi = abi
        codegen = LLVMCodeGen("global_tuple_recursive_layout")

        codegen._declare_global_var(global_var)
        ir = str(codegen._llvm_module)

        self.assertIn('@"values"', ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_global_callable_uses_recursive_storage_metadata(self):
        abi = clean_callable_storage_abi_for_type(CALLABLE_INT)
        global_var = MirGlobalVar(name="callback", symbol="@callback", type=CALLABLE_INT)
        global_var.callable_storage_abi = abi
        codegen = LLVMCodeGen("global_callable_recursive_layout")

        codegen._declare_global_var(global_var)

        storage = codegen._var_cache["@callback"]
        self.assertEqual(str(storage.type.pointee), str(codegen._llvm_clean_callable_type(CALLABLE_INT)))
        self.assertNotIn("__cy_legacy_exc_state", str(codegen._llvm_module))

    def test_module_global_variant_records_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        global_decl = HirVarDecl(name="value", type_annotation=variant_type)
        global_decl.resolved_type = variant_type
        global_decl.is_global = True
        module = HirModule(name="case", declarations=[global_decl])
        lowerer = MirLowerer()
        lowerer._module_global_decls = [global_decl]

        globals_ = lowerer._collect_module_globals(module)

        self.assertEqual(len(globals_), 1)
        self.assertIsNotNone(globals_[0].callable_storage_abi)
        self.assertEqual(
            globals_[0].callable_storage_abi.describe(),
            "variant(tuple(callable(clean)), none)",
        )

    def test_module_global_array_records_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_child, size=1)
        global_decl = HirVarDecl(name="values", type_annotation=array_type)
        global_decl.resolved_type = array_type
        global_decl.is_global = True
        module = HirModule(name="case", declarations=[global_decl])
        lowerer = MirLowerer()
        lowerer._module_global_decls = [global_decl]

        globals_ = lowerer._collect_module_globals(module)

        self.assertEqual(len(globals_), 1)
        self.assertIsNotNone(globals_[0].callable_storage_abi)
        self.assertEqual(
            globals_[0].callable_storage_abi.describe(),
            "array(tuple(callable(clean)))",
        )

    def test_codegen_global_variant_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(variant_type)
        global_var = MirGlobalVar(name="value", symbol="@value", type=variant_type)
        global_var.callable_storage_abi = abi
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("global_variant_recursive_layout")

        codegen._declare_global_var(global_var)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_global_array_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_child, size=1)
        abi = clean_callable_storage_abi_for_type(array_type)
        global_var = MirGlobalVar(name="values", symbol="@values", type=array_type)
        global_var.callable_storage_abi = abi
        seen_array_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_type_for_callable_storage_abi(self, hir_type, callable_storage_abi):
                if isinstance(hir_type, HirArrayType):
                    seen_array_abis.append(
                        callable_storage_abi.describe() if callable_storage_abi is not None else None
                    )
                return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

        codegen = RecordingCodeGen("global_array_recursive_layout")

        codegen._declare_global_var(global_var)

        self.assertIn("array(tuple(callable(clean)))", seen_array_abis)

    def test_codegen_array_cleanup_wrapper_uses_recursive_element_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_type, size=2)
        abi = clean_callable_storage_abi_for_type(array_type)
        seen_cleanup_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _cleanup_fn_for_type(self, member_type, **kwargs):
                storage_abi = kwargs.get("callable_storage_abi")
                if isinstance(member_type, HirTupleType):
                    seen_cleanup_abis.append(storage_abi.describe() if storage_abi is not None else None)
                return super()._cleanup_fn_for_type(member_type, **kwargs)

        codegen = RecordingCodeGen("array_recursive_cleanup_wrapper")
        self._declare_cleanup_externs(codegen)

        dtor = codegen._cleanup_fn_for_type(array_type, callable_storage_abi=abi)

        self.assertIsNotNone(dtor)
        self.assertIn("tuple(callable(clean))", seen_cleanup_abis)
        dtor_ir = str(dtor)
        self.assertEqual(dtor_ir.count('call void @"__cy_tuple_dtor_'), 2)
        self.assertNotIn('_active_unwind"(', dtor_ir)

    def test_codegen_cleanup_wrapper_key_prefers_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_type, size=1)
        tuple_abi = clean_callable_storage_abi_for_type(tuple_type)
        array_abi = clean_callable_storage_abi_for_type(array_type)
        codegen = LLVMCodeGen("cleanup_wrapper_key_prefers_recursive_metadata")
        self._declare_cleanup_externs(codegen)

        array_dtor = codegen._cleanup_fn_for_type(array_type, callable_storage_abi=array_abi)
        array_dtor_again = codegen._cleanup_fn_for_type(
            array_type,
            callable_storage_abi=array_abi,
        )
        tuple_dtor = codegen._cleanup_fn_for_type(tuple_type, callable_storage_abi=tuple_abi)
        tuple_dtor_again = codegen._cleanup_fn_for_type(
            tuple_type,
            callable_storage_abi=tuple_abi,
        )

        self.assertIsNotNone(array_dtor)
        self.assertIsNotNone(tuple_dtor)
        self.assertIs(array_dtor_again, array_dtor)
        self.assertIs(tuple_dtor_again, tuple_dtor)

    def test_codegen_variant_destroy_uses_member_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirArrayType(inner=CALLABLE_INT, size=1)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        member_abis = (clean_callable_storage_abi_for_type(tuple_type), None)
        codegen = LLVMCodeGen("variant_destroy_recursive_cleanup")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_void_type(), [])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%variant", type=variant_type)
        variant_slot = codegen._builder.alloca(codegen._llvm_type(variant_type), name="variant_slot")
        codegen._bind_mir_var(source, variant_slot)

        codegen._emit_variant_destroy(MirInstr(
            opcode=Opcode.VARIANT_DESTROY,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "member_callable_storage_abis": member_abis,
            }),
        ))
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("__cy_callable_clean_dtor_", ir)
        self.assertIn("variant_destroy_member_0", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_destroy_derives_member_metadata_from_variant_storage_abi(self):
        tuple_type = HirTupleType(elements=[HirArrayType(inner=CALLABLE_INT, size=1)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        variant_abi = clean_callable_storage_abi_for_type(variant_type)
        codegen = LLVMCodeGen("variant_destroy_full_recursive_cleanup")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_void_type(), [])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%variant", type=variant_type)
        variant_slot = codegen._builder.alloca(codegen._llvm_type(variant_type), name="variant_slot")
        codegen._bind_mir_var(source, variant_slot)

        codegen._emit_variant_destroy(MirInstr(
            opcode=Opcode.VARIANT_DESTROY,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "callable_storage_abi": variant_abi,
            }),
        ))
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("__cy_callable_clean_dtor_", ir)
        self.assertIn("variant_destroy_member_0", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_copy_uses_member_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirArrayType(inner=CALLABLE_INT, size=1)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        member_abis = (clean_callable_storage_abi_for_type(tuple_type), None)
        codegen = LLVMCodeGen("variant_copy_recursive_cleanup")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._llvm_type(variant_type), [codegen._llvm_type(variant_type)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_variant_copy_value(
            fn.args[0],
            variant_type,
            member_callable_storage_abis=member_abis,
        )
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("variant_copy_member_0", ir)
        self.assertIn("cy_alloc", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_mir_variant_return_copy_carries_recursive_storage_metadata(self):
        classes: dict[str, HirClass] = {}
        list_fn = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        tuple_type = HirTupleType(elements=[list_fn])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        value_ref = HirNameRef(name="value")
        value_ref.resolved_type = variant_type
        func = HirFunction(
            name="handle",
            params=[HirParam(name="value", type_annotation=variant_type)],
            return_type=variant_type,
            body=[HirReturn(value=value_ref)],
        )

        mir = MirLowerer().lower_module(
            HirModule(name="case", declarations=[*classes.values(), func])
        )
        handle = next(item for item in mir.functions if item.name == "handle")
        variant_copy = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.VARIANT_COPY
        )
        payload_abi = variant_copy.rhs.value.get("callable_storage_abi")

        expected = "variant(tuple(fields(__data=ref(callable(clean)))), none)"
        self.assertIsNotNone(payload_abi)
        self.assertEqual(payload_abi.describe(), expected)
        self.assertIsNotNone(variant_copy.dest.callable_storage_abi)
        self.assertEqual(variant_copy.dest.callable_storage_abi.describe(), expected)

    def test_codegen_nested_variant_destroy_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirArrayType(inner=CALLABLE_INT, size=1)])
        inner_variant = HirVariantType(members=[tuple_type, INT64])
        outer_variant = HirVariantType(members=[inner_variant, INT64])
        member_abis = (clean_callable_storage_abi_for_type(inner_variant), None)
        codegen = LLVMCodeGen("nested_variant_destroy_recursive_cleanup")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_void_type(), [])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%variant", type=outer_variant)
        variant_slot = codegen._builder.alloca(codegen._llvm_type(outer_variant), name="variant_slot")
        codegen._bind_mir_var(source, variant_slot)

        codegen._emit_variant_destroy(MirInstr(
            opcode=Opcode.VARIANT_DESTROY,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "variant_type": outer_variant,
                "member_callable_storage_abis": member_abis,
            }),
        ))
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("__cy_callable_clean_dtor_", ir)
        self.assertGreaterEqual(ir.count("variant_destroy_member_0"), 2)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_runtime_lifecycle_wrappers_use_recursive_storage_layout(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        member_abis = (clean_callable_storage_abi_for_type(tuple_type), None)
        codegen = LLVMCodeGen("variant_runtime_lifecycle_recursive_layout")
        self._declare_cleanup_externs(codegen)

        dtor_fn = codegen._dtor_wrapper_for_variant(
            variant_type,
            member_callable_storage_abis=member_abis,
        )
        ir = str(codegen._llvm_module)

        self.assertIsNotNone(dtor_fn)
        self.assertIn("__cy_dtor_variant_clean_", ir)
        self.assertIn('bitcast i8* %"raw" to {i64, [16 x i8]}*', ir)
        self.assertIn("{{{i64 (i8*, i64)*, i8*}}}*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_runtime_lifecycle_wrapper_key_includes_member_abi(self):
        tuple_a = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_b = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_a, tuple_b])
        tuple_a_abi = clean_callable_storage_abi_for_type(tuple_a)
        tuple_b_abi = clean_callable_storage_abi_for_type(tuple_b)
        codegen = LLVMCodeGen("variant_runtime_lifecycle_wrapper_key")
        self._declare_cleanup_externs(codegen)

        first_dtor = codegen._dtor_wrapper_for_variant(
            variant_type,
            member_callable_storage_abis=(tuple_a_abi, None),
        )
        second_dtor = codegen._dtor_wrapper_for_variant(
            variant_type,
            member_callable_storage_abis=(None, tuple_b_abi),
        )
        same_first_dtor = codegen._dtor_wrapper_for_variant(
            variant_type,
            member_callable_storage_abis=(tuple_a_abi, None),
        )

        self.assertIsNotNone(first_dtor)
        self.assertIsNotNone(second_dtor)
        self.assertIs(first_dtor, same_first_dtor)
        self.assertIsNot(first_dtor, second_dtor)
        self.assertRegex(first_dtor.name, r"^__cy_dtor_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")
        self.assertRegex(second_dtor.name, r"^__cy_dtor_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")

    def test_codegen_closure_capture_copy_release_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        source = MirVar(name="%values", type=tuple_type)
        source.callable_storage_abi = abi
        captured = HirVarDecl(name="values", type_annotation=tuple_type, initializer=None)
        captured.resolved_type = tuple_type
        func = HirFunction(name="capture_case", params=[], return_type=INT64, body=[])
        func.captured_vars = [captured]
        func.captured_by_ref = []
        codegen = LLVMCodeGen("closure_recursive_capture")
        self._declare_cleanup_externs(codegen)

        metadata = codegen._closure_capture_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func, metadata)
        copy_fn = codegen._closure_capture_copy_fn(func, capture_types, metadata)
        release_fn = codegen._closure_capture_release_fn(func, capture_types, metadata)
        ir = str(codegen._llvm_module)

        self.assertIsNotNone(copy_fn)
        self.assertIsNotNone(release_fn)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_closure_variant_capture_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        abi = clean_callable_storage_abi_for_type(variant_type)
        source = MirVar(name="%value", type=variant_type)
        source.callable_storage_abi = abi
        captured = HirVarDecl(name="value", type_annotation=variant_type, initializer=None)
        captured.resolved_type = variant_type
        func = HirFunction(name="capture_variant_case", params=[], return_type=INT64, body=[])
        func.captured_vars = [captured]
        func.captured_by_ref = []
        codegen = LLVMCodeGen("closure_variant_recursive_capture")
        self._declare_cleanup_externs(codegen)

        metadata = codegen._closure_capture_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func, metadata)
        self.assertEqual(
            str(capture_types[0]),
            str(codegen._llvm_variant_type(variant_type, callable_storage_abi=abi)),
        )

        codegen._closure_capture_copy_fn(func, capture_types, metadata)
        codegen._closure_capture_release_fn(func, capture_types, metadata)
        ir = str(codegen._llvm_module)

        self.assertIn("variant_copy_member_0", ir)
        self.assertIn("variant_destroy_member_0", ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_closure_lifecycle_helper_key_includes_capture_layout(self):
        classes: dict[str, HirClass] = {}
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        list_type = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        variant_type = HirVariantType(members=[tuple_type, list_type])
        clean_abi = clean_callable_storage_abi_for_type(variant_type, classes=classes)
        codegen = LLVMCodeGen("closure_lifecycle_layout_key")
        codegen._hir_class_map = dict(classes)
        for cls in classes.values():
            codegen._declare_class_type(cls)
        self._declare_cleanup_externs(codegen)

        def lifecycle_helpers(storage_abi):
            source = MirVar(name="%value", type=variant_type)
            if storage_abi is not None:
                source.callable_storage_abi = storage_abi
            captured = HirVarDecl(name="value", type_annotation=variant_type, initializer=None)
            captured.resolved_type = variant_type
            func = HirFunction(name="capture_same_name", params=[], return_type=INT64, body=[])
            func.captured_vars = [captured]
            func.captured_by_ref = []
            metadata = codegen._closure_capture_metadata(func, [source])
            capture_types = codegen._closure_capture_types(func, metadata)
            return (
                codegen._closure_capture_copy_fn(func, capture_types, metadata),
                codegen._closure_capture_release_fn(func, capture_types, metadata),
            )

        clean_copy, clean_release = lifecycle_helpers(clean_abi)
        legacy_copy, legacy_release = lifecycle_helpers(None)
        clean_copy_again, clean_release_again = lifecycle_helpers(clean_abi)

        self.assertIs(clean_copy, clean_copy_again)
        self.assertIs(clean_release, clean_release_again)
        self.assertIsNot(clean_copy, legacy_copy)
        self.assertIsNot(clean_release, legacy_release)
        self.assertTrue(clean_copy.name.startswith("__cy_closure_copy_capture_same_name_"))
        self.assertTrue(clean_release.name.startswith("__cy_closure_release_capture_same_name_"))
        self.assertRegex(clean_copy.name, r"^__cy_closure_copy_capture_same_name_[0-9a-f]{16}$")
        self.assertRegex(clean_release.name, r"^__cy_closure_release_capture_same_name_[0-9a-f]{16}$")

    def test_codegen_callable_clean_thunk_key_includes_capture_layout(self):
        classes: dict[str, HirClass] = {}
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        list_type = self._std_list_type(classes, "list__fn", CALLABLE_INT)
        variant_type = HirVariantType(members=[tuple_type, list_type])
        variant_abi = clean_callable_storage_abi_for_type(variant_type, classes=classes)
        codegen = LLVMCodeGen("callable_clean_thunk_capture_layout_key")
        codegen._hir_class_map = dict(classes)
        for cls in classes.values():
            codegen._declare_class_type(cls)
        fn_type = ll.create_function_type(codegen._int64, [ll.create_pointer_type(codegen._int8)])
        real_fn = ll.create_function(codegen._llvm_module, fn_type, name="capture_same_name_target")
        codegen._func_cache["capture_same_name_target"] = real_fn
        callable_type = HirFuncType(params=[], return_type=INT64)

        def clean_thunk(storage_abi):
            ref_type = HirRefType(inner=variant_type)
            source = MirVar(name="%value_addr", type=ref_type)
            if storage_abi is not None:
                source.ref_inner_callable_storage_abi = storage_abi
            captured = HirVarDecl(name="value", type_annotation=variant_type, initializer=None)
            captured.resolved_type = variant_type
            func = HirFunction(name="capture_same_name_target", params=[], return_type=INT64, body=[])
            func.captured_vars = [captured]
            func.captured_by_ref = [captured]
            metadata = codegen._closure_capture_metadata(func, [source])
            return codegen._callable_clean_thunk(
                "capture_same_name_target",
                func,
                callable_type,
                metadata,
            )

        recursive_thunk = clean_thunk(variant_abi)
        legacy_layout_thunk = clean_thunk(None)
        recursive_thunk_again = clean_thunk(variant_abi)

        self.assertIs(recursive_thunk, recursive_thunk_again)
        self.assertIsNot(recursive_thunk, legacy_layout_thunk)
        self.assertTrue(recursive_thunk.name.startswith("__cy_callable_clean_thunk_capture_same_name_target_"))
        self.assertRegex(
            recursive_thunk.name,
            r"^__cy_callable_clean_thunk_capture_same_name_target_[0-9a-f]{16}_[0-9a-f]{16}$",
        )

    def test_codegen_closure_by_ref_variant_capture_uses_recursive_pointee_layout(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        ref_type = HirRefType(inner=variant_type)
        variant_abi = clean_callable_storage_abi_for_type(variant_type)
        ref_abi = clean_callable_storage_abi_for_type(ref_type)
        source = MirVar(name="%value_addr", type=ref_type)
        source.ref_inner_callable_storage_abi = variant_abi
        captured = HirVarDecl(name="value", type_annotation=variant_type, initializer=None)
        captured.resolved_type = variant_type
        func = HirFunction(name="capture_by_ref_variant_case", params=[], return_type=INT64, body=[])
        func.captured_vars = [captured]
        func.captured_by_ref = [captured]
        codegen = LLVMCodeGen("closure_by_ref_variant_recursive_capture")

        metadata = codegen._closure_capture_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func, metadata)

        self.assertEqual(
            metadata.callable_storage_abis[0].describe(),
            ref_abi.describe(),
        )
        self.assertEqual(
            str(capture_types[0]),
            str(codegen._llvm_type_for_callable_storage_abi(ref_type, ref_abi)),
        )
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", str(capture_types[0]))

    def test_recursive_model_represents_union_callable_storage_as_variant(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[tuple_type, INT64])
        abi = clean_callable_storage_abi_for_type(union_type)

        self.assertIsNotNone(abi)
        self.assertEqual(abi.describe(), "variant(tuple(callable(clean)), none)")

    def test_union_callable_storage_supports_zero_cost_fast_path_like_variant(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[tuple_type, INT64])
        lowerer = MirLowerer()

        self.assertTrue(lowerer._type_supports_zero_cost_fast_path(union_type))
        self.assertTrue(lowerer._runtime_container_element_supports_zero_cost_fast_path(union_type))

    def test_union_constructor_matches_recursive_callable_storage(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[tuple_type, INT64])
        abi = clean_callable_storage_abi_for_type(union_type)
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        tuple_value = HirTupleLiteral(elements=[f_ref])
        tuple_value.resolved_type = tuple_type
        expr = HirVariantConsExpr(
            variant_type=union_type,
            value=tuple_value,
            selected_index=0,
        )
        expr.resolved_type = union_type

        self.assertTrue(
            MirLowerer()._expr_matches_clean_callable_storage(
                expr,
                union_type,
                abi,
                {"f"},
            )
        )

    def test_codegen_union_detects_runtime_callable_storage_like_variant(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[tuple_type, INT64])

        self.assertTrue(
            LLVMCodeGen("union_runtime_callable_storage_detection")._variant_contains_runtime_callable_storage(
                union_type
            )
        )

    def test_codegen_union_runtime_lifecycle_wrappers_use_recursive_storage_layout(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        union_type = HirUnionType(members=[tuple_type, INT64])
        member_abis = (clean_callable_storage_abi_for_type(tuple_type), None)
        codegen = LLVMCodeGen("union_runtime_lifecycle_recursive_layout")
        self._declare_cleanup_externs(codegen)

        dtor_fn = codegen._dtor_wrapper_for_variant(
            union_type,
            member_callable_storage_abis=member_abis,
        )
        ir = str(codegen._llvm_module)

        self.assertIsNotNone(dtor_fn)
        self.assertIn("__cy_dtor_variant_clean_", ir)
        self.assertIn('bitcast i8* %"raw" to {i64, [16 x i8]}*', ir)
        self.assertIn("{{{i64 (i8*, i64)*, i8*}}}*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_bind_storage_value_preserves_union_recursive_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[tuple_type, INT64])
        abi = clean_callable_storage_abi_for_type(union_type)
        target = MirVar(name="%value", type=union_type)

        bind_storage_value_metadata_from_meta(
            target,
            union_type,
            {"callable_storage_abi": abi},
        )

        self.assertIs(target.callable_storage_abi, abi)

    def test_codegen_bind_storage_value_preserves_array_recursive_metadata(self):
        array_type = HirArrayType(inner=CALLABLE_INT, size=2)
        abi = clean_callable_storage_abi_for_type(array_type)
        target = MirVar(name="%value", type=array_type)

        bind_storage_value_metadata_from_meta(
            target,
            array_type,
            {"callable_storage_abi": abi},
        )

        self.assertIs(target.callable_storage_abi, abi)

    def test_codegen_tuple_copy_union_child_uses_recursive_storage_metadata(self):
        union_member = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        union_type = HirUnionType(members=[union_member, INT64])
        tuple_type = HirTupleType(elements=[union_type])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_union_child")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, [llvm_tuple_type]), "copy_probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        codegen._emit_tuple_copy_value(fn.args[0], tuple_type, callable_storage_abi=abi)
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("variant_copy_member_0", ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_mir_cleanup_registers_union_with_owned_callable_storage(self):
        union_member = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[union_member, INT64])
        lowerer = MirLowerer()
        lowerer._cleanup_vars = []
        function = MirFunction(name="variant_cleanup")
        function.entry_block = function.new_block("entry")
        lowerer._current_func = function
        lowerer._current_block = function.entry_block

        lowerer._register_owned_variant("value", union_type)

        self.assertEqual(len(lowerer._cleanup_vars), 1)
        kind, name, cleanup_type = lowerer._cleanup_vars[0]
        self.assertEqual(kind, "variant")
        self.assertEqual(name, "value")
        self.assertIsInstance(cleanup_type, HirVariantType)
        self.assertEqual(len(cleanup_type.members), 2)

    def test_mir_union_parameter_materialization_marks_owned_variant(self):
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        union_member = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[union_member, INT64])
        func = HirFunction(
            name="handle_union",
            params=[HirParam(name="value", type_annotation=union_type)],
            return_type=INT64,
            body=[HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle_union")
        param = next(item for item in handle.params if item.name == "%value")
        slot = next(item for item in handle.locals if item.name == "%value_addr")

        self.assertTrue(getattr(param, "_variant_owned", False))
        self.assertIsNotNone(param.callable_storage_abi)
        self.assertEqual(param.callable_storage_abi.describe(), "variant(tuple(callable(clean)), none)")
        self.assertIs(slot.callable_storage_abi, param.callable_storage_abi)

    def test_mir_owned_subscript_source_materializes_union_variant_cleanup(self):
        union_member = HirTupleType(elements=[CALLABLE_INT])
        union_type = HirUnionType(members=[union_member, INT64])
        lowerer = MirLowerer()
        block = MirBasicBlock("entry")
        func = MirFunction(name="probe")
        func.entry_block = block
        func.blocks[block.label] = block
        lowerer._current_func = func
        lowerer._current_block = block
        lowerer._cleanup_vars = []
        value = MirVar(name="%value", type=union_type)
        value._variant_owned = True

        result = lowerer._materialize_owned_subscript_source(value, union_type)

        self.assertIs(result, value)
        self.assertEqual(len(lowerer._cleanup_vars), 1)
        kind, name, cleanup_type = lowerer._cleanup_vars[0]
        self.assertEqual(kind, "variant")
        self.assertTrue(name.startswith("%variant_temp_cleanup_addr"))
        self.assertIsInstance(cleanup_type, HirVariantType)
        self.assertEqual(block.instructions[0].opcode, Opcode.ALLOCA)
        self.assertEqual(block.instructions[-1].opcode, Opcode.STORE)

    def test_codegen_tuple_copy_prefers_recursive_child_metadata_over_projected_fields(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[HirArrayType(inner=tuple_child, size=1)])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_recursive_child_wins")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, [llvm_tuple_type]), "copy_probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        seen_kwargs = []
        original = codegen._emit_tuple_element_copy

        def capture_tuple_element_copy(*args, **kwargs):
            seen_kwargs.append(kwargs)
            return original(*args, **kwargs)

        codegen._emit_tuple_element_copy = capture_tuple_element_copy

        codegen._emit_tuple_copy_value(
            fn.args[0],
            tuple_type,
            callable_storage_abi=abi,
        )
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertTrue(seen_kwargs)
        self.assertIs(seen_kwargs[0]["callable_storage_abi"], abi.children[0])
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_tuple_copy_result_preserves_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_result_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%source", type=tuple_type)
        dest = MirVar(name="%dest", type=tuple_type)
        codegen._bind_mir_var(source, ll.create_constant(llvm_tuple_type, None))

        codegen._emit_tuple_copy(MirInstr(
            opcode=Opcode.TUPLE_COPY,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="const", value={
                "type": tuple_type,
                "callable_storage_abi": abi,
            }),
            dest=dest,
        ))
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIs(dest.callable_storage_abi, abi)
        self.assertEqual(dest.callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_tuple_copy_array_child_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_child, size=1)
        tuple_type = HirTupleType(elements=[array_type])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        seen: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _retain_array_for_value_boundary(self, value, array_type, source_var=None, **kwargs):
                storage_abi = kwargs.get("callable_storage_abi")
                seen.append(storage_abi.describe() if storage_abi is not None else None)
                return value

        codegen = RecordingCodeGen("tuple_copy_array_child")
        llvm_tuple_type = codegen._llvm_type_for_callable_storage_abi(tuple_type, abi)
        fn_type = ll.create_function_type(llvm_tuple_type, [llvm_tuple_type])
        fn = ll.create_function(codegen._llvm_module, fn_type, "copy")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_tuple_copy_value(fn.args[0], tuple_type, callable_storage_abi=abi)
        codegen._builder.ret(copied)

        self.assertIn("array(tuple(callable(clean)))", seen)

    def test_codegen_store_uses_target_recursive_storage_metadata_for_owned_values(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        array_type = HirArrayType(inner=tuple_child, size=1)
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        array_abi = clean_callable_storage_abi_for_type(array_type)
        tuple_abi = clean_callable_storage_abi_for_type(tuple_type)
        variant_abi = clean_callable_storage_abi_for_type(variant_type)
        seen: list[tuple[str, str | None]] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _retain_array_for_value_boundary(self, value, array_type, source_var=None, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("array", abi.describe() if abi is not None else None))
                return value

            def _emit_tuple_copy_value(self, tuple_value, tuple_type, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("tuple", abi.describe() if abi is not None else None))
                return tuple_value

            def _emit_variant_copy_value(self, variant_value, variant_type, **kwargs):
                seen.append(("variant", str(self._describe_member_abis(kwargs.get("member_callable_storage_abis")))))
                return variant_value

            @staticmethod
            def _describe_member_abis(member_abis):
                if member_abis is None:
                    return None
                return tuple(abi.describe() if abi is not None else None for abi in member_abis)

        codegen = RecordingCodeGen("store_target_metadata_owned_values")
        self._declare_cleanup_externs(codegen)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        for label, value_type, target_abi, llvm_value in (
            (
                "array",
                array_type,
                array_abi,
                ll.create_constant(codegen._llvm_type_for_callable_storage_abi(array_type, array_abi), None),
            ),
            (
                "tuple",
                tuple_type,
                tuple_abi,
                ll.create_constant(codegen._llvm_type_for_callable_storage_abi(tuple_type, tuple_abi), None),
            ),
            (
                "variant",
                variant_type,
                variant_abi,
                ll.create_constant(codegen._llvm_variant_type(variant_type, callable_storage_abi=variant_abi), None),
            ),
        ):
            source = MirVar(name=f"%{label}_source", type=value_type)
            target = MirVar(name=f"%{label}_target", type=value_type)
            target.callable_storage_abi = target_abi
            codegen._bind_mir_var(source, llvm_value)
            target_type = codegen._llvm_type_for_mir_var(target)
            codegen._bind_mir_var(target, codegen._builder.alloca(target_type, name=f"{label}_target"))
            codegen._emit_store(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=source),
                rhs=MirOperand(kind="var", value=target),
            ))
        codegen._builder.ret_void()

        self.assertIn(("array", "array(tuple(tuple(callable(clean))))"), seen)
        self.assertIn(("tuple", "tuple(callable(clean))"), seen)
        self.assertIn(("variant", "('tuple(callable(clean))', None)"), seen)

    def test_codegen_array_initializer_uses_target_recursive_element_metadata_for_owned_values(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        nested_array_type = HirArrayType(inner=tuple_child, size=1)
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        seen: list[tuple[str, str | None]] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _retain_array_for_value_boundary(self, value, array_type, source_var=None, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("array", abi.describe() if abi is not None else None))
                return value

            def _emit_tuple_copy_value(self, tuple_value, tuple_type, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("tuple", abi.describe() if abi is not None else None))
                return tuple_value

            def _emit_variant_copy_value(self, variant_value, variant_type, **kwargs):
                seen.append(("variant", str(self._describe_member_abis(kwargs.get("member_callable_storage_abis")))))
                return variant_value

            @staticmethod
            def _describe_member_abis(member_abis):
                if member_abis is None:
                    return None
                return tuple(abi.describe() if abi is not None else None for abi in member_abis)

        codegen = RecordingCodeGen("array_initializer_target_metadata_owned_values")
        self._declare_cleanup_externs(codegen)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        for label, value_type, llvm_value in (
            (
                "array",
                nested_array_type,
                ll.create_constant(
                    codegen._llvm_type_for_callable_storage_abi(
                        nested_array_type,
                        clean_callable_storage_abi_for_type(nested_array_type),
                    ),
                    None,
                ),
            ),
            (
                "tuple",
                tuple_type,
                ll.create_constant(
                    codegen._llvm_type_for_callable_storage_abi(
                        tuple_type,
                        clean_callable_storage_abi_for_type(tuple_type),
                    ),
                    None,
                ),
            ),
            (
                "variant",
                variant_type,
                ll.create_constant(
                    codegen._llvm_variant_type(
                        variant_type,
                        callable_storage_abi=clean_callable_storage_abi_for_type(variant_type),
                    ),
                    None,
                ),
            ),
        ):
            source = MirVar(name=f"%{label}_source", type=value_type)
            codegen._bind_mir_var(source, llvm_value)
            array_type = HirArrayType(inner=value_type, size=1)
            array_abi = clean_callable_storage_abi_for_type(array_type)
            dest = MirVar(name=f"%{label}_array", type=array_type)
            codegen._emit_new_array(MirInstr(
                opcode=Opcode.NEW_ARRAY,
                dest=dest,
                rhs=MirOperand(kind="const", value={
                    "array_type": array_type,
                    "callable_storage_abi": array_abi,
                    "values": [source],
                    "skip_elem_ctor": True,
                }),
            ))
        codegen._builder.ret_void()

        self.assertIn(("array", "array(tuple(tuple(callable(clean))))"), seen)
        self.assertIn(("tuple", "tuple(callable(clean))"), seen)
        self.assertIn(("variant", "('tuple(callable(clean))', None)"), seen)

    def test_codegen_std_list_nested_callable_tuple_emits_clean_ir_and_type_desc(self):
        ir = _compile_std_source_ir(
            """
            def inc(x: int64) -> int64:
                return x + 1

            def run() -> int64:
                f: callable[[int64], int64] = inc
                items: list[tuple[tuple[callable[[int64], int64]]]] = [((f,),)]
                copied: list[tuple[tuple[callable[[int64], int64]]]] = items
                pair: tuple[tuple[callable[[int64], int64]]] = copied[0]
                return pair[0][0](41)
            """
        )

        self.assertIn("std_raw_list", ir)
        self.assertNotIn("cy_list_create", ir)
        self.assertNotIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_std_dict_and_set_variant_callable_emits_clean_ir(self):
        ir = _compile_std_source_ir(
            """
            def inc(x: int64) -> int64:
                return x + 1

            def run() -> int64:
                f: callable[[int64], int64] = inc
                mapping: dict[int64, variant[tuple[callable[[int64], int64]], int64]] = {1: (f,)}
                keys: set[int64] = {1, 2}
                total: int64 = 0
                for key in keys:
                    if key in mapping:
                        total = total + 1
                return total
            """
        )

        self.assertIn("std_raw_dict", ir)
        self.assertIn("std_raw_set", ir)
        self.assertNotIn("cy_dict_create", ir)
        self.assertNotIn("cy_set_create", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_std_closure_capturing_containers_emits_clean_ir(self):
        ir = _compile_std_source_ir(
            """
            def inc(x: int64) -> int64:
                return x + 1

            def make_runner() -> callable[[int64], int64]:
                f0: callable[[int64], int64] = inc
                items: list[tuple[callable[[int64], int64]]] = [(f0,)]
                mapping: dict[int64, callable[[int64], int64]] = {1: f0}
                def apply(v: int64) -> int64:
                    f: callable[[int64], int64] = items[0][0]
                    g: callable[[int64], int64] = mapping[1]
                    return f(g(v))
                return apply
            """
        )

        self.assertIn("std_raw_list", ir)
        self.assertIn("std_raw_dict", ir)
        self.assertNotIn("cy_list_create", ir)
        self.assertNotIn("cy_list_free", ir)
        self.assertNotIn("cy_dict_create", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_vref_wrapper_tuple_param_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        method = HirFunction(
            name="run",
            params=[HirParam(name="self", type_annotation=INT64), HirParam(name="values", type_annotation=tuple_type)],
            return_type=INT64,
            body=[],
        )
        codegen = LLVMCodeGen("vref_tuple_param_recursive")

        legacy_layout = str(codegen._llvm_tuple_type_for_abi(tuple_type))
        clean_layout = str(codegen._vref_wrapper_param_type(method, tuple_type, clean=True, param_index=1))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_vref_method_matching_uses_resolved_param_type(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        interface_param = HirParam(name="values")
        interface_param.resolved_type = tuple_type
        runtime_param = HirParam(name="values")
        runtime_param.resolved_type = tuple_type
        interface_method = HirFunction(
            name="run",
            params=[HirParam(name="self", type_annotation=INT64), interface_param],
            return_type=INT64,
            body=[],
        )
        runtime_method = HirFunction(
            name="run",
            params=[HirParam(name="self", type_annotation=INT64), runtime_param],
            return_type=INT64,
            body=[],
        )
        codegen = LLVMCodeGen("vref_resolved_param_matching")

        self.assertEqual(
            codegen._vref_interface_slot_key(interface_method),
            (
                "run",
                "ref",
                (semantic_type_spelling(tuple_type),),
                semantic_type_spelling(INT64),
            ),
        )
        self.assertTrue(codegen._method_accepts_interface_call(runtime_method, interface_method))
        self.assertTrue(codegen._vref_runtime_method_can_replace_slot_instance(runtime_method, interface_method))

    def test_codegen_vref_overloaded_symbol_key_uses_slot_identity(self):
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        first_method = HirFunction(
            name="value",
            params=[HirParam(name="self", type_annotation=INT64), HirParam(name="x", type_annotation=INT64)],
            return_type=INT64,
            body=[],
        )
        first_method.is_interface_abi = True
        second_method = HirFunction(
            name="value__ov1",
            params=[HirParam(name="self", type_annotation=INT64), HirParam(name="x", type_annotation=bool_type)],
            return_type=INT64,
            body=[],
        )
        second_method.source_name = "value"
        second_method.is_interface_abi = True
        single_method = HirFunction(
            name="count",
            params=[HirParam(name="self", type_annotation=INT64)],
            return_type=INT64,
            body=[],
        )
        single_method.is_interface_abi = True
        cls = HirClass(name="Runner", members=[first_method, second_method, single_method])
        codegen = LLVMCodeGen("vref_overloaded_symbol_key")
        codegen._hir_class_map = {"Runner": cls}

        first_key = codegen._vref_symbol_slot_key(first_method)
        second_key = codegen._vref_symbol_slot_key(second_method)

        self.assertIsNotNone(first_key)
        self.assertIsNotNone(second_key)
        self.assertNotEqual(first_key, second_key)
        self.assertIsNone(codegen._vref_symbol_slot_key(single_method))

    def test_codegen_vref_wrapper_signature_uses_resolved_param_type(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        values_param = HirParam(name="values")
        values_param.resolved_type = tuple_type
        method = HirFunction(
            name="run",
            params=[HirParam(name="self", type_annotation=INT64), values_param],
            return_type=INT64,
            body=[],
        )
        codegen = LLVMCodeGen("vref_resolved_param_signature")
        codegen._callable_abi_metadata = MirCallableAbiMetadata(
            vref_clean_callable_param_indices={id(method): frozenset({1})}
        )

        wrapper_type = codegen._vref_clean_wrapper_function_type(method)

        self.assertIn("i64 (i8*, i64)*", str(wrapper_type))
        self.assertNotIn("{i8*, i64}", str(wrapper_type))

    def test_dynamic_dispatch_array_param_marks_clean_callable_storage(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_child, size=1)
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        interface_method = HirFunction(
            name="run",
            params=[HirParam(name="self", type_annotation=INT64), HirParam(name="values", type_annotation=array_type)],
            return_type=INT64,
            body=[],
        )
        actual_method = HirFunction(
            name="run",
            params=[HirParam(name="self", type_annotation=INT64), HirParam(name="values", type_annotation=array_type)],
            return_type=INT64,
            body=[HirReturn(value=literal)],
        )
        lowerer = MirLowerer()

        lowerer._update_vref_callable_param_abi_metadata(interface_method, [actual_method])
        type_object_indices = lowerer._type_object_static_clean_callable_param_indices(
            HirFunction(
                name="dispatch",
                params=[HirParam(name="values", type_annotation=array_type)],
                return_type=INT64,
                body=[],
            ),
            [
                (
                    HirUnresolvedType(name="Actual"),
                    HirFunction(
                        name="dispatch",
                        params=[HirParam(name="values", type_annotation=array_type)],
                        return_type=INT64,
                        body=[HirReturn(value=literal)],
                    ),
                )
            ],
        )

        self.assertTrue(
            lowerer._vref_method_param_uses_clean_callable_abi(
                interface_method,
                1,
            )
        )
        self.assertEqual(type_object_indices, {0})

    def test_codegen_vref_wrapper_variant_return_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        method = HirFunction(
            name="run",
            params=[HirParam(name="self", type_annotation=INT64)],
            return_type=variant_type,
            body=[],
        )
        codegen = RecordingCodeGen("vref_variant_return_recursive")

        codegen._vref_clean_wrapper_function_type(method)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_type_object_static_tuple_param_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        codegen = LLVMCodeGen("type_object_tuple_param_recursive")

        legacy_layout = str(codegen._llvm_tuple_type_for_abi(tuple_type))
        clean_layout = str(codegen._llvm_type_object_static_param_type(tuple_type, "clean"))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_type_object_static_param_consumes_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("type_object_param_storage_recursive")

        clean_layout = str(codegen._llvm_type_object_static_param_type(tuple_type, None, abi))

        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_mir_type_object_arg_storage_metadata_records_recursive_abi(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        lowerer = MirLowerer()

        metadata = lowerer._type_object_clean_callable_storage_abis_for_args(
            (tuple_type, INT64),
            {0},
        )

        self.assertIsNotNone(metadata[0])
        self.assertEqual(metadata[0].describe(), "tuple(tuple(callable(clean)))")
        self.assertIsNone(metadata[1])

    def test_mir_type_object_constructor_arg_key_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        entry = MirTypeObjectConstructorEntry(
            actual_type_id=1,
            result_index=0,
            arg_types=(tuple_type, INT64),
            arg_callable_abis=("clean", None),
            arg_callable_storage_abis=(abi, None),
        )
        lowerer = MirLowerer()

        key_items = lowerer._type_object_constructor_arg_key_items(entry)
        storage_key = type_object_constructor_argument_key(key_items)
        legacy_key = type_object_constructor_argument_key(tuple(zip(entry.arg_types, entry.arg_callable_abis)))

        self.assertEqual(key_items[0][1], "tuple(tuple(callable(clean)))")
        self.assertNotEqual(storage_key, legacy_key)

    def test_codegen_type_object_static_variant_return_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(variant_type)
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("type_object_variant_return_recursive")

        codegen._llvm_type_object_static_return_type(variant_type, abi)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_codegen_type_object_constructor_variant_result_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        seen_variant_abis: list[str | None] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _llvm_variant_type(self, hir_type, **kwargs):
                variant_abi = kwargs.get("callable_storage_abi")
                seen_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
                return super()._llvm_variant_type(hir_type, **kwargs)

        codegen = RecordingCodeGen("type_object_constructor_variant_result_recursive")

        codegen._llvm_type_object_constructor_result_type(variant_type)

        self.assertIn("variant(tuple(callable(clean)), none)", seen_variant_abis)

    def test_recursive_model_represents_user_generic_class_and_self_referential_cycle_guard(self):
        box_cls = HirClass(name="UserBox__fn")
        box_cls.direct_field_types = {"value": CALLABLE_INT, "tag": INT64}
        box_cls.field_types = dict(box_cls.direct_field_types)

        node_type = HirUnresolvedType(name="SelfRefNode")
        node_cls = HirClass(name="SelfRefNode")
        node_cls.direct_field_types = {
            "next": HirPtrType(inner=node_type),
            "callback": CALLABLE_INT,
        }
        node_cls.field_types = dict(node_cls.direct_field_types)

        plain_node_type = HirUnresolvedType(name="PlainCycleNode")
        plain_node_cls = HirClass(name="PlainCycleNode")
        plain_node_cls.direct_field_types = {
            "next": HirPtrType(inner=plain_node_type),
            "value": INT64,
        }
        plain_node_cls.field_types = dict(plain_node_cls.direct_field_types)

        classes = {
            box_cls.name: box_cls,
            node_cls.name: node_cls,
            plain_node_cls.name: plain_node_cls,
        }

        box_abi = clean_callable_storage_abi_for_type(
            HirUnresolvedType(name="UserBox__fn"), classes=classes
        )
        node_abi = clean_callable_storage_abi_for_type(node_type, classes=classes)
        plain_node_abi = clean_callable_storage_abi_for_type(
            plain_node_type, classes=classes
        )

        self.assertIsNotNone(box_abi)
        self.assertEqual(box_abi.describe(), "fields(value=callable(clean))")
        self.assertIsNotNone(node_abi)
        self.assertEqual(node_abi.describe(), "fields(callback=callable(clean))")
        self.assertIsNone(plain_node_abi)

    def test_e2e_jit_user_generic_class_holding_capturing_closure(self):
        source = """
            class Box[T]:
                value: T

                def __init__(self, value: T) -> None:
                    self.value = value

                def get(self) -> T:
                    return self.value

            def make_box(bias: int64) -> Box[callable[[int64], int64]]:
                def add(x: int64) -> int64:
                    return x + bias
                return Box[callable[[int64], int64]](add)

            def main() -> int64:
                box: Box[callable[[int64], int64]] = make_box(17)
                fn: callable[[int64], int64] = box.get()
                return fn(25)
        """
        ir = _compile_std_source_ir(source)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)
        self.assertEqual(
            run_linked_main_value(ir, module_name="user_generic_box_callable"),
            42,
        )

    def test_e2e_jit_self_referential_node_holding_callable(self):
        source = """
            class Node:
                next: ptr[Node]
                cb: callable[[int64], int64]

                def __init__(self, next: ptr[Node], cb: callable[[int64], int64]) -> None:
                    self.next = next
                    self.cb = cb

            def make_adder(delta: int64) -> callable[[int64], int64]:
                def add(x: int64) -> int64:
                    return x + delta
                return add

            def main() -> int64:
                tail: Node = Node(ptr[Node].null(), make_adder(10))
                head: Node = Node(ptr[Node].null(), make_adder(32))
                return head.cb(0) + tail.cb(0)
        """
        ir = _compile_std_source_ir(source)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)
        self.assertEqual(
            run_linked_main_value(ir, module_name="self_ref_node_callable"),
            42,
        )


class CallableStorageAbiResolverTests(unittest.TestCase):
    """The resolver answers what the plain walk answers and walks a type once per table."""

    def test_the_resolver_agrees_with_the_plain_walk(self) -> None:
        classes, levels = _nested_instance_model(depth=4)
        outer = levels[0]
        wrapped = (
            HirRefType(outer),
            HirArrayType(outer, 2),
            HirTupleType([outer, CALLABLE_INT]),
            HirFuncType(params=[outer], return_type=CALLABLE_INT),
            HirUnresolvedType(name="Node"),
            HirUnresolvedType(name="PlainCycleNode"),
            INT64,
            CALLABLE_INT,
        )
        resolver = CallableStorageAbiResolver(classes=classes)

        for typ in (*levels, *wrapped):
            self.assertEqual(
                _describe(resolver.for_type(typ)),
                _describe(clean_callable_storage_abi_for_type(typ, classes=classes)),
            )
        outer_abi = resolver.for_type(outer)
        assert outer_abi is not None
        self.assertIn("callable(clean)", outer_abi.describe())

    def test_a_type_is_walked_once_per_cycle_guard_path(self) -> None:
        classes, levels = _nested_instance_model(depth=5)
        original = cast(
            "Callable[..., CallableStorageAbi | None]",
            getattr(callable_storage_abi, _STORAGE_WALK),
        )

        with mock.patch.object(
            callable_storage_abi, _STORAGE_WALK, autospec=True, side_effect=original
        ) as walk:
            _ = CallableStorageAbiResolver(classes=classes).for_type(levels[0])
            resolver_walks = walk.call_count
            walk.reset_mock()
            _ = clean_callable_storage_abi_for_type(levels[0], classes=classes)
            plain_walks = walk.call_count

        # Every level stores the next one in two fields and an int. Both fields lead to
        # the same type under the same cycle-guard path, so it is walked once: two walks
        # a level and one for the callable at the end. The public function starts every
        # call with an empty memo, so it walks the same amount again for the same type.
        self.assertEqual(resolver_walks, 2 * 5 + 1)
        self.assertEqual(plain_walks, resolver_walks)

    def test_asking_again_for_a_type_walks_nothing(self) -> None:
        classes, levels = _nested_instance_model(depth=4)
        resolver = CallableStorageAbiResolver(classes=classes)
        _ = [resolver.for_type(typ) for typ in levels]
        original = cast(
            "Callable[..., CallableStorageAbi | None]",
            getattr(callable_storage_abi, _STORAGE_WALK),
        )

        # Lowering asks for every MIR value and codegen again for every LLVM type.
        with mock.patch.object(
            callable_storage_abi, _STORAGE_WALK, autospec=True, side_effect=original
        ) as walk:
            for _ in range(20):
                _ = [resolver.for_type(typ) for typ in levels]

        self.assertEqual(walk.call_count, 0)

    def test_each_resolver_answers_for_its_own_class_table(self) -> None:
        with_callable = HirClass(name="Box")
        with_callable.direct_field_types = {"value": CALLABLE_INT}
        with_callable.field_types = dict(with_callable.direct_field_types)
        plain = HirClass(name="Box")
        plain.direct_field_types = {"value": INT64}
        plain.field_types = dict(plain.direct_field_types)

        for cls, expected in (
            (with_callable, "fields(value=callable(clean))"),
            (plain, None),
        ):
            resolver = CallableStorageAbiResolver(classes={cls.name: cls})

            abi = resolver.for_type(HirUnresolvedType(name="Box"))

            self.assertEqual(_describe(abi), expected)


def _describe(abi: CallableStorageAbi | None) -> str | None:
    return abi.describe() if abi is not None else None


def _nested_instance_model(depth: int) -> tuple[dict[str, HirClass], list[HirType]]:
    """Return generic instances ``box__box__…`` that store the next level twice.

    Each level is a class of its own name whose first two fields hold the next
    level and whose third field is an int. The classes ``Node`` (a pointer to
    itself and a callable) and ``PlainCycleNode`` (a pointer to itself only)
    exercise the cycle guard.
    """

    classes: dict[str, HirClass] = {}
    names: list[str] = []
    inner_name = "fn"
    inner_type: HirType = CALLABLE_INT
    for _ in range(depth):
        name = f"box__{inner_name}"
        cls = HirClass(name=name)
        cls.is_generic_class_instance = True
        cls.direct_field_types = {
            "first": inner_type,
            "second": inner_type,
            "count": INT64,
        }
        cls.field_types = dict(cls.direct_field_types)
        classes[name] = cls
        names.append(name)
        inner_name, inner_type = name, HirUnresolvedType(name=name)
    node = HirClass(name="Node")
    node.direct_field_types = {
        "next": HirPtrType(inner=HirUnresolvedType(name="Node")),
        "callback": CALLABLE_INT,
    }
    node.field_types = dict(node.direct_field_types)
    classes[node.name] = node
    plain = HirClass(name="PlainCycleNode")
    plain.direct_field_types = {
        "next": HirPtrType(inner=HirUnresolvedType(name="PlainCycleNode")),
        "value": INT64,
    }
    plain.field_types = dict(plain.direct_field_types)
    classes[plain.name] = plain
    # Outermost first, one fresh object per level as the front end produces them.
    return classes, [HirUnresolvedType(name=name) for name in reversed(names)]


if __name__ == "__main__":
    unittest.main()
