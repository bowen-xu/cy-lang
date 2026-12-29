"""On-demand lowering of the standard-library prelude definitions of a module."""

import os
import re
import tempfile
import textwrap
import unittest
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Final
from unittest import mock

from cyc.compiler import compile_file
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import (
    HirFunction,
    HirFuncType,
    HirModule,
    HirPrimitiveType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.eh import (
    MirCatchClause,
    MirCleanupAction,
    MirCleanupKind,
    MirEHRegion,
    MirInvokeTerminator,
    MirLandingPad,
)
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirGlobalVar,
    MirInstr,
    MirModule,
    MirOperand,
    MirTypeObjectConstructorEntry,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessEntry,
    MirTypeObjectStaticWitnessTable,
    MirVar,
    Opcode,
)
from cyc.mir.lower import MirLowerer
from cyc.mir.mir_references import MirReferenceScanner
from cyc.mir.prelude_definition_demand import PreludeDefinitionDemand

_REPO_ROOT: Final[str] = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

_HELLO: Final[str] = """
def main() -> int64:
    print("Hello, Cy!")
    return 0
"""
_STRINGS: Final[str] = """
def main() -> int64:
    s = "hello world"
    if s == "hello world":
        return len(s)
    return -1
"""
_LIST: Final[str] = """
def main() -> int64:
    items = [1, 2, 3]
    items.append(4)
    total = 0
    for item in items:
        total = total + item
    return total + len(items)
"""
_CLASS_VALUES: Final[str] = """
class Point:
    x: int64
    y: int64

    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

    def __hash__(self) -> int64:
        return self.x * 31 + self.y

    def __eq__(self, other: cref[Point]) -> bool:
        return self.x == other.x and self.y == other.y


class Traced:
    def __del__(self):
        print("gone")


def main() -> int64:
    table = {Point(1, 2): 3}
    points = [Point(4, 5)]
    total = table[Point(1, 2)] + points[0].x
    traced = Traced()
    try:
        if total == 0:
            raise ValueError("zero")
    except ValueError:
        total = total + 1
    print(total)
    return 0
"""
# A local function and a destructor body of the prelude: both are nested functions, and the
# module has to keep the order the declaration walk would have given them.
_CLOSURES: Final[str] = """
def make(base: int64) -> callable[[int64], int64]:
    def adder(x: int64) -> int64:
        return x + base

    return adder


def main() -> int64:
    items = [1, 2, 3]
    add = make(3)
    total = add(items[0])
    try:
        if total == 0:
            raise ValueError("zero")
    except ValueError:
        total = total + 1
    return total
"""
# A vref whose actual class is a class of the prelude: codegen fills its witness table with
# the `__len__` of `str`, which it resolves from the HIR class behind the construction.
_VREF_PROTOCOL = """
class Sized(Protocol):
    @interface
    @const
    def __len__(self) -> int64: ...

class OnlyLen:
    n: int64

    def __init__(self, n: int64):
        self.n = n

    @const
    def __len__(self) -> int64:
        return self.n

def read(x: vref[Sized]) -> int64:
    return len(x)

def main() -> int64:
    box = OnlyLen(12)
    s = "hello"
    return read(vref[Sized](box)) + read(vref[Sized](s))
"""
# Programs with the name they take in a subtest.
_PROGRAMS: Final[tuple[tuple[str, str], ...]] = (
    ("hello", _HELLO),
    ("strings", _STRINGS),
    ("list", _LIST),
    ("class values", _CLASS_VALUES),
    ("closures", _CLOSURES),
    ("vref protocol", _VREF_PROTOCOL),
)

_DEFINE: Final[re.Pattern[str]] = re.compile(
    r"^define (?P<head>[^\n]*?)@(?P<name>[A-Za-z0-9_.$-]+)\(", re.MULTILINE
)
_DECLARE: Final[re.Pattern[str]] = re.compile(
    r"^declare [^\n]*?@(?P<name>[A-Za-z0-9_.$-]+)\(", re.MULTILINE
)
_GLOBAL: Final[re.Pattern[str]] = re.compile(
    r"^@(?P<name>[A-Za-z0-9_.$-]+) = ", re.MULTILINE
)
_REFERENCE: Final[re.Pattern[str]] = re.compile("@(?P<name>[A-Za-z0-9_.$-]+)")
_STRING_LITERAL: Final[re.Pattern[str]] = re.compile(r'c"(?:[^"\\]|\\.)*"')


