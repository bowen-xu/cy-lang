import unittest

import llvmlite.binding as llvm
import llvmlite.ir as ll

from cyc.codegen.inline_builtins import InlineBuiltinCodegenMixin
from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode


class InlineConversionCodegen(InlineBuiltinCodegenMixin):
    def __init__(self):
        self._llvm_module = ll.Module(name="inline_conversion_codegen")
        self._builder = None


class CodegenValueTests(unittest.TestCase):
    def test_inline_primitive_conversion_float_to_unsigned_uses_target_signedness(self):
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
        self.assertIn("fptoui double", ir)
        self.assertNotIn("fptosi double", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_float_to_unsigned_return_uses_fptoui(self):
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

        self.assertIn("fptoui double", ir)
        self.assertNotIn("fptosi double", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_float_to_unsigned_store_uses_fptoui(self):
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

        self.assertIn("fptoui double", ir)
        self.assertNotIn("fptosi double", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()

    def test_float_to_unsigned_bitcast_uses_fptoui(self):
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

        self.assertIn("fptoui double", ir)
        self.assertNotIn("fptosi double", ir)
        parsed = llvm.parse_assembly(ir)
        parsed.verify()


if __name__ == "__main__":
    unittest.main()
