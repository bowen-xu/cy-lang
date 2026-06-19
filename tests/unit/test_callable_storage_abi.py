import unittest

import llvmlite.ir as ll

from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.hir.nodes import (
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
    HirVariantConsExpr,
    HirVariantType,
    HirListType,
    HirDictLiteral,
    HirUnresolvedType,
    PrimitiveKind,
    HirNameRef,
    HirVarDecl,
)
from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type
from cyc.mir.callable_storage_abi import legacy_callable_storage_fields_for_abi
from cyc.mir.expr_utils import ExpressionHelperMixin
from cyc.mir.ir import MirFunction, MirGlobalVar, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.lower import MirLowerer


INT64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
CALLABLE_INT = HirFuncType(params=[INT64], return_type=INT64)


class CallableStorageAbiTests(unittest.TestCase):
    def _declare_cleanup_externs(self, codegen: LLVMCodeGen) -> None:
        i8_ptr = ll.PointerType(codegen._int8)
        hash_fn = ll.PointerType(ll.FunctionType(codegen._int64, [i8_ptr]))
        eq_fn = ll.PointerType(ll.FunctionType(codegen._int64, [i8_ptr, i8_ptr]))
        dtor_fn = ll.PointerType(ll.FunctionType(codegen._void, [i8_ptr]))
        externs = {
            "cy_alloc": ll.FunctionType(i8_ptr, [codegen._int64, codegen._int64]),
            "cy_list_create": ll.FunctionType(i8_ptr, [codegen._int64]),
            "cy_list_append": ll.FunctionType(codegen._void, [i8_ptr, i8_ptr]),
            "cy_list_len": ll.FunctionType(codegen._int64, [i8_ptr]),
            "cy_list_get_ref": ll.FunctionType(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_list_free": ll.FunctionType(codegen._void, [i8_ptr]),
            "cy_dict_create": ll.FunctionType(i8_ptr, [codegen._int64, codegen._int64, codegen._int64, hash_fn, eq_fn, dtor_fn]),
            "cy_dict_key_ref": ll.FunctionType(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_dict_len": ll.FunctionType(codegen._int64, [i8_ptr]),
            "cy_dict_value_ref": ll.FunctionType(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_dict_set": ll.FunctionType(codegen._void, [i8_ptr, i8_ptr, i8_ptr]),
            "cy_dict_free": ll.FunctionType(codegen._void, [i8_ptr]),
            "cy_set_create": ll.FunctionType(i8_ptr, [codegen._int64, codegen._int64, hash_fn, eq_fn, dtor_fn]),
            "cy_set_add": ll.FunctionType(codegen._void, [i8_ptr, i8_ptr]),
            "cy_set_contains": ll.FunctionType(codegen._int64, [i8_ptr, i8_ptr]),
            "cy_set_len": ll.FunctionType(codegen._int64, [i8_ptr]),
            "cy_set_elem_ref": ll.FunctionType(i8_ptr, [i8_ptr, codegen._int64]),
            "cy_set_remove": ll.FunctionType(codegen._int64, [i8_ptr, i8_ptr]),
            "cy_set_free": ll.FunctionType(codegen._void, [i8_ptr]),
        }
        for name, fn_type in externs.items():
            if name not in codegen._llvm_module.globals:
                ll.Function(codegen._llvm_module, fn_type, name)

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

    def test_model_ignores_types_without_callable_storage(self):
        typ = HirListType(inner=HirTupleType(elements=[INT64]))

        self.assertIsNone(clean_callable_storage_abi_for_type(typ))

    def test_recursive_model_projects_representable_legacy_fields(self):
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

        fields = legacy_callable_storage_fields_for_abi(abi)

        self.assertEqual(fields["value_tuple_elem_dict_value_callable_abis"], ("clean", None))
        self.assertEqual(fields["value_tuple_elem_tuple_elem_callable_abis"], (None, ("clean",)))

    def test_recursive_model_projects_ref_callable_legacy_fields(self):
        ref_callable = HirRefType(inner=CALLABLE_INT)
        cref_callable = HirCrefType(inner=CALLABLE_INT)

        list_fields = legacy_callable_storage_fields_for_abi(
            clean_callable_storage_abi_for_type(HirListType(inner=ref_callable))
        )
        dict_fields = legacy_callable_storage_fields_for_abi(
            clean_callable_storage_abi_for_type(HirDictType(key=INT64, value=cref_callable))
        )
        tuple_fields = legacy_callable_storage_fields_for_abi(
            clean_callable_storage_abi_for_type(HirTupleType(elements=[ref_callable, INT64, cref_callable]))
        )

        self.assertEqual(list_fields["elem_ref_inner_callable_abi"], "clean")
        self.assertEqual(dict_fields["value_ref_inner_callable_abi"], "clean")
        self.assertEqual(tuple_fields["tuple_elem_ref_inner_callable_abis"], ("clean", None, "clean"))

    def test_recursive_model_projects_set_child_legacy_fields(self):
        typ = HirSetType(inner=HirTupleType(elements=[CALLABLE_INT]))

        abi = clean_callable_storage_abi_for_type(typ)
        fields = legacy_callable_storage_fields_for_abi(abi)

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

    def test_copy_callable_storage_metadata_copies_recursive_and_legacy_fields(self):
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
        source.list_elem_tuple_elem_dict_value_callable_abis = ("legacy",)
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
        source.dict_value_tuple_elem_dict_value_callable_abis = ("legacy",)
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
        source.set_elem_tuple_elem_tuple_elem_callable_abis = (("legacy",),)
        source.set_elem_list_elem_callable_abi = "fallback"

        fields = MirLowerer()._project_set_element_callable_metadata(source, abi)

        self.assertEqual(fields["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))
        self.assertEqual(fields["elem_list_elem_callable_abi"], "fallback")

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
        cls._direct_field_types = {"values": storage_type}
        cls._field_types = {"values": storage_type}
        module = HirModule(name="case", declarations=[cls])

        mir = MirLowerer().lower_module(module)
        field_storage_abis = getattr(cls, "_clean_callable_field_storage_abis", {})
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

    def test_class_field_legacy_maps_are_projected_from_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        fields = {
            "callback": CALLABLE_INT,
            "pair": tuple_type,
            "funcs": HirListType(inner=CALLABLE_INT),
            "mapping": HirDictType(key=INT64, value=tuple_type),
        }
        cls = HirClass(name="Box")
        cls._direct_field_types = fields
        cls._field_types = fields
        module = HirModule(name="case", declarations=[cls])

        MirLowerer().lower_module(module)

        self.assertIn("callback", cls._clean_callable_field_names)
        self.assertEqual(cls._clean_callable_tuple_field_abis["pair"], ("clean",))
        self.assertEqual(cls._clean_callable_list_field_abis["funcs"], "clean")
        self.assertEqual(cls._clean_callable_dict_tuple_field_abis["mapping"], ("clean",))
        self.assertEqual(cls._clean_callable_field_storage_abis["funcs"].describe(), "list(callable(clean))")
        self.assertEqual(cls._clean_callable_field_storage_abis["mapping"].describe(), "dict_value(tuple(callable(clean)))")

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
        cls._direct_field_types = {"values": storage_type}
        cls._field_types = {"values": storage_type}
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
        cls._field_types = {"values": storage_type}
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
        cleanup = next(instr for instr in entry.instructions if instr.opcode == Opcode.CONTAINER_FREE)

        self.assertEqual(field_addr.callable_storage_abi.describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(field_addr.list_elem_tuple_elem_tuple_elem_callable_abis, (("clean",),))
        self.assertEqual(cleanup.rhs.value["callable_storage_abi"].describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(cleanup.rhs.value["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))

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
        view_type.key = INT64
        view_type.value = tuple_child
        view_obj = HirNameRef(name="mapping")
        view_obj.resolved_type = dict_type
        values_call = HirCall(callee=HirAttr(obj=view_obj, name="values"), args=[])
        values_call.resolved_type = view_type
        direct_loop = HirFor(target="item", iterable=values_call, body=[])

        saved_view_type = HirUnresolvedType(name="dict.values")
        saved_view_type.key = INT64
        saved_view_type.value = tuple_child
        saved_view_obj = HirNameRef(name="mapping")
        saved_view_obj.resolved_type = dict_type
        saved_values_call = HirCall(callee=HirAttr(obj=saved_view_obj, name="values"), args=[])
        saved_values_call.resolved_type = saved_view_type
        iter_type = HirUnresolvedType(name="dict.values.iterator")
        iter_type.key = INT64
        iter_type.value = tuple_child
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

    def test_saved_list_iterator_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        list_type = HirListType(inner=tuple_child)

        list_literal = HirListLiteral(elements=[])
        list_literal.resolved_type = list_type
        list_decl = HirVarDecl(name="values", type_annotation=list_type, initializer=list_literal)
        list_decl.resolved_type = list_type

        iter_type = HirUnresolvedType(name="list.iterator")
        iter_type.inner = tuple_child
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

    def test_saved_set_iterator_lowering_propagates_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_child)

        set_literal = HirSetLiteral(elements=[])
        set_literal.resolved_type = set_type
        set_decl = HirVarDecl(name="values", type_annotation=set_type, initializer=set_literal)
        set_decl.resolved_type = set_type

        iter_type = HirUnresolvedType(name="set.iterator")
        iter_type.inner = tuple_child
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
        iter_type.elements = list(tuple_type.elements)
        iter_type.value_type = tuple_child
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
        iter_storage_type.elements = list(tuple_type.elements)
        abi = clean_callable_storage_abi_for_type(tuple_type)
        var = MirVar(name="%it_storage", type=iter_storage_type)
        var.callable_storage_abi = abi
        codegen = LLVMCodeGen("tuple_iterator_recursive_layout")

        llvm_type = str(codegen._llvm_type_for_mir_var(var))

        self.assertIn("i64 (i8*, i64)*", llvm_type)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", llvm_type)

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

    def test_codegen_variant_unwrap_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        variant_type = HirVariantType(members=[tuple_child, INT64])
        abi = clean_callable_storage_abi_for_type(tuple_child)
        codegen = LLVMCodeGen("variant_unwrap_recursive_layout")
        fn_type = ll.FunctionType(ll.VoidType(), [codegen._llvm_type(variant_type)])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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
        fn_type = ll.FunctionType(ll.VoidType(), [])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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

    def test_codegen_variant_unwrap_list_member_preserves_recursive_storage_metadata(self):
        list_type = HirListType(inner=CALLABLE_INT)
        variant_type = HirVariantType(members=[list_type, INT64])
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("variant_unwrap_list_recursive_metadata")
        fn_type = ll.FunctionType(ll.VoidType(), [codegen._llvm_type(variant_type)])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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

    def test_tuple_loop_variant_coercion_payload_carries_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[tuple_child, tuple_child])
        variant_type = HirVariantType(members=[tuple_child, INT64])

        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = tuple_type
        loop = HirFor(target="item", iterable=values_ref, body=[])
        target_decl = HirVarDecl(name="item", type_annotation=variant_type, initializer=None)
        target_decl.resolved_type = variant_type
        loop._target_decls = [target_decl]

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
        cleanup = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.VARIANT_DESTROY
        )
        member_abis = cleanup.rhs.value.get("member_callable_storage_abis")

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
        cleanup = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.CONTAINER_FREE
        )
        abi = cleanup.rhs.value.get("callable_storage_abi")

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
        cleanup = next(
            instr
            for block in handle.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.CONTAINER_FREE
        )

        self.assertEqual(cleanup.rhs.value["callable_storage_abi"].describe(), "list(tuple(tuple(callable(clean))))")
        self.assertEqual(cleanup.rhs.value["elem_tuple_elem_tuple_elem_callable_abis"], (("clean",),))

    def test_codegen_tuple_layout_uses_recursive_storage_metadata(self):
        typ = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        abi = clean_callable_storage_abi_for_type(typ)
        codegen = LLVMCodeGen("tuple_recursive_layout")

        legacy_layout = str(codegen._llvm_tuple_type_for_abi(typ))
        clean_layout = str(codegen._llvm_tuple_type_for_abi(typ, callable_storage_abi=abi))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)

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

    def test_codegen_list_instr_projects_recursive_storage_to_legacy_fields(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        list_type = HirListType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_instr_recursive_projection")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        list_var = MirVar(name="%values", type=list_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=tuple_type)
        codegen._bind_mir_var(list_var, ll.Constant(ll.PointerType(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.Constant(codegen._int64, 0))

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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        list_var = MirVar(name="%values", type=list_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=elem_type)
        codegen._bind_mir_var(list_var, ll.Constant(ll.PointerType(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.Constant(codegen._int64, 0))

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

    def test_codegen_dict_instr_projects_recursive_storage_to_legacy_fields(self):
        tuple_type = HirTupleType(elements=[CALLABLE_INT])
        dict_type = HirDictType(key=INT64, value=tuple_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_instr_recursive_projection")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        dict_var = MirVar(name="%values", type=dict_type)
        key_var = MirVar(name="%key", type=INT64)
        value_addr = MirVar(name="%value_addr", type=tuple_type)
        codegen._bind_mir_var(dict_var, ll.Constant(ll.PointerType(codegen._int8), None))
        codegen._bind_mir_var(key_var, ll.Constant(codegen._int64, 0))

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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        dict_var = MirVar(name="%values", type=dict_type)
        key_var = MirVar(name="%key", type=INT64)
        removed = MirVar(name="%removed", type=HirPrimitiveType(kind=PrimitiveKind.BOOL))
        codegen._bind_mir_var(dict_var, ll.Constant(ll.PointerType(codegen._int8), None))
        codegen._bind_mir_var(key_var, ll.Constant(codegen._int64, 0))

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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        dict_var = MirVar(name="%values", type=dict_type)
        key_var = MirVar(name="%key", type=INT64)
        value_addr = MirVar(name="%value_addr", type=value_type)
        codegen._bind_mir_var(dict_var, ll.Constant(ll.PointerType(codegen._int8), None))
        codegen._bind_mir_var(key_var, ll.Constant(codegen._int64, 0))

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

    def test_codegen_set_element_addr_preserves_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("set_elem_addr_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        set_var = MirVar(name="%values", type=set_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=tuple_type)
        codegen._bind_mir_var(set_var, ll.Constant(ll.PointerType(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.Constant(codegen._int64, 0))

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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        set_var = MirVar(name="%values", type=set_type)
        index_var = MirVar(name="%index", type=INT64)
        elem_addr = MirVar(name="%item_addr", type=elem_type)
        codegen._bind_mir_var(set_var, ll.Constant(ll.PointerType(codegen._int8), None))
        codegen._bind_mir_var(index_var, ll.Constant(codegen._int64, 0))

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

        self.assertFalse(isinstance(dtor_fn, ll.Constant))
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_list_set_child_retain_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        list_type = HirListType(inner=set_type)
        abi = clean_callable_storage_abi_for_type(list_type)
        codegen = LLVMCodeGen("list_set_child_retain")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        source = ll.Constant(ll.PointerType(codegen._int8), None)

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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        source = ll.Constant(ll.PointerType(codegen._int8), None)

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
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        source = ll.Constant(ll.PointerType(codegen._int8), None)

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
        fn_type = ll.FunctionType(ll.VoidType(), [])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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
        fn_type = ll.FunctionType(ll.VoidType(), [])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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
        fn_type = ll.FunctionType(codegen._llvm_type(variant_type), [codegen._llvm_type(variant_type)])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)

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

    def test_codegen_nested_variant_destroy_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        inner_variant = HirVariantType(members=[tuple_type, INT64])
        outer_variant = HirVariantType(members=[inner_variant, INT64])
        member_abis = (clean_callable_storage_abi_for_type(inner_variant), None)
        codegen = LLVMCodeGen("nested_variant_destroy_recursive_cleanup")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(ll.VoidType(), [])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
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

    def test_codegen_dict_variant_value_copy_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirListType(inner=CALLABLE_INT)])
        variant_type = HirVariantType(members=[tuple_type, INT64])
        dict_type = HirDictType(key=INT64, value=variant_type)
        abi = clean_callable_storage_abi_for_type(dict_type)
        codegen = LLVMCodeGen("dict_variant_recursive_copy")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(ll.PointerType(codegen._int8), [ll.PointerType(codegen._int8)])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)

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
        fn_type = ll.FunctionType(ll.PointerType(codegen._int8), [ll.PointerType(codegen._int8)])
        fn = ll.Function(codegen._llvm_module, fn_type, name="handle")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)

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

        codegen._record_closure_capture_abi_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func)
        codegen._closure_capture_copy_fn(func, capture_types)
        codegen._closure_capture_release_fn(func, capture_types)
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

        codegen._record_closure_capture_abi_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func)
        codegen._closure_capture_copy_fn(func, capture_types)
        codegen._closure_capture_release_fn(func, capture_types)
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

        codegen._record_closure_capture_abi_metadata(func, [source])
        capture_types = codegen._closure_capture_types(func)
        codegen._closure_capture_copy_fn(func, capture_types)
        codegen._closure_capture_release_fn(func, capture_types)
        ir = str(codegen._llvm_module)

        self.assertEqual(func._capture_tuple_elem_list_elem_callable_abis, (("clean",),))
        self.assertIn("cy_list_free", ir)
        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_tuple_copy_list_child_uses_recursive_storage_metadata(self):
        tuple_child = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        tuple_type = HirTupleType(elements=[HirListType(inner=tuple_child)])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_list_child")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn = ll.Function(codegen._llvm_module, ll.FunctionType(codegen._void, [llvm_tuple_type]), "copy_probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)

        codegen._emit_tuple_copy_value(fn.args[0], tuple_type, callable_storage_abi=abi)
        codegen._builder.ret_void()
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_tuple_copy_result_preserves_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        abi = clean_callable_storage_abi_for_type(tuple_type)
        codegen = LLVMCodeGen("tuple_copy_result_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        llvm_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=abi)
        fn = ll.Function(codegen._llvm_module, ll.FunctionType(codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        source = MirVar(name="%source", type=tuple_type)
        dest = MirVar(name="%dest", type=tuple_type)
        codegen._bind_mir_var(source, ll.Constant(llvm_tuple_type, None))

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
        fn = ll.Function(codegen._llvm_module, ll.FunctionType(codegen._void, [llvm_tuple_type]), "copy_probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)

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
        fn_type = ll.FunctionType(llvm_tuple_type, [llvm_tuple_type])
        fn = ll.Function(codegen._llvm_module, fn_type, "copy")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)

        copied = codegen._emit_tuple_copy_value(fn.args[0], tuple_type, callable_storage_abi=abi)
        codegen._builder.ret(copied)
        ir = str(codegen._llvm_module)

        self.assertIn("i64 (i8*, i64)*", ir)
        self.assertIn("cy_set_create", ir)
        self.assertIn("__cy_tuple_dtor_", ir)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", ir)

    def test_codegen_store_set_uses_target_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        codegen = LLVMCodeGen("store_set_target_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        source = MirVar(name="%source", type=set_type)
        target = MirVar(name="%target", type=set_type)
        target.callable_storage_abi = abi
        codegen._bind_mir_var(source, ll.Constant(ll.PointerType(codegen._int8), None))
        target_slot = codegen._builder.alloca(ll.PointerType(codegen._int8), name="target")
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

    def test_codegen_set_mutation_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])
        set_type = HirSetType(inner=tuple_type)
        abi = clean_callable_storage_abi_for_type(set_type)
        elem_abi = abi.children[0]
        codegen = LLVMCodeGen("set_mutation_recursive_metadata")
        self._declare_cleanup_externs(codegen)
        fn_type = ll.FunctionType(codegen._void, [])
        fn = ll.Function(codegen._llvm_module, fn_type, "probe")
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        set_var = MirVar(name="%values", type=set_type)
        value_var = MirVar(name="%item", type=tuple_type)
        codegen._bind_mir_var(set_var, ll.Constant(ll.PointerType(codegen._int8), None))
        clean_tuple_type = codegen._llvm_tuple_type_for_abi(tuple_type, callable_storage_abi=elem_abi)
        codegen._bind_mir_var(value_var, ll.Constant(clean_tuple_type, None))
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

    def test_codegen_type_object_static_tuple_param_uses_recursive_storage_metadata(self):
        tuple_type = HirTupleType(elements=[HirTupleType(elements=[HirTupleType(elements=[CALLABLE_INT])])])
        codegen = LLVMCodeGen("type_object_tuple_param_recursive")

        legacy_layout = str(codegen._llvm_tuple_type_for_abi(tuple_type))
        clean_layout = str(codegen._llvm_type_object_static_param_type(tuple_type, "clean"))

        self.assertIn("{i64, {i64, {i8*, i64}, i8*}}*", legacy_layout)
        self.assertNotIn("{i64, {i64, {i8*, i64}, i8*}}*", clean_layout)
        self.assertIn("i64 (i8*, i64)*", clean_layout)


if __name__ == "__main__":
    unittest.main()
