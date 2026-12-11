"""TypeFlow method dispatch and field lookup responsibilities."""

from __future__ import annotations

__all__ = ["MethodDispatch"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.classes import (
    ClassDef,
    FieldDef,
    InterfaceDef,
)
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import STR_PREDICATE_METHODS
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Expr,
    Literal,
    SliceExpr,
)
from typeflow.types import (
    TypeKey,
    parse_type,
    type_members_from_storage_type,
)


class _MethodDispatchHost(Protocol):
    """Host collaboration contract for interface slot, field storage, and method lookup."""

    max_variant_members: int
    _is_interface_type: Callable[..., bool]
    _method_expects_receiver: Callable[..., bool]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr, ...] | None]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[..., FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _resolve_annotation: Callable[..., str | None]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _interface_constraint: Callable[..., tuple[str, dict[str, str]]]
    _lookup_interface_by_name: Callable[..., InterfaceDef | None]
    _interface_methods: Callable[..., tuple[FunctionDef, ...]]
    _qualified_interface_name: Callable[..., str]
    _lookup_soft_interface_class_by_name: Callable[..., ClassDef | None]
    _soft_interface_slot_methods: Callable[..., tuple[FunctionDef, ...]]
    _substitute_soft_interface_annotation: Callable[..., str | None]
    _interface_associated_types: Callable[..., dict[str, str | None]]
    _interface_mro: Callable[..., tuple[InterfaceDef, ...]]
    _substitute_annotation: Callable[..., str | None]
    _is_ref_like_type: Callable[..., bool]
    _dispatch_classes_for_type: Callable[..., tuple[ClassDef, ...]]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _class_mro: Callable[..., tuple[ClassDef, ...]]
    _substitute_hard_interface_slot_annotation: Callable[..., str | None]

    _infer_interface_slot_method_call: Callable[..., AbstractValue | None]
    _interface_slot_methods_for_type: Callable[..., tuple[FunctionDef, ...]]
    _substitute_soft_interface_slot_method: Callable[..., FunctionDef]
    _substitute_hard_interface_slot_method: Callable[..., FunctionDef]
    _field_storage_type: Callable[..., str]
    _slice_field_storage_type: Callable[..., str | None]
    _slice_field_value: Callable[..., AbstractValue]
    _lookup_field: Callable[..., FieldDef | None]
    _lookup_method: Callable[..., FunctionDef | None]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _lookup_method_layers: Callable[
        ..., tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]
    ]
    _is_readonly_builtin_method: Callable[..., bool]


