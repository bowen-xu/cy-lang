"""Semantic registry for currently built-in decorators."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


class _NamedDecorator(Protocol):
    """声明 decorator registry 查询所需的最小名称能力。"""

    name: str


class DecoratorSemanticError(Exception):
    """Raised when a parsed decorator has no defined language semantics."""


@dataclass(frozen=True)
class DecoratorHandler:
    name: str
    targets: frozenset[str]
    conflicts: frozenset[str] = frozenset()
    allow_arguments: bool = False
    strips_implicit_self: bool = False
    function_binding_mode: str | None = None
    method_const_receiver: bool = False
    import_binding_mode: str | None = None
    import_functions_only: bool = False
    import_allow_namespace: bool = True
    interface_abi: bool = False

    def validate(self, decorator, *, target: str, display_name: str) -> None:
        if target not in self.targets:
            raise DecoratorSemanticError(
                f"@{self.name} decorator is not supported on {target} {display_name}"
            )
        if not self.allow_arguments and decorator.has_arguments():
            raise DecoratorSemanticError(
                f"@{self.name} decorator does not accept arguments"
            )
        if (
            not self.allow_arguments
            and target != "import"
            and getattr(decorator, "called", False)
        ):
            raise DecoratorSemanticError(
                f"@{self.name} decorator does not accept arguments"
            )


DECORATOR_HANDLERS: dict[str, DecoratorHandler] = {
    "overload": DecoratorHandler(
        name="overload",
        targets=frozenset(
            {"import", "module function", "class method", "local function"}
        ),
        function_binding_mode="append",
        import_binding_mode="append",
        import_functions_only=True,
        import_allow_namespace=False,
    ),
    "const": DecoratorHandler(
        name="const",
        targets=frozenset({"class method"}),
        conflicts=frozenset({"staticmethod"}),
        method_const_receiver=True,
    ),
    "staticmethod": DecoratorHandler(
        name="staticmethod",
        targets=frozenset({"class method"}),
        conflicts=frozenset({"const"}),
        strips_implicit_self=True,
    ),
    "interface": DecoratorHandler(
        name="interface",
        targets=frozenset({"module function", "class method"}),
        interface_abi=True,
    ),
}


def decorators_strip_implicit_self(decorators: Iterable[_NamedDecorator]) -> bool:
    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.strips_implicit_self:
            return True
    return False


def decorators_mark_const_method(decorators: Iterable[_NamedDecorator]) -> bool:
    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.method_const_receiver:
            return True
    return False


def decorators_mark_staticmethod(decorators: Iterable[_NamedDecorator]) -> bool:
    return decorators_strip_implicit_self(decorators)


def decorators_mark_overload(decorators: Iterable) -> bool:
    return function_decorator_binding_mode(decorators) == "append"


def decorators_mark_interface(decorators: Iterable) -> bool:
    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.interface_abi:
            return True
    return False


def function_decorator_binding_mode(decorators: Iterable) -> str:
    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.function_binding_mode is not None:
            return handler.function_binding_mode
    return "replace"


def import_decorator_binding_mode(decorators: Iterable) -> str:
    handlers = _import_decorator_handlers(decorators)
    if not handlers:
        return "replace"
    return handlers[0].import_binding_mode or "replace"


def import_decorators_require_functions(decorators: Iterable) -> bool:
    return any(
        handler.import_functions_only
        for handler in _import_decorator_handlers(decorators)
    )


def import_decorators_allow_namespace(decorators: Iterable) -> bool:
    handlers = _import_decorator_handlers(decorators)
    if not handlers:
        return True
    return all(handler.import_allow_namespace for handler in handlers)


def import_decorator_display_name(decorators: Iterable) -> str:
    handlers = _import_decorator_handlers(decorators)
    return handlers[0].name if handlers else ""


def validate_import_decorators(decorators: Iterable) -> None:
    _import_decorator_handlers(decorators)


def _import_decorator_handlers(decorators: Iterable) -> list[DecoratorHandler]:
    handlers = []
    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is None:
            raise DecoratorSemanticError(
                f"Unsupported import decorator @{decorator.name}"
            )
        if "import" not in handler.targets or handler.import_binding_mode is None:
            raise DecoratorSemanticError(
                f"Unsupported import decorator @{decorator.name}"
            )
        try:
            handler.validate(decorator, target="import", display_name="")
        except DecoratorSemanticError as err:
            message = str(err)
            if message == f"@{decorator.name} decorator does not accept arguments":
                raise DecoratorSemanticError(
                    f"@{decorator.name} import decorator does not accept arguments"
                ) from err
            raise
        handlers.append(handler)

    if len({handler.name for handler in handlers}) > 1:
        names = ", ".join(f"@{handler.name}" for handler in handlers)
        raise DecoratorSemanticError(
            f"Import decorator composition is not defined for {names}"
        )
    _validate_decorator_conflicts(handlers, target="import", display_name="")
    return handlers


def validate_decorators(
    decorators: Iterable, *, target: str, display_name: str
) -> None:
    handlers: list[DecoratorHandler] = []
    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is None:
            raise DecoratorSemanticError(
                f"Unsupported {target} decorator @{decorator.name}"
            )
        handler.validate(decorator, target=target, display_name=display_name)
        handlers.append(handler)
    _validate_decorator_conflicts(handlers, target=target, display_name=display_name)


def _validate_decorator_conflicts(
    handlers: Iterable[DecoratorHandler],
    *,
    target: str,
    display_name: str,
) -> None:
    seen: dict[str, DecoratorHandler] = {}
    for handler in handlers:
        for conflict_name in handler.conflicts:
            if conflict_name not in seen:
                continue
            first = seen[conflict_name]
            left, right = _ordered_conflict_names(first.name, handler.name)
            raise DecoratorSemanticError(
                f"@{left} and @{right} cannot be combined on {target} {display_name}"
            )
        seen[handler.name] = handler


def _ordered_conflict_names(left: str, right: str) -> tuple[str, str]:
    if {left, right} == {"const", "staticmethod"}:
        return "const", "staticmethod"
    return left, right
