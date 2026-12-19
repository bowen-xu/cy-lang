"""Automatic standard library prelude loading and on-demand `.cylib` linking.

Loads public declarations (`slice`, `str`, ...) from the precompiled
`stdlib/std.cylib` archive without ever consulting `stdlib/std.cyi` for ABI
or layout, while preserving `std.cyi` source spans for LSP navigation.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from threading import Lock
from typing import Final, TypeAlias, cast

from cyc.cylib.archive import CylibArchive
from cyc.cylib.cyi_exporter import cyi_path_for
from cyc.cylib.errors import CylibError
from cyc.cylib.loader import (
    materialize_template,
    open_cylib,
    remap_hir_provenance_to_cyi,
)
from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.hir_artifact_cache import (
    UNUSABLE_ARTIFACT_ERRORS,
    load_hir_artifact,
    store_hir_artifact,
)
from cyc.hir.location_pickle import dumps as pickle_declaration
from cyc.hir.location_pickle import loads as unpickle_declaration
from cyc.hir.module_load_setup import tag_module_origin
from cyc.hir.nodes import HirClass, HirFunction, HirModule, HirNode, HirVarDecl

__all__: list[str] = [
    "STDLIB_DIR",
    "STD_CYLIB_PATH",
    "clear_std_prelude_cache",
    "inject_std_prelude",
    "ir_declares_unresolved_std_symbols",
    "load_std_prelude_declarations",
    "std_provider_ir_for_linking",
]

PROJECT_ROOT: Final[str] = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
STDLIB_DIR: Final[str] = os.path.join(PROJECT_ROOT, "stdlib")
STD_CYLIB_PATH: Final[str] = os.path.join(STDLIB_DIR, "std.cylib")

_STD_DECLARE_RE: Final[re.Pattern[str]] = re.compile(
    r'^declare\s+[^@\n]*@(?:"(?P<quoted>std__[^"]+)"|(?P<bare>std__[\w.$]+))\s*\(',
    re.MULTILINE,
)
_STD_DEFINE_RE: Final[re.Pattern[str]] = re.compile(
    r'^define\s+[^@\n]*@(?:"(?P<quoted>std__[^"]+)"|(?P<bare>std__[\w.$]+))\s*\(',
    re.MULTILINE,
)
_PRELUDE_ARTIFACT: Final[str] = "std-prelude-hir"
_PreludeDeclarationNode: TypeAlias = HirClass | HirFunction | HirVarDecl


@dataclass(frozen=True, slots=True)
class _PreludeDeclaration:
    """One prelude declaration, kept as the bytes a module's own copy of it is loaded from.

    Loading a module's copy from bytes takes a fraction of the time deep-copying the
    declaration takes, and every module still gets nodes of its own. The bytes store
    source locations by value, and loading takes them from one shared table: they are
    immutable, and they are more than half of the objects of a copy.
    """

    name: str
    pickled: bytes


@dataclass(slots=True)
class _Prelude:
    """The prelude declarations of one ``std.cylib``.

    Attributes:
        declarations: What the copies of every module are loaded from.
        loaded: Copies that exist already and belong to no module yet, in the order of
            ``declarations``. Compiling the prelude leaves its declarations as such copies,
            and so does checking a stored entry, which loads every declaration once. The
            first module that asks takes them instead of loading its own.
        taking: Serializes taking ``loaded``, so that two modules loaded at the same time
            still never share a node.
    """

    declarations: tuple[_PreludeDeclaration, ...]
    loaded: tuple[HirNode, ...] | None
    taking: Lock = field(default_factory=Lock)


# Cache keyed by (absolute_cylib_path, mtime_ns, size) so rebuilds invalidate automatically.
_PRELUDE_CACHE: dict[tuple[str, int, int], _Prelude] = {}


def _prelude_input_key(archive: CylibArchive, cylib_path: str) -> tuple[str, str]:
    """Return what the prelude declarations of an archive are derived from.

    The declarations carry the path of the `.cyi` beside the archive, so that an editor can
    navigate to it. The same archive at another path therefore yields other declarations.
    """

    return archive.fingerprint, cyi_path_for(os.path.abspath(cylib_path))


def _load_prelude(cylib_path: str | None) -> _Prelude | None:
    """Return the prelude of a ``std.cylib``, loading or compiling it once per process."""

    resolved = _resolve_std_cylib_path(cylib_path)
    if resolved is None:
        return None
    try:
        stat_result = os.stat(resolved)
    except OSError:
        return None
    cache_key = (resolved, stat_result.st_mtime_ns, stat_result.st_size)
    cached = _PRELUDE_CACHE.get(cache_key)
    if cached is not None:
        return cached
    archive = open_cylib(resolved)
    input_key = _prelude_input_key(archive, resolved)
    prelude = _load_stored_prelude(input_key)
    if prelude is None:
        declarations, compiled = _compile_prelude(archive, resolved)
        store_hir_artifact(
            _PRELUDE_ARTIFACT,
            input_key,
            tuple(
                (declaration.name, declaration.pickled) for declaration in declarations
            ),
        )
        prelude = _Prelude(declarations, compiled)
    _PRELUDE_CACHE.clear()
    _PRELUDE_CACHE[cache_key] = prelude
    return prelude


def _load_stored_prelude(input_key: tuple[str, str]) -> _Prelude | None:
    """Return the prelude a previous process stored, or ``None`` when its entry is unusable."""

    payload = load_hir_artifact(_PRELUDE_ARTIFACT, input_key)
    if not isinstance(payload, tuple):
        return None
    declarations: list[_PreludeDeclaration] = []
    loaded: list[HirNode] = []
    for item in cast(tuple[object, ...], payload):
        if not isinstance(item, tuple):
            return None
        pair = cast(tuple[object, ...], item)
        if len(pair) != 2:
            return None
        name, pickled = pair
        if not isinstance(name, str) or not isinstance(pickled, bytes):
            return None
        try:
            declaration = unpickle_declaration(pickled)
        except UNUSABLE_ARTIFACT_ERRORS:
            # A stored declaration that cannot be loaded makes its entry unusable.
            return None
        if not isinstance(declaration, (HirClass, HirFunction, HirVarDecl)):
            return None
        if declaration.name != name:
            return None
        declarations.append(_PreludeDeclaration(name, pickled))
        loaded.append(declaration)
    return _Prelude(tuple(declarations), tuple(loaded))


def _compile_prelude(
    archive: CylibArchive, resolved: str
) -> tuple[tuple[_PreludeDeclaration, ...], tuple[_PreludeDeclarationNode, ...]]:
    """Compile the prelude of a ``std.cylib`` into declarations and their stored form."""

    materialized = materialize_template(archive, "std")
    with open(materialized.source_path, encoding="utf-8") as handle:
        template_source = handle.read()
    std_module = HirBuilder("std").visit(parse(template_source))
    if not isinstance(std_module, HirModule):
        raise CylibError(f"failed to parse std template from {resolved}")
    std_module.source_path = os.path.abspath(materialized.source_path)
    tag_module_origin(std_module)
    remap_hir_provenance_to_cyi(std_module, resolved)
    public_decls: list[_PreludeDeclarationNode] = []
    for decl in std_module.declarations:
        if decl.provenance.origin_module_name != "std":
            continue
        if isinstance(decl, HirClass) and (
            not decl.name.startswith("_") or bool(decl.generic_params)
        ):
            _mark_prelude_node(decl)
            public_decls.append(decl)
        elif isinstance(decl, HirFunction):
            name = decl.source_name or decl.name
            if not name.startswith("_") and name != "main" and not decl.is_lambda_function:
                _mark_prelude_node(decl)
                public_decls.append(decl)
        elif isinstance(decl, HirVarDecl) and not decl.name.startswith("_"):
            _mark_prelude_node(decl)
            public_decls.append(decl)

    result = tuple(public_decls)
    declarations = tuple(
        _PreludeDeclaration(
            declaration.name,
            pickle_declaration(declaration),
        )
        for declaration in result
    )
    return declarations, result


def _take_prelude_declarations(
    prelude: _Prelude, keep: Callable[[_PreludeDeclaration], bool]
) -> list[HirNode]:
    """Return a module's own copies of the prelude declarations ``keep`` selects."""

    with prelude.taking:
        loaded = prelude.loaded
        prelude.loaded = None
    if loaded is not None:
        return [
            declaration
            for declaration, entry in zip(loaded, prelude.declarations)
            if keep(entry)
        ]
    return [
        cast(HirNode, unpickle_declaration(entry.pickled))
        for entry in prelude.declarations
        if keep(entry)
    ]


