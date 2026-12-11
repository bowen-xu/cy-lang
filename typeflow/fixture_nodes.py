"""Second function-responsibility shard for fixtures."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import cast

__all__ = [
    "delete_param_field",
    "field_path",
    "optional_param_index",
    "param",
    "param_index",
    "return_param_field",
    "stmts",
]


from typeflow.functions import FunctionParam
from typeflow.model import (
    ArrayLiteral,
    Assign,
    AssignmentTarget,
    BinOp,
    BoolLiteral,
    Break,
    Call,
    ConditionalExpr,
    Continue,
    Del,
    Deref,
    DictLiteral,
    Escape,
    ExceptHandler,
    Expr,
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
    Stmt,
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


def _mapping(value: object) -> dict[str, object]:
    """Return one fixture object mapping or reject malformed input."""

    if not isinstance(value, dict):
        raise TypeError(
            f"fixture node expects an object mapping, got {type(value).__name__}"
        )
    return cast(dict[str, object], value)


def _items(value: object) -> tuple[object, ...]:
    """Return a tuple for one fixture list-like field."""

    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise TypeError(
            f"fixture node expects an iterable field, got {type(value).__name__}"
        )
    return tuple(value)


def _string(item: Mapping[str, object], key: str) -> str:
    """Read a required string fixture field."""

    value = item[key]
    if not isinstance(value, str):
        raise TypeError(f"fixture field {key!r} expects a string")
    return value


def _assignment_target(value: object) -> AssignmentTarget:
    """Parse one recursive assignment target fixture value."""

    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return _expr(cast(dict[str, object], value))
    if isinstance(value, (list, tuple)):
        return tuple(_assignment_target(item) for item in _items(cast(object, value)))
    raise TypeError(f"unsupported assignment target: {type(value).__name__}")


def _optional_string(item: Mapping[str, object], key: str) -> str | None:
    """Read an optional string fixture field."""

    value = item.get(key)
    if value is not None and not isinstance(value, str):
        raise TypeError(f"fixture field {key!r} expects a string or null")
    return value


def _optional_int(item: Mapping[str, object], key: str) -> int | None:
    """Read an optional integer fixture field."""

    value = item.get(key)
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise TypeError(f"fixture field {key!r} expects an integer or null")
    return value


def _optional_size(item: Mapping[str, object], key: str) -> int | str | None:
    """Read an optional array-size fixture field."""

    value = item.get(key)
    if value is not None and not isinstance(value, (int, str)):
        raise TypeError(f"fixture field {key!r} expects an integer, string, or null")
    return value


def _string_default(item: Mapping[str, object], key: str, default: str) -> str:
    """Read a string fixture field with a string default."""

    value = item.get(key, default)
    if not isinstance(value, str):
        raise TypeError(f"fixture field {key!r} expects a string")
    return value


def _expr_sequence(value: object) -> tuple[Expr, ...]:
    """Parse one fixture expression sequence."""

    return tuple(_expr(item) for item in _items(value))


def _param_sequence(value: object) -> tuple[FunctionParam, ...]:
    """Parse one fixture parameter sequence."""

    return tuple(_param(_mapping(item)) for item in _items(value))


def _keyword_exprs(value: object) -> tuple[tuple[str, Expr], ...]:
    """Parse a keyword-expression mapping."""

    mapping = _mapping(value)
    return tuple((name, _expr(item)) for name, item in mapping.items())


def _dict_entries(value: object) -> tuple[tuple[Expr, Expr], ...]:
    """Parse dictionary literal entry pairs."""

    entries: list[tuple[Expr, Expr]] = []
    for item in _items(value):
        key, entry_value = cast(tuple[object, object], item)
        entries.append((_expr(key), _expr(entry_value)))
    return tuple(entries)


def _pattern_sequence(value: object) -> tuple[MatchPattern, ...]:
    """Parse one fixture pattern sequence."""

    return tuple(_pattern(item) for item in _items(value))


def _pattern_fields(value: object) -> tuple[tuple[str, MatchPattern], ...]:
    """Parse named class-pattern fields."""

    fields: list[tuple[str, MatchPattern]] = []
    for raw_field in _items(value):
        field = _mapping(raw_field)
        fields.append((_string(field, "name"), _pattern(field["pattern"])))
    return tuple(fields)


def _stmts(items: object) -> list[Stmt]:
    """Parse a fixture statement sequence."""

    return [_stmt(_mapping(item)) for item in _items(items)]


def _stmt(item: dict[str, object]) -> Stmt:
    kind = _string(item, "kind")
    if kind == "pass":
        return Pass()
    if kind == "var":
        return VarDecl(
            _string(item, "name"),
            _expr(item["initializer"]) if "initializer" in item else None,
            _optional_string(item, "annotation"),
        )
    if kind == "assign":
        return Assign(_string(item, "name"), _expr(item["value"]))
    if kind == "tuple_assign":
        return TupleAssign(
            tuple(_expr(target) for target in _items(item["targets"])),
            _expr(item["value"]),
        )
    if kind == "field_assign":
        return FieldAssign(
            _expr(item["receiver"]), _string(item, "field"), _expr(item["value"])
        )
    if kind == "index_assign":
        return IndexAssign(
            _expr(item["receiver"]), _expr(item["index"]), _expr(item["value"])
        )
    if kind == "ref_assign":
        return RefAssign(_expr(item["ref"]), _expr(item["value"]))
    if kind == "del":
        return Del(_expr(item["target"]))
    if kind == "escape":
        return Escape(_expr(item["value"]))
    if kind == "global":
        return GlobalDecl(
            tuple(_string({"value": name}, "value") for name in _items(item["names"]))
        )
    if kind == "nonlocal":
        return NonlocalDecl(
            tuple(_string({"value": name}, "value") for name in _items(item["names"]))
        )
    if kind == "expr":
        return ExprStmt(_expr(item["expr"]))
    if kind == "if":
        return If(
            _expr(item["condition"]),
            _stmts(item.get("then", ())),
            _stmts(item.get("else", ())),
        )
    if kind == "while":
        return While(_expr(item["condition"]), _stmts(item.get("body", ())))
    if kind == "for":
        target = (
            tuple(_assignment_target(value) for value in _items(item["targets"]))
            if "targets" in item
            else _assignment_target(item["target"])
        )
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
            handlers=[
                ExceptHandler(
                    _stmts(handler_map.get("body", ())),
                    _optional_string(handler_map, "type"),
                    _optional_string(handler_map, "name"),
                )
                for handler_map in (
                    _mapping(handler) for handler in _items(item.get("handlers", ()))
                )
            ],
            finally_body=_stmts(item.get("finally", ())),
        )
    if kind == "match":
        return Match(
            _expr(item["subject"]),
            [
                MatchCase(
                    body=_stmts(case_map.get("body", ())),
                    type_name=_optional_string(case_map, "type"),
                    literal=_expr(case_map["literal"])
                    if "literal" in case_map
                    else None,
                    tuple_pattern=tuple(
                        _pattern(pattern) for pattern in _items(case_map["tuple"])
                    )
                    if "tuple" in case_map
                    else None,
                    class_pattern=_pattern(case_map["class"])
                    if "class" in case_map
                    else None,
                    guard=_expr(case_map["guard"]) if "guard" in case_map else None,
                    bind_name=_optional_string(case_map, "bind"),
                )
                for case_map in (
                    _mapping(case) for case in _items(item.get("cases", ()))
                )
            ],
        )
    raise ValueError(f"unsupported fixture statement: {kind}")


def _expr(item: object) -> Expr:
    if not isinstance(item, dict):
        return Literal(item)
    item = cast(dict[str, object], item)
    kind = _string(item, "kind")
    if kind == "literal":
        return Literal(item.get("value"))
    if kind == "bool":
        return BoolLiteral(bool(item["value"]))
    if kind == "name":
        return Name(_string(item, "name"))
    if kind == "move":
        return Move(_expr(item["target"]))
    if kind == "list":
        return ListLiteral(_expr_sequence(item.get("elements", ())))
    if kind == "array":
        return ArrayLiteral(
            _string(item, "element_type"),
            _expr_sequence(item.get("elements", ())),
            _optional_size(item, "size"),
            bool(item.get("default_initialized", False)),
        )
    if kind == "set":
        return SetLiteral(_expr_sequence(item.get("elements", ())))
    if kind == "tuple":
        return TupleLiteral(_expr_sequence(item.get("elements", ())))
    if kind == "dict":
        return DictLiteral(_dict_entries(item.get("entries", ())))
    if kind == "binop":
        return BinOp(_string(item, "op"), _expr(item["left"]), _expr(item["right"]))
    if kind == "unary":
        return UnaryOp(_string(item, "op"), _expr(item["operand"]))
    if kind == "conditional":
        return ConditionalExpr(
            _expr(item["condition"]), _expr(item["then"]), _expr(item["else"])
        )
    if kind == "call":
        return Call(
            _string(item, "name"),
            _expr_sequence(item.get("args", ())),
            _keyword_exprs(item.get("kwargs", {})),
            _expr_sequence(item.get("kwarg_unpacks", ())),
        )
    if kind == "star":
        return StarArg(_expr(item["value"]))
    if kind == "kwstar":
        return KwStarArg(_expr(item["value"]))
    if kind == "lambda":
        return LambdaExpr(
            _param_sequence(item.get("params", ())),
            tuple(_stmts(item.get("body", ()))),
            _optional_string(item, "return"),
        )
    if kind == "local_function":
        return LocalFunctionExpr(
            _string(item, "name"),
            _param_sequence(item.get("params", ())),
            tuple(_stmts(item.get("body", ()))),
            _optional_string(item, "return"),
        )
    if kind == "invoke":
        return Invoke(
            _expr(item["callable"]),
            _expr_sequence(item.get("args", ())),
            _keyword_exprs(item.get("kwargs", {})),
            _expr_sequence(item.get("kwarg_unpacks", ())),
        )
    if kind == "new":
        return NewObject(
            _string(item, "class"),
            _expr_sequence(item.get("args", ())),
            _keyword_exprs(item.get("kwargs", {})),
            _expr_sequence(item.get("kwarg_unpacks", ())),
        )
    if kind == "placement_new":
        return PlacementNew(
            _expr(item["placement"]),
            _string(item, "class"),
            _expr_sequence(item.get("args", ())),
            _keyword_exprs(item.get("kwargs", {})),
            _expr_sequence(item.get("kwarg_unpacks", ())),
        )
    if kind == "placement_array":
        array = _expr(item["array"])
        if not isinstance(array, ArrayLiteral):
            raise TypeError("placement_array expects an array literal")
        return PlacementArray(_expr(item["placement"]), array)
    if kind == "field":
        return FieldAccess(_expr(item["receiver"]), _string(item, "field"))
    if kind == "method":
        return MethodCall(
            _expr(item["receiver"]),
            _string(item, "method"),
            _expr_sequence(item.get("args", ())),
            _keyword_exprs(item.get("kwargs", {})),
            _expr_sequence(item.get("kwarg_unpacks", ())),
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
        return RefOf(
            _expr(item["target"]),
            _string_default(item, "ref_kind", "ref"),
            _optional_string(item, "target_type"),
        )
    if kind == "deref":
        return Deref(_expr(item["ref"]))
    if kind == "unsafe_cast":
        return UnsafeCast(_string(item, "type"), _expr(item["value"]))
    if kind == "isinstance":
        return IsInstance(_expr(item["expr"]), _string(item, "type"))
    if kind == "type_of":
        return TypeOf(_expr(item["expr"]))
    if kind == "type_literal":
        return TypeLiteral(_string(item, "type"))
    if kind == "type_is":
        return TypeIs(_expr(item["expr"]), _string(item, "type"))
    if kind == "hasattr":
        return HasAttr(_expr(item["expr"]), _string(item, "attr"))
    if kind == "variant_cons":
        return VariantCons(
            _string(item, "type"),
            _expr(item["value"]),
            _optional_int(item, "selected_index"),
        )
    raise ValueError(f"unsupported fixture expression: {kind}")


def _pattern(item: object) -> MatchPattern:
    if item == "_":
        return MatchPattern("wildcard")
    if item == "*_":
        return MatchPattern("rest")
    if not isinstance(item, dict):
        return MatchPattern("literal", literal=_expr(item))
    item = cast(dict[str, object], item)
    kind = _string(item, "kind")
    if kind == "wildcard":
        return MatchPattern("wildcard", bind_name=_optional_string(item, "bind"))
    if kind == "rest":
        return MatchPattern("rest", bind_name=_optional_string(item, "bind"))
    if kind == "type":
        return MatchPattern(
            "type",
            type_name=_string(item, "type"),
            bind_name=_optional_string(item, "bind"),
        )
    if kind == "literal":
        return MatchPattern(
            "literal",
            literal=_expr(item.get("value")),
            bind_name=_optional_string(item, "bind"),
        )
    if kind == "tuple":
        return MatchPattern(
            "tuple",
            elements=_pattern_sequence(item.get("elements", ())),
            bind_name=_optional_string(item, "bind"),
        )
    if kind == "class":
        return MatchPattern(
            "class",
            type_name=_string(item, "type"),
            elements=_pattern_sequence(item.get("elements", ())),
            fields=_pattern_fields(item.get("fields", ())),
            bind_name=_optional_string(item, "bind"),
        )
    raise ValueError(f"unsupported fixture match pattern: {kind}")


def _param(item: dict[str, object]) -> FunctionParam:
    default = _expr(item["default"]) if "default" in item else None
    return FunctionParam(
        _string(item, "name"),
        _optional_string(item, "annotation"),
        default,
        is_args=bool(item.get("is_args", False)),
        is_kwargs=bool(item.get("is_kwargs", False)),
    )


def _optional_param_index(item: object, param_names: tuple[str, ...]) -> int | None:
    return None if item is None else _param_index(item, param_names)


def _param_index(item: object, param_names: tuple[str, ...]) -> int:
    if isinstance(item, str):
        if item in param_names:
            return param_names.index(item)
        return int(item)
    return int(cast(str | int | float, item))


def _return_param_field(
    item: object, param_names: tuple[str, ...]
) -> tuple[int, str] | None:
    if item is None:
        return None
    if isinstance(item, str):
        param, field = _delete_param_field(item)
        return _param_index(param, param_names), field
    if isinstance(item, dict):
        item = cast(dict[str, object], item)
        param = item.get("param", item.get("param_name"))
        return _param_index(param, param_names), str(item["field"])
    param, field = cast(tuple[object, object], item)
    return _param_index(param, param_names), str(field)


def _field_path(item: object) -> tuple[str, ...]:
    if isinstance(item, str):
        return tuple(part for part in item.split(".") if part)
    return tuple(str(part) for part in cast(Iterable[object], item))


def _delete_param_field(item: str) -> tuple[str, str]:
    param, path = item.split(".", 1)
    return param, path


delete_param_field = _delete_param_field
field_path = _field_path
optional_param_index = _optional_param_index
param = _param
param_index = _param_index
return_param_field = _return_param_field
stmts = _stmts
