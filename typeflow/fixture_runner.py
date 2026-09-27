"""fixtures 的第 5 个函数职责分片。"""

from __future__ import annotations

__all__ = ["run_fixture"]

from typing import Any

from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.engine import TypeFlowEngine, TypeFlowError
from typeflow.fixture_models import FixtureOutcome
from typeflow.functions import FunctionDef, ModuleDef

from .fixture_effects import (
    param_field_writes as _param_field_writes,
)
from .fixture_effects import (
    param_index_writes as _param_index_writes,
)
from .fixture_effects import (
    return_param_field_index as _return_param_field_index,
)
from .fixture_effects import (
    return_param_field_index_field as _return_param_field_index_field,
)
from .fixture_effects import (
    return_param_field_index_param as _return_param_field_index_param,
)
from .fixture_effects import (
    return_param_field_index_param_field as _return_param_field_index_param_field,
)
from .fixture_effects import (
    return_param_field_path as _return_param_field_path,
)
from .fixture_effects import (
    return_param_index as _return_param_index,
)
from .fixture_effects import (
    return_param_index_field as _return_param_index_field,
)
from .fixture_effects import (
    return_param_index_param as _return_param_index_param,
)
from .fixture_effects import (
    return_param_index_param_field as _return_param_index_param_field,
)
from .fixture_nodes import (
    optional_param_index as _optional_param_index,
)
from .fixture_nodes import (
    param as _param,
)
from .fixture_nodes import (
    param_index as _param_index,
)
from .fixture_nodes import (
    return_param_field as _return_param_field,
)
from .fixture_nodes import (
    stmts as _stmts,
)
from .fixture_state import (
    assert_fixture_const as _assert_fixture_const,
)
from .fixture_state import (
    initial_env as _initial_env,
)
from .fixture_state import (
    policy as _policy,
)
from .fixture_writes import (
    effects as _effects,
)
from .fixture_writes import (
    param_field_deletes as _param_field_deletes,
)
from .fixture_writes import (
    param_field_index_deletes as _param_field_index_deletes,
)
from .fixture_writes import (
    param_field_index_field_deletes as _param_field_index_field_deletes,
)
from .fixture_writes import (
    param_field_index_field_writes as _param_field_index_field_writes,
)
from .fixture_writes import (
    param_field_index_writes as _param_field_index_writes,
)
from .fixture_writes import (
    param_index_deletes as _param_index_deletes,
)
from .fixture_writes import (
    param_index_field_deletes as _param_index_field_deletes,
)
from .fixture_writes import (
    param_index_field_writes as _param_index_field_writes,
)
from .fixture_writes import (
    return_field_writes as _return_field_writes,
)


def run_fixture(spec: dict[str, Any]) -> FixtureOutcome:
    """运行一个声明式 TypeFlow fixture 并返回分析结果。"""
    engine = TypeFlowEngine(
        functions=tuple(_function(item) for item in spec.get("functions", ())),
        modules=tuple(_module(item) for item in spec.get("modules", ())),
        classes=tuple(_class(item) for item in spec.get("classes", ())),
        interfaces=tuple(_interface(item) for item in spec.get("interfaces", ())),
        type_aliases=spec.get("type_aliases"),
        policy=_policy(spec.get("policy")),
    )
    initial_env = _initial_env(spec.get("initial_env", {}))
    try:
        if "module" in spec:
            result = engine.analyze_module(
                spec["module"],
                _stmts(spec.get("statements", ())),
                initial_env=initial_env,
            )
        else:
            result = engine.analyze_cfg(
                _stmts(spec.get("statements", ())), initial_env=initial_env
            )
    except TypeFlowError as exc:
        if "error_contains" in spec:
            message = str(exc)
            if spec["error_contains"] not in message:
                raise AssertionError(
                    f"expected error containing {spec['error_contains']!r}, got {message!r}"
                ) from exc
            return FixtureOutcome(spec["name"], None, {}, (message,))
        raise
    if "error_contains" in spec:
        raise AssertionError(f"expected error containing {spec['error_contains']!r}")
    expected_return = spec.get("expect_return")
    if expected_return is not None and result.return_type != expected_return:
        raise AssertionError(
            f"expected return {expected_return!r}, got {result.return_type!r}"
        )
    if "expect_return_const" in spec:
        _assert_fixture_const(
            "return", result.return_value, spec["expect_return_const"]
        )
    bindings = {
        name: binding.storage_type or binding.value.type_set.to_storage_type()
        for name, binding in result.env.bindings.items()
    }
    for name, expected in spec.get("expect_bindings", {}).items():
        actual = bindings.get(name)
        if actual != expected:
            raise AssertionError(
                f"expected binding {name} storage {expected!r}, got {actual!r}"
            )
    for name, expected in spec.get("expect_unique_owned", {}).items():
        actual = bool(result.env.unique_owned_object_ids(name))
        if actual != bool(expected):
            raise AssertionError(
                f"expected binding {name} unique ownership {expected!r}, got {actual!r}"
            )
    for name, expected in spec.get("expect_moved", {}).items():
        binding = result.env.lookup(name)
        actual = binding.moved if binding is not None else None
        if actual != bool(expected):
            raise AssertionError(
                f"expected binding {name} moved {expected!r}, got {actual!r}"
            )
    for expected in spec.get("expect_diagnostics_contains", ()):
        if not any(expected in diagnostic for diagnostic in result.diagnostics):
            raise AssertionError(
                f"expected diagnostic containing {expected!r}, got {result.diagnostics!r}"
            )
    lowering_issues = tuple(
        f"{issue.subject}: {issue.message}" for issue in result.lowering_issues()
    )
    for expected in spec.get("expect_lowering_issues_contains", ()):
        if not any(expected in issue for issue in lowering_issues):
            raise AssertionError(
                f"expected lowering issue containing {expected!r}, got {lowering_issues!r}"
            )
    return FixtureOutcome(
        spec["name"], result.return_type, bindings, tuple(result.diagnostics)
    )


def _function(item: dict[str, Any]) -> FunctionDef:
    params = tuple(_param(param) for param in item.get("params", ()))
    param_names = tuple(param.name for param in params)
    return FunctionDef(
        name=item["name"],
        params=params,
        body=tuple(_stmts(item.get("body", ()))),
        return_annotation=item.get("return"),
        module=item.get("module"),
        type_params=tuple(item.get("type_params", ())),
        type_param_bounds=dict(item.get("type_param_bounds", {})),
        type_param_defaults=dict(item.get("type_param_defaults", {})),
        generic_bindings={
            str(name): str(annotation)
            for name, annotation in item.get("generic_bindings", {}).items()
        },
        declared_effects=_effects(item.get("effects"), param_names),
        external=bool(item.get("external", False)),
        declared_return_param=_optional_param_index(
            item.get("return_param"), param_names
        ),
        declared_return_param_contained=_optional_param_index(
            item.get("return_param_contained"), param_names
        ),
        declared_return_param_field=_return_param_field(
            item.get("return_param_field"), param_names
        ),
        declared_return_param_field_path=_return_param_field_path(
            item.get("return_param_field_path"), param_names
        ),
        declared_return_param_field_index=_return_param_field_index(
            item.get("return_param_field_index"), param_names
        ),
        declared_return_param_field_index_param=_return_param_field_index_param(
            item.get("return_param_field_index_param"), param_names
        ),
        declared_return_param_field_index_param_field=_return_param_field_index_param_field(
            item.get("return_param_field_index_param_field"), param_names
        ),
        declared_return_param_field_index_field=_return_param_field_index_field(
            item.get("return_param_field_index_field"), param_names
        ),
        declared_return_param_contained_field=_return_param_field(
            item.get("return_param_contained_field"), param_names
        ),
        declared_return_param_index=_return_param_index(
            item.get("return_param_index"), param_names
        ),
        declared_return_param_index_param=_return_param_index_param(
            item.get("return_param_index_param"), param_names
        ),
        declared_return_param_index_param_field=_return_param_index_param_field(
            item.get("return_param_index_param_field"), param_names
        ),
        declared_return_param_index_field=_return_param_index_field(
            item.get("return_param_index_field"), param_names
        ),
        declared_return_deref_param=_optional_param_index(
            item.get("return_deref_param"), param_names
        ),
        declared_param_field_writes=_param_field_writes(
            item.get("param_field_writes", ()), param_names
        ),
        declared_maybe_param_field_writes=_param_field_writes(
            item.get("maybe_param_field_writes", ()), param_names
        ),
        declared_param_index_writes=_param_index_writes(
            item.get("param_index_writes", ()), param_names
        ),
        declared_maybe_param_index_writes=_param_index_writes(
            item.get("maybe_param_index_writes", ()), param_names
        ),
        declared_param_field_index_writes=_param_field_index_writes(
            item.get("param_field_index_writes", ()), param_names
        ),
        declared_maybe_param_field_index_writes=_param_field_index_writes(
            item.get("maybe_param_field_index_writes", ()), param_names
        ),
        declared_param_index_field_writes=_param_index_field_writes(
            item.get("param_index_field_writes", ()), param_names
        ),
        declared_maybe_param_index_field_writes=_param_index_field_writes(
            item.get("maybe_param_index_field_writes", ()), param_names
        ),
        declared_param_field_index_field_writes=_param_field_index_field_writes(
            item.get("param_field_index_field_writes", ()), param_names
        ),
        declared_maybe_param_field_index_field_writes=_param_field_index_field_writes(
            item.get("maybe_param_field_index_field_writes", ()), param_names
        ),
        declared_param_contained_field_writes=_param_field_writes(
            item.get("param_contained_field_writes", ()), param_names
        ),
        declared_maybe_param_contained_field_writes=_param_field_writes(
            item.get("maybe_param_contained_field_writes", ()), param_names
        ),
        declared_param_field_deletes=_param_field_deletes(
            item.get("param_field_deletes", ()), param_names
        ),
        declared_param_index_deletes=_param_index_deletes(
            item.get("param_index_deletes", ()), param_names
        ),
        declared_param_field_index_deletes=_param_field_index_deletes(
            item.get("param_field_index_deletes", ()), param_names
        ),
        declared_param_index_field_deletes=_param_index_field_deletes(
            item.get("param_index_field_deletes", ()), param_names
        ),
        declared_param_field_index_field_deletes=_param_field_index_field_deletes(
            item.get("param_field_index_field_deletes", ()), param_names
        ),
        declared_maybe_param_deletes=frozenset(
            _param_index(param, param_names)
            for param in item.get("maybe_param_deletes", ())
        ),
        declared_maybe_param_field_deletes=_param_field_deletes(
            item.get("maybe_param_field_deletes", ()), param_names
        ),
        declared_maybe_param_index_deletes=_param_index_deletes(
            item.get("maybe_param_index_deletes", ()), param_names
        ),
        declared_maybe_param_field_index_deletes=_param_field_index_deletes(
            item.get("maybe_param_field_index_deletes", ()), param_names
        ),
        declared_maybe_param_index_field_deletes=_param_index_field_deletes(
            item.get("maybe_param_index_field_deletes", ()), param_names
        ),
        declared_maybe_param_field_index_field_deletes=_param_field_index_field_deletes(
            item.get("maybe_param_field_index_field_deletes", ()), param_names
        ),
        declared_return_field_writes=_return_field_writes(
            item.get("return_field_writes", {})
        ),
        declared_maybe_return_field_writes=_return_field_writes(
            item.get("maybe_return_field_writes", {})
        ),
        declared_global_writes={
            str(name): str(annotation)
            for name, annotation in item.get("global_writes", {}).items()
        },
        declared_maybe_global_writes={
            str(name): str(annotation)
            for name, annotation in item.get("maybe_global_writes", {}).items()
        },
    )


def _optional_int(item: Any) -> int | None:
    return None if item is None else int(item)


def _module(item: dict[str, Any]) -> ModuleDef:
    return ModuleDef(
        name=item["name"],
        functions=tuple(_function(function) for function in item.get("functions", ())),
        imports=tuple(item.get("imports", ())),
        globals=tuple(_stmts(item.get("globals", ()))),
        type_aliases=dict(item.get("type_aliases", {})),
        import_aliases=dict(item.get("import_aliases", {})),
        import_symbols=dict(item.get("import_symbols", {})),
        import_wildcards=tuple(item.get("import_wildcards", ())),
    )


def _class(item: dict[str, Any]) -> ClassDef:
    return ClassDef(
        name=item["name"],
        fields=tuple(
            FieldDef(field["name"], field["annotation"])
            for field in item.get("fields", ())
        ),
        methods=tuple(_function(method) for method in item.get("methods", ())),
        bases=tuple(item.get("bases", ())),
        implements=tuple(item.get("implements", ())),
        associated_types=dict(item.get("associated_types", {})),
        type_params=tuple(item.get("type_params", ())),
        type_param_defaults=dict(item.get("type_param_defaults", {})),
        type_param_bounds=dict(item.get("type_param_bounds", {})),
        module=item.get("module"),
    )


def _interface(item: dict[str, Any]) -> InterfaceDef:
    return InterfaceDef(
        name=item["name"],
        methods=tuple(_function(method) for method in item.get("methods", ())),
        associated_types=dict(item.get("associated_types", {})),
        bases=tuple(item.get("bases", ())),
        module=item.get("module"),
    )