def clear_std_prelude_cache() -> None:
    """Clear the cached prelude (intended for tests)."""

    _PRELUDE_CACHE.clear()


def _resolve_std_cylib_path(cylib_path: str | None = None) -> str | None:
    """Return the existing absolute path of `std.cylib`, or ``None`` if absent."""

    candidate = os.path.abspath(cylib_path or STD_CYLIB_PATH)
    if not os.path.isfile(candidate):
        return None
    return candidate


def _mark_prelude_node(node: HirNode) -> None:
    """Tag a declaration and its class members as originating from the `std` prelude."""

    node.provenance.is_std_prelude = True
    node.provenance.origin_module_name = "std"
    if isinstance(node, HirFunction):
        for param in node.params:
            param.provenance.is_std_prelude = True
            param.provenance.origin_module_name = "std"
    if isinstance(node, HirClass):
        for member in node.members:
            _mark_prelude_node(member)


def load_std_prelude_declarations(
    cylib_path: str | None = None,
) -> tuple[HirNode, ...]:
    """Return copies of the public HIR declarations of `stdlib/std.cylib`, for the caller alone.

    Only the fingerprinted binary `.cylib` container is read; `.cyi` files on
    disk are never consulted. The compiler injects the prelude through
    ``inject_std_prelude``; every call here hands out copies of their own.
    """

    prelude = _load_prelude(cylib_path)
    if prelude is None:
        return ()
    return tuple(_take_prelude_declarations(prelude, lambda declaration: True))


