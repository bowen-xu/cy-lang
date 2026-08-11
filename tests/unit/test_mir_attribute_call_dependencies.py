"""MIR attribute-call feature 的依赖边界与代表性 lowering 测试。"""

# 结构测试需要直接核对 lowerer 内部钩子的定义模块。
# pyright: reportPrivateUsage=false

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, Literal, cast, final, overload, override

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirExpression,
    HirLiteral,
    HirPrimitiveType,
    HirType,
    PrimitiveKind,
)
from cyc.mir import attribute_call_contract
from cyc.mir.attribute_call_contract import (
    AttributeCallResult,
    mir_hir_type,
)
from cyc.mir.attribute_call_host import AttributeCallLoweringContext
from cyc.mir.attribute_call_vref_primitive import (
    AttributeCallVrefAndPrimitiveLoweringMixin,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirVar, Opcode
from cyc.mir.lower import MirLowerer
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_ATTRIBUTE_CALL_FACADE: Final[str] = "cyc.mir.call_attr"
_ATTRIBUTE_CALL_FACADE_PATH: Final[Path] = _ROOT / "cyc" / "mir" / "call_attr.py"
_ATTRIBUTE_CALL_MODULES: Final[frozenset[str]] = frozenset(
    {
        "cyc.mir.attribute_call_arguments",
        "cyc.mir.attribute_call_collections",
        "cyc.mir.attribute_call_contract",
        "cyc.mir.attribute_call_dispatch",
        "cyc.mir.attribute_call_host",
        "cyc.mir.attribute_call_vref_primitive",
        _ATTRIBUTE_CALL_FACADE,
    }
)
_FRAGMENT_CONTRACTS: Final[frozenset[str]] = frozenset(
    {
        "AttributeCallArgumentsAndReceiverLoweringMixin",
        "AttributeCallCollectionAndClassLoweringMixin",
        "AttributeCallDispatchAndStaticLoweringMixin",
        "AttributeCallVrefAndPrimitiveLoweringMixin",
    }
)


@final
class _PrimitiveCallProbe(AttributeCallVrefAndPrimitiveLoweringMixin):
    def __init__(self) -> None:
        self._current_func: MirFunction = MirFunction(name="probe")
        self._current_block: MirBasicBlock = self._current_func.new_block("entry")
        self.lowered_values: list[MirVar] = []

    @overload
    def _canonical_type(self, typ: None) -> None: ...

    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...

    @override
    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        return typ

    @override
    def _primitive_method_target(
        self,
        obj_type: HirType | None,
        method_name: str,
    ) -> str | None | Literal[False]:
        _ = obj_type, method_name
        return None

    @override
    def _lower_expr(
        self,
        expression: HirExpression,
    ) -> tuple[MirVar, HirType | None]:
        value = MirVar(
            name=f"%input{len(self.lowered_values)}",
            type=expression.resolved_type,
        )
        self.lowered_values.append(value)
        return value, expression.resolved_type

    def lower_primitive_call(
        self,
        expression: HirCall,
        receiver: HirExpression,
        method_name: str,
    ) -> AttributeCallResult:
        """降低一个 primitive call 并收窄可选结果。

        Args:
            expression: 待降低的 HIR 调用。
            receiver: primitive receiver 表达式。
            method_name: 已解析的内建方法名。

        Returns:
            指令结果变量与静态类型。
        """

        lowered = self._lower_primitive_method_call(
            expression,
            receiver,
            method_name,
        )
        if lowered is None:
            raise AssertionError("expected primitive call to be lowered")
        return lowered

    def last_instruction(self) -> MirInstr:
        """返回探针最后生成的 MIR 指令。

        Returns:
            当前 basic block 的最后一条指令。
        """

        return self._current_block.instructions[-1]


class MirAttributeCallDependencyTests(unittest.TestCase):
    """验证 attribute-call facade、metadata 与 fragment 保持单向依赖。"""

    def test_attribute_call_facade_is_not_in_an_import_scc(self) -> None:
        result = audit_compiler_dependencies(_ROOT)
        facade_sccs = tuple(
            scc for scc in result.sccs if _ATTRIBUTE_CALL_FACADE in scc.members
        )

        self.assertEqual((), facade_sccs)

    def test_facade_imports_public_responsibility_modules_and_mixins(self) -> None:
        tree = ast.parse(
            _ATTRIBUTE_CALL_FACADE_PATH.read_text(encoding="utf-8"),
            filename=str(_ATTRIBUTE_CALL_FACADE_PATH),
        )
        imports = tuple(
            (node.module, imported.name)
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("cyc.mir.attribute_call_")
            for imported in node.names
        )

        self.assertEqual(_FRAGMENT_CONTRACTS, frozenset(name for _, name in imports))
        self.assertFalse(
            tuple(
                (module, name)
                for module, name in imports
                if module.rsplit(".", maxsplit=1)[-1].startswith("_")
                or name.startswith("_")
            )
        )

    def test_runtime_context_does_not_shadow_lowerer_capabilities(self) -> None:
        self.assertNotIn(
            "AttributeCallLoweringContext",
            attribute_call_contract.__all__,
        )
        self.assertNotIn("_canonical_type", AttributeCallLoweringContext.__dict__)
        self.assertIn(AttributeCallLoweringContext, MirLowerer.__mro__)
        self.assertEqual("cyc.mir.type_helpers", MirLowerer._canonical_type.__module__)
        self.assertEqual(
            "cyc.mir.attribute_call_dispatch",
            MirLowerer._lower_attr_call_expr.__module__,
        )

    def test_attribute_call_family_has_no_python_standard_findings(self) -> None:
        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _ATTRIBUTE_CALL_MODULES
        }

        self.assertEqual({}, findings)

    def test_captured_lvalue_marker_is_isolated_to_direct_call_lowering(self) -> None:
        marker_modules: set[str] = set()
        for path in (_ROOT / "cyc").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            if any(
                isinstance(node, ast.Attribute) and node.attr == "_pass_lvalue_addr"
                for node in ast.walk(tree)
            ):
                marker_modules.add(
                    ".".join(path.relative_to(_ROOT).with_suffix("").parts)
                )

        self.assertEqual({"cyc.mir.expression_calls"}, marker_modules)

    def test_runtime_and_exception_gates_scan_public_fragments(self) -> None:
        gate_sources = (_ROOT / "tools" / "_compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        runtime_gate = (
            _ROOT / "tools" / "compiler_runtime_optimization_gate.py"
        ).read_text(encoding="utf-8")
        exception_scanner = (
            _ROOT / "tools" / "_exception_abi_audit_scanning.py"
        ).read_text(encoding="utf-8")

        self.assertIn('"attribute_call_*.py"', gate_sources)
        self.assertIn('glob("attribute_call_*.py")', runtime_gate)
        self.assertIn('startswith("cyc/mir/attribute_call_")', exception_scanner)
        self.assertNotIn("_attribute_call_lowering_", gate_sources + runtime_gate)

    def test_string_byte_slice_emits_typed_payload(self) -> None:
        string_type = HirPrimitiveType(kind=PrimitiveKind.STR)
        integer_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        receiver = HirLiteral(value="abc", kind="str")
        receiver.resolved_type = string_type
        start = HirLiteral(value=0, kind="int")
        start.resolved_type = integer_type
        stop = HirLiteral(value=2, kind="int")
        stop.resolved_type = integer_type
        expression = HirCall(
            callee=HirAttr(obj=receiver, name="byte_slice"),
            args=[start, stop],
        )
        expression.resolved_type = string_type
        lowerer = _PrimitiveCallProbe()

        result, result_type = lowerer.lower_primitive_call(
            expression,
            receiver,
            "byte_slice",
        )

        self.assertIs(result_type, string_type)
        self.assertIs(mir_hir_type(result), string_type)
        instruction = lowerer.last_instruction()
        self.assertEqual(Opcode.STR_BYTE_SLICE, instruction.opcode)
        rhs = instruction.rhs
        if rhs is None:
            self.fail("STR_BYTE_SLICE requires metadata payload")
        payload = cast(dict[str, MirVar], rhs.value)
        self.assertIs(payload["start"], lowerer.lowered_values[1])
        self.assertIs(payload["stop"], lowerer.lowered_values[2])


if __name__ == "__main__":
    _ = unittest.main()
