"""Immutable input models shared across Cy CLI commands."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cyc.profiler import CompilerProfileConfig

__all__: list[str] = ['CommonCompilerOptions', 'DependencySourceArtifacts', 'LinkInputPaths']


@dataclass(frozen=True)
class LinkInputPaths:
    """Describe dependency IR, object file, and interface ABI inputs accepted by the link phase."""

    dependency_ir_paths: tuple[str, ...] = ()
    dependency_object_paths: tuple[str, ...] = ()
    dependency_source_paths: tuple[str, ...] = ()
    discover_dependency_source_imports: bool = False
    interface_abi_ir_paths: tuple[str, ...] = ()
    # Modules whose `.cylib` the caller forces onto the dynamic rail (`.cyd`).
    forced_dynamic_modules: tuple[str, ...] = ()

@dataclass(frozen=True)
class DependencySourceArtifacts:
    """Store object and interface ABI artifacts produced by building dependency sources."""

    object_paths: tuple[str, ...] = ()
    interface_abi_irs: tuple[str, ...] = ()

@dataclass(frozen=True)
class CommonCompilerOptions:
    """Store options shared by CLI subcommands.

    Covers compilation, debug, profile, diagnostic, and TypeFlow settings.
    """

    opt_level: int = 0
    debug_info: bool = False
    profile_config: CompilerProfileConfig | None = None
    link_inputs: LinkInputPaths = LinkInputPaths()
    typeflow_return_gate: str = "off"
    no_std: bool = False
    # When set, a failed compilation additionally writes its diagnostic as JSON to this file.
    diagnostics_json_path: str | None = None
    # When set, `build` and `run` rebuild even if the target is already up to date.
    force_build: bool = False
    # When set, `build` and `run` say why the target is rebuilt or left alone.
    explain: bool = False
    # When set, `build` and `run` rebuild a target the cache would keep and compare what
    # comes out with what it kept.
    verify_cache: bool = False
