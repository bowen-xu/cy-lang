"""Command-line front ends for `.cylib` packaging and inspection.

``cy build --emit cylib`` packages a module; ``cy inspect`` reads a `.cylib`
(either linkage) and can print its manifest, regenerate the `.cyi` stub, or
check an existing stub for staleness or tampering.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Final, cast

from cyc.cylib.archive import CylibArchive
from cyc.cylib.builder import (
    CylibBuilder,
    CylibBuildRequest,
    SolidifiedInterfaces,
    cyi_path_for,
)
from cyc.cylib.cyi_exporter import CyiStatus, render_cyi, verify_cyi
from cyc.cylib.errors import CylibError
from cyc.cylib.link_plan import discover_cylib_link_plan
from cyc.cylib.manifest import Linkage

__all__: list[str] = [
    "INSPECT_USAGE",
    "build_cylib_by_linkage_name",
    "build_cylib_file",
    "run_inspect",
]

INSPECT_USAGE: Final[str] = (
    "usage: cy inspect <lib.cylib> [--json]\n"
    "       cy inspect --emit-cyi <lib.cylib> [-o <out.cyi>]\n"
    "       cy inspect --check-cyi <stub.cyi> <lib.cylib>"
)
_EXIT_STALE_STUB: Final[int] = 3


def build_cylib_file(
    filepath: str,
    output: str | None,
    *,
    linkage: Linkage,
    opt_level: int,
    typeflow_return_gate: str,
    forced_dynamic: tuple[str, ...] = (),
    load_std_prelude: bool = True,
) -> str:
    """Package ``filepath`` into a `.cylib` (+ `.cyi`) and return the `.cylib` path.

    Forced-dynamic `.cylib` dependencies are converged into the new artifact so
    that it never depends on a `.cyd` cache at runtime.

    Raises:
        CylibError: If packaging fails.
        RuntimeError: If the import closure cannot be planned.
    """

    solidifier = None
    if forced_dynamic:
        plan = discover_cylib_link_plan(filepath, forced_dynamic=forced_dynamic)
        solidifier = plan.solidify_forced
    request = CylibBuildRequest(
        source_path=filepath,
        output_path=output,
        linkage=linkage,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        forced_dynamic_modules=forced_dynamic,
        solidified=SolidifiedInterfaces(),
        dynamic_dependency_solidifier=solidifier,
        load_std_prelude=load_std_prelude,
    )
    return CylibBuilder().build(request).cylib_path


def build_cylib_by_linkage_name(
    filepath: str,
    output: str | None,
    *,
    linkage_name: str,
    opt_level: int,
    typeflow_return_gate: str,
    forced_dynamic: tuple[str, ...] = (),
    load_std_prelude: bool = True,
) -> str:
    """Package ``filepath`` into a `.cylib` selecting linkage by ``"static"``/``"dynamic"``."""

    return build_cylib_file(
        filepath,
        output,
        linkage=Linkage(linkage_name),
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        forced_dynamic=forced_dynamic,
        load_std_prelude=load_std_prelude,
    )


def run_inspect(arguments: list[str]) -> int:
    """Execute ``cy inspect`` and return the process exit code."""

    try:
        if arguments[:1] == ["--emit-cyi"]:
            return _emit_cyi(arguments[1:])
        if arguments[:1] == ["--check-cyi"]:
            return _check_cyi(arguments[1:])
        if len(arguments) == 1 and not arguments[0].startswith("-"):
            return _describe(arguments[0], as_json=False)
        if len(arguments) == 2 and arguments[1] == "--json":
            return _describe(arguments[0], as_json=True)
    except CylibError as error:
        print(f"cy inspect: {error}", file=sys.stderr)
        return 1
    print(INSPECT_USAGE, file=sys.stderr)
    return 2


def _emit_cyi(arguments: list[str]) -> int:
    if len(arguments) == 1:
        cylib_path, output = arguments[0], None
    elif len(arguments) == 3 and arguments[1] == "-o":
        cylib_path, output = arguments[0], arguments[2]
    else:
        print(INSPECT_USAGE, file=sys.stderr)
        return 2
    archive = CylibArchive.read(cylib_path)
    text = render_cyi(archive.manifest, archive.fingerprint).text
    if output is None:
        output = cyi_path_for(os.path.abspath(cylib_path))
    if output == "-":
        _ = sys.stdout.write(text)
        return 0
    if os.path.exists(output):
        # Regeneration intentionally replaces hand edits of the read-only stub.
        os.chmod(output, 0o644)
    with open(output, "w", encoding="utf-8") as handle:
        _ = handle.write(text)
    os.chmod(output, 0o444)
    print(f"Wrote: {os.path.abspath(output)}")
    return 0


def _check_cyi(arguments: list[str]) -> int:
    if len(arguments) != 2:
        print(INSPECT_USAGE, file=sys.stderr)
        return 2
    stub_path, cylib_path = arguments
    archive = CylibArchive.read(cylib_path)
    with open(stub_path, encoding="utf-8") as handle:
        text = handle.read()
    verification = verify_cyi(text, archive.manifest, archive.fingerprint)
    print(f"{verification.status.value}: {verification.message}")
    return 0 if verification.status is CyiStatus.CURRENT else _EXIT_STALE_STUB


def _describe(cylib_path: str, *, as_json: bool) -> int:
    archive = CylibArchive.read(cylib_path)
    manifest = archive.manifest
    if as_json:
        summary = cast(dict[str, object], json.loads(manifest.to_json_bytes()))
        summary["fingerprint"] = archive.fingerprint
        summary["sections"] = sorted(archive.container.sections)
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0
    print(f"module:      {manifest.module_name}")
    print(f"linkage:     {manifest.linkage.value}")
    print(f"fingerprint: sha256:{archive.fingerprint}")
    print(f"target:      {manifest.target_triple}")
    print(f"sections:    {', '.join(sorted(archive.container.sections))}")
    print(f"classes:     {', '.join(c.name for c in manifest.classes) or '-'}")
    print(f"functions:   {', '.join(f.qualified_name for f in manifest.functions) or '-'}")
    print(f"exports:     {len(manifest.exported_symbols())} symbols")
    print(f"dynamic:     {len(manifest.dynamic_interfaces)} solidified interfaces")
    return 0
