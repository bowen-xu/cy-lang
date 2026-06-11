"""Native support linking, JIT execution, and executable emission."""

from __future__ import annotations

import ctypes
import os
import platform
import re
import subprocess
import sys
import tempfile
from contextlib import suppress

from cyc.compiler import compile_file
from cyc.optimization import assert_no_inline_primitive_calls, optimize_ir, parse_optimization_level


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_JIT_ENGINES = []
ZERO_COST_EH_PERSONALITY_SYMBOL = "__cy_personality_v0"
ZERO_COST_EH_PERSONALITY_RE = re.compile(
    rf"\bpersonality\b[^\n@]*@\"?{re.escape(ZERO_COST_EH_PERSONALITY_SYMBOL)}\"?"
)
CY_RUN_MAIN_SYMBOL = "__cy_run_main"
CY_MAIN_DEFINE_RE = re.compile(r'define\s+([^@\n]*\bi64\s+)@(?:"main"|main)\(')


def link_support_into_module(main_ir: str, *, opt_level: str | int | None = 0) -> str:
    normalized_opt_level = parse_optimization_level(opt_level)
    support_ll = ensure_support_ir()
    with open(support_ll) as f:
        support_ir = f.read()

    support_ir = re.sub(r'\s*"probe-stack"="[^"]*"', "", support_ir)
    support_ir = re.sub(r'\s*"stack-protector-buffer-size"="\d+"', "", support_ir)

    import llvmlite.binding as llvm

    main_mod = llvm.parse_assembly(main_ir)
    support_mod = llvm.parse_assembly(support_ir)
    main_mod.link_in(support_mod)

    init_llvm()
    target = llvm.Target.from_triple(main_mod.triple)
    target_machine = target.create_target_machine()
    main_mod.data_layout = str(target_machine.target_data)

    linked_ir = optimize_ir(str(main_mod), normalized_opt_level)
    assert_no_inline_primitive_calls(linked_ir, normalized_opt_level)
    return linked_ir


def ensure_support_ir() -> str:
    from cyc.grounding.grounding_space import support_sources

    support_ll = os.path.join(PROJECT_ROOT, "support", "support.ll")
    support_cs = [os.path.join(PROJECT_ROOT, src) for src in support_sources()]
    include_dir = os.path.join(PROJECT_ROOT, "support")
    if not os.path.exists(support_ll) or any(
        os.path.getmtime(src) > os.path.getmtime(support_ll) for src in support_cs
    ):
        import llvmlite.binding as llvm

        default_triple = llvm.get_default_triple()
        with tempfile.NamedTemporaryFile("w", suffix=".cpp", delete=False) as f:
            aggregate_source = f.name
            for src in support_cs:
                f.write(f'#include "{src}"\n')
        try:
            subprocess.run([
                "clang",
                "-std=c++23",
                "-S",
                "-emit-llvm",
                "-O1",
                "-fno-stack-protector",
                "-target",
                default_triple,
                "-I",
                include_dir,
                aggregate_source,
                "-o",
                support_ll,
            ], check=True)
        finally:
            try:
                os.unlink(aggregate_source)
            except OSError:
                pass
    return support_ll


def init_llvm() -> None:
    import llvmlite.binding as llvm

    if not getattr(init_llvm, "_done", False):
        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        init_llvm._done = True


def reset_jit_state(*, shutdown_llvm: bool = False) -> None:
    """Release MCJIT engines retained by prior in-process JIT executions."""
    while _JIT_ENGINES:
        engine = _JIT_ENGINES.pop()
        if not getattr(engine, "closed", False):
            with suppress(Exception):
                engine.close()

    if shutdown_llvm:
        import llvmlite.binding as llvm

        if getattr(init_llvm, "_done", False):
            llvm.shutdown()
            init_llvm._done = False


def _internalize_jit_definitions(mod) -> None:
    """Keep repeated test modules from exporting colliding MCJIT symbols."""
    import llvmlite.binding as llvm

    for fn in mod.functions:
        if fn.is_declaration:
            continue
        if fn.linkage == llvm.Linkage.external:
            fn.linkage = llvm.Linkage.internal

    for global_var in mod.global_variables:
        if global_var.is_declaration or global_var.name.startswith("llvm."):
            continue
        if global_var.linkage == llvm.Linkage.external:
            global_var.linkage = llvm.Linkage.internal


def jit_execute(ir_str: str, module_name: str, *, opt_level: str | int | None = 0) -> int:
    import llvmlite.binding as llvm

    init_llvm()
    normalized_opt_level = parse_optimization_level(opt_level)
    mod = llvm.parse_assembly(ir_str)
    _internalize_jit_definitions(mod)
    mod.verify()

    target = llvm.Target.from_default_triple()
    target_machine = target.create_target_machine(opt=normalized_opt_level)
    engine = llvm.create_mcjit_compiler(mod, target_machine)
    _JIT_ENGINES.append(engine)
    try:
        engine.finalize_object()

        func_ptr = engine.get_function_address("main")
        if not func_ptr:
            raise RuntimeError(f"no entry point `main` found in {module_name}")

        main_fn = ctypes.CFUNCTYPE(ctypes.c_int64)(func_ptr)
        return main_fn()
    finally:
        with suppress(Exception):
            engine.close()
        with suppress(ValueError):
            _JIT_ENGINES.remove(engine)