class MethodDispatch:
    """Handle interface slot, field storage, and method lookup."""

    def _infer_interface_slot_method_call(
        self: _MethodDispatchHost,
        receiver_type: TypeKey,
        method_name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
    ) -> AbstractValue | None:
        is_interface = (
            # Cross-concern host contract.
            self._is_interface_type  # pyright: ignore[reportPrivateUsage]
        )
        slot_methods = (
            # Cross-concern host contract.
            self._interface_slot_methods_for_type  # pyright: ignore[reportPrivateUsage]
        )
        expects_receiver = (
            # Cross-concern host contract.
            self._method_expects_receiver  # pyright: ignore[reportPrivateUsage]
        )
        complete_args = (
            # Cross-concern host contract.
            self._complete_call_args  # pyright: ignore[reportPrivateUsage]
        )
        complete_exprs = (
            # Cross-concern host contract.
            self._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
        )
        narrowed_candidates = (
            # Cross-concern host contract.
            self._function_call_narrowed_candidates  # pyright: ignore[reportPrivateUsage]
        )
        specialize = (
            # Cross-concern host contract.
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        record_specialization = (
            # Cross-concern host contract.
            self._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-concern host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-concern host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if not is_interface(receiver_type):
            return None
        result = AbstractValue.bottom()
        matched = False
        for requirement in slot_methods(receiver_type, method_name):
            params = (
                requirement.params[1:]
                if expects_receiver(requirement)
                else requirement.params
            )
            ordered = complete_args(params, args, kwargs, env)
            if ordered is None:
                continue
            ordered_exprs = (
                complete_exprs(params, positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            check = replace(requirement, params=params)
            for narrowed in narrowed_candidates(check, ordered, ordered_exprs, env):
                specialized = specialize(check, narrowed)
                record_specialization(check, specialized, narrowed)
                return_annotation = specialized.return_annotation or "NoneType"
                return_type = resolve_annotation(return_annotation) or return_annotation
                matched = True
                result = result.join(
                    AbstractValue.from_type_set(
                        TypeSet.from_iterable(annotation_members(return_type)),
                        storage_type=return_type,
                        origin=f"interface slot {receiver_type}.{method_name}",
                    ),
                    max_members=self.max_variant_members,
                )
        return result if matched else None

    def _interface_slot_methods_for_type(
        self: _MethodDispatchHost, receiver_type: TypeKey, method_name: str
    ) -> tuple[FunctionDef, ...]:
        interface_constraint = (
            # Cross-concern host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface = (
            # Cross-concern host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        substitute_hard = (
            # Cross-concern host contract.
            self._substitute_hard_interface_slot_method  # pyright: ignore[reportPrivateUsage]
        )
        interface_methods = (
            # Cross-concern host contract.
            self._interface_methods  # pyright: ignore[reportPrivateUsage]
        )
        qualified_name = (
            # Cross-concern host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft = (
            # Cross-concern host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        substitute_soft = (
            # Cross-concern host contract.
            self._substitute_soft_interface_slot_method  # pyright: ignore[reportPrivateUsage]
        )
        soft_slot_methods = (
            # Cross-concern host contract.
            self._soft_interface_slot_methods  # pyright: ignore[reportPrivateUsage]
        )
        interface_name, _ = interface_constraint(str(receiver_type))
        interface = lookup_interface(interface_name)
        if interface is not None:
            return tuple(
                substitute_hard(method, str(receiver_type), interface)
                for method in interface_methods(qualified_name(interface))
                if method.name == method_name
            )
        soft_interface = lookup_soft(interface_name)
        if soft_interface is not None:
            return tuple(
                substitute_soft(method, str(receiver_type), soft_interface)
                for method in soft_slot_methods(soft_interface)
                if method.name == method_name
            )
        return ()

    def _substitute_soft_interface_slot_method(
        self: _MethodDispatchHost,
        method: FunctionDef,
        interface_name: str,
        interface_class: ClassDef,
    ) -> FunctionDef:
        substitute_annotation = (
            # Cross-concern host contract.
            self._substitute_soft_interface_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return replace(
            method,
            params=tuple(
                replace(
                    param,
                    annotation=substitute_annotation(
                        param.annotation,
                        interface_class,
                        interface_class,
                        interface_name,
                    ),
                )
                for param in method.params
            ),
            return_annotation=substitute_annotation(
                method.return_annotation,
                interface_class,
                interface_class,
                interface_name,
            ),
        )

    def _substitute_hard_interface_slot_method(
        self: _MethodDispatchHost,
        method: FunctionDef,
        interface_name: str,
        interface: InterfaceDef,
    ) -> FunctionDef:
        substitute_annotation = (
            # Cross-concern host contract.
            self._substitute_hard_interface_slot_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return replace(
            method,
            params=tuple(
                replace(
                    param,
                    annotation=substitute_annotation(
                        param.annotation,
                        interface_name,
                        interface,
                    ),
                )
                for param in method.params
            ),
            return_annotation=substitute_annotation(
                method.return_annotation,
                interface_name,
                interface,
            ),
        )

    def _substitute_hard_interface_slot_annotation(
        self: _MethodDispatchHost,
        annotation: str | None,
        interface_name: str,
        interface: InterfaceDef,
    ) -> str | None:
        if annotation is None:
            return None
        interface_constraint = (
            # Cross-concern host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-concern host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        associated_types = (
            # Cross-concern host contract.
            self._interface_associated_types  # pyright: ignore[reportPrivateUsage]
        )
        qualified_name = (
            # Cross-concern host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_mro = (
            # Cross-concern host contract.
            self._interface_mro  # pyright: ignore[reportPrivateUsage]
        )
        substitute_annotation = (
            # Cross-concern host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        base_name, required_bindings = interface_constraint(interface_name)
        bindings = {
            name: resolve_annotation(default) or default
            for name, default in associated_types(qualified_name(interface)).items()
            if default is not None
        }
        bindings.update(required_bindings)
        result = annotation
        interface_refs: set[str] = {base_name}
        for current in interface_mro(qualified_name(interface)):
            interface_refs.add(current.name)
            interface_refs.add(qualified_name(current))
        for name, value in sorted(
            bindings.items(), key=lambda item: len(item[0]), reverse=True
        ):
            for interface_ref in sorted(interface_refs, key=len, reverse=True):
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
            if result == name:
                result = value
        if bindings:
            result = substitute_annotation(result, bindings) or result
        return result

    def _field_storage_type(
        self: _MethodDispatchHost, receiver_value: AbstractValue, field_name: str
    ) -> str:
        slice_storage = (
            # Cross-concern host contract.
            self._slice_field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like = (
            # Cross-concern host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        is_interface = (
            # Cross-concern host contract.
            self._is_interface_type  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes = (
            # Cross-concern host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_field = (
            # Cross-concern host contract.
            self._lookup_field  # pyright: ignore[reportPrivateUsage]
        )
        substitute_annotation = (
            # Cross-concern host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        class_bindings = (
            # Cross-concern host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-concern host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class = (
            # Cross-concern host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        if receiver_value.type_set.is_top:
            return "unknown"
        slice_field = slice_storage(receiver_value.type_set, field_name)
        if slice_field is not None:
            return slice_field
        field_types: TypeSet = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            candidate_types = (
                type_members_from_storage_type(typ.args[0])
                if is_ref_like(typ)
                else (typ,)
            )
            matched = False
            for candidate_type in candidate_types:
                if is_interface(candidate_type):
                    for class_def in dispatch_classes(candidate_type):
                        field = lookup_field(class_def, field_name)
                        if field is None:
                            continue
                        matched = True
                        annotation = (
                            substitute_annotation(
                                field.annotation,
                                class_bindings(str(candidate_type), class_def),
                            )
                            or field.annotation
                        )
                        field_types = field_types.join(
                            TypeSet.from_iterable(annotation_members(annotation)),
                            max_members=self.max_variant_members,
                        )
                    if matched:
                        continue
                class_def = lookup_class(str(candidate_type))
                field = lookup_field(class_def, field_name) if class_def else None
                if field is None:
                    continue
                matched = True
                annotation = field.annotation
                if class_def is not None:
                    annotation = (
                        substitute_annotation(
                            annotation,
                            class_bindings(str(candidate_type), class_def),
                        )
                        or annotation
                    )
                field_types = field_types.join(
                    TypeSet.from_iterable(annotation_members(annotation)),
                    max_members=self.max_variant_members,
                )
            if not matched:
                invalid.append(typ)
                continue
        if invalid:
            raise TypeFlowError(
                f"field '{field_name}' is not available for possible "
                + f"type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return field_types.to_storage_type()

    def _slice_field_storage_type(
        self: _MethodDispatchHost, type_set: TypeSet, field_name: str
    ) -> str | None:
        if type_set.is_top or type_set.is_bottom:
            return None
        if parse_type("slice") not in type_set.members:
            return None
        if any(member != parse_type("slice") for member in type_set.members):
            return None
        if field_name in {"start", "stop", "step"}:
            return "int64"
        if field_name in {"has_start", "has_stop", "has_step"}:
            return "bool"
        return None

    def _slice_field_value(
        self: _MethodDispatchHost,
        receiver_value: AbstractValue,
        field_name: str,
        storage_type: str,
    ) -> AbstractValue | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if storage_type not in {"int64", "bool"}:
            return None
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None
        if receiver_value.type_set.members != frozenset({parse_type("slice")}):
            return None
        if field_name not in {
            "start",
            "stop",
            "step",
            "has_start",
            "has_stop",
            "has_step",
        }:
            return None
        const_value = UNKNOWN_CONST
        if isinstance(receiver_value.const_value, SliceExpr):
            parts = {
                "start": receiver_value.const_value.start,
                "stop": receiver_value.const_value.stop,
                "step": receiver_value.const_value.step,
            }
            if field_name.startswith("has_"):
                const_value = parts[field_name[len("has_") :]] is not None
            else:
                part = parts[field_name]
                if part is None:
                    default_value = 1 if field_name == "step" else 0
                    return replace(
                        AbstractValue.of_type(
                            "int64",
                            const_value=default_value,
                            origin=f"slice field {field_name}",
                        ),
                        storage_type=storage_type,
                    )
                if (
                    isinstance(part, Literal)
                    and isinstance(part.value, int)
                    and not isinstance(part.value, bool)
                ):
                    return replace(
                        AbstractValue.of_type(
                            "int64",
                            const_value=part.value,
                            origin=f"slice field {field_name}",
                        ),
                        storage_type=storage_type,
                    )
        value = AbstractValue.from_type_set(
            TypeSet.from_iterable(annotation_members(storage_type)),
            storage_type=storage_type,
            origin=f"slice field {field_name}",
        )
        return replace(value, const_value=const_value)

    def _lookup_field(
        self: _MethodDispatchHost, class_def: ClassDef | None, field_name: str
    ) -> FieldDef | None:
        if class_def is None:
            return None
        class_mro = (
            # Cross-responsibility host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        for current in class_mro(class_def):
            for field_def in current.fields:
                if field_def.name == field_name:
                    return field_def
        return None

    def _lookup_method(
        self: _MethodDispatchHost, class_def: ClassDef, method_name: str
    ) -> FunctionDef | None:
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        methods = lookup_methods(class_def, method_name)
        return methods[0] if methods else None

    def _lookup_methods(
        self: _MethodDispatchHost, class_def: ClassDef, method_name: str
    ) -> tuple[FunctionDef, ...]:
        class_mro = (
            # Cross-responsibility host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        for current in class_mro(class_def):
            methods = tuple(
                method for method in current.methods if method.name == method_name
            )
            if methods:
                return methods
        return ()

    def _lookup_method_layers(
        self: _MethodDispatchHost, class_def: ClassDef, method_name: str
    ) -> tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]:
        class_mro = (
            # Cross-responsibility host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        layers: list[tuple[ClassDef, tuple[FunctionDef, ...]]] = []
        for current in class_mro(class_def):
            methods = tuple(
                method for method in current.methods if method.name == method_name
            )
            if methods:
                layers.append((current, methods))
        return tuple(layers)

    def _is_readonly_builtin_method(
        self: _MethodDispatchHost, method_name: str
    ) -> bool:
        return method_name in {
            "contains",
            "copy",
            "get",
            "keys",
            "values",
            "items",
            "index",
            "count",
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
            "issubset",
            "issuperset",
            "isdisjoint",
            "startswith",
            "__str__",
            "endswith",
            "find",
            "rfind",
            "rindex",
            "replace",
            "lower",
            "upper",
            "casefold",
            "capitalize",
            "title",
            "swapcase",
            "center",
            "ljust",
            "rjust",
            "zfill",
            "expandtabs",
            "strip",
            "lstrip",
            "rstrip",
            "removeprefix",
            "removesuffix",
            "split",
            "rsplit",
            "splitlines",
            "partition",
            "rpartition",
            "join",
            *STR_PREDICATE_METHODS,
            "byte_at",
            "byte_slice",
            "codepoint_at",
            "codepoint_len",
            "grapheme_len",
        }
