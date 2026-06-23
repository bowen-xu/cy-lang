"""Native support linking, JIT execution, and executable emission.

Reading guide: this module sits after ``cyc.compiler.compile_file``. Read it to
understand how generated LLVM IR is linked with C++ support IR, optimized again,
and then executed by JIT or emitted as native artifacts.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import suppress

from cyc.compiler import compile_file
from cyc.interface_abi import (
    collect_interface_abi_manifests,
    materialize_linked_vref_witness_lookup_index,
    materialize_linked_type_object_constructor_tables,
    materialize_linked_type_object_result_layout_index,
    materialize_linked_type_object_static_tables,
    skipped_linked_type_object_constructor_entries,
)
from cyc.optimization import assert_no_inline_primitive_calls, optimize_ir, parse_optimization_level
from cyc.profiler import NULL_COMPILER_PROFILER


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_JIT_ENGINES = []
ZERO_COST_EH_PERSONALITY_SYMBOL = "__cy_personality_v0"
ZERO_COST_EH_PERSONALITY_RE = re.compile(
    rf"\bpersonality\b[^\n@]*@\"?{re.escape(ZERO_COST_EH_PERSONALITY_SYMBOL)}\"?"
)
CY_RUN_MAIN_SYMBOL = "__cy_run_main"
CY_MAIN_DEFINE_RE = re.compile(r'define\s+([^@\n]*\bi64\s+)@(?:"main"|main)\(')
CY_RUN_NATIVE_CACHE_VERSION = "cy-run-native-eh-v1"
CY_BUILD_NATIVE_CACHE_VERSION = "cy-build-native-v1"


def link_support_into_module(
    main_ir: str,
    *,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    profiler=None,
) -> str:
    """Link compiler-emitted IR with support/dependency/interface ABI modules.

    Read this after ``compile_file()``: it materializes cross-object interface
    ABI tables, links dependency and support LLVM modules, then runs the same
    residual checks used for optimized compiler output.
    """
    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    dependency_irs = list(dependency_ir_modules or ())
    linkable_abi_irs = list(linkable_interface_abi_ir_modules or ())
    abi_only_irs = list(interface_abi_ir_modules or ())
    with profiler.stage("support.interface_abi.validate"):
        interface_abi_inputs = [main_ir, *dependency_irs, *linkable_abi_irs, *abi_only_irs]
        interface_abi = collect_interface_abi_manifests(interface_abi_inputs)
        profiler.event(
            "support.interface_abi.manifests",
            manifest_count=len(interface_abi.manifests),
            vref_count=interface_abi.vref_count,
            static_count=interface_abi.static_count,
            constructor_count=interface_abi.constructor_count,
            result_layout_count=len(interface_abi.result_layouts),
            merged_vref_count=len(interface_abi.merged_vref_descriptors),
            merged_result_layout_count=len(interface_abi.merged_result_layouts),
            merged_static_count=len(interface_abi.merged_static_tables),
            merged_constructor_count=len(interface_abi.merged_constructor_tables),
            dependency_ir_count=len(dependency_irs),
            linkable_abi_ir_count=len(linkable_abi_irs),
            abi_only_ir_count=len(abi_only_irs),
        )
        main_interface_abi = None
        if dependency_irs or linkable_abi_irs or abi_only_irs:
            main_interface_abi = collect_interface_abi_manifests([main_ir])
            skipped_constructor_entries = skipped_linked_type_object_constructor_entries(
                main_collection=main_interface_abi,
                linkable_collection=interface_abi,
            )
            if skipped_constructor_entries:
                profiler.event(
                    "support.interface_abi.skipped_constructor_entries",
                    skipped_count=len(skipped_constructor_entries),
                    entries=skipped_constructor_entries,
                )
        if dependency_irs or linkable_abi_irs:
            if main_interface_abi is None:
                main_interface_abi = collect_interface_abi_manifests([main_ir])
            linkable_interface_abi = collect_interface_abi_manifests([main_ir, *dependency_irs, *linkable_abi_irs])
            materialized_main_ir = materialize_linked_type_object_static_tables(
                main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
            )
            materialized_main_ir = materialize_linked_vref_witness_lookup_index(
                materialized_main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
            )
            materialized_main_ir = materialize_linked_type_object_result_layout_index(
                materialized_main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
            )
            materialized_main_ir = materialize_linked_type_object_constructor_tables(
                materialized_main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
            )
            if materialized_main_ir != main_ir:
                profiler.event(
                    "support.interface_abi.materialized_type_object_tables",
                    merged_result_layout_count=len(linkable_interface_abi.merged_result_layouts),
                    merged_static_count=len(linkable_interface_abi.merged_static_tables),
                    merged_constructor_count=len(linkable_interface_abi.merged_constructor_tables),
                )
                main_ir = materialized_main_ir
    support_ll = ensure_support_ir(profiler=profiler)
    with profiler.stage("support.read_ir", path=support_ll):
        with open(support_ll) as f:
            support_ir = f.read()

    support_ir = re.sub(r'\s*"probe-stack"="[^"]*"', "", support_ir)
    support_ir = re.sub(r'\s*"stack-protector-buffer-size"="\d+"', "", support_ir)

    import llvmlite.binding as llvm

    with profiler.stage("support.parse_ir"):
        main_mod = llvm.parse_assembly(main_ir)
        dependency_mods = [llvm.parse_assembly(ir) for ir in dependency_irs]
        support_mod = llvm.parse_assembly(support_ir)
    for index, dependency_mod in enumerate(dependency_mods):
        with profiler.stage("support.link_dependency_ir", index=index):
            main_mod.link_in(dependency_mod)
    with profiler.stage("support.link_ir"):
        main_mod.link_in(support_mod)

    init_llvm()
    target = llvm.Target.from_triple(main_mod.triple)
    target_machine = target.create_target_machine()
    main_mod.data_layout = str(target_machine.target_data)

    with profiler.stage("support.optimize_ir", opt_level=normalized_opt_level):
        linked_ir = optimize_ir(str(main_mod), normalized_opt_level)
    profiler.snapshot("support.linked_ir", linked_ir, kind="llvm-ir")
    with profiler.stage("support.inline_primitive_check", opt_level=normalized_opt_level):
        assert_no_inline_primitive_calls(linked_ir, normalized_opt_level)
    return linked_ir


def ensure_support_ir(*, profiler=None) -> str:
    profiler = profiler or NULL_COMPILER_PROFILER
    from cyc.grounding.grounding_space import support_sources

    support_ll = os.path.join(PROJECT_ROOT, "support", "support.ll")
    support_cs = [os.path.join(PROJECT_ROOT, src) for src in support_sources()]
    include_dir = os.path.join(PROJECT_ROOT, "support")
    needs_rebuild = not os.path.exists(support_ll) or any(
        os.path.getmtime(src) > os.path.getmtime(support_ll) for src in support_cs
    )
    profiler.event("support.ir_cache_hit" if not needs_rebuild else "support.ir_cache_miss", path=support_ll)
    if needs_rebuild:
        import llvmlite.binding as llvm

        default_triple = llvm.get_default_triple()
        with profiler.stage("support.aggregate_sources", source_count=len(support_cs)):
            with tempfile.NamedTemporaryFile("w", suffix=".cpp", delete=False) as f:
                aggregate_source = f.name
                for src in support_cs:
                    f.write(f'#include "{src}"\n')
        try:
            with profiler.stage("support.emit_ir", target=default_triple):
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


def jit_execute(ir_str: str, module_name: str, *, opt_level: str | int | None = 0, profiler=None) -> int:
    profiler = profiler or NULL_COMPILER_PROFILER
    import llvmlite.binding as llvm

    with profiler.stage("support.jit.init_llvm"):
        init_llvm()
    normalized_opt_level = parse_optimization_level(opt_level)
    with profiler.stage("support.jit.parse_verify_ir", opt_level=normalized_opt_level):
        mod = llvm.parse_assembly(ir_str)
        _internalize_jit_definitions(mod)
        mod.verify()

    with profiler.stage("support.jit.create_engine", opt_level=normalized_opt_level):
        target = llvm.Target.from_default_triple()
        target_machine = target.create_target_machine(opt=normalized_opt_level)
        engine = llvm.create_mcjit_compiler(mod, target_machine)
    _JIT_ENGINES.append(engine)
    try:
        with profiler.stage("support.jit.finalize_object"):
            engine.finalize_object()

        with profiler.stage("support.jit.lookup_main"):
            func_ptr = engine.get_function_address("main")
        if not func_ptr:
            raise RuntimeError(f"no entry point `main` found in {module_name}")

        main_fn = ctypes.CFUNCTYPE(ctypes.c_int64)(func_ptr)
        with profiler.stage("support.jit_execute"):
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


def _cy_cache_root() -> str:
    return os.environ.get("CY_CACHE_DIR", os.path.join(PROJECT_ROOT, ".cache", "cy"))


def _native_executable_cache_key(
    ir_str: str,
    *,
    opt_level: int,
    cache_version: str,
    extra_input_paths: list[str] | tuple[str, ...] | None = None,
    profiler=None,
) -> str:
    import llvmlite.binding as llvm

    support_ll = ensure_support_ir(profiler=profiler)
    support_stat = os.stat(support_ll)
    hasher = hashlib.sha256()
    for value in (
        cache_version,
        f"opt={opt_level}",
        f"triple={llvm.get_default_triple()}",
        f"platform={platform.platform()}",
        f"support_mtime_ns={support_stat.st_mtime_ns}",
        f"support_size={support_stat.st_size}",
    ):
        hasher.update(value.encode("utf-8"))
        hasher.update(b"\0")
    hasher.update(ir_str.encode("utf-8"))
    for path in sorted(os.path.abspath(path) for path in (extra_input_paths or ())):
        with open(path, "rb") as f:
            data = f.read()
        hasher.update(b"\0extra-input\0")
        hasher.update(path.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(hashlib.sha256(data).digest())
    return hasher.hexdigest()


def _native_eh_cache_key(ir_str: str, *, opt_level: int, profiler=None) -> str:
    return _native_executable_cache_key(
        ir_str,
        opt_level=opt_level,
        cache_version=CY_RUN_NATIVE_CACHE_VERSION,
        profiler=profiler,
    )


def native_eh_cache_exe_path(ir_str: str, *, opt_level: str | int | None = 0, profiler=None) -> str:
    normalized_opt_level = parse_optimization_level(opt_level)
    key = _native_eh_cache_key(ir_str, opt_level=normalized_opt_level, profiler=profiler)
    return os.path.join(_cy_cache_root(), "run", key, "program")


def native_build_cache_exe_path(
    ir_str: str,
    *,
    opt_level: str | int | None = 0,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    profiler=None,
) -> str:
    normalized_opt_level = parse_optimization_level(opt_level)
    key = _native_executable_cache_key(
        ir_str,
        opt_level=normalized_opt_level,
        cache_version=CY_BUILD_NATIVE_CACHE_VERSION,
        extra_input_paths=dependency_object_paths,
        profiler=profiler,
    )
    return os.path.join(_cy_cache_root(), "build", key, "program")


def _write_native_eh_runner(path: str) -> None:
    with open(path, "w") as f:
        f.write(
            '#include <iostream>\n'
            f'extern "C" long long {CY_RUN_MAIN_SYMBOL}();\n'
            'int main() {\n'
            f'  long long result = {CY_RUN_MAIN_SYMBOL}();\n'
            '  std::cerr << "__CY_EXIT_CODE__" << result << "\\n";\n'
            '  return 0;\n'
            '}\n'
        )


def _build_cached_native_eh_executable(
    executable_ir: str,
    module_name: str,
    exe_path: str,
    *,
    opt_level: int,
    profiler=None,
) -> str:
    profiler = profiler or NULL_COMPILER_PROFILER
    if os.path.exists(exe_path):
        profiler.event("support.native_eh.cache_hit", executable=exe_path)
        return exe_path

    profiler.event("support.native_eh.cache_miss", executable=exe_path)
    cache_dir = os.path.dirname(exe_path)
    os.makedirs(cache_dir, exist_ok=True)
    cache_parent = os.path.dirname(cache_dir)
    with tempfile.TemporaryDirectory(prefix=".build-", dir=cache_parent) as tmpdir:
        obj_path = os.path.join(tmpdir, f"{module_name}.o")
        runner_path = os.path.join(tmpdir, "runner.cpp")
        built_exe_path = os.path.join(tmpdir, "program")
        _write_native_eh_runner(runner_path)
        with profiler.stage("support.native_eh.emit_object", output=obj_path, opt_level=opt_level):
            emit_object(executable_ir, obj_path, opt_level=opt_level)
        with profiler.stage("support.native_eh.link_exe", output=built_exe_path):
            link_exe(obj_path, built_exe_path, extra_sources=[runner_path])
        try:
            os.replace(built_exe_path, exe_path)
        except FileNotFoundError:
            if not os.path.exists(exe_path):
                raise
    return exe_path


def execute_linked_ir(ir_str: str, module_name: str, *, opt_level: str | int | None = 0, profiler=None) -> int:
    profiler = profiler or NULL_COMPILER_PROFILER
    with profiler.stage("support.execution.select"):
        needs_native_eh = ir_needs_native_eh_execution(ir_str)
    if not needs_native_eh:
        profiler.event("support.execution.jit", module=module_name)
        return jit_execute(ir_str, module_name, opt_level=opt_level, profiler=profiler)

    normalized_opt_level = parse_optimization_level(opt_level)
    profiler.event("support.execution.native_eh", module=module_name)
    with profiler.stage("support.native_eh.prepare_ir"):
        executable_ir = rename_main_for_native_runner(ir_str)
    with profiler.stage("support.native_eh.cache_lookup", opt_level=normalized_opt_level):
        exe_path = native_eh_cache_exe_path(
            executable_ir,
            opt_level=normalized_opt_level,
            profiler=profiler,
        )
    _build_cached_native_eh_executable(
        executable_ir,
        module_name,
        exe_path,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )
    with profiler.stage("support.native_eh.run_exe", executable=exe_path):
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


def compile_to_exe(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler=None,
) -> str:
    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    dependency_objects = tuple(os.path.abspath(path) for path in (dependency_object_paths or ()))
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")
    ir_str = main_ir
    if ir_str is None:
        ir_str = compile_file(
            filepath,
            opt_level=normalized_opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
    linked_ir = link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )

    exe_file = os.path.abspath(output or filepath.replace(".cy", ""))
    with profiler.stage("build.cache_lookup", opt_level=normalized_opt_level):
        cached_exe = native_build_cache_exe_path(
            linked_ir,
            opt_level=normalized_opt_level,
            dependency_object_paths=dependency_objects,
            profiler=profiler,
        )
        cache_hit = os.path.exists(cached_exe)
    if cache_hit:
        profiler.event("build.cache_hit", executable=cached_exe)
        with profiler.stage("build.copy_cached_exe", source=cached_exe, output=exe_file):
            shutil.copy2(cached_exe, exe_file)
        return exe_file

    profiler.event("build.cache_miss", executable=cached_exe)
    cache_dir = os.path.dirname(cached_exe)
    os.makedirs(cache_dir, exist_ok=True)
    cache_parent = os.path.dirname(cache_dir)

    with tempfile.TemporaryDirectory(prefix=".build-", dir=cache_parent) as tmpdir:
        obj_file = os.path.join(tmpdir, os.path.basename(exe_file) + ".o")
        built_exe = os.path.join(tmpdir, "program")
        with profiler.stage("build.emit_object", output=obj_file, opt_level=normalized_opt_level):
            emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_exe", output=built_exe):
            link_exe(obj_file, built_exe, extra_objects=list(dependency_objects))
        with profiler.stage("build.store_cache", executable=cached_exe):
            try:
                os.replace(built_exe, cached_exe)
            except FileNotFoundError:
                if not os.path.exists(cached_exe):
                    raise
    with profiler.stage("build.copy_cached_exe", source=cached_exe, output=exe_file):
        shutil.copy2(cached_exe, exe_file)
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


def link_exe(
    obj_path: str,
    exe_path: str,
    *,
    extra_sources: list[str] | None = None,
    extra_objects: list[str] | None = None,
) -> None:
    inputs = [obj_path] + list(extra_objects or []) + list(extra_sources or [])
    if platform.system() == "Darwin":
        subprocess.run(["clang++", *inputs, "-o", exe_path], check=True)
    else:
        subprocess.run(["c++", *inputs, "-o", exe_path], check=True)
