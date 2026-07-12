import os
import tempfile
import textwrap

from cyc.compiler import compile_file
from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirFunction, HirModule
from tests.llvm_ir_assertions import extract_ir_function as ir_function


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REF_MODEL = os.path.join(ROOT, "examples", "ref_model.cy")


def compile_source(
    source: str,
    *,
    ir_backend_provider: IRBackendProvider | None = None,
) -> tuple[HirModule, str]:
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w") as f:
            f.write(textwrap.dedent(source).lstrip())
        module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)
        ir = compile_file(
            path,
            search_paths=[tmpdir, ROOT],
            compiled={},
            ir_backend_provider=ir_backend_provider,
        )
        return module, ir


def function(module, name):
    for decl in module.declarations:
        if isinstance(decl, HirFunction) and (decl.source_name or decl.name) == name and decl.name == name:
            return decl
    raise AssertionError(f"missing function {name}")


def ir_block(ir: str, label: str) -> str:
    start = ir.index(f"{label}:")
    rest = ir[start + len(label) + 2:]
    end = len(rest)
    for idx, line in enumerate(rest.splitlines(keepends=True)):
        if idx > 0 and line and not line.startswith((" ", "\t", "}")) and line.rstrip().endswith(":"):
            end = sum(len(prev) for prev in rest.splitlines(keepends=True)[:idx])
            break
    return rest[:end]
