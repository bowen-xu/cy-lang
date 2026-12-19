"""CLI-facing build targets and the ``cy cache`` maintenance subcommands.

This module is the seam between the command line and ``cyc.cache``: it maps CLI options
to the factors that identify a build target, names the files the command line passes as
explicit inputs, and implements ``cy cache``. The driver itself stays unaware of CLI
option models.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Sequence

from cyc.cache import BuildTarget, CacheStatus, DependencyTarget
from cyc.cache.compiler_identity import native_toolchain_fingerprint
from cyc.cache.target_stamp import (
    BUILD_KIND,
    RUN_KIND,
    ArtifactDigest,
    TargetIdentity,
)
from cyc.cache.target_store import DEFAULT_PRUNE_DAYS, TargetStore
from cyc.cache_root import build_cache_enabled
from cyc.compilation_inputs import file_sha256
from cyc.compiler_identity import distribution_fingerprint
from cyc.main_models import CommonCompilerOptions, LinkInputPaths
from cyc.main_options import usage_error
from cyc.support_artifacts import debug_sidecar_paths, default_artifact_path

__all__: list[str] = [
    "build_artifact_paths",
    "build_cache_enabled",
    "build_target_for",
    "changed_cached_artifact",
    "check_cache_options",
    "dependency_target_for",
    "explicit_input_paths",
    "record_build_result",
    "record_dependency_object",
    "record_run_result",
    "run_cache_command",
    "run_target_for",
    "target_or_none",
]

_IR_BACKEND_ENV: str = "CY_LLJIT_PRODUCER_BACKEND"
_BYTES_PER_MIB: int = 1024 * 1024
_CACHE_USAGE: str = """cy cache expects one of:
  cy cache status             show the cache root and the size of each directory
  cy cache prune [--days N]   drop stamps of removed targets and dependency sources,
                              and cache entries unused for N days
  cy cache clear              remove every compiler cache directory"""
_ABI_SIDECAR_SUFFIXES: tuple[str, ...] = (".interface.ll", ".cyabi.ll")


def target_or_none(create: Callable[[], BuildTarget]) -> BuildTarget | None:
    """Return the target built by ``create``, or ``None`` when its key cannot be computed.

    Keying a target needs the native toolchain. Without it no build can run, and the
    normal build path reports that with its own diagnostic, so the driver steps aside
    instead of failing first with a less useful error.

    Args:
        create: Builds the target, for example ``build_target_for`` with bound arguments.

    Returns:
        The target, or ``None`` when the LLJIT package or native library is unavailable.
    """

    try:
        return create()
    except (ImportError, OSError):
        return None


def check_cache_options(
    options: CommonCompilerOptions, *, emit: str = "executable"
) -> None:
    """Stop with a usage error when ``--verify-cache`` has nothing to compare.

    Args:
        options: Options of a ``build`` or ``run`` command.
        emit: What ``build`` emits; ``run`` leaves the default.

    Raises:
        SystemExit: With status 1 after the usage error was reported.
    """

    if not options.verify_cache:
        return
    if options.force_build:
        usage_error("--verify-cache rebuilds on its own; leave out --force-build")
    if not build_cache_enabled():
        usage_error(
            "--verify-cache needs the build cache, which CY_BUILD_CACHE=0 turns off"
        )
    if emit == "static-archive":
        usage_error(
            "--verify-cache cannot compare a static archive, because two identical "
            + "builds of one do not produce the same bytes"
        )


def explicit_input_paths(link_inputs: LinkInputPaths) -> tuple[str, ...]:
    """Return every input file the command line names, including ABI sidecars.

    Dependency objects are consumed together with the first ABI sidecar found next to
    them, so every sidecar candidate that exists takes part in freshness checks.

    Args:
        link_inputs: Explicit link inputs parsed from the command line.

    Returns:
        Absolute paths in command-line order, without duplicates.
    """

    paths: list[str] = [
        *link_inputs.dependency_ir_paths,
        *link_inputs.dependency_object_paths,
        *link_inputs.dependency_source_paths,
        *link_inputs.interface_abi_ir_paths,
    ]
    for object_path in link_inputs.dependency_object_paths:
        stem = os.path.splitext(object_path)[0]
        sidecars = [object_path + suffix for suffix in _ABI_SIDECAR_SUFFIXES]
        sidecars += [stem + suffix for suffix in _ABI_SIDECAR_SUFFIXES]
        paths.extend(sidecar for sidecar in sidecars if os.path.isfile(sidecar))
    return tuple(dict.fromkeys(os.path.abspath(path) for path in paths))


def build_target_for(
    filepath: str,
    output: str | None,
    *,
    emit: str,
    opt_level: int,
    debug_info: bool,
    no_std: bool,
    typeflow_return_gate: str,
    cylib_linkage: str,
    link_inputs: LinkInputPaths,
) -> BuildTarget:
    """Describe a ``cy build`` target.

    Args:
        filepath: Entry source path.
        output: Requested output path, or ``None`` for the default.
        emit: Build emit kind.
        opt_level: Optimization level actually in effect.
        debug_info: Whether debug information is emitted.
        no_std: Whether the `std` prelude is skipped.
        typeflow_return_gate: TypeFlow return-type gate mode.
        cylib_linkage: `.cylib` linkage requested for ``--emit cylib``.
        link_inputs: Explicit link inputs parsed from the command line.

    Returns:
        The target, ready for a freshness check.
    """

    artifact_path = default_artifact_path(filepath, output, emit=emit)
    factors = _common_key_factors(
        filepath,
        opt_level=opt_level,
        debug_info=debug_info,
        no_std=no_std,
        typeflow_return_gate=typeflow_return_gate,
        link_inputs=link_inputs,
    )
    factors.update(
        {
            "kind": BUILD_KIND,
            "output": artifact_path,
            "emit": emit,
            "cylib_linkage": cylib_linkage,
        }
    )
    return BuildTarget(
        identity=TargetIdentity(
            kind=BUILD_KIND,
            entry_path=os.path.abspath(filepath),
            output_path=artifact_path,
            working_directory=os.getcwd(),
        ),
        key_factors=factors,
        explicit_inputs=explicit_input_paths(link_inputs),
    )


def run_target_for(
    filepath: str,
    *,
    opt_level: int,
    debug_info: bool,
    no_std: bool,
    typeflow_return_gate: str,
    link_inputs: LinkInputPaths,
) -> BuildTarget:
    """Describe a ``cy run`` target, whose cached artifact is the linked IR image.

    Args:
        filepath: Entry source path.
        opt_level: Optimization level actually in effect.
        debug_info: Whether debug information is emitted.
        no_std: Whether the `std` prelude is skipped.
        typeflow_return_gate: TypeFlow return-type gate mode.
        link_inputs: Explicit link inputs parsed from the command line.

    Returns:
        The target, ready for a freshness check.
    """

    factors = _common_key_factors(
        filepath,
        opt_level=opt_level,
        debug_info=debug_info,
        no_std=no_std,
        typeflow_return_gate=typeflow_return_gate,
        link_inputs=link_inputs,
    )
    factors["kind"] = RUN_KIND
    return BuildTarget(
        identity=TargetIdentity(
            kind=RUN_KIND,
            entry_path=os.path.abspath(filepath),
            output_path="",
            working_directory=os.getcwd(),
        ),
        key_factors=factors,
        explicit_inputs=explicit_input_paths(link_inputs),
    )


def dependency_target_for(
    source_path: str,
    *,
    opt_level: int,
    typeflow_return_gate: str,
    externalize_imports: bool,
    qualify_public_functions: bool,
) -> DependencyTarget:
    """Describe the object a build emits for one dependency source.

    Args:
        source_path: Dependency source file named by ``--dependency-source`` or found by
            ``--dependency-source-imports``.
        opt_level: Optimization level actually in effect.
        typeflow_return_gate: TypeFlow return-type gate mode.
        externalize_imports: Whether the dependency's own imports stay external.
        qualify_public_functions: Whether public functions get module-qualified symbols.

    Returns:
        The target, ready for a reuse check.

    Raises:
        ModuleNotFoundError: If neither the workspace nor an installed LLJIT is usable.
    """

    factors = {
        "opt_level": str(opt_level),
        "typeflow_return_gate": typeflow_return_gate,
        "externalize_imports": str(externalize_imports),
        "qualify_public_functions": str(qualify_public_functions),
        "cwd": os.getcwd(),
        "ir_backend": os.environ.get(_IR_BACKEND_ENV, ""),
        "distribution": distribution_fingerprint(),
    }
    factors.update(native_toolchain_fingerprint())
    return DependencyTarget(source_path=source_path, key_factors=factors)


def build_artifact_paths(
    artifact_path: str, *, emit: str, debug_info: bool
) -> tuple[str, ...]:
    """Return the main artifact followed by the sidecars a debug build writes."""

    sidecars = debug_sidecar_paths(artifact_path, emit=emit, debug_info=debug_info)
    return (artifact_path, *sidecars)


def changed_cached_artifact(
    recorded: Sequence[ArtifactDigest], produced: Sequence[str]
) -> str | None:
    """Return the first artifact a rebuild did not reproduce, if any.

    An artifact is reproduced when the rebuild wrote a file at its path with the
    content the stamp recorded.

    Args:
        recorded: Artifacts of the build the cache kept.
        produced: Paths the rebuild wrote.

    Returns:
        Path of the first recorded artifact that differs or was not produced again.
    """

    rebuilt = {os.path.abspath(path): file_sha256(path) for path in produced}
    for artifact in recorded:
        if rebuilt.get(artifact.path) != artifact.sha256:
            return artifact.path
    return None


def record_build_result(target: BuildTarget, artifacts: Sequence[str]) -> None:
    """Record a successful ``cy build`` without ever failing it.

    The artifacts are already valid when this runs, so a cache that cannot be written
    only costs the next build a recompile; that is reported instead of raised.
    """

    try:
        recorded = target.record(artifacts)
    except OSError as error:
        print(f"Warning: build cache not updated: {error}", file=sys.stderr)
        return
    if recorded:
        _trim_cache(target)


def record_dependency_object(target: DependencyTarget) -> None:
    """Record the object a build emitted for a dependency source without ever failing it."""

    try:
        _ = target.record()
    except OSError as error:
        print(f"Warning: build cache not updated: {error}", file=sys.stderr)


def record_run_result(target: BuildTarget, image: str) -> None:
    """Store the linked image of a successful ``cy run`` without ever failing it."""

    try:
        image_path = target.save_run_image(image)
        recorded = target.record((image_path,))
    except OSError as error:
        print(f"Warning: build cache not updated: {error}", file=sys.stderr)
        return
    if recorded:
        _trim_cache(target)


def _trim_cache(target: BuildTarget) -> None:
    try:
        target.trim_cache()
    except OSError as error:
        print(f"Warning: build cache not trimmed: {error}", file=sys.stderr)


def run_cache_command(args: Sequence[str]) -> int:
    """Implement ``cy cache status | prune | clear``.

    Args:
        args: Arguments after ``cy cache``.

    Returns:
        Process exit code.
    """

    store = TargetStore()
    if list(args) == ["status"]:
        _print_status(store.status())
        return 0
    if args[:1] == ["prune"]:
        days = _prune_days(args[1:])
        if days is None:
            return 1
        report = store.prune(days=days)
        stamps = report.removed_stamps
        directories = report.removed_directories
        freed = report.freed_bytes / _BYTES_PER_MIB
        print(
            f"Removed {stamps} stale build stamp(s) and {directories} "
            + f"unused cache entry(ies); freed {freed:.1f} MiB"
        )
        return 0
    if list(args) == ["clear"]:
        removed = store.clear()
        print(f"Removed: {', '.join(removed)}" if removed else "Cache is already empty")
        return 0
    print(_CACHE_USAGE, file=sys.stderr)
    return 1


def _common_key_factors(
    filepath: str,
    *,
    opt_level: int,
    debug_info: bool,
    no_std: bool,
    typeflow_return_gate: str,
    link_inputs: LinkInputPaths,
) -> dict[str, str]:
    """Return the factors shared by every target kind."""

    factors = {
        "entry": os.path.abspath(filepath),
        "cwd": os.getcwd(),
        "opt_level": str(opt_level),
        "debug_info": str(debug_info),
        "no_std": str(no_std),
        "typeflow_return_gate": typeflow_return_gate,
        "dependency_ir": _joined(link_inputs.dependency_ir_paths),
        "dependency_objects": _joined(link_inputs.dependency_object_paths),
        "dependency_sources": _joined(link_inputs.dependency_source_paths),
        "interface_abi_ir": _joined(link_inputs.interface_abi_ir_paths),
        "discover_dependency_source_imports": str(
            link_inputs.discover_dependency_source_imports
        ),
        "forced_dynamic": ",".join(sorted(link_inputs.forced_dynamic_modules)),
        "ir_backend": os.environ.get(_IR_BACKEND_ENV, ""),
        "distribution": distribution_fingerprint(),
    }
    factors.update(native_toolchain_fingerprint())
    return factors


def _joined(paths: Sequence[str]) -> str:
    return "\n".join(os.path.abspath(path) for path in paths)


def _prune_days(args: Sequence[str]) -> int | None:
    """Return the prune age in days, or ``None`` when the arguments are invalid."""

    if not args:
        return DEFAULT_PRUNE_DAYS
    if len(args) == 2 and args[0] == "--days":
        value = args[1]
    elif len(args) == 1 and args[0].startswith("--days="):
        value = args[0].split("=", 1)[1]
    else:
        value = ""
    if not value.isdigit():
        print(_CACHE_USAGE, file=sys.stderr)
        return None
    return int(value)


def _print_status(status: CacheStatus) -> None:
    print(f"cache root: {status.root}")
    if not status.directories:
        print("  (empty)")
    for entry in status.directories:
        size = entry.byte_size / _BYTES_PER_MIB
        print(f"  {entry.name:<20} {entry.file_count:>7} files {size:8.1f} MiB")