def inject_std_prelude(
    hir_module: HirModule,
    *,
    cylib_path: str | None = None,
) -> None:
    """Inject independent copies of the `std` prelude declarations into ``hir_module``.

    Any top-level declaration already defined by ``hir_module`` takes precedence
    over the corresponding prelude declaration.
    """

    prelude = _load_prelude(cylib_path)
    if prelude is None:
        return
    existing_names = {
        decl.name
        for decl in hir_module.declarations
        if isinstance(decl, (HirClass, HirFunction, HirVarDecl))
    }
    injected = _take_prelude_declarations(
        prelude, lambda declaration: declaration.name not in existing_names
    )
    if not injected:
        return
    hir_module.declarations = injected + hir_module.declarations
    hir_module.body = injected + hir_module.body


def ir_declares_unresolved_std_symbols(
    main_ir: str,
    *,
    defined_in: Sequence[str] = (),
) -> bool:
    """Return whether ``main_ir`` declares any ``std__*`` symbol not defined in ``defined_in``."""

    declared = {
        match.group("quoted") or match.group("bare")
        for match in _STD_DECLARE_RE.finditer(main_ir)
    }
    if not declared:
        return False
    defined: set[str] = {
        match.group("quoted") or match.group("bare")
        for match in _STD_DEFINE_RE.finditer(main_ir)
    }
    for ir_module in defined_in:
        for match in _STD_DEFINE_RE.finditer(ir_module):
            defined.add(match.group("quoted") or match.group("bare"))
    return bool(declared - defined)


def std_provider_ir_for_linking(cylib_path: str | None = None) -> str | None:
    """Return the precompiled LLVM IR payload from `stdlib/std.cylib` for linking."""

    resolved = _resolve_std_cylib_path(cylib_path)
    if resolved is None:
        return None
    try:
        archive = open_cylib(resolved)
    except CylibError:
        return None
    return archive.provider_ir
