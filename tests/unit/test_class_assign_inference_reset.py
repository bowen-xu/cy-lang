"""Verify that re-inference does not reuse stale class assignment resolution results."""

from __future__ import annotations

import copy
from typing import cast

from cyc.hir.class_assignment import clear_resolved_class_assignment
from cyc.hir.nodes import (
    HirAssign,
    HirExpression,
    HirFunction,
    HirGenericParam,
    HirLiteral,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirStatement,
    HirSubscript,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis import new_type_inferrer
from cyc.hir.semantic_analysis.inference_state import InferenceStateResetMixin
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer


def _template() -> HirFunction:
    assign_function = HirFunction(name="Box____assign__")
    value = HirNameRef(name="value")
    param = HirParam(name="value")
    param.class_assign_function = assign_function
    param.class_assign_arguments = [value]
    declaration = HirVarDecl(name="copied", initializer=value)
    declaration.class_assign_function = assign_function
    declaration.class_assign_arguments = [value]
    assignment = HirAssign(target=HirNameRef(name="target"), value=value)
    assignment.class_assign_function = assign_function
    assignment.class_assign_arguments = [value]
    return HirFunction(
        name="sample",
        params=[param],
        body=[declaration, assignment],
        generic_params=[HirGenericParam(name="T")],
    )


def _assert_assignments_cleared(function: HirFunction) -> None:
    param = function.params[0]
    declaration, assignment = function.body[:2]
    assert isinstance(declaration, HirVarDecl)
    assert isinstance(assignment, HirAssign)
    assert param.class_assign_function is None
    assert not param.class_assign_arguments
    assert declaration.class_assign_function is None
    assert not declaration.class_assign_arguments
    assert assignment.class_assign_function is None
    assert not assignment.class_assign_arguments


def _assert_template_preserved(function: HirFunction) -> None:
    param = function.params[0]
    declaration, assignment = function.body[:2]
    assert isinstance(declaration, HirVarDecl)
    assert isinstance(assignment, HirAssign)
    assert param.class_assign_function is not None and param.class_assign_arguments
    assert (
        declaration.class_assign_function is not None
        and declaration.class_assign_arguments
    )
    assert (
        assignment.class_assign_function is not None
        and assignment.class_assign_arguments
    )


def test_direct_reinference_reset_clears_owned_metadata() -> None:
    instance = _template()
    InferenceStateResetMixin()._clear_inference_state(instance)  # pyright: ignore[reportPrivateUsage]  # Verify re-inference entry point
    _assert_assignments_cleared(instance)


def test_both_specialization_reinference_entries_clear_only_instance() -> None:
    template = _template()
    inferrer = new_type_inferrer()
    for clear in (
        inferrer.type_check_clear_inferred_function,
        inferrer._call_inference_analyzer._clear_inferred_function,  # pyright: ignore[reportPrivateUsage]  # Verify another inference collaborator
    ):
        instance = copy.deepcopy(template)
        clear(instance)
        _assert_assignments_cleared(instance)
        _assert_template_preserved(template)


def test_post_inference_generic_instance_does_not_keep_template_assignments() -> None:
    template = _template()
    instance = Monomorphizer()._get_or_create_instance(  # pyright: ignore[reportPrivateUsage]  # Verify post-monomorphization copy boundary
        template, {"T": HirPrimitiveType(kind=PrimitiveKind.INT64)}
    )
    _assert_assignments_cleared(instance)
    _assert_template_preserved(template)


def test_post_inference_varargs_instance_does_not_keep_template_assignments() -> None:
    template = _template()
    template.generic_params = []
    template.params.append(HirParam(name="items", is_args=True))
    instance = Monomorphizer()._get_or_create_varargs_instance(template, [])  # pyright: ignore[reportPrivateUsage]  # Verify variadic instance copy boundary
    assert instance is not None
    _assert_assignments_cleared(instance)
    _assert_template_preserved(template)


def test_reanalysis_clears_old_hook_when_new_case_has_no_hook() -> None:
    inferrer = new_type_inferrer()
    old_assign = HirFunction(name="Box____assign__")
    declaration = HirVarDecl(name="empty", initializer=None)
    declaration.class_assign_function = old_assign
    declaration.class_assign_arguments = [HirNameRef(name="old_source")]
    inferrer._resolve_class_assign_initializer(declaration)  # pyright: ignore[reportPrivateUsage]  # Verify declaration re-resolution entry point
    assert declaration.class_assign_function is None
    assert not declaration.class_assign_arguments

    target = HirSubscript(
        obj=HirNameRef(name="items"), index=HirLiteral(value=0, kind="int")
    )
    target.resolved_setitem = HirFunction(name="Items____setitem__")
    assignment = HirAssign(target=target, value=HirNameRef(name="new_source"))
    assignment.class_assign_function = old_assign
    assignment.class_assign_arguments = [HirNameRef(name="old_source")]
    inferrer._resolve_class_assignment(assignment)  # pyright: ignore[reportPrivateUsage]  # Verify setitem re-resolution entry point
    assert assignment.class_assign_function is None
    assert not assignment.class_assign_arguments

    param = HirParam(
        name="value", type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64)
    )
    param.class_assign_function = old_assign
    param.class_assign_arguments = [HirNameRef(name="old_source")]
    inferrer._resolve_class_value_param_assign(  # pyright: ignore[reportPrivateUsage]  # Verify parameter re-resolution entry point
        HirFunction(name="plain", params=[param])
    )
    assert param.class_assign_function is None
    assert not param.class_assign_arguments


def test_post_inference_instance_clears_nested_function_parameter_metadata() -> None:
    template = _template()
    nested_param = HirParam(name="inner")
    nested_param.class_assign_function = HirFunction(name="Box____assign__")
    nested_param.class_assign_arguments = [HirNameRef(name="old_source")]
    # Grammar allows nested declarations in function bodies; HIR body currently annotates only HirStatement.
    nested_declaration = HirFunction(name="nested", params=[nested_param])
    template.body.append(cast(HirStatement, cast(object, nested_declaration)))
    instance = Monomorphizer()._get_or_create_instance(  # pyright: ignore[reportPrivateUsage]  # Verify nested function instance cleanup
        template, {"T": HirPrimitiveType(kind=PrimitiveKind.INT64)}
    )
    nested = instance.body[-1]
    assert isinstance(nested, HirFunction)
    assert nested.params[0].class_assign_function is None
    assert not nested.params[0].class_assign_arguments
    assert nested_param.class_assign_function is not None
    assert nested_param.class_assign_arguments


def test_reset_does_not_mutate_another_owners_shared_arguments() -> None:
    shared: list[HirExpression] = [HirNameRef(name="source")]
    first = HirVarDecl(name="first", initializer=shared[0])
    second = HirVarDecl(name="second", initializer=shared[0])
    first.class_assign_arguments = shared
    second.class_assign_arguments = shared
    first.class_assign_function = HirFunction(name="Box____assign__")
    second.class_assign_function = first.class_assign_function

    clear_resolved_class_assignment(first)

    assert first.class_assign_arguments == []
    assert second.class_assign_arguments is shared
    assert len(shared) == 1
    assert second.class_assign_function is not None
