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
        if len(value) == 2 and value[0] in {"list_prefix", "iter_static"} and isinstance(value[1], tuple):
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
    return FunctionDef(
        name=item["name"],
        params=tuple(_param(param) for param in item.get("params", ())),
        body=tuple(_stmts(item.get("body", ()))),
        return_annotation=item.get("return"),
        module=item.get("module"),
        type_params=tuple(item.get("type_params", ())),
        type_param_bounds=dict(item.get("type_param_bounds", {})),
        declared_effects=_effects(item.get("effects")),
        external=bool(item.get("external", False)),
    )


def _effects(item: dict[str, Any] | None) -> EffectSet | None:
    if item is None:
        return None
    return EffectSet(
        mutates_params=frozenset(item.get("mutates_params", ())),
        escapes_params=frozenset(item.get("escapes_params", ())),
        consumes_params=frozenset(item.get("consumes_params", ())),
        deletes_params=frozenset(item.get("deletes_params", ())),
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
