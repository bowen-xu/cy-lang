"""接口调用、条件收窄与静态状态精化。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    BinOp,
    BindingFact,
    BoolLiteral,
    Call,
    ClassDef,
    ClassPatternMatch,
    Deref,
    EffectSet,
    Expr,
    FieldAccess,
    FieldDef,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    HasAttr,
    If,
    IndexAccess,
    InterfaceDef,
    IsInstance,
    Literal,
    LiteralPatternMatch,
    MatchPattern,
    MethodCall,
    Name,
    SliceExpr,
    SummaryStatus,
    TuplePatternMatch,
    TypeEnv,
    TypeFlowError,
    TypeIs,
    TypeKey,
    TypeKind,
    TypeLiteral,
    TypeOf,
    TypeSet,
    UNKNOWN_CONST,
    UnaryOp,
    While,
    _BOOL_PRIMITIVE,
    _BlockResult,
    _DYNAMIC_KWARGS_NAME,
    _FLOAT_PRIMITIVES,
    _INTEGER_LIKE_PRIMITIVES,
    _INTEGER_PRIMITIVES,
    _STR_PREDICATE_METHODS,
    _dynamic_dict_key_type_set,
    _dynamic_dict_marker_static_key,
    _is_dynamic_dict_key_marker,
    _is_dynamic_dict_remove_key_marker,
    _is_static_dict_key,
    _join_escape_site_contexts,
    _join_return_site_envs,
    _join_return_site_values,
    _operator_method_names,
    _reflected_operator_method_names,
    _unary_operator_method_name,
    field,
    literal_type,
    math,
    parse_type,
    replace,
    type_members_from_storage_type,
)


class _RefinementMixin:
    """接口调用、条件收窄与静态状态精化。"""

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
        for requirement in self._interface_slot_methods_for_type(receiver_type, method_name):
            params = requirement.params[1:] if self._method_expects_receiver(requirement) else requirement.params
            ordered = self._complete_call_args(params, args, kwargs, env)
            if ordered is None:
                continue
            ordered_exprs = (
                self._complete_call_exprs(params, positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            check = replace(requirement, params=params)
            for narrowed in self._function_call_narrowed_candidates(check, ordered, ordered_exprs, env):
                specialized = self._specialize_function(check, narrowed)
                self._record_generic_specialization(check, specialized, narrowed)
                return_annotation = specialized.return_annotation or "NoneType"
                return_type = self._resolve_annotation(return_annotation) or return_annotation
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

    def _interface_slot_methods_for_type(self, receiver_type: TypeKey, method_name: str) -> tuple[FunctionDef, ...]:
        interface_name, _ = self._interface_constraint(str(receiver_type))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return tuple(
                self._substitute_hard_interface_slot_method(method, str(receiver_type), interface)
                for method in self._interface_methods(self._qualified_interface_name(interface))
                if method.name == method_name
            )
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return tuple(
                self._substitute_soft_interface_slot_method(method, str(receiver_type), soft_interface)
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
            for name, default in self._interface_associated_types(self._qualified_interface_name(interface)).items()
            if default is not None
        }
        bindings.update(required_bindings)
        result = annotation
        interface_refs: set[str] = {base_name}
        for current in self._interface_mro(self._qualified_interface_name(interface)):
            interface_refs.add(current.name)
            interface_refs.add(self._qualified_interface_name(current))
        for name, value in sorted(bindings.items(), key=lambda item: len(item[0]), reverse=True):
            for interface_ref in sorted(interface_refs, key=len, reverse=True):
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
            if result == name:
                result = value
        if bindings:
            result = self._substitute_annotation(result, bindings) or result
        return result

    def _field_storage_type(self, receiver_value: AbstractValue, field_name: str) -> str:
        if receiver_value.type_set.is_top:
            return "unknown"
        slice_field = self._slice_field_storage_type(receiver_value.type_set, field_name)
        if slice_field is not None:
            return slice_field
        field_types: TypeSet = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            candidate_types = type_members_from_storage_type(typ.args[0]) if self._is_ref_like_type(typ) else (typ,)
            matched = False
            for candidate_type in candidate_types:
                if self._is_interface_type(candidate_type):
                    for class_def in self._dispatch_classes_for_type(candidate_type):
                        field = self._lookup_field(class_def, field_name)
                        if field is None:
                            continue
                        matched = True
                        annotation = self._substitute_annotation(
                            field.annotation,
                            self._class_type_arg_bindings(str(candidate_type), class_def),
                        ) or field.annotation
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
                    annotation = self._substitute_annotation(
                        annotation,
                        self._class_type_arg_bindings(str(candidate_type), class_def),
                    ) or annotation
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

    def _slice_field_storage_type(self, type_set: TypeSet, field_name: str) -> str | None:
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
        if field_name not in {"start", "stop", "step", "has_start", "has_stop", "has_step"}:
            return None
        const_value = UNKNOWN_CONST
        if isinstance(receiver_value.const_value, SliceExpr):
            parts = {
                "start": receiver_value.const_value.start,
                "stop": receiver_value.const_value.stop,
                "step": receiver_value.const_value.step,
            }
            if field_name.startswith("has_"):
                const_value = parts[field_name[len("has_"):]] is not None
            else:
                part = parts[field_name]
                if part is None:
                    default_value = 1 if field_name == "step" else 0
                    return replace(
                        AbstractValue.of_type("int64", const_value=default_value, origin=f"slice field {field_name}"),
                        storage_type=storage_type,
                    )
                if isinstance(part, Literal) and isinstance(part.value, int) and not isinstance(part.value, bool):
                    return replace(
                        AbstractValue.of_type("int64", const_value=part.value, origin=f"slice field {field_name}"),
                        storage_type=storage_type,
                    )
        value = AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(storage_type)),
            storage_type=storage_type,
            origin=f"slice field {field_name}",
        )
        return replace(value, const_value=const_value)

    def _lookup_field(self, class_def: ClassDef | None, field_name: str) -> FieldDef | None:
        if class_def is None:
            return None
        for current in self._class_mro(class_def):
            for field in current.fields:
                if field.name == field_name:
                    return field
        return None

    def _lookup_method(self, class_def: ClassDef, method_name: str) -> FunctionDef | None:
        methods = self._lookup_methods(class_def, method_name)
        return methods[0] if methods else None

    def _lookup_methods(self, class_def: ClassDef, method_name: str) -> tuple[FunctionDef, ...]:
        for current in self._class_mro(class_def):
            methods = tuple(method for method in current.methods if method.name == method_name)
            if methods:
                return methods
        return ()

    def _lookup_method_layers(self, class_def: ClassDef, method_name: str) -> tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]:
        layers: list[tuple[ClassDef, tuple[FunctionDef, ...]]] = []
        for current in self._class_mro(class_def):
            methods = tuple(method for method in current.methods if method.name == method_name)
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
            "index",
            "rindex",
            "count",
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

    def _method_call_surface_receiver(self, receiver: AbstractValue, env: TypeEnv, method_name: str) -> AbstractValue:
        receiver = self._read_vref_surface_value(receiver)
        if self._has_cref_receiver(receiver):
            return self._read_cref_value(receiver, env)
        if self._ref_like_surface_has_method(receiver, method_name):
            return self._read_ref_like_value(receiver, env)
        if self._is_readonly_builtin_method(method_name):
            return self._read_ref_like_value(receiver, env)
        return receiver

    def _ref_like_surface_has_method(self, receiver: AbstractValue, method_name: str) -> bool:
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

    def _has_cref_receiver(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return any(member.kind == TypeKind.CREF for member in receiver.type_set.members)

    def _reject_readonly_receiver_method_effects(
        self,
        method_name: str,
        readonly_receiver: bool,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> None:
        if self._readonly_receiver_method_mutates(readonly_receiver, class_def, method, call_args):
            raise TypeFlowError(f"cannot call mutating method '{method_name}' through cref receiver")

    def _readonly_receiver_method_mutates(
        self,
        readonly_receiver: bool,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> bool:
        if not readonly_receiver:
            return False
        summary = self._summaries.get(self._method_key(class_def, method, call_args))
        effects = summary.effects if summary is not None else (method.declared_effects or EffectSet.empty())
        return 0 in effects.mutates_params or 0 in effects.consumes_params or 0 in effects.deletes_params

    def _is_interface_type(self, typ: TypeKey) -> bool:
        interface_name, _ = self._interface_constraint(str(typ))
        return (
            self._lookup_interface_by_name(interface_name) is not None
            or self._lookup_soft_interface_class_by_name(interface_name) is not None
        )

    def _interface_type_has_method(self, typ: TypeKey, method_name: str) -> bool:
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(method.name == method_name for method in self._interface_methods(interface_name))
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(method.name == method_name for method in self._soft_interface_methods(soft_interface))
        return False

    def _type_has_attr(self, typ: TypeKey, attr_name: str) -> bool:
        class_def = self._lookup_class_by_name(str(typ))
        if class_def is not None:
            return self._lookup_field(class_def, attr_name) is not None or self._lookup_method(class_def, attr_name) is not None
        interface_name, _ = self._interface_constraint(str(typ))
        interface = self._lookup_interface_by_name(interface_name)
        if interface is not None:
            return any(method.name == attr_name for method in self._interface_methods(interface_name))
        soft_interface = self._lookup_soft_interface_class_by_name(interface_name)
        if soft_interface is not None:
            return any(method.name == attr_name for method in self._soft_interface_methods(soft_interface))
        if typ.kind == TypeKind.TYPE_OBJECT:
            return self._type_object_has_attr(typ, attr_name)
        if typ.kind == TypeKind.PRIMITIVE and attr_name == "__str__":
            return True
        if typ.kind == TypeKind.PRIMITIVE and self._primitive_operator_method_exists(typ, attr_name):
            return True
        if typ == parse_type("slice"):
            return attr_name in {"start", "stop", "step", "has_start", "has_stop", "has_step"}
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
        if typ.kind in {TypeKind.ITER, TypeKind.DICT_KEYS, TypeKind.DICT_VALUES, TypeKind.DICT_ITEMS}:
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
                *_STR_PREDICATE_METHODS,
                "index",
                "count",
                "byte_at",
                "byte_slice",
                "codepoint_at",
                "codepoint_len",
                "grapheme_len",
            }
        return False

    def _type_object_has_attr(self, typ: TypeKey, attr_name: str) -> bool:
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

    def _type_has_attr_state(self, typ: TypeKey, attr_name: str) -> bool | None:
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

    def _has_attr_surface_type_set(self, typ: TypeKey) -> TypeSet:
        if typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} and typ.args:
            return TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
        return TypeSet.of(typ)

    def _dispatch_classes_for_type(self, typ: TypeKey) -> tuple[ClassDef, ...]:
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
        self,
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
        value = self._solve_function_summary(method, key, call_args)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            call_args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _solve_static_method_summary(
        self,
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
        value = self._solve_function_summary(method, key, args)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _solve_prepared_method_summary(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> AbstractValue:
        specialized = self._specialize_function(method, call_args)
        self._record_generic_specialization(
            method,
            specialized,
            call_args,
            owner_name=self._method_specialization_owner(class_def, method),
        )
        key = self._method_key(class_def, specialized, call_args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(summary, key, call_args)
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(summary, key, call_args)
        value = self._solve_function_summary(specialized, key, call_args)
        return self._materialize_summary_return_for_call(summary, key, call_args, fallback_value=value)

    def _method_expects_receiver(self, method: FunctionDef) -> bool:
        return bool(method.params and method.params[0].name == "self")

    def _method_key(self, class_def: ClassDef, method: FunctionDef, args: list[AbstractValue]) -> FunctionKey:
        return FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=self._arg_storage_signature(args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )

    def _method_specialization_owner(self, class_def: ClassDef, method: FunctionDef) -> str:
        return f"{self._qualified_class_name(class_def)}.{method.name}"

    def _prepare_method_call(
        self,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        *,
        class_def: ClassDef | None = None,
    ) -> tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None:
        call_args = [receiver, *args]
        call_exprs: tuple[Expr | None, ...] | None = None
        if arg_exprs is not None:
            call_exprs = (None, *arg_exprs)
        narrowed = self._narrow_or_bind_args_for_params(method, call_args, call_exprs, env)
        if narrowed is None:
            return None
        specialized = self._specialize_function(method, narrowed)
        self._record_generic_specialization(
            method,
            specialized,
            narrowed,
            owner_name=self._method_specialization_owner(class_def, method) if class_def is not None else None,
        )
        return specialized, narrowed[0], narrowed[1:]

    def _prepare_method_call_candidates(
        self,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        *,
        class_def: ClassDef | None = None,
    ) -> tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]:
        call_args = [receiver, *args]
        branch_arg_lists = self._generic_invariant_variant_branch_args(method, call_args)
        if not branch_arg_lists:
            prepared = self._prepare_method_call(method, receiver, args, arg_exprs, env, class_def=class_def)
            return (prepared,) if prepared is not None else ()
        prepared_candidates: list[tuple[FunctionDef, AbstractValue, list[AbstractValue]]] = []
        for branch_args in branch_arg_lists:
            if not branch_args:
                continue
            prepared = self._prepare_method_call(
                method,
                branch_args[0],
                branch_args[1:],
                arg_exprs,
                env,
                class_def=class_def,
            )
            if prepared is not None:
                prepared_candidates.append(prepared)
        return tuple(prepared_candidates)

    def _transfer_if(self, stmt: If, env: TypeEnv) -> _BlockResult:
        cond_value, condition_env = self._infer_expr_for_statement(stmt.condition, env)
        self._check_bool_like(cond_value, "if condition")
        true_env, false_env = self._refine_condition_after_statement(stmt.condition, cond_value, condition_env)
        if cond_value.const_value is True:
            return self._analyze_block(stmt.then_body, true_env)
        if cond_value.const_value is False:
            return self._analyze_block(stmt.else_body, false_env)
        then_result = self._analyze_block(stmt.then_body, true_env)
        else_result = self._analyze_block(stmt.else_body, false_env)
        return then_result.join(else_result, max_members=self.max_variant_members)

    def _transfer_while(self, stmt: While, env: TypeEnv) -> _BlockResult:
        header = env
        returns = AbstractValue.bottom()
        exit_env = TypeEnv.unreachable()
        effect_env = TypeEnv.unreachable()
        return_sites: dict[int, AbstractValue] = {}
        return_site_envs: dict[int, TypeEnv] = {}
        escape_sites: dict[int, tuple[str, AbstractValue, TypeEnv]] = {}
        for _ in range(self.max_loop_iterations):
            cond_value, condition_env = self._infer_expr_for_statement(stmt.condition, header)
            self._check_bool_like(cond_value, "while condition")
            true_env, false_env = self._refine_condition_after_statement(stmt.condition, cond_value, condition_env)
            if cond_value.const_value is True:
                false_env = TypeEnv.unreachable()
            exit_env = exit_env.join(false_env, max_members=self.max_variant_members)
            if not true_env.reachable:
                return _BlockResult(
                    env=exit_env,
                    returns=returns,
                    effect_env=effect_env,
                    return_sites=return_sites,
                    return_site_envs=return_site_envs,
                    escape_sites=escape_sites,
                )
            body_result = self._analyze_block(stmt.body, true_env)
            returns = returns.join(body_result.returns, max_members=self.max_variant_members)
            effect_env = effect_env.join(body_result.effect_env, max_members=self.max_variant_members)
            return_sites = _join_return_site_values(
                return_sites,
                body_result.return_sites,
                max_members=self.max_variant_members,
            )
            return_site_envs = _join_return_site_envs(
                return_site_envs,
                body_result.return_site_envs,
                max_members=self.max_variant_members,
            )
            escape_sites = _join_escape_site_contexts(
                escape_sites,
                body_result.escape_sites,
                max_members=self.max_variant_members,
            )
            next_header = header.join(body_result.env, max_members=self.max_variant_members)
            if next_header == header:
                return _BlockResult(
                    env=exit_env,
                    returns=returns,
                    effect_env=effect_env,
                    return_sites=return_sites,
                    return_site_envs=return_site_envs,
                    escape_sites=escape_sites,
                )
            header = next_header
        widened = self._widen_env(header)
        cond_value, condition_env = self._infer_expr_for_statement(stmt.condition, widened)
        self._check_bool_like(cond_value, "while condition")
        _, false_env = self._refine_condition_after_statement(stmt.condition, cond_value, condition_env)
        self.diagnostics.append("loop typeflow reached widening limit")
        return _BlockResult(
            env=exit_env.join(false_env, max_members=self.max_variant_members),
            returns=returns,
            effect_env=effect_env,
            return_sites=return_sites,
            return_site_envs=return_site_envs,
            escape_sites=escape_sites,
        )

    def _refine_condition(self, expr: Expr, env: TypeEnv) -> tuple[TypeEnv, TypeEnv]:
        if not env.reachable:
            return env, env
        if isinstance(expr, BoolLiteral):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, Literal) and isinstance(expr.value, bool):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, BinOp) and expr.op == "and":
            left_true, left_false = self._refine_condition(expr.left, env)
            right_true, right_false = self._refine_condition(expr.right, left_true)
            return right_true, left_false.join(right_false, max_members=self.max_variant_members)
        if isinstance(expr, BinOp) and expr.op == "or":
            left_true, left_false = self._refine_condition(expr.left, env)
            right_true, right_false = self._refine_condition(expr.right, left_false)
            return left_true.join(right_true, max_members=self.max_variant_members), right_false
        if isinstance(expr, UnaryOp) and expr.op == "not":
            operand_true, operand_false = self._refine_condition(expr.operand, env)
            return operand_false, operand_true
        value = self.infer_expr(expr, env)
        if value.const_value is True:
            return env, TypeEnv.unreachable()
        if value.const_value is False:
            return TypeEnv.unreachable(), env
        if isinstance(expr, BinOp) and expr.op in {"is", "is not"}:
            refined_typeof = self._refine_typeof_identity_condition(expr, env)
            if refined_typeof is not None:
                return refined_typeof
            refined_type_object = self._refine_type_object_identity_condition(expr, env)
            if refined_type_object is not None:
                return refined_type_object
            refined = self._refine_identity_none_condition(expr, env)
            if refined is not None:
                return refined
        refined_bool = self._refine_bool_subject_condition(expr, env)
        if refined_bool is not None:
            return refined_bool
        if isinstance(expr, BinOp) and expr.op in {"==", "!="}:
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            refined = self._refine_equality_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, BinOp) and expr.op in {"in", "not in"}:
            refined = self._refine_membership_condition(expr, env)
            if refined is not None:
                return refined
            refined_typeof = self._refine_typeof_membership_condition(expr, env)
            if refined_typeof is not None:
                return refined_typeof
        if isinstance(expr, MethodCall) and expr.method_name == "contains":
            refined = self._refine_contains_method_condition(expr, env)
            if refined is not None:
                return refined
            refined_typeof = self._refine_typeof_contains_method_condition(expr, env)
            if refined_typeof is not None:
                return refined_typeof
        if isinstance(expr, LiteralPatternMatch):
            value = self._infer_literal_pattern_match(expr, env)
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            refined = self._refine_literal_pattern_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, TuplePatternMatch):
            value = self._infer_tuple_pattern_match(expr, env)
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            refined = self._refine_tuple_pattern_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, ClassPatternMatch):
            value = self._infer_class_pattern_match(expr, env)
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            refined = self._refine_class_pattern_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, Call) and expr.name == "isinstance":
            refined = self._refine_isinstance_call_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, Call) and expr.name == "hasattr":
            refined = self._refine_hasattr_call_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, Call) and expr.name == "callable":
            refined = self._refine_callable_call_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, Call) and expr.name == "bool":
            refined = self._refine_bool_call_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, Call) and expr.name == "issubclass":
            refined = self._refine_issubclass_call_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, IsInstance):
            refined = self._refine_isinstance_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, TypeIs):
            refined = self._refine_type_is_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, HasAttr):
            refined = self._refine_hasattr_condition(expr.expr, expr.attr_name, env)
            if refined is not None:
                return refined
        return env, env

    def _refine_isinstance_call_condition(self, expr: Call, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, type_expr = expr.args
        type_arg = self.infer_expr(type_expr, env)
        target = self._isinstance_target_type_set(type_arg)
        if target is None:
            return env, env
        if isinstance(subject, Deref):
            return self._refine_deref_isinstance_condition(subject, target, env)
        if isinstance(subject, FieldAccess):
            return self._refine_field_access_isinstance_condition(subject, target, env)
        if isinstance(subject, IndexAccess):
            return self._refine_index_access_isinstance_condition(subject, target, env)
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = self._isinstance_refined_type_sets(binding.value, target, env)
        true_env = self._refine_binding(env, binding, true_set, f"isinstance true {target.to_storage_type()}")
        false_env = self._refine_binding(env, binding, false_set, f"isinstance false {target.to_storage_type()}")
        return true_env, false_env

    def _refine_index_access_isinstance_condition(
        self,
        expr: IndexAccess,
        target: TypeSet,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        true_set, false_set = self._isinstance_refined_type_sets(current, target, env)
        true_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, true_set, env, "isinstance index true")
        false_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, false_set, env, "isinstance index false")
        return true_env, false_env

    def _refine_field_access_isinstance_condition(
        self,
        expr: FieldAccess,
        target: TypeSet,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        true_set, false_set = self._isinstance_refined_type_sets(current, target, env)
        true_env = self._refine_field_access_env(expr, receiver, current, true_set, env, "isinstance field true")
        false_env = self._refine_field_access_env(expr, receiver, current, false_set, env, "isinstance field false")
        return true_env, false_env

    def _refine_deref_isinstance_condition(
        self,
        expr: Deref,
        target: TypeSet,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        ref_value = self.infer_expr(expr.ref, env)
        current = self._deref_value(ref_value, env)
        true_set, false_set = self._isinstance_refined_type_sets(current, target, env)
        true_env = self._refine_deref_access_env(expr, ref_value, current, true_set, env, "isinstance deref true")
        false_env = self._refine_deref_access_env(expr, ref_value, current, false_set, env, "isinstance deref false")
        return true_env, false_env

    def _refine_isinstance_condition(self, expr: IsInstance, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
        target = self._expand_target_type_set(target)
        if isinstance(expr.expr, Deref):
            return self._refine_deref_isinstance_condition(expr.expr, target, env)
        if isinstance(expr.expr, FieldAccess):
            return self._refine_field_access_isinstance_condition(expr.expr, target, env)
        if isinstance(expr.expr, IndexAccess):
            return self._refine_index_access_isinstance_condition(expr.expr, target, env)
        if not isinstance(expr.expr, Name):
            return None
        binding = env.lookup(expr.expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.expr.name}' is not definitely initialized")
        true_set, false_set = self._isinstance_refined_type_sets(binding.value, target, env)
        true_env = self._refine_binding(env, binding, true_set, f"isinstance true {expr.type_name}")
        false_env = self._refine_binding(env, binding, false_set, f"isinstance false {expr.type_name}")
        return true_env, false_env

    def _refine_type_is_condition(self, expr: TypeIs, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        target = TypeSet.from_iterable(self._annotation_members(expr.type_name))
        if isinstance(expr.expr, Deref):
            ref_value = self.infer_expr(expr.expr.ref, env)
            current = self._deref_value(ref_value, env)
            true_set, false_set = self._type_is_refined_type_sets(current, target, env)
            true_env = self._refine_deref_access_env(expr.expr, ref_value, current, true_set, env, f"type is deref true {expr.type_name}")
            false_env = self._refine_deref_access_env(expr.expr, ref_value, current, false_set, env, f"type is deref false {expr.type_name}")
            return true_env, false_env
        if isinstance(expr.expr, FieldAccess):
            return self._refine_type_is_field_access_condition(expr.expr, target, env, expr.type_name)
        if isinstance(expr.expr, IndexAccess):
            return self._refine_type_is_index_access_condition(expr.expr, target, env, expr.type_name)
        if not isinstance(expr.expr, Name):
            return None
        binding = env.lookup(expr.expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.expr.name}' is not definitely initialized")
        true_set, false_set = self._type_is_refined_type_sets(binding.value, target, env)
        true_env = self._refine_binding(env, binding, true_set, f"type is true {expr.type_name}")
        false_env = self._refine_binding(env, binding, false_set, f"type is false {expr.type_name}")
        return true_env, false_env

    def _refine_type_is_index_access_condition(
        self,
        expr: IndexAccess,
        target: TypeSet,
        env: TypeEnv,
        type_name: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        true_set, false_set = self._type_is_refined_type_sets(current, target, env)
        true_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, true_set, env, f"type is index true {type_name}")
        false_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            f"type is index false {type_name}",
        )
        return true_env, false_env

    def _refine_type_is_field_access_condition(
        self,
        expr: FieldAccess,
        target: TypeSet,
        env: TypeEnv,
        type_name: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        true_set, false_set = self._type_is_refined_type_sets(current, target, env)
        true_env = self._refine_field_access_env(expr, receiver, current, true_set, env, f"type is field true {type_name}")
        false_env = self._refine_field_access_env(expr, receiver, current, false_set, env, f"type is field false {type_name}")
        return true_env, false_env

    def _index_refinement_receiver(self, receiver_expr: Expr, env: TypeEnv) -> tuple[Expr | None, AbstractValue | None]:
        if isinstance(receiver_expr, Name):
            binding = env.lookup(receiver_expr.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{receiver_expr.name}' is not definitely initialized")
            receiver = binding.value
            if self._has_derefable_ref_type(receiver):
                receiver = self._read_ref_like_value(receiver, env)
            return receiver_expr, receiver
        if isinstance(receiver_expr, Deref) and isinstance(receiver_expr.ref, Name):
            binding = env.lookup(receiver_expr.ref.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{receiver_expr.ref.name}' is not definitely initialized")
            return receiver_expr.ref, self._deref_value(binding.value, env)
        if isinstance(receiver_expr, IndexAccess):
            return receiver_expr, self.infer_expr(receiver_expr, env)
        if isinstance(receiver_expr, FieldAccess):
            return receiver_expr, self.infer_expr(receiver_expr, env)
        return None, None

    def _refine_static_index_access_env(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index: AbstractValue,
        current: AbstractValue,
        refined_set: TypeSet,
        env: TypeEnv,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        if refined_set.is_bottom:
            return TypeEnv.unreachable()
        refined_value = current.with_type_set(refined_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            refined_value = replace(refined_value, const_value=const_value)
        if self._static_list_index_value(receiver, index) is None:
            return env
        return self._update_static_index_fact(receiver_expr, receiver, index, refined_value, env)

    def _refine_deref_access_env(
        self,
        expr: Deref,
        ref_value: AbstractValue,
        current: AbstractValue,
        refined_set: TypeSet,
        env: TypeEnv,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        if refined_set.is_bottom:
            return TypeEnv.unreachable()
        refined_value = current.with_type_set(refined_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            refined_value = replace(refined_value, const_value=const_value)
        if len(ref_value.ref_targets) == 1:
            target = next(iter(ref_value.ref_targets))
            binding = env.lookup(target)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"reference target '{target}' is not definitely initialized")
            return env.assign(
                target,
                refined_value,
                declared_type=binding.declared_type,
                storage_type=binding.storage_type,
                initialized=True,
            )
        if len(ref_value.lvalue_targets) == 1:
            target = next(iter(ref_value.lvalue_targets))
            return self._assign_ref_lvalue_target(target, refined_value, env)
        if isinstance(expr.ref, Name):
            binding = env.lookup(expr.ref.name)
            if binding is not None and binding.initialized and len(binding.value.ref_targets) == 1:
                target = next(iter(binding.value.ref_targets))
                target_binding = env.lookup(target)
                if target_binding is None or not target_binding.initialized:
                    raise TypeFlowError(f"reference target '{target}' is not definitely initialized")
                return env.assign(
                    target,
                    refined_value,
                    declared_type=target_binding.declared_type,
                    storage_type=target_binding.storage_type,
                    initialized=True,
                )
        return env

    def _refine_field_access_env(
        self,
        expr: FieldAccess,
        receiver: AbstractValue,
        current: AbstractValue,
        refined_set: TypeSet,
        env: TypeEnv,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        if refined_set.is_bottom:
            return TypeEnv.unreachable()
        refined_value = current.with_type_set(refined_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            refined_value = replace(refined_value, const_value=const_value)
        if isinstance(expr.receiver, Name):
            return env.with_field(expr.receiver.name, expr.field_name, refined_value)
        return env.with_value_field(receiver, expr.field_name, refined_value)

    def _refine_hasattr_condition(self, subject: Expr, attr_name: str, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if isinstance(subject, Deref):
            return self._refine_hasattr_deref_condition(subject, attr_name, env)
        if isinstance(subject, FieldAccess):
            return self._refine_hasattr_field_access_condition(subject, attr_name, env)
        if isinstance(subject, IndexAccess):
            return self._refine_hasattr_index_access_condition(subject, attr_name, env)
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = self._hasattr_refined_type_sets(binding.value, attr_name)
        true_env = self._refine_binding(env, binding, true_set, f"hasattr true {attr_name}")
        false_env = self._refine_binding(env, binding, false_set, f"hasattr false {attr_name}")
        return true_env, false_env

    def _refine_hasattr_deref_condition(
        self,
        expr: Deref,
        attr_name: str,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        ref_value = self.infer_expr(expr.ref, env)
        current = self._deref_value(ref_value, env)
        true_set, false_set = self._hasattr_refined_type_sets(current, attr_name)
        true_env = self._refine_deref_access_env(expr, ref_value, current, true_set, env, f"hasattr deref true {attr_name}")
        false_env = self._refine_deref_access_env(expr, ref_value, current, false_set, env, f"hasattr deref false {attr_name}")
        return true_env, false_env

    def _refine_hasattr_index_access_condition(
        self,
        expr: IndexAccess,
        attr_name: str,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        true_set, false_set = self._hasattr_refined_type_sets(current, attr_name)
        true_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, true_set, env, f"hasattr index true {attr_name}")
        false_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            f"hasattr index false {attr_name}",
        )
        return true_env, false_env

    def _refine_hasattr_field_access_condition(
        self,
        expr: FieldAccess,
        attr_name: str,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        true_set, false_set = self._hasattr_refined_type_sets(current, attr_name)
        true_env = self._refine_field_access_env(expr, receiver, current, true_set, env, f"hasattr field true {attr_name}")
        false_env = self._refine_field_access_env(expr, receiver, current, false_set, env, f"hasattr field false {attr_name}")
        return true_env, false_env

    def _refine_hasattr_call_condition(self, expr: Call, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, attr_expr = expr.args
        attr_value = self.infer_expr(attr_expr, env)
        attr_name = attr_value.const_value
        if not isinstance(attr_name, str):
            raise TypeFlowError("hasattr(...) expects a statically known string attribute name")
        return self._refine_hasattr_condition(subject, attr_name, env)

    def _refine_callable_call_condition(self, expr: Call, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        subject = expr.args[0]
        if isinstance(subject, Deref):
            ref_value = self.infer_expr(subject.ref, env)
            current = self._deref_value(ref_value, env)
            true_set, false_set = self._callable_refined_type_sets(current)
            true_env = self._refine_deref_access_env(subject, ref_value, current, true_set, env, "callable deref true")
            false_env = self._refine_deref_access_env(subject, ref_value, current, false_set, env, "callable deref false")
            return true_env, false_env
        if isinstance(subject, FieldAccess):
            receiver = self.infer_expr(subject.receiver, env)
            current = self._field_access_with_value(subject, receiver, env)
            true_set, false_set = self._callable_refined_type_sets(current)
            true_env = self._refine_field_access_env(subject, receiver, current, true_set, env, "callable field true")
            false_env = self._refine_field_access_env(subject, receiver, current, false_set, env, "callable field false")
            return true_env, false_env
        if isinstance(subject, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(subject.receiver, env)
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(subject.index, env)
            current = self._index_access_with_values(subject, receiver, index)
            true_set, false_set = self._callable_refined_type_sets(current)
            true_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, true_set, env, "callable index true")
            false_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, false_set, env, "callable index false")
            return true_env, false_env
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = self._callable_refined_type_sets(binding.value)
        true_env = self._refine_binding(env, binding, true_set, "callable true")
        false_env = self._refine_binding(env, binding, false_set, "callable false")
        return true_env, false_env

    def _refine_bool_subject_condition(self, expr: Expr, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        bool_set = TypeSet.of("bool")
        if isinstance(expr, Deref):
            ref_value = self.infer_expr(expr.ref, env)
            current = self._deref_value(ref_value, env)
            if current.type_set != bool_set:
                return None
            true_env = self._refine_deref_access_env(expr, ref_value, current, bool_set, env, "bool deref true", const_value=True)
            false_env = self._refine_deref_access_env(expr, ref_value, current, bool_set, env, "bool deref false", const_value=False)
            return true_env, false_env
        if isinstance(expr, FieldAccess):
            receiver = self.infer_expr(expr.receiver, env)
            current = self._field_access_with_value(expr, receiver, env)
            if current.type_set != bool_set:
                return None
            true_env = self._refine_field_access_env(expr, receiver, current, bool_set, env, "bool field true", const_value=True)
            false_env = self._refine_field_access_env(expr, receiver, current, bool_set, env, "bool field false", const_value=False)
            return true_env, false_env
        if isinstance(expr, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(expr.index, env)
            current = self._index_access_with_values(expr, receiver, index)
            if current.type_set != bool_set:
                return None
            true_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                bool_set,
                env,
                "bool index true",
                const_value=True,
            )
            false_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                bool_set,
                env,
                "bool index false",
                const_value=False,
            )
            return true_env, false_env
        if not isinstance(expr, Name):
            return None
        binding = env.lookup(expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.name}' is not definitely initialized")
        if binding.value.type_set != bool_set:
            return None
        true_env = self._refine_binding(env, binding, bool_set, "bool true", const_value=True)
        false_env = self._refine_binding(env, binding, bool_set, "bool false", const_value=False)
        return true_env, false_env

    def _refine_bool_call_condition(self, expr: Call, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        return self._refine_bool_subject_condition(expr.args[0], env)

    def _refine_membership_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        expected = self._membership_expected_item_type_set(self.infer_expr(expr.right, env))
        if expected is None:
            return None
        membership_true_env = self._refine_membership_item_expr(expr.left, expected, env, "membership")
        if membership_true_env is None:
            return None
        return (membership_true_env, env) if expr.op == "in" else (env, membership_true_env)

    def _refine_contains_method_condition(self, expr: MethodCall, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        receiver = self.infer_expr(expr.receiver, env)
        expected = self._membership_expected_item_type_set(receiver)
        if expected is None:
            return None
        true_env = self._refine_membership_item_expr(expr.args[0], expected, env, "contains")
        if true_env is None:
            return None
        return true_env, env

    def _refine_membership_item_expr(
        self,
        item: Expr,
        expected: TypeSet,
        env: TypeEnv,
        origin: str,
    ) -> TypeEnv | None:
        if isinstance(item, Deref):
            ref_value = self.infer_expr(item.ref, env)
            current = self._deref_value(ref_value, env)
            true_set = self._membership_refined_item_type_set(current, expected)
            return self._refine_deref_access_env(item, ref_value, current, true_set, env, f"{origin} deref true")
        elif isinstance(item, FieldAccess):
            receiver = self.infer_expr(item.receiver, env)
            current = self._field_access_with_value(item, receiver, env)
            true_set = self._membership_refined_item_type_set(current, expected)
            return self._refine_field_access_env(item, receiver, current, true_set, env, f"{origin} field true")
        elif isinstance(item, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(item.receiver, env)
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(item.index, env)
            current = self._index_access_with_values(item, receiver, index)
            true_set = self._membership_refined_item_type_set(current, expected)
            return self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                true_set,
                env,
                f"{origin} index true",
            )
        elif isinstance(item, Name):
            binding = env.lookup(item.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{item.name}' is not definitely initialized")
            true_set = self._membership_refined_item_type_set(binding.value, expected)
            return self._refine_binding(env, binding, true_set, f"{origin} true {item.name}")
        return None

    def _refine_typeof_membership_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        subject = self._type_reflection_subject_expr(expr.left)
        if subject is None:
            return None
        target = self._membership_type_object_target_type_set(self.infer_expr(expr.right, env))
        if target is None:
            return None
        return self._refine_typeof_subject_condition(
            subject,
            target,
            env,
            "==" if expr.op == "in" else "!=",
            exact_target_set=True,
        )

    def _refine_typeof_contains_method_condition(self, expr: MethodCall, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 1:
            return None
        subject = self._type_reflection_subject_expr(expr.args[0])
        if subject is None:
            return None
        target = self._membership_type_object_target_type_set(self.infer_expr(expr.receiver, env))
        if target is None:
            return None
        return self._refine_typeof_subject_condition(subject, target, env, "==", exact_target_set=True)

    def _membership_type_object_target_type_set(self, container: AbstractValue) -> TypeSet | None:
        expected = self._membership_expected_item_type_set(container)
        if expected is None:
            return None
        return self._type_object_target_type_set_if_known(AbstractValue.from_type_set(expected))

    def _membership_expected_item_type_set(self, container: AbstractValue) -> TypeSet | None:
        if container.type_set.is_top or container.type_set.is_bottom:
            return None
        result = TypeSet.bottom()
        matched = False
        for container_type in sorted(container.type_set.members):
            expected = self._membership_item_type_set(container, container_type)
            if expected is None:
                continue
            matched = True
            result = result.join(expected, max_members=self.max_variant_members)
        return result if matched and not result.is_top else None

    def _membership_refined_item_type_set(self, item: AbstractValue, expected: TypeSet) -> TypeSet:
        if item.type_set.is_top:
            return item.type_set
        if item.type_set.is_bottom or expected.is_bottom:
            return TypeSet.bottom()
        true_set = TypeSet.bottom()
        for member in self._runtime_storage_candidate_members(item.type_set):
            if self._type_sets_may_overlap(TypeSet.of(member), expected):
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return true_set

    def _refine_issubclass_call_condition(self, expr: Call, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, expected_expr = expr.args
        expected_value = self.infer_expr(expected_expr, env)
        expected = self._type_object_target_type_set(expected_value, "issubclass", allow_container=True)
        if expected is None:
            return env, env
        if isinstance(subject, Deref):
            ref_value = self.infer_expr(subject.ref, env)
            current = self._deref_value(ref_value, env)
            true_set, false_set = self._issubclass_refined_type_object_sets(current, expected)
            true_env = self._refine_deref_access_env(subject, ref_value, current, true_set, env, "issubclass deref true")
            false_env = self._refine_deref_access_env(subject, ref_value, current, false_set, env, "issubclass deref false")
            return true_env, false_env
        if isinstance(subject, FieldAccess):
            receiver = self.infer_expr(subject.receiver, env)
            current = self._field_access_with_value(subject, receiver, env)
            true_set, false_set = self._issubclass_refined_type_object_sets(current, expected)
            true_env = self._refine_field_access_env(subject, receiver, current, true_set, env, "issubclass field true")
            false_env = self._refine_field_access_env(subject, receiver, current, false_set, env, "issubclass field false")
            return true_env, false_env
        if isinstance(subject, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(subject.receiver, env)
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(subject.index, env)
            current = self._index_access_with_values(subject, receiver, index)
            true_set, false_set = self._issubclass_refined_type_object_sets(current, expected)
            true_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, true_set, env, "issubclass index true")
            false_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, false_set, env, "issubclass index false")
            return true_env, false_env
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = self._issubclass_refined_type_object_sets(binding.value, expected)
        true_env = self._refine_binding(env, binding, true_set, "issubclass true")
        false_env = self._refine_binding(env, binding, false_set, "issubclass false")
        return true_env, false_env

    def _refine_type_object_identity_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        subject: Expr | None = None
        target = self._static_type_object_identity_target(expr.right, env)
        if target is not None and isinstance(expr.left, (Name, IndexAccess, FieldAccess, Deref)):
            subject = expr.left
        else:
            target = self._static_type_object_identity_target(expr.left, env)
            if target is not None and isinstance(expr.right, (Name, IndexAccess, FieldAccess, Deref)):
                subject = expr.right
        if subject is None or target is None:
            return None
        if isinstance(subject, FieldAccess):
            receiver = self.infer_expr(subject.receiver, env)
            current = self._field_access_with_value(subject, receiver, env)
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(current, target)
            equal_env = self._refine_field_access_env(subject, receiver, current, equal_set, env, "type object identity field true")
            not_equal_env = self._refine_field_access_env(
                subject,
                receiver,
                current,
                not_equal_set,
                env,
                "type object identity field false",
            )
        elif isinstance(subject, IndexAccess):
            receiver_expr, receiver = self._index_refinement_receiver(subject.receiver, env)
            if receiver_expr is None or receiver is None:
                return None
            index = self.infer_expr(subject.index, env)
            current = self._index_access_with_values(subject, receiver, index)
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(current, target)
            equal_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                equal_set,
                env,
                "type object identity index true",
            )
            not_equal_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                not_equal_set,
                env,
                "type object identity index false",
            )
        elif isinstance(subject, Deref):
            ref_value = self.infer_expr(subject.ref, env)
            current = self._deref_value(ref_value, env)
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(current, target)
            equal_env = self._refine_deref_access_env(subject, ref_value, current, equal_set, env, "type object identity deref true")
            not_equal_env = self._refine_deref_access_env(
                subject,
                ref_value,
                current,
                not_equal_set,
                env,
                "type object identity deref false",
            )
        else:
            binding = env.lookup(subject.name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
            equal_set, not_equal_set = self._type_object_identity_refined_type_sets(binding.value, target)
            equal_env = self._refine_binding(env, binding, equal_set, f"type object identity true {subject.name}")
            not_equal_env = self._refine_binding(env, binding, not_equal_set, f"type object identity false {subject.name}")
        return (equal_env, not_equal_env) if expr.op == "is" else (not_equal_env, equal_env)

    def _static_type_object_identity_target(self, expr: Expr, env: TypeEnv) -> TypeSet | None:
        value = self.infer_expr(expr, env)
        target = self._type_object_target_type_set_if_known(value)
        if target is None or not target.is_singleton:
            return None
        if isinstance(expr, TypeLiteral) or value.const_value is not UNKNOWN_CONST:
            return target
        return None

    def _type_object_identity_refined_type_sets(self, value: AbstractValue, target: TypeSet) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        if target.is_bottom:
            return TypeSet.bottom(), value.type_set
        if target.is_top:
            return value.type_set, value.type_set

        equal_set = TypeSet.bottom()
        not_equal_set = TypeSet.bottom()
        for storage_member in value.type_set.members:
            members = type_members_from_storage_type(storage_member)
            if not members:
                members = (storage_member,)
            for member in members:
                if member.kind == TypeKind.TYPE_OBJECT and member.args and any(
                    self._type_object_target_identity_matches(member.args[0], target_member)
                    for target_member in target.members
                ):
                    equal_set = equal_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                else:
                    not_equal_set = not_equal_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return equal_set, not_equal_set

    def _type_object_target_identity_matches(self, actual: TypeKey, expected: TypeKey) -> bool:
        return self._types_have_equivalent_class_identity(actual, expected) or self._type_identity_key(actual) == self._type_identity_key(expected)

    def _refine_condition_for_statement(self, expr: Expr, env: TypeEnv) -> tuple[TypeEnv, TypeEnv]:
        if not env.reachable:
            return env, env
        if isinstance(expr, BoolLiteral):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, Literal) and isinstance(expr.value, bool):
            return (env, TypeEnv.unreachable()) if expr.value else (TypeEnv.unreachable(), env)
        if isinstance(expr, BinOp) and expr.op == "and":
            left_true, left_false = self._refine_condition_for_statement(expr.left, env)
            right_true, right_false = self._refine_condition_for_statement(expr.right, left_true)
            return right_true, left_false.join(right_false, max_members=self.max_variant_members)
        if isinstance(expr, BinOp) and expr.op == "or":
            left_true, left_false = self._refine_condition_for_statement(expr.left, env)
            right_true, right_false = self._refine_condition_for_statement(expr.right, left_false)
            return left_true.join(right_true, max_members=self.max_variant_members), right_false
        if isinstance(expr, UnaryOp) and expr.op == "not":
            operand_true, operand_false = self._refine_condition_for_statement(expr.operand, env)
            return operand_false, operand_true
        value, effect_env = self._infer_expr_for_statement(expr, env)
        self._check_bool_like(value, "condition")
        return self._refine_condition_after_statement(expr, value, effect_env)

    def _refine_condition_after_statement(
        self,
        expr: Expr,
        value: AbstractValue,
        effect_env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv]:
        effect_env = self._apply_condition_truthiness_effects(expr, value, effect_env)
        if value.const_value is True:
            return effect_env, TypeEnv.unreachable()
        if value.const_value is False:
            return TypeEnv.unreachable(), effect_env
        return self._refine_condition(expr, effect_env)

    def _apply_condition_truthiness_effects(
        self,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        return self._apply_bool_like_value_effects(
            expr,
            value,
            env,
            call_site=f"condition:{id(expr)}",
        )

    def _apply_bool_like_value_effects(
        self,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        return self._apply_dunder_backed_builtin_call_effects(
            "bool",
            (expr,),
            [value],
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )

    def _arg_expr_for_value_slot(
        self,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        value: AbstractValue | None,
    ) -> Expr:
        if value is None:
            return Literal(0)
        for index, arg in enumerate(args):
            if arg is value and index < len(arg_exprs):
                return arg_exprs[index]
        return Literal(0)

    def _apply_bool_like_stop_prefix_and_normal_effects(
        self,
        expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> tuple[TypeEnv, TypeEnv]:
        branch = TypeEnv.unreachable()
        if self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", value, env):
            branch = self._apply_bool_like_value_effects(
                expr,
                value,
                env,
                call_site=call_site,
                stop_iteration_only=True,
            )
        normal = self._apply_bool_like_value_effects(
            expr,
            value,
            env,
            call_site=call_site,
        )
        return branch, normal

    def _apply_iterable_consumption_stop_prefix_and_normal_effects(
        self,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv]:
        branch = TypeEnv.unreachable()
        if self._iterable_consumption_may_raise_stop_iteration(iterable, env):
            branch = self._apply_iterable_consumption_effects(
                iterable_expr,
                iterable,
                env,
                stop_iteration_only=True,
            )
        normal = self._apply_iterable_consumption_effects(
            iterable_expr,
            iterable,
            env,
        )
        return branch, normal

    def _isinstance_refined_type_sets(
        self,
        value: AbstractValue,
        target: TypeSet,
        env: TypeEnv | None,
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        for storage_member in value.type_set.members:
            members = type_members_from_storage_type(storage_member)
            if not members:
                members = (storage_member,)
            for member in members:
                true_set, false_set = self._classify_isinstance_candidate(
                    value,
                    member,
                    target,
                    env,
                    true_set,
                    false_set,
                )
        return true_set, false_set

    def _classify_isinstance_candidate(
        self,
        value: AbstractValue,
        member: TypeKey,
        target: TypeSet,
        env: TypeEnv | None,
        true_set: TypeSet,
        false_set: TypeSet,
    ) -> tuple[TypeSet, TypeSet]:
            assignable_to_target = (
                False if target.is_top else self._type_assignable_to_any(member, tuple(target.members))
            )
            if assignable_to_target:
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                return true_set, false_set
            reflected = self._isinstance_reflection_type_set(value, member, env)
            if reflected.meet(target).is_bottom:
                false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
            else:
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
            return true_set, false_set

    def _isinstance_reflection_type_set(
        self,
        value: AbstractValue,
        member: TypeKey,
        env: TypeEnv | None,
    ) -> TypeSet:
        if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
            return self._expand_target_type_set(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])))
        if member.kind == TypeKind.VREF and member.args:
            target_set = self._vref_runtime_target_type_set(value, env)
            if target_set is not None:
                return self._expand_target_type_set(target_set)
            return self._expand_target_type_set(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])))
        return self._expand_target_type_set(TypeSet.of(member))

    def _refine_equality_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.op not in {"==", "!="}:
            return None
        refined_typeof = self._refine_typeof_equality_condition(expr, env)
        if refined_typeof is not None:
            return refined_typeof
        name_expr: Name | None = None
        index_expr: IndexAccess | None = None
        field_expr: FieldAccess | None = None
        deref_expr: Deref | None = None
        literal_expr: Expr | None = None
        if isinstance(expr.left, Name):
            name_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.left, IndexAccess):
            index_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.left, FieldAccess):
            field_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.left, Deref):
            deref_expr = expr.left
            literal_expr = expr.right
        elif isinstance(expr.right, Name):
            name_expr = expr.right
            literal_expr = expr.left
        elif isinstance(expr.right, IndexAccess):
            index_expr = expr.right
            literal_expr = expr.left
        elif isinstance(expr.right, FieldAccess):
            field_expr = expr.right
            literal_expr = expr.left
        elif isinstance(expr.right, Deref):
            deref_expr = expr.right
            literal_expr = expr.left
        if literal_expr is None:
            return None

        if field_expr is not None:
            return self._refine_equality_field_access_condition(field_expr, literal_expr, env, expr.op)
        if index_expr is not None:
            return self._refine_equality_index_access_condition(index_expr, literal_expr, env, expr.op)
        if deref_expr is not None:
            return self._refine_equality_deref_condition(deref_expr, literal_expr, env, expr.op)
        if name_expr is None:
            return None
        binding = env.lookup(name_expr.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{name_expr.name}' is not definitely initialized")
        literal_value = self.infer_expr(literal_expr, env)
        if literal_value.const_value is UNKNOWN_CONST or literal_value.type_set.is_top or literal_value.type_set.is_bottom:
            return None

        literal_type_set = literal_value.type_set
        bool_const = self._bool_literal_equality_const(binding.value, literal_value)
        equal_env = self._refine_binding(
            env,
            binding,
            binding.value.type_set.meet(literal_type_set),
            f"equality true {name_expr.name}",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if self._is_singleton_literal_type_set(literal_type_set):
            not_equal_set = binding.value.type_set.subtract(literal_type_set)
            not_equal_env = self._refine_binding(env, binding, not_equal_set, f"equality false {name_expr.name}")
        elif bool_const is not None:
            not_equal_env = self._refine_binding(
                env,
                binding,
                binding.value.type_set,
                f"equality false {name_expr.name}",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if expr.op == "==" else (not_equal_env, equal_env)

    def _refine_identity_none_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        subject: Expr | None = None
        literal_expr: Expr | None = None
        if self._expr_is_static_none_literal(expr.left, env):
            subject = expr.right
            literal_expr = expr.left
        elif self._expr_is_static_none_literal(expr.right, env):
            subject = expr.left
            literal_expr = expr.right
        if subject is None or literal_expr is None:
            return None
        equality_op = "==" if expr.op == "is" else "!="
        if isinstance(subject, FieldAccess):
            return self._refine_equality_field_access_condition(subject, literal_expr, env, equality_op)
        if isinstance(subject, IndexAccess):
            return self._refine_equality_index_access_condition(subject, literal_expr, env, equality_op)
        if isinstance(subject, Deref):
            return self._refine_equality_deref_condition(subject, literal_expr, env, equality_op)
        if isinstance(subject, Name):
            return self._refine_equality_condition(BinOp(equality_op, subject, literal_expr), env)
        return None

    def _expr_is_static_none_literal(self, expr: Expr, env: TypeEnv) -> bool:
        value = self.infer_expr(expr, env)
        return value.const_value is None and value.type_set == TypeSet.of("NoneType")

    def _bool_literal_equality_const(self, current: AbstractValue, literal: AbstractValue) -> bool | None:
        if current.type_set != TypeSet.of("bool"):
            return None
        if literal.type_set != TypeSet.of("bool") or not isinstance(literal.const_value, bool):
            return None
        return literal.const_value

    def _refine_equality_deref_condition(
        self,
        expr: Deref,
        literal_expr: Expr,
        env: TypeEnv,
        op: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        literal_value = self.infer_expr(literal_expr, env)
        if literal_value.const_value is UNKNOWN_CONST or literal_value.type_set.is_top or literal_value.type_set.is_bottom:
            return None
        ref_value = self.infer_expr(expr.ref, env)
        current = self._deref_value(ref_value, env)
        literal_type_set = literal_value.type_set
        equal_set = current.type_set.meet(literal_type_set)
        bool_const = self._bool_literal_equality_const(current, literal_value)
        equal_env = self._refine_deref_access_env(
            expr,
            ref_value,
            current,
            equal_set,
            env,
            "equality deref true",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if self._is_singleton_literal_type_set(literal_type_set):
            not_equal_set = current.type_set.subtract(literal_type_set)
            not_equal_env = self._refine_deref_access_env(
                expr,
                ref_value,
                current,
                not_equal_set,
                env,
                "equality deref false",
            )
        elif bool_const is not None:
            not_equal_env = self._refine_deref_access_env(
                expr,
                ref_value,
                current,
                current.type_set,
                env,
                "equality deref false",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_equality_field_access_condition(
        self,
        expr: FieldAccess,
        literal_expr: Expr,
        env: TypeEnv,
        op: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        literal_value = self.infer_expr(literal_expr, env)
        if literal_value.const_value is UNKNOWN_CONST or literal_value.type_set.is_top or literal_value.type_set.is_bottom:
            return None
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        literal_type_set = literal_value.type_set
        equal_set = current.type_set.meet(literal_type_set)
        bool_const = self._bool_literal_equality_const(current, literal_value)
        equal_env = self._refine_field_access_env(
            expr,
            receiver,
            current,
            equal_set,
            env,
            "equality field true",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if self._is_singleton_literal_type_set(literal_type_set):
            not_equal_set = current.type_set.subtract(literal_type_set)
            not_equal_env = self._refine_field_access_env(
                expr,
                receiver,
                current,
                not_equal_set,
                env,
                "equality field false",
            )
        elif bool_const is not None:
            not_equal_env = self._refine_field_access_env(
                expr,
                receiver,
                current,
                current.type_set,
                env,
                "equality field false",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_equality_index_access_condition(
        self,
        expr: IndexAccess,
        literal_expr: Expr,
        env: TypeEnv,
        op: str,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        literal_value = self.infer_expr(literal_expr, env)
        if literal_value.const_value is UNKNOWN_CONST or literal_value.type_set.is_top or literal_value.type_set.is_bottom:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        literal_type_set = literal_value.type_set
        equal_set = current.type_set.meet(literal_type_set)
        bool_const = self._bool_literal_equality_const(current, literal_value)
        equal_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            equal_set,
            env,
            "equality index true",
            const_value=bool_const if bool_const is not None else UNKNOWN_CONST,
        )
        if self._is_singleton_literal_type_set(literal_type_set):
            not_equal_set = current.type_set.subtract(literal_type_set)
            not_equal_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                not_equal_set,
                env,
                "equality index false",
            )
        elif bool_const is not None:
            not_equal_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                current.type_set,
                env,
                "equality index false",
                const_value=not bool_const,
            )
        else:
            not_equal_env = env
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_literal_pattern_condition(
        self,
        expr: LiteralPatternMatch,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        literal = self.infer_expr(expr.literal, env)
        if isinstance(expr.subject, Deref):
            return self._refine_literal_pattern_deref_condition(expr.subject, literal, env)
        if isinstance(expr.subject, FieldAccess):
            return self._refine_literal_pattern_field_access_condition(expr.subject, literal, env)
        if isinstance(expr.subject, IndexAccess):
            return self._refine_literal_pattern_index_access_condition(expr.subject, literal, env)
        if not isinstance(expr.subject, Name):
            return None
        binding = env.lookup(expr.subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.subject.name}' is not definitely initialized")
        true_set, false_set, true_const, false_const = self._literal_pattern_refined_type_sets(binding.value.type_set, literal)
        true_env = self._refine_binding(env, binding, true_set, "literal match true", const_value=true_const)
        false_env = env
        if false_set is not None:
            false_env = self._refine_binding(env, binding, false_set, "literal match false", const_value=false_const)
        return true_env, false_env

    def _refine_literal_pattern_deref_condition(
        self,
        expr: Deref,
        literal: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        ref_value = self.infer_expr(expr.ref, env)
        current = self._deref_value(ref_value, env)
        true_set, false_set, true_const, false_const = self._literal_pattern_refined_type_sets(current.type_set, literal)
        true_env = self._refine_deref_access_env(
            expr,
            ref_value,
            current,
            true_set,
            env,
            "literal match deref true",
            const_value=true_const,
        )
        false_env = env
        if false_set is not None:
            false_env = self._refine_deref_access_env(
                expr,
                ref_value,
                current,
                false_set,
                env,
                "literal match deref false",
                const_value=false_const,
            )
        return true_env, false_env

    def _refine_literal_pattern_field_access_condition(
        self,
        expr: FieldAccess,
        literal: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        true_set, false_set, true_const, false_const = self._literal_pattern_refined_type_sets(current.type_set, literal)
        true_env = self._refine_field_access_env(
            expr,
            receiver,
            current,
            true_set,
            env,
            "literal match field true",
            const_value=true_const,
        )
        false_env = env
        if false_set is not None:
            false_env = self._refine_field_access_env(
                expr,
                receiver,
                current,
                false_set,
                env,
                "literal match field false",
                const_value=false_const,
            )
        return true_env, false_env

    def _refine_literal_pattern_index_access_condition(
        self,
        expr: IndexAccess,
        literal: AbstractValue,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        true_set, false_set, true_const, false_const = self._literal_pattern_refined_type_sets(current.type_set, literal)
        true_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            "literal match index true",
            const_value=true_const,
        )
        false_env = env
        if false_set is not None:
            false_env = self._refine_static_index_access_env(
                receiver_expr,
                receiver,
                index,
                current,
                false_set,
                env,
                "literal match index false",
                const_value=false_const,
            )
        return true_env, false_env

    def _literal_pattern_refined_type_sets(
        self,
        subject: TypeSet,
        literal: AbstractValue,
    ) -> tuple[TypeSet, TypeSet | None, object, object]:
        matching = self._literal_pattern_matching_type_set(subject, literal)
        true_const = literal.const_value if isinstance(literal.const_value, bool) else UNKNOWN_CONST
        false_set: TypeSet | None = None
        false_const = UNKNOWN_CONST
        if self._literal_pattern_excludes_whole_type_on_false(literal, matching):
            false_set = subject.subtract(matching)
        bool_set = TypeSet.of("bool")
        if isinstance(literal.const_value, bool) and subject.meet(bool_set) == subject:
            false_set = bool_set
            false_const = not literal.const_value
        return matching, false_set, true_const, false_const

    def _refine_tuple_pattern_condition(
        self,
        expr: TuplePatternMatch,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if isinstance(expr.subject, Deref):
            return self._refine_tuple_pattern_deref_condition(expr.subject, expr.elements, env)
        if isinstance(expr.subject, FieldAccess):
            return self._refine_tuple_pattern_field_access_condition(expr.subject, expr.elements, env)
        if isinstance(expr.subject, IndexAccess):
            return self._refine_tuple_pattern_index_access_condition(expr.subject, expr.elements, env)
        if not isinstance(expr.subject, Name):
            return None
        binding = env.lookup(expr.subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.subject.name}' is not definitely initialized")
        true_set, false_set = self._tuple_pattern_refined_type_sets(binding.value.type_set, expr.elements)
        true_env = self._refine_binding(env, binding, true_set, "tuple match true")
        false_env = self._refine_binding(env, binding, false_set, "tuple match false")
        return true_env, false_env

    def _refine_tuple_pattern_deref_condition(
        self,
        expr: Deref,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        ref_value = self.infer_expr(expr.ref, env)
        current = self._deref_value(ref_value, env)
        true_set, false_set = self._tuple_pattern_refined_type_sets(current.type_set, elements)
        true_env = self._refine_deref_access_env(
            expr,
            ref_value,
            current,
            true_set,
            env,
            "tuple match deref true",
        )
        false_env = self._refine_deref_access_env(
            expr,
            ref_value,
            current,
            false_set,
            env,
            "tuple match deref false",
        )
        return true_env, false_env

    def _refine_tuple_pattern_field_access_condition(
        self,
        expr: FieldAccess,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        true_set, false_set = self._tuple_pattern_refined_type_sets(current.type_set, elements)
        true_env = self._refine_field_access_env(
            expr,
            receiver,
            current,
            true_set,
            env,
            "tuple match field true",
        )
        false_env = self._refine_field_access_env(
            expr,
            receiver,
            current,
            false_set,
            env,
            "tuple match field false",
        )
        return true_env, false_env

    def _refine_tuple_pattern_index_access_condition(
        self,
        expr: IndexAccess,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        true_set, false_set = self._tuple_pattern_refined_type_sets(current.type_set, elements)
        true_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            "tuple match index true",
        )
        false_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            "tuple match index false",
        )
        return true_env, false_env

    def _tuple_pattern_refined_type_sets(
        self,
        subject: TypeSet,
        elements: tuple[MatchPattern, ...],
    ) -> tuple[TypeSet, TypeSet]:
        if subject.is_top:
            return subject, subject
        if subject.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        candidates = TypeSet.from_iterable(self._runtime_storage_candidate_members(subject))
        matching = self._tuple_pattern_matching_type_set(candidates, elements)
        return matching, candidates.subtract(matching)

    def _refine_class_pattern_condition(
        self,
        expr: ClassPatternMatch,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if isinstance(expr.subject, Deref):
            return self._refine_class_pattern_deref_condition(expr.subject, expr.pattern, env)
        if isinstance(expr.subject, FieldAccess):
            return self._refine_class_pattern_field_access_condition(expr.subject, expr.pattern, env)
        if isinstance(expr.subject, IndexAccess):
            return self._refine_class_pattern_index_access_condition(expr.subject, expr.pattern, env)
        if not isinstance(expr.subject, Name):
            return None
        binding = env.lookup(expr.subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{expr.subject.name}' is not definitely initialized")
        true_set, false_set = self._class_pattern_refined_type_sets(binding.value.type_set, expr.pattern)
        true_env = self._refine_binding(env, binding, true_set, "class match true")
        false_env = self._refine_binding(env, binding, false_set, "class match false")
        return true_env, false_env

    def _refine_class_pattern_deref_condition(
        self,
        expr: Deref,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        ref_value = self.infer_expr(expr.ref, env)
        current = self._deref_value(ref_value, env)
        true_set, false_set = self._class_pattern_refined_type_sets(current.type_set, pattern)
        true_env = self._refine_deref_access_env(
            expr,
            ref_value,
            current,
            true_set,
            env,
            "class match deref true",
        )
        false_env = self._refine_deref_access_env(
            expr,
            ref_value,
            current,
            false_set,
            env,
            "class match deref false",
        )
        return true_env, false_env

    def _refine_class_pattern_field_access_condition(
        self,
        expr: FieldAccess,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        true_set, false_set = self._class_pattern_refined_type_sets(current.type_set, pattern)
        true_env = self._refine_field_access_env(
            expr,
            receiver,
            current,
            true_set,
            env,
            "class match field true",
        )
        false_env = self._refine_field_access_env(
            expr,
            receiver,
            current,
            false_set,
            env,
            "class match field false",
        )
        return true_env, false_env

    def _refine_class_pattern_index_access_condition(
        self,
        expr: IndexAccess,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        true_set, false_set = self._class_pattern_refined_type_sets(current.type_set, pattern)
        true_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            "class match index true",
        )
        false_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            "class match index false",
        )
        return true_env, false_env

    def _class_pattern_refined_type_sets(
        self,
        subject: TypeSet,
        pattern: MatchPattern,
    ) -> tuple[TypeSet, TypeSet]:
        if subject.is_top:
            return subject, subject
        if subject.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        candidates = TypeSet.from_iterable(self._runtime_storage_candidate_members(subject))
        matching = self._class_pattern_matching_type_set(candidates, pattern)
        return matching, candidates.subtract(matching)

    def _refine_typeof_equality_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        subject: Expr | None = None
        target_expr: Expr | None = None
        left_type_subject = self._type_reflection_subject_expr(expr.left)
        right_type_subject = self._type_reflection_subject_expr(expr.right)
        if left_type_subject is not None:
            subject = left_type_subject
            target_expr = expr.right
        elif right_type_subject is not None:
            subject = right_type_subject
            target_expr = expr.left
        if subject is None or target_expr is None:
            return None

        target_value = self.infer_expr(target_expr, env)
        target = self._type_object_target_type_set_if_known(target_value)
        if target is None:
            return None

        return self._refine_typeof_subject_condition(subject, target, env, expr.op)

    def _refine_typeof_subject_condition(
        self,
        subject: Expr,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        if isinstance(subject, Deref):
            return self._refine_typeof_deref_condition(subject, target, env, op, exact_target_set=exact_target_set)
        if isinstance(subject, FieldAccess):
            return self._refine_typeof_field_access_condition(subject, target, env, op, exact_target_set=exact_target_set)
        if isinstance(subject, IndexAccess):
            return self._refine_typeof_index_access_condition(subject, target, env, op, exact_target_set=exact_target_set)
        if not isinstance(subject, Name):
            return None

        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        equal_set, not_equal_set = self._typeof_equality_refined_type_sets(
            binding.value,
            target,
            env,
            exact_target_set=exact_target_set,
        )
        equal_env = self._refine_binding(env, binding, equal_set, f"type equality true {subject.name}")
        not_equal_env = self._refine_binding(env, binding, not_equal_set, f"type equality false {subject.name}")
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_typeof_identity_condition(self, expr: BinOp, env: TypeEnv) -> tuple[TypeEnv, TypeEnv] | None:
        if expr.op not in {"is", "is not"}:
            return None
        equality_op = "==" if expr.op == "is" else "!="
        return self._refine_typeof_equality_condition(BinOp(equality_op, expr.left, expr.right), env)

    def _type_reflection_subject_expr(self, expr: Expr) -> Expr | None:
        if isinstance(expr, TypeOf):
            return expr.expr
        if isinstance(expr, Call) and expr.name == "type" and not expr.kwargs and not expr.kwarg_unpacks and len(expr.args) == 1:
            return expr.args[0]
        return None

    def _refine_typeof_index_access_condition(
        self,
        expr: IndexAccess,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver_expr, receiver = self._index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = self._index_access_with_values(expr, receiver, index)
        equal_set, not_equal_set = self._typeof_equality_refined_type_sets(current, target, env, exact_target_set=exact_target_set)
        equal_env = self._refine_static_index_access_env(receiver_expr, receiver, index, current, equal_set, env, "type index equality true")
        not_equal_env = self._refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            not_equal_set,
            env,
            "type index equality false",
        )
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_typeof_field_access_condition(
        self,
        expr: FieldAccess,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        receiver = self.infer_expr(expr.receiver, env)
        current = self._field_access_with_value(expr, receiver, env)
        equal_set, not_equal_set = self._typeof_equality_refined_type_sets(current, target, env, exact_target_set=exact_target_set)
        equal_env = self._refine_field_access_env(expr, receiver, current, equal_set, env, "type field equality true")
        not_equal_env = self._refine_field_access_env(expr, receiver, current, not_equal_set, env, "type field equality false")
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _refine_typeof_deref_condition(
        self,
        expr: Deref,
        target: TypeSet,
        env: TypeEnv,
        op: str,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        ref_value = self.infer_expr(expr.ref, env)
        current = self._deref_value(ref_value, env)
        equal_set, not_equal_set = self._typeof_equality_refined_type_sets(current, target, env, exact_target_set=exact_target_set)
        equal_env = self._refine_deref_access_env(expr, ref_value, current, equal_set, env, "type deref equality true")
        not_equal_env = self._refine_deref_access_env(
            expr,
            ref_value,
            current,
            not_equal_set,
            env,
            "type deref equality false",
        )
        return (equal_env, not_equal_env) if op == "==" else (not_equal_env, equal_env)

    def _type_object_target_type_set_if_known(self, value: AbstractValue) -> TypeSet | None:
        if value.type_set.is_top:
            return None
        if value.type_set.is_bottom:
            return TypeSet.bottom()
        if any(member.kind != TypeKind.TYPE_OBJECT or not member.args for member in value.type_set.members):
            return None
        return TypeSet.from_iterable(member.args[0] for member in value.type_set.members)

    def _typeof_equality_refined_type_sets(
        self,
        value: AbstractValue,
        target: TypeSet,
        env: TypeEnv | None,
        *,
        exact_target_set: bool = False,
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        if target.is_top:
            return value.type_set, value.type_set
        if target.is_bottom:
            return TypeSet.bottom(), value.type_set
        equal_set = TypeSet.bottom()
        not_equal_set = TypeSet.bottom()
        candidates = self._runtime_storage_candidate_members(value.type_set)
        for member in candidates:
            reflected = self._type_of_storage_member_reflection_type_set(value, member, env)
            if reflected.is_top:
                equal_set = equal_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                not_equal_set = not_equal_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                continue
            if not reflected.meet(target).is_bottom:
                equal_set = equal_set.join(TypeSet.of(member), max_members=self.max_variant_members)
            if (not exact_target_set and not target.is_singleton) or not reflected.subtract(target).is_bottom:
                not_equal_set = not_equal_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return equal_set, not_equal_set

    def _type_is_refined_type_sets(
        self,
        value: AbstractValue,
        target: TypeSet,
        env: TypeEnv | None,
    ) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        if target.is_top:
            return value.type_set, value.type_set
        if target.is_bottom:
            return TypeSet.bottom(), value.type_set
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        candidates = self._runtime_storage_candidate_members(value.type_set)
        for member in candidates:
            reflected = self._type_of_storage_member_reflection_type_set(value, member, env)
            if reflected.is_top:
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
                continue
            if not reflected.meet(target).is_bottom:
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
            if not reflected.subtract(target).is_bottom:
                false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return true_set, false_set

    def _hasattr_refined_type_sets(self, value: AbstractValue, attr_name: str) -> tuple[TypeSet, TypeSet]:
        if value.type_set.is_top:
            return value.type_set, value.type_set
        if value.type_set.is_bottom:
            return TypeSet.bottom(), TypeSet.bottom()
        true_set = TypeSet.bottom()
        false_set = TypeSet.bottom()
        for member in self._runtime_storage_candidate_members(value.type_set):
            state = self._type_has_attr_state(member, attr_name)
            if state in {True, None}:
                true_set = true_set.join(TypeSet.of(member), max_members=self.max_variant_members)
            if state in {False, None}:
                false_set = false_set.join(TypeSet.of(member), max_members=self.max_variant_members)
        return true_set, false_set

    def _runtime_storage_candidate_members(self, type_set: TypeSet) -> tuple[TypeKey, ...]:
        if type_set.is_top or type_set.is_bottom:
            return ()
        candidates: list[TypeKey] = []
        for storage_member in type_set.members:
            if storage_member.kind == TypeKind.VARIANT and storage_member.args:
                candidates.extend(type_members_from_storage_type(storage_member))
            else:
                candidates.append(storage_member)
        return tuple(dict.fromkeys(candidates))

    def _type_of_storage_member_reflection_type_set(
        self,
        value: AbstractValue,
        member: TypeKey,
        env: TypeEnv | None,
    ) -> TypeSet:
        if member.kind == TypeKind.TYPE_OBJECT:
            return TypeSet.of(member)
        if member.kind in {TypeKind.REF, TypeKind.CREF} and member.args:
            return TypeSet.of(member.args[0])
        if member.kind == TypeKind.VREF and member.args:
            return self._vref_runtime_target_type_set(value, env) or TypeSet.of(member.args[0])
        return TypeSet.of(member)

    def _is_singleton_literal_type_set(self, type_set: TypeSet) -> bool:
        return type_set.is_singleton and type_set.singleton == parse_type("NoneType")

    def _refine_binding(
        self,
        env: TypeEnv,
        binding: BindingFact,
        type_set: TypeSet,
        origin: str,
        *,
        const_value: object = UNKNOWN_CONST,
    ) -> TypeEnv:
        if type_set.is_bottom:
            return TypeEnv.unreachable()
        value = binding.value.with_type_set(type_set, origin=origin)
        if const_value is not UNKNOWN_CONST:
            value = replace(value, const_value=const_value)
        refined = BindingFact(
            name=binding.name,
            declared_type=binding.declared_type,
            storage_type=binding.storage_type,
            value=value,
            initialized=binding.initialized,
            escaped=binding.escaped,
            value_escaped=binding.value_escaped,
            escaped_local_ref_targets=binding.escaped_local_ref_targets,
            deleted=binding.deleted,
            moved=binding.moved,
            version=binding.version,
            scope=binding.scope,
        )
        return env.with_binding(refined)

    def _record_param_mutation(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_mutation(name)

    def _record_param_index_write_fact(
        self,
        receiver_expr: Expr,
        index_expr: Expr,
        index_value: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not self._effect_stack or not isinstance(receiver_expr, Name):
            return self._record_param_field_index_write_fact(receiver_expr, index_expr, index_value, value, env)
        if receiver_expr.name not in self._effect_stack[-1].param_indices:
            return env
        marker = self._param_index_write_marker(index_expr, index_value)
        if marker is None:
            return env
        return env.with_param_index_write(receiver_expr.name, marker, value)

    def _record_param_field_index_write_fact(
        self,
        receiver_expr: Expr,
        index_expr: Expr,
        index_value: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not self._effect_stack:
            return env
        root, field_path = self._field_access_path(receiver_expr)
        if root is None or not field_path or root.name not in self._effect_stack[-1].param_indices:
            return env
        marker = self._param_index_write_marker(index_expr, index_value)
        if marker is None:
            return env
        return env.with_param_field_index_write(root.name, field_path, marker, value)

    def _record_param_index_field_write_fact(
        self,
        receiver_expr: Expr,
        field_name: str,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if not self._effect_stack:
            return env
        root, container_path, index_param_name, field_path = self._field_index_param_field_access_path(receiver_expr)
        if root is not None and container_path and index_param_name is not None and field_path:
            if root.name in self._effect_stack[-1].param_indices:
                marker = self._param_child_delete_index_marker(index_param_name)
                if marker is not None:
                    return env.with_param_field_index_field_write(
                        root.name,
                        container_path,
                        marker,
                        (*field_path, field_name),
                        value,
                    )
            return env
        root, container_path, index_value, field_path = self._field_index_field_access_path(receiver_expr)
        if root is not None and container_path and field_path:
            if root.name in self._effect_stack[-1].param_indices:
                return env.with_param_field_index_field_write(
                    root.name,
                    container_path,
                    index_value,
                    (*field_path, field_name),
                    value,
                )
            return env
        root, index_param_name, field_path = self._index_param_field_access_path(receiver_expr)
        if root is not None and index_param_name is not None and field_path:
            if root.name in self._effect_stack[-1].param_indices:
                marker = self._param_child_delete_index_marker(index_param_name)
                if marker is not None:
                    return env.with_param_index_field_write(root.name, marker, (*field_path, field_name), value)
            return env
        root, index_value, field_path = self._index_field_access_path(receiver_expr)
        if root is not None and field_path:
            if root.name in self._effect_stack[-1].param_indices:
                return env.with_param_index_field_write(root.name, index_value, (*field_path, field_name), value)
            return env
        if not isinstance(receiver_expr, IndexAccess):
            return env
        field_root, container_path = self._field_access_path(receiver_expr.receiver)
        if field_root is not None and container_path and field_root.name in self._effect_stack[-1].param_indices:
            index_value = self.infer_expr(receiver_expr.index, env)
            marker = self._param_index_write_marker(receiver_expr.index, index_value)
            if marker is None:
                return env
            return env.with_param_field_index_field_write(
                field_root.name,
                container_path,
                marker,
                (field_name,),
                value,
            )
        if not isinstance(receiver_expr.receiver, Name):
            return env
        if receiver_expr.receiver.name not in self._effect_stack[-1].param_indices:
            return env
        index_value = self.infer_expr(receiver_expr.index, env)
        marker = self._param_index_write_marker(receiver_expr.index, index_value)
        if marker is None:
            return env
        return env.with_param_index_field_write(receiver_expr.receiver.name, marker, (field_name,), value)

    def _param_index_write_marker(self, index_expr: Expr, index_value: AbstractValue) -> object | None:
        if isinstance(index_expr, Name) and self._effect_stack and index_expr.name in self._effect_stack[-1].param_indices:
            return Name(index_expr.name)
        if isinstance(index_expr, Literal):
            return index_expr.value
        if index_value.const_value is UNKNOWN_CONST:
            return None
        try:
            hash(index_value.const_value)
        except TypeError:
            return None
        return index_value.const_value

    def _record_param_escape(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_escape(name)

    def _record_param_consume(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_consume(name)

    def _record_param_delete(self, name: str) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_delete(name)

    def _record_param_child_delete(self, expr: Expr) -> None:
        if not self._effect_stack:
            return
        if isinstance(expr, FieldAccess):
            root, container_path, index_param_name, field_path = self._field_index_param_field_access_path(expr)
            if root is not None and container_path and index_param_name is not None and field_path:
                index_marker = self._param_child_delete_index_marker(index_param_name)
                if index_marker is not None:
                    self._effect_stack[-1].record_field_index_field_delete(
                        root.name,
                        container_path,
                        index_marker,
                        field_path,
                    )
                    return
            root, container_path, index_value, field_path = self._field_index_field_access_path(expr)
            if root is not None and container_path and field_path:
                self._effect_stack[-1].record_field_index_field_delete(
                    root.name,
                    container_path,
                    index_value,
                    field_path,
                )
                return
            root, index_param_name, field_path = self._index_param_field_access_path(expr)
            if root is not None and index_param_name is not None and field_path:
                index_marker = self._param_child_delete_index_marker(index_param_name)
                if index_marker is not None:
                    self._effect_stack[-1].record_index_field_delete(root.name, index_marker, field_path)
                    return
            root, index_value, field_path = self._index_field_access_path(expr)
            if root is not None and field_path:
                self._effect_stack[-1].record_index_field_delete(root.name, index_value, field_path)
                return
            root, field_path = self._field_access_path(expr)
            if root is not None and field_path:
                self._effect_stack[-1].record_field_delete(root.name, field_path)
            return
        if (
            isinstance(expr, IndexAccess)
            and isinstance(expr.receiver, Name)
            and isinstance(expr.index, Name)
        ):
            index_marker = self._param_child_delete_index_marker(expr.index.name)
            if index_marker is not None:
                self._effect_stack[-1].record_index_delete(expr.receiver.name, index_marker)
            return
        if (
            isinstance(expr, IndexAccess)
            and isinstance(expr.receiver, Name)
            and isinstance(expr.index, Literal)
        ):
            self._effect_stack[-1].record_index_delete(expr.receiver.name, expr.index.value)
            return
        if isinstance(expr, IndexAccess) and isinstance(expr.index, Name):
            root, field_path = self._field_access_path(expr.receiver)
            index_marker = self._param_child_delete_index_marker(expr.index.name)
            if root is not None and field_path and index_marker is not None:
                self._effect_stack[-1].record_field_index_delete(root.name, field_path, index_marker)
            return
        if isinstance(expr, IndexAccess) and isinstance(expr.index, Literal):
            root, field_path = self._field_access_path(expr.receiver)
            if root is not None and field_path:
                self._effect_stack[-1].record_field_index_delete(root.name, field_path, expr.index.value)

    def _param_child_delete_index_marker(self, name: str) -> Name | None:
        if not self._effect_stack:
            return None
        if name not in self._effect_stack[-1].param_indices:
            return None
        return Name(name)

    def _mark_param_child_delete_fact(self, expr: Expr, env: TypeEnv) -> TypeEnv:
        if not self._effect_stack:
            return env
        path = self._param_child_delete_path(expr)
        if path is None:
            return env
        return env.mark_param_child_path_deleted(path)

    def _param_child_delete_path(self, expr: Expr) -> tuple[object, ...] | None:
        if isinstance(expr, FieldAccess):
            root, container_path, index_param_name, field_path = self._field_index_param_field_access_path(expr)
            if root is not None and container_path and index_param_name is not None and field_path:
                index_marker = self._param_child_delete_index_marker(index_param_name)
                if index_marker is not None:
                    return ("field_index_field", root.name, container_path, index_marker, field_path)
            root, container_path, index_value, field_path = self._field_index_field_access_path(expr)
            if root is not None and container_path and field_path:
                return ("field_index_field", root.name, container_path, index_value, field_path)
            root, index_param_name, field_path = self._index_param_field_access_path(expr)
            if root is not None and index_param_name is not None and field_path:
                index_marker = self._param_child_delete_index_marker(index_param_name)
                if index_marker is not None:
                    return ("index_field", root.name, index_marker, field_path)
            root, index_value, field_path = self._index_field_access_path(expr)
            if root is not None and field_path:
                return ("index_field", root.name, index_value, field_path)
            root, field_path = self._field_access_path(expr)
            if root is not None and field_path:
                return ("field", root.name, field_path)
            return None
        if isinstance(expr, IndexAccess):
            if isinstance(expr.receiver, Name) and isinstance(expr.index, Name):
                index_marker = self._param_child_delete_index_marker(expr.index.name)
                if index_marker is not None:
                    return ("index", expr.receiver.name, index_marker)
            if isinstance(expr.receiver, Name) and isinstance(expr.index, Literal):
                return ("index", expr.receiver.name, expr.index.value)
            if isinstance(expr.index, Name):
                root, field_path = self._field_access_path(expr.receiver)
                index_marker = self._param_child_delete_index_marker(expr.index.name)
                if root is not None and field_path and index_marker is not None:
                    return ("field_index", root.name, field_path, index_marker)
            if isinstance(expr.index, Literal):
                root, field_path = self._field_access_path(expr.receiver)
                if root is not None and field_path:
                    return ("field_index", root.name, field_path, expr.index.value)
        return None

    def _record_stop_iteration_raise(self) -> None:
        if self._effect_stack:
            self._effect_stack[-1].record_stop_iteration()

    def _escape_value(
        self,
        value: AbstractValue,
        env: TypeEnv,
        *,
        visited_callables: frozenset[str] = frozenset(),
        visited_values: frozenset[int] = frozenset(),
    ) -> TypeEnv:
        value_id = id(value)
        if value_id in visited_values:
            return env
        next_values = frozenset((*visited_values, value_id))
        current = env.escape_value(value)
        for _, child_value in env.static_child_values(value):
            current = self._escape_value(
                child_value,
                current,
                visited_callables=visited_callables,
                visited_values=next_values,
            )
        for target in sorted(value.ref_targets):
            binding = current.lookup(target)
            if binding is None or not binding.initialized or binding.deleted:
                continue
            current = self._escape_value(
                binding.value,
                current,
                visited_callables=visited_callables,
                visited_values=next_values,
            )
        for callable_id in sorted(value.callable_ids - visited_callables):
            lambda_def = self._lambda_defs.get(callable_id)
            if lambda_def is None:
                continue
            _, captured_env = lambda_def
            next_visited = frozenset((*visited_callables, callable_id))
            for capture_name in sorted(self._lambda_captures.get(callable_id, frozenset())):
                binding = captured_env.lookup(capture_name)
                if binding is None:
                    continue
                if not binding.initialized or binding.deleted:
                    continue
                current = self._escape_value(
                    binding.value,
                    current,
                    visited_callables=next_visited,
                    visited_values=next_values,
                )
        return current

    def _infer_binop(
        self,
        op: str,
        left: AbstractValue,
        right: AbstractValue,
        *,
        site_key: str | None = None,
    ) -> AbstractValue:
        if op in {"is", "is not"}:
            return self._infer_identity_op(op, left, right)
        if op in {"in", "not in"}:
            return self._infer_membership_op(op, left, right)
        if op == "+":
            tuple_concat = self._infer_tuple_concat_op(left, right)
            if tuple_concat is not None:
                return tuple_concat
            list_concat = self._infer_list_concat_op(left, right, site_key=site_key)
            if list_concat is not None:
                return list_concat
        if left.type_set.is_top or right.type_set.is_top:
            return AbstractValue.unknown(origin=f"binop {op}")
        result = AbstractValue.bottom()
        invalid: list[tuple[str, str]] = []
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        resolved = self._binop_result_type(op, expanded_left_type, expanded_right_type)
                        if resolved is not None:
                            const_value = self._static_binop_const(op, left, expanded_left_type, right, expanded_right_type, resolved)
                            pointer_arithmetic = self._ref_pointer_arithmetic_value(
                                op,
                                left,
                                expanded_left_type,
                                right,
                                expanded_right_type,
                                resolved,
                            )
                            if pointer_arithmetic is not None:
                                result = result.join(pointer_arithmetic, max_members=self.max_variant_members)
                                continue
                            result = result.join(
                                AbstractValue.of_type(resolved, const_value=const_value, origin=f"binop {op}"),
                                max_members=self.max_variant_members,
                            )
                            continue
                        overloaded = self._infer_class_binop_overload(op, left, expanded_left_type, right, expanded_right_type)
                        if overloaded is None:
                            overloaded = self._infer_class_reflected_binop_overload(
                                op,
                                left,
                                expanded_left_type,
                                right,
                                expanded_right_type,
                            )
                        if overloaded is None:
                            invalid.append((expanded_left_type, expanded_right_type))
                        else:
                            result = result.join(overloaded, max_members=self.max_variant_members)
        if invalid:
            pairs = ", ".join(f"{l} {op} {r}" for l, r in invalid)
            raise TypeFlowError(f"operator '{op}' is not valid for possible type pair(s): {pairs}")
        if op in {"==", "!="}:
            compared = self._static_equality_result(left, None, right, None)
            if compared is not UNKNOWN_CONST:
                return AbstractValue.of_type("bool", const_value=compared if op == "==" else not compared, origin=f"binop {op}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _ref_pointer_arithmetic_value(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
        resolved: str,
    ) -> AbstractValue | None:
        resolved_type = parse_type(resolved)
        if (
            op not in {"+", "-"}
            or resolved_type.kind != TypeKind.REF
            or left_type.kind != TypeKind.REF
            or right_type != parse_type("int64")
        ):
            return None
        return AbstractValue.of_type(
            resolved,
            object_ids=left.object_ids,
            contained_object_ids=left.contained_object_ids,
            borrow_targets=left.borrow_targets,
            local_ref_targets=left.local_ref_targets,
            param_ref_targets=left.param_ref_targets,
            origin=f"ref pointer {op}",
        )

    def _infer_identity_op(self, op: str, left: AbstractValue, right: AbstractValue) -> AbstractValue:
        const_value = self._static_identity_result(left, right)
        if const_value is not UNKNOWN_CONST and op == "is not":
            const_value = not const_value
        return AbstractValue.of_type("bool", const_value=const_value, origin=f"identity {op}")

    def _static_identity_result(self, left: AbstractValue, right: AbstractValue) -> object:
        if left.type_set.is_top or right.type_set.is_top:
            return UNKNOWN_CONST
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return UNKNOWN_CONST
        none_type = parse_type("NoneType")
        if left.type_set.is_singleton and right.type_set.is_singleton:
            left_type = left.type_set.singleton
            right_type = right.type_set.singleton
            if left_type == none_type or right_type == none_type:
                return left_type == right_type
            if left_type is not None and right_type is not None and left_type.kind == TypeKind.TYPE_OBJECT and right_type.kind == TypeKind.TYPE_OBJECT:
                return left_type == right_type
        left_identity = self._static_reference_identity(left)
        right_identity = self._static_reference_identity(right)
        if left_identity is not None and right_identity is not None:
            return left_identity == right_identity
        if left.object_ids and right.object_ids and left.object_ids.isdisjoint(right.object_ids):
            return False
        return UNKNOWN_CONST

    def _static_reference_identity(self, value: AbstractValue) -> tuple[str, object] | None:
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        if not all(self._is_ref_like_type(member) for member in value.type_set.members):
            return None
        identities: set[tuple[str, object]] = set()
        identities.update(("ref", target) for target in value.ref_targets)
        identities.update(("param", target) for target in value.param_ref_targets)
        identities.update(("lvalue", target) for target in value.lvalue_targets)
        return next(iter(identities)) if len(identities) == 1 else None

    def _infer_list_concat_op(
        self,
        left: AbstractValue,
        right: AbstractValue,
        *,
        site_key: str | None = None,
    ) -> AbstractValue | None:
        if left.type_set.is_top or right.type_set.is_top:
            return None
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return None
        element_set = TypeSet.bottom()
        saw_pair = False
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        if expanded_left_type.kind != TypeKind.LIST or expanded_right_type.kind != TypeKind.LIST:
                            return None
                        if not expanded_left_type.args or not expanded_right_type.args:
                            return None
                        saw_pair = True
                        element_set = element_set.join(TypeSet.of(expanded_left_type.args[0]), max_members=self.max_variant_members)
                        element_set = element_set.join(TypeSet.of(expanded_right_type.args[0]), max_members=self.max_variant_members)
        if not saw_pair:
            return None
        element_storage = "unknown" if element_set.is_bottom or element_set.is_top else element_set.to_storage_type()
        left_entries = self._static_list_entries(left)
        right_entries = self._static_list_entries(right)
        entries = None if left_entries is None or right_entries is None else (*left_entries, *right_entries)
        if site_key is None:
            object_id = f"list_concat{self._next_container_site}"
            self._next_container_site += 1
        else:
            object_id = f"list_concat:{site_key}"
        return AbstractValue.of_type(
            f"list[{element_storage}]",
            object_ids=(object_id,),
            local_ref_targets=self._values_local_ref_targets(entries if entries is not None else (left, right)),
            contained_object_ids=self._values_contained_object_ids(entries if entries is not None else (left, right)),
            const_value=entries if entries is not None else UNKNOWN_CONST,
            origin="list concat",
        )

    def _infer_tuple_concat_op(self, left: AbstractValue, right: AbstractValue) -> AbstractValue | None:
        if left.type_set.is_top or right.type_set.is_top:
            return None
        if left.type_set.is_bottom or right.type_set.is_bottom:
            return None
        result_set = TypeSet.bottom()
        saw_pair = False
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        if expanded_left_type.kind != TypeKind.TUPLE or expanded_right_type.kind != TypeKind.TUPLE:
                            return None
                        saw_pair = True
                        result_set = result_set.join(
                            TypeSet.of(TypeKey(TypeKind.TUPLE, args=(*expanded_left_type.args, *expanded_right_type.args))),
                            max_members=self.max_variant_members,
                        )
        if not saw_pair:
            return None
        left_entries = self._static_tuple_search_entries_for_value(left)
        right_entries = self._static_tuple_search_entries_for_value(right)
        entries = None if left_entries is None or right_entries is None else (*left_entries, *right_entries)
        value = AbstractValue.from_type_set(
            result_set,
            local_ref_targets=self._values_local_ref_targets(entries if entries is not None else (left, right)),
            contained_object_ids=self._values_contained_object_ids(entries if entries is not None else (left, right)),
            origin="tuple concat",
        )
        return replace(value, const_value=self._tuple_const_from_values(entries) if entries is not None else UNKNOWN_CONST)

    def _static_tuple_search_entries_for_value(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if not value.type_set.is_singleton:
            return None
        typ = value.type_set.singleton
        if typ is None or typ.kind != TypeKind.TUPLE:
            return None
        return self._static_tuple_search_entries(value, typ)

    def _binop_candidate_types(self, typ: TypeKey) -> tuple[TypeKey, ...]:
        if typ.kind == TypeKind.VARIANT:
            return typ.args
        return (typ,)

    def _infer_class_binop_overload(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        method_names = _operator_method_names(op)
        if not method_names:
            return None
        receiver = left.with_type_set(TypeSet.of(left_type), origin=f"operator {op} receiver")
        argument = right.with_type_set(TypeSet.of(right_type), origin=f"operator {op} argument")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(left_type):
            for method_name in method_names:
                methods = self._lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = self._narrow_args_for_params(method, [receiver, argument], allow_owned_to_ref=True)
                    if narrowed is None:
                        continue
                    matched = True
                    value = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
                    if op in {"==", "!=", "<", "<=", ">", ">="} and not self._type_set_assignable_to(value.type_set, "bool"):
                        raise TypeFlowError(f"operator '{op}' method '{method_name}' must return bool, got {value.type_set.to_storage_type()}")
                    result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _infer_class_reflected_binop_overload(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> AbstractValue | None:
        method_names = _reflected_operator_method_names(op)
        if not method_names:
            return None
        receiver = right.with_type_set(TypeSet.of(right_type), origin=f"operator {op} reflected receiver")
        argument = left.with_type_set(TypeSet.of(left_type), origin=f"operator {op} reflected argument")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(right_type):
            for method_name in method_names:
                methods = self._lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = self._narrow_args_for_params(method, [receiver, argument], allow_owned_to_ref=True)
                    if narrowed is None:
                        continue
                    matched = True
                    value = self._solve_method_summary(class_def, method, narrowed[0], narrowed[1:])
                    if op in {"==", "!=", "<", "<=", ">", ">="} and not self._type_set_assignable_to(value.type_set, "bool"):
                        raise TypeFlowError(f"operator '{op}' method '{method_name}' must return bool, got {value.type_set.to_storage_type()}")
                    result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _apply_binop_effects(
        self,
        op: str,
        left_expr: Expr,
        left: AbstractValue,
        right_expr: Expr,
        right: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if op in {"is", "is not"}:
            return env
        if op in {"in", "not in"}:
            return self._apply_membership_effects(
                left_expr,
                left,
                right_expr,
                right,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        if left.type_set.is_top or right.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            return self._apply_unknown_external_call_effects((left_expr, right_expr), [left, right], env)
        current = TypeEnv.unreachable()
        matched = False
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        primitive = self._binop_result_type(op, expanded_left_type, expanded_right_type)
                        if primitive is not None:
                            if not stop_iteration_only:
                                current = current.join(env, max_members=self.max_variant_members)
                                matched = True
                            continue
                        branch = self._apply_class_operator_method_effects(
                            _operator_method_names(op),
                            left_expr,
                            left.with_type_set(TypeSet.of(expanded_left_type), origin=f"operator {op} receiver"),
                            right_expr,
                            right.with_type_set(TypeSet.of(expanded_right_type), origin=f"operator {op} argument"),
                            env,
                            call_site=call_site,
                            stop_iteration_only=stop_iteration_only,
                        )
                        if branch is not None:
                            current = current.join(branch, max_members=self.max_variant_members)
                            matched = True
                            continue
                        branch = self._apply_class_operator_method_effects(
                            _reflected_operator_method_names(op),
                            right_expr,
                            right.with_type_set(TypeSet.of(expanded_right_type), origin=f"operator {op} reflected receiver"),
                            left_expr,
                            left.with_type_set(TypeSet.of(expanded_left_type), origin=f"operator {op} reflected argument"),
                            env,
                            call_site=call_site,
                            stop_iteration_only=stop_iteration_only,
                        )
                        if branch is not None:
                            current = current.join(branch, max_members=self.max_variant_members)
                            matched = True
        return current if matched else env

    def _apply_membership_effects(
        self,
        item_expr: Expr,
        item: AbstractValue,
        container_expr: Expr,
        container: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if item.type_set.is_top or container.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            current = env.invalidate_value_fields(container, preserve_possible=True)
            return self._apply_unknown_external_call_effects((item_expr, container_expr), [item, container], current)
        current = env
        for container_type in container.type_set.members:
            member_container = container.with_type_set(TypeSet.of(container_type), origin="membership container")
            if member_container.lazy_iterator_effects:
                current = self._apply_lazy_iterator_membership_effects(
                    item,
                    container_expr,
                    member_container,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            if self._is_builtin_iterable_type(container_type):
                if container_type.kind == TypeKind.ITER and not stop_iteration_only:
                    cursor = self._apply_static_iterator_membership_cursor_effects(
                        item,
                        container_expr,
                        member_container,
                        current,
                    )
                    if cursor is not None:
                        current = cursor
                continue
            if self._is_ref_like_type(container_type):
                inner = self._read_ref_like_value(member_container)
                current = self._apply_membership_effects(
                    item_expr,
                    item,
                    container_expr,
                    inner,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            if self._sequence_protocol_element_type_set(member_container, container_type) is not None:
                index = AbstractValue.of_type("int64", origin="membership sequence index")
                index_expr = Literal(0)
                if stop_iteration_only:
                    branch = TypeEnv.unreachable()
                    if self._sequence_len_may_raise_stop_iteration(member_container, current):
                        branch = branch.join(
                            self._apply_sequence_len_effects(
                                container_expr,
                                member_container,
                                current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    len_current = self._apply_sequence_len_effects(container_expr, member_container, current)
                    if self._sequence_getitem_may_raise_stop_iteration(member_container, index, len_current):
                        branch = branch.join(
                            self._apply_sequence_getitem_effects(
                                container_expr,
                                member_container,
                                index_expr,
                                index,
                                len_current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    if branch.reachable:
                        current = branch
                    continue
                current = self._apply_sequence_len_effects(container_expr, member_container, current)
                current = self._apply_sequence_getitem_effects(
                    container_expr,
                    member_container,
                    index_expr,
                    index,
                    current,
                )
                continue
            iterator = self._iterator_protocol_iter_value(member_container, container_type)
            if iterator is None:
                continue
            if stop_iteration_only:
                branch = TypeEnv.unreachable()
                if self._iterator_iter_may_raise_stop_iteration(member_container, container_type, current):
                    branch = branch.join(
                        self._apply_iterator_iter_effects(
                            container_expr,
                            member_container,
                            current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                iter_current = self._apply_iterator_iter_effects(container_expr, member_container, current)
                if self._iterator_next_may_raise_stop_iteration(iterator, iter_current):
                    branch = branch.join(
                        self._apply_iterator_next_effects(
                            container_expr,
                            iterator,
                            iter_current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                if branch.reachable:
                    current = branch
                continue
            current = self._apply_iterator_iter_effects(container_expr, member_container, current)
            current = self._apply_iterator_next_effects(container_expr, iterator, current)
        return current

    def _apply_static_iterator_membership_cursor_effects(
        self,
        item: AbstractValue,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv | None:
        if not self._can_rewrite_static_iterator_cursor(iterator):
            return None
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            if entries is None:
                entries = self._dynamic_entries_from_sized_iterable(iterator, "membership iterator")
                if entries is None:
                    return None
            else:
                prefix_mode = True
        plans = self._lazy_iterator_static_membership_consumption_plans(item, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            updated = (
                self._replace_iter_prefix_value(iterator, remaining)
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=self._values_local_ref_targets(remaining),
                    contained_object_ids=self._values_contained_object_ids(remaining),
                )
            )
            branch = branch.join(
                self._assign_static_iterator_expr(iterator_expr, updated, env),
                max_members=self.max_variant_members,
            )
        return branch if branch.reachable else env

    def _apply_unaryop_effects(
        self,
        op: str,
        operand_expr: Expr,
        operand: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if op == "not":
            return env
        if operand.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            return self._apply_unknown_external_call_effects((operand_expr,), [operand], env)
        current = TypeEnv.unreachable()
        matched = False
        for member in operand.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if op in {"+", "-"} and self._primitive_supports_unary_operator(operand_type, op):
                    if not stop_iteration_only:
                        current = current.join(env, max_members=self.max_variant_members)
                        matched = True
                    continue
                if op == "~" and operand_type in _INTEGER_LIKE_PRIMITIVES:
                    if not stop_iteration_only:
                        current = current.join(env, max_members=self.max_variant_members)
                        matched = True
                    continue
                branch = self._apply_class_operator_method_effects(
                    (_unary_operator_method_name(op),),
                    operand_expr,
                    operand.with_type_set(TypeSet.of(operand_type), origin=f"unary {op} receiver"),
                    None,
                    None,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
                if branch is not None:
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _apply_dunder_backed_builtin_call_effects(
        self,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        method_name = self._dunder_backed_builtin_method_name(name)
        if method_name is None or len(args) != 1 or not arg_exprs:
            return env
        value = self._read_cref_value(args[0], env)
        if value.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            return self._apply_unknown_external_call_effects((arg_exprs[0],), [value], env)
        current = TypeEnv.unreachable()
        matched = False
        for member in value.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if not self._dunder_backed_builtin_needs_method(name, operand_type):
                    if not stop_iteration_only:
                        current = current.join(env, max_members=self.max_variant_members)
                        matched = True
                    continue
                branch = self._apply_class_operator_method_effects(
                    (method_name,),
                    arg_exprs[0],
                    value.with_type_set(TypeSet.of(operand_type), origin=f"{name} receiver"),
                    None,
                    None,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
                if branch is not None:
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _dunder_backed_builtin_method_name(self, name: str) -> str | None:
        return {
            "abs": "__abs__",
            "bool": "__bool__",
            "str": "__str__",
            "hash": "__hash__",
            "repr": "__repr__",
            "ascii": "__repr__",
        }.get(name)

    def _dunder_backed_builtin_needs_method(self, name: str, typ: TypeKey) -> bool:
        if name == "abs":
            return not self._primitive_is_numeric(typ)
        if name == "bool":
            return not self._primitive_is_numeric(typ)
        if name == "str":
            return typ.kind != TypeKind.PRIMITIVE
        if name == "hash":
            return typ.kind == TypeKind.CLASS
        if name in {"repr", "ascii"}:
            return typ.kind == TypeKind.CLASS
        return False

    def _dunder_backed_builtin_value_may_raise_stop_iteration(
        self,
        name: str,
        value: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        method_name = self._dunder_backed_builtin_method_name(name)
        if method_name is None or value.type_set.is_top:
            return False
        for member in value.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if not self._dunder_backed_builtin_needs_method(name, operand_type):
                    continue
                if self._operator_methods_may_raise_stop_iteration(
                    (method_name,),
                    value.with_type_set(TypeSet.of(operand_type), origin=f"{name} receiver"),
                    None,
                ):
                    return True
        return False

    def _apply_class_operator_method_effects(
        self,
        method_names: tuple[str | None, ...],
        receiver_expr: Expr,
        receiver: AbstractValue,
        argument_expr: Expr | None,
        argument: AbstractValue | None,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None:
        actual_method_names = tuple(name for name in method_names if name is not None)
        if not actual_method_names:
            return None
        args = [receiver] if argument is None else [receiver, argument]
        arg_exprs = (receiver_expr,) if argument_expr is None else (receiver_expr, argument_expr)
        current = TypeEnv.unreachable()
        matched = False
        receiver_type = next(iter(receiver.type_set.members), None) if receiver.type_set.is_singleton else None
        if receiver_type is None:
            return None
        for class_def in self._dispatch_classes_for_type(receiver_type):
            for method_name in actual_method_names:
                methods = self._lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = self._narrow_args_for_params(method, args, allow_owned_to_ref=True)
                    if narrowed is None:
                        continue
                    specialized = self._specialize_function(method, narrowed)
                    self._record_generic_specialization(
                        method,
                        specialized,
                        narrowed,
                        owner_name=self._method_specialization_owner(class_def, method),
                    )
                    if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                        continue
                    key = self._method_key(class_def, specialized, narrowed)
                    summary = self._summaries.get(key)
                    if summary is None:
                        self._solve_method_summary(class_def, specialized, narrowed[0], narrowed[1:])
                        summary = self._summaries.get(key)
                    if summary is None:
                        continue
                    branch = self._apply_summary_effects(
                        summary,
                        arg_exprs,
                        list(narrowed),
                        env,
                        materialization_site=call_site,
                    )
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else None

    def _infer_membership_op(self, op: str, item: AbstractValue, container: AbstractValue) -> AbstractValue:
        if item.type_set.is_top or container.type_set.is_top:
            return AbstractValue.unknown(origin=f"membership {op}")
        invalid: list[str] = []
        const_results: list[bool] = []
        for container_type in sorted(container.type_set.members):
            expected = self._membership_item_type_set(container, container_type)
            if expected is None:
                invalid.append(f"{container_type} is not a membership container")
                continue
            if expected.is_bottom:
                hash_context = self._membership_hash_context(container_type)
                if hash_context is not None:
                    self._check_hashable_value(item, hash_context)
                const_result = self._static_membership_result(item, container, container_type)
                if const_result is not None:
                    const_results.append(const_result if op == "in" else not const_result)
                    continue
                invalid.append(f"{container_type} has no comparable membership element")
                continue
            if self._type_sets_may_overlap(item.type_set, expected):
                hash_context = self._membership_hash_context(container_type)
                if hash_context is not None:
                    self._check_hashable_value(item, hash_context)
                const_result = self._static_membership_result(item, container, container_type)
                if const_result is not None:
                    const_results.append(const_result if op == "in" else not const_result)
                continue
            if self._type_object_target_type_set_if_known(item) is not None and self._type_object_target_type_set_if_known(
                AbstractValue.from_type_set(expected)
            ) is not None:
                const_results.append(False if op == "in" else True)
                continue
            if item.const_value is UNKNOWN_CONST:
                hash_context = self._membership_hash_context(container_type)
                if hash_context is not None:
                    self._check_hashable_value(item, hash_context)
                const_result = self._static_membership_result(item, container, container_type)
                if const_result is not None:
                    const_results.append(const_result if op == "in" else not const_result)
                    continue
            invalid.append(f"{item.type_set.to_storage_type()} {op} {container_type}")
        if invalid:
            raise TypeFlowError(f"operator '{op}' is not valid for membership: {', '.join(invalid)}")
        if const_results and len(const_results) == len(container.type_set.members) and len(set(const_results)) == 1:
            return AbstractValue.of_type("bool", const_value=const_results[0], origin=f"membership {op}")
        return AbstractValue.of_type("bool", origin=f"membership {op}")

    def _membership_hash_context(self, container_type: TypeKey) -> str | None:
        if container_type.kind == TypeKind.SET:
            return "set element"
        if container_type.kind in {TypeKind.DICT, TypeKind.DICT_KEYS}:
            return "dict key"
        return None

    def _static_membership_result(
        self,
        item: AbstractValue,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> bool | None:
        if item.const_value is UNKNOWN_CONST and container_type.kind not in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.TUPLE,
            TypeKind.DICT,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }:
            return None
        if container_type == parse_type("str"):
            if item.const_value is UNKNOWN_CONST:
                return None
            if isinstance(item.const_value, str) and isinstance(container.const_value, str):
                return item.const_value in container.const_value
            return None
        if container_type.kind == TypeKind.TUPLE:
            entries = self._static_tuple_search_entries(container, container_type)
            if entries is None:
                runtime_const = self._tuple_runtime_const(container)
                if not isinstance(runtime_const, tuple):
                    return None
                entries = tuple(
                    AbstractValue.of_type(str(element_type), const_value=value, origin="tuple membership item")
                    for element_type, value in zip(container_type.args, runtime_const, strict=True)
                )
            if item.const_value is UNKNOWN_CONST and self._static_entries_contain_type_objects(entries):
                return None
            return self._static_entries_membership_result(item, entries)
        if container_type.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            entries = self._static_list_entries(container)
            if entries is None:
                prefix = self._static_list_prefix_entries(container)
                if prefix is None:
                    return None
                if item.const_value is UNKNOWN_CONST and self._static_entries_contain_type_objects(prefix):
                    return None
                return True if self._static_entries_membership_result(item, prefix) is True else None
            if item.const_value is UNKNOWN_CONST and self._static_entries_contain_type_objects(entries):
                return None
            return self._static_entries_membership_result(item, entries)
        if container_type.kind == TypeKind.SET:
            entries = self._static_list_entries(container)
            if entries is None:
                return None
            if item.const_value is UNKNOWN_CONST and self._static_entries_contain_type_objects(entries):
                return None
            return self._static_set_entries_value_present(entries, item)
        if container_type.kind == TypeKind.DICT:
            entries = self._static_dict_entries(container)
            if entries is None:
                return None
            if item.const_value is UNKNOWN_CONST:
                return False if self._static_dict_dynamic_key_cannot_match(entries, item) else None
            return self._static_dict_key_present(container, item)
        if container_type.kind == TypeKind.DICT_KEYS:
            entries = self._static_dict_view_entries(container)
            if entries is None:
                return None
            if item.const_value is UNKNOWN_CONST:
                return False if self._static_dict_dynamic_key_cannot_match(entries, item) else None
            return self._static_dict_key_present(replace(container, const_value=entries), item)
        if container_type.kind == TypeKind.DICT_VALUES:
            entries = self._static_dict_view_entries(container)
            if entries is None:
                return None
            if item.const_value is UNKNOWN_CONST:
                return False if self._static_dict_dynamic_value_cannot_match(entries, item) else None
            return self._static_dict_values_membership_result(item, entries)
        if container_type.kind == TypeKind.DICT_ITEMS:
            entries = self._static_dict_view_entries(container)
            if entries is None:
                return None
            return self._static_dict_items_membership_result(item, entries)
        if container_type == parse_type("range"):
            if item.const_value is UNKNOWN_CONST:
                return None
            bounds = self._static_range_bounds(container)
            if bounds is None or not isinstance(item.const_value, int) or isinstance(item.const_value, bool):
                return None
            return item.const_value in range(*bounds)
        if container_type.kind == TypeKind.ITER:
            entries = self._static_iter_entries(container)
            if entries is not None:
                return self._static_entries_membership_result(item, entries)
            prefix_entries = self._static_iter_prefix_entries(container)
            if prefix_entries is None:
                dynamic_entries = self._dynamic_entries_from_sized_iterable(container, "membership iterator")
                if dynamic_entries is None:
                    return None
                return self._static_entries_membership_result(item, dynamic_entries)
            prefix_result = self._static_entries_membership_result(item, prefix_entries)
            return True if prefix_result is True else None
        return None

    def _static_entries_membership_result(
        self,
        item: AbstractValue,
        entries: tuple[AbstractValue, ...],
    ) -> bool | None:
        possible_unknown_match = False
        for entry in entries:
            if entry.const_value is not UNKNOWN_CONST:
                if entry.const_value == item.const_value:
                    return True
                continue
            if self._type_sets_may_overlap(entry.type_set, item.type_set):
                possible_unknown_match = True
        if possible_unknown_match:
            return None
        return False

    def _static_entries_contain_type_objects(self, entries: tuple[AbstractValue, ...]) -> bool:
        return any(
            any(member.kind == TypeKind.TYPE_OBJECT for member in entry.type_set.members)
            for entry in entries
            if not entry.type_set.is_top and not entry.type_set.is_bottom
        )

    def _static_dict_items_membership_result(
        self,
        item: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool | None:
        item_entries = self._static_tuple_entries(item)
        if item_entries is not None and len(item_entries) == 2:
            key_value, value_value = item_entries
        else:
            pair = self._tuple_runtime_const(item)
            if isinstance(pair, tuple) and len(pair) == 2:
                key_value = AbstractValue.of_type(literal_type(pair[0]), const_value=pair[0], origin="dict items membership key")
                value_value = AbstractValue.of_type(literal_type(pair[1]), const_value=pair[1], origin="dict items membership value")
            else:
                dynamic_parts = self._dynamic_tuple_pair_membership_parts(item)
                if dynamic_parts is None:
                    return None
                key_value, value_value = dynamic_parts
        if key_value.const_value is not UNKNOWN_CONST:
            return self._static_dict_static_key_item_membership_result(entries, key_value, value_value)
        possible_unknown_match = False
        for key, value in entries:
            key_exact = key_value.const_value is not UNKNOWN_CONST and key == key_value.const_value
            if not key_exact:
                entry_key_type = _dynamic_dict_key_type_set(key) if _is_dynamic_dict_key_marker(key) else TypeSet.of(literal_type(key))
                key_possible = (
                    (
                        key_value.const_value is UNKNOWN_CONST
                        and self._type_sets_may_overlap(entry_key_type, key_value.type_set)
                    )
                    or (
                        _is_dynamic_dict_key_marker(key)
                        and
                        key_value.const_value is not UNKNOWN_CONST
                        and self._type_sets_may_overlap(entry_key_type, TypeSet.of(literal_type(key_value.const_value)))
                    )
                )
                if not key_possible:
                    continue
            if value_value.const_value is not UNKNOWN_CONST and value.const_value is not UNKNOWN_CONST:
                if value.const_value != value_value.const_value:
                    continue
                if key_exact:
                    return True
                possible_unknown_match = True
                continue
            if (
                value_value.const_value is not UNKNOWN_CONST
                and value.const_value is UNKNOWN_CONST
                and not self._type_sets_may_overlap(value.type_set, value_value.type_set)
            ):
                continue
            if value_value.const_value is UNKNOWN_CONST and not self._type_sets_may_overlap(value.type_set, value_value.type_set):
                continue
            if key_exact and value_value.const_value is not UNKNOWN_CONST and value.const_value == value_value.const_value:
                return True
            if self._type_sets_may_overlap(value.type_set, value_value.type_set):
                possible_unknown_match = True
        if possible_unknown_match:
            return None
        return False

    def _static_dict_values_membership_result(
        self,
        item: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool | None:
        static_key_states: dict[object, bool | None] = {}
        possible_dynamic_match = False
        for key, value in entries:
            if _is_dynamic_dict_key_marker(key):
                key_set = _dynamic_dict_key_type_set(key)
                marker_may_match = self._dict_item_value_may_match(value, item)
                marker_definitely_matches = self._dict_item_value_definitely_matches(value, item)
                for static_key, state in tuple(static_key_states.items()):
                    marker_static_key = _dynamic_dict_marker_static_key(key)
                    if marker_static_key is not UNKNOWN_CONST and marker_static_key != static_key:
                        continue
                    if not self._type_sets_may_overlap(TypeSet.of(literal_type(static_key)), key_set):
                        continue
                    if _is_dynamic_dict_remove_key_marker(key):
                        if state is True or state is None:
                            static_key_states[static_key] = None
                        continue
                    if state is True and not marker_definitely_matches:
                        static_key_states[static_key] = None
                    elif state is False and marker_may_match:
                        static_key_states[static_key] = None
                if not _is_dynamic_dict_remove_key_marker(key) and marker_may_match:
                    possible_dynamic_match = True
                continue
            if self._dict_item_value_definitely_matches(value, item):
                static_key_states[key] = True
            elif self._dict_item_value_may_match(value, item):
                static_key_states[key] = None
            else:
                static_key_states[key] = False
        if any(state is True for state in static_key_states.values()):
            return True
        if possible_dynamic_match or any(state is None for state in static_key_states.values()):
            return None
        return False

    def _static_dict_static_key_item_membership_result(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        key_value: AbstractValue,
        value_value: AbstractValue,
    ) -> bool | None:
        if not _is_static_dict_key(key_value.const_value):
            return None
        state: bool | None = False
        key_type = TypeSet.of(literal_type(key_value.const_value))
        for key, value in entries:
            if _is_dynamic_dict_key_marker(key):
                marker_static_key = _dynamic_dict_marker_static_key(key)
                if marker_static_key is not UNKNOWN_CONST and marker_static_key != key_value.const_value:
                    continue
                if not self._type_sets_may_overlap(_dynamic_dict_key_type_set(key), key_type):
                    continue
                if _is_dynamic_dict_remove_key_marker(key):
                    if state is True or state is None:
                        state = None
                    continue
                if state is True:
                    state = None
                elif state is False and self._dict_item_value_may_match(value, value_value):
                    state = None
                continue
            if key != key_value.const_value:
                continue
            if self._dict_item_value_definitely_matches(value, value_value):
                state = True
            elif self._dict_item_value_may_match(value, value_value):
                state = None
            else:
                state = False
        return state

    def _dict_item_value_definitely_matches(self, value: AbstractValue, value_value: AbstractValue) -> bool:
        return (
            value.const_value is not UNKNOWN_CONST
            and value_value.const_value is not UNKNOWN_CONST
            and value.const_value == value_value.const_value
        )

    def _dict_item_value_may_match(self, value: AbstractValue, value_value: AbstractValue) -> bool:
        if value.const_value is not UNKNOWN_CONST and value_value.const_value is not UNKNOWN_CONST:
            return value.const_value == value_value.const_value
        if value_value.const_value is not UNKNOWN_CONST and value.const_value is UNKNOWN_CONST:
            return self._type_sets_may_overlap(value.type_set, value_value.type_set)
        if value_value.const_value is UNKNOWN_CONST:
            return self._type_sets_may_overlap(value.type_set, value_value.type_set)
        return False

    def _dynamic_tuple_pair_membership_parts(self, item: AbstractValue) -> tuple[AbstractValue, AbstractValue] | None:
        if item.const_value is not UNKNOWN_CONST or item.type_set.is_top or item.type_set.is_bottom:
            return None
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        matched = False
        for member in item.type_set.members:
            if member.kind != TypeKind.TUPLE or len(member.args) != 2:
                return None
            key_set = key_set.join(TypeSet.from_iterable(type_members_from_storage_type(member.args[0])), max_members=self.max_variant_members)
            value_set = value_set.join(TypeSet.from_iterable(type_members_from_storage_type(member.args[1])), max_members=self.max_variant_members)
            matched = True
        if not matched:
            return None
        return (
            AbstractValue.from_type_set(key_set, origin="dict items membership key"),
            AbstractValue.from_type_set(value_set, origin="dict items membership value"),
        )

    def _membership_item_type_set(self, container: AbstractValue, container_type: TypeKey) -> TypeSet | None:
        if container_type.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
        } and container_type.args:
            storage_element = self._single_container_element_storage(container, container_type.kind)
            if storage_element is not None:
                return TypeSet.from_iterable(type_members_from_storage_type(storage_element))
            return TypeSet.from_iterable(type_members_from_storage_type(container_type.args[0]))
        if self._is_ref_like_type(container_type):
            inner = AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(container_type.args[0])),
                origin="ref-like membership",
            )
            result = TypeSet.bottom()
            matched = False
            for inner_type in inner.type_set.members:
                item_set = self._membership_item_type_set(inner, inner_type)
                if item_set is None:
                    continue
                matched = True
                result = result.join(item_set, max_members=self.max_variant_members)
            return result if matched else None
        if container_type.kind == TypeKind.DICT_ITEMS and len(container_type.args) == 2:
            return TypeSet.of(TypeKey(TypeKind.TUPLE, args=(container_type.args[0], container_type.args[1])))
        if container_type.kind == TypeKind.DICT and len(container_type.args) == 2:
            key_type, _ = self._dict_receiver_key_value_types(container, container_type)
            return TypeSet.from_iterable(type_members_from_storage_type(key_type))
        if container_type.kind == TypeKind.TUPLE:
            return TypeSet.from_iterable(container_type.args) if container_type.args else TypeSet.bottom()
        if container_type == parse_type("str"):
            return TypeSet.of("str")
        if container_type == parse_type("range"):
            return TypeSet.of("int64")
        sequence_set = self._sequence_protocol_element_type_set(container, container_type)
        if sequence_set is not None:
            return sequence_set
        return self._iterator_protocol_element_type_set(container, container_type)

    def _infer_unaryop(self, op: str, operand: AbstractValue) -> AbstractValue:
        if op == "not":
            self._check_bool_like(operand, f"unary {op}")
            const_value = not operand.const_value if isinstance(operand.const_value, bool) else UNKNOWN_CONST
            return AbstractValue.of_type("bool", const_value=const_value, origin=f"unary {op}")
        if op in {"+", "-"}:
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid: list[TypeKey] = []
            result = AbstractValue.bottom()
            for member in operand.type_set.members:
                for operand_type in self._binop_candidate_types(member):
                    if self._primitive_supports_unary_operator(operand_type, op):
                        const_value = self._static_unary_const(op, operand, operand_type, str(operand_type))
                        result = result.join(
                            AbstractValue.of_type(operand_type, const_value=const_value, origin=f"unary {op}"),
                            max_members=self.max_variant_members,
                        )
                        continue
                    overloaded = self._infer_class_unary_overload(op, operand, operand_type)
                    if overloaded is None:
                        invalid.append(operand_type)
                    else:
                        result = result.join(overloaded, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(f"unary '{op}' is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        if op == "~":
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid: list[TypeKey] = []
            result = AbstractValue.bottom()
            for member in operand.type_set.members:
                for operand_type in self._binop_candidate_types(member):
                    if operand_type in _INTEGER_LIKE_PRIMITIVES:
                        const_value = self._static_unary_const(op, operand, operand_type, str(operand_type))
                        result = result.join(
                            AbstractValue.of_type(operand_type, const_value=const_value, origin=f"unary {op}"),
                            max_members=self.max_variant_members,
                        )
                        continue
                    overloaded = self._infer_class_unary_overload(op, operand, operand_type)
                    if overloaded is None:
                        invalid.append(operand_type)
                    else:
                        result = result.join(overloaded, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(f"unary '~' is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        raise TypeFlowError(f"unsupported unary operator '{op}'")

    def _infer_class_unary_overload(
        self,
        op: str,
        operand: AbstractValue,
        operand_type: TypeKey,
    ) -> AbstractValue | None:
        method_name = _unary_operator_method_name(op)
        if method_name is None:
            return None
        receiver = operand.with_type_set(TypeSet.of(operand_type), origin=f"unary {op} receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(operand_type):
            methods = self._lookup_methods(class_def, method_name)
            if not methods:
                continue
            for method in methods:
                narrowed = self._narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                value = self._solve_method_summary(class_def, method, narrowed[0], [])
                result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _static_binop_const(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
        resolved_type: str,
    ) -> object:
        resolved_key = parse_type(resolved_type)
        try:
            if op in {"==", "!=", "<", "<=", ">", ">="}:
                if op in {"==", "!="}:
                    compared = self._static_equality_result(left, left_type, right, right_type)
                    if compared is UNKNOWN_CONST:
                        return UNKNOWN_CONST
                    value = compared if op == "==" else not compared
                    return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
                if left_type.kind == TypeKind.TUPLE and right_type.kind == TypeKind.TUPLE:
                    value = self._static_tuple_ordering_result(op, left, left_type, right, right_type)
                    if value is not UNKNOWN_CONST:
                        return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
                if left.const_value is UNKNOWN_CONST or right.const_value is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                value = {
                    "<": left.const_value < right.const_value,
                    "<=": left.const_value <= right.const_value,
                    ">": left.const_value > right.const_value,
                    ">=": left.const_value >= right.const_value,
                }[op]
                return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
            if left.const_value is UNKNOWN_CONST or right.const_value is UNKNOWN_CONST:
                return UNKNOWN_CONST
            if op == "+" and left_type == parse_type("str") and right_type == parse_type("str"):
                if isinstance(left.const_value, str) and isinstance(right.const_value, str):
                    return left.const_value + right.const_value
                return UNKNOWN_CONST
            if resolved_key in _INTEGER_PRIMITIVES:
                if not self._is_static_int_const(left.const_value) or not self._is_static_int_const(right.const_value):
                    return UNKNOWN_CONST
                value = self._static_integer_binop_const(op, left.const_value, right.const_value)
                if value is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                return value if self._const_value_fits_type(value, resolved_key) else UNKNOWN_CONST
            if resolved_key in _FLOAT_PRIMITIVES:
                if not self._is_static_numeric_const(left.const_value) or not self._is_static_numeric_const(right.const_value):
                    return UNKNOWN_CONST
                if (
                    op == "/"
                    and right.const_value == 0
                    and left_type in _INTEGER_LIKE_PRIMITIVES
                    and right_type in _INTEGER_LIKE_PRIMITIVES
                ):
                    raise TypeFlowError("operator '/' division by zero")
                value = self._static_float_binop_const(op, left.const_value, right.const_value)
                return value if value is not UNKNOWN_CONST else UNKNOWN_CONST
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return UNKNOWN_CONST

    def _static_integer_binop_const(self, op: str, left: int, right: int) -> object:
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "//":
            if right == 0:
                raise TypeFlowError("operator '//' division by zero")
            return self._truncating_integer_division(left, right)
        if op == "%":
            if right == 0:
                raise TypeFlowError("operator '%' modulo by zero")
            return left - self._truncating_integer_division(left, right) * right
        if op == "**":
            if right < 0:
                return UNKNOWN_CONST
            return left**right
        if op == "&":
            return left & right
        if op == "|":
            return left | right
        if op == "^":
            return left ^ right
        if op == "<<":
            if right < 0:
                raise TypeFlowError("operator '<<' negative shift count")
            return left << right
        if op == ">>":
            if right < 0:
                raise TypeFlowError("operator '>>' negative shift count")
            return left >> right
        return UNKNOWN_CONST

    def _truncating_integer_division(self, left: int, right: int) -> int:
        quotient = abs(left) // abs(right)
        return -quotient if (left < 0) != (right < 0) else quotient

    def _static_float_binop_const(self, op: str, left: int | float, right: int | float) -> object:
        if op == "+":
            return float(left + right)
        if op == "-":
            return float(left - right)
        if op == "*":
            return float(left * right)
        if op == "/":
            return UNKNOWN_CONST if right == 0 else float(left / right)
        if op == "//":
            return UNKNOWN_CONST if right == 0 else float(math.trunc(left / right))
        if op == "**":
            return float(left**right)
        return UNKNOWN_CONST

    def _static_unary_const(self, op: str, operand: AbstractValue, operand_type: TypeKey, resolved_type: str) -> object:
        if operand.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        resolved_key = parse_type(resolved_type)
        try:
            if resolved_key == _BOOL_PRIMITIVE:
                if not isinstance(operand.const_value, bool):
                    return UNKNOWN_CONST
                if op == "+":
                    return operand.const_value
                if op == "~":
                    return not operand.const_value
                return UNKNOWN_CONST
            if resolved_key in _INTEGER_PRIMITIVES:
                if not self._is_static_int_const(operand.const_value):
                    return UNKNOWN_CONST
                if op == "+":
                    value = +operand.const_value
                elif op == "-":
                    value = -operand.const_value
                elif op == "abs":
                    value = abs(operand.const_value)
                elif op == "~":
                    value = ~operand.const_value
                else:
                    return UNKNOWN_CONST
                return value if self._const_value_fits_type(value, resolved_key) else UNKNOWN_CONST
            if resolved_key in _FLOAT_PRIMITIVES:
                if not self._is_static_numeric_const(operand.const_value) or op not in {"+", "-", "abs"}:
                    return UNKNOWN_CONST
                if op == "+":
                    value = +operand.const_value
                elif op == "-":
                    value = -operand.const_value
                else:
                    value = abs(operand.const_value)
                return float(value)
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return UNKNOWN_CONST

    def _static_tuple_ordering_result(
        self,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> object:
        left_entries = self._static_tuple_search_entries(left, left_type)
        right_entries = self._static_tuple_search_entries(right, right_type)
        if left_entries is None or right_entries is None or len(left_entries) != len(right_entries):
            return UNKNOWN_CONST
        for left_entry, right_entry in zip(left_entries, right_entries, strict=True):
            if left_entry.const_value is UNKNOWN_CONST or right_entry.const_value is UNKNOWN_CONST:
                return UNKNOWN_CONST
            try:
                if left_entry.const_value == right_entry.const_value:
                    continue
                return {
                    "<": left_entry.const_value < right_entry.const_value,
                    "<=": left_entry.const_value <= right_entry.const_value,
                    ">": left_entry.const_value > right_entry.const_value,
                    ">=": left_entry.const_value >= right_entry.const_value,
                }[op]
            except (ArithmeticError, OverflowError, TypeError, ValueError):
                return UNKNOWN_CONST
        return op in {"<=", ">="}

    def _static_equality_result(
        self,
        left: AbstractValue,
        left_type: TypeKey | None,
        right: AbstractValue,
        right_type: TypeKey | None,
    ) -> object:
        left_key = self._static_equality_key(left, left_type)
        if left_key is UNKNOWN_CONST:
            return UNKNOWN_CONST
        right_key = self._static_equality_key(right, right_type)
        if right_key is UNKNOWN_CONST:
            return UNKNOWN_CONST
        return left_key == right_key

    def _static_equality_key(self, value: AbstractValue, typ: TypeKey | None) -> object:
        if typ is None and value.type_set.is_singleton:
            typ = value.type_set.singleton
        if typ is None:
            return self._raw_const_equality_key(value.const_value)
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            entries = self._static_list_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            entry_keys = self._static_abstract_value_equality_keys(entries)
            if entry_keys is UNKNOWN_CONST:
                return UNKNOWN_CONST
            return (typ.kind.value, entry_keys)
        if typ.kind == TypeKind.SET:
            entries = self._static_list_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            entry_keys = self._static_abstract_value_equality_keys(entries)
            if entry_keys is UNKNOWN_CONST:
                return UNKNOWN_CONST
            return ("set", frozenset(entry_keys))
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            entries = self._static_dict_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            item_keys = []
            for key, item in entries:
                key_key = self._raw_const_equality_key(key)
                item_key = self._static_equality_key(item, None)
                if key_key is UNKNOWN_CONST or item_key is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                item_keys.append((key_key, item_key))
            return ("dict", frozenset(item_keys))
        if typ.kind == TypeKind.DICT_KEYS:
            entries = self._static_dict_view_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            key_keys = tuple(self._raw_const_equality_key(key) for key, _ in entries)
            if any(key is UNKNOWN_CONST for key in key_keys):
                return UNKNOWN_CONST
            return ("dict_keys", frozenset(key_keys))
        if typ.kind == TypeKind.DICT_ITEMS:
            entries = self._static_dict_view_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            item_keys = []
            for key, item in entries:
                key_key = self._raw_const_equality_key(key)
                item_key = self._static_equality_key(item, None)
                if key_key is UNKNOWN_CONST or item_key is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                item_keys.append((key_key, item_key))
            return ("dict_items", frozenset(item_keys))
        if typ.kind == TypeKind.DICT_VALUES:
            return UNKNOWN_CONST
        if typ.kind == TypeKind.TUPLE:
            entries = self._static_tuple_entries(value)
            if entries is not None:
                entry_keys = self._static_abstract_value_equality_keys(entries)
                if entry_keys is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                return ("tuple", entry_keys)
            runtime_const = self._tuple_runtime_const(value)
            return self._raw_const_equality_key(runtime_const)
        return self._raw_const_equality_key(value.const_value)

    def _static_abstract_value_equality_keys(self, values: tuple[AbstractValue, ...]) -> object:
        keys = tuple(self._static_equality_key(value, None) for value in values)
        if any(key is UNKNOWN_CONST for key in keys):
            return UNKNOWN_CONST
        return keys

    def _raw_const_equality_key(self, value: object) -> object:
        if value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if isinstance(value, tuple):
            item_keys = tuple(self._raw_const_equality_key(item) for item in value)
            if any(key is UNKNOWN_CONST for key in item_keys):
                return UNKNOWN_CONST
            return ("tuple", item_keys)
        if isinstance(value, (str, int, float, bool, type(None))):
            return ("const", type(value).__name__, value)
        return UNKNOWN_CONST

    def _is_static_int_const(self, value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool)

    def _is_static_numeric_const(self, value: object) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def _const_value_fits_type(self, value: object, typ: TypeKey) -> bool:
        if typ in _INTEGER_PRIMITIVES:
            return self._is_static_int_const(value) and self._integer_literal_fits_primitive(value, typ)
        if typ in _FLOAT_PRIMITIVES:
            return self._is_static_numeric_const(value)
        if typ == parse_type("bool"):
            return isinstance(value, bool)
        if typ == parse_type("str"):
            return isinstance(value, str)
        return True

    def _binop_result_type(self, op: str, left_type: TypeKey, right_type: TypeKey) -> str | None:
        int64 = parse_type("int64")
        string = parse_type("str")
        if op in {"+", "-", "*", "/", "//", "%", "**"}:
            numeric = self._numeric_binop_result_type(op, left_type, right_type)
            if numeric is not None:
                return numeric
        if op in {"&", "|", "^"} and left_type in _INTEGER_LIKE_PRIMITIVES and right_type in _INTEGER_LIKE_PRIMITIVES:
            if left_type == _BOOL_PRIMITIVE and right_type == _BOOL_PRIMITIVE:
                return "bool"
            return self._promote_integer_primitive(left_type, right_type)
        if op in {"<<", ">>"} and left_type in _INTEGER_LIKE_PRIMITIVES and right_type in _INTEGER_LIKE_PRIMITIVES:
            return str(left_type)
        if op == "-" and left_type.kind == TypeKind.REF and right_type.kind == TypeKind.REF and left_type.args == right_type.args:
            return "int64"
        if op in {"+", "-"} and left_type.kind == TypeKind.REF and left_type.args and right_type == int64:
            return str(left_type)
        if op == "+" and left_type == string and right_type == string:
            return "str"
        if op in {"and", "or"} and left_type == parse_type("bool") and right_type == parse_type("bool"):
            return "bool"
        if op in {"==", "!=", "<", "<=", ">", ">="} and self._types_support_comparison(op, left_type, right_type):
            return "bool"
        return None

    def _types_support_comparison(self, op: str, left_type: TypeKey, right_type: TypeKey) -> bool:
        if op in {"==", "!="}:
            if left_type.kind == TypeKind.TYPE_OBJECT and right_type.kind == TypeKind.TYPE_OBJECT:
                return True
            if left_type == right_type:
                return True
            return left_type == parse_type("NoneType") or right_type == parse_type("NoneType")
        if left_type.kind == TypeKind.TUPLE or right_type.kind == TypeKind.TUPLE:
            if left_type.kind != TypeKind.TUPLE or right_type.kind != TypeKind.TUPLE:
                return False
            if len(left_type.args) != len(right_type.args):
                return False
            return all(self._types_support_comparison(op, left, right) for left, right in zip(left_type.args, right_type.args, strict=True))
        ordered_primitives = {*_INTEGER_PRIMITIVES, *_FLOAT_PRIMITIVES, parse_type("str")}
        if left_type == right_type and left_type in ordered_primitives:
            return True
        return self._primitive_is_numeric(left_type) and self._primitive_is_numeric(right_type)

    def _primitive_is_numeric(self, typ: TypeKey) -> bool:
        return typ in _INTEGER_LIKE_PRIMITIVES or typ in _FLOAT_PRIMITIVES

    def _numeric_binop_result_type(self, op: str, left_type: TypeKey, right_type: TypeKey) -> str | None:
        if op == "%":
            return self._modulo_result_type(left_type, right_type)
        if left_type in _FLOAT_PRIMITIVES or right_type in _FLOAT_PRIMITIVES:
            if op not in {"+", "-", "*", "/", "//", "**"}:
                return None
            if not self._primitive_is_numeric(left_type) or not self._primitive_is_numeric(right_type):
                return None
            return self._promote_float_primitive(left_type, right_type)
        if left_type in _INTEGER_LIKE_PRIMITIVES and right_type in _INTEGER_LIKE_PRIMITIVES:
            if op == "/":
                return "float64"
            return self._promote_integer_primitive(left_type, right_type)
        return None

    def _modulo_result_type(self, left_type: TypeKey, right_type: TypeKey) -> str | None:
        if left_type not in _INTEGER_PRIMITIVES or right_type not in _INTEGER_PRIMITIVES:
            return None
        left_signed, left_bits = self._integer_primitive_shape(left_type)
        right_signed, right_bits = self._integer_primitive_shape(right_type)
        if left_signed != right_signed:
            return None
        prefix = "int" if left_signed else "uint"
        return f"{prefix}{max(left_bits, right_bits)}"

    def _promote_float_primitive(self, left_type: TypeKey, right_type: TypeKey) -> str:
        if left_type == parse_type("float64") or right_type == parse_type("float64"):
            return "float64"
        return "float32"

    def _promote_integer_primitive(self, left_type: TypeKey, right_type: TypeKey) -> str:
        if left_type == _BOOL_PRIMITIVE and right_type == _BOOL_PRIMITIVE:
            return "int8"
        if left_type == _BOOL_PRIMITIVE:
            return str(right_type)
        if right_type == _BOOL_PRIMITIVE:
            return str(left_type)
        left_signed, left_bits = self._integer_primitive_shape(left_type)
        right_signed, right_bits = self._integer_primitive_shape(right_type)
        if left_signed == right_signed:
            prefix = "int" if left_signed else "uint"
            return f"{prefix}{max(left_bits, right_bits)}"
        return f"int{max(left_bits, right_bits)}"

    def _integer_primitive_shape(self, typ: TypeKey) -> tuple[bool, int]:
        if typ.name is None:
            raise TypeFlowError(f"invalid integer primitive {typ}")
        signed = typ.name.startswith("int")
        bits = int(typ.name[3:] if signed else typ.name[4:])
        return signed, bits

    def _next_integer_width(self, bits: int) -> int:
        for width in (8, 16, 32, 64):
            if bits <= width:
                return width
        return 64

    def _integer_literal_fits_primitive(self, value: int, typ: TypeKey) -> bool:
        if typ not in _INTEGER_PRIMITIVES:
            return False
        if typ.name is None:
            return False
        signed, bits = self._integer_primitive_shape(typ)
        if signed:
            return -(2 ** (bits - 1)) <= value <= 2 ** (bits - 1) - 1
        return 0 <= value <= 2 ** bits - 1

    def _check_bool_like(self, value: AbstractValue, context: str) -> None:
        if value.type_set.is_top:
            return
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if member == parse_type("bool"):
                continue
            bool_result = self._infer_class_bool_overload(value, member)
            if bool_result is None:
                invalid.append(member)
                continue
            if not self._type_set_assignable_to(bool_result.type_set, "bool"):
                raise TypeFlowError(
                    f"{context} method '__bool__' must return bool, got {bool_result.type_set.to_storage_type()}"
                )
        if invalid:
            raise TypeFlowError(f"{context} expects bool, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _static_bool_like_value_truth(self, value: AbstractValue) -> bool | None:
        if isinstance(value.const_value, bool):
            return value.const_value
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        truths: set[bool] = set()
        for member in value.type_set.members:
            if member == parse_type("bool"):
                return None
            bool_result = self._infer_class_bool_overload(value, member)
            if bool_result is None or not isinstance(bool_result.const_value, bool):
                return None
            truths.add(bool_result.const_value)
        return next(iter(truths)) if len(truths) == 1 else None

    def _value_is_none(self, value: AbstractValue) -> bool:
        return value.type_set == TypeSet.of("NoneType") and value.const_value is None

    def _value_is_bool_storage(self, value: AbstractValue) -> bool:
        return not value.type_set.is_top and self._type_set_assignable_to(value.type_set, "bool")

    def _list_sort_key_reverse_args(
        self,
        args: list[AbstractValue],
    ) -> tuple[AbstractValue | None, AbstractValue | None]:
        if not args:
            return None, None
        if len(args) == 1:
            arg = args[0]
            if self._value_is_none(arg):
                return None, None
            if self._value_is_bool_storage(arg):
                return None, arg
            return arg, None
        if len(args) == 2:
            key = None if self._value_is_none(args[0]) else args[0]
            return key, args[1]
        raise TypeFlowError("list.sort expects key and/or reverse")

    def _sorted_key_reverse_args(
        self,
        args: list[AbstractValue],
    ) -> tuple[AbstractValue, AbstractValue | None, AbstractValue | None]:
        if not args:
            raise TypeFlowError("sorted(...) expects 1 or 2 arguments")
        if len(args) == 1:
            return args[0], None, None
        if len(args) == 2:
            if self._value_is_none(args[1]):
                return args[0], None, None
            if self._value_is_bool_storage(args[1]):
                return args[0], None, args[1]
            return args[0], args[1], None
        if len(args) == 3:
            key = None if self._value_is_none(args[1]) else args[1]
            return args[0], key, args[2]
        raise TypeFlowError("sorted(...) expects iterable, key, and/or reverse")

    def _check_numeric_like(self, value: AbstractValue, context: str) -> None:
        if value.type_set.is_top:
            return
        invalid = [
            member
            for member in value.type_set.members
            if not self._primitive_is_numeric(member)
        ]
        if invalid:
            raise TypeFlowError(f"{context} expects numeric, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _infer_class_bool_overload(self, value: AbstractValue, value_type: TypeKey) -> AbstractValue | None:
        receiver = value.with_type_set(TypeSet.of(value_type), origin="bool-like receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(value_type):
            methods = self._lookup_methods(class_def, "__bool__")
            if not methods:
                continue
            for method in methods:
                narrowed = self._narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                value = self._solve_method_summary(class_def, method, narrowed[0], [])
                result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _builtin_method_keyword_signature(self, receiver: AbstractValue, name: str) -> tuple[tuple[str, ...], int] | None:
        signatures: set[tuple[tuple[str, ...], int]] = set()
        for typ in receiver.type_set.members:
            signature = self._builtin_method_keyword_signature_for_type(typ, name)
            if signature is None:
                return None
            signatures.add(signature)
        if len(signatures) != 1:
            return None
        return next(iter(signatures))

    def _builtin_method_keyword_signature_for_type(self, typ: TypeKey, name: str) -> tuple[tuple[str, ...], int] | None:
        if typ.kind == TypeKind.TYPE_OBJECT and typ.args and self._dict_type_object_has_builtin_method(typ.args[0], name):
            return ("iterable", "value"), 1
        if name == "contains" and (
            typ == parse_type("range")
            or typ == parse_type("str")
            or typ.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.DICT,
                TypeKind.SET,
                TypeKind.TUPLE,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
            }
        ):
            return ("value",), 1
        if name == "copy" and typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.DICT, TypeKind.SET}:
            return (), 0
        if typ == parse_type("str"):
            if name in {
                "__str__",
                "codepoint_len",
                "grapheme_len",
                "lower",
                "upper",
                "casefold",
                "capitalize",
                "title",
                "swapcase",
                *_STR_PREDICATE_METHODS,
            }:
                return (), 0
            if name in {"startswith", "endswith"}:
                return (("prefix" if name == "startswith" else "suffix", "start", "end"), 1)
            if name in {"find", "rfind", "index", "rindex", "count"}:
                return ("sub", "start", "end"), 1
            if name == "replace":
                return ("old", "new", "count"), 2
            if name in {"center", "ljust", "rjust"}:
                return ("width", "fillchar"), 1
            if name == "zfill":
                return ("width",), 1
            if name == "expandtabs":
                return ("tabsize",), 0
            if name in {"strip", "lstrip", "rstrip"}:
                return ("chars",), 0
            if name in {"removeprefix", "removesuffix"}:
                return ("prefix" if name == "removeprefix" else "suffix",), 1
            if name in {"split", "rsplit"}:
                return ("sep", "maxsplit"), 0
            if name == "splitlines":
                return ("keepends",), 0
            if name in {"partition", "rpartition"}:
                return ("sep",), 1
            if name == "join":
                return ("iterable",), 1
            if name in {"byte_at", "codepoint_at"}:
                return ("index",), 1
            if name == "byte_slice":
                return ("start", "stop"), 2
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            if name == "append":
                return ("value",), 1
            if name == "extend":
                return ("iterable",), 1
            if name == "insert":
                return ("index", "value"), 2
            if name == "remove":
                return ("value",), 1
            if name == "pop":
                return ("index",), 0
            if name == "index":
                return ("value", "start", "end"), 1
            if name == "count":
                return ("value",), 1
            if name == "sort":
                return ("key", "reverse"), 0
            if name in {"reverse", "clear"}:
                return (), 0
        if typ.kind == TypeKind.TUPLE and name == "index":
            return ("value", "start", "end"), 1
        if typ.kind == TypeKind.TUPLE and name == "count":
            return ("value",), 1
        if typ.kind == TypeKind.ARRAY and name == "index":
            return ("value", "start", "end"), 1
        if typ.kind == TypeKind.ARRAY and name == "count":
            return ("value",), 1
        if typ == parse_type("range") and name in {"index", "count"}:
            return ("value",), 1
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            if name == "get":
                return ("key", "default"), 1
            if name == "update":
                return ("source",), 0
            if name == "pop":
                return ("key", "default"), 1
            if name == "setdefault":
                return ("key", "default"), 1
            if name == "remove":
                return ("key",), 1
            if name in {"popitem", "keys", "values", "items", "clear"}:
                return (), 0
        if typ.kind == TypeKind.SET and typ.args:
            if name in {"add", "remove", "discard"}:
                return ("value",), 1
            if name in {"update", "intersection_update", "difference_update", "union", "intersection", "difference"}:
                return ("iterable",), 0
            if name in {"symmetric_difference_update", "symmetric_difference", "issubset", "issuperset", "isdisjoint"}:
                return ("iterable",), 1
            if name in {"pop", "clear"}:
                return (), 0
        return None

    def _normalize_builtin_method_kwargs(
        self,
        method_name: str,
        receiver: AbstractValue,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue] | None:
        if not kwargs:
            return positional
        if method_name == "update" and self._receiver_has_only_dict_types(receiver):
            return self._normalize_dict_update_method_kwargs(receiver, positional, kwargs)
        if method_name == "sort" and self._receiver_has_only_list_types(receiver):
            return self._normalize_list_sort_method_kwargs(positional, kwargs)
        signature = self._builtin_method_keyword_signature(receiver, method_name)
        if signature is None:
            return None
        names, required_count = signature
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{method_name} does not accept dynamic **kwargs")
        if len(positional) > len(names):
            return [*positional]
        ordered: list[AbstractValue | None] = [None] * len(names)
        for index, value in enumerate(positional):
            ordered[index] = value
        name_to_index = {name: index for index, name in enumerate(names)}
        for name, value in kwargs:
            index = name_to_index.get(name)
            if index is None:
                raise TypeFlowError(f"{method_name} does not accept keyword argument '{name}'")
            if ordered[index] is not None:
                raise TypeFlowError(f"{method_name} got multiple values for argument '{name}'")
            ordered[index] = value
        for index, value in enumerate(ordered[:required_count]):
            if value is None:
                raise TypeFlowError(f"{method_name} missing required argument '{names[index]}'")
        last_value_index = -1
        for index, value in enumerate(ordered):
            if value is not None:
                last_value_index = index
        for index, value in enumerate(ordered[:last_value_index]):
            if value is None:
                raise TypeFlowError(f"{method_name} missing argument '{names[index]}' before later keyword")
        return [value for value in ordered[: last_value_index + 1] if value is not None]

    def _normalize_builtin_method_expr_kwargs(
        self,
        method_name: str,
        receiver: AbstractValue,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr] | None:
        if not kwargs:
            return list(positional)
        if method_name == "update" and self._receiver_has_only_dict_types(receiver):
            return self._normalize_dict_update_method_expr_kwargs(receiver, positional, kwargs)
        if method_name == "sort" and self._receiver_has_only_list_types(receiver):
            return self._normalize_list_sort_method_expr_kwargs(positional, kwargs)
        signature = self._builtin_method_keyword_signature(receiver, method_name)
        if signature is None:
            return None
        names, required_count = signature
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{method_name} does not accept dynamic **kwargs")
        if len(positional) > len(names):
            return [*positional]
        ordered: list[Expr | None] = [None] * len(names)
        for index, value in enumerate(positional):
            ordered[index] = value
        name_to_index = {name: index for index, name in enumerate(names)}
        for name, value in kwargs:
            index = name_to_index.get(name)
            if index is None:
                raise TypeFlowError(f"{method_name} does not accept keyword argument '{name}'")
            if ordered[index] is not None:
                raise TypeFlowError(f"{method_name} got multiple values for argument '{name}'")
            ordered[index] = value
        for index, value in enumerate(ordered[:required_count]):
            if value is None:
                raise TypeFlowError(f"{method_name} missing required argument '{names[index]}'")
        last_value_index = -1
        for index, value in enumerate(ordered):
            if value is not None:
                last_value_index = index
        for index, value in enumerate(ordered[:last_value_index]):
            if value is None:
                raise TypeFlowError(f"{method_name} missing argument '{names[index]}' before later keyword")
        return [value for value in ordered[: last_value_index + 1] if value is not None]

    def _receiver_has_only_dict_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(member.kind == TypeKind.DICT and len(member.args) == 2 for member in receiver.type_set.members)

    def _receiver_has_only_str_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(member == parse_type("str") for member in receiver.type_set.members)

    def _receiver_has_only_list_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(member.kind == TypeKind.LIST and member.args for member in receiver.type_set.members)

    def _receiver_has_only_set_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(member.kind == TypeKind.SET and member.args for member in receiver.type_set.members)

    def _normalize_list_sort_method_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sort does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(f"sort does not accept keyword argument layout with {len(positional)} positional arguments")
        values: dict[str, AbstractValue] = {}
        for name, value in kwargs:
            if name not in {"key", "reverse"}:
                raise TypeFlowError(f"sort does not accept keyword argument '{name}'")
            if name in values:
                raise TypeFlowError(f"sort got multiple values for argument '{name}'")
            values[name] = value
        if positional and "key" in values:
            raise TypeFlowError("sort got multiple values for argument 'key'")
        key = positional[0] if positional else values.get("key")
        reverse = values.get("reverse")
        if reverse is None:
            return [] if key is None else [key]
        if key is None:
            key = AbstractValue.of_type("NoneType", const_value=None, origin="list.sort default key")
        return [key, reverse]
