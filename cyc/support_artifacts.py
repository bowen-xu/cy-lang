"""Cy executable、library、object 与 archive 的文件产物编排。"""

from __future__ import annotations

import os
import tempfile
from contextlib import AbstractContextManager
from importlib import import_module
from typing import TYPE_CHECKING, Protocol, cast

from cyc.lljit_loader import lljit_backend_error_types
from cyc.optimization import parse_optimization_level
from cyc.profiler import NULL_COMPILER_PROFILER

if TYPE_CHECKING:
    from cyc.codegen.debug_manifest import CyDebugManifest

__all__: list[str] = [
    "compile_to_exe",
    "compile_to_object",
    "compile_to_shared_library",
    "compile_to_static_archive",
    "emit_object",
]

def _native_backend_failures() -> tuple[type[Exception], ...]:
    """返回 artifact emission 边界允许转换为 runtime error 的类型。"""

    return (
        AttributeError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        *lljit_backend_error_types(),
    )


class _ArtifactProfiler(Protocol):
    """描述 artifact 编排使用的最小 profiler 阶段协议。"""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """返回一个记录产物阶段的上下文。"""

        ...

    def event(self, name: str, **meta: object) -> None:
        """记录一次产物编排事件。"""

        ...

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """保存一个产物编排快照。"""

        ...


class _LinkerCapability(Protocol):
    """描述最终 artifact linker capability 的最小字段。"""

    @property
    def available(self) -> bool:
        """报告 linker 是否可用。"""

        ...

    @property
    def message(self) -> str:
        """报告 linker 不可用时的诊断信息。"""

        ...


class _LLJITArtifactModule(Protocol):
    """描述 artifact emission 使用的 LLJIT native 能力。"""

    def emit_object_file(
        self,
        ir: str,
        output_path: str,
        *,
        opt_level: int = 0,
        module_name: str | None = None,
    ) -> object:
        """把 LLVM IR 发射为目标文件。"""

        ...


class _SupportFacade(Protocol):
    """描述 artifact 编排器消费的 support facade 能力。"""

    def require_in_process_linker(
        self, *, profiler: _ArtifactProfiler, context: str
    ) -> _LinkerCapability:
        """返回进程内可执行文件 linker 能力。"""

        ...

    def require_in_process_shared_library_linker(
        self, *, profiler: _ArtifactProfiler, context: str
    ) -> _LinkerCapability:
        """返回进程内共享库 linker 能力。"""

        ...

    def compile_file(
        self,
        filepath: str,
        *,
        opt_level: int,
        typeflow_return_gate: str | None,
        profiler: _ArtifactProfiler,
    ) -> str:
        """编译源文件并返回主模块 LLVM IR。"""

        ...

    def compile_file_with_debug_manifest(
        self,
        filepath: str,
        *,
        opt_level: int,
        typeflow_return_gate: str | None,
        profiler: _ArtifactProfiler,
    ) -> tuple[str, CyDebugManifest]:
        """以调试模式编译源文件并返回 LLVM IR 与调试元数据清单。"""

        ...

    def _interface_abi_materialization_inputs(
        self,
        *,
        interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
        linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
    ) -> list[str]: ...

    def link_support_into_module(
        self,
        main_ir: str,
        *,
        dependency_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
        opt_level: int,
        profiler: _ArtifactProfiler,
    ) -> str:
        """把 support 与依赖 IR 链入主模块。"""

        ...

    def emit_object(self, ir: str, output_path: str, *, opt_level: int) -> None:
        """把 LLVM IR 发射为目标文件。"""

        ...

    def link_exe(
        self,
        obj_path: str,
        exe_path: str,
        *,
        extra_objects: list[str],
        profiler: _ArtifactProfiler,
    ) -> None:
        """把目标文件链接为可执行文件。"""

        ...

    def link_shared_library(
        self,
        obj_path: str,
        shared_library_path: str,
        *,
        extra_objects: list[str],
        profiler: _ArtifactProfiler,
    ) -> None:
        """把目标文件链接为共享库。"""

        ...

    def compile_to_object(
        self,
        filepath: str,
        output: str,
        *,
        main_ir: str | None,
        dependency_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
        opt_level: int,
        typeflow_return_gate: str | None,
        profiler: _ArtifactProfiler,
    ) -> str:
        """编译并写出目标文件。"""

        ...

    def create_static_archive_in_process(
        self,
        archive_path: str,
        object_paths: tuple[str, ...],
        *,
        profiler: _ArtifactProfiler,
    ) -> int:
        """在进程内创建静态 archive。"""

        ...

    def load_lljit(self) -> _LLJITArtifactModule:
        """加载 artifact emission 使用的 LLJIT 模块。"""

        ...


