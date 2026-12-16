"""Initial types reported for parameters should distinguish regular parameters from variadic keyword parameters."""

from __future__ import annotations

import pytest

from cyc.hir import nodes as hir
from typeflow import Call, IndexAccess, Literal, Name, Return, TypeFlowEngine
from typeflow.adapters import CyHIRAdapter
from typeflow.reporting_hir_selection import _semantic_hir_function_initial_env
from typeflow.value_metadata import UNKNOWN_CONST


@pytest.mark.parametrize(
    ("param", "expected"),
    [
        (hir.HirParam("value", hir.HirPrimitiveType(hir.PrimitiveKind.INT64)), "int64"),
        (
            hir.HirParam(
                "args", hir.HirPrimitiveType(hir.PrimitiveKind.INT64), is_args=True
            ),
            "int64",
        ),
        (
            hir.HirParam(
                "kwargs", hir.HirPrimitiveType(hir.PrimitiveKind.INT64), is_kwargs=True
            ),
            "dict[str, int64]",
        ),
        (
            hir.HirParam(
                "kwargs",
                hir.HirGenericClassType(
                    "dict",
                    [
                        hir.HirUnresolvedType("str"),
                        hir.HirGenericClassType(
                            "list",
                            [hir.HirPrimitiveType(hir.PrimitiveKind.INT64)],
                        ),
                    ],
                ),
                is_kwargs=True,
            ),
            "dict[str, dict[str, list[int64]]]",
        ),
        (
            hir.HirParam(
                "kwargs",
                hir.HirTypeObjectType(hir.HirUnresolvedType("Box")),
                is_kwargs=True,
            ),
            "dict[str, type[Box]]",
        ),
        (
            hir.HirParam("value", hir.HirTypeObjectType(hir.HirUnresolvedType("Box"))),
            "type[Box]",
        ),
        (
            hir.HirParam("kwargs", hir.HirUnresolvedType("T"), is_kwargs=True),
            "dict[str, T]",
        ),
        (
            hir.HirParam(
                "kwargs",
                hir.HirRefType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64)),
                is_kwargs=True,
            ),
            "dict[str, ref[int64]]",
        ),
    ],
)
def test_initial_parameter_storage(param: hir.HirParam, expected: str) -> None:
    """The runtime storage of `**kw: T` is a dictionary containing T."""
    function = hir.HirFunction(name="f", params=[param])
    env = _semantic_hir_function_initial_env(function, adapter=CyHIRAdapter())
    binding = env.lookup(param.name)
    assert binding is not None
    assert binding.storage_type == expected
    assert binding.value.type_set.to_storage_type() == expected
    assert binding.value.param_ref_targets == frozenset()


@pytest.mark.parametrize("is_kwargs", [False, True])
def test_unannotated_initial_parameter_remains_unknown(is_kwargs: bool) -> None:
    """Unannotated parameters should not guess dictionary contents from argument types."""
    param = hir.HirParam("value", is_kwargs=is_kwargs)
    env = _semantic_hir_function_initial_env(
        hir.HirFunction(name="f", params=[param]), adapter=CyHIRAdapter()
    )
    binding = env.lookup("value")
    assert binding is not None
    assert binding.value.type_set.is_top


def test_normal_ref_parameter_keeps_reference_target() -> None:
    """Regular reference parameters preserve their original parameter-reference semantics."""
    param = hir.HirParam(
        "value", hir.HirRefType(hir.HirPrimitiveType(hir.PrimitiveKind.INT64))
    )
    env = _semantic_hir_function_initial_env(
        hir.HirFunction(name="f", params=[param]), adapter=CyHIRAdapter()
    )
    binding = env.lookup("value")
    assert binding is not None
    assert binding.storage_type == "ref[int64]"
    assert binding.value.param_ref_targets == frozenset({"value"})


def test_owner_receiver_and_kwargs_have_distinct_storage() -> None:
    """Method self inference and the independent source of the keyword dictionary do not overwrite each other."""
    function = hir.HirFunction(
        name="f",
        params=[
            hir.HirParam("self"),
            hir.HirParam(
                "kwargs", hir.HirPrimitiveType(hir.PrimitiveKind.INT64), is_kwargs=True
            ),
        ],
    )
    env = _semantic_hir_function_initial_env(
        function, adapter=CyHIRAdapter(), owner_class="Box"
    )
    receiver = env.lookup("self")
    kwargs = env.lookup("kwargs")
    assert receiver is not None and receiver.storage_type == "Box"
    assert kwargs is not None and kwargs.storage_type == "dict[str, int64]"


def test_kwargs_value_type_does_not_invent_keys_or_length() -> None:
    """When the element type is known, the actual keys and dictionary length remain unknown."""
    param = hir.HirParam(
        "kwargs", hir.HirPrimitiveType(hir.PrimitiveKind.INT64), is_kwargs=True
    )
    env = _semantic_hir_function_initial_env(
        hir.HirFunction(name="f", params=[param]), adapter=CyHIRAdapter()
    )
    item = TypeFlowEngine().analyze_cfg(
        [Return(IndexAccess(Name("kwargs"), Literal("a")))], initial_env=env
    )
    length = TypeFlowEngine().analyze_cfg(
        [Return(Call("len", (Name("kwargs"),)))], initial_env=env
    )
    assert item.return_type == "int64"
    assert item.return_value.const_value is UNKNOWN_CONST
    assert length.return_type == "int64"
    assert length.return_value.const_value is UNKNOWN_CONST
