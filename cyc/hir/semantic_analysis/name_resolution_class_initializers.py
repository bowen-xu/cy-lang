"""Prepare class field initialization and validate declaration body decorators."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Protocol, cast, override

import cyc.hir.decorators as hir_decorators
from cyc.hir.class_layout import class_linearization
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirClass,
    HirDecorator,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirParam,
    HirProtocol,
    HirVarDecl,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.hir.semantic_analysis.name_resolution_body_host import (
    BodyNameResolutionMixinBase,
)
from cyc.hir.symbol_identity import set_function_owner

__all__: list[str] = ["ClassInitializerNameResolutionMixin"]


class _DecoratorValidator(Protocol):
    def __call__(
        self,
        decorators: list[HirDecorator],
        *,
        target: str,
        display_name: str,
    ) -> None: ...


_marks_interface = cast(
    Callable[[list[HirDecorator]], bool],
    hir_decorators.decorators_mark_interface,
)
_marks_overload = cast(
    Callable[[list[HirDecorator]], bool],
    hir_decorators.decorators_mark_overload,
)
_validate_decorators = cast(
    _DecoratorValidator,
    hir_decorators.validate_decorators,
)


def _message(*parts: str) -> str:
    return "".join(parts)


class ClassInitializerNameResolutionMixin(BodyNameResolutionMixinBase):
    """Prepare class initialization statements and validate class, function, and protocol bodies."""

    @override
    def _prepare_class_field_initializers(self, cls: HirClass) -> None:
        field_declarations = self._class_field_initializer_declarations(cls)
        if not field_declarations:
            return

        init_methods = [
            member
            for member in cls.members
            if isinstance(member, HirFunction)
            and (member.source_name or member.name) == "__init__"
        ]
        if not init_methods:
            init_methods = [self._make_synthetic_class_init(cls)]
            cls.members.append(init_methods[0])

        for method in init_methods:
            if method.class_field_initializers_prepared:
                continue
            prefix = [
                HirAssign(
                    target=HirAttr(
                        obj=HirNameRef(name="self"),
                        name=field.name,
                    ),
                    value=cast(
                        HirExpression,
                        copy.deepcopy(field.initializer),
                    ),
                )
                for field in field_declarations
            ]
            method.body = prefix + method.body
            method.class_field_initializers_prepared = True

    def _make_synthetic_class_init(self, cls: HirClass) -> HirFunction:
        function = HirFunction(
            name="__init__",
            params=[HirParam(name="self")],
            return_type=None,
            body=[],
        )
        function.is_synthetic_class_init = True
        set_function_owner(function, cls.name)
        return function

    def _class_field_initializer_declarations(
        self,
        cls: HirClass,
    ) -> list[HirVarDecl]:
        declarations: list[HirVarDecl] = []
        for scan_class in class_linearization(cls, self._classes):
            for member in scan_class.members:
                if isinstance(member, HirVarDecl) and member.initializer is not None:
                    declarations.append(member)
        return declarations

    @override
    def _resolve_protocol_body(self, protocol: HirProtocol) -> None:
        for associated_type in protocol.associated_types:
            self._resolve_type_exprs(associated_type.type_annotation)
        for method in protocol.methods:
            method.declaring_protocol_name = protocol.name
            default_function = protocol_default_function(protocol, method)
            if default_function is not None:
                self._resolve_function_body(default_function)

    @override
    def _validate_non_module_function(
        self,
        function: HirFunction,
        *,
        context: str,
    ) -> None:
        source_name = function.source_name or function.name
        self._validate_function_decorators(function, context=context)
        if context != "local function":
            return
        if _marks_overload(function.decorator_calls):
            raise self._name_error(
                _message(
                    f"@overload function {source_name} must be defined at module ",
                    "or class level",
                )
            )
        if function.generic_params:
            raise self._name_error(
                _message(
                    f"Generic function {source_name} must be defined at module ",
                    "or class level",
                )
            )
        if function.return_type is None:
            raise self._name_error(
                f"Local function {source_name} must have an explicit return type"
            )
        for parameter in function.params:
            if parameter.type_annotation is None:
                raise self._name_error(
                    _message(
                        f"Local function {source_name} parameter {parameter.name} ",
                        "must have an explicit type",
                    )
                )
        existing = self._current_scope.lookup_local(source_name)
        if isinstance(existing, HirFunction):
            raise self._name_error(
                f"Local function {source_name} cannot redefine another local function"
            )

    @override
    def _validate_class_decorators(self, cls: HirClass) -> None:
        try:
            _validate_decorators(
                cls.decorator_calls,
                target="class",
                display_name=cls.name,
            )
        except hir_decorators.DecoratorSemanticError as error:
            raise self._name_error(str(error)) from error

    @override
    def _validate_function_decorators(
        self,
        function: HirFunction,
        *,
        context: str,
    ) -> None:
        try:
            _validate_decorators(
                function.decorator_calls,
                target=context,
                display_name=function.source_name or function.name,
            )
        except hir_decorators.DecoratorSemanticError as error:
            raise self._name_error(str(error)) from error
        if _marks_interface(function.decorator_calls):
            self._validate_interface_function_signature(
                function,
                context=context,
            )