def _load(source: str) -> HirModule:
    """Type-check a Cy snippet with the standard library and return its HIR module."""

    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        _ = Path(path).write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        return load_semantic_hir(
            path,
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            include_entry_declarations=True,
        )


def _lower(source: str, *, on_demand: bool = True) -> MirModule:
    """Lower a Cy snippet and return its MIR module.

    Args:
        source: The Cy source of the module.
        on_demand: Whether the prelude definitions nothing refers to are left out. Without it,
            every definition is lowered at its declaration site, as before the demand existed.
    """

    hir = _load(source)
    if not on_demand:
        with mock.patch.object(PreludeDefinitionDemand, "_defer", return_value=False):
            return MirLowerer().lower_module(hir)
    return MirLowerer().lower_module(hir)


def _compile_ir(source: str, opt_level: int) -> str:
    """Compile a Cy snippet with the standard library and return its LLVM IR."""

    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        _ = Path(path).write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        return compile_file(
            path,
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            opt_level=opt_level,
        )


def _names(functions: list[MirFunction]) -> list[str]:
    return [function.name for function in functions]


def _declaration(hir: HirModule, name: str) -> HirFunction:
    """Return the top-level function ``name`` of a HIR module."""

    for decl in hir.declarations:
        if isinstance(decl, HirFunction) and decl.name == name:
            return decl
    raise AssertionError(f"no top-level function named {name}")


def _is_subsequence(sequence: list[str], order: list[str]) -> bool:
    """Return whether ``sequence`` reads as ``order`` with entries left out."""

    position = 0
    for name in sequence:
        while position < len(order) and order[position] != name:
            position += 1
        if position == len(order):
            return False
        position += 1
    return True


def _ir_definitions(ir: str) -> dict[str, str]:
    """Return the defined functions of an IR module by symbol, with their headers."""

    return {match.group("name"): match.group("head") for match in _DEFINE.finditer(ir)}


def _ir_symbols_without_a_definition(ir: str) -> set[str]:
    """Return the symbols the IR refers to but neither defines nor declares."""

    code = "\n".join(
        _STRING_LITERAL.sub('c""', line)
        for line in ir.splitlines()
        if not line.startswith("declare ")
    )
    bound = (
        {match.group("name") for match in _DEFINE.finditer(ir)}
        | {match.group("name") for match in _DECLARE.finditer(ir)}
        | {match.group("name") for match in _GLOBAL.finditer(ir)}
    )
    return {match.group("name") for match in _REFERENCE.finditer(code)} - bound


def _int64() -> HirPrimitiveType:
    return HirPrimitiveType(kind=PrimitiveKind.INT64)


@dataclass
class _Recorder:
    """Sink that keeps the names and the functions a scanner reports."""

    names: list[str] = field(default_factory=list)
    functions: list[HirFunction] = field(default_factory=list)
    vref_targets: list[HirType] = field(default_factory=list)

    def note_name(self, name: str) -> None:
        self.names.append(name)

    def note_function(self, function: HirFunction) -> None:
        self.functions.append(function)

    def note_vref_target(self, target: HirType) -> None:
        self.vref_targets.append(target)


def _scan(value: object) -> _Recorder:
    """Return what the reference scanner reports for one value."""

    recorder = _Recorder()
    MirReferenceScanner(recorder).scan_value(value)
    return recorder


