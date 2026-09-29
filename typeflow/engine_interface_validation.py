"""TypeFlow interface implementation validation responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["InterfaceValidation"]

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import AbstractValue
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
)


class _InterfaceValidationHost(Protocol):
    """声明 interface 校验所需的最小宿主协作面。"""

    _qualified_class_name: Callable[..., str]
    _resolve_annotation: Callable[..., str | None]
    _substitute_soft_interface_annotation: Callable[..., str | None]
    _class_name_matches: Callable[..., bool]
    _annotation_assignable_to: Callable[..., bool]
    _effect_subset: Callable[..., bool]
    _canonical_class_value_name: Callable[..., str]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _substitute_annotation: Callable[..., str | None]
    _interface_associated_types: Callable[..., dict[str, str | None]]
    _interface_satisfies: Callable[..., bool]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _interface_mro: Callable[..., tuple[InterfaceDef, ...]]
    _qualified_interface_name: Callable[..., str]
    _class_defs: Callable[..., tuple[ClassDef, ...]]
    _interface_constraint: Callable[..., tuple[str, dict[str, str]]]
    _lookup_interface_by_name: Callable[..., object | None]
    _validate_interface_constraint_keys: Callable[..., None]
    _interface_methods: Callable[..., tuple[FunctionDef, ...]]
    _lookup_method: Callable[..., FunctionDef | None]
    _signature_accepts_all_required_arities: Callable[..., bool]
    _class_associated_bindings_for_interface: Callable[..., dict[str, str]]
    _lookup_soft_interface_class_by_name: Callable[..., ClassDef | None]
    _is_heap_annotation: Callable[..., bool]
    _prepare_method_call: Callable[
        ...,
        tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None,
    ]
    _solve_method_summary: Callable[..., AbstractValue]
    _method_key: Callable[..., FunctionKey]
    _summaries: dict[FunctionKey, FunctionSummary]
    _split_constraint_items: Callable[..., tuple[str, ...]]
    _class_type_param_bindings_for_surface: Callable[..., dict[str, str]]
    _substitute_class_type_annotation: Callable[..., str | None]
    _class_associated_binding_layers: Callable[..., tuple[tuple[ClassDef, dict[str, str]], ...]]
    _substitute_associated_annotation: Callable[..., str | None]
    _validate_interface_method_signature: Callable[..., None]
    _validate_interface_method_effects: Callable[..., None]
    _infer_method_effects: Callable[..., EffectSet]
    _substitute_interface_method_annotation: Callable[..., str | None]


class InterfaceValidation:
    """校验接口方法签名、effects 和 associated type 实现。"""

    def _soft_interface_method_signature_compatible(
        self: _InterfaceValidationHost,
        class_def: ClassDef,
        interface_class: ClassDef,
        interface_name: str,
        requirement: FunctionDef,
        implementation: FunctionDef,
    ) -> bool:
        interface_self_types = {
            interface_class.name,
            self._qualified_class_name(interface_class),
            self._interface_constraint(interface_name)[0],
        }
        for index, (required_param, implemented_param) in enumerate(
            zip(requirement.params, implementation.params)
        ):
            required_annotation = self._resolve_annotation(
                self._substitute_soft_interface_annotation(
                    required_param.annotation,
                    interface_class,
                    class_def,
                    interface_name,
                )
            )
            implemented_annotation = self._resolve_annotation(
                implemented_param.annotation
            )
            if required_annotation is None or implemented_annotation is None:
                continue
            if (
                index == 0
                and required_annotation in interface_self_types
                and self._class_name_matches(class_def, implemented_annotation)
            ):
                continue
            if not self._annotation_assignable_to(
                required_annotation, implemented_annotation
            ):
                return False
        required_return = self._resolve_annotation(
            self._substitute_soft_interface_annotation(
                requirement.return_annotation,
                interface_class,
                class_def,
                interface_name,
            )
        )
        implemented_return = self._resolve_annotation(implementation.return_annotation)
        if required_return is not None and (
            implemented_return is None
            or not self._annotation_assignable_to(implemented_return, required_return)
        ):
            return False
        required_effects = requirement.declared_effects or EffectSet.empty()
        implemented_effects = implementation.declared_effects
        if implemented_effects is None:
            implemented_effects = self._infer_method_effects(
                class_def, interface_name, implementation
            )
        return self._effect_subset(implemented_effects, required_effects)

    def _interface_constraint(
        self: _InterfaceValidationHost, interface_name: str
    ) -> tuple[str, dict[str, str]]:
        if "[" not in interface_name or not interface_name.endswith("]"):
            return interface_name, {}
        base, raw_bindings = interface_name.split("[", 1)
        bindings: dict[str, str] = {}
        for item in self._split_constraint_items(raw_bindings[:-1]):
            if not item:
                continue
            if "=" not in item:
                return interface_name, {}
            name, value = item.split("=", 1)
            bindings[name.strip()] = (
                self._resolve_annotation(value.strip()) or value.strip()
            )
        return base.strip(), bindings

    def _split_constraint_items(self: _InterfaceValidationHost, text: str) -> tuple[str, ...]:
        parts: list[str] = []
        depth = 0
        start = 0
        for index, ch in enumerate(text):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append(text[start:index].strip())
                start = index + 1
        tail = text[start:].strip()
        if tail:
            parts.append(tail)
        return tuple(parts)

    def _class_type_param_bindings_for_surface(
        self: _InterfaceValidationHost,
        class_def: ClassDef,
        class_name: str | None,
    ) -> dict[str, str]:
        if not class_def.type_params:
            return {}
        if class_name is not None:
            canonical = self._canonical_class_value_name(class_name, class_def)
            bindings = self._class_type_arg_bindings(canonical, class_def)
            if bindings:
                return bindings
        return {name: name for name in class_def.type_params}

    def _substitute_class_type_annotation(
        self: _InterfaceValidationHost,
        annotation: str | None,
        class_bindings: dict[str, str],
    ) -> str | None:
        if annotation is None:
            return None
        if class_bindings:
            substituted = (
                self._substitute_annotation(annotation, class_bindings) or annotation
            )
        else:
            substituted = annotation
        return self._resolve_annotation(substituted) or substituted

    def _class_associated_bindings_for_interface(
        self: _InterfaceValidationHost,
        class_def: ClassDef,
        interface_name: str,
        *,
        class_name: str | None = None,
    ) -> dict[str, str]:
        bindings: dict[str, str] = {}
        for name, annotation in self._interface_associated_types(
            interface_name
        ).items():
            if annotation is not None:
                bindings[name] = self._resolve_annotation(annotation) or annotation
        for current, class_bindings in self._class_associated_binding_layers(
            class_def, class_name=class_name
        ):
            for implemented in current.implements:
                implemented_name, implemented_bindings = self._interface_constraint(
                    implemented
                )
                if self._interface_satisfies(
                    implemented_name, interface_name, actual_module=current.module
                ):
                    bindings.update(
                        {
                            name: self._substitute_class_type_annotation(
                                annotation, class_bindings
                            )
                            or annotation
                            for name, annotation in implemented_bindings.items()
                        }
                    )
            if current.associated_types:
                bindings.update(
                    {
                        name: self._substitute_class_type_annotation(
                            annotation, class_bindings
                        )
                        or annotation
                        for name, annotation in current.associated_types.items()
                        if annotation is not None
                    }
                )
        return bindings

    def _class_associated_binding_layers(
        self: _InterfaceValidationHost,
        class_def: ClassDef,
        *,
        class_name: str | None = None,
        stack: tuple[str, ...] = (),
    ) -> tuple[tuple[ClassDef, dict[str, str]], ...]:
        class_key = self._qualified_class_name(class_def)
        if class_key in stack:
            return ()
        class_bindings = self._class_type_param_bindings_for_surface(
            class_def, class_name
        )
        layers: list[tuple[ClassDef, dict[str, str]]] = []
        for base_name in class_def.bases:
            substituted_base = (
                self._substitute_annotation(base_name, class_bindings) or base_name
            )
            base = self._lookup_class_by_name(substituted_base, module=class_def.module)
            if base is None:
                continue
            layers.extend(
                self._class_associated_binding_layers(
                    base,
                    class_name=substituted_base,
                    stack=(*stack, class_key),
                )
            )
        layers.append((class_def, class_bindings))
        return tuple(layers)

    def _substitute_associated_annotation(
        self: _InterfaceValidationHost,
        annotation: str | None,
        interface_name: str,
        class_def: ClassDef,
        *,
        class_name: str | None = None,
    ) -> str | None:
        if annotation is None:
            return None
        base_name, _ = self._interface_constraint(interface_name)
        bindings = self._class_associated_bindings_for_interface(
            class_def,
            base_name,
            class_name=class_name,
        )
        result = annotation
        interface_refs: set[str] = {base_name}
        for interface in self._interface_mro(base_name):
            interface_refs.add(interface.name)
            interface_refs.add(self._qualified_interface_name(interface))
        interface_names = sorted(interface_refs, key=len, reverse=True)
        for name, value in sorted(
            bindings.items(), key=lambda item: len(item[0]), reverse=True
        ):
            for interface_ref in interface_names:
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
        return result

    def _validate_interface_implementations(self: _InterfaceValidationHost) -> None:
        for class_def in self._class_defs():
            for interface_name in class_def.implements:
                base_name, _ = self._interface_constraint(interface_name)
                interface = self._lookup_interface_by_name(
                    base_name, module=class_def.module
                )
                if interface is None:
                    raise TypeFlowError(
                        f"class '{class_def.name}' implements unknown interface '{interface_name}'"
                    )
                resolved_interface_name = self._qualified_interface_name(interface)
                self._validate_interface_constraint_keys(
                    interface_name, module=class_def.module
                )
                associated_types = self._interface_associated_types(
                    resolved_interface_name
                )
                if associated_types:
                    bindings = self._class_associated_bindings_for_interface(
                        class_def, resolved_interface_name
                    )
                    missing = [
                        name
                        for name, default in associated_types.items()
                        if default is None and name not in bindings
                    ]
                    if missing:
                        raise TypeFlowError(
                            f"class '{class_def.name}' is missing associated type binding(s) "
                            f"for interface '{base_name}': {', '.join(missing)}"
                        )
                for requirement in self._interface_methods(resolved_interface_name):
                    implementation = self._lookup_method(class_def, requirement.name)
                    if implementation is None:
                        raise TypeFlowError(
                            f"class '{class_def.name}' does not implement method "
                            f"'{requirement.name}' from interface '{interface_name}'"
                        )
                    if not self._signature_accepts_all_required_arities(
                        implementation.params, requirement.params
                    ):
                        raise TypeFlowError(
                            f"class '{class_def.name}' method '{requirement.name}' has "
                            f"incompatible arity for interface '{interface_name}'"
                        )
                    self._validate_interface_method_signature(
                        class_def, resolved_interface_name, requirement, implementation
                    )

    def _validate_interface_method_signature(
        self: _InterfaceValidationHost,
        class_def: ClassDef,
        interface_name: str,
        requirement: FunctionDef,
        implementation: FunctionDef,
        *,
        class_name: str | None = None,
    ) -> None:
        base_interface_name, _ = self._interface_constraint(interface_name)
        class_bindings = self._class_type_param_bindings_for_surface(
            class_def, class_name
        )
        for index, (required_param, implemented_param) in enumerate(
            zip(requirement.params, implementation.params)
        ):
            required_annotation = self._resolve_annotation(
                self._substitute_associated_annotation(
                    required_param.annotation,
                    interface_name,
                    class_def,
                    class_name=class_name,
                )
            )
            implemented_annotation = self._resolve_annotation(
                self._substitute_class_type_annotation(
                    implemented_param.annotation, class_bindings
                )
            )
            if required_annotation is None or implemented_annotation is None:
                continue
            interface_self_types = {
                name
                for interface in self._interface_mro(base_interface_name)
                for name in (interface.name, self._qualified_interface_name(interface))
            }
            if (
                index == 0
                and required_annotation in interface_self_types
                and self._class_name_matches(class_def, implemented_annotation)
            ):
                continue
            if not self._annotation_assignable_to(
                required_annotation, implemented_annotation
            ):
                raise TypeFlowError(
                    f"class '{class_def.name}' method '{requirement.name}' parameter "
                    f"'{implemented_param.name}' is incompatible with interface "
                    f"'{interface_name}'"
                )
        required_return = self._resolve_annotation(
            self._substitute_associated_annotation(
                requirement.return_annotation,
                interface_name,
                class_def,
                class_name=class_name,
            )
        )
        implemented_return = self._resolve_annotation(
            self._substitute_class_type_annotation(
                implementation.return_annotation, class_bindings
            )
        )
        if required_return is None:
            self._validate_interface_method_effects(
                class_def, interface_name, requirement, implementation
            )
            return
        if implemented_return is None or not self._annotation_assignable_to(
            implemented_return, required_return
        ):
            raise TypeFlowError(
                f"class '{class_def.name}' method '{requirement.name}' return type "
                f"is incompatible with interface '{interface_name}'"
            )
        self._validate_interface_method_effects(
            class_def, interface_name, requirement, implementation
        )

    def _validate_interface_method_effects(
        self: _InterfaceValidationHost,
        class_def: ClassDef,
        interface_name: str,
        requirement: FunctionDef,
        implementation: FunctionDef,
    ) -> None:
        required_effects = requirement.declared_effects or EffectSet.empty()
        implemented_effects = implementation.declared_effects
        if implemented_effects is None:
            implemented_effects = self._infer_method_effects(
                class_def, interface_name, implementation
            )
        if not self._effect_subset(implemented_effects, required_effects):
            raise TypeFlowError(
                f"class '{class_def.name}' method '{requirement.name}' effects are "
                f"incompatible with interface '{interface_name}'"
            )

    def _infer_method_effects(
        self: _InterfaceValidationHost,
        class_def: ClassDef,
        interface_name: str,
        method: FunctionDef,
    ) -> EffectSet:
        receiver = AbstractValue.of_type(
            class_def.name,
            object_ids=(f"effect:{class_def.name}:{method.name}:self",),
            origin=f"effect receiver {class_def.name}",
        )
        args: list[AbstractValue] = []
        for param in method.params[1:]:
            annotation = self._substitute_interface_method_annotation(
                param.annotation, interface_name, class_def
            )
            resolved = self._resolve_annotation(annotation) or annotation
            if resolved is None or resolved == "unknown":
                args.append(AbstractValue.unknown(origin=f"effect param {param.name}"))
            else:
                object_ids = (
                    (f"effect:{class_def.name}:{method.name}:{param.name}",)
                    if self._is_heap_annotation(resolved)
                    else ()
                )
                args.append(
                    AbstractValue.of_type(
                        resolved,
                        object_ids=object_ids,
                        origin=f"effect param {param.name}",
                    )
                )
        prepared = self._prepare_method_call(
            method, receiver, args, class_def=class_def
        )
        if prepared is None:
            return EffectSet.empty()
        specialized, narrowed_receiver, narrowed_args = prepared
        _ = self._solve_method_summary(
            class_def, specialized, narrowed_receiver, narrowed_args
        )
        call_args = [narrowed_receiver, *narrowed_args]
        summary = self._summaries.get(
            self._method_key(class_def, specialized, call_args)
        )
        return summary.effects if summary is not None else EffectSet.empty()

    def _substitute_interface_method_annotation(
        self: _InterfaceValidationHost,
        annotation: str | None,
        interface_name: str,
        class_def: ClassDef,
    ) -> str | None:
        if annotation is None:
            return None
        base_name, _ = self._interface_constraint(interface_name)
        if (
            self._lookup_interface_by_name(base_name, module=class_def.module)
            is not None
        ):
            return self._substitute_associated_annotation(
                annotation, interface_name, class_def
            )
        soft_interface = self._lookup_soft_interface_class_by_name(
            base_name, module=class_def.module
        )
        if soft_interface is not None:
            return self._substitute_soft_interface_annotation(
                annotation, soft_interface, class_def, interface_name
            )
        return annotation
