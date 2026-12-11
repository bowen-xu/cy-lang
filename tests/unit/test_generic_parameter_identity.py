"""Generic parameter origin is used for clone normalization; distinct owners or unknown origins must not be merged."""

from __future__ import annotations

import copy

from cyc.hir.generic_binding import ResolvedGenericBindings
from cyc.hir.nodes import HirGenericParam, HirPrimitiveType, PrimitiveKind
from cyc.hir.provenance import GenericParameterIdentity, SourceDeclarationIdentity


def test_generic_parameter_identity_distinguishes_owner_and_parameter_index() -> None:
    source = SourceDeclarationIdentity("/source/dep.cy", "digest", "dep", 0, None)
    generic = HirGenericParam("T")
    generic.source_identity = GenericParameterIdentity(source, "class", 0)
    same = copy.deepcopy(generic)
    other_owner = copy.deepcopy(generic)
    other_owner.source_identity = GenericParameterIdentity(source, "function", 0)
    other_index = copy.deepcopy(generic)
    other_index.source_identity = GenericParameterIdentity(source, "class", 1)
    other_path = copy.deepcopy(generic)
    other_path.source_identity = GenericParameterIdentity(
        SourceDeclarationIdentity("/other/dep.cy", "digest", "dep", 0, None),
        "class",
        0,
    )
    other_digest = copy.deepcopy(generic)
    other_digest.source_identity = GenericParameterIdentity(
        SourceDeclarationIdentity("/source/dep.cy", "different", "dep", 0, None),
        "class",
        0,
    )
    bindings = ResolvedGenericBindings(
        {"T": HirPrimitiveType(PrimitiveKind.INT64)}, [generic]
    )

    assert bindings.contains_parameter(generic)
    assert bindings.contains_parameter(same)
    assert not bindings.contains_parameter(other_owner)
    assert not bindings.contains_parameter(other_index)
    assert not bindings.contains_parameter(other_path)
    assert not bindings.contains_parameter(other_digest)


def test_unknown_source_requires_same_parameter_object() -> None:
    generic = HirGenericParam("T")
    bindings = ResolvedGenericBindings(
        {"T": HirPrimitiveType(PrimitiveKind.INT64)}, [generic]
    )
    assert bindings.contains_parameter(generic)
    assert not bindings.contains_parameter(copy.deepcopy(generic))
