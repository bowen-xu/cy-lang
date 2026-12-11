"""TypeFlow method receiver and attribute surface responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["MethodSurface"]

from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import STR_PREDICATE_METHODS
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    SummaryStatus,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _MethodSurfaceHost(Protocol):
    """Minimal host collaboration contract required for method surface analysis."""

    _summaries: dict[FunctionKey, FunctionSummary]
    _active_summaries: set[FunctionKey]
    _seeded_summary_keys: set[FunctionKey]

    def _read_vref_surface_value(self, value: AbstractValue) -> AbstractValue: ...

    def _has_cref_receiver(self, receiver: AbstractValue) -> bool: ...

    def _read_cref_value(
        self, value: AbstractValue, env: TypeEnv | None = None
    ) -> AbstractValue: ...

    def _ref_like_surface_has_method(
        self, receiver: AbstractValue, method_name: str
    ) -> bool: ...

    def _read_ref_like_value(
        self, value: AbstractValue, env: TypeEnv | None = None
    ) -> AbstractValue: ...

    def _is_readonly_builtin_method(self, method_name: str) -> bool: ...

    def _is_ref_like_type(self, typ: TypeKey) -> bool: ...

    def _type_has_attr(self, typ: TypeKey, attr_name: str) -> bool: ...

    def _readonly_receiver_method_mutates(
        self,
        readonly_receiver: bool,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> bool: ...

    def _type_object_has_attr(self, typ: TypeKey, attr_name: str) -> bool: ...

    def _has_attr_surface_type_set(self, typ: TypeKey) -> TypeSet: ...

    def _method_key(
        self, class_def: ClassDef, method: FunctionDef, args: list[AbstractValue]
    ) -> FunctionKey: ...

    def _interface_constraint(
        self, interface_name: str
    ) -> tuple[str, dict[str, str]]: ...

    def _lookup_interface_by_name(
        self, name: str, module: str | None = None
    ) -> InterfaceDef | None: ...

    def _lookup_soft_interface_class_by_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _interface_methods(self, interface_name: str) -> tuple[FunctionDef, ...]: ...

    def _soft_interface_methods(
        self, interface_class: ClassDef
    ) -> tuple[FunctionDef, ...]: ...

    def _lookup_class_by_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _lookup_field(
        self, class_def: ClassDef | None, field_name: str
    ) -> FieldDef | None: ...

    def _lookup_method(
        self, class_def: ClassDef, method_name: str
    ) -> FunctionDef | None: ...

    def _primitive_operator_method_exists(self, typ: TypeKey, name: str) -> bool: ...

    def _dict_type_object_has_builtin_method(
        self, target: TypeKey, name: str
    ) -> bool: ...

    def _type_object_dispatch_classes_for_target(
        self, target: TypeKey
    ) -> tuple[ClassDef, ...]: ...

    def _lookup_method_layers(
        self, class_def: ClassDef, method_name: str
    ) -> tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]: ...

    def _method_expects_receiver(self, method: FunctionDef) -> bool: ...

    def _is_soft_interface_class(self, class_def: ClassDef) -> bool: ...

    def _class_defs(self) -> tuple[ClassDef, ...]: ...

    def _class_satisfies_interface(
        self, class_def: ClassDef, interface_name: str, *, class_name: str | None = None
    ) -> bool: ...

    def _prepare_method_call(
        self,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        *,
        class_def: ClassDef | None = None,
    ) -> tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None: ...

    def _materialize_summary_return_for_call(
        self,
        summary: FunctionSummary,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
        fallback_value: AbstractValue | None = None,
    ) -> AbstractValue: ...

    def _solve_function_summary(
        self,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue: ...

    def _module_init_summary_base_env(
        self, function: FunctionDef, env: TypeEnv | None
    ) -> TypeEnv | None: ...


def _builtin_sequence_has_attr(typ: TypeKey, attr_name: str) -> bool:
    """Check the static attribute allowlist for slices, sequences, and iterators."""
    if typ == parse_type("slice"):
        return attr_name in {
            "start",
            "stop",
            "step",
            "has_start",
            "has_stop",
            "has_step",
        }
    if typ.kind == TypeKind.LIST:
        return attr_name in {
            "append",
            "extend",
            "insert",
            "remove",
            "pop",
            "reverse",
            "sort",
            "clear",
            "contains",
            "index",
            "count",
            "copy",
        }
    if typ.kind == TypeKind.ILIST:
        return attr_name in {"contains", "index", "count", "copy"}
    if typ == parse_type("range"):
        return attr_name in {"contains", "index", "count"}
    if typ.kind in {TypeKind.TUPLE, TypeKind.ARRAY}:
        return attr_name in {"contains", "index", "count"}
    if typ.kind in {
        TypeKind.ITER,
        TypeKind.DICT_KEYS,
        TypeKind.DICT_VALUES,
        TypeKind.DICT_ITEMS,
    }:
        return attr_name == "contains"
    return False


def _builtin_mapping_set_has_attr(typ: TypeKey, attr_name: str) -> bool:
    """Check the static attribute allowlist for dict/set."""
    if typ.kind == TypeKind.DICT:
        return attr_name in {
            "get",
            "update",
            "remove",
            "pop",
            "popitem",
            "setdefault",
            "clear",
            "keys",
            "values",
            "items",
            "contains",
            "copy",
        }
    if typ.kind == TypeKind.SET:
        return attr_name in {
            "add",
            "update",
            "intersection_update",
            "difference_update",
            "symmetric_difference_update",
            "remove",
            "discard",
            "pop",
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
            "issubset",
            "issuperset",
            "isdisjoint",
            "clear",
            "contains",
            "copy",
        }
    return False


def _builtin_string_has_attr(typ: TypeKey, attr_name: str) -> bool:
    """Check the static attribute allowlist for strings."""
    if typ != parse_type("str"):
        return False
    return attr_name in {
        "contains",
        "startswith",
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
        "index",
        "count",
        "byte_at",
        "byte_slice",
        "codepoint_at",
        "codepoint_len",
        "grapheme_len",
    }


def _builtin_type_has_attr(typ: TypeKey, attr_name: str) -> bool:
    """Check the static attribute allowlist for built-in containers, slices, and strings."""
    return (
        _builtin_sequence_has_attr(typ, attr_name)
        or _builtin_mapping_set_has_attr(typ, attr_name)
        or _builtin_string_has_attr(typ, attr_name)
    )


class MethodSurface:
    """Resolve receiver surface, attribute existence, and method summary."""

    def _method_call_surface_receiver(
        self: _MethodSurfaceHost,
        receiver: AbstractValue,
        env: TypeEnv,
        method_name: str,
    ) -> AbstractValue:
        read_vref_surface_value = (
            # Cross-responsibility host contract.
            self._read_vref_surface_value  # pyright: ignore[reportPrivateUsage]
        )
        has_cref_receiver = (
            # Cross-responsibility host contract.
            self._has_cref_receiver  # pyright: ignore[reportPrivateUsage]
        )
        read_cref_value = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        ref_like_surface_has_method = (
            # Cross-responsibility host contract.
            self._ref_like_surface_has_method  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        is_readonly_builtin_method = (
            # Cross-responsibility host contract.
            self._is_readonly_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        receiver = read_vref_surface_value(receiver)
        if has_cref_receiver(receiver):
            return read_cref_value(receiver, env)
        if ref_like_surface_has_method(receiver, method_name):
            return read_ref_like_value(receiver, env)
        if is_readonly_builtin_method(method_name):
            return read_ref_like_value(receiver, env)
        return receiver

    def _ref_like_surface_has_method(
        self: _MethodSurfaceHost, receiver: AbstractValue, method_name: str
    ) -> bool:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        type_has_attr = (
            # Cross-responsibility host contract.
            self._type_has_attr  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        saw_ref_like = False
        for member in receiver.type_set.members:
            if not is_ref_like_type(member):
                continue
            saw_ref_like = True
            for surface_type in type_members_from_storage_type(member.args[0]):
                if type_has_attr(surface_type, method_name):
                    return True
        return saw_ref_like

    def _has_cref_receiver(self: _MethodSurfaceHost, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return any(member.kind == TypeKind.CREF for member in receiver.type_set.members)

    def _reject_readonly_receiver_method_effects(
        self: _MethodSurfaceHost,
        method_name: str,
        readonly_receiver: bool,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> None:
        readonly_receiver_method_mutates = (
            # Cross-responsibility host contract.
            self._readonly_receiver_method_mutates  # pyright: ignore[reportPrivateUsage]
        )
        if readonly_receiver_method_mutates(
            readonly_receiver, class_def, method, call_args
        ):
            raise TypeFlowError(
                f"cannot call mutating method '{method_name}' through cref receiver"
            )

    def _readonly_receiver_method_mutates(
        self: _MethodSurfaceHost,
        readonly_receiver: bool,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> bool:
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        method_key = (
            # Cross-responsibility host contract.
            self._method_key  # pyright: ignore[reportPrivateUsage]
        )
        if not readonly_receiver:
            return False
        summary = summaries.get(method_key(class_def, method, call_args))
        effects = (
            summary.effects
            if summary is not None
            else (method.declared_effects or EffectSet.empty())
        )
        return (
            0 in effects.mutates_params
            or 0 in effects.consumes_params
            or 0 in effects.deletes_params
        )

    def _is_interface_type(self: _MethodSurfaceHost, typ: TypeKey) -> bool:
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft_interface_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_name, _ = interface_constraint(str(typ))
        return (
            lookup_interface_by_name(interface_name) is not None
            or lookup_soft_interface_class_by_name(interface_name) is not None
        )

    def _interface_type_has_method(
        self: _MethodSurfaceHost, typ: TypeKey, method_name: str
    ) -> bool:
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft_interface_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_methods = (
            # Cross-responsibility host contract.
            self._interface_methods  # pyright: ignore[reportPrivateUsage]
        )
        soft_interface_methods = (
            # Cross-responsibility host contract.
            self._soft_interface_methods  # pyright: ignore[reportPrivateUsage]
        )
        interface_name, _ = interface_constraint(str(typ))
        interface = lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(
                method.name == method_name
                for method in interface_methods(interface_name)
            )
        soft_interface = lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(
                method.name == method_name
                for method in soft_interface_methods(soft_interface)
            )
        return False

    def _type_has_attr(self: _MethodSurfaceHost, typ: TypeKey, attr_name: str) -> bool:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_field = (
            # Cross-responsibility host contract.
            self._lookup_field  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method = (
            # Cross-responsibility host contract.
            self._lookup_method  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft_interface_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_methods = (
            # Cross-responsibility host contract.
            self._interface_methods  # pyright: ignore[reportPrivateUsage]
        )
        soft_interface_methods = (
            # Cross-responsibility host contract.
            self._soft_interface_methods  # pyright: ignore[reportPrivateUsage]
        )
        type_object_has_attr = (
            # Cross-responsibility host contract.
            self._type_object_has_attr  # pyright: ignore[reportPrivateUsage]
        )
        primitive_operator_method_exists = (
            # Cross-responsibility host contract.
            self._primitive_operator_method_exists  # pyright: ignore[reportPrivateUsage]
        )
        class_def = lookup_class_by_name(str(typ))
        if class_def is not None:
            return (
                lookup_field(class_def, attr_name) is not None
                or lookup_method(class_def, attr_name) is not None
            )
        interface_name, _ = interface_constraint(str(typ))
        interface = lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(
                method.name == attr_name for method in interface_methods(interface_name)
            )
        soft_interface = lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(
                method.name == attr_name
                for method in soft_interface_methods(soft_interface)
            )
        if typ.kind == TypeKind.TYPE_OBJECT:
            return type_object_has_attr(typ, attr_name)
        if typ.kind == TypeKind.PRIMITIVE and attr_name == "__str__":
            return True
        if typ.kind == TypeKind.PRIMITIVE and primitive_operator_method_exists(
            typ, attr_name
        ):
            return True
        return _builtin_type_has_attr(typ, attr_name)

    def _type_object_has_attr(
        self: _MethodSurfaceHost, typ: TypeKey, attr_name: str
    ) -> bool:
        dict_type_object_has_builtin_method = (
            # Cross-responsibility host contract.
            self._dict_type_object_has_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        type_object_dispatch_classes_for_target = (
            # Cross-responsibility host contract.
            self._type_object_dispatch_classes_for_target  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method_layers = (
            # Cross-responsibility host contract.
            self._lookup_method_layers  # pyright: ignore[reportPrivateUsage]
        )
        method_expects_receiver = (
            # Cross-responsibility host contract.
            self._method_expects_receiver  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
            return False
        target = typ.args[0]
        if dict_type_object_has_builtin_method(target, attr_name):
            return True
        for class_def in type_object_dispatch_classes_for_target(target):
            for _, methods in lookup_method_layers(class_def, attr_name):
                if any(not method_expects_receiver(method) for method in methods):
                    return True
        return False

    def _type_has_attr_state(
        self: _MethodSurfaceHost, typ: TypeKey, attr_name: str
    ) -> bool | None:
        has_attr_surface_type_set = (
            # Cross-responsibility host contract.
            self._has_attr_surface_type_set  # pyright: ignore[reportPrivateUsage]
        )
        type_has_attr = (
            # Cross-responsibility host contract.
            self._type_has_attr  # pyright: ignore[reportPrivateUsage]
        )
        surface = has_attr_surface_type_set(typ)
        if surface.is_top:
            return None
        if surface.is_bottom:
            return False
        results = tuple(type_has_attr(member, attr_name) for member in surface.members)
        if all(results):
            return True
        if not any(results):
            return False
        return None

    def _has_attr_surface_type_set(self: _MethodSurfaceHost, typ: TypeKey) -> TypeSet:
        if typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} and typ.args:
            return TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
        return TypeSet.of(typ)

    def _dispatch_classes_for_type(
        self: _MethodSurfaceHost, typ: TypeKey
    ) -> tuple[ClassDef, ...]:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        is_soft_interface_class = (
            # Cross-responsibility host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft_interface_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_defs = (
            # Cross-responsibility host contract.
            self._class_defs  # pyright: ignore[reportPrivateUsage]
        )
        class_satisfies_interface = (
            # Cross-responsibility host contract.
            self._class_satisfies_interface  # pyright: ignore[reportPrivateUsage]
        )
        class_def = lookup_class_by_name(str(typ))
        if class_def is not None and not is_soft_interface_class(class_def):
            return (class_def,)
        interface_name, _ = interface_constraint(str(typ))
        interface = lookup_interface_by_name(interface_name)
        soft_interface = lookup_soft_interface_class_by_name(interface_name)
        if interface is None and soft_interface is None:
            return ()
        return tuple(
            class_def
            for class_def in class_defs()
            if soft_interface is None or not is_soft_interface_class(class_def)
            if class_satisfies_interface(class_def, str(typ))
        )

    def _solve_method_summary(
        self: _MethodSurfaceHost,
        class_def: ClassDef,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        prepare_method_call = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        method_key = (
            # Cross-responsibility host contract.
            self._method_key  # pyright: ignore[reportPrivateUsage]
        )
        active_summaries = (
            # Cross-responsibility host contract.
            self._active_summaries  # pyright: ignore[reportPrivateUsage]
        )
        solve_function_summary = (
            # Cross-responsibility host contract.
            self._solve_function_summary  # pyright: ignore[reportPrivateUsage]
        )
        materialize_summary_return_for_call = (
            # Cross-responsibility host contract.
            self._materialize_summary_return_for_call  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        seeded_summary_keys = (
            # Cross-responsibility host contract.
            self._seeded_summary_keys  # pyright: ignore[reportPrivateUsage]
        )
        module_init_summary_base_env = (
            # Cross-responsibility host contract.
            self._module_init_summary_base_env  # pyright: ignore[reportPrivateUsage]
        )
        prepared = prepare_method_call(method, receiver, args, class_def=class_def)
        if prepared is None:
            raise TypeFlowError(
                f"method '{method.name}' does not accept argument type(s)"
            )
        method, receiver, args = prepared
        call_args = [receiver, *args]
        key = method_key(class_def, method, call_args)
        summary = summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            summaries[key] = summary
        if key in active_summaries:
            return materialize_summary_return_for_call(
                summary,
                key,
                call_args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return materialize_summary_return_for_call(
                summary,
                key,
                call_args,
                env=env,
                materialization_site=materialization_site,
            )
        value = solve_function_summary(
            method,
            key,
            call_args,
            base_env=module_init_summary_base_env(method, env),
        )
        return materialize_summary_return_for_call(
            summary,
            key,
            call_args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _solve_static_method_summary(
        self: _MethodSurfaceHost,
        class_def: ClassDef,
        method: FunctionDef,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        method_key = (
            # Cross-responsibility host contract.
            self._method_key  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        active_summaries = (
            # Cross-responsibility host contract.
            self._active_summaries  # pyright: ignore[reportPrivateUsage]
        )
        solve_function_summary = (
            # Cross-responsibility host contract.
            self._solve_function_summary  # pyright: ignore[reportPrivateUsage]
        )
        materialize_summary_return_for_call = (
            # Cross-responsibility host contract.
            self._materialize_summary_return_for_call  # pyright: ignore[reportPrivateUsage]
        )
        seeded_summary_keys = (
            # Cross-responsibility host contract.
            self._seeded_summary_keys  # pyright: ignore[reportPrivateUsage]
        )
        module_init_summary_base_env = (
            # Cross-responsibility host contract.
            self._module_init_summary_base_env  # pyright: ignore[reportPrivateUsage]
        )
        key = method_key(class_def, method, args)
        summary = summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            summaries[key] = summary
        if key in active_summaries:
            return materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = solve_function_summary(
            method,
            key,
            args,
            base_env=module_init_summary_base_env(method, env),
        )
        return materialize_summary_return_for_call(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )
