"""Function responsibility shard 5 for fixtures."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import cast

__all__ = ["run_fixture"]


from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.engine import TypeFlowEngine, TypeFlowError
from typeflow.engine_api import TypeFlowEngineAPI, TypeFlowEngineFactory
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


def _items(value: object) -> tuple[object, ...]:
    """Return a fixture sequence as a typed tuple."""

    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise TypeError(
            f"fixture field expects an iterable, got {type(value).__name__}"
        )
    return tuple(value)


def _record(value: object) -> dict[str, object]:
    """Return one fixture record mapping."""

    if not isinstance(value, dict):
        raise TypeError(f"fixture field expects an object, got {type(value).__name__}")
    return cast(dict[str, object], value)


def _records(value: object) -> tuple[dict[str, object], ...]:
    """Return a sequence of fixture record mappings."""

    return tuple(_record(item) for item in _items(value))


def _string(item: Mapping[str, object], key: str) -> str:
    """Read one required string fixture field."""

    value = item[key]
    if not isinstance(value, str):
        raise TypeError(f"fixture field {key!r} expects a string")
    return value


def _optional_string(item: Mapping[str, object], key: str) -> str | None:
    """Read one optional string fixture field."""

    value = item.get(key)
    if value is not None and not isinstance(value, str):
        raise TypeError(f"fixture field {key!r} expects a string or null")
    return value


def _strings(value: object) -> tuple[str, ...]:
    """Read a sequence of string fixture fields."""

    result: list[str] = []
    for item in _items(value):
        if not isinstance(item, str):
            raise TypeError("fixture string sequence contains a non-string value")
        result.append(item)
    return tuple(result)


def _string_dict(value: object) -> dict[str, str]:
    """Read a string-to-string fixture mapping."""

    if not isinstance(value, dict):
        raise TypeError("fixture mapping expects an object")
    mapping = cast(dict[str, object], value)
    return {str(key): str(item) for key, item in mapping.items()}


def _optional_string_dict(value: object) -> dict[str, str | None]:
    """Read a string-to-optional-string fixture mapping."""

    if not isinstance(value, dict):
        raise TypeError("fixture mapping expects an object")
    mapping = cast(dict[str, object], value)
    return {
        str(key): None if item is None else str(item) for key, item in mapping.items()
    }


def _object_dict(value: object) -> dict[str, object]:
    """Read a string-to-object fixture mapping."""

    if not isinstance(value, dict):
        raise TypeError("fixture mapping expects an object")
    return cast(dict[str, object], value)


def _optional_object_dict(value: object) -> dict[str, object] | None:
    """Read an optional object mapping fixture field."""

    return None if value is None else _object_dict(value)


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


def run_fixture(spec: dict[str, object]) -> FixtureOutcome:
    """Run a declarative TypeFlow fixture and return the analysis result."""
    engine_factory = cast(TypeFlowEngineFactory, cast(object, TypeFlowEngine))
    engine: TypeFlowEngineAPI = engine_factory(
        functions=tuple(
            _function(item) for item in _records(spec.get("functions", ()))
        ),
        modules=tuple(_module(item) for item in _records(spec.get("modules", ()))),
        classes=tuple(_class(item) for item in _records(spec.get("classes", ()))),
        interfaces=tuple(
            _interface(item) for item in _records(spec.get("interfaces", ()))
        ),
        type_aliases=_string_dict(spec["type_aliases"])
        if "type_aliases" in spec
        else None,
        policy=_policy(_object_dict(spec["policy"]) if "policy" in spec else None),
    )
    initial_env = _initial_env(_string_dict(spec.get("initial_env", {})))
    try:
        if "module" in spec:
            result = engine.analyze_module(
                _string(spec, "module"),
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
            error_contains = _string(spec, "error_contains")
            if error_contains not in message:
                raise AssertionError(
                    f"expected error containing {error_contains!r}, got {message!r}"
                ) from exc
            return FixtureOutcome(_string(spec, "name"), None, {}, (message,))
        raise
    if "error_contains" in spec:
        raise AssertionError(
            f"expected error containing {_string(spec, 'error_contains')!r}"
        )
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
    for name, expected in _string_dict(spec.get("expect_bindings", {})).items():
        actual = bindings.get(name)
        if actual != expected:
            raise AssertionError(
                f"expected binding {name} storage {expected!r}, got {actual!r}"
            )
    for name, expected in _object_dict(spec.get("expect_unique_owned", {})).items():
        actual = bool(result.env.unique_owned_object_ids(name))
        if actual != bool(expected):
            raise AssertionError(
                f"expected binding {name} unique ownership {expected!r}, got {actual!r}"
            )
    for name, expected in _object_dict(spec.get("expect_moved", {})).items():
        binding = result.env.lookup(name)
        actual = binding.moved if binding is not None else None
        if actual != bool(expected):
            raise AssertionError(
                f"expected binding {name} moved {expected!r}, got {actual!r}"
            )
    for expected in _strings(spec.get("expect_diagnostics_contains", ())):
        if not any(expected in diagnostic for diagnostic in result.diagnostics):
            raise AssertionError(
                f"expected diagnostic containing {expected!r}, got {result.diagnostics!r}"
            )
    lowering_issues = tuple(
        f"{issue.subject}: {issue.message}" for issue in result.lowering_issues()
    )
    for expected in _strings(spec.get("expect_lowering_issues_contains", ())):
        if not any(expected in issue for issue in lowering_issues):
            raise AssertionError(
                f"expected lowering issue containing {expected!r}, got {lowering_issues!r}"
            )
    return FixtureOutcome(
        _string(spec, "name"), result.return_type, bindings, tuple(result.diagnostics)
    )


def _function(item: dict[str, object]) -> FunctionDef:
    params = tuple(_param(param) for param in _records(item.get("params", ())))
    param_names = tuple(param.name for param in params)
    return FunctionDef(
        name=_string(item, "name"),
        params=params,
        body=tuple(_stmts(item.get("body", ()))),
        return_annotation=_optional_string(item, "return"),
        module=_optional_string(item, "module"),
        type_params=_strings(item.get("type_params", ())),
        type_param_bounds=_string_dict(item.get("type_param_bounds", {})),
        type_param_defaults=_string_dict(item.get("type_param_defaults", {})),
        generic_bindings={
            str(name): str(annotation)
            for name, annotation in _string_dict(
                item.get("generic_bindings", {})
            ).items()
        },
        declared_effects=_effects(
            _optional_object_dict(item.get("effects")), param_names
        ),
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
            for param in _items(item.get("maybe_param_deletes", ()))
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
            _object_dict(item.get("return_field_writes", {}))
        ),
        declared_maybe_return_field_writes=_return_field_writes(
            _object_dict(item.get("maybe_return_field_writes", {}))
        ),
        declared_global_writes=_string_dict(item.get("global_writes", {})),
        declared_maybe_global_writes=_string_dict(item.get("maybe_global_writes", {})),
    )


def _module(item: dict[str, object]) -> ModuleDef:
    return ModuleDef(
        name=_string(item, "name"),
        functions=tuple(
            _function(function) for function in _records(item.get("functions", ()))
        ),
        imports=_strings(item.get("imports", ())),
        globals=tuple(_stmts(item.get("globals", ()))),
        type_aliases=_string_dict(item.get("type_aliases", {})),
        import_aliases=_string_dict(item.get("import_aliases", {})),
        import_symbols=_string_dict(item.get("import_symbols", {})),
        import_wildcards=_strings(item.get("import_wildcards", ())),
    )


def _class(item: dict[str, object]) -> ClassDef:
    return ClassDef(
        name=_string(item, "name"),
        fields=tuple(
            FieldDef(_string(field, "name"), _string(field, "annotation"))
            for field in _records(item.get("fields", ()))
        ),
        methods=tuple(
            _function(method) for method in _records(item.get("methods", ()))
        ),
        bases=_strings(item.get("bases", ())),
        implements=_strings(item.get("implements", ())),
        associated_types=_optional_string_dict(item.get("associated_types", {})),
        type_params=_strings(item.get("type_params", ())),
        type_param_defaults=_string_dict(item.get("type_param_defaults", {})),
        type_param_bounds=_string_dict(item.get("type_param_bounds", {})),
        module=_optional_string(item, "module"),
    )


def _interface(item: dict[str, object]) -> InterfaceDef:
    return InterfaceDef(
        name=_string(item, "name"),
        methods=tuple(
            _function(method) for method in _records(item.get("methods", ()))
        ),
        associated_types=_optional_string_dict(item.get("associated_types", {})),
        bases=_strings(item.get("bases", ())),
        module=_optional_string(item, "module"),
    )
