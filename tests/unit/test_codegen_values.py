import unittest

import llvmlite.binding as llvm
import llvmlite.ir as ll

from cyc.codegen.inline_builtins import InlineBuiltinCodegenMixin
from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.hir.nodes import HirClass, HirPrimitiveType, HirUrefType, HirUnresolvedType, HirVrefType, PrimitiveKind
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode
from cyc.vref_abi import (
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
)


class InlineConversionCodegen(InlineBuiltinCodegenMixin):
    def __init__(self):
        self._llvm_module = ll.Module(name="inline_conversion_codegen")
        self._builder = None


class CodegenValueTests(unittest.TestCase):
    def test_empty_vref_witness_lookup_index_is_internal(self):
        func = MirFunction(name="main", return_type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        entry = func.new_block("entry")
        entry.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="const", value=0, type=func.return_type),
        )

        ir = LLVMCodeGen("value_codegen").generate_ir(MirModule(name="value_codegen", functions=[func]))

        self.assertIn(f'@"{VREF_WITNESS_LOOKUP_INDEX_SYMBOL}" = internal constant', ir)
        self.assertIn(f'@"{VREF_WITNESS_LOOKUP_COUNT_SYMBOL}" = internal constant i64 0', ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_inline_primitive_conversion_float_to_unsigned_uses_saturating_target_signedness(self):
        codegen = InlineConversionCodegen()
        fn = ll.Function(
            codegen._llvm_module,
            ll.FunctionType(ll.IntType(64), [ll.DoubleType()]),
            "convert_float_to_uint64",
        )
        block = fn.append_basic_block("entry")
        codegen._builder = ll.IRBuilder(block)
        value = codegen._emit_inline_primitive_conversion(
            fn.args[0],
            ll.IntType(64),
            source_unsigned=False,
            target_unsigned=True,
        )
        codegen._builder.ret(value)

        ir = str(codegen._llvm_module)

        self.assertIn('define i64 @"convert_float_to_uint64"', ir)
        self.assertIn("llvm.fptoui.sat.i64.f64", ir)
        self.assertNotIn("llvm.fptosi.sat.i64.f64", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_inline_float_to_integer_saturating_intrinsics_cover_widths_and_float_types(self):
        cases = [
            ("f32", ll.FloatType()),
            ("f64", ll.DoubleType()),
        ]

        for float_suffix, source_type in cases:
            for width in (8, 16, 32, 64):
                for target_unsigned, op_suffix in ((False, "s"), (True, "u")):
                    with self.subTest(float_suffix=float_suffix, width=width, unsigned=target_unsigned):
                        codegen = InlineConversionCodegen()
                        target_type = ll.IntType(width)
                        fn = ll.Function(
                            codegen._llvm_module,
                            ll.FunctionType(target_type, [source_type]),
                            f"convert_{float_suffix}_{'u' if target_unsigned else 'i'}{width}",
                        )
                        block = fn.append_basic_block("entry")
                        codegen._builder = ll.IRBuilder(block)
                        value = codegen._emit_inline_primitive_conversion(
                            fn.args[0],
                            target_type,
                            source_unsigned=False,
                            target_unsigned=target_unsigned,
                        )
                        codegen._builder.ret(value)

                        ir = str(codegen._llvm_module)
                        expected = f"llvm.fpto{op_suffix}i.sat.i{width}.{float_suffix}"
                        unexpected = f"llvm.fpto{'s' if target_unsigned else 'u'}i.sat.i{width}.{float_suffix}"
                        self.assertIn(expected, ir)
                        self.assertNotIn(unexpected, ir)
                        parsed = llvm.parse_assembly(ir)
                        parsed.verify()

    def test_float_to_unsigned_return_uses_saturating_fptoui(self):
        float64_type = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        uint64_type = HirPrimitiveType(kind=PrimitiveKind.UINT64)

        func = MirFunction(name="convert", return_type=uint64_type)
        value = MirVar(name="%value", type=float64_type)
        entry = func.new_block("entry")
        entry.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=value,
            lhs=MirOperand(kind="const", value=3.0, type=float64_type),
            rhs=MirOperand(kind="const", value=0.0, type=float64_type),
        ))
        entry.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=value),
        )

        ir = LLVMCodeGen("value_codegen").generate_ir(MirModule(name="value_codegen", functions=[func]))

        self.assertIn("llvm.fptoui.sat.i64.f64", ir)
        self.assertNotIn("llvm.fptosi.sat.i64.f64", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_float_to_unsigned_store_uses_saturating_fptoui(self):
        float64_type = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        uint64_type = HirPrimitiveType(kind=PrimitiveKind.UINT64)

        func = MirFunction(name="convert", return_type=uint64_type)
        value = MirVar(name="%value", type=float64_type)
        slot = MirVar(name="%slot", type=uint64_type)
        loaded = MirVar(name="%loaded", type=uint64_type)
        entry = func.new_block("entry")
        entry.instructions.extend([
            MirInstr(opcode=Opcode.ALLOCA, dest=slot),
            MirInstr(
                opcode=Opcode.ADD,
                dest=value,
                lhs=MirOperand(kind="const", value=3.0, type=float64_type),
                rhs=MirOperand(kind="const", value=0.0, type=float64_type),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            ),
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded,
                lhs=MirOperand(kind="var", value=slot),
            ),
        ])
        entry.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=loaded),
        )

        ir = LLVMCodeGen("value_codegen").generate_ir(MirModule(name="value_codegen", functions=[func]))

        self.assertIn("llvm.fptoui.sat.i64.f64", ir)
        self.assertNotIn("llvm.fptosi.sat.i64.f64", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_float_to_unsigned_bitcast_uses_saturating_fptoui(self):
        float64_type = HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        uint64_type = HirPrimitiveType(kind=PrimitiveKind.UINT64)

        func = MirFunction(name="convert", return_type=uint64_type)
        value = MirVar(name="%value", type=float64_type)
        casted = MirVar(name="%casted", type=uint64_type)
        entry = func.new_block("entry")
        entry.instructions.extend([
            MirInstr(
                opcode=Opcode.ADD,
                dest=value,
                lhs=MirOperand(kind="const", value=3.0, type=float64_type),
                rhs=MirOperand(kind="const", value=0.0, type=float64_type),
            ),
            MirInstr(
                opcode=Opcode.BITCAST,
                dest=casted,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="const", value=uint64_type),
            ),
        ])
        entry.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=casted),
        )

        ir = LLVMCodeGen("value_codegen").generate_ir(MirModule(name="value_codegen", functions=[func]))

        self.assertIn("llvm.fptoui.sat.i64.f64", ir)
        self.assertNotIn("llvm.fptosi.sat.i64.f64", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_type_object_owned_result_destroy_opcode_calls_runtime_helper(self):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        owned_result_type = HirUnresolvedType("__cy_type_object_owned_result")

        func = MirFunction(name="cleanup_owned_result", return_type=int64_type)
        result_slot = MirVar(name="%owned_result_addr", type=owned_result_type)
        entry = func.new_block("entry")
        entry.instructions.extend([
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot),
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_DESTROY,
                lhs=MirOperand(kind="var", value=result_slot),
            ),
        ])
        entry.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=0))

        ir = LLVMCodeGen("owned_result_codegen").generate_ir(MirModule(name="owned_result_codegen", functions=[func]))

        self.assertIn('declare void @"cy_type_object_owned_result_destroy"', ir)
        self.assertIn('call void @"cy_type_object_owned_result_destroy"', ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_type_object_result_layout_lookup_scans_layout_index(self):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        codegen = LLVMCodeGen("owned_result_codegen")
        descriptor_type = codegen._type_object_result_layout_descriptor_type
        descriptor_ptr_type = ll.PointerType(descriptor_type)
        null_drop = ll.Constant(ll.PointerType(codegen._int8), None)

        first = ll.GlobalVariable(codegen._llvm_module, descriptor_type, name="layout_first")
        first.linkage = "internal"
        first.global_constant = True
        first.initializer = ll.Constant(descriptor_type, [
            ll.Constant(codegen._int64, 1),
            ll.Constant(codegen._int64, 111),
            ll.Constant(codegen._int64, 8),
            ll.Constant(codegen._int64, 8),
            null_drop,
        ])
        second = ll.GlobalVariable(codegen._llvm_module, descriptor_type, name="layout_second")
        second.linkage = "internal"
        second.global_constant = True
        second.initializer = ll.Constant(descriptor_type, [
            ll.Constant(codegen._int64, 1),
            ll.Constant(codegen._int64, 222),
            ll.Constant(codegen._int64, 16),
            ll.Constant(codegen._int64, 8),
            null_drop,
        ])

        index_type = ll.ArrayType(descriptor_ptr_type, 2)
        index = ll.GlobalVariable(codegen._llvm_module, index_type, name=TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL)
        index.linkage = "internal"
        index.global_constant = True
        index.initializer = ll.Constant(index_type, [first, second])
        count = ll.GlobalVariable(codegen._llvm_module, codegen._int64, name=TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL)
        count.linkage = "internal"
        count.global_constant = True
        count.initializer = ll.Constant(codegen._int64, 2)

        layout = MirVar(name="%layout", type=HirUrefType())
        func = MirFunction(name="find_layout", return_type=int64_type)
        entry = func.new_block("entry")
        entry.instructions.append(MirInstr(
            opcode=Opcode.TYPE_OBJECT_RESULT_LAYOUT_LOOKUP,
            dest=layout,
            lhs=MirOperand(kind="const", value=222, type=int64_type),
        ))
        entry.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=0))

        ir = codegen.generate_ir(MirModule(name="owned_result_codegen", functions=[func]))

        self.assertIn("@\"__cy_type_object_result_layouts\"", ir)
        self.assertIn("type_object_result_layout_actual_type_id", ir)
        self.assertIn("type_object_result_layout_match", ir)
        self.assertIn("call void @\"cy_panic_null_ref\"()", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_type_object_owned_result_field_opcode_extracts_header_fields(self):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        owned_result_type = HirUnresolvedType("__cy_type_object_owned_result")
        uref_type = HirUrefType()

        func = MirFunction(name="read_owned_result_header", return_type=int64_type)
        result_slot = MirVar(name="%owned_result_addr", type=owned_result_type)
        type_id = MirVar(name="%actual_type_id", type=int64_type)
        data = MirVar(name="%data", type=uref_type)
        layout = MirVar(name="%layout", type=uref_type)
        entry = func.new_block("entry")
        entry.instructions.extend([
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot),
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_FIELD,
                dest=type_id,
                lhs=MirOperand(kind="var", value=result_slot),
                rhs=MirOperand(kind="const", value="actual_type_id"),
            ),
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_FIELD,
                dest=data,
                lhs=MirOperand(kind="var", value=result_slot),
                rhs=MirOperand(kind="const", value="data"),
            ),
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_FIELD,
                dest=layout,
                lhs=MirOperand(kind="var", value=result_slot),
                rhs=MirOperand(kind="const", value="layout"),
            ),
        ])
        entry.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=type_id),
        )

        ir = LLVMCodeGen("owned_result_codegen").generate_ir(MirModule(name="owned_result_codegen", functions=[func]))

        self.assertIn("type_object_owned_result_actual_type_id_ptr", ir)
        self.assertIn("type_object_owned_result_data_ptr", ir)
        self.assertIn("type_object_owned_result_layout_ptr", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_type_object_owned_result_vref_opcode_builds_view_from_header(self):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        owned_result_type = HirUnresolvedType("__cy_type_object_owned_result")
        target_type = HirUnresolvedType("Target")
        vref_type = HirVrefType(inner=target_type)

        func = MirFunction(name="owned_result_as_vref", return_type=int64_type)
        result_slot = MirVar(name="%owned_result_addr", type=owned_result_type)
        view = MirVar(name="%view", type=vref_type)
        entry = func.new_block("entry")
        entry.instructions.extend([
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot),
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_VREF,
                dest=view,
                lhs=MirOperand(kind="var", value=result_slot),
                rhs=MirOperand(kind="const", value={"target_type": target_type}),
            ),
        ])
        entry.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=0))

        codegen = LLVMCodeGen("owned_result_codegen")
        codegen.set_hir_classes([HirClass("Target"), HirClass("Dog")])
        ir = codegen.generate_ir(MirModule(name="owned_result_codegen", functions=[func]))

        self.assertIn("type_object_owned_result_data_ptr", ir)
        self.assertIn("type_object_owned_result_actual_type_id_ptr", ir)
        self.assertIn("__cy_vref_witness_lookup_entries", ir)
        self.assertIn("vref_witness_lookup_target_match", ir)
        self.assertIn("vref_witness_lookup_actual_match", ir)
        self.assertIn("__cy_vtable_Dog_as_Target", ir)
        self.assertIn("bad_type_object_owned_result_vref", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_type_object_constructor_call_can_return_owned_result(self):
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        owned_result_type = HirUnresolvedType("__cy_type_object_owned_result")
        codegen = LLVMCodeGen("owned_constructor_codegen")

        helper_type = ll.FunctionType(
            ll.VoidType(),
            [
                ll.PointerType(codegen._int64),
                ll.PointerType(codegen._int8),
                codegen._int64,
            ],
        )
        helper = ll.Function(codegen._llvm_module, helper_type, name="owned_ctor_helper")

        entry_type = codegen._type_object_constructor_entry_type
        entries_type = ll.ArrayType(entry_type, 1)
        entries = ll.GlobalVariable(codegen._llvm_module, entries_type, name="owned_ctor_entries")
        entries.linkage = "internal"
        entries.global_constant = True
        entries.initializer = ll.Constant(entries_type, [
            ll.Constant(entry_type, [
                ll.Constant(codegen._int64, 222),
                ll.Constant(codegen._int64, 0),
                helper.bitcast(ll.PointerType(codegen._int8)),
            ]),
        ])

        table = ll.GlobalVariable(
            codegen._llvm_module,
            codegen._type_object_dispatch_table_descriptor_type,
            name="owned_ctor_table",
        )
        table.linkage = "internal"
        table.global_constant = True
        table.initializer = ll.Constant(codegen._type_object_dispatch_table_descriptor_type, [
            ll.Constant(codegen._int64, TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION),
            ll.Constant(codegen._int64, 0),
            ll.Constant(codegen._int64, 0),
            ll.Constant(codegen._int64, 1),
            entries.bitcast(ll.PointerType(codegen._int8)),
        ])

        descriptor_type = codegen._type_object_result_layout_descriptor_type
        descriptor_ptr_type = ll.PointerType(descriptor_type)
        layout = ll.GlobalVariable(codegen._llvm_module, descriptor_type, name="owned_ctor_layout")
        layout.linkage = "internal"
        layout.global_constant = True
        layout.initializer = ll.Constant(descriptor_type, [
            ll.Constant(codegen._int64, 1),
            ll.Constant(codegen._int64, 222),
            ll.Constant(codegen._int64, 8),
            ll.Constant(codegen._int64, 8),
            ll.Constant(ll.PointerType(codegen._int8), None),
        ])
        index_type = ll.ArrayType(descriptor_ptr_type, 1)
        index = ll.GlobalVariable(codegen._llvm_module, index_type, name=TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL)
        index.linkage = "internal"
        index.global_constant = True
        index.initializer = ll.Constant(index_type, [layout])
        count = ll.GlobalVariable(codegen._llvm_module, codegen._int64, name=TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL)
        count.linkage = "internal"
        count.global_constant = True
        count.initializer = ll.Constant(codegen._int64, 1)

        result = MirVar(name="%owned_result", type=owned_result_type)
        func = MirFunction(name="construct_owned_result", return_type=int64_type)
        entry = func.new_block("entry")
        entry.instructions.append(MirInstr(
            opcode=Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL,
            dest=result,
            lhs=MirOperand(kind="const", value=222, type=int64_type),
            rhs=MirOperand(kind="const", value={
                "table_symbol": "owned_ctor_table",
                "result_kind": "owned",
                "args": [],
                "arg_types": [],
            }),
        ))
        entry.terminator = MirInstr(opcode=Opcode.RET, lhs=MirOperand(kind="const", value=0))

        ir = codegen.generate_ir(MirModule(name="owned_constructor_codegen", functions=[func]))

        self.assertIn('declare i8* @"cy_type_object_owned_result_alloc"', ir)
        self.assertIn("type_object_result_layout_actual_type_id", ir)
        self.assertIn("type_object_owned_ctor_data", ir)
        self.assertIn("type_object_owned_ctor_scratch_tag", ir)
        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertNotIn("type_object_ctor_variant_data", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()


if __name__ == "__main__":
    unittest.main()
