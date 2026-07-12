"""Body name resolution 的 class_initializers_and_validation 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.symbol_identity import set_function_owner

from cyc.hir.semantic_analysis.name_resolution_bodies import (
    DecoratorSemanticError,
    HirAssign,
    HirAttr,
    HirClass,
    HirFunction,
    HirNameRef,
    HirParam,
    HirProtocol,
    HirVarDecl,
    class_linearization,
    copy,
    decorators_mark_interface,
    decorators_mark_overload,
    protocol_default_function,
    validate_decorators,
)


class _BodyNameResolutionClassInitializersAndValidation:
    """封装 body 名称解析的 class_initializers_and_validation 阶段。"""

    def _prepare_class_field_initializers(self, cls: HirClass) -> None:
        field_decls = self._class_field_initializer_decls(cls)
        if not field_decls:
            return

        init_methods = [
            member for member in cls.members
            if isinstance(member, HirFunction)
            and (member.source_name or member.name) == "__init__"
        ]
        if not init_methods:
            init_methods = [self._make_synthetic_class_init(cls)]
            cls.members.append(init_methods[0])

        for method in init_methods:
            if getattr(method, "_class_field_initializers_prepared", False):
                continue
            prefix = [
                HirAssign(
                    target=HirAttr(
                        obj=HirNameRef(name="self"),
                        name=field.name,
                    ),
                    value=copy.deepcopy(field.initializer),
                )
                for field in field_decls
            ]
            for stmt in prefix:
                stmt._class_field_initializer = True
            method.body = prefix + method.body
            method._class_field_initializers_prepared = True

    def _make_synthetic_class_init(self, cls: HirClass) -> HirFunction:
        init = HirFunction(
            name="__init__",
            params=[HirParam(name="self")],
            return_type=None,
            body=[],
        )
        init._synthetic_class_init = True
        set_function_owner(init, cls.name)
        return init

    def _class_field_initializer_decls(self, cls: HirClass) -> list[HirVarDecl]:
        field_decls: list[HirVarDecl] = []
        for scan_cls in class_linearization(cls, getattr(self, "_classes", {})):
            for member in scan_cls.members:
                if isinstance(member, HirVarDecl) and member.initializer is not None:
                    field_decls.append(member)
        return field_decls

    def _resolve_protocol_body(self, protocol: HirProtocol):
        for associated_type in getattr(protocol, "associated_types", []):
            self._resolve_type_exprs(associated_type.type_annotation)
        for method in protocol.methods:
            method._declaring_protocol_name = protocol.name
            default_func = protocol_default_function(protocol, method)
            if default_func is not None:
                self._resolve_function_body(default_func)

    def _validate_non_module_function(self, func: HirFunction, *, context: str):
        source_name = func.source_name or func.name
        self._validate_function_decorators(func, context=context)
        if context != "local function":
            return
        if decorators_mark_overload(getattr(func, "decorator_calls", [])):
            raise self._name_error(f"@overload function {source_name} must be defined at module or class level")
        if func.generic_params:
            raise self._name_error(f"Generic function {source_name} must be defined at module or class level")
        if func.return_type is None:
            raise self._name_error(f"Local function {source_name} must have an explicit return type")
        for param in func.params:
            if param.type_annotation is None:
                raise self._name_error(f"Local function {source_name} parameter {param.name} must have an explicit type")
        existing = self._current_scope.lookup_local(source_name)
        if isinstance(existing, HirFunction):
            raise self._name_error(f"Local function {source_name} cannot redefine another local function")

    def _validate_class_decorators(self, cls: HirClass) -> None:
        try:
            validate_decorators(
                getattr(cls, "decorator_calls", []),
                target="class",
                display_name=cls.name,
            )
        except DecoratorSemanticError as exc:
            raise self._name_error(str(exc)) from exc

    def _validate_function_decorators(self, func: HirFunction, *, context: str) -> None:
        try:
            validate_decorators(
                getattr(func, "decorator_calls", []),
                target=context,
                display_name=func.source_name or func.name,
            )
        except DecoratorSemanticError as exc:
            raise self._name_error(str(exc)) from exc
        if decorators_mark_interface(getattr(func, "decorator_calls", [])):
            self._validate_interface_function_signature(func, context=context)
