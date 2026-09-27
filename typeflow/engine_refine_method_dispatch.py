"""TypeFlow method dispatch and field lookup responsibilities."""

from __future__ import annotations

__all__ = ["MethodDispatch"]

from dataclasses import replace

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
from typeflow.engine_constants import _STR_PREDICATE_METHODS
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


class MethodDispatch:
    """处理接口 slot、字段 storage 和方法 lookup。"""

    def _infer_interface_slot_method_call(
        self,
        receiver_type: TypeKey,
        method_name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
    ) -> AbstractValue | None:
        if not self._is_interface_type(receiver_type):
            return None
        result = AbstractValue.bottom()
        matched = False
        for requirement in self._interface_slot_methods_for_type(
            receiver_type, method_name
        ):
            params = (
                requirement.params[1:]
                if self._method_expects_receiver(requirement)
                else requirement.params
            )
            ordered = self._complete_call_args(params, args, kwargs, env)
            if ordered is None:
                continue
            ordered_exprs = (
                self._complete_call_exprs(params, positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            check = replace(requirement, params=params)
            for narrowed in self._function_call_narrowed_candidates(
                check, ordered, ordered_exprs, env
            ):
                specialized = self._specialize_function(check, narrowed)
                self._record_generic_specialization(check, specialized, narrowed)
                return_annotation = specialized.return_annotation or "NoneType"
                return_type = (
                    self._resolve_annotation(return_annotation) or return_annotation
                )
                matched = True
                result = result.join(
                    AbstractValue.from_type_set(
                        TypeSet.from_iterable(self._annotation_members(return_type)),
                        storage_type=return_type,
                        origin=f"interface slot {receiver_type}.{method_name}",
                    ),
                    max_members=self.max_variant_members,
                )
        return result if matched else None

    def _interface_slot_methods_for_type(
        self, receiver_type: TypeKey, method_name: str
    ) -> tuple[FunctionDef, ...]:
        interface_name, _ = self._interface_constraint(str(receiver_type))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return tuple(
                self._substitute_hard_interface_slot_method(
                    method, str(receiver_type), interface
                )
                for method in self._interface_methods(
                    self._qualified_interface_name(interface)
                )
                if method.name == method_name
            )
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return tuple(
                self._substitute_soft_interface_slot_method(
                    method, str(receiver_type), soft_interface
                )
                for method in self._soft_interface_slot_methods(soft_interface)
                if method.name == method_name
            )
        return ()

    def _substitute_soft_interface_slot_method(
        self,
        method: FunctionDef,
        interface_name: str,
        interface_class: ClassDef,
    ) -> FunctionDef:
        return replace(
            method,
            params=tuple(
                replace(
                    param,
                    annotation=self._substitute_soft_interface_annotation(
                        param.annotation,
                        interface_class,
                        interface_class,
                        interface_name,
                    ),
                )
                for param in method.params
            ),
            return_annotation=self._substitute_soft_interface_annotation(
                method.return_annotation,
                interface_class,
                interface_class,
                interface_name,
            ),
        )

    def _substitute_hard_interface_slot_method(
        self,
        method: FunctionDef,
        interface_name: str,
        interface: InterfaceDef,
    ) -> FunctionDef:
        return replace(
            method,
            params=tuple(
                replace(
                    param,
                    annotation=self._substitute_hard_interface_slot_annotation(
                        param.annotation,
                        interface_name,
                        interface,
                    ),
                )
                for param in method.params
            ),
            return_annotation=self._substitute_hard_interface_slot_annotation(
                method.return_annotation,
                interface_name,
                interface,
            ),
        )

    def _substitute_hard_interface_slot_annotation(
        self,
        annotation: str | None,
        interface_name: str,
        interface: InterfaceDef,
    ) -> str | None:
        if annotation is None:
            return None
        base_name, required_bindings = self._interface_constraint(interface_name)
        bindings = {
            name: self._resolve_annotation(default) or default
            for name, default in self._interface_associated_types(
                self._qualified_interface_name(interface)
            ).items()
            if default is not None
        }
        bindings.update(required_bindings)
        result = annotation
        interface_refs: set[str] = {base_name}
        for current in self._interface_mro(self._qualified_interface_name(interface)):
            interface_refs.add(current.name)
            interface_refs.add(self._qualified_interface_name(current))
        for name, value in sorted(
            bindings.items(), key=lambda item: len(item[0]), reverse=True
        ):
            for interface_ref in sorted(interface_refs, key=len, reverse=True):
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
            if result == name:
                result = value
        if bindings:
            result = self._substitute_annotation(result, bindings) or result
        return result

    def _field_storage_type(
        self, receiver_value: AbstractValue, field_name: str
    ) -> str:
        if receiver_value.type_set.is_top:
            return "unknown"
        slice_field = self._slice_field_storage_type(
            receiver_value.type_set, field_name
        )
        if slice_field is not None:
            return slice_field
        field_types: TypeSet = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            candidate_types = (
                type_members_from_storage_type(typ.args[0])
                if self._is_ref_like_type(typ)
                else (typ,)
            )
            matched = False
            for candidate_type in candidate_types:
                if self._is_interface_type(candidate_type):
                    for class_def in self._dispatch_classes_for_type(candidate_type):
                        field = self._lookup_field(class_def, field_name)
                        if field is None:
                            continue
                        matched = True
                        annotation = (
                            self._substitute_annotation(
                                field.annotation,
                                self._class_type_arg_bindings(
                                    str(candidate_type), class_def
                                ),
                            )
                            or field.annotation
                        )
                        field_types = field_types.join(
                            TypeSet.from_iterable(self._annotation_members(annotation)),
                            max_members=self.max_variant_members,
                        )
                    if matched:
                        continue
                class_def = self._lookup_class_by_name(str(candidate_type))
                field = self._lookup_field(class_def, field_name) if class_def else None
                if field is None:
                    continue
                matched = True
                annotation = field.annotation
                if class_def is not None:
                    annotation = (
                        self._substitute_annotation(
                            annotation,
                            self._class_type_arg_bindings(
                                str(candidate_type), class_def
                            ),
                        )
                        or annotation
                    )
                field_types = field_types.join(
                    TypeSet.from_iterable(self._annotation_members(annotation)),
                    max_members=self.max_variant_members,
                )
            if not matched:
                invalid.append(typ)
                continue
        if invalid:
            raise TypeFlowError(
                f"field '{field_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return field_types.to_storage_type()

    def _slice_field_storage_type(
        self, type_set: TypeSet, field_name: str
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
        self,
        receiver_value: AbstractValue,
        field_name: str,
        storage_type: str,
    ) -> AbstractValue | None:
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
            TypeSet.from_iterable(self._annotation_members(storage_type)),
            storage_type=storage_type,
            origin=f"slice field {field_name}",
        )
        return replace(value, const_value=const_value)

    def _lookup_field(
        self, class_def: ClassDef | None, field_name: str
    ) -> FieldDef | None:
        if class_def is None:
            return None
        for current in self._class_mro(class_def):
            for field_def in current.fields:
                if field_def.name == field_name:
                    return field_def
        return None

    def _lookup_method(
        self, class_def: ClassDef, method_name: str
    ) -> FunctionDef | None:
        methods = self._lookup_methods(class_def, method_name)
        return methods[0] if methods else None

    def _lookup_methods(
        self, class_def: ClassDef, method_name: str
    ) -> tuple[FunctionDef, ...]:
        for current in self._class_mro(class_def):
            methods = tuple(
                method for method in current.methods if method.name == method_name
            )
            if methods:
                return methods
        return ()

    def _lookup_method_layers(
        self, class_def: ClassDef, method_name: str
    ) -> tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]:
        layers: list[tuple[ClassDef, tuple[FunctionDef, ...]]] = []
        for current in self._class_mro(class_def):
            methods = tuple(
                method for method in current.methods if method.name == method_name
            )
            if methods:
                layers.append((current, methods))
        return tuple(layers)

    def _is_readonly_builtin_method(self, method_name: str) -> bool:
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
            *_STR_PREDICATE_METHODS,
            "byte_at",
            "byte_slice",
            "codepoint_at",
            "codepoint_len",
            "grapheme_len",
        }