def _support_facade() -> _SupportFacade:
    """延迟读取兼容门面，使公开 monkeypatch/依赖注入契约继续生效。

    使用动态导入隔离 artifact 编排器与 support facade 的反向运行时依赖；
    support 在模块加载后才调用此函数，因此不会改变初始化顺序。
    """

    return cast(_SupportFacade, cast(object, import_module("cyc.support")))


def _materialization_inputs(
    support: _SupportFacade,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
) -> list[str]:
    """读取 support facade 的兼容 ABI 输入转口。"""
    # 跨模块 facade contract。
    return support._interface_abi_materialization_inputs(  # pyright: ignore[reportPrivateUsage]
        interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
    )


def _compile_to_exe(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    linker_capability: _LinkerCapability | None = None,
    profiler: _ArtifactProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    support = _support_facade()
    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    if linker_capability is None:
        linker_capability = support.require_in_process_linker(
            profiler=profiler, context="cy build executable generation"
        )
    elif not linker_capability.available:
        error_prefix = "cy build executable generation requires in-process executable linking"
        raise RuntimeError(f"{error_prefix}: {linker_capability.message}")
    dependency_objects = tuple(
        os.path.abspath(path) for path in (dependency_object_paths or ())
    )
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")
    ir_str = main_ir
    resolved_manifest = debug_manifest
    if ir_str is None:
        if debug_info:
            ir_str, resolved_manifest = support.compile_file_with_debug_manifest(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
        else:
            ir_str = support.compile_file(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
    linked_ir = support.link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_materialization_inputs(
            support,
            interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )

    exe_file = os.path.abspath(output or filepath.replace(".cy", ""))
    exe_parent = os.path.dirname(exe_file) or "."
    os.makedirs(exe_parent, exist_ok=True)
    if debug_info:
        debug_dir = os.path.join(exe_parent, ".cy-debug")
        os.makedirs(debug_dir, exist_ok=True)
        obj_file = os.path.join(debug_dir, os.path.basename(exe_file) + ".o")
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_exe", output=exe_file):
            support.link_exe(
                obj_file,
                exe_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
        if resolved_manifest is not None:
            _ = resolved_manifest.with_object_paths(
                (obj_file, *dependency_objects)
            ).write_json(f"{exe_file}.cy-debug.json")
        return exe_file
    with tempfile.TemporaryDirectory(prefix=".build-exe-", dir=exe_parent) as tmpdir:
        obj_file = os.path.join(tmpdir, os.path.basename(exe_file) + ".o")
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_exe", output=exe_file):
            support.link_exe(
                obj_file,
                exe_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
    return exe_file


def _compile_to_shared_library(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    linker_capability: _LinkerCapability | None = None,
    profiler: _ArtifactProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    """Compile a Cy module to a shared library without invoking external tools."""
    support = _support_facade()

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    if linker_capability is None:
        linker_capability = support.require_in_process_shared_library_linker(
            profiler=profiler,
            context="cy build shared-library generation",
        )
    elif not linker_capability.available:
        error_prefix = (
            "cy build shared-library generation requires in-process "
            "shared-library linking"
        )
        raise RuntimeError(f"{error_prefix}: {linker_capability.message}")
    dependency_objects = tuple(
        os.path.abspath(path) for path in (dependency_object_paths or ())
    )
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")
    ir_str = main_ir
    resolved_manifest = debug_manifest
    if ir_str is None:
        if debug_info:
            ir_str, resolved_manifest = support.compile_file_with_debug_manifest(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
        else:
            ir_str = support.compile_file(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
    linked_ir = support.link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_materialization_inputs(
            support,
            interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )

    shared_file = os.path.abspath(output or os.path.splitext(filepath)[0] + ".so")
    shared_parent = os.path.dirname(shared_file) or "."
    os.makedirs(shared_parent, exist_ok=True)
    if debug_info:
        debug_dir = os.path.join(shared_parent, ".cy-debug")
        os.makedirs(debug_dir, exist_ok=True)
        obj_file = os.path.join(debug_dir, os.path.basename(shared_file) + ".o")
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_shared_library", output=shared_file):
            support.link_shared_library(
                obj_file,
                shared_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
        if resolved_manifest is not None:
            _ = resolved_manifest.with_object_paths(
                (obj_file, *dependency_objects)
            ).write_json(f"{shared_file}.cy-debug.json")
        return shared_file
    with tempfile.TemporaryDirectory(
        prefix=".build-shared-", dir=shared_parent
    ) as tmpdir:
        obj_file = os.path.join(tmpdir, os.path.basename(shared_file) + ".o")
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_shared_library", output=shared_file):
            support.link_shared_library(
                obj_file,
                shared_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
    return shared_file


def _compile_to_object(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _ArtifactProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    """Compile a Cy module to a native object without invoking external tools."""
    support = _support_facade()

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    ir_str = main_ir
    resolved_manifest = debug_manifest
    if ir_str is None:
        if debug_info:
            ir_str, resolved_manifest = support.compile_file_with_debug_manifest(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
        else:
            ir_str = support.compile_file(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
    linked_ir = support.link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_materialization_inputs(
            support,
            interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )
    object_file = os.path.abspath(output or os.path.splitext(filepath)[0] + ".o")
    with profiler.stage(
        "build.emit_object", output=object_file, opt_level=normalized_opt_level
    ):
        support.emit_object(linked_ir, object_file, opt_level=normalized_opt_level)
    if debug_info and resolved_manifest is not None:
        _ = resolved_manifest.with_object_paths((object_file,)).write_json(
            f"{object_file}.cy-debug.json"
        )
    return object_file


def _compile_to_static_archive(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _ArtifactProfiler | None = None,
) -> str:
    """Compile a Cy module and dependency objects into a static archive."""
    support = _support_facade()

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    dependency_objects = tuple(
        os.path.abspath(path) for path in (dependency_object_paths or ())
    )
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")

    archive_file = os.path.abspath(output or os.path.splitext(filepath)[0] + ".a")
    archive_parent = os.path.dirname(archive_file) or "."
    os.makedirs(archive_parent, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".build-archive-", dir=archive_parent
    ) as tmpdir:
        object_file = os.path.join(
            tmpdir, os.path.splitext(os.path.basename(filepath))[0] + ".o"
        )
        _ = support.compile_to_object(
            filepath,
            object_file,
            main_ir=main_ir,
            dependency_ir_modules=dependency_ir_modules,
            interface_abi_materialization_ir_modules=_materialization_inputs(
                support,
                interface_abi_materialization_ir_modules,
                linkable_interface_abi_ir_modules,
            ),
            interface_abi_ir_modules=interface_abi_ir_modules,
            opt_level=normalized_opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
        with profiler.stage("build.create_static_archive", output=archive_file):
            _ = support.create_static_archive_in_process(
                archive_file,
                (object_file, *dependency_objects),
                profiler=profiler,
            )
    return archive_file


def _emit_object(
    ir_str: str, output_path: str, *, opt_level: str | int | None = 0
) -> None:
    support = _support_facade()
    normalized_opt_level = parse_optimization_level(opt_level)
    lljit = support.load_lljit()
    try:
        _ = lljit.emit_object_file(
            ir_str,
            output_path,
            opt_level=normalized_opt_level,
            module_name=os.path.basename(output_path) or "<cy-object>",
        )
        return
    except _native_backend_failures() as exc:
        raise RuntimeError("native LLJIT object emission failed") from exc


# 公开 artifact 编排 contract；旧私有函数保留以兼容现有 facade 与 patch seam。
compile_to_exe = _compile_to_exe
compile_to_object = _compile_to_object
compile_to_shared_library = _compile_to_shared_library
compile_to_static_archive = _compile_to_static_archive
emit_object = _emit_object
