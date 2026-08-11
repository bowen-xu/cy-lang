"""语言内建 decorator 的语义注册表。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, Protocol

_BindingMode = Literal["replace", "append"]

__all__: list[str] = [
    "DECORATOR_HANDLERS",
    "DecoratorHandler",
    "DecoratorSemanticError",
    "decorators_mark_const_method",
    "decorators_mark_interface",
    "decorators_mark_overload",
    "decorators_mark_staticmethod",
    "decorators_strip_implicit_self",
    "function_decorator_binding_mode",
    "import_decorator_binding_mode",
    "import_decorator_display_name",
    "import_decorators_allow_namespace",
    "import_decorators_require_functions",
    "validate_decorators",
    "validate_import_decorators",
]


class _DecoratorView(Protocol):
    """decorator registry 查询与校验所需的最小只读契约。"""

    name: str
    called: bool

    def has_arguments(self) -> bool:
        """判断 decorator 调用是否携带实参。"""

        ...


class DecoratorSemanticError(Exception):
    """表示源码 decorator 没有已定义的语言语义。"""


@dataclass(frozen=True, slots=True)
class DecoratorHandler:
    """描述一种内建 decorator 的适用目标与语义开关。"""

    name: str
    targets: frozenset[str]
    conflicts: frozenset[str] = frozenset()
    allow_arguments: bool = False
    strips_implicit_self: bool = False
    function_binding_mode: _BindingMode | None = None
    method_const_receiver: bool = False
    import_binding_mode: _BindingMode | None = None
    import_functions_only: bool = False
    import_allow_namespace: bool = True
    interface_abi: bool = False

    def validate(
        self,
        decorator: _DecoratorView,
        *,
        target: str,
        display_name: str,
    ) -> None:
        """校验 decorator 是否允许用于给定声明目标。"""

        if target not in self.targets:
            raise DecoratorSemanticError(
                f"@{self.name} decorator is not supported on {target} {display_name}"
            )
        if not self.allow_arguments and decorator.has_arguments():
            raise DecoratorSemanticError(
                f"@{self.name} decorator does not accept arguments"
            )
        if not self.allow_arguments and target != "import" and decorator.called:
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


def decorators_strip_implicit_self(
    decorators: Iterable[_DecoratorView],
) -> bool:
    """判断 decorator 组合是否移除隐式 self 参数。"""

    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.strips_implicit_self:
            return True
    return False


def decorators_mark_const_method(decorators: Iterable[_DecoratorView]) -> bool:
    """判断 decorator 组合是否声明 const receiver。"""

    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.method_const_receiver:
            return True
    return False


def decorators_mark_staticmethod(decorators: Iterable[_DecoratorView]) -> bool:
    """判断 decorator 组合是否声明 staticmethod。"""

    return decorators_strip_implicit_self(decorators)


def decorators_mark_overload(decorators: Iterable[_DecoratorView]) -> bool:
    """判断 decorator 组合是否追加 overload。"""

    return function_decorator_binding_mode(decorators) == "append"


def decorators_mark_interface(decorators: Iterable[_DecoratorView]) -> bool:
    """判断 decorator 组合是否声明 interface ABI。"""

    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.interface_abi:
            return True
    return False


def function_decorator_binding_mode(
    decorators: Iterable[_DecoratorView],
) -> _BindingMode:
    """返回函数声明的 replace/append 绑定模式。"""

    for decorator in decorators:
        handler = DECORATOR_HANDLERS.get(decorator.name)
        if handler is not None and handler.function_binding_mode is not None:
            return handler.function_binding_mode
    return "replace"


def import_decorator_binding_mode(
    decorators: Iterable[_DecoratorView],
) -> _BindingMode:
    """返回 import 声明的 replace/append 绑定模式。"""

    handlers = _import_decorator_handlers(decorators)
    if not handlers:
        return "replace"
    return handlers[0].import_binding_mode or "replace"


def import_decorators_require_functions(
    decorators: Iterable[_DecoratorView],
) -> bool:
    """判断 import decorator 是否只允许导入函数。"""

    return any(
        handler.import_functions_only
        for handler in _import_decorator_handlers(decorators)
    )


def import_decorators_allow_namespace(
    decorators: Iterable[_DecoratorView],
) -> bool:
    """判断 import decorator 是否允许命名空间导入。"""

    handlers = _import_decorator_handlers(decorators)
    if not handlers:
        return True
    return all(handler.import_allow_namespace for handler in handlers)


def import_decorator_display_name(decorators: Iterable[_DecoratorView]) -> str:
    """返回首个 import decorator 的诊断名称。"""

    handlers = _import_decorator_handlers(decorators)
    return handlers[0].name if handlers else ""


def validate_import_decorators(decorators: Iterable[_DecoratorView]) -> None:
    """校验 import decorator 组合。"""

    _ = _import_decorator_handlers(decorators)


def _import_decorator_handlers(
    decorators: Iterable[_DecoratorView],
) -> list[DecoratorHandler]:
    handlers: list[DecoratorHandler] = []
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
    decorators: Iterable[_DecoratorView],
    *,
    target: str,
    display_name: str,
) -> None:
    """校验普通声明上的 decorator 组合。"""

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