class MirReferenceScannerTests(unittest.TestCase):
    """The scanner reports every name a lowered function writes, wherever it is stored."""

    def test_call_reports_its_callee_and_the_types_of_its_operands(self) -> None:
        value = MirVar(name="%value", type=HirUnresolvedType(name="list__int64"))
        call = MirInstr(
            opcode=Opcode.CALL,
            lhs=MirOperand(kind="const", value="list__int64__append"),
            rhs=MirOperand(kind="var", value=value),
        )

        recorder = _scan(call)

        self.assertEqual(recorder.names, ["list__int64__append", "list__int64"])

    def test_function_value_reports_the_function_and_the_symbol_beside_it(self) -> None:
        target = HirFunction(name="inc")
        operand = MirOperand(
            kind="const",
            value={"callee": "str____len__", "target": target, "types": ["str"]},
        )

        recorder = _scan(operand)

        self.assertEqual(recorder.names, ["str____len__", "str"])
        self.assertEqual(recorder.functions, [target])

    def test_type_reports_the_classes_it_contains(self) -> None:
        callback = MirVar(
            name="%callback",
            type=HirFuncType(
                params=[HirUnresolvedType(name="Point")], return_type=_int64()
            ),
        )
        operand = MirOperand(
            kind="type",
            value=HirTypeObjectType(inner=HirUnresolvedType(name="dict__str_int64")),
        )
        block = MirBasicBlock(label="entry")
        block.instructions.append(MirInstr(opcode=Opcode.TYPE_DESC, lhs=operand))
        function = MirFunction(name="main", params=[callback], blocks={"entry": block})

        recorder = _Recorder()
        MirReferenceScanner(recorder).scan_function(function)

        self.assertEqual(sorted(recorder.names), ["Point", "dict__str_int64"])

    def test_exception_metadata_reports_the_callee_the_type_and_the_cleanup(
        self,
    ) -> None:
        argument = MirVar(name="%value", type=HirUnresolvedType(name="Point"))
        landing_pad = MirLandingPad(
            label="landing",
            catches=[
                MirCatchClause(type_name="MyError", type_id=None, target_label="catch")
            ],
        )
        block = MirBasicBlock(
            label="entry",
            terminator=MirInvokeTerminator(
                callee=MirOperand(kind="const", value="Point____init____ov1"),
                args=(argument,),
                normal_label="next",
                unwind_label="landing",
            ),
        )
        function = MirFunction(
            name="main",
            eh_regions=[
                MirEHRegion(
                    name="try",
                    landing_pad=landing_pad,
                    cleanup_actions=[
                        MirCleanupAction(
                            kind=MirCleanupKind.CUSTOM, target="Point____del__"
                        )
                    ],
                )
            ],
            landing_blocks={"landing": landing_pad},
            blocks={"entry": block},
        )

        recorder = _Recorder()
        MirReferenceScanner(recorder).scan_function(function)

        self.assertTrue(
            {"MyError", "Point", "Point____del__", "Point____init____ov1"}
            <= set(recorder.names)
        )

    def test_dispatch_tables_report_the_functions_and_classes_they_name(self) -> None:
        witness = MirTypeObjectStaticWitnessTable(
            symbol="__cy_witness_0",
            target_name="Shape",
            method_name="area",
            entries=[
                MirTypeObjectStaticWitnessEntry(
                    actual_type_id=3, function_name="Circle__area"
                )
            ],
        )
        constructor = MirTypeObjectConstructorTable(
            symbol="__cy_ctor_0",
            target_name="Shape",
            entries=[
                MirTypeObjectConstructorEntry(
                    actual_type_id=3,
                    result_index=0,
                    constructor_name="Circle____init____ov1",
                    class_name="Circle",
                    helper_name="__cy_ctor_helper_0",
                    arg_types=(HirUnresolvedType(name="Circle"), None),
                )
            ],
        )

        recorder = _Recorder()
        scanner = MirReferenceScanner(recorder)
        scanner.scan_value(witness)
        scanner.scan_value(constructor)

        self.assertTrue(
            {"Circle", "Circle____init____ov1", "Circle__area", "__cy_ctor_helper_0"}
            <= set(recorder.names)
        )

    def test_vref_construction_reports_its_target_type(self) -> None:
        sized = HirUnresolvedType(name="Sized")
        strings = HirUnresolvedType(name="str")
        block = MirBasicBlock(label="entry")
        block.instructions.append(
            MirInstr(
                opcode=Opcode.VREF_CONSTRUCT,
                rhs=MirOperand(
                    kind="const", value={"target_type": sized, "actual_type": strings}
                ),
            )
        )
        function = MirFunction(name="main", blocks={"entry": block})

        recorder = _Recorder()
        MirReferenceScanner(recorder).scan_function(function)

        self.assertEqual(recorder.vref_targets, [sized])
        self.assertEqual(sorted(set(recorder.names)), ["Sized", "str"])

    def test_external_declaration_reports_nothing(self) -> None:
        declaration = MirFunction(
            name="std__str__codepoint_at", is_external_declaration=True
        )

        recorder = _Recorder()
        MirReferenceScanner(recorder).scan_function(declaration)

        self.assertEqual(recorder.names, [])

    def test_module_reports_its_globals_and_callable_storage_targets(self) -> None:
        module = MirModule(
            name="shapes",
            global_vars=[
                MirGlobalVar(
                    name="origin", symbol="origin", type=HirUnresolvedType(name="Point")
                )
            ],
            legacy_callable_storage_target_names=("inc",),
            external_dependency_value_type_origins=(("Point", "geometry"),),
        )

        recorder = _Recorder()
        MirReferenceScanner(recorder).scan_module(module)

        self.assertEqual(sorted(set(recorder.names)), ["Point", "geometry", "inc"])


