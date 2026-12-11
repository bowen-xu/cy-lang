"""Verify resolved zero-value calls and class construction determination during re-inference."""

from typing import cast

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirNameRef,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.inference_state import InferenceStateResetMixin
from cyc.mir.constructors import ConstructorCallLoweringHost, constructor_class_for_call


class _ConstructorHost:
    _classes: dict[str, HirClass]

    def __init__(self, cls: HirClass) -> None:
        self._classes = {cls.name: cls}


def test_zero_call_metadata_prevents_class_guess_and_resets_for_reinference() -> None:
    cls = HirClass(name="Box")
    declaration = HirVarDecl(name="T")
    declaration.resolved_type = HirTypeObjectType(inner=HirUnresolvedType(name="Box"))
    call = HirCall(callee=HirNameRef(name="T", resolved_def=declaration), args=[])
    call.is_type_object_zero_call = True
    host = cast(ConstructorCallLoweringHost, cast(object, _ConstructorHost(cls)))

    assert constructor_class_for_call(host, call) is None
    # Test internal state contracts maintained by the re-inference entry point.
    InferenceStateResetMixin()._clear_inference_state(call)  # pyright: ignore[reportPrivateUsage]
    assert not call.is_type_object_zero_call
    assert constructor_class_for_call(host, call) is cls


def test_monomorphizer_resets_zero_call_metadata_before_reinference() -> None:
    from cyc.hir.semantic_analysis.monomorphize import Monomorphizer

    declaration = HirVarDecl(name="T")
    declaration.resolved_type = HirTypeObjectType(inner=HirUnresolvedType(name="Box"))
    call = HirCall(callee=HirNameRef(name="T", resolved_def=declaration), args=[])
    call.is_type_object_zero_call = True

    # Directly check how the monomorphization cleanup entry point handles stale metadata.
    Monomorphizer()._clear_inferred(call)  # pyright: ignore[reportPrivateUsage]

    assert not call.is_type_object_zero_call


def test_specialization_clears_copied_default_only() -> None:
    import copy

    from cyc.hir.nodes import HirFunction, HirParam
    from cyc.hir.semantic_analysis import new_type_inferrer

    default = HirCall(callee=HirNameRef(name="T"), args=[])
    default.is_type_object_zero_call = True
    template = HirFunction(name="sample", params=[HirParam(name="x", default=default)])
    inferrer = new_type_inferrer()
    for clear in (
        inferrer.type_check_clear_inferred_function,
        # Verify the same cleanup contract for the generic call collaborator.
        inferrer._call_inference_analyzer._clear_inferred_function,  # pyright: ignore[reportPrivateUsage]
    ):
        instance = copy.deepcopy(template)
        clear(instance)
        instance_default = instance.params[0].default
        assert isinstance(instance_default, HirCall)
        assert not instance_default.is_type_object_zero_call
        assert default.is_type_object_zero_call
