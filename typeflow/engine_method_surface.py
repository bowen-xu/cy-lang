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
    """method surface 分析所需的最小宿主协作契约。"""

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

    def _interface_constraint(self, interface_name: str) -> tuple[str, dict[str, str]]: ...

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

    def _lookup_method(self, class_def: ClassDef, method_name: str) -> FunctionDef | None: ...

    def _primitive_operator_method_exists(self, typ: TypeKey, name: str) -> bool: ...

    def _dict_type_object_has_builtin_method(self, target: TypeKey, name: str) -> bool: ...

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


class MethodSurface:
    """解析 receiver surface、属性存在性和 method summary。"""

    def _method_call_surface_receiver(
        self: _MethodSurfaceHost, receiver: AbstractValue, env: TypeEnv, method_name: str
    ) -> AbstractValue:
        receiver = self._read_vref_surface_value(receiver)
        if self._has_cref_receiver(receiver):
            return self._read_cref_value(receiver, env)
        if self._ref_like_surface_has_method(receiver, method_name):
            return self._read_ref_like_value(receiver, env)
        if self._is_readonly_builtin_method(method_name):
            return self._read_ref_like_value(receiver, env)
        return receiver

    def _ref_like_surface_has_method(
        self: _MethodSurfaceHost, receiver: AbstractValue, method_name: str
    ) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        saw_ref_like = False
        for member in receiver.type_set.members:
            if not self._is_ref_like_type(member):
                continue
            saw_ref_like = True
            for surface_type in type_members_from_storage_type(member.args[0]):
                if self._type_has_attr(surface_type, method_name):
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
        if self._readonly_receiver_method_mutates(readonly_receiver, class_def, method, call_args):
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
        if not readonly_receiver:
            return False
        summary = self._summaries.get(self._method_key(class_def, method, call_args))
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
        interface_name, _ = self._interface_constraint(str(typ))
        return (
            self._lookup_interface_by_name(interface_name) is not None
            or self._lookup_soft_interface_class_by_name(interface_name) is not None
        )

    def _interface_type_has_method(
        self: _MethodSurfaceHost, typ: TypeKey, method_name: str
    ) -> bool:
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(
                method.name == method_name for method in self._interface_methods(interface_name)
            )
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(
                method.name == method_name
                for method in self._soft_interface_methods(soft_interface)
            )
        return False

    def _type_has_attr(self: _MethodSurfaceHost, typ: TypeKey, attr_name: str) -> bool:
        class_def = self._lookup_class_by_name(str(typ))
        if class_def is not None:
            return (
                self._lookup_field(class_def, attr_name) is not None
                or self._lookup_method(class_def, attr_name) is not None
            )
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(
                method.name == attr_name for method in self._interface_methods(interface_name)
            )
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(
                method.name == attr_name for method in self._soft_interface_methods(soft_interface)
            )
        if typ.kind == TypeKind.TYPE_OBJECT:
            return self._type_object_has_attr(typ, attr_name)
        if typ.kind == TypeKind.PRIMITIVE and attr_name == "__str__":
            return True
        if typ.kind == TypeKind.PRIMITIVE and self._primitive_operator_method_exists(
            typ, attr_name
        ):
            return True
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
        if typ == parse_type("range"):
            return attr_name in {"contains", "index", "count"}
        if typ.kind == TypeKind.TUPLE:
            return attr_name in {"contains", "index", "count"}
        if typ.kind == TypeKind.ARRAY:
            return attr_name in {"contains", "index", "count"}
        if typ.kind in {
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }:
            return attr_name == "contains"
        if typ == parse_type("str"):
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
        return False

    def _type_object_has_attr(
        self: _MethodSurfaceHost, typ: TypeKey, attr_name: str
    ) -> bool:
        if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
            return False
        target = typ.args[0]
        if self._dict_type_object_has_builtin_method(target, attr_name):
            return True
        for class_def in self._type_object_dispatch_classes_for_target(target):
            for _, methods in self._lookup_method_layers(class_def, attr_name):
                if any(not self._method_expects_receiver(method) for method in methods):
                    return True
        return False

    def _type_has_attr_state(
        self: _MethodSurfaceHost, typ: TypeKey, attr_name: str
    ) -> bool | None:
        surface = self._has_attr_surface_type_set(typ)
        if surface.is_top:
            return None
        if surface.is_bottom:
            return False
        results = tuple(self._type_has_attr(member, attr_name) for member in surface.members)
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
        class_def = self._lookup_class_by_name(str(typ))
        if class_def is not None and not self._is_soft_interface_class(class_def):
            return (class_def,)
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if interface is None and soft_interface is None:
            return ()
        return tuple(
            class_def
            for class_def in self._class_defs()
            if soft_interface is None or not self._is_soft_interface_class(class_def)
            if self._class_satisfies_interface(class_def, str(typ))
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
        prepared = self._prepare_method_call(method, receiver, args, class_def=class_def)
        if prepared is None:
            raise TypeFlowError(f"method '{method.name}' does not accept argument type(s)")
        method, receiver, args = prepared
        call_args = [receiver, *args]
        key = self._method_key(class_def, method, call_args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                call_args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                call_args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(
            method,
            key,
            call_args,
            base_env=self._module_init_summary_base_env(method, env),
        )
        return self._materialize_summary_return_for_call(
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
        key = self._method_key(class_def, method, args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(
            method,
            key,
            args,
            base_env=self._module_init_summary_base_env(method, env),
        )
        return self._materialize_summary_return_for_call(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )
