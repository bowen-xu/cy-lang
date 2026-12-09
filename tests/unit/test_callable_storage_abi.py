import unittest
from typing import cast

from tests.unit import codegen_ir_helpers as ll

from tests.unit.codegen_ir_helpers import LLVMCodeGen
from cyc.codegen.callable_storage_meta import bind_dict_value_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_list_element_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_list_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_set_element_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_storage_value_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_tuple_metadata_from_meta
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirLiteral,
    HirListLiteral,
    HirModule,
    HirParam,
    HirPrimitiveType,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirCrefType,
    HirRefType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirExprStmt,
    HirFor,
    HirAssign,
    HirSubscript,
    HirSlice,
    HirTupleType,
    HirTupleLiteral,
    HirUnionType,
    HirVariantConsExpr,
    HirVariantType,
    HirListType,
    HirDictLiteral,
    HirUnresolvedType,
    PrimitiveKind,
    HirNameRef,
    HirVarDecl,
)
from cyc.hir.type_identity import semantic_type_spelling
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.cleanup_contract import AggregateCleanupMetadata
from cyc.mir.eh import (
    MirAggregateFreeInvokeTerminator,
    MirContainerFreeInvokeTerminator,
    MirHashQueryInvokeTerminator,
    MirListSliceInvokeTerminator,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirGlobalVar, MirInstr, MirOperand, MirTypeObjectConstructorEntry, MirVar, Opcode
from cyc.mir.lower import MirLowerer
from cyc.mir.module_abi import (
    ClassCallableFieldStorageMetadata,
    MirCallableAbiMetadata,
)
from cyc.vref_abi import type_object_constructor_argument_key


INT64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
CALLABLE_INT = HirFuncType(params=[INT64], return_type=INT64)


def _cleanup_payloads(function: MirFunction, opcode: Opcode) -> list[dict[str, object]]:
    """提取普通清理指令或带异常边清理终结符的同一 ABI metadata。"""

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
                or (
                    opcode == Opcode.CONTAINER_FREE
                    and instruction.opcode == Opcode.CONTAINER_FREE_SLOT
                )
            ) and instruction.rhs is not None and isinstance(instruction.rhs.value, dict):
                payloads.append(cast(dict[str, object], instruction.rhs.value))
        terminator = block.terminator
        if (
            aggregate_key is not None
            and isinstance(terminator, MirAggregateFreeInvokeTerminator)
            and aggregate_key in terminator.payload
        ):
            payloads.append(dict(terminator.payload))
        elif opcode == Opcode.CONTAINER_FREE and isinstance(
            terminator, MirContainerFreeInvokeTerminator
        ):
            payloads.append(terminator.payload.as_metadata())
    return payloads


def _class_field_storage_metadata(
    field_name: str,
    storage_abi: CallableStorageAbi | None,
) -> ClassCallableFieldStorageMetadata:
    """构造 codegen class layout 测试使用的递归 callable ABI metadata。"""

    if storage_abi is None:
        raise AssertionError("test field must contain callable storage")
    return ClassCallableFieldStorageMetadata(
        clean_field_names=frozenset(),
        field_storage_abis={field_name: storage_abi},
        tuple_field_abis={},
        list_field_abis={},
        nested_list_field_abis={},
        list_tuple_field_abis={},
        dict_field_abis={},
        dict_list_field_abis={},
        dict_tuple_field_abis={},
    )


class CallableStorageAbiTests(unittest.TestCase):
    def _declare_cleanup_externs(self, codegen: LLVMCodeGen) -> None:
        i8_ptr = ll.create_pointer_type(codegen._int8)
        hash_fn = ll.create_pointer_type(ll.create_function_type(codegen._int64, [i8_ptr]))
        eq_fn = ll.create_pointer_type(ll.create_function_type(codegen._int64, [i8_ptr, i8_ptr]))
        dtor_fn = ll.create_pointer_type(ll.create_function_type(codegen._void, [i8_ptr]))
        externs = {
            "cy_alloc": ll.create_function_type(i8_ptr, [codegen._int64, codegen._int64]),
            "cy_dealloc": ll.create_function_type(codegen._void, [i8_ptr]),
            "cy_list_create": ll.create_function_type(i8_ptr, [codegen._int64]),
            "cy_list_append": ll.create_function_type(codegen._void, [i8_ptr, i8_ptr]),
            "cy_list_len": ll.create_function_type(codegen._int64, [i8_ptr]),
            "cy_list_get_ref": ll.create_function_type(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_list_free": ll.create_function_type(codegen._void, [i8_ptr]),
            "cy_dict_create": ll.create_function_type(i8_ptr, [codegen._int64, codegen._int64, codegen._int64, hash_fn, eq_fn, dtor_fn]),
            "cy_dict_key_ref": ll.create_function_type(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_dict_len": ll.create_function_type(codegen._int64, [i8_ptr]),
            "cy_dict_value_ref": ll.create_function_type(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_dict_set": ll.create_function_type(codegen._void, [i8_ptr, i8_ptr, i8_ptr]),
            "cy_dict_free": ll.create_function_type(codegen._void, [i8_ptr]),
            "cy_set_create": ll.create_function_type(i8_ptr, [codegen._int64, codegen._int64, hash_fn, eq_fn, dtor_fn]),
            "cy_set_add": ll.create_function_type(codegen._void, [i8_ptr, i8_ptr]),
            "cy_set_contains": ll.create_function_type(codegen._int64, [i8_ptr, i8_ptr]),
            "cy_set_len": ll.create_function_type(codegen._int64, [i8_ptr]),
            "cy_set_elem_ref": ll.create_function_type(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_set_remove": ll.create_function_type(codegen._int64, [i8_ptr, i8_ptr]),
            "cy_set_free": ll.create_function_type(codegen._void, [i8_ptr]),
        }
        for name, fn_type in externs.items():
            if name not in codegen._llvm_module.globals:
                ll.create_function(codegen._llvm_module, fn_type, name)

    def _deep_callable_storage_type(self):
        return HirDictType(
            key=INT64,
            value=HirTupleType(
                elements=[
                    HirDictType(
                        key=INT64,
                        value=HirTupleType(
                            elements=[
                                HirTupleType(
                                    elements=[
                                        HirTupleType(elements=[CALLABLE_INT]),
                                    ]
                                )
                            ]
                        ),
                    )
                ]
            ),
        )

    def test_recursive_model_represents_deep_tuple_callable_storage(self):
        typ = self._deep_callable_storage_type()

        abi = clean_callable_storage_abi_for_type(typ)

        self.assertIsNotNone(abi)
        self.assertEqual(
            abi.describe(),
            "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))",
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
        typ = HirDictType(
            key=INT64,
            value=HirDictType(key=INT64, value=CALLABLE_INT),
        )

        abi = clean_callable_storage_abi_for_type(typ)
        fields = project_callable_storage_fields_for_abi(abi)

        self.assertIsNotNone(abi)
        self.assertEqual(abi.describe(), "dict_value(dict_value(callable(clean)))")
        self.assertTrue(abi.has_clean_callable())
        self.assertEqual(fields, {})

    def test_recursive_model_child_access_is_kind_checked(self):
        abi = clean_callable_storage_abi_for_type(HirListType(inner=CALLABLE_INT))

        self.assertIsNotNone(abi)
        self.assertEqual(abi.child("list").describe(), "callable(clean)")
        self.assertIsNone(abi.child("dict_value"))
        self.assertIsNone(clean_callable_storage_abi_for_type(CALLABLE_INT).child("callable"))

    def test_recursive_model_indexed_child_access_is_kind_checked(self):
        typ = HirTupleType(elements=[CALLABLE_INT, INT64, HirListType(inner=CALLABLE_INT)])
        abi = clean_callable_storage_abi_for_type(typ)

        self.assertIsNotNone(abi)
        self.assertEqual(
            [child.describe() if child is not None else None for child in abi.children_for("tuple")],
            ["callable(clean)", None, "list(callable(clean))"],
        )
        self.assertEqual(abi.child_at("tuple", 0).describe(), "callable(clean)")
        self.assertIsNone(abi.child_at("tuple", 1))
        self.assertEqual(abi.child_at("tuple", 2).describe(), "list(callable(clean))")
        self.assertIsNone(abi.child_at("tuple", -1))
        self.assertIsNone(abi.child_at("tuple", 3))
        self.assertEqual(abi.children_for("variant"), ())
        self.assertIsNone(abi.child_at("variant", 0))

    def test_model_ignores_types_without_callable_storage(self):
        typ = HirListType(inner=HirTupleType(elements=[INT64]))

        self.assertIsNone(clean_callable_storage_abi_for_type(typ))

    def test_recursive_model_projects_representable_fixed_fields(self):
        typ = HirDictType(
            key=INT64,
            value=HirTupleType(
                elements=[
                    HirDictType(key=INT64, value=CALLABLE_INT),
                    HirTupleType(elements=[CALLABLE_INT]),
                ]
            ),
        )
        abi = clean_callable_storage_abi_for_type(typ)

        fields = project_callable_storage_fields_for_abi(abi)

        self.assertEqual(fields["value_tuple_elem_dict_value_callable_abis"], ("clean", None))
        self.assertEqual(fields["value_tuple_elem_tuple_elem_callable_abis"], (None, ("clean",)))

    def test_recursive_model_projects_ref_callable_fixed_fields(self):
        ref_callable = HirRefType(inner=CALLABLE_INT)
        cref_callable = HirCrefType(inner=CALLABLE_INT)

        list_fields = project_callable_storage_fields_for_abi(
            clean_callable_storage_abi_for_type(HirListType(inner=ref_callable))
        )
        dict_fields = project_callable_storage_fields_for_abi(
            clean_callable_storage_abi_for_type(HirDictType(key=INT64, value=cref_callable))
        )
        tuple_fields = project_callable_storage_fields_for_abi(
            clean_callable_storage_abi_for_type(HirTupleType(elements=[ref_callable, INT64, cref_callable]))
        )

        self.assertEqual(list_fields["elem_ref_inner_callable_abi"], "clean")
        self.assertEqual(dict_fields["value_ref_inner_callable_abi"], "clean")
        self.assertEqual(tuple_fields["tuple_elem_ref_inner_callable_abis"], ("clean", None, "clean"))

    def test_mir_container_child_projection_applies_ref_inner_callable_metadata(self):
        lowerer = MirLowerer()
        ref_callable = HirRefType(inner=CALLABLE_INT)

        list_type = HirListType(inner=ref_callable)
        list_var = MirVar(name="%list", type=list_type)
        list_var.callable_storage_abi = clean_callable_storage_abi_for_type(list_type)
        list_elem = MirVar(name="%list_elem", type=ref_callable)
        lowerer._apply_projected_callable_storage_metadata(
            list_elem,
            ref_callable,
            lowerer._project_list_element_callable_metadata(list_var),
        )

        dict_type = HirDictType(key=INT64, value=ref_callable)
        dict_var = MirVar(name="%dict", type=dict_type)
        dict_var.callable_storage_abi = clean_callable_storage_abi_for_type(dict_type)
        dict_value = MirVar(name="%dict_value", type=ref_callable)
        lowerer._apply_projected_callable_storage_metadata(
            dict_value,
            ref_callable,
            lowerer._project_dict_value_callable_metadata(dict_var),
        )

        set_type = HirSetType(inner=ref_callable)
        set_var = MirVar(name="%set", type=set_type)
        set_var.callable_storage_abi = clean_callable_storage_abi_for_type(set_type)
        set_elem = MirVar(name="%set_elem", type=ref_callable)
        lowerer._apply_projected_callable_storage_metadata(
            set_elem,
            ref_callable,
            lowerer._project_set_element_callable_metadata(set_var),
        )

        self.assertEqual(list_elem.ref_inner_callable_abi, "clean")
        self.assertEqual(dict_value.ref_inner_callable_abi, "clean")
        self.assertEqual(set_elem.ref_inner_callable_abi, "clean")

    def test_mir_container_child_projection_applies_ref_inner_callable_storage_metadata(self):
        lowerer = MirLowerer()
        nested_dict = HirDictType(
            key=INT64,
            value=HirDictType(key=INT64, value=CALLABLE_INT),
        )
        ref_nested_dict = HirRefType(inner=nested_dict)
        cref_nested_dict = HirCrefType(inner=nested_dict)

        list_type = HirListType(inner=ref_nested_dict)
        list_var = MirVar(name="%list", type=list_type)
        list_var.callable_storage_abi = clean_callable_storage_abi_for_type(list_type)
        list_elem = MirVar(name="%list_elem", type=ref_nested_dict)
        lowerer._apply_projected_callable_storage_metadata(
            list_elem,
            ref_nested_dict,
            lowerer._project_list_element_callable_metadata(list_var),
        )

        dict_type = HirDictType(key=INT64, value=cref_nested_dict)
        dict_var = MirVar(name="%dict", type=dict_type)
        dict_var.callable_storage_abi = clean_callable_storage_abi_for_type(dict_type)
        dict_value = MirVar(name="%dict_value", type=cref_nested_dict)
        lowerer._apply_projected_callable_storage_metadata(
            dict_value,
            cref_nested_dict,
            lowerer._project_dict_value_callable_metadata(dict_var),
        )

        self.assertEqual(
            list_elem.callable_storage_abi.describe(),
            "ref(dict_value(dict_value(callable(clean))))",
        )
        self.assertEqual(
            list_elem.ref_inner_callable_storage_abi.describe(),
            "dict_value(dict_value(callable(clean)))",
        )
        self.assertEqual(
            dict_value.callable_storage_abi.describe(),
            "ref(dict_value(dict_value(callable(clean))))",
        )
        self.assertEqual(
            dict_value.ref_inner_callable_storage_abi.describe(),
            "dict_value(dict_value(callable(clean)))",
        )

    def test_mir_tuple_array_child_projection_applies_ref_inner_callable_storage_metadata(self):
        lowerer = MirLowerer()
        nested_dict = HirDictType(
            key=INT64,
            value=HirDictType(key=INT64, value=CALLABLE_INT),
        )
        ref_nested_dict = HirRefType(inner=nested_dict)

        tuple_type = HirTupleType(elements=[ref_nested_dict, INT64])
        tuple_var = MirVar(name="%tuple", type=tuple_type)
        tuple_var.callable_storage_abi = clean_callable_storage_abi_for_type(tuple_type)
        tuple_elem = MirVar(name="%tuple_elem", type=ref_nested_dict)
        lowerer._apply_projected_callable_storage_metadata(
            tuple_elem,
            ref_nested_dict,
            lowerer._project_tuple_element_callable_metadata(tuple_var, 0),
        )

        array_type = HirArrayType(inner=ref_nested_dict, size=1)
        array_var = MirVar(name="%array", type=array_type)
        array_var.callable_storage_abi = clean_callable_storage_abi_for_type(array_type)
        array_elem = MirVar(name="%array_elem", type=ref_nested_dict)
        lowerer._apply_array_element_callable_storage_metadata(
            array_elem,
            ref_nested_dict,
            array_var,
        )

        for child in (tuple_elem, array_elem):
            self.assertEqual(
                child.callable_storage_abi.describe(),
                "ref(dict_value(dict_value(callable(clean))))",
            )
            self.assertEqual(
                child.ref_inner_callable_storage_abi.describe(),
                "dict_value(dict_value(callable(clean)))",
            )

    def test_dict_items_tuple_preserves_value_ref_inner_callable_metadata(self):
        lowerer = MirLowerer()
        lowerer._current_func = MirFunction(name="dict_items_ref_callable")
        lowerer._current_block = lowerer._current_func.new_block("entry")
        ref_callable = HirRefType(inner=CALLABLE_INT)
        item_type = HirTupleType(elements=[INT64, ref_callable])
        value_abi = clean_callable_storage_abi_for_type(ref_callable)
        key_var = MirVar(name="%key", type=INT64)
        value_var = MirVar(name="%value", type=ref_callable)
        value_var.callable_storage_abi = value_abi
        value_var.ref_inner_callable_abi = "clean"

        item_var = lowerer._lower_dict_view_item_tuple(
            key_var,
            value_var,
            INT64,
            ref_callable,
            item_type,
        )

        self.assertEqual(item_var.tuple_elem_ref_inner_callable_abis, (None, "clean"))

    def test_recursive_model_projects_set_child_fixed_fields(self):
        typ = HirSetType(inner=HirTupleType(elements=[CALLABLE_INT]))

        abi = clean_callable_storage_abi_for_type(typ)
        fields = project_callable_storage_fields_for_abi(abi)

        self.assertEqual(fields["elem_tuple_elem_callable_abis"], ("clean",))

    def test_top_level_callable_storage_classification_uses_recursive_model(self):
        lowerer = MirLowerer()

        self.assertTrue(lowerer._type_is_top_level_callable_list(
            HirListType(inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)]))
        ))
        self.assertTrue(lowerer._type_is_top_level_callable_tuple(
            HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        ))
        self.assertTrue(lowerer._type_is_top_level_callable_dict_value(
            HirDictType(key=INT64, value=HirTupleType(elements=[CALLABLE_INT]))
        ))
        self.assertTrue(lowerer._type_is_top_level_callable_set(
            HirSetType(inner=HirTupleType(elements=[CALLABLE_INT]))
        ))
        self.assertFalse(lowerer._type_is_top_level_callable_list(HirListType(inner=INT64)))
        self.assertFalse(lowerer._type_is_top_level_callable_tuple(HirTupleType(elements=[INT64])))
        self.assertFalse(lowerer._type_is_top_level_callable_dict_value(HirDictType(key=INT64, value=INT64)))
        self.assertFalse(lowerer._type_is_top_level_callable_set(HirSetType(inner=INT64)))

    def test_copy_callable_storage_metadata_copies_recursive_and_projected_fields(self):
        abi = clean_callable_storage_abi_for_type(
            HirListType(inner=HirTupleType(elements=[CALLABLE_INT]))
        )
        source = MirVar(name="%source")
        source.callable_storage_abi = abi
        source.list_elem_tuple_elem_callable_abis = ("clean",)
        source.set_elem_tuple_elem_tuple_elem_callable_abis = (("clean",),)
        source.tuple_elem_dict_value_callable_abis = (None, "clean")
        target = MirVar(name="%target")

        MirLowerer()._copy_callable_storage_abi(target, source)

        self.assertIs(target.callable_storage_abi, abi)
        self.assertEqual(target.list_elem_tuple_elem_callable_abis, ("clean",))
        self.assertEqual(target.set_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))
        self.assertEqual(target.tuple_elem_dict_value_callable_abis, (None, "clean"))

    def test_copy_callable_storage_metadata_can_preserve_declared_fallback_fields(self):
        declared_abi = clean_callable_storage_abi_for_type(
            HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        )
        source_abi = clean_callable_storage_abi_for_type(
            HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        )
        source = MirVar(name="%source")
        source.callable_storage_abi = source_abi
        source.tuple_elem_list_elem_callable_abis = ("clean",)
        target = MirVar(name="%target")
        target.callable_storage_abi = declared_abi
        target.tuple_elem_tuple_elem_callable_abis = (("clean",),)

        MirLowerer()._copy_callable_storage_abi_preserving_existing(target, source)

        self.assertIs(target.callable_storage_abi, source_abi)
        self.assertEqual(target.tuple_elem_list_elem_callable_abis, ("clean",))
        self.assertEqual(target.tuple_elem_tuple_elem_callable_abis, (("clean",),))

    def test_list_element_metadata_projection_prefers_recursive_abi_with_legacy_fallback(self):
        list_type = HirListType(
            inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        )
        abi = clean_callable_storage_abi_for_type(list_type)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi
        source.list_elem_tuple_elem_dict_value_callable_abis = ("stale",)
        source.list_elem_list_elem_callable_abi = "fallback"

        fields = MirLowerer()._project_list_element_callable_metadata(source, abi)

        self.assertEqual(fields["elem_tuple_elem_dict_value_callable_abis"], ("clean",))
        self.assertEqual(fields["elem_list_elem_callable_abi"], "fallback")

    def test_dict_value_metadata_projection_prefers_recursive_abi_with_legacy_fallback(self):
        dict_type = HirDictType(
            key=INT64,
            value=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)]),
        )
        abi = clean_callable_storage_abi_for_type(dict_type)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi
        source.dict_value_tuple_elem_dict_value_callable_abis = ("stale",)
        source.dict_value_list_elem_callable_abi = "fallback"

        fields = MirLowerer()._project_dict_value_callable_metadata(source, abi)

        self.assertEqual(fields["value_tuple_elem_dict_value_callable_abis"], ("clean",))
        self.assertEqual(fields["value_list_elem_callable_abi"], "fallback")

    def test_set_element_metadata_projection_prefers_recursive_abi_with_legacy_fallback(self):
        set_type = HirSetType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        )
        abi = clean_callable_storage_abi_for_type(set_type)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi
        source.set_elem_tuple_elem_tuple_elem_callable_abis = (("stale",),)
        source.set_elem_list_elem_callable_abi = "fallback"

        fields = MirLowerer()._project_set_element_callable_metadata(source, abi)

        self.assertEqual(fields["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))
        self.assertEqual(fields["elem_list_elem_callable_abi"], "fallback")

    def test_codegen_metadata_expansion_prefers_recursive_abi_over_stale_fixed_fields(self):
        list_type = HirListType(
            inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        )
        abi = clean_callable_storage_abi_for_type(list_type)
        meta = {
            "callable_storage_abi": abi,
            "elem_tuple_elem_dict_value_callable_abis": ("stale",),
            "elem_list_elem_callable_abi": "fallback",
        }

        expanded = with_projected_callable_storage_fields(meta)

        self.assertEqual(expanded["elem_tuple_elem_dict_value_callable_abis"], ("clean",))
        self.assertEqual(expanded["elem_list_elem_callable_abi"], "fallback")

    def test_codegen_metadata_binders_project_recursive_abi_before_binding(self):
        list_type = HirListType(
            inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        )
        list_abi = clean_callable_storage_abi_for_type(list_type)
        list_meta = {
            "callable_storage_abi": list_abi,
            "elem_type": list_type.inner,
            "elem_tuple_elem_dict_value_callable_abis": ("stale",),
            "elem_list_elem_callable_abi": "fallback",
        }
        list_var = MirVar(name="%list")
        list_elem_var = MirVar(name="%elem")

        bind_list_metadata_from_meta(list_var, list_meta)
        bind_list_element_metadata_from_meta(list_elem_var, list_meta)

        self.assertEqual(list_var.list_elem_tuple_elem_dict_value_callable_abis, ("clean",))
        self.assertEqual(list_var.list_elem_list_elem_callable_abi, "fallback")
        self.assertEqual(list_elem_var.tuple_elem_dict_value_callable_abis, ("clean",))

        ref_tuple_type = HirTupleType(elements=[HirRefType(inner=CALLABLE_INT), INT64])
        ref_tuple_abi = clean_callable_storage_abi_for_type(ref_tuple_type)
        ref_tuple_var = MirVar(name="%ref_tuple")

        bind_tuple_metadata_from_meta(
            ref_tuple_var,
            {"callable_storage_abi": ref_tuple_abi},
        )

        self.assertEqual(ref_tuple_var.tuple_elem_ref_inner_callable_abis, ("clean", None))

        ref_list_type = HirListType(inner=ref_tuple_type)
        ref_list_abi = clean_callable_storage_abi_for_type(ref_list_type)
        ref_list_elem_var = MirVar(name="%ref_list_elem")

        bind_list_element_metadata_from_meta(
            ref_list_elem_var,
            {
                "callable_storage_abi": ref_list_abi,
                "elem_type": ref_tuple_type,
            },
        )

        self.assertEqual(ref_list_elem_var.tuple_elem_ref_inner_callable_abis, ("clean", None))

        dict_type = HirDictType(key=INT64, value=list_type.inner)
        dict_abi = clean_callable_storage_abi_for_type(dict_type)
        dict_meta = {
            "callable_storage_abi": dict_abi,
            "value_type": dict_type.value,
            "value_tuple_elem_dict_value_callable_abis": ("stale",),
        }
        dict_value_var = MirVar(name="%value")

        bind_dict_value_metadata_from_meta(dict_value_var, dict_meta)

        self.assertEqual(dict_value_var.tuple_elem_dict_value_callable_abis, ("clean",))

        ref_dict_type = HirDictType(key=INT64, value=ref_tuple_type)
        ref_dict_abi = clean_callable_storage_abi_for_type(ref_dict_type)
        ref_dict_value_var = MirVar(name="%ref_dict_value")

        bind_dict_value_metadata_from_meta(
            ref_dict_value_var,
            {
                "callable_storage_abi": ref_dict_abi,
                "value_type": ref_tuple_type,
            },
        )

        self.assertEqual(ref_dict_value_var.tuple_elem_ref_inner_callable_abis, ("clean", None))

        set_inner = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=set_inner)
        set_abi = clean_callable_storage_abi_for_type(set_type)
        set_elem_var = MirVar(name="%set_elem")

        bind_set_element_metadata_from_meta(
            set_elem_var,
            {
                "elem_type": set_inner,
                "elem_tuple_elem_tuple_elem_callable_abis": (("stale",),),
            },
            set_abi.children[0],
        )

        self.assertEqual(set_elem_var.tuple_elem_tuple_elem_callable_abis, (("clean",),))

        ref_set_type = HirSetType(inner=ref_tuple_type)
        ref_set_abi = clean_callable_storage_abi_for_type(ref_set_type)
        ref_set_elem_var = MirVar(name="%ref_set_elem")

        bind_set_element_metadata_from_meta(
            ref_set_elem_var,
            {"elem_type": ref_tuple_type},
            ref_set_abi.children[0],
        )

        self.assertEqual(ref_set_elem_var.tuple_elem_ref_inner_callable_abis, ("clean", None))

    def test_codegen_container_retain_projects_recursive_storage_before_child_retain(self):
        list_type = HirListType(
            inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        )
        list_abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("container_retain_recursive_projection")
        value = ll.create_constant(ll.create_pointer_type(codegen._int8), None)
        seen_list_kwargs = {}

        def capture_list_retain(*args, **kwargs):
            seen_list_kwargs.update(kwargs)
            return args[0]

        codegen._retain_list_for_value_boundary = capture_list_retain

        retained = codegen._retain_value_for_container_boundary(
            value,
            list_type,
            callable_storage_abi=list_abi,
            tuple_elem_dict_value_callable_abis=("stale",),
        )

        self.assertIs(retained, value)
        self.assertIs(seen_list_kwargs["callable_storage_abi"], list_abi.children[0])
        self.assertEqual(seen_list_kwargs["elem_tuple_elem_dict_value_callable_abis"], ("clean",))

        dict_type = HirDictType(key=INT64, value=list_type.inner)
        dict_abi = clean_callable_storage_abi_for_type(dict_type)
        seen_dict_kwargs = {}

        def capture_dict_retain(*args, **kwargs):
            seen_dict_kwargs.update(kwargs)
            return args[0]

        codegen._retain_dict_for_value_boundary = capture_dict_retain

        retained = codegen._retain_value_for_container_boundary(
            value,
            dict_type,
            callable_storage_abi=dict_abi,
            dict_value_tuple_elem_dict_value_callable_abis=("stale",),
        )

        self.assertIs(retained, value)
        self.assertIs(seen_dict_kwargs["callable_storage_abi"], dict_abi.children[0])
        self.assertEqual(seen_dict_kwargs["value_tuple_elem_dict_value_callable_abis"], ("clean",))

    def test_codegen_direct_container_retain_helpers_project_recursive_storage_metadata(self):
        list_type = HirListType(
            inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        )
        list_abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("direct_container_retain_recursive_projection")
        value = ll.create_constant(ll.create_pointer_type(codegen._int8), None)
        seen_list_kwargs = {}

        def capture_list_copy(*args, **kwargs):
            seen_list_kwargs.update(kwargs)
            return args[0]

        codegen._emit_list_copy_value = capture_list_copy

        retained = codegen._retain_list_for_value_boundary(
            value,
            list_type,
            callable_storage_abi=list_abi.children[0],
            elem_tuple_elem_dict_value_callable_abis=("stale",),
        )

        self.assertIs(retained, value)
        self.assertIs(seen_list_kwargs["callable_storage_abi"], list_abi.children[0])
        self.assertEqual(seen_list_kwargs["elem_tuple_elem_dict_value_callable_abis"], ("clean",))

        dict_type = HirDictType(key=INT64, value=list_type.inner)
        dict_abi = clean_callable_storage_abi_for_type(dict_type)
        seen_dict_kwargs = {}

        def capture_dict_copy(*args, **kwargs):
            seen_dict_kwargs.update(kwargs)
            return args[0]

        codegen._emit_dict_copy_value = capture_dict_copy

        retained = codegen._retain_dict_for_value_boundary(
            value,
            dict_type,
            callable_storage_abi=dict_abi.children[0],
            value_tuple_elem_dict_value_callable_abis=("stale",),
        )

        self.assertIs(retained, value)
        self.assertIs(seen_dict_kwargs["callable_storage_abi"], dict_abi.children[0])
        self.assertEqual(seen_dict_kwargs["value_tuple_elem_dict_value_callable_abis"], ("clean",))

        set_inner = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=set_inner)
        set_abi = clean_callable_storage_abi_for_type(set_type)
        seen_set_kwargs = {}

        def capture_set_copy(*args, **kwargs):
            seen_set_kwargs.update(kwargs)
            return args[0]

        codegen._emit_set_copy_value = capture_set_copy

        retained = codegen._retain_set_for_value_boundary(
            value,
            set_type,
            callable_storage_abi=set_abi,
            elem_tuple_elem_tuple_elem_callable_abis=(("stale",),),
        )

        self.assertIs(retained, value)
        self.assertIs(seen_set_kwargs["callable_storage_abi"], set_abi.children[0])
        self.assertEqual(seen_set_kwargs["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))

    def test_codegen_container_copy_helpers_prefer_recursive_projection_over_stale_fields(self):
        list_type = HirListType(
            inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        )
        list_abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_copy_recursive_projection_over_stale_fields")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_pointer_type(codegen._int8), [ll.create_pointer_type(codegen._int8)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_list_copy_value(
            fn.args[0],
            list_type,
            "list_copy",
            callable_storage_abi=list_abi.children[0],
            elem_tuple_elem_dict_value_callable_abis=("stale",),
        )
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_dict_value_ref", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

        dict_type = HirDictType(
            key=INT64,
            value=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]),
        )
        dict_abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_copy_recursive_projection_over_stale_fields")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_pointer_type(codegen._int8), [ll.create_pointer_type(codegen._int8)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_dict_copy_value(
            fn.args[0],
            dict_type,
            "dict_copy",
            callable_storage_abi=dict_abi.children[0],
            value_tuple_elem_tuple_elem_callable_abis=(("stale",),),
        )
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_dict_value_ref", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

        set_type = HirSetType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        )
        set_abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_copy_recursive_projection_over_stale_fields")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_pointer_type(codegen._int8), [ll.create_pointer_type(codegen._int8)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_set_copy_value(
            fn.args[0],
            set_type,
            "set_copy",
            callable_storage_abi=set_abi.children[0],
            elem_tuple_elem_tuple_elem_callable_abis=(("stale",),),
        )
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_elem_ref", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_tuple_element_metadata_projection_maps_child_storage_to_value_metadata(self):
        tuple_type = HirTupleType(
            elements=[
                HirListType(inner=CALLABLE_INT),
                HirDictType(key=INT64, value=CALLABLE_INT),
                HirTupleType(elements=[CALLABLE_INT]),
            ]
        )
        abi = clean_callable_storage_abi_for_type(tuple_type)
        source = MirVar(name="%source")
        source.callable_storage_abi = abi

        list_fields = MirLowerer()._project_tuple_element_callable_metadata(source, 0, abi)
        dict_fields = MirLowerer()._project_tuple_element_callable_metadata(source, 1, abi)
        tuple_fields = MirLowerer()._project_tuple_element_callable_metadata(source, 2, abi)

        self.assertIsNone(list_fields["elem_callable_abi"])
        self.assertEqual(list_fields["elem_list_elem_callable_abi"], "clean")
        self.assertEqual(dict_fields["value_callable_abi"], "clean")
        self.assertEqual(tuple_fields["tuple_elem_callable_abis"], ("clean",))

    def test_expression_helper_marks_recursive_storage_metadata_in_parallel(self):
        class Helper(ExpressionHelperMixin):
            def _canonical_type(self, typ):
                return typ

            def _list_elem_list_elem_callable_abi_for_clean_signature(self, typ):
                return None

            def _list_elem_tuple_callable_abis_for_clean_signature(self, typ):
                return None

            def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(self, typ):
                return None

            def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(self, typ):
                return None

            def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(self, typ):
                return None

            def _dict_value_callable_abi_for_clean_signature(self, typ):
                return None

            def _list_elem_dict_value_callable_abi_for_clean_signature(self, typ):
                return None

            def _list_elem_dict_tuple_callable_abis_for_clean_signature(self, typ):
                return None

            def _list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(self, typ):
                return None

            def _list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(self, typ):
                return None

            def _list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(self, typ):
                return None

        result = MirVar(name="%value")
        typ = HirListType(inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])]))

        Helper()._mark_clean_callable_list_storage_abi(result, typ)

        self.assertIsNotNone(result.callable_storage_abi)
        self.assertEqual(result.callable_storage_abi.describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(result.list_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))

    def test_zero_cost_parameter_materialization_preserves_recursive_storage_metadata(self):
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        list_storage_type = HirListType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        )
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="values", type_annotation=self._deep_callable_storage_type()),
                HirParam(name="items", type_annotation=list_storage_type),
            ],
            return_type=INT64,
            body=[HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        param = next(item for item in handle.params if item.name == "%values")
        list_param = next(item for item in handle.params if item.name == "%items")
        slot = next(item for item in handle.locals if item.name == "%values_addr")
        list_slot = next(item for item in handle.locals if item.name == "%items_addr")

        self.assertIsNotNone(param.callable_storage_abi)
        self.assertEqual(param.callable_storage_abi.describe(), "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))")
        self.assertIs(slot.callable_storage_abi, param.callable_storage_abi)
        self.assertEqual(list_param.callable_storage_abi.describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(list_param.list_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))
        self.assertIs(list_slot.callable_storage_abi, list_param.callable_storage_abi)
        self.assertEqual(list_slot.list_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))

    def test_recursive_storage_metadata_survives_local_assignment_load_and_return_copy(self):
        storage_type = self._deep_callable_storage_type()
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
            if instr.dest is not None and instr.dest.name.startswith("%dict_ret")
        )

        expected = "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))"
        self.assertIsNotNone(local_slot.callable_storage_abi)
        self.assertEqual(local_slot.callable_storage_abi.describe(), expected)
        self.assertIsNotNone(return_copy.callable_storage_abi)
        self.assertEqual(return_copy.callable_storage_abi.describe(), expected)

    def test_class_field_load_applies_recursive_storage_metadata(self):
        storage_type = HirListType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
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
        module = HirModule(name="case", declarations=[cls])

        lowerer = MirLowerer()
        mir = lowerer.lower_module(module)
        field_storage_abis = mir.callable_abi_metadata.class_callable_field_storage[
            "Box"
        ].field_storage_abis
        self.assertEqual(
            field_storage_abis["values"].describe(),
            "list(tuple(tuple(callable(clean))))",
        )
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

        expected = "list(tuple(tuple(callable(clean))))"
        self.assertEqual(field_gep.callable_storage_abi.describe(), expected)
        self.assertEqual(field_load.callable_storage_abi.describe(), expected)
        self.assertEqual(field_load.list_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))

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
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        fields = {
            "callback": CALLABLE_INT,
            "pair": tuple_type,
            "funcs": HirListType(inner=CALLABLE_INT),
            "mapping": HirDictType(key=INT64, value=tuple_type),
        }
        cls = HirClass(name="Box")
        cls.direct_field_types = fields
        cls.field_types = fields
        module = HirModule(name="case", declarations=[cls])

        lowerer = MirLowerer()
        lowerer.lower_module(module)
        metadata = lowerer.function_class_callable_storage["Box"]

        self.assertIn("callback", metadata.clean_field_names)
        self.assertEqual(metadata.tuple_field_abis["pair"], ("clean",))
        self.assertEqual(metadata.list_field_abis["funcs"], "clean")
        self.assertEqual(metadata.dict_tuple_field_abis["mapping"], ("clean",))
        self.assertEqual(
            metadata.field_storage_abis["funcs"].describe(),
            "list(callable(clean))",
        )
        self.assertEqual(
            metadata.field_storage_abis["mapping"].describe(),
            "dict_value(tuple(callable(clean)))",
        )

    def test_class_field_lvalue_applies_recursive_storage_metadata(self):
        storage_type = HirListType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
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
        module = HirModule(name="case", declarations=[cls])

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

        self.assertEqual(field_gep.callable_storage_abi.describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(field_gep.list_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))

    def test_class_field_cleanup_addr_applies_recursive_storage_metadata(self):
        storage_type = HirListType(
            inner=HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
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
        cleanup = _cleanup_payloads(func, Opcode.CONTAINER_FREE)[0]

        self.assertEqual(field_addr.callable_storage_abi.describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(field_addr.list_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))
        self.assertEqual(cleanup["callable_storage_abi"].describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(cleanup["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))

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
        list_child = HirListType(inner=CALLABLE_INT)
        dict_child = HirDictType(key=INT64, value=CALLABLE_INT)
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
        module = HirModule(name="case", declarations=[func])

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
        self.assertEqual(list_value.list_elem_callable_abi, "clean")
        self.assertIsNone(getattr(list_value, "callable_abi", None))
        self.assertEqual(dict_value.dict_value_callable_abi, "clean")
        self.assertIsNone(getattr(dict_value, "callable_abi", None))
        self.assertEqual(tuple_value.tuple_elem_callable_abis, ("clean",))

    def test_dynamic_tuple_subscript_merge_projects_recursive_element_metadata(self):
        list_child = HirListType(inner=CALLABLE_INT)
        dict_child = HirDictType(key=INT64, value=CALLABLE_INT)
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
        module = HirModule(name="case", declarations=[func])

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
        self.assertEqual(list_value.callable_storage_abi.describe(), "list(callable(clean))")
        self.assertEqual(list_value.list_elem_callable_abi, "clean")
        self.assertIsNone(getattr(list_value, "callable_abi", None))
        self.assertEqual(dict_value.callable_storage_abi.describe(), "dict_value(callable(clean))")
        self.assertEqual(dict_value.dict_value_callable_abi, "clean")
        self.assertIsNone(getattr(dict_value, "callable_abi", None))
        self.assertEqual(tuple_value.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(tuple_value.tuple_elem_callable_abis, ("clean",))

    def test_dynamic_tuple_subscript_addr_projects_recursive_element_metadata(self):
        list_child = HirListType(inner=CALLABLE_INT)
        dict_child = HirDictType(key=INT64, value=CALLABLE_INT)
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
        module = HirModule(name="case", declarations=[func])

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
        self.assertEqual(list_addr.callable_storage_abi.describe(), "list(callable(clean))")
        self.assertEqual(list_addr.list_elem_callable_abi, "clean")
        self.assertEqual(dict_addr.callable_storage_abi.describe(), "dict_value(callable(clean))")
        self.assertEqual(dict_addr.dict_value_callable_abi, "clean")
        self.assertEqual(tuple_addr.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(tuple_addr.tuple_elem_callable_abis, ("clean",))

    def test_list_concat_merges_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        list_type = HirListType(inner=tuple_child)

        def name_ref(name: str, typ):
            ref = HirNameRef(name=name)
            ref.resolved_type = typ
            return ref

        concat = HirBinOp(op="+", left=name_ref("left", list_type), right=name_ref("right", list_type))
        concat.resolved_type = list_type
        decl = HirVarDecl(name="values", type_annotation=list_type, initializer=concat)
        decl.resolved_type = list_type
        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[
                HirParam(name="left", type_annotation=list_type),
                HirParam(name="right", type_annotation=list_type),
            ],
            return_type=INT64,
            body=[decl, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        concat_instr = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LIST_CONCAT
        )

        self.assertEqual(
            concat_instr.rhs.value["callable_storage_abi"].describe(),
            "list(tuple(dict_value(callable(clean))))",
        )
        self.assertEqual(
            concat_instr.dest.callable_storage_abi.describe(),
            "list(tuple(dict_value(callable(clean))))",
        )
        self.assertEqual(concat_instr.dest.list_elem_tuple_elem_dict_value_callable_abis, ("clean",))
        self.assertEqual(concat_instr.rhs.value["elem_tuple_elem_dict_value_callable_abis"], ("clean",))

    def test_list_literal_records_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        storage_type = HirListType(inner=tuple_child)
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        inner = HirTupleLiteral(elements=[f_ref])
        inner.resolved_type = HirTupleType(elements=[CALLABLE_INT])
        tuple_literal = HirTupleLiteral(elements=[inner])
        tuple_literal.resolved_type = tuple_child
        list_literal = HirListLiteral(elements=[tuple_literal])
        list_literal.resolved_type = storage_type
        local_decl = HirVarDecl(name="values", type_annotation=storage_type, initializer=list_literal)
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
        list_temp = next(local for local in handle.locals if local.name.startswith("%list"))
        list_new = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LIST_NEW
        )

        self.assertIsNotNone(list_temp.callable_storage_abi)
        self.assertEqual(list_temp.callable_storage_abi.describe(), "list(tuple(tuple(callable(clean))))")
        self.assertIs(list_new.rhs.value["callable_storage_abi"], list_temp.callable_storage_abi)
        self.assertEqual(list_new.rhs.value["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))

    def test_tuple_literal_gep_projects_recursive_child_metadata(self):
        list_child = HirListType(inner=CALLABLE_INT)
        dict_child = HirDictType(key=INT64, value=CALLABLE_INT)
        tuple_child = HirTupleType(elements=[CALLABLE_INT])
        storage_type = HirTupleType(elements=[list_child, dict_child, tuple_child])

        f_ref_for_list = HirNameRef(name="f")
        f_ref_for_list.resolved_type = CALLABLE_INT
        list_literal = HirListLiteral(elements=[f_ref_for_list])
        list_literal.resolved_type = list_child

        key = HirLiteral(value=1, kind="int")
        key.resolved_type = INT64
        f_ref_for_dict = HirNameRef(name="f")
        f_ref_for_dict.resolved_type = CALLABLE_INT
        dict_literal = HirDictLiteral(entries=[(key, f_ref_for_dict)])
        dict_literal.resolved_type = dict_child

        f_ref_for_tuple = HirNameRef(name="f")
        f_ref_for_tuple.resolved_type = CALLABLE_INT
        inner_tuple = HirTupleLiteral(elements=[f_ref_for_tuple])
        inner_tuple.resolved_type = tuple_child

        tuple_literal = HirTupleLiteral(elements=[list_literal, dict_literal, inner_tuple])
        tuple_literal.resolved_type = storage_type
        local_decl = HirVarDecl(name="values", type_annotation=storage_type, initializer=tuple_literal)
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
        outer_tuple = next(
            local
            for local in handle.locals
            if local.name.startswith("%tuple")
            and getattr(local, "callable_storage_abi", None) is not None
            and local.callable_storage_abi.describe()
            == "tuple(list(callable(clean)), dict_value(callable(clean)), tuple(callable(clean)))"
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
        list_gep, dict_gep, tuple_gep = outer_geps
        self.assertEqual(list_gep.callable_storage_abi.describe(), "list(callable(clean))")
        self.assertEqual(list_gep.list_elem_callable_abi, "clean")
        self.assertEqual(dict_gep.callable_storage_abi.describe(), "dict_value(callable(clean))")
        self.assertEqual(dict_gep.dict_value_callable_abi, "clean")
        self.assertEqual(tuple_gep.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(tuple_gep.tuple_elem_callable_abis, ("clean",))

    def test_dict_literal_records_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        storage_type = HirDictType(key=INT64, value=tuple_child)
        key = HirLiteral(value=1, kind="int")
        key.resolved_type = INT64
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        inner = HirTupleLiteral(elements=[f_ref])
        inner.resolved_type = HirTupleType(elements=[CALLABLE_INT])
        tuple_literal = HirTupleLiteral(elements=[inner])
        tuple_literal.resolved_type = tuple_child
        dict_literal = HirDictLiteral(entries=[(key, tuple_literal)])
        dict_literal.resolved_type = storage_type
        local_decl = HirVarDecl(name="values", type_annotation=storage_type, initializer=dict_literal)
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
        dict_temp = next(local for local in handle.locals if local.name.startswith("%dict"))
        dict_new = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.DICT_NEW
        )

        self.assertIsNotNone(dict_temp.callable_storage_abi)
        self.assertEqual(dict_temp.callable_storage_abi.describe(), "dict_value(tuple(tuple(callable(clean))))")
        self.assertIs(dict_new.rhs.value["callable_storage_abi"], dict_temp.callable_storage_abi)
        self.assertEqual(dict_new.rhs.value["value_tuple_elem_tuple_elem_callable_abis"], (("clean",),))

    def test_set_literal_records_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        storage_type = HirSetType(inner=tuple_child)
        f_ref = HirNameRef(name="f")
        f_ref.resolved_type = CALLABLE_INT
        inner = HirTupleLiteral(elements=[f_ref])
        inner.resolved_type = HirTupleType(elements=[CALLABLE_INT])
        tuple_literal = HirTupleLiteral(elements=[inner])
        tuple_literal.resolved_type = tuple_child
        set_literal = HirSetLiteral(elements=[tuple_literal])
        set_literal.resolved_type = storage_type
        local_decl = HirVarDecl(name="values", type_annotation=storage_type, initializer=set_literal)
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
        set_temp = next(local for local in handle.locals if local.name.startswith("%set"))
        set_new = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.SET_NEW
        )

        self.assertIsNotNone(set_temp.callable_storage_abi)
        self.assertEqual(set_temp.callable_storage_abi.describe(), "set(tuple(tuple(callable(clean))))")
        self.assertIs(set_new.rhs.value["callable_storage_abi"], set_temp.callable_storage_abi)
        self.assertEqual(set_new.rhs.value["values"][0].callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")

    def test_set_operations_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        storage_type = HirSetType(inner=tuple_child)

        def tuple_value() -> HirTupleLiteral:
            f_ref = HirNameRef(name="f")
            f_ref.resolved_type = CALLABLE_INT
            inner = HirTupleLiteral(elements=[f_ref])
            inner.resolved_type = HirTupleType(elements=[CALLABLE_INT])
            outer = HirTupleLiteral(elements=[inner])
            outer.resolved_type = tuple_child
            return outer

        set_literal = HirSetLiteral(elements=[])
        set_literal.resolved_type = storage_type
        local_decl = HirVarDecl(name="values", type_annotation=storage_type, initializer=set_literal)
        local_decl.resolved_type = storage_type

        add_obj = HirNameRef(name="values")
        add_obj.resolved_type = storage_type
        add_call = HirCall(callee=HirAttr(obj=add_obj, name="add"), args=[tuple_value()])
        add_call.resolved_type = INT64

        contains_obj = HirNameRef(name="values")
        contains_obj.resolved_type = storage_type
        contains = HirBinOp(op="in", left=tuple_value(), right=contains_obj)
        contains.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        contains_decl = HirVarDecl(name="has_item", type_annotation=contains.resolved_type, initializer=contains)
        contains_decl.resolved_type = contains.resolved_type

        remove_obj = HirNameRef(name="values")
        remove_obj.resolved_type = storage_type
        remove_call = HirCall(callee=HirAttr(obj=remove_obj, name="remove"), args=[tuple_value()])
        remove_call.resolved_type = INT64

        loop_iter = HirNameRef(name="values")
        loop_iter.resolved_type = storage_type
        loop = HirFor(target="item", iterable=loop_iter, body=[])

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[
                local_decl,
                HirExprStmt(add_call),
                contains_decl,
                HirExprStmt(remove_call),
                loop,
                HirReturn(value=literal),
            ],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        set_ops = [
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode in {Opcode.SET_NEW, Opcode.SET_ADD, Opcode.SET_CONTAINS, Opcode.SET_REMOVE, Opcode.SET_ELEM_ADDR}
        ]
        set_ops.extend(
            block.terminator.instruction
            for block in handle.blocks.values()
            if isinstance(block.terminator, MirHashQueryInvokeTerminator)
            and block.terminator.instruction.opcode == Opcode.SET_CONTAINS
        )
        by_opcode = {instr.opcode: instr for instr in set_ops}

        for opcode in (Opcode.SET_NEW, Opcode.SET_ADD, Opcode.SET_CONTAINS, Opcode.SET_REMOVE, Opcode.SET_ELEM_ADDR):
            self.assertIsNotNone(by_opcode[opcode].rhs.value.get("callable_storage_abi"), opcode)
            self.assertEqual(
                by_opcode[opcode].rhs.value["callable_storage_abi"].describe(),
                "set(tuple(tuple(callable(clean))))",
            )
        for opcode in (Opcode.SET_ADD, Opcode.SET_CONTAINS, Opcode.SET_REMOVE):
            value = by_opcode[opcode].rhs.value["value"]
            self.assertIsNotNone(value.callable_storage_abi, opcode)
            self.assertEqual(value.callable_storage_abi.describe(), "tuple(tuple(callable(clean)))")
            self.assertEqual(
                by_opcode[opcode].rhs.value["elem_tuple_elem_tuple_elem_callable_abis"],
                (("clean",),),
            )
        self.assertIsNotNone(by_opcode[Opcode.SET_ELEM_ADDR].dest.callable_storage_abi)
        self.assertEqual(
            by_opcode[Opcode.SET_ELEM_ADDR].dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertEqual(
            by_opcode[Opcode.SET_ELEM_ADDR].rhs.value["elem_tuple_elem_tuple_elem_callable_abis"],
            (("clean",),),
        )
        self.assertEqual(
            by_opcode[Opcode.SET_ELEM_ADDR].dest.tuple_elem_tuple_elem_callable_abis,
            (("clean",),),
        )

    def test_list_and_dict_mutation_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_child)
        dict_type = HirDictType(key=INT64, value=tuple_child)

        def tuple_value() -> HirTupleLiteral:
            f_ref = HirNameRef(name="f")
            f_ref.resolved_type = CALLABLE_INT
            inner = HirTupleLiteral(elements=[f_ref])
            inner.resolved_type = HirTupleType(elements=[CALLABLE_INT])
            outer = HirTupleLiteral(elements=[inner])
            outer.resolved_type = tuple_child
            return outer

        list_literal = HirListLiteral(elements=[])
        list_literal.resolved_type = list_type
        list_decl = HirVarDecl(name="values", type_annotation=list_type, initializer=list_literal)
        list_decl.resolved_type = list_type

        append_obj = HirNameRef(name="values")
        append_obj.resolved_type = list_type
        append_call = HirCall(callee=HirAttr(obj=append_obj, name="append"), args=[tuple_value()])
        append_call.resolved_type = INT64

        dict_literal = HirDictLiteral(entries=[])
        dict_literal.resolved_type = dict_type
        dict_decl = HirVarDecl(name="mapping", type_annotation=dict_type, initializer=dict_literal)
        dict_decl.resolved_type = dict_type

        key = HirLiteral(value=1, kind="int")
        key.resolved_type = INT64
        dict_obj = HirNameRef(name="mapping")
        dict_obj.resolved_type = dict_type
        target = HirSubscript(obj=dict_obj, index=key)
        target.resolved_type = tuple_child
        assign = HirAssign(target=target, value=tuple_value())

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[
                list_decl,
                HirExprStmt(append_call),
                dict_decl,
                assign,
                HirReturn(value=literal),
            ],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        list_append = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LIST_APPEND
        )
        dict_set = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.DICT_SET
        )

        self.assertIsNotNone(list_append.rhs.value.get("callable_storage_abi"))
        self.assertEqual(
            list_append.rhs.value["callable_storage_abi"].describe(),
            "list(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            list_append.rhs.value["elem_tuple_elem_tuple_elem_callable_abis"],
            (("clean",),),
        )
        self.assertEqual(
            list_append.rhs.value["value"].callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertIsNotNone(dict_set.rhs.value.get("callable_storage_abi"))
        self.assertEqual(
            dict_set.rhs.value["callable_storage_abi"].describe(),
            "dict_value(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            dict_set.rhs.value["value"].callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )

    def test_list_and_dict_subscript_addr_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_child)
        dict_type = HirDictType(key=INT64, value=tuple_child)

        def tuple_value() -> HirTupleLiteral:
            f_ref = HirNameRef(name="f")
            f_ref.resolved_type = CALLABLE_INT
            inner = HirTupleLiteral(elements=[f_ref])
            inner.resolved_type = HirTupleType(elements=[CALLABLE_INT])
            outer = HirTupleLiteral(elements=[inner])
            outer.resolved_type = tuple_child
            return outer

        list_literal = HirListLiteral(elements=[])
        list_literal.resolved_type = list_type
        list_decl = HirVarDecl(name="values", type_annotation=list_type, initializer=list_literal)
        list_decl.resolved_type = list_type

        append_obj = HirNameRef(name="values")
        append_obj.resolved_type = list_type
        append_call = HirCall(callee=HirAttr(obj=append_obj, name="append"), args=[tuple_value()])
        append_call.resolved_type = INT64

        list_index = HirLiteral(value=0, kind="int")
        list_index.resolved_type = INT64
        list_obj = HirNameRef(name="values")
        list_obj.resolved_type = list_type
        list_subscript = HirSubscript(obj=list_obj, index=list_index)
        list_subscript.resolved_type = tuple_child
        list_read = HirVarDecl(name="from_list", type_annotation=tuple_child, initializer=list_subscript)
        list_read.resolved_type = tuple_child

        dict_literal = HirDictLiteral(entries=[])
        dict_literal.resolved_type = dict_type
        dict_decl = HirVarDecl(name="mapping", type_annotation=dict_type, initializer=dict_literal)
        dict_decl.resolved_type = dict_type

        key = HirLiteral(value=1, kind="int")
        key.resolved_type = INT64
        dict_obj = HirNameRef(name="mapping")
        dict_obj.resolved_type = dict_type
        target = HirSubscript(obj=dict_obj, index=key)
        target.resolved_type = tuple_child
        assign = HirAssign(target=target, value=tuple_value())

        read_key = HirLiteral(value=1, kind="int")
        read_key.resolved_type = INT64
        read_dict_obj = HirNameRef(name="mapping")
        read_dict_obj.resolved_type = dict_type
        dict_subscript = HirSubscript(obj=read_dict_obj, index=read_key)
        dict_subscript.resolved_type = tuple_child
        dict_read = HirVarDecl(name="from_dict", type_annotation=tuple_child, initializer=dict_subscript)
        dict_read.resolved_type = tuple_child

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[
                list_decl,
                HirExprStmt(append_call),
                list_read,
                dict_decl,
                assign,
                dict_read,
                HirReturn(value=literal),
            ],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        by_opcode = {
            instr.opcode: instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode in {Opcode.LIST_GET_ADDR, Opcode.DICT_GET_ADDR}
        }
        by_opcode.update(
            {
                block.terminator.instruction.opcode: block.terminator.instruction
                for block in handle.blocks.values()
                if isinstance(block.terminator, MirHashQueryInvokeTerminator)
                and block.terminator.instruction.opcode == Opcode.DICT_GET_ADDR
            }
        )
        self.assertEqual(
            by_opcode[Opcode.LIST_GET_ADDR].rhs.value["callable_storage_abi"].describe(),
            "list(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            by_opcode[Opcode.LIST_GET_ADDR].dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertEqual(
            by_opcode[Opcode.DICT_GET_ADDR].rhs.value["callable_storage_abi"].describe(),
            "dict_value(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            by_opcode[Opcode.DICT_GET_ADDR].dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )

    def test_list_slice_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_child)

        list_literal = HirListLiteral(elements=[])
        list_literal.resolved_type = list_type
        list_decl = HirVarDecl(name="values", type_annotation=list_type, initializer=list_literal)
        list_decl.resolved_type = list_type

        start = HirLiteral(value=0, kind="int")
        start.resolved_type = INT64
        stop = HirLiteral(value=1, kind="int")
        stop.resolved_type = INT64
        slice_expr = HirSlice(start=start, stop=stop)
        slice_expr.resolved_type = HirUnresolvedType(name="slice")
        read_obj = HirNameRef(name="values")
        read_obj.resolved_type = list_type
        read_subscript = HirSubscript(obj=read_obj, index=slice_expr)
        read_subscript.resolved_type = list_type
        read_decl = HirVarDecl(name="part", type_annotation=list_type, initializer=read_subscript)
        read_decl.resolved_type = list_type

        assign_start = HirLiteral(value=0, kind="int")
        assign_start.resolved_type = INT64
        assign_stop = HirLiteral(value=1, kind="int")
        assign_stop.resolved_type = INT64
        assign_slice = HirSlice(start=assign_start, stop=assign_stop)
        assign_slice.resolved_type = HirUnresolvedType(name="slice")
        assign_obj = HirNameRef(name="values")
        assign_obj.resolved_type = list_type
        assign_target = HirSubscript(obj=assign_obj, index=assign_slice)
        assign_target.resolved_type = list_type
        replacement = HirNameRef(name="part")
        replacement.resolved_type = list_type
        assign = HirAssign(target=assign_target, value=replacement)

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[list_decl, read_decl, assign, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        by_opcode = {
            instr.opcode: instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode in {Opcode.LIST_SLICE, Opcode.LIST_SET_SLICE}
        }
        for block in handle.blocks.values():
            if isinstance(block.terminator, MirListSliceInvokeTerminator):
                instruction = block.terminator.instruction
                by_opcode[instruction.opcode] = instruction

        self.assertEqual(
            by_opcode[Opcode.LIST_SLICE].rhs.value["callable_storage_abi"].describe(),
            "list(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            by_opcode[Opcode.LIST_SLICE].dest.callable_storage_abi.describe(),
            "list(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            by_opcode[Opcode.LIST_SET_SLICE].rhs.value["callable_storage_abi"].describe(),
            "list(tuple(tuple(callable(clean))))",
        )

    def test_dict_view_value_addr_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        dict_type = HirDictType(key=INT64, value=tuple_child)

        dict_literal = HirDictLiteral(entries=[])
        dict_literal.resolved_type = dict_type
        dict_decl = HirVarDecl(name="mapping", type_annotation=dict_type, initializer=dict_literal)
        dict_decl.resolved_type = dict_type

        view_type = HirUnresolvedType(name="dict.values")
        view_type.dict_view_metadata.key = INT64
        view_type.dict_view_metadata.value = tuple_child
        view_obj = HirNameRef(name="mapping")
        view_obj.resolved_type = dict_type
        values_call = HirCall(callee=HirAttr(obj=view_obj, name="values"), args=[])
        values_call.resolved_type = view_type
        direct_loop = HirFor(target="item", iterable=values_call, body=[])

        saved_view_type = HirUnresolvedType(name="dict.values")
        saved_view_type.dict_view_metadata.key = INT64
        saved_view_type.dict_view_metadata.value = tuple_child
        saved_view_obj = HirNameRef(name="mapping")
        saved_view_obj.resolved_type = dict_type
        saved_values_call = HirCall(callee=HirAttr(obj=saved_view_obj, name="values"), args=[])
        saved_values_call.resolved_type = saved_view_type
        iter_type = HirUnresolvedType(name="dict.values.iterator")
        iter_type.iterator_metadata.key = INT64
        iter_type.iterator_metadata.value = tuple_child
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[saved_values_call])
        iter_call.resolved_type = iter_type
        iter_decl = HirVarDecl(name="it", type_annotation=iter_type, initializer=iter_call)
        iter_decl.resolved_type = iter_type
        iter_ref = HirNameRef(name="it")
        iter_ref.resolved_type = iter_type
        saved_loop = HirFor(target="saved_item", iterable=iter_ref, body=[])

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        func = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[dict_decl, direct_loop, iter_decl, saved_loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        value_addr_instrs = [
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.DICT_VALUE_ADDR
        ]
        value_loads = [
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%dict_view_value")
        ]

        self.assertEqual(len(value_addr_instrs), 2)
        self.assertEqual(len(value_loads), 2)
        for instr in value_addr_instrs:
            self.assertEqual(
                instr.rhs.value["callable_storage_abi"].describe(),
                "dict_value(tuple(tuple(callable(clean))))",
            )
            self.assertEqual(
                instr.dest.callable_storage_abi.describe(),
                "tuple(tuple(callable(clean)))",
            )
        for instr in value_loads:
            self.assertEqual(
                instr.dest.callable_storage_abi.describe(),
                "tuple(tuple(callable(clean)))",
            )
        iterator_cleanup_metadata = next(
            (
                instr.rhs.value
                for block in handle.blocks.values()
                for instr in block.instructions
                if instr.opcode == Opcode.ITERATOR_FREE
            ),
            None,
        )
        if iterator_cleanup_metadata is None:
            iterator_cleanup_metadata = next(
                block.terminator.payload.callable_metadata
                for block in handle.blocks.values()
                if isinstance(block.terminator, MirContainerFreeInvokeTerminator)
                and block.terminator.slot.name == "%it_addr"
            )
        self.assertEqual(
            iterator_cleanup_metadata["callable_storage_abi"].describe(),
            "dict_value(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            iterator_cleanup_metadata["value_tuple_elem_tuple_elem_callable_abis"],
            (("clean",),),
        )

    def test_saved_list_iterator_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_child)

        list_literal = HirListLiteral(elements=[])
        list_literal.resolved_type = list_type
        list_decl = HirVarDecl(name="values", type_annotation=list_type, initializer=list_literal)
        list_decl.resolved_type = list_type

        iter_type = HirUnresolvedType(name="list.iterator")
        iter_type.iterator_metadata.inner = tuple_child
        iter_obj = HirNameRef(name="values")
        iter_obj.resolved_type = list_type
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[iter_obj])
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
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[list_decl, iter_decl, loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        list_get = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LIST_GET_ADDR
        )
        value_load = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%list_iter_value")
        )

        self.assertEqual(
            list_get.rhs.value["callable_storage_abi"].describe(),
            "list(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            list_get.dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertEqual(
            value_load.dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        iterator_cleanup_metadata = next(
            (
                instr.rhs.value
                for block in handle.blocks.values()
                for instr in block.instructions
                if instr.opcode == Opcode.ITERATOR_FREE
            ),
            None,
        )
        if iterator_cleanup_metadata is None:
            iterator_cleanup_metadata = next(
                block.terminator.payload.callable_metadata
                for block in handle.blocks.values()
                if isinstance(block.terminator, MirContainerFreeInvokeTerminator)
                and block.terminator.slot.name == "%it_addr"
            )
        self.assertEqual(
            iterator_cleanup_metadata["callable_storage_abi"].describe(),
            "list(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            iterator_cleanup_metadata["elem_tuple_elem_tuple_elem_callable_abis"],
            (("clean",),),
        )

    def test_saved_set_iterator_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_child)

        set_literal = HirSetLiteral(elements=[])
        set_literal.resolved_type = set_type
        set_decl = HirVarDecl(name="values", type_annotation=set_type, initializer=set_literal)
        set_decl.resolved_type = set_type

        iter_type = HirUnresolvedType(name="set.iterator")
        iter_type.iterator_metadata.inner = tuple_child
        iter_obj = HirNameRef(name="values")
        iter_obj.resolved_type = set_type
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[iter_obj])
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
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[set_decl, iter_decl, loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        handle = next(item for item in mir.functions if item.name == "handle")
        set_get = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.SET_ELEM_ADDR
        )
        value_load = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%set_iter_value")
        )
        item_addr = next(local for local in handle.locals if local.name == "%item_addr")
        item_body_load = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LOAD
            and instr.dest is not None
            and instr.dest.name.startswith("%load")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
            and instr.dest.callable_storage_abi.describe() == "tuple(tuple(callable(clean)))"
        )

        self.assertEqual(
            set_get.rhs.value["callable_storage_abi"].describe(),
            "set(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            set_get.dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertEqual(
            value_load.dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertEqual(
            set_get.rhs.value["elem_tuple_elem_tuple_elem_callable_abis"],
            (("clean",),),
        )
        self.assertEqual(value_load.dest.tuple_elem_tuple_elem_callable_abis, (("clean",),))
        self.assertEqual(
            item_addr.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )
        self.assertEqual(
            item_body_load.dest.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )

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
        list_child = HirListType(inner=CALLABLE_INT)
        dict_child = HirDictType(key=INT64, value=CALLABLE_INT)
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
        module = HirModule(name="case", declarations=[func])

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

        self.assertEqual(list_item.callable_storage_abi.describe(), "list(callable(clean))")
        self.assertEqual(list_item.list_elem_callable_abi, "clean")
        self.assertEqual(dict_item.callable_storage_abi.describe(), "dict_value(callable(clean))")
        self.assertEqual(dict_item.dict_value_callable_abi, "clean")
        self.assertEqual(tuple_item.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(tuple_item.tuple_elem_callable_abis, ("clean",))
        self.assertIn("list(callable(clean))", {value.callable_storage_abi.describe() for value in elem_addrs})
        self.assertIn("dict_value(callable(clean))", {value.callable_storage_abi.describe() for value in elem_addrs})
        self.assertIn("tuple(callable(clean))", {value.callable_storage_abi.describe() for value in elem_addrs})
        self.assertIn("list(callable(clean))", {value.callable_storage_abi.describe() for value in elem_values})
        self.assertIn("dict_value(callable(clean))", {value.callable_storage_abi.describe() for value in elem_values})
        self.assertIn("tuple(callable(clean))", {value.callable_storage_abi.describe() for value in elem_values})

    def test_saved_tuple_iterator_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[tuple_child, tuple_child])

        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = tuple_type
        iter_type = HirUnresolvedType(name="tuple.iterator")
        iter_type.iterator_metadata.elements = tuple(tuple_type.elements)
        iter_type.iterator_metadata.value_type = tuple_child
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
        iter_storage_type = HirUnresolvedType(name="tuple.iterator.storage")
        iter_storage_type.iterator_metadata.elements = tuple(tuple_type.elements)
        abi = clean_callable_storage_abi_for_type(tuple_type)
        var = MirVar(name="%it_storage", type=iter_storage_type)
        var.callable_storage_abi = abi
        codegen = LLVMCodeGen("tuple_iterator_recursive_layout")

        llvm_type = str(codegen._llvm_type_for_mir_var(var))

        self.assertIn("i64 (i8*, i64)*", llvm_type)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", llvm_type)

    def test_codegen_array_iterator_type_uses_recursive_storage_metadata(self):
        array_type = HirArrayType(inner=HirTupleType(elements=[CALLABLE_INT]), size=2)
        iter_storage_type = HirUnresolvedType(name="array.iterator.storage")
        iter_storage_type.iterator_metadata.inner = array_type.inner
        iter_storage_type.iterator_metadata.array_size = array_type.size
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
        self.assertEqual(item_slot.tuple_elem_callable_abis, ("clean",))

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
        iter_type = HirUnresolvedType(name="array.iterator")
        iter_type.iterator_metadata.inner = element_type
        iter_type.iterator_metadata.array_size = 2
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
            and getattr(instr.dest, "type", None) is not None
            and getattr(instr.dest.type, "name", None) == "array.iterator.storage"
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
        self.assertEqual(target_slot.tuple_elem_callable_abis, ("clean",))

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
        self.assertEqual(elem_addr.tuple_elem_callable_abis, ("clean",))
        self.assertEqual(elem_value.callable_storage_abi.describe(), "tuple(callable(clean))")
        self.assertEqual(elem_value.tuple_elem_callable_abis, ("clean",))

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
        self.assertEqual(stored_value.tuple_elem_callable_abis, ("clean",))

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
        self.assertEqual(stored_value.tuple_elem_callable_abis, ("clean",))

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
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_child)

        return_values = HirNameRef(name="values")
        return_values.resolved_type = set_type
        make_func = HirFunction(
            name="make",
            params=[HirParam(name="values", type_annotation=set_type)],
            return_type=set_type,
            body=[HirReturn(value=return_values)],
        )

        arg_ref = HirNameRef(name="values")
        arg_ref.resolved_type = set_type
        callee = HirNameRef(name="make")
        callee.resolved_def = make_func
        make_call = HirCall(callee=callee, args=[arg_ref])
        make_call.resolved_func = make_func
        make_call.resolved_type = set_type
        local_decl = HirVarDecl(name="local", type_annotation=set_type, initializer=make_call)
        local_decl.resolved_type = set_type

        local_ref = HirNameRef(name="local")
        local_ref.resolved_type = set_type
        item_ref = HirNameRef(name="item")
        item_ref.resolved_type = tuple_child
        loop = HirFor(target="item", iterable=local_ref, body=[HirExprStmt(expr=item_ref)])

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        handle = HirFunction(
            name="handle",
            params=[HirParam(name="values", type_annotation=set_type)],
            return_type=INT64,
            body=[local_decl, loop, HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[make_func, handle])

        mir = MirLowerer().lower_module(module)
        handle_mir = next(item for item in mir.functions if item.name == "handle")
        call_result = next(
            instr.dest
            for block in handle_mir.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.CALL
            and instr.dest is not None
            and instr.dest.name.startswith("%call")
        )
        set_get = next(
            instr
            for block in handle_mir.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.SET_ELEM_ADDR
        )
        item_addr = next(local for local in handle_mir.locals if local.name == "%item_addr")

        self.assertEqual(
            call_result.callable_storage_abi.describe(),
            "set(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            set_get.rhs.value["callable_storage_abi"].describe(),
            "set(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            item_addr.callable_storage_abi.describe(),
            "tuple(tuple(callable(clean)))",
        )

    def test_function_return_set_literal_proves_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_child)

        func_ref = HirNameRef(name="f")
        func_ref.resolved_type = CALLABLE_INT
        inner_tuple = HirTupleLiteral(elements=[func_ref])
        inner_tuple.resolved_type = HirTupleType(elements=[CALLABLE_INT])
        outer_tuple = HirTupleLiteral(elements=[inner_tuple])
        outer_tuple.resolved_type = tuple_child
        set_literal = HirSetLiteral(elements=[outer_tuple])
        set_literal.resolved_type = set_type
        make_func = HirFunction(
            name="make",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=set_type,
            body=[HirReturn(value=set_literal)],
        )

        callee = HirNameRef(name="make")
        callee.resolved_def = make_func
        arg_ref = HirNameRef(name="f")
        arg_ref.resolved_type = CALLABLE_INT
        make_call = HirCall(callee=callee, args=[arg_ref])
        make_call.resolved_func = make_func
        make_call.resolved_type = set_type

        literal = HirLiteral(value=0, kind="int")
        literal.resolved_type = INT64
        handle = HirFunction(
            name="handle",
            params=[HirParam(name="f", type_annotation=CALLABLE_INT)],
            return_type=INT64,
            body=[HirExprStmt(expr=make_call), HirReturn(value=literal)],
        )
        module = HirModule(name="case", declarations=[make_func, handle])

        mir = MirLowerer().lower_module(module)
        make_mir = next(item for item in mir.functions if item.name == "make")
        handle_mir = next(item for item in mir.functions if item.name == "handle")
        set_new = next(
            instr
            for block in make_mir.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.SET_NEW
        )
        call_result = next(
            instr.dest
            for block in handle_mir.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.CALL
            and instr.dest is not None
            and instr.dest.name.startswith("%call")
        )

        self.assertEqual(
            set_new.rhs.value["callable_storage_abi"].describe(),
            "set(tuple(tuple(callable(clean))))",
        )
        self.assertEqual(
            call_result.callable_storage_abi.describe(),
            "set(tuple(tuple(callable(clean))))",
        )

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
        self.assertEqual(dest.tuple_elem_tuple_elem_callable_abis, (("clean",),))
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
        self.assertEqual(dest.tuple_elem_tuple_elem_callable_abis, (("clean",),))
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
        list_type = HirListType(inner=CALLABLE_INT)
        variant_type = HirVariantType(members=[list_type, INT64])
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("variant_unwrap_list_recursive_metadata")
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
        self.assertEqual(dest.list_elem_callable_abi, "clean")
        self.assertIsNone(getattr(dest, "list_elem_list_elem_callable_abi", None))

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
        list_child = HirListType(inner=CALLABLE_INT)
        tuple_child = HirTupleType(elements=[list_child])
        variant_type = HirVariantType(members=[tuple_child, INT64])

        func_ref = HirNameRef(name="f")
        func_ref.resolved_type = CALLABLE_INT
        list_literal = HirListLiteral(elements=[func_ref])
        list_literal.resolved_type = list_child
        tuple_literal = HirTupleLiteral(elements=[list_literal])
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
        self.assertEqual(member_abis[0].describe(), "tuple(list(callable(clean)))")
        self.assertIsNone(member_abis[1])

    def test_recursive_model_represents_variant_container_callable_storage(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        list_type = HirListType(inner=variant_type)

        abi = clean_callable_storage_abi_for_type(list_type)

        self.assertIsNotNone(abi)
        self.assertEqual(abi.describe(), "list(variant(tuple(list(callable(clean))), none))")

    def test_cleanup_payload_carries_recursive_storage_metadata(self):
        storage_type = self._deep_callable_storage_type()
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
        cleanup = _cleanup_payloads(handle, Opcode.CONTAINER_FREE)[0]
        abi = cleanup.get("callable_storage_abi")

        self.assertIsNotNone(abi)
        self.assertEqual(abi.describe(), "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))")

    def test_cleanup_payload_projects_recursive_list_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        storage_type = HirListType(inner=tuple_child)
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
        cleanup = _cleanup_payloads(handle, Opcode.CONTAINER_FREE)[0]

        self.assertEqual(cleanup["callable_storage_abi"].describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(cleanup["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))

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
        storage_type = HirListType(
            inner=HirTupleType(elements=[HirDictType(key=INT64, value=CALLABLE_INT)])
        )
        param_ref = HirNameRef(name="values")
        param_ref.resolved_type = storage_type
        func = HirFunction(
            name="make",
            params=[HirParam(name="values", type_annotation=storage_type)],
            return_type=storage_type,
            body=[HirReturn(value=param_ref)],
        )
        module = HirModule(name="case", declarations=[func])

        mir = MirLowerer().lower_module(module)
        make = next(item for item in mir.functions if item.name == "make")
        list_copy = next(
            instr
            for block in make.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.LIST_COPY
        )

        self.assertIsNotNone(make.return_callable_storage_abi)
        self.assertEqual(
            make.return_callable_storage_abi.describe(),
            "list(tuple(dict_value(callable(clean))))",
        )
        self.assertEqual(
            list_copy.rhs.value["callable_storage_abi"].describe(),
            "list(tuple(dict_value(callable(clean))))",
        )
        self.assertEqual(list_copy.rhs.value["elem_tuple_elem_dict_value_callable_abis"], ("clean",))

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

    def test_codegen_list_element_layout_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_recursive_layout")

        legacy_layout = str(codegen._llvm_list_elem_type(tuple_type))
        clean_layout = str(codegen._llvm_list_elem_type(tuple_type, callable_storage_abi=abi.children[0]))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_list_array_element_layout_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_type, size=1)
        list_type = HirListType(inner=array_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_array_recursive_layout")

        legacy_layout = str(codegen._llvm_list_elem_type(array_type))
        clean_layout = str(codegen._llvm_list_elem_type(array_type, callable_storage_abi=abi.children[0]))

        self.assertIn("{i8*, i64}", legacy_layout)
        self.assertNotIn("{i8*, i64}", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_dict_value_layout_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        dict_type = HirDictType(key=INT64, value=tuple_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_recursive_layout")

        legacy_layout = str(codegen._llvm_dict_value_type(tuple_type))
        clean_layout = str(codegen._llvm_dict_value_type(tuple_type, callable_storage_abi=abi.children[0]))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_dict_array_value_layout_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        array_type = HirArrayType(inner=tuple_type, size=1)
        dict_type = HirDictType(key=INT64, value=array_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_array_recursive_layout")

        legacy_layout = str(codegen._llvm_dict_value_type(array_type))
        clean_layout = str(codegen._llvm_dict_value_type(array_type, callable_storage_abi=abi.children[0]))

        self.assertIn("{i8*, i64}", legacy_layout)
        self.assertNotIn("{i8*, i64}", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_list_instr_projects_recursive_storage_to_projected_fields(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        list_type = HirListType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_instr_recursive_projection")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        list_var = MirVar(name="%values", type=list_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=tuple_type)
        codegen._bind_mir_var(list_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.create_constant(codegen._int64, 0))

        codegen._emit_list_container_instr(MirInstr(
            opcode=Opcode.LIST_GET_ADDR,
            lhs=MirOperand(kind="var", value=list_var),
            dest=elem_addr,
        ), {
            "elem_type": tuple_type,
            "callable_storage_abi": abi,
            "index": index_var,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIs(elem_addr.callable_storage_abi, abi.children[0])
        self.assertEqual(elem_addr.tuple_elem_callable_abis, ("clean",))
        self.assertIn("i64 (i8*, i64)*", ir)

    def test_codegen_list_element_addr_maps_list_child_metadata_to_element_value(self):
        elem_type = HirListType(inner=CALLABLE_INT)
        list_type = HirListType(inner=elem_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_child_list_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        list_var = MirVar(name="%values", type=list_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=elem_type)
        codegen._bind_mir_var(list_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.create_constant(codegen._int64, 0))

        codegen._emit_list_container_instr(MirInstr(
            opcode=Opcode.LIST_GET_ADDR,
            lhs=MirOperand(kind="var", value=list_var),
            dest=elem_addr,
        ), {
            "elem_type": elem_type,
            "callable_storage_abi": abi,
            "index": index_var,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()

        self.assertIs(elem_addr.callable_storage_abi, abi.children[0])
        self.assertEqual(elem_addr.list_elem_callable_abi, "clean")
        self.assertIsNone(getattr(elem_addr, "list_elem_list_elem_callable_abi", None))

    def test_codegen_dict_instr_projects_recursive_storage_to_projected_fields(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        dict_type = HirDictType(key=INT64, value=tuple_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_instr_recursive_projection")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        dict_var = MirVar(name="%values", type=dict_type)
        key_var = MirVar(name="%key", type=INT64)
        value_addr = MirVar(name="%value_addr", type=tuple_type)
        codegen._bind_mir_var(dict_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        codegen._bind_mir_var(key_var, ll.create_constant(codegen._int64, 0))

        codegen._emit_dict_container_instr(MirInstr(
            opcode=Opcode.DICT_GET_ADDR,
            lhs=MirOperand(kind="var", value=dict_var),
            dest=value_addr,
        ), {
            "key_type": INT64,
            "value_type": tuple_type,
            "callable_storage_abi": abi,
            "key": key_var,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIs(value_addr.callable_storage_abi, abi.children[0])
        self.assertEqual(value_addr.tuple_elem_callable_abis, ("clean",))
        self.assertIn("i64 (i8*, i64)*", ir)

    def test_codegen_dict_result_metadata_uses_recursive_storage_projection(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        dict_type = HirDictType(key=INT64, value=tuple_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_result_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        dict_var = MirVar(name="%values", type=dict_type)

        codegen._emit_dict_container_instr(MirInstr(
            opcode=Opcode.DICT_NEW,
            dest=dict_var,
        ), {
            "key_type": INT64,
            "value_type": tuple_type,
            "callable_storage_abi": abi,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()

        self.assertIs(dict_var.callable_storage_abi, abi)
        self.assertEqual(dict_var.dict_value_tuple_elem_tuple_elem_callable_abis, (("clean",),))

    def test_codegen_dict_remove_value_dtor_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        dict_type = HirDictType(key=INT64, value=tuple_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_remove_recursive_value_dtor")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        dict_var = MirVar(name="%values", type=dict_type)
        key_var = MirVar(name="%key", type=INT64)
        removed = MirVar(name="%removed", type=HirPrimitiveType(kind=PrimitiveKind.BOOL))
        codegen._bind_mir_var(dict_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        codegen._bind_mir_var(key_var, ll.create_constant(codegen._int64, 0))

        codegen._emit_dict_container_instr(MirInstr(
            opcode=Opcode.DICT_REMOVE,
            lhs=MirOperand(kind="var", value=dict_var),
            dest=removed,
        ), {
            "key_type": INT64,
            "value_type": tuple_type,
            "callable_storage_abi": abi,
            "key": key_var,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_dict_value_addr_maps_list_child_metadata_to_value(self):
        value_type = HirListType(inner=CALLABLE_INT)
        dict_type = HirDictType(key=INT64, value=value_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_value_list_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        dict_var = MirVar(name="%values", type=dict_type)
        key_var = MirVar(name="%key", type=INT64)
        value_addr = MirVar(name="%value_addr", type=value_type)
        codegen._bind_mir_var(dict_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        codegen._bind_mir_var(key_var, ll.create_constant(codegen._int64, 0))

        codegen._emit_dict_container_instr(MirInstr(
            opcode=Opcode.DICT_GET_ADDR,
            lhs=MirOperand(kind="var", value=dict_var),
            dest=value_addr,
        ), {
            "key_type": INT64,
            "value_type": value_type,
            "callable_storage_abi": abi,
            "key": key_var,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()

        self.assertIs(value_addr.callable_storage_abi, abi.children[0])
        self.assertEqual(value_addr.list_elem_callable_abi, "clean")
        self.assertIsNone(getattr(value_addr, "list_elem_list_elem_callable_abi", None))

    def test_codegen_set_element_layout_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_recursive_layout")

        legacy_layout = str(codegen._llvm_set_elem_type(tuple_type))
        clean_layout = str(codegen._llvm_set_elem_type(tuple_type, callable_storage_abi=abi.children[0]))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_set_array_element_layout_uses_recursive_storage_metadata(self):
        array_type = HirArrayType(inner=HirTupleType(elements=[CALLABLE_INT]), size=1)
        set_type = HirSetType(inner=array_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_array_recursive_layout")

        legacy_layout = str(codegen._llvm_set_elem_type(array_type))
        clean_layout = str(codegen._llvm_set_elem_type(array_type, callable_storage_abi=abi.children[0]))

        self.assertIn("{i64, {i8*, i64}, i8*}", legacy_layout)
        self.assertNotIn("{i64, {i8*, i64}, i8*}", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

    def test_codegen_set_element_addr_preserves_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_elem_addr_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        set_var = MirVar(name="%values", type=set_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=tuple_type)
        codegen._bind_mir_var(set_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.create_constant(codegen._int64, 0))

        codegen._emit_set_container_instr(MirInstr(
            opcode=Opcode.SET_ELEM_ADDR,
            lhs=MirOperand(kind="var", value=set_var),
            dest=elem_addr,
        ), {
            "elem_type": tuple_type,
            "callable_storage_abi": abi,
            "index": index_var,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIs(elem_addr.callable_storage_abi, abi.children[0])
        self.assertEqual(elem_addr.tuple_elem_tuple_elem_callable_abis, (("clean",),))
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_set_result_metadata_uses_recursive_storage_projection(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_result_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        set_var = MirVar(name="%values", type=set_type)

        codegen._emit_set_container_instr(MirInstr(
            opcode=Opcode.SET_NEW,
            dest=set_var,
        ), {
            "elem_type": tuple_type,
            "callable_storage_abi": abi,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()

        self.assertIs(set_var.callable_storage_abi, abi)
        self.assertEqual(set_var.set_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))

    def test_codegen_set_element_addr_maps_list_child_metadata_to_element_value(self):
        elem_type = HirListType(inner=CALLABLE_INT)
        set_type = HirSetType(inner=elem_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_child_list_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        set_var = MirVar(name="%values", type=set_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=elem_type)
        codegen._bind_mir_var(set_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.create_constant(codegen._int64, 0))

        codegen._emit_set_container_instr(MirInstr(
            opcode=Opcode.SET_ELEM_ADDR,
            lhs=MirOperand(kind="var", value=set_var),
            dest=elem_addr,
        ), {
            "elem_type": elem_type,
            "callable_storage_abi": abi,
            "index": index_var,
        })
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()

        self.assertIs(elem_addr.callable_storage_abi, abi.children[0])
        self.assertEqual(elem_addr.list_elem_callable_abi, "clean")
        self.assertIsNone(getattr(elem_addr, "list_elem_list_elem_callable_abi", None))

    def test_codegen_set_lifecycle_callback_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_recursive_lifecycle")

        _hash_fn, _eq_fn, dtor_fn = codegen._hash_lifecycle_callbacks_for_type(
            tuple_type,
            callable_storage_abi=abi.children[0],
        )
        ir = str(codegen._llvm_module)

        self.assertFalse(codegen._is_constant_value(dtor_fn))
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_set_copy_array_element_uses_recursive_storage_metadata(self):
        array_type = HirArrayType(inner=HirTupleType(elements=[CALLABLE_INT]), size=1)
        set_type = HirSetType(inner=array_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_array_child_retain")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = ll.create_constant(ll.create_pointer_type(codegen._int8), None)

        codegen._emit_set_copy_value(source, set_type, "set_copy", callable_storage_abi=abi.children[0])
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("__cy_array_dtor_", ir)
        self.assertIn("cy_set_create", ir)
        self.assertNotIn("{i64, {i8*, i64}, i8*}", ir)

    def test_codegen_list_set_child_retain_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        list_type = HirListType(inner=set_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_set_child_retain")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = ll.create_constant(ll.create_pointer_type(codegen._int8), None)

        codegen._emit_list_copy_value(source, list_type, "list_copy", callable_storage_abi=abi.children[0])
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_create", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_set_retain_uses_legacy_element_tuple_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        source_var = MirVar(name="%values", type=set_type)
        source_var.set_elem_tuple_elem_tuple_elem_callable_abis = (("clean",),)
        codegen = LLVMCodeGen("set_legacy_tuple_child_retain")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = ll.create_constant(ll.create_pointer_type(codegen._int8), None)

        codegen._retain_set_for_value_boundary(source, set_type, source_var)
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_create", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_set_retain_uses_legacy_element_tuple_list_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        set_type = HirSetType(inner=tuple_type)
        source_var = MirVar(name="%values", type=set_type)
        source_var.set_elem_tuple_elem_list_elem_callable_abis = ("clean",)
        codegen = LLVMCodeGen("set_legacy_tuple_list_child_retain")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = ll.create_constant(ll.create_pointer_type(codegen._int8), None)

        codegen._retain_set_for_value_boundary(source, set_type, source_var)
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_create", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_list_cleanup_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_recursive_cleanup")
        self._declare_cleanup_externs(codegen)

        codegen._cleanup_fn_for_type(list_type, callable_storage_abi=abi)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_dict_cleanup_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        dict_type = HirDictType(key=INT64, value=tuple_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_recursive_cleanup")
        self._declare_cleanup_externs(codegen)

        codegen._cleanup_fn_for_type(dict_type, callable_storage_abi=abi)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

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
        self.assertEqual(dtor_ir.count('invoke void @"__cy_tuple_dtor_'), 3)
        self.assertEqual(dtor_ir.count('_active_unwind"('), 1)

    def test_codegen_cleanup_wrapper_key_prefers_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        list_type = HirListType(inner=tuple_type)
        tuple_abi = clean_callable_storage_abi_for_type(tuple_type)
        list_abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("cleanup_wrapper_key_prefers_recursive_metadata")
        self._declare_cleanup_externs(codegen)

        list_dtor = codegen._cleanup_fn_for_type(list_type, callable_storage_abi=list_abi)
        stale_list_dtor = codegen._cleanup_fn_for_type(
            list_type,
            callable_storage_abi=list_abi,
            tuple_elem_callable_abis=(None,),
        )
        tuple_dtor = codegen._cleanup_fn_for_type(tuple_type, callable_storage_abi=tuple_abi)
        stale_tuple_dtor = codegen._cleanup_fn_for_type(
            tuple_type,
            callable_storage_abi=tuple_abi,
            tuple_elem_callable_abis=(None,),
        )

        self.assertIs(stale_list_dtor, list_dtor)
        self.assertIs(stale_tuple_dtor, tuple_dtor)

    def test_codegen_list_cleanup_uses_legacy_tuple_list_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        list_type = HirListType(inner=tuple_type)
        codegen = LLVMCodeGen("list_legacy_tuple_list_cleanup")
        self._declare_cleanup_externs(codegen)

        codegen._cleanup_fn_for_type(
            list_type,
            tuple_elem_list_elem_callable_abis=("clean",),
        )
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("__cy_callable_clean_dtor_", ir)
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_dict_cleanup_uses_legacy_tuple_list_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        dict_type = HirDictType(key=INT64, value=tuple_type)
        codegen = LLVMCodeGen("dict_legacy_tuple_list_cleanup")
        self._declare_cleanup_externs(codegen)

        codegen._cleanup_fn_for_type(
            dict_type,
            tuple_elem_list_elem_callable_abis=("clean",),
        )
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("__cy_dict_dtor_", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_destroy_uses_member_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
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
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_destroy_derives_member_metadata_from_variant_storage_abi(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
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
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_copy_uses_member_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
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
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_append", ir)
        self.assertIn("cy_alloc", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_mir_variant_return_copy_carries_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        value_ref = HirNameRef(name="value")
        value_ref.resolved_type = variant_type
        func = HirFunction(
            name="handle",
            params=[HirParam(name="value", type_annotation=variant_type)],
            return_type=variant_type,
            body=[HirReturn(value=value_ref)],
        )

        mir = MirLowerer().lower_module(HirModule(name="case", declarations=[func]))
        handle = next(item for item in mir.functions if item.name == "handle")
        variant_copy = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.VARIANT_COPY
        )
        payload_abi = variant_copy.rhs.value.get("callable_storage_abi")

        self.assertIsNotNone(payload_abi)
        self.assertEqual(payload_abi.describe(), "variant(tuple(list(callable(clean))), none)")
        self.assertIsNotNone(variant_copy.dest.callable_storage_abi)
        self.assertEqual(
            variant_copy.dest.callable_storage_abi.describe(),
            "variant(tuple(list(callable(clean))), none)",
        )

    def test_codegen_nested_variant_destroy_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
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
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_free", ir)
        self.assertGreaterEqual(ir.count("variant_destroy_member_0"), 2)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_list_variant_cleanup_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        list_type = HirListType(inner=variant_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_variant_recursive_cleanup")
        self._declare_cleanup_externs(codegen)

        codegen._cleanup_fn_for_type(list_type, callable_storage_abi=abi)
        ir = str(codegen._llvm_module)

        self.assertIn("__cy_dtor_variant_clean_", ir)
        self.assertIn("__cy_callable_clean_dtor_", ir)
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_dict_variant_value_cleanup_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        dict_type = HirDictType(key=INT64, value=variant_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_variant_recursive_cleanup")
        self._declare_cleanup_externs(codegen)

        codegen._cleanup_fn_for_type(dict_type, callable_storage_abi=abi)
        ir = str(codegen._llvm_module)

        self.assertIn("__cy_dtor_variant_clean_", ir)
        self.assertIn("__cy_callable_clean_dtor_", ir)
        self.assertIn("cy_dict_value_ref", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_set_variant_element_cleanup_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        set_type = HirSetType(inner=variant_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_variant_recursive_cleanup")
        self._declare_cleanup_externs(codegen)

        hash_fn, eq_fn, dtor_fn = codegen._hash_lifecycle_callbacks_for_type(
            variant_type,
            callable_storage_abi=abi.children[0],
        )
        ir = str(codegen._llvm_module)

        self.assertIsNotNone(dtor_fn)
        self.assertIn("__cy_dtor_variant_clean_", ir)
        self.assertIn("__cy_callable_clean_dtor_", ir)
        self.assertIn("cy_list_free", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_runtime_lifecycle_wrappers_use_recursive_storage_layout(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        set_type = HirSetType(inner=variant_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("variant_runtime_lifecycle_recursive_layout")
        self._declare_cleanup_externs(codegen)

        codegen._hash_lifecycle_callbacks_for_type(
            variant_type,
            callable_storage_abi=abi.children[0],
        )
        ir = str(codegen._llvm_module)

        self.assertIn("__cy_hash_variant_clean_", ir)
        self.assertIn("__cy_eq_variant_clean_", ir)
        self.assertIn("__cy_dtor_variant_clean_", ir)
        self.assertIn('bitcast i8* %"value" to {i64, [16 x i8]}*', ir)
        self.assertIn('bitcast i8* %"left" to {i64, [16 x i8]}*', ir)
        self.assertIn('bitcast i8* %"raw" to {i64, [16 x i8]}*', ir)
        self.assertIn("{{{i64 (i8*, i64)*, i8*}}}*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_variant_runtime_lifecycle_wrapper_key_includes_member_abi(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=CALLABLE_INT)
        variant_type = HirVariantType(members=[tuple_type, list_type])
        tuple_member_abi = clean_callable_storage_abi_for_type(tuple_type)
        list_member_abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("variant_runtime_lifecycle_wrapper_key")
        self._declare_cleanup_externs(codegen)

        tuple_hash, tuple_eq, tuple_dtor = codegen._hash_lifecycle_callbacks_for_type(
            variant_type,
            callable_storage_abi=CallableStorageAbi.variant((tuple_member_abi, None)),
        )
        list_hash, list_eq, list_dtor = codegen._hash_lifecycle_callbacks_for_type(
            variant_type,
            callable_storage_abi=CallableStorageAbi.variant((None, list_member_abi)),
        )
        same_tuple_hash, same_tuple_eq, same_tuple_dtor = codegen._hash_lifecycle_callbacks_for_type(
            variant_type,
            callable_storage_abi=CallableStorageAbi.variant((tuple_member_abi, None)),
        )

        self.assertIs(tuple_hash, same_tuple_hash)
        self.assertIs(tuple_eq, same_tuple_eq)
        self.assertIs(tuple_dtor, same_tuple_dtor)
        self.assertIsNot(tuple_hash, list_hash)
        self.assertIsNot(tuple_eq, list_eq)
        self.assertIsNot(tuple_dtor, list_dtor)
        self.assertRegex(tuple_hash.name, r"^__cy_hash_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")
        self.assertRegex(tuple_eq.name, r"^__cy_eq_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")
        self.assertRegex(tuple_dtor.name, r"^__cy_dtor_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")
        self.assertRegex(list_hash.name, r"^__cy_hash_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")
        self.assertRegex(list_eq.name, r"^__cy_eq_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")
        self.assertRegex(list_dtor.name, r"^__cy_dtor_variant_clean_[0-9a-f]{16}_.+_[0-9a-f]{16}$")

    def test_codegen_dict_variant_value_copy_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        dict_type = HirDictType(key=INT64, value=variant_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_variant_recursive_copy")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_pointer_type(codegen._int8), [ll.create_pointer_type(codegen._int8)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_dict_copy_value(
            fn.args[0],
            dict_type,
            "dict_variant_copy",
            callable_storage_abi=abi.children[0],
        )
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("cy_dict_value_ref", ir)
        self.assertIn("variant_copy_member_0", ir)
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_append", ir)
        self.assertIn("cy_alloc", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_set_variant_element_copy_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        set_type = HirSetType(inner=variant_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_variant_recursive_copy")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(ll.create_pointer_type(codegen._int8), [ll.create_pointer_type(codegen._int8)])
        fn = ll.create_function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_set_copy_value(
            fn.args[0],
            set_type,
            "set_variant_copy",
            callable_storage_abi=abi.children[0],
        )
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("cy_set_elem_ref", ir)
        self.assertIn("variant_copy_member_0", ir)
        self.assertIn("cy_list_get_ref", ir)
        self.assertIn("cy_list_append", ir)
        self.assertIn("cy_alloc", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_closure_capture_copy_release_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        source = MirVar(name="%values", type=list_type)
        source.callable_storage_abi = abi
        captured = HirVarDecl(name="values", type_annotation=list_type, initializer=None)
        captured.resolved_type = list_type
        func = HirFunction(name="capture_case", params=[], return_type=INT64, body=[])
        func.captured_vars = [captured]
        func.captured_by_ref = []
        codegen = LLVMCodeGen("closure_recursive_capture")
        self._declare_cleanup_externs(codegen)

        metadata = codegen._closure_capture_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func, metadata)
        codegen._closure_capture_copy_fn(func, capture_types, metadata)
        codegen._closure_capture_release_fn(func, capture_types, metadata)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_closure_set_capture_copy_release_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        source = MirVar(name="%values", type=set_type)
        source.callable_storage_abi = abi
        captured = HirVarDecl(name="values", type_annotation=set_type, initializer=None)
        captured.resolved_type = set_type
        func = HirFunction(name="capture_set_case", params=[], return_type=INT64, body=[])
        func.captured_vars = [captured]
        func.captured_by_ref = []
        codegen = LLVMCodeGen("closure_set_recursive_capture")
        self._declare_cleanup_externs(codegen)

        metadata = codegen._closure_capture_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func, metadata)
        codegen._closure_capture_copy_fn(func, capture_types, metadata)
        codegen._closure_capture_release_fn(func, capture_types, metadata)
        ir = str(codegen._llvm_module)

        self.assertIn("cy_set_create", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_closure_tuple_list_capture_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        source = MirVar(name="%values", type=tuple_type)
        source.callable_storage_abi = abi
        captured = HirVarDecl(name="values", type_annotation=tuple_type, initializer=None)
        captured.resolved_type = tuple_type
        func = HirFunction(name="capture_tuple_list_case", params=[], return_type=INT64, body=[])
        func.captured_vars = [captured]
        func.captured_by_ref = []
        codegen = LLVMCodeGen("closure_tuple_list_recursive_capture")
        self._declare_cleanup_externs(codegen)

        metadata = codegen._closure_capture_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func, metadata)
        codegen._closure_capture_copy_fn(func, capture_types, metadata)
        codegen._closure_capture_release_fn(func, capture_types, metadata)
        ir = str(codegen._llvm_module)

        self.assertEqual(metadata.tuple_elem_list_elem_callable_abis, (("clean",),))
        self.assertIn("cy_list_free", ir)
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
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        list_type = HirListType(inner=CALLABLE_INT)
        variant_type = HirVariantType(members=[tuple_type, list_type])
        clean_abi = clean_callable_storage_abi_for_type(variant_type)
        codegen = LLVMCodeGen("closure_lifecycle_layout_key")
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
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        list_type = HirListType(inner=CALLABLE_INT)
        variant_type = HirVariantType(members=[tuple_type, list_type])
        variant_abi = clean_callable_storage_abi_for_type(variant_type)
        codegen = LLVMCodeGen("callable_clean_thunk_capture_layout_key")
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
        set_type = HirSetType(inner=union_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("union_runtime_lifecycle_recursive_layout")
        self._declare_cleanup_externs(codegen)

        codegen._hash_lifecycle_callbacks_for_type(
            union_type,
            callable_storage_abi=abi.children[0],
        )
        ir = str(codegen._llvm_module)

        self.assertIn("__cy_hash_variant_clean_", ir)
        self.assertIn("__cy_eq_variant_clean_", ir)
        self.assertIn("__cy_dtor_variant_clean_", ir)
        self.assertIn('bitcast i8* %"value" to {i64, [16 x i8]}*', ir)
        self.assertIn('bitcast i8* %"left" to {i64, [16 x i8]}*', ir)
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
        kind, name, metadata = lowerer._cleanup_vars[0]
        self.assertEqual(kind, "variant")
        self.assertEqual(name, "value")
        self.assertIsInstance(metadata, AggregateCleanupMetadata)
        self.assertIn(metadata.initialized_flag, function.locals)
        cleanup_type = metadata.value_type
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

    def test_codegen_tuple_copy_list_child_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[HirListType(inner=tuple_child)])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_list_child")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, [llvm_tuple_type]), "copy_probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        codegen._emit_tuple_copy_value(fn.args[0], tuple_type, callable_storage_abi=abi)
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_tuple_copy_prefers_recursive_child_metadata_over_projected_fields(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[HirListType(inner=tuple_child)])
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
            tuple_elem_list_elem_callable_abis=("stale",),
            tuple_elem_tuple_elem_callable_abis=(("stale",),),
            tuple_elem_dict_value_callable_abis=("stale",),
        )
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertTrue(seen_kwargs)
        self.assertIs(seen_kwargs[0]["callable_storage_abi"], abi.children[0])
        self.assertNotIn("list_elem_callable_abi", seen_kwargs[0])
        self.assertNotIn("tuple_elem_callable_abis", seen_kwargs[0])
        self.assertNotIn("dict_value_callable_abi", seen_kwargs[0])
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_slice_cleanup_prefers_recursive_element_metadata_over_projected_fields(self):
        elem_type = HirTupleType(elements=[CALLABLE_INT])
        elem_abi = clean_callable_storage_abi_for_type(elem_type)
        codegen = LLVMCodeGen("slice_cleanup_recursive_child_wins")
        seen_kwargs = []

        def capture_cleanup_fn(hir_type, **kwargs):
            seen_kwargs.append(kwargs)
            return None

        codegen._cleanup_fn_for_type = capture_cleanup_fn

        codegen._emit_list_slice_replaced_dtors(
            None,
            None,
            None,
            None,
            False,
            False,
            elem_type,
            callable_storage_abi=elem_abi,
            elem_tuple_elem_callable_abis=("stale",),
        )

        self.assertEqual(len(seen_kwargs), 1)
        self.assertEqual(seen_kwargs[0]["tuple_elem_callable_abis"], ("clean",))

    def test_codegen_container_dtor_prefers_recursive_element_metadata_over_projected_fields(self):
        elem_type = HirTupleType(elements=[CALLABLE_INT])
        cases = [
            (
                "list",
                HirListType(inner=elem_type),
                "elem_tuple_elem_callable_abis",
            ),
            (
                "dict",
                HirDictType(key=INT64, value=elem_type),
                "value_tuple_elem_callable_abis",
            ),
            (
                "set",
                HirSetType(inner=elem_type),
                "elem_tuple_elem_callable_abis",
            ),
        ]
        for name, container_type, expected_key in cases:
            with self.subTest(name=name):
                abi = clean_callable_storage_abi_for_type(container_type)
                codegen = LLVMCodeGen(f"container_dtor_recursive_child_wins_{name}")
                seen_kwargs = []

                def capture_container_free_value(*args, **kwargs):
                    seen_kwargs.append(kwargs)

                codegen._emit_container_free_value = capture_container_free_value

                codegen._container_dtor_for_type(
                    container_type,
                    callable_storage_abi=abi,
                    tuple_elem_callable_abis=("stale",),
                )

                self.assertEqual(len(seen_kwargs), 1)
                self.assertEqual(seen_kwargs[0][expected_key], ("clean",))

    def test_codegen_hash_lifecycle_prefers_recursive_metadata_over_projected_fields(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("hash_lifecycle_recursive_wins")
        seen_kwargs = []

        def capture_cleanup_fn(hir_type, **kwargs):
            seen_kwargs.append(kwargs)
            return ll.create_function(
                codegen._llvm_module,
                ll.create_function_type(codegen._void, [ll.create_pointer_type(codegen._int8)]),
                "captured_tuple_dtor",
            )

        codegen._cleanup_fn_for_type = capture_cleanup_fn

        codegen._hash_lifecycle_callbacks_for_type(
            tuple_type,
            callable_storage_abi=abi,
            tuple_elem_callable_abis=("stale",),
        )

        self.assertEqual(len(seen_kwargs), 1)
        self.assertIs(seen_kwargs[0]["callable_storage_abi"], abi)
        self.assertEqual(seen_kwargs[0]["tuple_elem_callable_abis"], ("clean",))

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
        self.assertEqual(dest.tuple_elem_tuple_elem_callable_abis, (("clean",),))
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_tuple_copy_dict_child_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[HirDictType(key=INT64, value=tuple_child)])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_dict_child")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn = ll.create_function(codegen._llvm_module, ll.create_function_type(codegen._void, [llvm_tuple_type]), "copy_probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        codegen._emit_tuple_copy_value(fn.args[0], tuple_type, callable_storage_abi=abi)
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_tuple_copy_set_child_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[HirSetType(inner=tuple_child)])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_set_child")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn_type = ll.create_function_type(llvm_tuple_type, [llvm_tuple_type])
        fn = ll.create_function(codegen._llvm_module, fn_type, "copy")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)

        copied = codegen._emit_tuple_copy_value(fn.args[0], tuple_type, callable_storage_abi=abi)
        codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_create", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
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

    def test_codegen_store_set_uses_target_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("store_set_target_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%source", type=set_type)
        target = MirVar(name="%target", type=set_type)
        target.callable_storage_abi = abi
        codegen._bind_mir_var(source, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        target_slot = codegen._builder.alloca(ll.create_pointer_type(codegen._int8), name="target")
        codegen._bind_mir_var(target, target_slot)

        codegen._emit_store(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=source),
            rhs=MirOperand(kind="var", value=target),
        ))
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_create", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_store_uses_target_recursive_storage_metadata_for_owned_values(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_child)
        dict_type = HirDictType(key=INT64, value=tuple_child)
        array_type = HirArrayType(inner=tuple_child, size=1)
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        list_abi = clean_callable_storage_abi_for_type(list_type)
        dict_abi = clean_callable_storage_abi_for_type(dict_type)
        array_abi = clean_callable_storage_abi_for_type(array_type)
        tuple_abi = clean_callable_storage_abi_for_type(tuple_type)
        variant_abi = clean_callable_storage_abi_for_type(variant_type)
        seen: list[tuple[str, str | None]] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _emit_list_copy_value(self, list_ptr, list_type, name, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("list", abi.describe() if abi is not None else None))
                return list_ptr

            def _emit_dict_copy_value(self, dict_ptr, dict_type, name, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("dict", abi.describe() if abi is not None else None))
                return dict_ptr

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
            ("list", list_type, list_abi, ll.create_constant(ll.create_pointer_type(codegen._int8), None)),
            ("dict", dict_type, dict_abi, ll.create_constant(ll.create_pointer_type(codegen._int8), None)),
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

        self.assertIn(("list", "tuple(tuple(callable(clean)))"), seen)
        self.assertIn(("dict", "tuple(tuple(callable(clean)))"), seen)
        self.assertIn(("array", "array(tuple(tuple(callable(clean))))"), seen)
        self.assertIn(("tuple", "tuple(callable(clean))"), seen)
        self.assertIn(("variant", "('tuple(callable(clean))', None)"), seen)

    def test_codegen_array_initializer_uses_target_recursive_element_metadata_for_owned_values(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_child)
        dict_type = HirDictType(key=INT64, value=tuple_child)
        set_type = HirSetType(inner=tuple_child)
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        seen: list[tuple[str, str | None]] = []

        class RecordingCodeGen(LLVMCodeGen):
            def _emit_list_copy_value(self, list_ptr, list_type, name, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("list", abi.describe() if abi is not None else None))
                return list_ptr

            def _emit_dict_copy_value(self, dict_ptr, dict_type, name, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("dict", abi.describe() if abi is not None else None))
                return dict_ptr

            def _emit_set_copy_value(self, set_ptr, set_type, name, **kwargs):
                abi = kwargs.get("callable_storage_abi")
                seen.append(("set", abi.describe() if abi is not None else None))
                return set_ptr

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
            ("list", list_type, ll.create_constant(ll.create_pointer_type(codegen._int8), None)),
            ("dict", dict_type, ll.create_constant(ll.create_pointer_type(codegen._int8), None)),
            ("set", set_type, ll.create_constant(ll.create_pointer_type(codegen._int8), None)),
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

        self.assertIn(("list", "tuple(tuple(callable(clean)))"), seen)
        self.assertIn(("dict", "tuple(tuple(callable(clean)))"), seen)
        self.assertIn(("set", "tuple(tuple(callable(clean)))"), seen)
        self.assertIn(("tuple", "tuple(callable(clean))"), seen)
        self.assertIn(("variant", "('tuple(callable(clean))', None)"), seen)

    def test_codegen_set_mutation_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        elem_abi = abi.children[0]
        codegen = LLVMCodeGen("set_mutation_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.create_function_type(codegen._void, [])
        fn = ll.create_function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.create_ir_builder_at(block)
        set_var = MirVar(name="%values", type=set_type)
        value_var = MirVar(name="%item", type=tuple_type)
        codegen._bind_mir_var(set_var, ll.create_constant(ll.create_pointer_type(codegen._int8), None))
        clean_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=elem_abi)
        codegen._bind_mir_var(value_var, ll.create_constant(clean_tuple_type, None))
        meta = {
            "elem_type": tuple_type,
            "callable_storage_abi": abi,
            "value": value_var,
        }

        codegen._emit_set_container_instr(MirInstr(
            opcode=Opcode.SET_ADD,
            lhs=MirOperand(kind="var", value=set_var),
        ), meta)
        codegen._emit_set_container_instr(MirInstr(
            opcode=Opcode.SET_CONTAINS,
            lhs=MirOperand(kind="var", value=set_var),
            dest=MirVar(name="%has_item", type=INT64),
        ), meta)
        codegen._emit_set_container_instr(MirInstr(
            opcode=Opcode.SET_REMOVE,
            lhs=MirOperand(kind="var", value=set_var),
            dest=MirVar(name="%removed", type=INT64),
        ), meta)
        if not codegen._builder.block.is_terminated:
            codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_add", ir)
        self.assertIn("cy_set_contains", ir)
        self.assertIn("cy_set_remove", ir)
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


if __name__ == "__main__":
    unittest.main()