class PreludeDefinitionDemandTests(unittest.TestCase):
    """Module lowering keeps the prelude definitions the program reaches and no others."""

    def test_uncalled_prelude_methods_are_left_out(self) -> None:
        names = _names(_lower(_HELLO).functions)

        for name in ("str____len__", "str____add__", "str____ne__"):
            self.assertNotIn(name, names)
        for name in ("main", "print__va_1_str", "__cy_module_init", "__cy_module_fini"):
            self.assertIn(name, names)

    def test_called_prelude_methods_are_lowered_where_they_were_declared(self) -> None:
        names = _names(_lower(_STRINGS).functions)

        self.assertLess(names.index("str____len__"), names.index("str____eq____ov1"))
        self.assertLess(names.index("str____eq____ov1"), names.index("main"))
        self.assertNotIn("str____add__", names)

    def test_methods_resolved_from_a_type_are_lowered_though_nothing_names_them(
        self,
    ) -> None:
        # Codegen takes the hash and the equality method of a string, and the copy method of a
        # list, from the type of a value: no instruction names them.
        names = _names(_lower(_HELLO).functions)
        for name in ("str____hash__", "str____eq____ov1", "str____eq____ov2"):
            self.assertIn(name, names)
        names = _names(_lower(_LIST).functions)
        for name in ("list__int64____assign__", "list__int64____del__"):
            self.assertIn(name, names)

    def test_methods_of_a_vref_witness_table_are_lowered_though_no_instruction_names_them(
        self,
    ) -> None:
        names = _names(_lower(_VREF_PROTOCOL).functions)

        # Codegen calls the specialization that the interface slot of `str` was given for
        # `__len__`, or the method itself when that can take its place.
        self.assertIn("str____len__", names)
        slot_instance = (
            "str____len____iface_s_l_o_t___p_a_r_a_m_s____"
            + "_____r_e_t_u_r_n_______p_r_i_m_i_t_i_v_e_________"
            + "P_r_i_m_i_t_i_v_e_K_i_n_d___I_N_T_6_4_____4____"
        )
        self.assertIn(slot_instance, names)
        # The rule is by name: a prelude method that no interface method is named like stays out.
        self.assertNotIn("str____add__", names)

    def test_prelude_definitions_are_internal_and_user_definitions_are_external(
        self,
    ) -> None:
        functions = _lower(_CLASS_VALUES).functions

        for function in functions:
            if function.name.startswith(("str__", "dict__", "list__")):
                with self.subTest(function=function.name):
                    self.assertTrue(function.is_internal_linkage)
        for name in ("main", "Point____hash__", "Traced____del__", "Point____init__"):
            function = next(item for item in functions if item.name == name)
            with self.subTest(function=name):
                self.assertFalse(function.is_internal_linkage)

    def test_only_internal_definitions_are_left_out(self) -> None:
        for program, source in _PROGRAMS:
            with self.subTest(program=program):
                lowered_at_declaration = _lower(source, on_demand=False).functions
                kept = _names(_lower(source).functions)
                order = _names(lowered_at_declaration)

                self.assertTrue(set(kept) <= set(order))
                self.assertTrue(_is_subsequence(kept, order))
                for function in lowered_at_declaration:
                    if function.name not in kept:
                        # A destructor body is external but exists only for a prelude method.
                        self.assertTrue(
                            function.is_internal_linkage
                            or function.name.startswith("__cy_"),
                            function.name,
                        )

    def test_nothing_kept_refers_to_a_definition_that_was_left_out(self) -> None:
        for program, source in _PROGRAMS:
            with self.subTest(program=program):
                mir = _lower(source)
                recorder = _Recorder()
                scanner = MirReferenceScanner(recorder)
                for function in mir.functions:
                    scanner.scan_function(function)
                scanner.scan_module(mir)
                for table in (
                    *mir.type_object_static_witness_tables,
                    *mir.type_object_constructor_tables,
                ):
                    scanner.scan_value(table)
                lowered_at_declaration = set(
                    _names(_lower(source, on_demand=False).functions)
                )
                kept = set(_names(mir.functions))

                self.assertTrue(set(recorder.names) & lowered_at_declaration <= kept)

    def test_a_prelude_definition_taken_as_a_function_value_is_lowered_once(
        self,
    ) -> None:
        source = """
        def apply(f: callable[[int64], int64], x: int64) -> int64:
            return f(x)

        def inc(x: int64) -> int64:
            return x + 1

        def main() -> int64:
            g: callable[[int64], int64] = inc
            return apply(g, 5)
        """
        hir = _load(source)
        inc = _declaration(hir, "inc")
        # The mark is what makes lowering treat a definition as a prelude one.
        inc.provenance = replace(inc.provenance, is_std_prelude=True)

        functions = MirLowerer().lower_module(hir).functions

        self.assertEqual(_names(functions).count("inc"), 1)
        lowered = next(function for function in functions if function.name == "inc")
        self.assertTrue(lowered.is_internal_linkage)
        self.assertTrue(lowered.blocks)

    def test_a_marked_definition_nothing_reaches_stays_out(self) -> None:
        source = """
        def unused(x: int64) -> int64:
            return x

        def main() -> int64:
            return 1
        """
        hir = _load(source)
        unused = _declaration(hir, "unused")
        unused.provenance = replace(unused.provenance, is_std_prelude=True)

        names = _names(MirLowerer().lower_module(hir).functions)

        self.assertIn("main", names)
        self.assertNotIn("unused", names)

    def test_ir_omits_the_methods_nobody_reaches(self) -> None:
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                definitions = _ir_definitions(_compile_ir(_HELLO, opt_level))

                self.assertIn("main", definitions)
                if opt_level == 0:
                    # The optimizer removes a definition that nothing calls, so this holds for
                    # the unoptimized module only.
                    self.assertIn("str____hash__", definitions)
                self.assertNotIn("str____len__", definitions)
                self.assertNotIn("str____add__", definitions)

    def test_ir_defines_or_declares_every_symbol_it_refers_to(self) -> None:
        for program, source in _PROGRAMS:
            for opt_level in (0, 2):
                with self.subTest(program=program, opt_level=opt_level):
                    ir = _compile_ir(source, opt_level)

                    self.assertIn("main", _ir_definitions(ir))
                    self.assertEqual(_ir_symbols_without_a_definition(ir), set())

    def test_a_prelude_method_that_cannot_be_lowered_does_not_block_the_program(
        self,
    ) -> None:
        # Inferring the body of `add_edge` instantiates `list[list[int64]]` once with an
        # unresolved element type. The `append` of that class cannot be lowered, and the program
        # reaches it only through the class whose `append` can.
        path = os.path.join(
            _REPO_ROOT, "examples", "data_structures", "adjacency_list.cy"
        )

        ir = compile_file(path, search_paths=[_REPO_ROOT], compiled={}, opt_level=0)

        self.assertIn("main", _ir_definitions(ir))
        self.assertEqual(_ir_symbols_without_a_definition(ir), set())


if __name__ == "__main__":
    _ = unittest.main()
