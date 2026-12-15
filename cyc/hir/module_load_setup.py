"""Initial setup steps for HIR module loading.

This module only brings the current source module into a resolvable initial
state: recording declaration provenance, injecting builtin and entry
declarations, and pre-declaring signature scopes. Recursive imports and
subsequent semantic analysis are orchestrated by ``cyc.hir.modules`` to avoid
back-dependencies on the orchestration root.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import cast

from cyc.hir.builder import HirBuilder
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirLiteral,
    HirModule,
    HirNode,
    HirPrimitiveType,
    HirScope,
    HirTypeAlias,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.overload_metadata import prepare_overload_metadata
from cyc.hir.scope_contract import SemanticScopeView

__all__: list[str] = [
    "inject_builtin_declarations",
    "inject_entry_declarations",
    "predeclare_signature_scope",
    "tag_module_origin",
]


def inject_builtin_declarations(
    hir_module: HirModule,
    builtins_hir: Mapping[str, Sequence[HirNode]],
) -> None:
    """Inject independent copies of target builtin declarations into the module.

    Only ``print`` is an implicit builtin for the current module; deep copying
    keeps each module's declarations, provenance, and subsequent type inference
    state isolated.

    Args:
        hir_module: HIR module to inject builtins into.
        builtins_hir: Declaration cache populated during the builtin compilation stage.
    """
    builtins: list[HirNode] = []
    for name, decls in builtins_hir.items():
        if name != "print":
            continue
        for decl in decls:
            builtins.append(copy.deepcopy(decl))
    hir_module.declarations = builtins + hir_module.declarations
    hir_module.body = builtins + hir_module.body


def inject_entry_declarations(
    hir_module: HirModule,
    module_name: str,
    runtime_name: str,
    builder: HirBuilder,
    *,
    include_module_name_global: bool = True,
) -> None:
    """Inject the ``__name__`` global variable and lambda helpers collected by the builder.

    Args:
        hir_module: Module currently being loaded.
        module_name: Logical name of the module.
        runtime_name: Runtime value of ``__name__``.
        builder: HIR builder used for the current module.
        include_module_name_global: Whether to materialize the ``__name__`` global.
    """
    if include_module_name_global:
        name_decl = HirVarDecl(
            name="__name__",
            initializer=HirLiteral(value=runtime_name, kind="str"),
            type_annotation=HirPrimitiveType(kind=PrimitiveKind.STR),
        )
        name_decl.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
        name_decl.provenance.origin_module_name = module_name
        name_decl.provenance.module_order = len(hir_module.body)
        hir_module.declarations.append(name_decl)
        hir_module.body.append(name_decl)
    for lam in builder.lambda_functions:
        lam.provenance.origin_module_name = module_name
        lam.provenance.module_order = len(hir_module.body)
        hir_module.declarations.append(lam)
        hir_module.body.append(lam)


def tag_module_origin(hir_module: HirModule) -> None:
    """Record the source module and stable ordering of top-level declarations and class members."""
    for index, decl in enumerate(hir_module.body):
        decl.provenance.origin_module_name = hir_module.name
        decl.provenance.origin_source_path = hir_module.source_path
        decl.provenance.origin_source_digest = hir_module.source_digest
        decl.provenance.module_order = index
        if isinstance(decl, HirClass):
            for member_index, member in enumerate(decl.members):
                member.provenance.origin_module_name = hir_module.name
                member.provenance.origin_source_path = hir_module.source_path
                member.provenance.origin_source_digest = hir_module.source_digest
                member.provenance.module_order = index
                member.provenance.class_member_order = member_index


def predeclare_signature_scope(hir_module: HirModule) -> None:
    """Build signature-level scopes and overload metadata required for import resolution."""
    prepare_overload_metadata(hir_module)
    scope = HirScope(parent=None)
    hir_module.scope = scope
    for decl in hir_module.declarations:
        if isinstance(decl, HirFunction):
            source_name = decl.source_name or decl.name
            _ = scope.add_definition(decl)
            scope.define(source_name, decl)
        elif isinstance(decl, HirClass):
            scope.define(decl.name, decl)
            cls_scope = HirScope(parent=scope)
            decl.scope = cast(
                "SemanticScopeView[HirNode, HirFunction]",
                cast(object, cls_scope),
            )
            for member in decl.members:
                if isinstance(member, HirFunction):
                    source_name = member.source_name or member.name
                    _ = cls_scope.add_definition(member)
                    cls_scope.define(source_name, member)
        elif isinstance(decl, (HirTypeAlias, HirVarDecl)):
            scope.define(decl.name, decl)
