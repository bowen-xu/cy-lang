"""JSON fixture runner for TypeFlow golden tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.domain import UNKNOWN_CONST, AbstractValue, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine, TypeFlowError
from typeflow.functions import EffectSet, FunctionDef, FunctionParam, ModuleDef
from typeflow.model import (
    Assign,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Break,
    Call,
    ConditionalExpr,
    Continue,
    Del,
    DictLiteral,
    Deref,
    Escape,
    ExceptHandler,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    GlobalDecl,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    KwStarArg,
    LambdaExpr,
    ListLiteral,
    Literal,
    LocalFunctionExpr,
    Match,
    MatchCase,
    MatchPattern,
    MethodCall,
    Move,
    Name,
    NewObject,
    NonlocalDecl,
    Pass,
    PlacementArray,
    PlacementNew,
    Raise,
    RefAssign,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Try,
    TupleAssign,
    TupleLiteral,
    TypeIs,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.types import TypeKind, parse_type, type_members_from_storage_type


@dataclass(frozen=True)
class FixtureOutcome:
    name: str
    return_type: str | None
    bindings: dict[str, str]
    diagnostics: tuple[str, ...]


def run_fixture(spec: dict[str, Any]) -> FixtureOutcome:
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
            result = engine.analyze_module(spec["module"], _stmts(spec.get("statements", ())), initial_env=initial_env)
        else:
            result = engine.analyze_cfg(_stmts(spec.get("statements", ())), initial_env=initial_env)
    except TypeFlowError as exc:
        if "error_contains" in spec:
            message = str(exc)
            if spec["error_contains"] not in message:
                raise AssertionError(f"expected error containing {spec['error_contains']!r}, got {message!r}") from exc
            return FixtureOutcome(spec["name"], None, {}, (message,))
        raise
    if "error_contains" in spec:
        raise AssertionError(f"expected error containing {spec['error_contains']!r}")
    expected_return = spec.get("expect_return")
    if expected_return is not None and result.return_type != expected_return:
        raise AssertionError(f"expected return {expected_return!r}, got {result.return_type!r}")
    if "expect_return_const" in spec:
        _assert_fixture_const("return", result.return_value, spec["expect_return_const"])
    bindings = {
        name: binding.storage_type or binding.value.type_set.to_storage_type()
        for name, binding in result.env.bindings.items()
    }
    for name, expected in spec.get("expect_bindings", {}).items():
        actual = bindings.get(name)
        if actual != expected:
            raise AssertionError(f"expected binding {name} storage {expected!r}, got {actual!r}")
    for name, expected in spec.get("expect_unique_owned", {}).items():
        actual = bool(result.env.unique_owned_object_ids(name))
        if actual != bool(expected):
            raise AssertionError(f"expected binding {name} unique ownership {expected!r}, got {actual!r}")
    for name, expected in spec.get("expect_moved", {}).items():
        binding = result.env.lookup(name)
        actual = binding.moved if binding is not None else None
        if actual != bool(expected):
            raise AssertionError(f"expected binding {name} moved {expected!r}, got {actual!r}")
    for expected in spec.get("expect_diagnostics_contains", ()):
        if not any(expected in diagnostic for diagnostic in result.diagnostics):
            raise AssertionError(f"expected diagnostic containing {expected!r}, got {result.diagnostics!r}")
    lowering_issues = tuple(f"{issue.subject}: {issue.message}" for issue in result.lowering_issues())
    for expected in spec.get("expect_lowering_issues_contains", ()):
        if not any(expected in issue for issue in lowering_issues):
            raise AssertionError(f"expected lowering issue containing {expected!r}, got {lowering_issues!r}")
    return FixtureOutcome(spec["name"], result.return_type, bindings, tuple(result.diagnostics))


def _assert_fixture_const(label: str, value: AbstractValue, expected: Any) -> None:
    actual = _fixture_const(value)
    if actual != expected:
        raise AssertionError(f"expected {label} const {expected!r}, got {actual!r}")


def _fixture_const(value: Any) -> Any:
    if isinstance(value, AbstractValue):
        return _fixture_const(value.const_value)
    if value is UNKNOWN_CONST:
        return "<unknown>"
    if isinstance(value, tuple):
        if len(value) == 3 and value[0] == "tuple_static" and isinstance(value[2], tuple):
            return [_fixture_const(item) for item in value[2]]
        if (
            (len(value) == 2 or (len(value) == 4 and value[0] in {"list_prefix", "iter_prefix"}))
            and value[0] in {"list_prefix", "iter_static", "iter_prefix"}
            and isinstance(value[1], tuple)
        ):
            return [_fixture_const(item) for item in value[1]]
        if len(value) == 3 and value[0] == "dict_view" and isinstance(value[2], tuple):
            return [_fixture_const(item) for item in value[2]]
        return [_fixture_const(item) for item in value]
    return value


def _initial_env(spec: dict[str, str]) -> TypeEnv:
    env = TypeEnv()
    for name, typ in spec.items():
        env = env.assign(name, _initial_value_for_storage(typ), declared_type=typ, storage_type=typ)
    return env


def _initial_value_for_storage(typ: str) -> AbstractValue:
    storage = parse_type(typ)
    if storage.kind == TypeKind.VARIANT:
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(storage)),
            storage_type=typ,
            origin=f"initial {typ}",
        )
    return AbstractValue.of_type(typ)


def _policy(spec: dict[str, Any] | None) -> TypeFlowPolicy | None:
    if spec is None:
        return None
    return TypeFlowPolicy(**spec)


def _stmts(items: Any) -> list[Any]:
    return [_stmt(item) for item in items]


def _stmt(item: dict[str, Any]) -> Any:
    kind = item["kind"]
    if kind == "pass":
        return Pass()
    if kind == "var":
        return VarDecl(item["name"], _expr(item["initializer"]) if "initializer" in item else None, item.get("annotation"))
    if kind == "assign":
        return Assign(item["name"], _expr(item["value"]))
    if kind == "tuple_assign":
        return TupleAssign(tuple(_expr(target) for target in item["targets"]), _expr(item["value"]))
    if kind == "field_assign":
        return FieldAssign(_expr(item["receiver"]), item["field"], _expr(item["value"]))
    if kind == "index_assign":
        return IndexAssign(_expr(item["receiver"]), _expr(item["index"]), _expr(item["value"]))
    if kind == "ref_assign":
        return RefAssign(_expr(item["ref"]), _expr(item["value"]))
    if kind == "del":
        return Del(_expr(item["target"]))
    if kind == "escape":
        return Escape(_expr(item["value"]))
    if kind == "global":
        return GlobalDecl(tuple(item["names"]))
    if kind == "nonlocal":
        return NonlocalDecl(tuple(item["names"]))
    if kind == "expr":
        return ExprStmt(_expr(item["expr"]))
    if kind == "if":
        return If(_expr(item["condition"]), _stmts(item.get("then", ())), _stmts(item.get("else", ())))
    if kind == "while":
        return While(_expr(item["condition"]), _stmts(item.get("body", ())))
    if kind == "for":
        target = tuple(item["targets"]) if "targets" in item else item["target"]
        return For(target, _expr(item["iterable"]), _stmts(item.get("body", ())))
    if kind == "break":
        return Break()
    if kind == "continue":
        return Continue()
    if kind == "raise":
        return Raise(_expr(item["value"]) if "value" in item else None)
    if kind == "return":
        return Return(_expr(item["value"]) if "value" in item else None)
    if kind == "try":
        return Try(
            try_body=_stmts(item.get("try", ())),
            handlers=[ExceptHandler(_stmts(handler.get("body", ())), handler.get("type"), handler.get("name")) for handler in item.get("handlers", ())],
            finally_body=_stmts(item.get("finally", ())),
        )
    if kind == "match":
        return Match(
            _expr(item["subject"]),
            [
                MatchCase(
                    body=_stmts(case.get("body", ())),
                    type_name=case.get("type"),
                    literal=_expr(case["literal"]) if "literal" in case else None,
                    tuple_pattern=tuple(_pattern(pattern) for pattern in case["tuple"]) if "tuple" in case else None,
                    class_pattern=_pattern(case["class"]) if "class" in case else None,
                    guard=_expr(case["guard"]) if "guard" in case else None,
                    bind_name=case.get("bind"),
                )
                for case in item.get("cases", ())
            ],
        )
    raise ValueError(f"unsupported fixture statement: {kind}")


def _expr(item: Any) -> Any:
    if not isinstance(item, dict):
        return Literal(item)
    kind = item["kind"]
    if kind == "literal":
        return Literal(item.get("value"))
    if kind == "bool":
        return BoolLiteral(bool(item["value"]))
    if kind == "name":
        return Name(item["name"])
    if kind == "move":
        return Move(_expr(item["target"]))
    if kind == "list":
        return ListLiteral(tuple(_expr(element) for element in item.get("elements", ())))
    if kind == "array":
        return ArrayLiteral(
            item["element_type"],
            tuple(_expr(element) for element in item.get("elements", ())),
            item.get("size"),
            bool(item.get("default_initialized", False)),
        )
    if kind == "set":
        return SetLiteral(tuple(_expr(element) for element in item.get("elements", ())))
    if kind == "tuple":
        return TupleLiteral(tuple(_expr(element) for element in item.get("elements", ())))
    if kind == "dict":
        return DictLiteral(tuple((_expr(key), _expr(value)) for key, value in item.get("entries", ())))
    if kind == "binop":
        return BinOp(item["op"], _expr(item["left"]), _expr(item["right"]))
    if kind == "unary":
        return UnaryOp(item["op"], _expr(item["operand"]))
    if kind == "conditional":
        return ConditionalExpr(_expr(item["condition"]), _expr(item["then"]), _expr(item["else"]))
    if kind == "call":
        return Call(
            item["name"],
            tuple(_expr(arg) for arg in item.get("args", ())),
            tuple((name, _expr(value)) for name, value in item.get("kwargs", {}).items()),
            tuple(_expr(arg) for arg in item.get("kwarg_unpacks", ())),
        )
    if kind == "star":
        return StarArg(_expr(item["value"]))
    if kind == "kwstar":
        return KwStarArg(_expr(item["value"]))
    if kind == "lambda":
        return LambdaExpr(tuple(_param(param) for param in item.get("params", ())), tuple(_stmts(item.get("body", ()))), item.get("return"))
    if kind == "local_function":
        return LocalFunctionExpr(
            item["name"],
            tuple(_param(param) for param in item.get("params", ())),
            tuple(_stmts(item.get("body", ()))),
            item.get("return"),
        )
    if kind == "invoke":
        return Invoke(
            _expr(item["callable"]),
            tuple(_expr(arg) for arg in item.get("args", ())),
            tuple((name, _expr(value)) for name, value in item.get("kwargs", {}).items()),
            tuple(_expr(arg) for arg in item.get("kwarg_unpacks", ())),
        )
    if kind == "new":
        return NewObject(
            item["class"],
            tuple(_expr(arg) for arg in item.get("args", ())),
            tuple((name, _expr(value)) for name, value in item.get("kwargs", {}).items()),
            tuple(_expr(arg) for arg in item.get("kwarg_unpacks", ())),
        )
    if kind == "placement_new":
        return PlacementNew(
            _expr(item["placement"]),
            item["class"],
            tuple(_expr(arg) for arg in item.get("args", ())),
            tuple((name, _expr(value)) for name, value in item.get("kwargs", {}).items()),
            tuple(_expr(arg) for arg in item.get("kwarg_unpacks", ())),
        )
    if kind == "placement_array":
        return PlacementArray(_expr(item["placement"]), _expr(item["array"]))
    if kind == "field":
        return FieldAccess(_expr(item["receiver"]), item["field"])
    if kind == "method":
        return MethodCall(
            _expr(item["receiver"]),
            item["method"],
            tuple(_expr(arg) for arg in item.get("args", ())),
            tuple((name, _expr(value)) for name, value in item.get("kwargs", {}).items()),
            tuple(_expr(arg) for arg in item.get("kwarg_unpacks", ())),
        )
    if kind == "index":
        return IndexAccess(_expr(item["receiver"]), _expr(item["index"]))
    if kind == "slice":
        return SliceExpr(
            _expr(item["start"]) if "start" in item else None,
            _expr(item["stop"]) if "stop" in item else None,
            _expr(item["step"]) if "step" in item else None,
        )
    if kind == "ref":
        return RefOf(_expr(item["target"]), item.get("ref_kind", "ref"), item.get("target_type"))
    if kind == "deref":
        return Deref(_expr(item["ref"]))
    if kind == "unsafe_cast":
        return UnsafeCast(item["type"], _expr(item["value"]))
    if kind == "isinstance":
        return IsInstance(_expr(item["expr"]), item["type"])
    if kind == "type_of":
        return TypeOf(_expr(item["expr"]))
    if kind == "type_literal":
        return TypeLiteral(item["type"])
    if kind == "type_is":
        return TypeIs(_expr(item["expr"]), item["type"])
    if kind == "hasattr":
        return HasAttr(_expr(item["expr"]), item["attr"])
    if kind == "variant_cons":
        return VariantCons(item["type"], _expr(item["value"]), item.get("selected_index"))
    raise ValueError(f"unsupported fixture expression: {kind}")


def _pattern(item: Any) -> MatchPattern:
    if item == "_":
        return MatchPattern("wildcard")
    if item == "*_":
        return MatchPattern("rest")
    if not isinstance(item, dict):
        return MatchPattern("literal", literal=_expr(item))
    kind = item["kind"]
    if kind == "wildcard":
        return MatchPattern("wildcard", bind_name=item.get("bind"))
    if kind == "rest":
        return MatchPattern("rest", bind_name=item.get("bind"))
    if kind == "type":
        return MatchPattern("type", type_name=item["type"], bind_name=item.get("bind"))
    if kind == "literal":
        return MatchPattern("literal", literal=_expr(item.get("value")), bind_name=item.get("bind"))
    if kind == "tuple":
        return MatchPattern(
            "tuple",
            elements=tuple(_pattern(element) for element in item.get("elements", ())),
            bind_name=item.get("bind"),
        )
    if kind == "class":
        return MatchPattern(
            "class",
            type_name=item["type"],
            elements=tuple(_pattern(element) for element in item.get("elements", ())),
            fields=tuple((field["name"], _pattern(field["pattern"])) for field in item.get("fields", ())),
            bind_name=item.get("bind"),
        )
    raise ValueError(f"unsupported fixture match pattern: {kind}")


def _param(item: dict[str, Any]) -> FunctionParam:
    default = _expr(item["default"]) if "default" in item else None
    return FunctionParam(
        item["name"],
        item.get("annotation"),
        default,
        is_args=bool(item.get("is_args", False)),
        is_kwargs=bool(item.get("is_kwargs", False)),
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
        generic_bindings={str(name): str(annotation) for name, annotation in item.get("generic_bindings", {}).items()},
        declared_effects=_effects(item.get("effects"), param_names),
        external=bool(item.get("external", False)),
        declared_return_param=_optional_param_index(item.get("return_param"), param_names),
        declared_return_param_contained=_optional_param_index(item.get("return_param_contained"), param_names),
        declared_return_param_field=_return_param_field(item.get("return_param_field"), param_names),
        declared_return_param_field_path=_return_param_field_path(item.get("return_param_field_path"), param_names),
        declared_return_param_field_index=_return_param_field_index(item.get("return_param_field_index"), param_names),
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
        declared_return_param_index=_return_param_index(item.get("return_param_index"), param_names),
        declared_return_param_index_param=_return_param_index_param(
            item.get("return_param_index_param"), param_names
        ),
        declared_return_param_index_param_field=_return_param_index_param_field(
            item.get("return_param_index_param_field"), param_names
        ),
        declared_return_param_index_field=_return_param_index_field(item.get("return_param_index_field"), param_names),
        declared_return_deref_param=_optional_param_index(item.get("return_deref_param"), param_names),
        declared_param_field_writes=_param_field_writes(item.get("param_field_writes", ()), param_names),
        declared_maybe_param_field_writes=_param_field_writes(
            item.get("maybe_param_field_writes", ()), param_names
        ),
        declared_param_index_writes=_param_index_writes(item.get("param_index_writes", ()), param_names),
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
        declared_param_field_deletes=_param_field_deletes(item.get("param_field_deletes", ()), param_names),
        declared_param_index_deletes=_param_index_deletes(item.get("param_index_deletes", ()), param_names),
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
            _param_index(param, param_names) for param in item.get("maybe_param_deletes", ())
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
        declared_return_field_writes=_return_field_writes(item.get("return_field_writes", {})),
        declared_maybe_return_field_writes=_return_field_writes(item.get("maybe_return_field_writes", {})),
        declared_global_writes={str(name): str(annotation) for name, annotation in item.get("global_writes", {}).items()},
        declared_maybe_global_writes={
            str(name): str(annotation) for name, annotation in item.get("maybe_global_writes", {}).items()
        },
    )


def _optional_int(item: Any) -> int | None:
    return None if item is None else int(item)


def _optional_param_index(item: Any, param_names: tuple[str, ...]) -> int | None:
    return None if item is None else _param_index(item, param_names)


def _param_index(item: Any, param_names: tuple[str, ...]) -> int:
    if isinstance(item, str):
        if item in param_names:
            return param_names.index(item)
        return int(item)
    return int(item)


def _return_param_field(item: Any, param_names: tuple[str, ...]) -> tuple[int, str] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, field = _delete_param_field(item)
        return _param_index(param, param_names), field
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        return _param_index(param, param_names), str(item["field"])
    param, field = item
    return _param_index(param, param_names), str(field)


def _return_param_field_path(item: Any, param_names: tuple[str, ...]) -> tuple[int, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, path = _delete_param_field(item)
        return _param_index(param, param_names), _field_path(path)
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        return _param_index(param, param_names), _field_path(path)
    param, path = item
    return _param_index(param, param_names), _field_path(path)


def _return_param_field_index(item: Any, param_names: tuple[str, ...]) -> tuple[int, tuple[str, ...], object] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, path, index = _delete_param_field_index(item)
        return _param_index(param, param_names), _field_path(path), _compact_index_marker(index)
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        return _param_index(param, param_names), _field_path(path), _effect_index_marker(item["index"])
    param, path, index = item
    return _param_index(param, param_names), _field_path(path), _effect_index_marker(index)


def _return_param_field_index_param(item: Any, param_names: tuple[str, ...]) -> tuple[int, tuple[str, ...], int] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, path, index_param = _delete_param_field_index_param(item)
        return _param_index(param, param_names), _field_path(path), _param_index(index_param, param_names)
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        index_param = item.get("index_param", item.get("index_param_name", item.get("index_param_index")))
        return _param_index(param, param_names), _field_path(path), _param_index(index_param, param_names)
    param, path, index_param = item
    return _param_index(param, param_names), _field_path(path), _param_index(index_param, param_names)


def _return_param_field_index_param_field(
    item: Any,
    param_names: tuple[str, ...],
) -> tuple[int, tuple[str, ...], int, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, container_path, index_param, field_path = _delete_param_field_index_param_field(item)
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _param_index(index_param, param_names),
            _field_path(field_path),
        )
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        container_path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        index_param = item.get("index_param", item.get("index_param_name", item.get("index_param_index")))
        field_path = item.get(
            "result_path",
            item.get("result_fields", item.get("result_field_path", item.get("result_field"))),
        )
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _param_index(index_param, param_names),
            _field_path(field_path),
        )
    param, container_path, index_param, field_path = item
    return (
        _param_index(param, param_names),
        _field_path(container_path),
        _param_index(index_param, param_names),
        _field_path(field_path),
    )


def _return_param_field_index_field(
    item: Any,
    param_names: tuple[str, ...],
) -> tuple[int, tuple[str, ...], object, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, container_path, index, field_path = _delete_param_field_index_field(item)
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _compact_index_marker(index),
            _field_path(field_path),
        )
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        container_path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        field_path = item.get(
            "result_path",
            item.get("result_fields", item.get("result_field_path", item.get("result_field"))),
        )
        return (
            _param_index(param, param_names),
            _field_path(container_path),
            _effect_index_marker(item["index"]),
            _field_path(field_path),
        )
    param, container_path, index, field_path = item
    return (
        _param_index(param, param_names),
        _field_path(container_path),
        _effect_index_marker(index),
        _field_path(field_path),
    )


def _field_path(item: Any) -> tuple[str, ...]:
    if isinstance(item, str):
        return tuple(part for part in item.split(".") if part)
    return tuple(str(part) for part in item)


def _return_param_index(item: Any, param_names: tuple[str, ...]) -> tuple[int, object] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index = _delete_param_index(item)
        return _param_index(param, param_names), _compact_index_marker(index)
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        return _param_index(param, param_names), _effect_index_marker(item["index"])
    param, index = item
    return _param_index(param, param_names), _effect_index_marker(index)


def _return_param_index_param(item: Any, param_names: tuple[str, ...]) -> tuple[int, int] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index_param = _delete_param_index_param(item)
        return _param_index(param, param_names), _param_index(index_param, param_names)
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        index_param = item.get("index_param", item.get("index_param_name", item.get("index_param_index")))
        return _param_index(param, param_names), _param_index(index_param, param_names)
    param, index_param = item
    return _param_index(param, param_names), _param_index(index_param, param_names)


def _return_param_index_param_field(item: Any, param_names: tuple[str, ...]) -> tuple[int, int, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index_param, path = _delete_param_index_param_field(item)
        return _param_index(param, param_names), _param_index(index_param, param_names), _field_path(path)
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        index_param = item.get("index_param", item.get("index_param_name", item.get("index_param_index")))
        path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        return _param_index(param, param_names), _param_index(index_param, param_names), _field_path(path)
    param, index_param, path = item
    return _param_index(param, param_names), _param_index(index_param, param_names), _field_path(path)


def _return_param_index_field(item: Any, param_names: tuple[str, ...]) -> tuple[int, object, tuple[str, ...]] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, index, path = _delete_param_index_field(item)
        return _param_index(param, param_names), _compact_index_marker(index), _field_path(path)
    if isinstance(item, dict):
        param = item.get("param", item.get("param_name"))
        path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        return _param_index(param, param_names), _effect_index_marker(item["index"]), _field_path(path)
    param, index, path = item
    return _param_index(param, param_names), _effect_index_marker(index), _field_path(path)


def _param_field_writes(items: Any, param_names: tuple[str, ...]) -> dict[tuple[int, str], str]:
    writes: dict[tuple[int, str], str] = {}
    if isinstance(items, dict):
        iterable = [
            {"param": param_field.split(".", 1)[0], "field": param_field.split(".", 1)[1], "annotation": annotation}
            for param_field, annotation in items.items()
        ]
    else:
        iterable = items
    for item in iterable:
        if isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            annotation = item.get("annotation", item.get("type"))
            key = (_param_index(param, param_names), str(item["field"]))
            annotation = str(annotation)
        else:
            param, field, annotation = item
            key = (_param_index(param, param_names), str(field))
            annotation = str(annotation)
        writes[key] = annotation
    return writes


def _param_index_writes(items: Any, param_names: tuple[str, ...]) -> dict[tuple[int, object], str]:
    writes: dict[tuple[int, object], str] = {}
    if isinstance(items, dict):
        iterable = [
            {
                "param": param_index.split("[", 1)[0],
                "index": _compact_index_marker(param_index.split("[", 1)[1].removesuffix("]")),
                "annotation": annotation,
            }
            for param_index, annotation in items.items()
        ]
    else:
        iterable = items
    for item in iterable:
        if isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            annotation = item.get("annotation", item.get("type"))
            key = (_param_index(param, param_names), _effect_index_marker(item["index"]))
            annotation = str(annotation)
        else:
            param, index, annotation = item
            key = (_param_index(param, param_names), _effect_index_marker(index))
            annotation = str(annotation)
        writes[key] = annotation
    return writes


def _param_field_index_writes(
    items: Any,
    param_names: tuple[str, ...],
) -> dict[tuple[int, tuple[str, ...], object], str]:
    writes: dict[tuple[int, tuple[str, ...], object], str] = {}
    if isinstance(items, dict):
        iterable = [
            (*_delete_param_field_index_for_effect(param_field_index), annotation)
            for param_field_index, annotation in items.items()
        ]
    else:
        iterable = items
    for item in iterable:
        if isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
            index = _effect_index_marker(item["index"])
            annotation = str(item.get("annotation", item.get("type")))
        else:
            param, path, index, annotation = item
            index = _effect_index_marker(index)
            annotation = str(annotation)
        writes[(_param_index(param, param_names), _field_path(path), index)] = annotation
    return writes


def _param_index_field_writes(
    items: Any,
    param_names: tuple[str, ...],
) -> dict[tuple[int, object, tuple[str, ...]], str]:
    writes: dict[tuple[int, object, tuple[str, ...]], str] = {}
    if isinstance(items, dict):
        iterable = [
            (*_delete_param_index_field_for_effect(param_index_field), annotation)
            for param_index_field, annotation in items.items()
        ]
    else:
        iterable = items
    for item in iterable:
        if isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            index = _effect_index_marker(item["index"])
            path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
            annotation = str(item.get("annotation", item.get("type")))
        else:
            param, index, path, annotation = item
            index = _effect_index_marker(index)
            annotation = str(annotation)
        writes[(_param_index(param, param_names), index, _field_path(path))] = annotation
    return writes


def _param_field_index_field_writes(
    items: Any,
    param_names: tuple[str, ...],
) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str]:
    writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str] = {}
    if isinstance(items, dict):
        iterable = [
            (*_delete_param_field_index_field_for_effect(param_field_index_field), annotation)
            for param_field_index_field, annotation in items.items()
        ]
    else:
        iterable = items
    for item in iterable:
        if isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            container_path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
            index = _effect_index_marker(item["index"])
            field_path = item.get(
                "result_path",
                item.get("result_fields", item.get("result_field_path", item.get("result_field"))),
            )
            annotation = str(item.get("annotation", item.get("type")))
        else:
            param, container_path, index, field_path, annotation = item
            index = _effect_index_marker(index)
            annotation = str(annotation)
        writes[
            (_param_index(param, param_names), _field_path(container_path), index, _field_path(field_path))
        ] = annotation
    return writes


def _param_field_deletes(items: Any, param_names: tuple[str, ...]) -> frozenset[tuple[int, tuple[str, ...]]]:
    deletes: set[tuple[int, tuple[str, ...]]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, path = _delete_param_field(item)
        elif isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        else:
            param, path = item
        deletes.add((_param_index(param, param_names), _field_path(path)))
    return frozenset(deletes)


def _param_index_deletes(items: Any, param_names: tuple[str, ...]) -> frozenset[tuple[int, object]]:
    deletes: set[tuple[int, object]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, index = _delete_param_index_for_effect(item)
        elif isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            index = _effect_index_marker(item["index"])
        else:
            param, index = item
            index = _effect_index_marker(index)
        deletes.add((_param_index(param, param_names), index))
    return frozenset(deletes)


def _param_field_index_deletes(
    items: Any,
    param_names: tuple[str, ...],
) -> frozenset[tuple[int, tuple[str, ...], object]]:
    deletes: set[tuple[int, tuple[str, ...], object]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, path, index = _delete_param_field_index_for_effect(item)
        elif isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
            index = _effect_index_marker(item["index"])
        else:
            param, path, index = item
            index = _effect_index_marker(index)
        deletes.add((_param_index(param, param_names), _field_path(path), index))
    return frozenset(deletes)


def _param_index_field_deletes(
    items: Any,
    param_names: tuple[str, ...],
) -> frozenset[tuple[int, object, tuple[str, ...]]]:
    deletes: set[tuple[int, object, tuple[str, ...]]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, index, path = _delete_param_index_field_for_effect(item)
        elif isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            index = _effect_index_marker(item["index"])
            path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
        else:
            param, index, path = item
            index = _effect_index_marker(index)
        deletes.add((_param_index(param, param_names), index, _field_path(path)))
    return frozenset(deletes)


def _param_field_index_field_deletes(
    items: Any,
    param_names: tuple[str, ...],
) -> frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]]:
    deletes: set[tuple[int, tuple[str, ...], object, tuple[str, ...]]] = set()
    for item in _delete_items(items):
        if isinstance(item, str):
            param, container_path, index, field_path = _delete_param_field_index_field_for_effect(item)
        elif isinstance(item, dict):
            param = item.get("param", item.get("param_name"))
            container_path = item.get("path", item.get("fields", item.get("field_path", item.get("field"))))
            index = _effect_index_marker(item["index"])
            field_path = item.get(
                "result_path",
                item.get("result_fields", item.get("result_field_path", item.get("result_field"))),
            )
        else:
            param, container_path, index, field_path = item
            index = _effect_index_marker(index)
        deletes.add((_param_index(param, param_names), _field_path(container_path), index, _field_path(field_path)))
    return frozenset(deletes)


def _delete_items(items: Any) -> Any:
    if isinstance(items, dict):
        return items.keys()
    if isinstance(items, str):
        return (items,)
    return items


def _delete_param_field(item: str) -> tuple[str, str]:
    param, path = item.split(".", 1)
    return param, path


def _delete_param_index(item: str) -> tuple[str, str]:
    param, index = item.split("[", 1)
    return param, index.removesuffix("]")


def _delete_param_index_for_effect(item: str) -> tuple[str, object]:
    param, index = _delete_param_index(item)
    return param, _compact_index_marker(index)


def _delete_param_field_index(item: str) -> tuple[str, str, str]:
    owner, index = item.rsplit("[", 1)
    param, path = owner.split(".", 1)
    return param, path, index.removesuffix("]")


def _delete_param_field_index_for_effect(item: str) -> tuple[str, str, object]:
    param, path, index = _delete_param_field_index(item)
    return param, path, _compact_index_marker(index)


def _delete_param_field_index_param(item: str) -> tuple[str, str, str]:
    param, path, index_param = _delete_param_field_index(item)
    return param, path, _dynamic_index_param(index_param)


def _delete_param_index_field(item: str) -> tuple[str, str, str]:
    param, rest = item.split("[", 1)
    index, path = rest.split("].", 1)
    return param, index, path


def _delete_param_index_field_for_effect(item: str) -> tuple[str, object, str]:
    param, index, path = _delete_param_index_field(item)
    return param, _compact_index_marker(index), path


def _delete_param_index_param(item: str) -> tuple[str, str]:
    param, index_param = _delete_param_index(item)
    return param, _dynamic_index_param(index_param)


def _delete_param_index_param_field(item: str) -> tuple[str, str, str]:
    param, index_param, path = _delete_param_index_field(item)
    return param, _dynamic_index_param(index_param), path


def _delete_param_field_index_field(item: str) -> tuple[str, str, str, str]:
    owner, rest = item.rsplit("[", 1)
    param, container_path = owner.split(".", 1)
    index, field_path = rest.split("].", 1)
    return param, container_path, index, field_path


def _delete_param_field_index_field_for_effect(item: str) -> tuple[str, str, object, str]:
    param, container_path, index, field_path = _delete_param_field_index_field(item)
    return param, container_path, _compact_index_marker(index), field_path


def _delete_param_field_index_param_field(item: str) -> tuple[str, str, str, str]:
    param, container_path, index_param, field_path = _delete_param_field_index_field(item)
    return param, container_path, _dynamic_index_param(index_param), field_path


def _effect_index_marker(index: object) -> object:
    if not isinstance(index, str):
        return index
    prefix = "param:"
    if index.startswith(prefix):
        if len(index) == len(prefix):
            raise ValueError("dynamic index-param shorthand must use [param:<name>]")
        return Name(index[len(prefix) :])
    return index


def _compact_index_marker(index: object) -> object:
    marker = _effect_index_marker(index)
    if not isinstance(marker, str):
        return marker
    text = marker.strip()
    if text and (text.isdecimal() or (text[0] == "-" and text[1:].isdecimal())):
        return int(text)
    return marker


def _dynamic_index_param(index: str) -> str:
    prefix = "param:"
    if not index.startswith(prefix) or len(index) == len(prefix):
        raise ValueError("dynamic index-param shorthand must use [param:<name>]")
    return index[len(prefix) :]


def _return_field_writes(items: Any) -> dict[str, Any]:
    if isinstance(items, dict):
        return {str(field): _return_field_spec(annotation) for field, annotation in items.items()}
    writes: dict[str, Any] = {}
    for item in items:
        if isinstance(item, dict):
            field = item["field"]
            annotation = item.get("annotation", item.get("type"))
            nested = item.get("fields") or item.get("field_writes") or item.get("return_field_writes")
            if nested is not None:
                spec: dict[str, Any] = {"fields": _return_field_writes(nested)}
                if annotation is not None:
                    spec["annotation"] = str(annotation)
                writes[str(field)] = spec
                continue
            if annotation is None:
                raise ValueError("return field write item requires annotation or type")
        else:
            field, annotation = item
        writes[str(field)] = str(annotation)
    return writes


def _return_field_spec(item: Any) -> Any:
    if isinstance(item, dict):
        result = dict(item)
        for key in ("fields", "field_writes", "return_field_writes"):
            if key in result:
                result[key] = _return_field_writes(result[key])
        if "annotation" in result and result["annotation"] is not None:
            result["annotation"] = str(result["annotation"])
        if "type" in result and result["type"] is not None:
            result["type"] = str(result["type"])
        return result
    return str(item)


def _effects(item: dict[str, Any] | None, param_names: tuple[str, ...]) -> EffectSet | None:
    if item is None:
        return None

    def values(name: str) -> frozenset[int]:
        return frozenset(_param_index(value, param_names) for value in item.get(name, ()))

    return EffectSet(
        mutates_params=values("mutates_params"),
        escapes_params=values("escapes_params"),
        consumes_params=values("consumes_params"),
        deletes_params=values("deletes_params"),
        raises_stop_iteration=bool(item.get("raises_stop_iteration", False)),
    )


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
        fields=tuple(FieldDef(field["name"], field["annotation"]) for field in item.get("fields", ())),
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