def _native_object_target_machine(target, *, opt_level: int):
    kwargs = {"opt": opt_level}
    if platform.system() == "Darwin":
        kwargs.update({"reloc": "pic", "codemodel": "small"})
    return target.create_target_machine(**kwargs)


def ir_needs_native_eh_execution(ir_str: str) -> bool:
    return bool(ZERO_COST_EH_PERSONALITY_RE.search(ir_str))


def rename_main_for_native_runner(ir_str: str) -> str:
    rewritten, count = CY_MAIN_DEFINE_RE.subn(
        rf'define \1@"{CY_RUN_MAIN_SYMBOL}"(',
        ir_str,
        count=1,
    )
    if count != 1:
        raise RuntimeError("native EH execution expected exactly one `main` definition")
    return rewritten


def execute_linked_ir(ir_str: str, module_name: str, *, opt_level: str | int | None = 0) -> int:
    if not ir_needs_native_eh_execution(ir_str):
        return jit_execute(ir_str, module_name, opt_level=opt_level)

    normalized_opt_level = parse_optimization_level(opt_level)
    executable_ir = rename_main_for_native_runner(ir_str)
    with tempfile.TemporaryDirectory() as tmpdir:
        obj_path = os.path.join(tmpdir, f"{module_name}.o")
        runner_path = os.path.join(tmpdir, "runner.cpp")
        exe_path = os.path.join(tmpdir, module_name)
        with open(runner_path, "w") as f:
            f.write(
                '#include <iostream>\n'
                f'extern "C" long long {CY_RUN_MAIN_SYMBOL}();\n'
                'int main() {\n'
                f'  long long result = {CY_RUN_MAIN_SYMBOL}();\n'
                '  std::cerr << "__CY_EXIT_CODE__" << result << "\\n";\n'
                '  return 0;\n'
                '}\n'
            )
        emit_object(executable_ir, obj_path, opt_level=normalized_opt_level)
        link_exe(obj_path, exe_path, extra_sources=[runner_path])
        result = subprocess.run([exe_path], text=True, capture_output=True)
    if result.returncode < 0:
        raise RuntimeError(f"{module_name} terminated by signal {-result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"{module_name} exited with status {result.returncode}")
    stdout = result.stdout or ""
    marker = "__CY_EXIT_CODE__"
    stderr = result.stderr or ""
    marker_index = stderr.rfind(marker)
    if marker_index == -1:
        print(stdout, end="")
        if stderr:
            print(stderr, end="", file=sys.stderr)
        raise RuntimeError(f"{module_name} did not report a Cy exit code")
    print(stdout, end="", flush=True)
    print(stderr[:marker_index], end="", file=sys.stderr)
    tail = stderr[marker_index + len(marker):]
    line, _, rest = tail.partition("\n")
    if rest:
        print(rest, end="", file=sys.stderr)
    return int(line.strip())


def compile_to_exe(filepath: str, output: str | None = None, *, opt_level: str | int | None = 0) -> str:
    normalized_opt_level = parse_optimization_level(opt_level)
    ir_str = compile_file(filepath, opt_level=normalized_opt_level)
    linked_ir = link_support_into_module(ir_str, opt_level=normalized_opt_level)

    exe_file = os.path.abspath(output or filepath.replace(".cy", ""))
    obj_file = exe_file + ".o"

    try:
        emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        link_exe(obj_file, exe_file)
    finally:
        if os.path.exists(obj_file):
            os.unlink(obj_file)
    return exe_file


def emit_object(ir_str: str, output_path: str, *, opt_level: str | int | None = 0) -> None:
    import llvmlite.binding as llvm

    init_llvm()
    normalized_opt_level = parse_optimization_level(opt_level)
    mod = llvm.parse_assembly(ir_str)
    mod.verify()
    target = llvm.Target.from_default_triple()
    target_machine = _native_object_target_machine(target, opt_level=normalized_opt_level)
    with open(output_path, "wb") as f:
        f.write(target_machine.emit_object(mod))


def link_exe(obj_path: str, exe_path: str, *, extra_sources: list[str] | None = None) -> None:
    inputs = [obj_path] + list(extra_sources or [])
    if platform.system() == "Darwin":
        subprocess.run(["clang++", *inputs, "-o", exe_path], check=True)
    else:
        subprocess.run(["c++", *inputs, "-o", exe_path], check=True)
