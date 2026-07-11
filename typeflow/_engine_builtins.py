"""内建调用、方法效果与静态容器事实。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    ClassDef,
    Deref,
    DictLiteral,
    Expr,
    FieldAccess,
    FunctionDef,
    FunctionKey,
    IndexAccess,
    Iterable,
    LazyIteratorEffect,
    Literal,
    MethodCall,
    Name,
    NewObject,
    Sequence,
    SliceExpr,
    TypeEnv,
    TypeFlowError,
    TypeKey,
    TypeKind,
    TypeSet,
    UNKNOWN_CONST,
    _BOOL_PRIMITIVE,
    _DYNAMIC_KWARGS_NAME,
    _DYNAMIC_SLICE_BOUND,
    _FLOAT_PRIMITIVES,
    _INTEGER_LIKE_PRIMITIVES,
    _INTEGER_PRIMITIVES,
    _MIN_MAX_DEFAULT_MARKER,
    _MIN_MAX_KEY_MARKER,
    _PRINT_END_MARKER,
    _PRINT_SEP_MARKER,
    _STATIC_SEARCH_MISSING,
    _STR_PREDICATE_METHODS,
    _WIDENED_ALLOC_GENERATION,
    _ZIP_STRICT_MARKER,
    _dynamic_dict_key_marker,
    _dynamic_dict_key_type_set,
    _dynamic_dict_marker_static_key,
    _dynamic_dict_remove_key_marker,
    _is_dynamic_dict_key_marker,
    _is_dynamic_dict_remove_key_marker,
    _is_static_dict_key,
    _join_static_set_entries,
    _normalize_static_dict_entries,
    _operator_method_binary_op,
    _operator_method_reflected_binary_op,
    _operator_method_unary_op,
    literal_type,
    parse_type,
    replace,
    type_members_from_storage_type,
)


class _BuiltinInferenceMixin:
    """内建调用、方法效果与静态容器事实。"""

    def _normalize_list_sort_method_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sort does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(f"sort does not accept keyword argument layout with {len(positional)} positional arguments")
        values: dict[str, Expr] = {}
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
        return [key if key is not None else Literal(None), reverse]

    def _normalize_dict_update_method_kwargs(
        self,
        receiver: AbstractValue,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if len(positional) > 1:
            return [*positional]
        if len(kwargs) == 1 and kwargs[0][0] == "source" and not positional:
            return [kwargs[0][1]]
        result = [*positional]
        static_items: list[tuple[str, AbstractValue]] = []
        for name, value in kwargs:
            if name == _DYNAMIC_KWARGS_NAME:
                result.append(self._dict_update_dynamic_kwargs_source(value))
            else:
                static_items.append((name, value))
        if static_items:
            result.append(self._dict_update_static_kwargs_source(static_items))
        return result

    def _normalize_dict_update_method_expr_kwargs(
        self,
        receiver: AbstractValue,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if len(positional) > 1:
            return [*positional]
        if len(kwargs) == 1 and kwargs[0][0] == "source" and not positional:
            return [kwargs[0][1]]
        result = [*positional]
        static_items: list[tuple[str, Expr]] = []
        for name, value in kwargs:
            if name == _DYNAMIC_KWARGS_NAME:
                result.append(value)
            else:
                static_items.append((name, value))
        if static_items:
            result.append(DictLiteral(tuple((Literal(name), value) for name, value in static_items)))
        return result

    def _dict_update_static_kwargs_source(self, items: Sequence[tuple[str, AbstractValue]]) -> AbstractValue:
        value_set = TypeSet.bottom()
        values: list[AbstractValue] = []
        for _, value in items:
            value_set = value_set.join(value.type_set, max_members=self.max_variant_members)
            values.append(value)
        value_type = value_set.to_storage_type() if values else "NoneType"
        return AbstractValue.of_type(
            f"dict[str, {value_type}]",
            const_value=tuple(items),
            local_ref_targets=self._values_local_ref_targets(values),
            contained_object_ids=self._values_contained_object_ids(values),
            origin="dict.update keyword arguments",
        )

    def _dict_update_dynamic_kwargs_source(self, value: AbstractValue) -> AbstractValue:
        value_type = value.storage_type or value.type_set.to_storage_type()
        return AbstractValue.of_type(
            f"dict[str, {value_type}]",
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.object_ids | value.contained_object_ids,
            origin="dict.update dynamic keyword arguments",
        )

    def _infer_builtin_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        if not receiver.type_set.members:
            return None
        type_object_builtin = self._infer_builtin_type_object_method(name, receiver, args, call_expr)
        if type_object_builtin is not None:
            return type_object_builtin
        if name == "__str__":
            return self._infer_dunder_str_method(receiver, args)
        primitive_operator_method = self._infer_primitive_operator_method(name, receiver, args)
        if primitive_operator_method is not None:
            return primitive_operator_method
        if name == "copy":
            if args:
                raise TypeFlowError("copy expects 0 arguments")
            result = AbstractValue.bottom()
            handled = False
            for typ in receiver.type_set.members:
                if typ.kind not in {TypeKind.LIST, TypeKind.ILIST, TypeKind.DICT, TypeKind.SET}:
                    return None
                handled = True
                result_type = self._container_copy_result_type(receiver, typ)
                result_kind = TypeKind.LIST if typ.kind == TypeKind.ILIST else typ.kind
                object_ids = (self._container_site_id(call_expr, result_kind.value),) if call_expr is not None else ()
                const_value = UNKNOWN_CONST
                if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET}:
                    entries = self._static_list_entries(receiver)
                    prefix = self._static_list_prefix_entries(receiver) if typ.kind == TypeKind.LIST else None
                    if entries is not None:
                        const_value = entries
                    elif prefix is not None:
                        const_value = self._list_prefix_const_preserving_tail(receiver, prefix)
                elif typ.kind == TypeKind.DICT:
                    entries = self._static_dict_entries(receiver)
                    if entries is not None:
                        const_value = entries
                result = result.join(
                    AbstractValue.of_type(
                        str(result_type),
                        object_ids=object_ids,
                        local_ref_targets=receiver.local_ref_targets,
                        contained_object_ids=receiver.contained_object_ids,
                        const_value=const_value,
                        origin=f"{typ.kind.value}.copy",
                    ),
                    max_members=self.max_variant_members,
                )
            if handled:
                return result
        if name in {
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
        } and all(typ == parse_type("str") for typ in receiver.type_set.members):
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ != parse_type("str"):
                    return None
                result = result.join(
                    self._infer_str_method(name, receiver, args, call_expr),
                    max_members=self.max_variant_members,
                )
            return result
        if name in {"append", "extend", "insert"}:
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.LIST or not typ.args:
                    return None
                element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                if name == "append":
                    if len(args) != 1:
                        raise TypeFlowError("list.append expects 1 argument")
                    if not self._value_assignable_to_storage(args[0], element_type):
                        raise TypeFlowError(f"list.append cannot accept {args[0].type_set.to_storage_type()} for list element type {typ.args[0]}")
                elif name == "extend":
                    if len(args) != 1:
                        raise TypeFlowError("list.extend expects 1 argument")
                    if not self._iterable_value_assignable_to_storage(args[0], element_type):
                        element_set = self._iter_element_type_set(args[0])
                        element_storage = self._iter_element_storage_type(args[0], element_set)
                        raise TypeFlowError(f"list.extend cannot accept element type {element_storage} for list element type {typ.args[0]}")
                elif name == "insert":
                    if len(args) != 2:
                        raise TypeFlowError("list.insert expects 2 arguments")
                    self._check_int_index(args[0], "list.insert")
                    if not self._value_assignable_to_storage(args[1], element_type):
                        raise TypeFlowError(f"list.insert cannot accept {args[1].type_set.to_storage_type()} for list element type {typ.args[0]}")
            return AbstractValue.of_type("NoneType", origin=f"list.{name}")
        if name in {"index", "count"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ == parse_type("str"):
                    result = result.join(
                        self._infer_str_method(name, receiver, args, call_expr),
                        max_members=self.max_variant_members,
                    )
                    continue
                if typ == parse_type("range"):
                    if len(args) != 1:
                        raise TypeFlowError(f"range.{name} expects 1 argument")
                    if not self._type_set_assignable_to(args[0].type_set, "int64"):
                        raise TypeFlowError(f"range.{name} cannot accept {args[0].type_set.to_storage_type()} for range value")
                    const_result = self._static_range_search_result(name, receiver, args[0])
                    if const_result is _STATIC_SEARCH_MISSING:
                        raise TypeFlowError(self._static_sequence_missing_search_message("range", args[0]))
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"range.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("int64", origin=f"range.{name}"), max_members=self.max_variant_members)
                    continue
                if typ.kind == TypeKind.TUPLE:
                    if name == "count" and len(args) != 1:
                        raise TypeFlowError("tuple.count expects 1 argument")
                    if name == "index" and len(args) not in {1, 2, 3}:
                        raise TypeFlowError("tuple.index expects 1 to 3 arguments")
                    element_set = TypeSet.from_iterable(typ.args) if typ.args else TypeSet.bottom()
                    if typ.args and not self._type_sets_may_overlap(args[0].type_set, element_set):
                        raise TypeFlowError(
                            f"tuple.{name} cannot accept {args[0].type_set.to_storage_type()} for tuple element type {element_set.to_storage_type()}"
                        )
                    bounds: tuple[int, ...] | None = ()
                    if name == "index" and len(args) > 1:
                        self._check_optional_str_bounds(args[1:], "tuple.index")
                        bounds = self._static_str_bounds(args[1:])
                    const_result = (
                        self._static_sequence_search_result(name, self._static_tuple_search_entries(receiver, typ), args[0], bounds or ())
                        if bounds is not None
                        else None
                    )
                    if const_result is _STATIC_SEARCH_MISSING:
                        raise TypeFlowError(self._static_sequence_missing_search_message("tuple", args[0]))
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"tuple.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("int64", origin=f"tuple.{name}"), max_members=self.max_variant_members)
                    continue
                if typ.kind == TypeKind.ARRAY and typ.args:
                    if name == "count" and len(args) != 1:
                        raise TypeFlowError("array.count expects 1 argument")
                    if name == "index" and len(args) not in {1, 2, 3}:
                        raise TypeFlowError("array.index expects 1 to 3 arguments")
                    element_type = str(typ.args[0])
                    if not self._type_set_assignable_to(args[0].type_set, element_type):
                        raise TypeFlowError(f"array.{name} cannot accept {args[0].type_set.to_storage_type()} for array element type {element_type}")
                    bounds: tuple[int, ...] | None = ()
                    if name == "index" and len(args) > 1:
                        self._check_optional_str_bounds(args[1:], "array.index")
                        bounds = self._static_str_bounds(args[1:])
                    const_result = (
                        self._static_sequence_search_result(name, self._static_list_entries(receiver), args[0], bounds or ())
                        if bounds is not None
                        else None
                    )
                    if const_result is _STATIC_SEARCH_MISSING:
                        raise TypeFlowError(self._static_sequence_missing_search_message("array", args[0]))
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"array.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("int64", origin=f"array.{name}"), max_members=self.max_variant_members)
                    continue
                if typ.kind not in {TypeKind.LIST, TypeKind.ILIST} or not typ.args:
                    return None
                if name == "count" and len(args) != 1:
                    raise TypeFlowError("list.count expects 1 argument")
                if name == "index" and len(args) not in {1, 2, 3}:
                    raise TypeFlowError("list.index expects 1 to 3 arguments")
                element_type = self._single_container_element_storage(receiver, typ.kind) or str(typ.args[0])
                if not self._type_set_assignable_to(args[0].type_set, element_type):
                    raise TypeFlowError(f"list.{name} cannot accept {args[0].type_set.to_storage_type()} for list element type {element_type}")
                bounds: tuple[int, ...] | None = ()
                if name == "index" and len(args) > 1:
                    self._check_optional_str_bounds(args[1:], "list.index")
                    bounds = self._static_str_bounds(args[1:])
                const_result = self._static_list_search_result(name, receiver, args[0], bounds or ()) if bounds is not None else None
                if const_result is _STATIC_SEARCH_MISSING:
                    raise TypeFlowError(self._static_sequence_missing_search_message("list", args[0]))
                if const_result is not None:
                    result = result.join(AbstractValue.of_type("int64", const_value=const_result, origin=f"list.{name}"), max_members=self.max_variant_members)
                else:
                    result = result.join(AbstractValue.of_type("int64", origin=f"list.{name}"), max_members=self.max_variant_members)
            return result
        if name == "pop":
            result = AbstractValue.bottom()
            handled = False
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args:
                    handled = True
                    if len(args) > 1:
                        raise TypeFlowError("list.pop expects 0 or 1 argument")
                    element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                    value = self._static_list_pop_value(receiver, args, element_type)
                    result = result.join(value, max_members=self.max_variant_members)
                elif typ.kind == TypeKind.SET and typ.args:
                    handled = True
                    if args:
                        raise TypeFlowError("set.pop expects 0 arguments")
                    element_type = self._single_container_element_storage(receiver, TypeKind.SET) or str(typ.args[0])
                    value = self._static_set_pop_value(receiver, element_type)
                    result = result.join(value, max_members=self.max_variant_members)
                elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                    continue
                else:
                    return None
            if handled:
                return result.with_type_set(result.type_set, origin="pop")
        if name in {"get", "update", "pop", "popitem", "setdefault"} and any(typ.kind == TypeKind.DICT for typ in receiver.type_set.members):
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                key_type_key, value_type_key = self._dict_receiver_key_value_types(receiver, typ)
                key_type = str(key_type_key)
                value_type = str(value_type_key)
                if name == "get":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.get expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.get cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.get"), max_members=self.max_variant_members)
                    else:
                        dict_entries = self._static_dict_entries(receiver)
                        present = self._static_dict_key_present(receiver, args[0]) if dict_entries is not None else None
                        if dict_entries is not None and (
                            present is False or self._static_dict_dynamic_key_cannot_match(dict_entries, args[0])
                        ):
                            fallback = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", origin="dict.get")
                            result = result.join(fallback.with_type_set(fallback.type_set, origin="dict.get"), max_members=self.max_variant_members)
                        else:
                            possible = self._dict_possible_read_value(receiver, value_type, "dict.get", args[0])
                            result = result.join(possible, max_members=self.max_variant_members)
                            if present is not True:
                                if len(args) == 2:
                                    result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.get"), max_members=self.max_variant_members)
                                else:
                                    result = result.join(AbstractValue.of_type("NoneType", origin="dict.get"), max_members=self.max_variant_members)
                elif name == "pop":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.pop expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.pop cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.pop"), max_members=self.max_variant_members)
                    else:
                        dict_entries = self._static_dict_entries(receiver)
                        present = self._static_dict_key_present(receiver, args[0]) if dict_entries is not None else None
                        if dict_entries is not None and (
                            present is False or self._static_dict_dynamic_key_cannot_match(dict_entries, args[0])
                        ):
                            if len(args) == 2:
                                result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.pop"), max_members=self.max_variant_members)
                            else:
                                if _is_static_dict_key(args[0].const_value):
                                    raise TypeFlowError(f"dict.pop missing static key {args[0].const_value!r}")
                                raise TypeFlowError(f"dict.pop missing key type {args[0].type_set.to_storage_type()} in static dict")
                        else:
                            possible = self._dict_possible_read_value(receiver, value_type, "dict.pop", args[0])
                            result = result.join(possible, max_members=self.max_variant_members)
                            if len(args) == 2 and present is not True:
                                result = result.join(args[1].with_type_set(args[1].type_set, origin="dict.pop"), max_members=self.max_variant_members)
                elif name == "popitem":
                    if args:
                        raise TypeFlowError("dict.popitem expects 0 arguments")
                    result = result.join(
                        self._static_dict_popitem_value(receiver, key_type, value_type),
                        max_members=self.max_variant_members,
                    )
                elif name == "setdefault":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.setdefault expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.setdefault cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    default = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", const_value=None, origin="dict.setdefault default")
                    if not self._type_set_assignable_to(default.type_set, value_type):
                        raise TypeFlowError(f"dict.setdefault cannot accept default type {default.type_set.to_storage_type()} for dict value type {value_type_key}")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(precise.with_type_set(precise.type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                    else:
                        dict_entries = self._static_dict_entries(receiver)
                        present = self._static_dict_key_present(receiver, args[0]) if dict_entries is not None else None
                        if dict_entries is not None and (
                            present is False or self._static_dict_dynamic_key_cannot_match(dict_entries, args[0])
                        ):
                            result = result.join(default.with_type_set(default.type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                        else:
                            possible = self._dict_possible_read_value(receiver, value_type, "dict.setdefault", args[0])
                            result = result.join(possible, max_members=self.max_variant_members)
                            if present is not True:
                                result = result.join(default.with_type_set(default.type_set, origin="dict.setdefault"), max_members=self.max_variant_members)
                elif name == "update":
                    if len(args) > 1 and not self._dict_update_has_keyword_source(args[1:]):
                        raise TypeFlowError("dict.update expects 0 or 1 arguments")
                    for source in args:
                        for member in source.type_set.members:
                            update_types = self._dict_update_source_key_value_types(source, member)
                            if update_types is None:
                                raise TypeFlowError(f"dict.update expects dict or iterable of key/value pairs, got {member}")
                            update_key_type, update_value_type = update_types
                            if not self._type_assignable_to(update_key_type, key_type_key):
                                raise TypeFlowError(f"dict.update cannot accept key type {update_key_type} for dict key type {key_type_key}")
                            self._check_hashable_type(update_key_type, "dict key")
                            if not self._type_assignable_to(update_value_type, value_type_key):
                                raise TypeFlowError(f"dict.update cannot accept value type {update_value_type} for dict value type {value_type_key}")
            if name in {"get", "pop", "popitem", "setdefault"}:
                return result
            return AbstractValue.of_type("NoneType", origin="dict.update")
        if name in {"keys", "values", "items"}:
            result = TypeSet.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                if args:
                    raise TypeFlowError(f"dict.{name} expects 0 arguments")
                key_type, value_type = self._dict_receiver_key_value_types(receiver, typ)
                if name == "keys":
                    view_type = TypeKey(TypeKind.DICT_KEYS, args=(key_type,))
                elif name == "values":
                    view_type = TypeKey(TypeKind.DICT_VALUES, args=(value_type,))
                else:
                    view_type = TypeKey(TypeKind.DICT_ITEMS, args=(key_type, value_type))
                result = result.join(TypeSet.of(view_type), max_members=self.max_variant_members)
            view = AbstractValue.from_type_set(
                result,
                local_ref_targets=receiver.local_ref_targets if name in {"values", "items"} else (),
                contained_object_ids=receiver.contained_object_ids if name in {"values", "items"} else (),
                origin=f"dict.{name}",
            )
            entries = self._static_dict_entries(receiver)
            if entries is not None:
                view = replace(
                    view,
                    const_value=("dict_view", name, entries),
                    local_ref_targets=(
                        self._dict_view_local_ref_targets(name, entries)
                        | (receiver.local_ref_targets if name in {"values", "items"} else frozenset())
                    ),
                    contained_object_ids=(
                        self._dict_view_contained_object_ids(name, entries)
                        | (receiver.contained_object_ids if name in {"values", "items"} else frozenset())
                    ),
                )
            return view
        if name == "contains":
            if len(args) != 1:
                raise TypeFlowError("contains expects 1 argument")
            return self._infer_membership_op("in", args[0], receiver)
        if name in {
            "update",
            "intersection_update",
            "difference_update",
            "symmetric_difference_update",
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
            "issubset",
            "issuperset",
            "isdisjoint",
        }:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                single_arg_methods = {"symmetric_difference_update", "symmetric_difference", "issubset", "issuperset", "isdisjoint"}
                if name in single_arg_methods and len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                if name not in single_arg_methods and not args and name in {"update", "intersection_update", "difference_update"}:
                    result = result.join(AbstractValue.of_type("NoneType", origin=f"set.{name}"), max_members=self.max_variant_members)
                    continue
                element_type = self._single_container_element_storage(receiver, TypeKind.SET) or str(typ.args[0])
                for arg in args:
                    arg_element_set = self._iter_element_type_set(arg)
                    if not self._iterable_value_assignable_to_storage(arg, element_type):
                        raise TypeFlowError(f"set.{name} cannot accept element type {arg_element_set.to_storage_type()} for set element type {typ.args[0]}")
                    arg_element_storage = self._iter_element_storage_type(arg, arg_element_set)
                    self._check_hashable_type_set(TypeSet.from_iterable(type_members_from_storage_type(arg_element_storage)), "set element")
                if name in {"update", "intersection_update", "difference_update", "symmetric_difference_update"}:
                    result = result.join(AbstractValue.of_type("NoneType", origin=f"set.{name}"), max_members=self.max_variant_members)
                    continue
                if name in {"issubset", "issuperset", "isdisjoint"}:
                    const_result = self._static_set_relation_result(name, receiver, args[0])
                    if const_result is not None:
                        result = result.join(AbstractValue.of_type("bool", const_value=const_result, origin=f"set.{name}"), max_members=self.max_variant_members)
                    else:
                        result = result.join(AbstractValue.of_type("bool", origin=f"set.{name}"), max_members=self.max_variant_members)
                    continue
                const_entries = self._static_set_multi_entries(name, receiver, args)
                object_ids = (self._container_site_id(call_expr, "set"),) if call_expr is not None else ()
                local_ref_targets = self._set_binary_result_local_ref_targets(name, receiver, args)
                contained_object_ids = self._set_binary_result_contained_object_ids(name, receiver, args)
                value = AbstractValue.of_type(
                    f"set[{element_type}]",
                    object_ids=object_ids,
                    local_ref_targets=local_ref_targets,
                    contained_object_ids=contained_object_ids,
                    origin=f"set.{name}",
                )
                if const_entries is not None:
                    value = replace(
                        value,
                        const_value=const_entries,
                        local_ref_targets=self._values_local_ref_targets(const_entries),
                        contained_object_ids=self._values_contained_object_ids(const_entries),
                    )
                result = result.join(value, max_members=self.max_variant_members)
            return result
        if name in {"add", "remove", "discard"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args and name == "remove":
                    if len(args) != 1:
                        raise TypeFlowError("list.remove expects 1 argument")
                    element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                    if not self._value_assignable_to_storage(args[0], element_type):
                        raise TypeFlowError(f"list.remove cannot accept {args[0].type_set.to_storage_type()} for list element type {element_type}")
                    result = result.join(AbstractValue.of_type("NoneType", origin="list.remove"), max_members=self.max_variant_members)
                    continue
                if typ.kind == TypeKind.DICT and len(typ.args) == 2 and name == "remove":
                    if len(args) != 1:
                        raise TypeFlowError("dict.remove expects 1 argument")
                    key_type_key, _ = self._dict_receiver_key_value_types(receiver, typ)
                    key_type = str(key_type_key)
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(f"dict.remove cannot accept key type {args[0].type_set.to_storage_type()} for dict key type {key_type_key}")
                    self._check_hashable_value(args[0], "dict key")
                    const_result = self._static_dict_key_present(receiver, args[0])
                    dict_entries = self._static_dict_entries(receiver)
                    if const_result is None and dict_entries is not None and self._static_dict_dynamic_key_cannot_match(dict_entries, args[0]):
                        const_result = False
                    value = (
                        AbstractValue.of_type("bool", const_value=const_result, origin="dict.remove")
                        if const_result is not None
                        else AbstractValue.of_type("bool", origin="dict.remove")
                    )
                    result = result.join(value, max_members=self.max_variant_members)
                    continue
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                element_type = self._single_container_element_storage(receiver, TypeKind.SET) or str(typ.args[0])
                if len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                if not self._value_assignable_to_storage(args[0], element_type):
                    raise TypeFlowError(f"set.{name} cannot accept {args[0].type_set.to_storage_type()} for set element type {typ.args[0]}")
                self._check_hashable_value(args[0], "set element")
                if name in {"remove", "discard"}:
                    const_result = self._static_set_value_present(receiver, args[0])
                    value = (
                        AbstractValue.of_type("bool", const_value=const_result, origin=f"set.{name}")
                        if const_result is not None
                        else AbstractValue.of_type("bool", origin=f"set.{name}")
                    )
                    result = result.join(value, max_members=self.max_variant_members)
                else:
                    result = result.join(AbstractValue.of_type("NoneType", origin=f"set.{name}"), max_members=self.max_variant_members)
            return result
        if name in {"reverse", "sort"}:
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.LIST or not typ.args:
                    return None
                if name == "reverse" and args:
                    raise TypeFlowError("list.reverse expects 0 arguments")
                if name == "sort":
                    key, reverse = self._list_sort_key_reverse_args(args)
                    if reverse is not None:
                        self._check_bool_like(reverse, "list.sort reverse")
                    if key is not None:
                        element_type = self._single_container_element_storage(receiver, TypeKind.LIST) or str(typ.args[0])
                        item = self._iter_element_value_from_storage(receiver, "list.sort key item", element_type)
                        self._check_higher_order_callable_accepts_all("list.sort key", key, [item], TypeEnv())
                        key_value = self._infer_invoke_with_values(
                            key,
                            [item],
                            None,
                            TypeEnv(),
                            call_site="list.sort:key",
                        )
                        self._check_orderable_candidates("list.sort key", (key_value,))
            return AbstractValue.of_type("NoneType", origin=f"list.{name}")
        if name == "clear":
            for typ in receiver.type_set.members:
                if typ.kind not in {TypeKind.LIST, TypeKind.DICT, TypeKind.SET}:
                    return None
                if args:
                    raise TypeFlowError(f"{typ.kind.value}.clear expects 0 arguments")
            return AbstractValue.of_type("NoneType", origin="clear")
        return None

    def _infer_primitive_operator_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        if not all(self._primitive_is_numeric(member) for member in receiver.type_set.members):
            return None
        unary_op = _operator_method_unary_op(name)
        if unary_op is not None:
            if not all(self._primitive_supports_unary_operator(member, unary_op) for member in receiver.type_set.members):
                return None
            if args:
                raise TypeFlowError(f"{name} expects 0 arguments")
            if unary_op == "abs":
                return self._infer_abs_call([receiver])
            return self._infer_unaryop(unary_op, receiver)
        binary_op = _operator_method_binary_op(name)
        if binary_op is not None:
            if not all(self._primitive_supports_binary_operator(member, binary_op) for member in receiver.type_set.members):
                return None
            if len(args) != 1:
                raise TypeFlowError(f"{name} expects 1 argument")
            return self._infer_binop(binary_op, receiver, args[0])
        reflected_binary_op = _operator_method_reflected_binary_op(name)
        if reflected_binary_op is not None:
            if not all(self._primitive_supports_binary_operator(member, reflected_binary_op) for member in receiver.type_set.members):
                return None
            if len(args) != 1:
                raise TypeFlowError(f"{name} expects 1 argument")
            return self._infer_binop(reflected_binary_op, args[0], receiver)
        return None

    def _primitive_operator_method_exists(self, typ: TypeKey, name: str) -> bool:
        unary_op = _operator_method_unary_op(name)
        if unary_op is not None:
            return self._primitive_supports_unary_operator(typ, unary_op)
        binary_op = _operator_method_binary_op(name)
        if binary_op is not None:
            return self._primitive_supports_binary_operator(typ, binary_op)
        reflected_binary_op = _operator_method_reflected_binary_op(name)
        return reflected_binary_op is not None and self._primitive_supports_binary_operator(typ, reflected_binary_op)

    def _primitive_supports_unary_operator(self, typ: TypeKey, op: str) -> bool:
        if op == "+":
            return self._primitive_is_numeric(typ)
        if op == "-":
            return self._primitive_is_numeric(typ) and typ != _BOOL_PRIMITIVE
        if op == "~":
            return typ in _INTEGER_LIKE_PRIMITIVES
        if op == "abs":
            return self._primitive_is_numeric(typ)
        return False

    def _primitive_supports_binary_operator(self, typ: TypeKey, op: str) -> bool:
        if not self._primitive_is_numeric(typ):
            return False
        if op == "%":
            return typ in _INTEGER_PRIMITIVES
        return True

    def _infer_builtin_type_object_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue | None:
        if name != "fromkeys" or not self._is_dict_type_object_value(receiver):
            return None
        if len(args) not in {1, 2}:
            raise TypeFlowError("dict.fromkeys expects 1 or 2 arguments")
        keys = args[0]
        default = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", const_value=None, origin="dict.fromkeys default")
        key_set = self._iter_element_type_set(keys)
        key_storage_type = self._iter_element_storage_type(keys, key_set)
        self._check_hashable_type_set(TypeSet.from_iterable(type_members_from_storage_type(key_storage_type)), "dict key")
        value_type = default.type_set.to_storage_type()
        result = AbstractValue.of_type(
            f"dict[{key_storage_type}, {value_type}]",
            object_ids=(self._container_site_id(call_expr, "dict"),) if call_expr is not None else (),
            local_ref_targets=keys.local_ref_targets | default.local_ref_targets,
            contained_object_ids=keys.contained_object_ids | default.object_ids | default.contained_object_ids,
            origin="dict.fromkeys",
        )
        entries = self._static_dict_fromkeys_entries(keys, default)
        if entries is None:
            return result
        local_ref_targets, contained_object_ids = self._dict_fromkeys_result_child_facts(keys, default, entries)
        return replace(
            result,
            const_value=entries,
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
        )

    def _is_dict_type_object_value(self, value: AbstractValue) -> bool:
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        for member in value.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                return False
            target = member.args[0]
            if self._is_dict_type_object_target(target):
                continue
            return False
        return True

    def _dict_type_object_has_builtin_method(self, target: TypeKey, name: str) -> bool:
        return name == "fromkeys" and self._is_dict_type_object_target(target)

    def _is_dict_type_object_target(self, target: TypeKey) -> bool:
        return target.kind == TypeKind.DICT or (target.kind == TypeKind.CLASS and target.name == "dict" and not target.args)

    def _dict_fromkeys_result_child_facts(
        self,
        keys: AbstractValue,
        default: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[frozenset[str], frozenset[str]]:
        if not entries:
            return frozenset(), frozenset()
        values = tuple(value for _, value in entries)
        return (
            keys.local_ref_targets | default.local_ref_targets | self._values_local_ref_targets(values),
            keys.contained_object_ids
            | default.object_ids
            | default.contained_object_ids
            | self._values_contained_object_ids(values),
        )

    def _static_dict_fromkeys_entries(
        self,
        keys: AbstractValue,
        default: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        key_entries = self._static_or_dynamic_sized_iterable_entries(keys, "dict.fromkeys")
        if key_entries is None:
            return self._static_dict_fromkeys_prefix_entries(keys, default)
        entries: list[tuple[object, AbstractValue]] = []
        for key in key_entries:
            value = default.with_type_set(default.type_set, origin="dict.fromkeys value")
            if not _is_static_dict_key(key.const_value):
                if key.const_value is UNKNOWN_CONST:
                    entries.append((_dynamic_dict_key_marker(key), value))
                    continue
                return None
            entries.append((key.const_value, value))
        return _normalize_static_dict_entries(tuple(entries))

    def _static_dict_fromkeys_prefix_entries(
        self,
        keys: AbstractValue,
        default: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        prefix = self._static_iterable_prefix_entries(keys)
        if prefix is None:
            return None
        entries: list[tuple[object, AbstractValue]] = []
        for key in prefix:
            value = default.with_type_set(default.type_set, origin="dict.fromkeys value")
            if _is_static_dict_key(key.const_value):
                entries.append((key.const_value, value))
                continue
            if key.const_value is UNKNOWN_CONST:
                entries.append((_dynamic_dict_key_marker(key), value))
                continue
            return None
        key_set = self._iter_element_type_set(keys)
        key_value = AbstractValue.from_type_set(
            key_set,
            storage_type=self._iter_element_storage_type(keys, key_set),
            origin="dict.fromkeys prefix tail key",
        )
        value = default.with_type_set(default.type_set, origin="dict.fromkeys value")
        entries.append((_dynamic_dict_key_marker(key_value), value))
        return _normalize_static_dict_entries(tuple(entries))

    def _infer_call(self, name: str, args: list[AbstractValue], env: TypeEnv, *, call_site: str | None = None) -> AbstractValue:
        primitive_constructor = self._direct_primitive_constructor_type(name)
        if primitive_constructor is not None:
            return self._infer_direct_primitive_constructor_call(primitive_constructor, args)
        if name == "str":
            return self._infer_str_constructor_call(args)
        if name == "NoneType":
            return self._infer_none_type_constructor_call(args)
        if name in {"list", "set", "tuple", "dict"}:
            return self._infer_container_constructor_call(name, args, call_site=call_site)
        if name == "slice":
            return self._infer_slice_call(args)
        if name == "alloc":
            return self._infer_alloc_call(args, env, call_site=call_site)
        if name == "dealloc":
            return self._infer_dealloc_call(args)
        if name == "iter":
            if len(args) != 1:
                raise TypeFlowError("iter(...) expects 1 argument")
            protocol_iter = self._explicit_iterator_protocol_value(args[0])
            if protocol_iter is not None:
                return protocol_iter
            element_set = self._iter_element_type_set(args[0])
            item_type = self._iter_element_storage_type(args[0], element_set)
            const_value = self._static_iter_const(args[0])
            local_ref_targets, contained_object_ids = self._iterator_result_child_facts(args[0], const_value)
            return AbstractValue.of_type(
                f"iter[{item_type}]",
                local_ref_targets=local_ref_targets,
                contained_object_ids=contained_object_ids,
                lazy_iterator_effects=args[0].lazy_iterator_effects,
                const_value=const_value,
                origin="iter",
            )
        if name == "enumerate":
            if len(args) not in {1, 2}:
                raise TypeFlowError("enumerate(...) expects 1 or 2 arguments")
            start = args[1] if len(args) == 2 else AbstractValue.of_type("int64", const_value=0, origin="enumerate default start")
            if not self._type_set_assignable_to(start.type_set, "int64"):
                raise TypeFlowError(f"enumerate(...) start expects int64, got {start.type_set.to_storage_type()}")
            element_set = self._iter_element_type_set(args[0])
            item_type = self._iter_element_storage_type(args[0], element_set)
            const_value = self._static_enumerate_iter_const(args[0], start)
            local_ref_targets, contained_object_ids = self._iterator_result_child_facts(args[0], const_value)
            return AbstractValue.of_type(
                f"iter[tuple[int64, {item_type}]]",
                local_ref_targets=local_ref_targets,
                contained_object_ids=contained_object_ids,
                lazy_iterator_effects=args[0].lazy_iterator_effects,
                const_value=const_value,
                origin="enumerate",
            )
        if name == "zip":
            args, strict = self._zip_call_parts(args)
            if strict is not None:
                self._check_bool_like(strict, "zip strict")
                if strict.const_value is True:
                    lengths = [self._static_iterable_len(arg) for arg in args]
                    known_lengths = [length for length in lengths if length is not None]
                    if len(known_lengths) == len(lengths) and len(set(known_lengths)) > 1:
                        raise TypeFlowError("zip(strict=True) static iterable lengths differ")
            item_types = tuple(self._iter_element_storage_type(arg, self._iter_element_type_set(arg)) for arg in args)
            const_value = self._static_zip_iter_const(args, env)
            local_ref_targets, contained_object_ids = self._zip_result_child_facts(args, const_value, env)
            return AbstractValue.of_type(
                f"iter[tuple[{', '.join(item_types)}]]",
                local_ref_targets=local_ref_targets,
                contained_object_ids=contained_object_ids,
                lazy_iterator_effects=self._zip_lazy_iterator_effects(args),
                const_value=const_value,
                origin="zip",
            )
        if name == "next":
            return self._infer_next_call(args)
        if name in {"sorted", "reversed"}:
            return self._infer_iterable_to_list_call(name, args, call_site=call_site)
        if name in {"all", "any"}:
            return self._infer_iterable_bool_reduction_call(name, args, env)
        if name == "sum":
            return self._infer_iterable_sum_call(args)
        if name == "abs":
            return self._infer_abs_call(args)
        if name == "round":
            return self._infer_round_call(args)
        if name in {"min", "max"}:
            return self._infer_min_max_call(name, args)
        if name == "pow":
            return self._infer_pow_call(args)
        if name == "divmod":
            return self._infer_divmod_call(args, call_site=call_site)
        if name == "ord":
            return self._infer_ord_call(args)
        if name == "chr":
            return self._infer_chr_call(args)
        if name == "print":
            return self._infer_print_call(args)
        if name == "range":
            if len(args) not in {1, 2, 3}:
                raise TypeFlowError("range(...) expects 1 to 3 arguments")
            invalid = [
                arg.type_set.to_storage_type()
                for arg in args
                if not self._type_set_assignable_to(arg.type_set, "int64")
            ]
            if invalid:
                raise TypeFlowError(f"range(...) expects int64 argument(s), got {', '.join(invalid)}")
            if len(args) == 3 and args[2].const_value == 0:
                raise TypeFlowError("range(...) step cannot be 0")
            return AbstractValue.of_type("range", const_value=self._static_range_const(args), origin="range")
        if name == "len" and len(args) == 1:
            arg = args[0]
            if arg.type_set.is_top:
                return AbstractValue.of_type("int64", origin="len")
            invalid: list[TypeKey] = []
            protocol_result = AbstractValue.bottom()
            const_lengths: list[int] = []
            for member in arg.type_set.members:
                if self._supports_len(member):
                    const_length = self._static_len_value(arg, member)
                    if const_length is not None:
                        const_lengths.append(const_length)
                    continue
                sequence_len = self._infer_sequence_len(arg, member)
                if sequence_len is None:
                    invalid.append(member)
                else:
                    protocol_result = protocol_result.join(sequence_len, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(
                    f"len(...) is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
                )
            if not protocol_result.type_set.is_bottom:
                if len(const_lengths) == 1 and len(arg.type_set.members) == 1:
                    return AbstractValue.of_type("int64", const_value=const_lengths[0], origin="len")
                return AbstractValue.of_type("int64", origin="len")
            if const_lengths and len(set(const_lengths)) == 1 and len(const_lengths) == len(arg.type_set.members):
                return AbstractValue.of_type("int64", const_value=const_lengths[0], origin="len")
            return AbstractValue.of_type("int64", origin="len")
        if self.policy.unknown_external_calls == "allow":
            return AbstractValue.unknown(origin=f"external call {name}")
        raise TypeFlowError(f"unknown call target '{name}'")

    def _infer_alloc_call(self, args: list[AbstractValue], env: TypeEnv, *, call_site: str | None = None) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("alloc(...) expects type object and count")
        type_arg, count = args
        if not self._type_set_assignable_to(count.type_set, "int64"):
            raise TypeFlowError(f"alloc(...) expects int64 count, got {count.type_set.to_storage_type()}")
        if type_arg.type_set.is_top:
            return AbstractValue.unknown(origin="alloc")
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for member in type_arg.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                invalid.append(member)
                continue
            object_ids: tuple[str, ...] = ()
            if call_site is not None:
                site_key = self._alloc_site_key(call_site, str(member.args[0]))
                object_id = self._alloc_object_id(site_key, env.allocation_generation(site_key))
                object_ids = (object_id,)
            result = result.join(
                AbstractValue.of_type(f"ref[{member.args[0]}]", object_ids=object_ids, origin="alloc"),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(f"alloc(...) expects type object, got {', '.join(str(item) for item in sorted(invalid))}")
        return result

    def _advance_alloc_generations_for_call(
        self,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> TypeEnv:
        if name != "alloc" or call_site is None or len(args) != 2 or not env.reachable:
            return env
        type_arg, _ = args
        if type_arg.type_set.is_top:
            return env
        current = env
        for member in type_arg.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                continue
            site_key = self._alloc_site_key(call_site, str(member.args[0]))
            current_generation = current.allocation_generation(site_key)
            if current_generation >= _WIDENED_ALLOC_GENERATION:
                continue
            current = current.with_allocation_generation(site_key, current_generation + 1)
        return current

    def _alloc_site_key(self, call_site: str, storage_type: str) -> tuple[str, str, str]:
        return ("alloc", call_site, storage_type)

    def _alloc_object_id(self, site_key: object, generation: int) -> str:
        base_id = self._allocation_sites.get(site_key)
        if base_id is None:
            base_id = f"alloc{self._next_allocation_site}"
            self._next_allocation_site += 1
            self._allocation_sites[site_key] = base_id
        if generation >= _WIDENED_ALLOC_GENERATION:
            return f"{base_id}@*"
        if generation <= 0:
            return base_id
        return f"{base_id}@{generation}"

    def _infer_dealloc_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("dealloc(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("NoneType", origin="dealloc")
        invalid = [
            member
            for member in value.type_set.members
            if not (
                (member.kind == TypeKind.REF and member.args)
                or member.kind == TypeKind.UREF
            )
        ]
        if invalid:
            raise TypeFlowError(f"dealloc(...) expects ref or uref, got {', '.join(str(item) for item in sorted(invalid))}")
        return AbstractValue.of_type("NoneType", origin="dealloc")

    def _infer_slice_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2, 3}:
            raise TypeFlowError("slice(...) expects 1 to 3 arguments")
        for index, arg in enumerate(args):
            self._check_slice_call_argument(arg, f"slice(...) argument {index + 1}")
        const_value: object = UNKNOWN_CONST
        parts = [None, None, None]
        if len(args) == 1:
            parts[1] = self._slice_call_const_expr(args[0])
        else:
            parts[0] = self._slice_call_const_expr(args[0])
            parts[1] = self._slice_call_const_expr(args[1])
            if len(args) == 3:
                parts[2] = self._slice_call_const_expr(args[2])
        if all(part is not _DYNAMIC_SLICE_BOUND for part in parts):
            const_value = SliceExpr(parts[0], parts[1], parts[2])
        return AbstractValue.of_type("slice", const_value=const_value, origin="slice")

    def _check_slice_call_argument(self, arg: AbstractValue, context: str) -> None:
        if arg.type_set.is_top:
            return
        allowed = TypeSet.of("int64", "NoneType")
        if not arg.type_set.is_subset_of(allowed):
            raise TypeFlowError(f"{context} expects int64 or NoneType, got {arg.type_set.to_storage_type()}")

    def _slice_call_const_expr(self, arg: AbstractValue) -> Expr | None | object:
        if isinstance(arg.const_value, int):
            return Literal(arg.const_value)
        if arg.const_value is None:
            return None
        return _DYNAMIC_SLICE_BOUND

    def _tuple_index_local_ref_targets(
        self,
        receiver: AbstractValue,
        element_types: tuple[TypeKey, ...],
    ) -> frozenset[str]:
        if not receiver.local_ref_targets:
            return frozenset()
        if any(self._type_may_carry_local_ref_target(element_type) for element_type in element_types):
            return receiver.local_ref_targets
        return frozenset()

    def _tuple_index_contained_object_ids(
        self,
        receiver: AbstractValue,
        element_types: tuple[TypeKey, ...],
    ) -> frozenset[str]:
        contained = receiver.object_ids | receiver.contained_object_ids
        if not contained:
            return frozenset()
        if any(self._type_may_carry_local_ref_target(element_type) for element_type in element_types):
            return contained
        return frozenset()

    def _explicit_iterator_protocol_value(self, value: AbstractValue) -> AbstractValue | None:
        if value.type_set.is_top:
            return None
        result = AbstractValue.bottom()
        matched = False
        for typ in value.type_set.members:
            if self._is_builtin_iterable_type(typ):
                return None
            iterator = self._iterator_protocol_iter_value(value, typ)
            if iterator is None:
                return None
            matched = True
            result = result.join(iterator, max_members=self.max_variant_members)
        return result if matched else None

    def _is_builtin_iterable_type(self, typ: TypeKey) -> bool:
        if self._is_ref_like_type(typ):
            inner_types = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            return all(self._is_builtin_iterable_type(inner) for inner in inner_types.members)
        return typ == parse_type("str") or typ == parse_type("range") or typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
            TypeKind.DICT,
            TypeKind.TUPLE,
        }

    def _infer_call_named(
        self,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is not None:
            self._check_function_visible(lookup_name)
            return self._infer_user_call_named(lookup_name, args, kwargs, env, positional_exprs, kwarg_exprs, call_site=call_site)
        type_object = self._type_object_call_target(name, env)
        if type_object is not None:
            return self._infer_type_object_call_named(
                name,
                type_object,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        builtin_args = self._normalize_builtin_call_kwargs(name, args, kwargs) if kwargs else None
        if builtin_args is not None:
            builtin_exprs = self._normalize_builtin_call_expr_kwargs(
                name,
                positional_exprs or (),
                kwarg_exprs,
            )
            return self._infer_call_named(
                name,
                builtin_args,
                (),
                env,
                tuple(builtin_exprs) if builtin_exprs is not None else None,
                (),
                call_site=call_site,
            )
        if not kwargs:
            if name == "type":
                if len(args) != 1:
                    raise TypeFlowError("type(...) expects 1 argument")
                return self._type_of_value(args[0], env)
            if name == "hasattr":
                if len(args) != 2:
                    raise TypeFlowError("hasattr(...) expects value and attribute name")
                attr_name = args[1].const_value
                if not isinstance(attr_name, str):
                    raise TypeFlowError("hasattr(...) expects a statically known string attribute name")
                return self._has_attr_value(args[0], attr_name)
            if name == "isinstance":
                return self._infer_isinstance_call(args, env)
            if name == "issubclass":
                return self._infer_issubclass_call(args)
            if name == "callable":
                return self._infer_callable_builtin_call(args)
            if name == "hash":
                return self._infer_hash_call(args, env)
            if name in {"repr", "ascii"}:
                return self._infer_repr_call(name, args)
            if name == "len" and len(args) == 1:
                return self._infer_call(name, [self._read_ref_like_value(args[0], env)], env, call_site=call_site)
            if name == "map":
                return self._infer_map_call(args, env, arg_exprs=positional_exprs, call_site=call_site)
            if name == "filter":
                return self._infer_filter_call(args, env, arg_exprs=positional_exprs, call_site=call_site)
            return self._infer_call(name, args, env, call_site=call_site)
        if self.policy.unknown_external_calls == "allow":
            return AbstractValue.unknown(origin=f"external call {name}")
        raise TypeFlowError(f"call target '{name}' does not accept keyword arguments")

    def _builtin_call_keyword_signature(self, name: str) -> tuple[tuple[str, ...], int] | None:
        if self._direct_primitive_constructor_type(name) is not None:
            return ("value",), 0
        if name in {"str", "bool", "list", "set", "tuple"}:
            return ("value",), 0
        if name == "dict":
            return ("source",), 0
        if name == "NoneType":
            return (), 0
        if name == "alloc":
            return ("type", "count"), 2
        if name == "dealloc":
            return ("ptr",), 1
        if name == "sorted":
            return ("obj", "key", "reverse"), 1
        if name in {"type", "callable", "hash", "len", "iter", "reversed", "all", "any", "abs", "ord", "chr", "repr", "ascii"}:
            return ("obj",), 1
        if name == "hasattr":
            return ("obj", "name"), 2
        if name == "isinstance":
            return ("obj", "type"), 2
        if name == "issubclass":
            return ("cls", "type"), 2
        if name == "enumerate":
            return ("iterable", "start"), 1
        if name == "next":
            return ("iterator", "default"), 1
        if name == "sum":
            return ("iterable", "start"), 1
        if name in {"min", "max"}:
            return ("iterable", "key", "default"), 1
        if name == "round":
            return ("number", "ndigits"), 1
        if name == "pow":
            return ("base", "exp", "mod"), 2
        if name == "divmod":
            return ("x", "y"), 2
        if name == "map":
            return ("function", "iterable"), 2
        if name == "filter":
            return ("predicate", "iterable"), 2
        return None

    def _normalize_builtin_call_kwargs(
        self,
        name: str,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue] | None:
        if not kwargs:
            return positional
        if name in {"range", "slice"}:
            return self._normalize_start_stop_step_call_kwargs(name, positional, kwargs)
        if name == "dict":
            return self._normalize_dict_constructor_call_kwargs(positional, kwargs)
        if name == "sorted":
            return self._normalize_sorted_call_kwargs(positional, kwargs)
        if name == "zip":
            return self._normalize_zip_call_kwargs(positional, kwargs)
        if name == "print":
            return self._normalize_print_call_kwargs(positional, kwargs)
        if name in {"min", "max"}:
            return self._normalize_min_max_call_kwargs(name, positional, kwargs)
        signature = self._builtin_call_keyword_signature(name)
        if signature is None:
            return None
        names, required_count = signature
        kwargs = self._normalize_builtin_call_keyword_aliases(name, kwargs)
        return self._normalize_keyword_argument_layout(name, names, required_count, positional, kwargs)

    def _normalize_builtin_call_expr_kwargs(
        self,
        name: str,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr] | None:
        if not kwargs:
            return list(positional)
        if name in {"range", "slice"}:
            return self._normalize_start_stop_step_call_kwargs(name, list(positional), kwargs)
        if name == "dict":
            return self._normalize_dict_constructor_call_expr_kwargs(positional, kwargs)
        if name == "sorted":
            return self._normalize_sorted_call_expr_kwargs(positional, kwargs)
        if name == "zip":
            return self._normalize_zip_call_expr_kwargs(positional, kwargs)
        if name == "print":
            return self._normalize_print_call_expr_kwargs(positional, kwargs)
        if name in {"min", "max"}:
            return self._normalize_min_max_call_expr_kwargs(name, positional, kwargs)
        signature = self._builtin_call_keyword_signature(name)
        if signature is None:
            return None
        names, required_count = signature
        kwargs = self._normalize_builtin_call_keyword_aliases(name, kwargs)
        return self._normalize_keyword_argument_layout(name, names, required_count, list(positional), kwargs)

    def _normalize_builtin_call_keyword_aliases(self, name: str, kwargs):
        aliases = self._builtin_call_keyword_aliases(name)
        if not aliases:
            return kwargs
        return tuple((aliases.get(keyword, keyword), value) for keyword, value in kwargs)

    def _builtin_call_keyword_aliases(self, name: str) -> dict[str, str]:
        if name in {"iter", "sorted", "reversed", "all", "any", "zip"}:
            return {"iterable": "obj"}
        return {}

    def _normalize_keyword_argument_layout(
        self,
        call_name: str,
        names: tuple[str, ...],
        required_count: int,
        positional,
        kwargs,
    ):
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{call_name} does not accept dynamic **kwargs")
        if len(positional) > len(names):
            raise TypeFlowError(f"{call_name} does not accept keyword argument layout with {len(positional)} positional arguments")
        ordered = [None] * len(names)
        for index, value in enumerate(positional):
            ordered[index] = value
        name_to_index = {name: index for index, name in enumerate(names)}
        for name, value in kwargs:
            index = name_to_index.get(name)
            if index is None:
                raise TypeFlowError(f"{call_name} does not accept keyword argument '{name}'")
            if ordered[index] is not None:
                raise TypeFlowError(f"{call_name} got multiple values for argument '{name}'")
            ordered[index] = value
        for index, value in enumerate(ordered[:required_count]):
            if value is None:
                raise TypeFlowError(f"{call_name} missing required argument '{names[index]}'")
        last_value_index = -1
        for index, value in enumerate(ordered):
            if value is not None:
                last_value_index = index
        for index, value in enumerate(ordered[:last_value_index]):
            if value is None:
                raise TypeFlowError(f"{call_name} missing argument '{names[index]}' before later keyword")
        return [value for value in ordered[: last_value_index + 1] if value is not None]

    def _normalize_dict_constructor_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if len(positional) > 1:
            return [*positional]
        if len(kwargs) == 1 and kwargs[0][0] == "source" and not positional:
            return [kwargs[0][1]]
        result = [*positional]
        static_items: list[tuple[str, AbstractValue]] = []
        for name, value in kwargs:
            if name == _DYNAMIC_KWARGS_NAME:
                result.append(self._dict_update_dynamic_kwargs_source(value))
            else:
                static_items.append((name, value))
        if static_items:
            result.append(self._dict_update_static_kwargs_source(static_items))
        return result

    def _normalize_dict_constructor_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if len(positional) > 1:
            return [*positional]
        if len(kwargs) == 1 and kwargs[0][0] == "source" and not positional:
            return [kwargs[0][1]]
        result = [*positional]
        static_items: list[tuple[str, Expr]] = []
        for name, value in kwargs:
            if name == _DYNAMIC_KWARGS_NAME:
                result.append(value)
            else:
                static_items.append((name, value))
        if static_items:
            result.append(DictLiteral(tuple((Literal(name), value) for name, value in static_items)))
        return result

    def _normalize_start_stop_step_call_kwargs(self, call_name: str, positional, kwargs):
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{call_name} does not accept dynamic **kwargs")
        if positional:
            raise TypeFlowError(f"{call_name} keyword arguments cannot be mixed with positional arguments")
        values: dict[str, object] = {}
        for name, value in kwargs:
            if name not in {"start", "stop", "step"}:
                raise TypeFlowError(f"{call_name} does not accept keyword argument '{name}'")
            if name in values:
                raise TypeFlowError(f"{call_name} got multiple values for argument '{name}'")
            values[name] = value
        if "stop" not in values:
            raise TypeFlowError(f"{call_name} missing required argument 'stop'")
        if "step" in values and "start" not in values:
            raise TypeFlowError(f"{call_name} missing argument 'start' before later keyword")
        if "start" not in values:
            return [values["stop"]]
        if "step" not in values:
            return [values["start"], values["stop"]]
        return [values["start"], values["stop"], values["step"]]

    def _normalize_sorted_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sorted does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(f"sorted does not accept keyword argument layout with {len(positional)} positional arguments")
        values: dict[str, AbstractValue] = {}
        for name, value in self._normalize_builtin_call_keyword_aliases("sorted", kwargs):
            if name not in {"obj", "key", "reverse"}:
                raise TypeFlowError(f"sorted does not accept keyword argument '{name}'")
            if name in values:
                raise TypeFlowError(f"sorted got multiple values for argument '{name}'")
            values[name] = value
        if positional:
            if "obj" in values:
                raise TypeFlowError("sorted got multiple values for argument 'obj'")
            obj = positional[0]
        else:
            obj = values.get("obj")
            if obj is None:
                raise TypeFlowError("sorted missing required argument 'obj'")
        key = values.get("key")
        reverse = values.get("reverse")
        if reverse is None:
            return [obj] if key is None else [obj, key]
        if key is None:
            key = AbstractValue.of_type("NoneType", const_value=None, origin="sorted default key")
        return [obj, key, reverse]

    def _normalize_sorted_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(name == _DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sorted does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(f"sorted does not accept keyword argument layout with {len(positional)} positional arguments")
        values: dict[str, Expr] = {}
        for name, value in self._normalize_builtin_call_keyword_aliases("sorted", kwargs):
            if name not in {"obj", "key", "reverse"}:
                raise TypeFlowError(f"sorted does not accept keyword argument '{name}'")
            if name in values:
                raise TypeFlowError(f"sorted got multiple values for argument '{name}'")
            values[name] = value
        if positional:
            if "obj" in values:
                raise TypeFlowError("sorted got multiple values for argument 'obj'")
            obj = positional[0]
        else:
            obj = values.get("obj")
            if obj is None:
                raise TypeFlowError("sorted missing required argument 'obj'")
        key = values.get("key")
        reverse = values.get("reverse")
        if reverse is None:
            return [obj] if key is None else [obj, key]
        return [obj, key if key is not None else Literal(None), reverse]

    def _normalize_zip_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(keyword == _DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("zip does not accept dynamic **kwargs")
        values: dict[str, AbstractValue] = {}
        for keyword, value in self._normalize_builtin_call_keyword_aliases("zip", kwargs):
            if keyword not in {"obj", "strict"}:
                raise TypeFlowError(f"zip does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"zip got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "obj" in values:
            if positional:
                raise TypeFlowError("zip got multiple values for argument 'obj'")
            result.append(values["obj"])
        if "strict" in values:
            result.append(self._zip_strict_marker(values["strict"]))
        return result

    def _normalize_zip_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(keyword == _DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("zip does not accept dynamic **kwargs")
        values: dict[str, Expr] = {}
        for keyword, value in self._normalize_builtin_call_keyword_aliases("zip", kwargs):
            if keyword not in {"obj", "strict"}:
                raise TypeFlowError(f"zip does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"zip got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "obj" in values:
            if positional:
                raise TypeFlowError("zip got multiple values for argument 'obj'")
            result.append(values["obj"])
        if "strict" in values:
            result.append(values["strict"])
        return result

    def _normalize_print_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(keyword == _DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("print does not accept dynamic **kwargs")
        values: dict[str, AbstractValue] = {}
        for keyword, value in kwargs:
            if keyword not in {"sep", "end"}:
                raise TypeFlowError(f"print does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"print got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "sep" in values:
            result.append(self._print_keyword_marker(_PRINT_SEP_MARKER, values["sep"], "print sep"))
        if "end" in values:
            result.append(self._print_keyword_marker(_PRINT_END_MARKER, values["end"], "print end"))
        return result

    def _normalize_print_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(keyword == _DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("print does not accept dynamic **kwargs")
        values: dict[str, Expr] = {}
        for keyword, value in kwargs:
            if keyword not in {"sep", "end"}:
                raise TypeFlowError(f"print does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"print got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "sep" in values:
            result.append(values["sep"])
        if "end" in values:
            result.append(values["end"])
        return result

    def _normalize_min_max_call_kwargs(
        self,
        name: str,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(keyword == _DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError(f"{name} does not accept dynamic **kwargs")
        values: dict[str, AbstractValue] = {}
        for keyword, value in kwargs:
            if keyword not in {"iterable", "key", "default"}:
                raise TypeFlowError(f"{name} does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"{name} got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "iterable" in values:
            if len(positional) > 1:
                raise TypeFlowError(f"{name} does not accept keyword argument layout with {len(positional)} positional arguments")
            if positional:
                raise TypeFlowError(f"{name} got multiple values for argument 'iterable'")
            result.append(values["iterable"])
        if not result:
            raise TypeFlowError(f"{name} missing required argument 'iterable'")
        if "key" in values:
            result.append(self._min_max_key_marker(values["key"]))
        if "default" in values:
            result.append(self._min_max_default_marker(values["default"]))
        return result

    def _normalize_min_max_call_expr_kwargs(
        self,
        name: str,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(keyword == _DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError(f"{name} does not accept dynamic **kwargs")
        values: dict[str, Expr] = {}
        for keyword, value in kwargs:
            if keyword not in {"iterable", "key", "default"}:
                raise TypeFlowError(f"{name} does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"{name} got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "iterable" in values:
            if len(positional) > 1:
                raise TypeFlowError(f"{name} does not accept keyword argument layout with {len(positional)} positional arguments")
            if positional:
                raise TypeFlowError(f"{name} got multiple values for argument 'iterable'")
            result.append(values["iterable"])
        if not result:
            raise TypeFlowError(f"{name} missing required argument 'iterable'")
        if "key" in values:
            result.append(values["key"])
        if "default" in values:
            result.append(values["default"])
        return result

    def _min_max_key_marker(self, value: AbstractValue) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(_MIN_MAX_KEY_MARKER, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            callable_ids=value.callable_ids,
            origin="min/max key",
        )

    def _min_max_default_marker(self, value: AbstractValue) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(_MIN_MAX_DEFAULT_MARKER, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            object_ids=value.object_ids,
            origin="min/max default",
        )

    def _min_max_marker_value(self, value: AbstractValue, marker: object) -> AbstractValue | None:
        if (
            isinstance(value.const_value, tuple)
            and len(value.const_value) == 2
            and value.const_value[0] is marker
            and isinstance(value.const_value[1], AbstractValue)
        ):
            return value.const_value[1]
        return None

    def _zip_strict_marker(self, value: AbstractValue) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(_ZIP_STRICT_MARKER, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            callable_ids=value.callable_ids,
            origin="zip strict",
        )

    def _zip_strict_marker_value(self, value: AbstractValue) -> AbstractValue | None:
        if (
            isinstance(value.const_value, tuple)
            and len(value.const_value) == 2
            and value.const_value[0] is _ZIP_STRICT_MARKER
            and isinstance(value.const_value[1], AbstractValue)
        ):
            return value.const_value[1]
        return None

    def _zip_call_parts(self, args: list[AbstractValue]) -> tuple[list[AbstractValue], AbstractValue | None]:
        if args:
            strict = self._zip_strict_marker_value(args[-1])
            if strict is not None:
                return args[:-1], strict
        return args, None

    def _print_keyword_marker(self, marker: object, value: AbstractValue, origin: str) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(marker, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            callable_ids=value.callable_ids,
            origin=origin,
        )

    def _print_keyword_marker_value(self, value: AbstractValue, marker: object) -> AbstractValue | None:
        if (
            isinstance(value.const_value, tuple)
            and len(value.const_value) == 2
            and value.const_value[0] is marker
            and isinstance(value.const_value[1], AbstractValue)
        ):
            return value.const_value[1]
        return None

    def _print_call_parts(self, args: list[AbstractValue]) -> tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None]:
        values = [*args]
        sep = None
        end = None
        if values:
            end = self._print_keyword_marker_value(values[-1], _PRINT_END_MARKER)
            if end is not None:
                values.pop()
        if values:
            sep = self._print_keyword_marker_value(values[-1], _PRINT_SEP_MARKER)
            if sep is not None:
                values.pop()
        return values, sep, end

    def _infer_iterable_to_list_call(
        self,
        name: str,
        args: list[AbstractValue],
        *,
        call_site: str | None,
    ) -> AbstractValue:
        if name == "sorted":
            iterable, key, reverse_arg = self._sorted_key_reverse_args(args)
            reverse = False
            if reverse_arg is not None:
                self._check_bool_like(reverse_arg, "sorted(...) reverse")
                if not isinstance(reverse_arg.const_value, bool):
                    reverse = None
                else:
                    reverse = reverse_arg.const_value
        elif len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        else:
            iterable = args[0]
            key = None
            reverse = False
        element_set = self._iter_element_type_set(iterable)
        element_type = self._iter_element_storage_type(iterable, element_set)
        result = AbstractValue.of_type(
            f"list[{element_type}]",
            object_ids=(call_site,) if call_site is not None else (),
            local_ref_targets=iterable.local_ref_targets,
            contained_object_ids=self._iter_element_contained_object_ids(iterable),
            origin=name,
        )
        if key is not None:
            item = self._iter_element_value_from_storage(iterable, f"{name} key item", element_type)
            self._check_higher_order_callable_accepts_all(f"{name} key", key, [item], TypeEnv())
            key_value = self._infer_invoke_with_values(
                key,
                [item],
                None,
                TypeEnv(),
                call_site=f"{call_site or name}:key",
            )
            self._check_orderable_candidates(f"{name} key", (key_value,))
        entries = self._static_iterable_entries(iterable)
        if entries is None:
            dynamic_entries = self._dynamic_entries_from_sized_iterable(iterable, name)
            if dynamic_entries is not None:
                return replace(
                    result,
                    local_ref_targets=self._values_local_ref_targets(dynamic_entries),
                    contained_object_ids=self._values_contained_object_ids(dynamic_entries),
                    const_value=dynamic_entries,
                )
            return result
        if name == "reversed":
            entries = tuple(reversed(entries))
        elif reverse is None:
            return replace(
                result,
                local_ref_targets=self._values_local_ref_targets(entries),
                contained_object_ids=self._values_contained_object_ids(entries),
                const_value=UNKNOWN_CONST,
            )
        elif key is not None:
            sorted_entries = self._static_list_sort_entries_by_key(
                entries,
                key,
                TypeEnv(),
                reverse=reverse,
                call_site=call_site,
            )
            if sorted_entries is None:
                return replace(
                    result,
                    local_ref_targets=self._values_local_ref_targets(entries),
                    contained_object_ids=self._values_contained_object_ids(entries),
                    const_value=UNKNOWN_CONST,
                )
            entries = sorted_entries
        else:
            sorted_entries = self._static_list_sort_entries(entries, reverse=reverse)
            if sorted_entries is None:
                return replace(
                    result,
                    local_ref_targets=self._values_local_ref_targets(entries),
                    contained_object_ids=self._values_contained_object_ids(entries),
                    const_value=UNKNOWN_CONST,
                )
            entries = sorted_entries
        return replace(
            result,
            local_ref_targets=self._values_local_ref_targets(entries),
            contained_object_ids=self._values_contained_object_ids(entries),
            const_value=entries,
        )

    def _infer_next_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2}:
            raise TypeFlowError("next(...) expects 1 or 2 arguments")
        iterator = args[0]
        default = args[1] if len(args) == 2 else None
        if iterator.type_set.is_top:
            value = AbstractValue.unknown(origin="next")
            return value.join(default.with_type_set(default.type_set, origin="next default"), max_members=self.max_variant_members) if default is not None else value
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                value = AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    object_ids=iterator.contained_object_ids,
                    local_ref_targets=iterator.local_ref_targets,
                    origin="next",
                )
                result = result.join(value, max_members=self.max_variant_members)
                continue
            next_set = self._iterator_next_type_set(iterator, typ)
            if next_set is None:
                invalid.append(typ)
                continue
            result = result.join(
                AbstractValue.from_type_set(
                    next_set,
                    object_ids=iterator.contained_object_ids,
                    local_ref_targets=iterator.local_ref_targets,
                    origin="next",
                ),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(f"next(...) expects iterator, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        entries = self._static_iter_entries(iterator)
        if entries is not None:
            if entries:
                return entries[0].with_type_set(entries[0].type_set, origin="next")
            if default is not None:
                return default.with_type_set(default.type_set, origin="next default")
            return AbstractValue.bottom()
        prefix_entries = self._static_iter_prefix_entries(iterator)
        if prefix_entries:
            return prefix_entries[0].with_type_set(prefix_entries[0].type_set, origin="next")
        length = self._static_iter_len_value(iterator)
        if length == 0:
            if default is not None:
                return default.with_type_set(default.type_set, origin="next default")
            return AbstractValue.bottom()
        if length is not None and length > 0:
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        if default is not None:
            result = result.join(default.with_type_set(default.type_set, origin="next default"), max_members=self.max_variant_members)
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _iterator_result_child_facts(
        self,
        source: AbstractValue,
        const_value: object,
    ) -> tuple[frozenset[str], frozenset[str]]:
        if isinstance(const_value, tuple) and len(const_value) in {2, 4}:
            tag, entries = const_value[:2]
            if tag == "iter_static" and isinstance(entries, tuple):
                return self._values_local_ref_targets(entries), self._values_contained_object_ids(entries)
            if tag == "iter_prefix" and isinstance(entries, tuple):
                if len(const_value) == 4 and isinstance(const_value[2], frozenset) and isinstance(const_value[3], frozenset):
                    tail_facts = (const_value[2], const_value[3])
                else:
                    tail_facts = self._static_iterable_prefix_tail_child_facts(source) or (
                        self._iter_element_local_ref_targets(source),
                        self._iter_element_contained_object_ids(source),
                    )
                tail_local_refs, tail_object_ids = tail_facts
                return (
                    self._values_local_ref_targets(entries) | tail_local_refs,
                    self._values_contained_object_ids(entries) | tail_object_ids,
                )
        return self._iter_element_local_ref_targets(source), self._iter_element_contained_object_ids(source)

    def _infer_iterable_bool_reduction_call(
        self,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        entries = self._static_iterable_entries(args[0])
        if entries is not None:
            const_values: list[bool] = []
            saw_unknown_truth = False
            for entry in entries:
                self._check_bool_like(entry, f"{name}(...) item")
                truth = self._static_bool_like_value_truth(entry)
                if name == "all" and truth is False:
                    return AbstractValue.of_type("bool", const_value=False, origin=name)
                if name == "any" and truth is True:
                    return AbstractValue.of_type("bool", const_value=True, origin=name)
                if truth is None:
                    saw_unknown_truth = True
                    continue
                const_values.append(truth)
            if saw_unknown_truth:
                return AbstractValue.of_type("bool", origin=name)
            const_value = all(const_values) if name == "all" else any(const_values)
            return AbstractValue.of_type("bool", const_value=const_value, origin=name)
        length = self._static_iterable_len(args[0])
        if length == 0:
            return AbstractValue.of_type("bool", const_value=(name == "all"), origin=name)
        prefix_entries = self._static_iterable_prefix_entries(args[0])
        if prefix_entries is not None:
            for entry in prefix_entries:
                self._check_bool_like(entry, f"{name}(...) item")
                truth = self._static_bool_like_value_truth(entry)
                if name == "all" and truth is False:
                    return AbstractValue.of_type("bool", const_value=False, origin=name)
                if name == "any" and truth is True:
                    return AbstractValue.of_type("bool", const_value=True, origin=name)
            return AbstractValue.of_type("bool", origin=name)
        if env is not None:
            items = self._dynamic_iterable_bool_reduction_items(name, args[0], env)
            if items:
                for item in items:
                    self._check_bool_like(item, f"{name}(...) item")
                return AbstractValue.of_type("bool", origin=name)
        item = self._iter_element_value_from_storage(args[0], f"{name} item")
        self._check_bool_like(item, f"{name}(...) item")
        return AbstractValue.of_type("bool", origin=name)

    def _infer_iterable_sum_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2}:
            raise TypeFlowError("sum(...) expects 1 or 2 arguments")
        start = args[1] if len(args) == 2 else AbstractValue.of_type("int64", const_value=0, origin="sum start")
        self._check_numeric_like(start, "sum(...) start")
        entries = self._static_iterable_entries(args[0])
        if entries is not None:
            result = start
            for entry in entries:
                self._check_numeric_like(entry, "sum(...) item")
                result = self._infer_binop("+", result, entry)
            return result.with_type_set(result.type_set, origin="sum")
        prefix_entries = self._static_iterable_prefix_entries(args[0])
        if prefix_entries:
            result = start
            for entry in prefix_entries:
                self._check_numeric_like(entry, "sum(...) item")
                result = self._infer_binop("+", result, entry)
            item = self._iter_element_value_from_storage(args[0], "sum item")
            self._check_numeric_like(item, "sum(...) item")
            added = self._infer_binop("+", result, item)
            return result.with_type_set(result.type_set, origin="sum").join(
                added.with_type_set(added.type_set, origin="sum"),
                max_members=self.max_variant_members,
            )
        item = self._iter_element_value_from_storage(args[0], "sum item")
        self._check_numeric_like(item, "sum(...) item")
        added = self._infer_binop("+", start, item)
        length = self._static_iterable_len(args[0])
        if length == 0:
            return start.with_type_set(start.type_set, origin="sum")
        if length is not None and length > 0:
            return added.with_type_set(added.type_set, origin="sum")
        return start.with_type_set(start.type_set, origin="sum").join(
            added.with_type_set(added.type_set, origin="sum"),
            max_members=self.max_variant_members,
        )

    def _infer_map_call(
        self,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        arg_exprs: tuple[Expr, ...] | None = None,
        call_site: str | None,
    ) -> AbstractValue:
        if len(args) < 2:
            raise TypeFlowError("map(...) expects callable and at least 1 iterable")
        callback = args[0]
        iterables = args[1:]
        item_args = [self._iter_element_value_from_storage(value, "map item") for value in iterables]
        self._check_higher_order_callable_accepts_all("map", callback, item_args, env)
        item = self._infer_invoke_with_values(
            callback,
            item_args,
            None,
            env,
            call_site=f"{call_site or 'map'}:item",
        )
        const_value = self._static_map_iter_const(callback, iterables, env, call_site=call_site)
        local_ref_targets, contained_object_ids = self._map_result_child_facts(
            const_value,
            item,
            env,
        )
        return AbstractValue.of_type(
            f"iter[{item.type_set.to_storage_type()}]",
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            lazy_iterator_effects=(
                self._lazy_iterator_effect(
                    "map",
                    callback,
                    item_args,
                    iterables,
                    arg_exprs[1:] if arg_exprs is not None else (),
                    arg_groups=self._static_lazy_map_arg_groups(iterables),
                    arg_group_batches=self._static_lazy_map_arg_group_batches(iterables),
                ),
            ),
            const_value=const_value,
            origin="map",
        )

    def _map_result_child_facts(
        self,
        const_value: object,
        dynamic_item: AbstractValue,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        if isinstance(const_value, tuple) and len(const_value) in {2, 4}:
            tag, entries = const_value[:2]
            if tag == "iter_static" and isinstance(entries, tuple):
                return self._values_local_ref_targets(entries, env), self._values_contained_object_ids(entries, env)
            if tag == "iter_prefix" and isinstance(entries, tuple):
                tail_facts = self._iter_prefix_tail_child_facts_from_const(const_value)
                if tail_facts is not None:
                    tail_local_refs, tail_object_ids = tail_facts
                    return (
                        self._values_local_ref_targets(entries, env) | tail_local_refs,
                        self._values_contained_object_ids(entries, env) | tail_object_ids,
                    )
                return (
                    self._values_local_ref_targets(entries, env) | env.value_local_ref_targets(dynamic_item),
                    self._values_contained_object_ids(entries, env) | env.value_contained_object_ids(dynamic_item),
                )
        return env.value_local_ref_targets(dynamic_item), env.value_contained_object_ids(dynamic_item)

    def _static_map_iter_const(
        self,
        callback: AbstractValue,
        iterables: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> object:
        lengths = [self._static_iterable_len(value) for value in iterables]
        if any(length == 0 for length in lengths if length is not None):
            return ("iter_static", ())
        entry_sets: list[tuple[AbstractValue, ...]] = []
        prefix_sets: list[tuple[AbstractValue, ...]] = []
        for value in iterables:
            entries = self._static_iterable_entries(value)
            if entries is None:
                prefix_entries = self._static_iterable_prefix_entries(value)
                if prefix_entries is not None:
                    prefix_sets.append(prefix_entries)
                    continue
                dynamic_entries = self._dynamic_entries_from_sized_iterable(value, "zip")
                if dynamic_entries is not None:
                    entry_sets.append(dynamic_entries)
                    prefix_sets.append(dynamic_entries)
                    continue
                if all(length is not None for length in lengths):
                    return ("iter_len", min(lengths))
                return UNKNOWN_CONST
            entry_sets.append(entries)
            prefix_sets.append(entries)
        if len(entry_sets) != len(iterables):
            min_prefix = min((len(entries) for entries in prefix_sets), default=0)
            if min_prefix <= 0:
                if all(length is not None for length in lengths):
                    return ("iter_len", min(lengths))
                return UNKNOWN_CONST
            known_lengths = [length for length in lengths if length is not None]
            limit = min(known_lengths) if known_lengths and min(known_lengths) <= min_prefix else min_prefix
            mapped = self._static_map_entries(callback, prefix_sets, env, call_site=call_site, limit=limit)
            if known_lengths and min(known_lengths) <= min_prefix:
                return ("iter_static", mapped)
            tail_local_refs, tail_object_ids = self._static_map_tail_child_facts(
                callback,
                iterables,
                prefix_sets,
                limit,
                env,
                call_site=call_site,
            )
            return self._iter_prefix_const(
                mapped,
                tail_local_ref_targets=tail_local_refs,
                tail_contained_object_ids=tail_object_ids,
                tail_child_facts_known=True,
            )
        return ("iter_static", self._static_map_entries(callback, entry_sets, env, call_site=call_site, limit=None))

    def _static_map_tail_child_facts(
        self,
        callback: AbstractValue,
        iterables: list[AbstractValue],
        prefix_sets: list[tuple[AbstractValue, ...]],
        consumed_prefix_count: int,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> tuple[frozenset[str], frozenset[str]]:
        tail_args: list[AbstractValue] = []
        for iterable, prefix_entries in zip(iterables, prefix_sets, strict=True):
            tail_local_refs, tail_object_ids = self._static_iterable_child_facts_after_prefix(
                iterable,
                prefix_entries,
                consumed_prefix_count,
                env,
            )
            element_set = self._iter_element_type_set(iterable)
            element_storage = self._iter_element_storage_type(iterable, element_set)
            tail_args.append(
                AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(element_storage)),
                    storage_type=element_storage,
                    local_ref_targets=tail_local_refs,
                    object_ids=tail_object_ids,
                    origin="map tail item",
                )
            )
        tail_item = self._infer_static_callable_item(
            callback,
            tail_args,
            env,
            call_site=f"{call_site or 'map'}:tail",
        )
        return env.value_local_ref_targets(tail_item), env.value_contained_object_ids(tail_item)

    def _static_map_entries(
        self,
        callback: AbstractValue,
        entry_sets: list[tuple[AbstractValue, ...]],
        env: TypeEnv,
        *,
        call_site: str | None,
        limit: int | None,
    ) -> tuple[AbstractValue, ...]:
        mapped: list[AbstractValue] = []
        groups = zip(*(entries[:limit] if limit is not None else entries for entries in entry_sets))
        for index, group in enumerate(groups):
            item = self._infer_static_callable_item(
                callback,
                list(group),
                env,
                call_site=f"{call_site or 'map'}:item{index}",
            )
            mapped.append(item.with_type_set(item.type_set, origin="map item"))
        return tuple(mapped)

    def _static_lazy_map_arg_groups(self, iterables: list[AbstractValue]) -> tuple[tuple[AbstractValue, ...], ...]:
        entry_sets: list[tuple[AbstractValue, ...]] = []
        for value in iterables:
            entries = self._static_iterable_entries(value)
            if entries is None:
                prefix_entries = self._static_iterable_prefix_entries(value)
                if prefix_entries is None:
                    return ()
                entry_sets.append(prefix_entries)
                continue
            entry_sets.append(entries)
        return tuple(tuple(group) for group in zip(*entry_sets))

    def _static_lazy_map_arg_group_batches(
        self,
        iterables: list[AbstractValue],
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]:
        return tuple((group,) for group in self._static_lazy_map_arg_groups(iterables))

    def _infer_filter_call(
        self,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        arg_exprs: tuple[Expr, ...] | None = None,
        call_site: str | None,
    ) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("filter(...) expects predicate and iterable")
        predicate, iterable = args
        element_set = self._iter_element_type_set(iterable)
        element_type = self._iter_element_storage_type(iterable, element_set)
        item = self._iter_element_value_from_storage(iterable, "filter item", element_type)
        if not self._filter_predicate_is_none(predicate):
            self._check_higher_order_callable_accepts_all("filter", predicate, [item], env)
        self._check_filter_predicate(predicate, item, env, call_site=call_site)
        const_value = self._static_filter_iter_const(predicate, iterable, env, call_site=call_site)
        filter_arg_groups = (
            ()
            if self._filter_predicate_is_none(predicate)
            else self._static_lazy_filter_arg_groups(iterable)
        )
        filter_arg_group_batches, filter_pending_arg_groups, filter_stop_arg_groups = self._static_lazy_filter_arg_group_batches(
            predicate,
            iterable,
            env,
            call_site=call_site,
        )
        local_ref_targets, contained_object_ids = self._filter_result_child_facts(iterable, const_value, env)
        return AbstractValue.of_type(
            f"iter[{element_type}]",
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            lazy_iterator_effects=(
                self._lazy_iterator_effect(
                    "filter_none" if self._filter_predicate_is_none(predicate) else "filter",
                    predicate,
                    [item],
                    [iterable],
                    arg_exprs[1:] if arg_exprs is not None else (),
                    arg_groups=filter_arg_groups,
                    arg_group_batches=filter_arg_group_batches,
                    pending_arg_groups=filter_pending_arg_groups,
                    stop_arg_groups=filter_stop_arg_groups,
                ),
            ),
            const_value=const_value,
            origin="filter",
        )

    def _filter_result_child_facts(
        self,
        iterable: AbstractValue,
        const_value: object,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        if isinstance(const_value, tuple) and len(const_value) in {2, 4}:
            tag, entries = const_value[:2]
            if tag == "iter_static" and isinstance(entries, tuple):
                return self._values_local_ref_targets(entries, env), self._values_contained_object_ids(entries, env)
            if tag == "iter_prefix" and isinstance(entries, tuple):
                tail_facts = self._iter_prefix_tail_child_facts_from_const(const_value)
                if tail_facts is None:
                    tail_facts = self._static_iterable_prefix_tail_child_facts(iterable)
                if tail_facts is None:
                    tail_facts = (
                        self._iter_element_local_ref_targets(iterable),
                        self._iter_element_contained_object_ids(iterable),
                    )
                tail_local_refs, tail_object_ids = tail_facts
                return (
                    self._values_local_ref_targets(entries, env) | tail_local_refs,
                    self._values_contained_object_ids(entries, env) | tail_object_ids,
                )
        return self._iter_element_local_ref_targets(iterable), self._iter_element_contained_object_ids(iterable)

    def _static_lazy_filter_arg_groups(self, iterable: AbstractValue) -> tuple[tuple[AbstractValue, ...], ...]:
        entries = self._static_iterable_entries(iterable)
        if entries is None:
            entries = self._static_iterable_prefix_entries(iterable)
            if entries is None:
                return ()
        return tuple((entry,) for entry in entries)

    def _static_lazy_filter_arg_group_batches(
        self,
        predicate: AbstractValue,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> tuple[
        tuple[tuple[tuple[AbstractValue, ...], ...], ...],
        tuple[tuple[AbstractValue, ...], ...],
        tuple[tuple[AbstractValue, ...], ...],
    ]:
        entries = self._static_iterable_entries(iterable)
        exact_entries = entries is not None
        if entries is None:
            entries = self._static_iterable_prefix_entries(iterable)
        if entries is None:
            return (), (), ()
        if self._filter_predicate_is_none(predicate):
            if entries is None:
                return (), (), ()
            batches: list[tuple[tuple[AbstractValue, ...], ...]] = []
            current: list[tuple[AbstractValue, ...]] = []
            for entry in entries:
                group = (entry,)
                current.append(group)
                truth = self._static_bool_like_value_truth(entry)
                if truth is None:
                    return tuple(batches), tuple(current), ()
                if truth:
                    batches.append(tuple(current))
                    current = []
            return tuple(batches), () if exact_entries else tuple(current), tuple(current) if exact_entries else ()
        batches: list[tuple[tuple[AbstractValue, ...], ...]] = []
        current: list[tuple[AbstractValue, ...]] = []
        for index, entry in enumerate(entries):
            group = (entry,)
            current.append(group)
            result = self._infer_static_callable_item(
                predicate,
                [entry],
                env,
                call_site=f"{call_site or 'filter'}:predicate{index}",
            )
            self._check_bool_like(result, "filter(...) predicate result")
            if not isinstance(result.const_value, bool):
                return tuple(batches), tuple(current), ()
            if result.const_value:
                batches.append(tuple(current))
                current = []
        return tuple(batches), () if exact_entries else tuple(current), tuple(current) if exact_entries else ()

    def _lazy_iterator_effect(
        self,
        kind: str,
        callback: AbstractValue,
        args: list[AbstractValue],
        source_values: list[AbstractValue],
        source_exprs: tuple[Expr, ...],
        *,
        arg_groups: tuple[tuple[AbstractValue, ...], ...] = (),
        arg_group_batches: tuple[tuple[tuple[AbstractValue, ...], ...], ...] = (),
        pending_arg_groups: tuple[tuple[AbstractValue, ...], ...] = (),
        stop_arg_groups: tuple[tuple[AbstractValue, ...], ...] = (),
    ) -> LazyIteratorEffect:
        return LazyIteratorEffect(
            kind=kind,
            callback=callback,
            args=tuple(args),
            arg_exprs=tuple(Literal(index) for index, _ in enumerate(args)),
            arg_groups=arg_groups,
            arg_group_batches=arg_group_batches,
            pending_arg_groups=pending_arg_groups,
            stop_arg_groups=stop_arg_groups,
            source_values=tuple(source_values),
            source_exprs=tuple(
                self._stable_lazy_iterator_source_expr(expr)
                for expr in source_exprs[: len(source_values)]
            ),
        )

    def _stable_lazy_iterator_source_expr(self, expr: Expr) -> Expr:
        if isinstance(expr, (Name, FieldAccess, IndexAccess, Deref)):
            return expr
        return Literal(0)

    def _check_filter_predicate(
        self,
        predicate: AbstractValue,
        item: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> None:
        if self._filter_predicate_is_none(predicate):
            self._check_bool_like(item, "filter(...) item")
            return
        result = self._infer_invoke_with_values(
            predicate,
            [item],
            None,
            env,
            call_site=f"{call_site or 'filter'}:predicate",
        )
        self._check_bool_like(result, "filter(...) predicate result")

    def _static_filter_iter_const(
        self,
        predicate: AbstractValue,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> object:
        entries = self._static_iterable_entries(iterable)
        exact_entries = entries is not None
        if entries is None:
            entries = self._static_iterable_prefix_entries(iterable)
            if entries is None:
                return UNKNOWN_CONST
        filtered: list[AbstractValue] = []
        for index, entry in enumerate(entries):
            if self._filter_predicate_is_none(predicate):
                self._check_bool_like(entry, "filter(...) item")
                truth = self._static_bool_like_value_truth(entry)
                if truth is None:
                    if exact_entries:
                        return UNKNOWN_CONST
                    tail_local_refs, tail_object_ids = self._static_iterable_child_facts_after_prefix(
                        iterable,
                        entries,
                        index,
                        env,
                    )
                    return self._iter_prefix_const(
                        filtered,
                        tail_local_ref_targets=tail_local_refs,
                        tail_contained_object_ids=tail_object_ids,
                        tail_child_facts_known=True,
                    )
                keep = truth
            else:
                result = self._infer_static_callable_item(
                    predicate,
                    [entry],
                    env,
                    call_site=f"{call_site or 'filter'}:predicate{index}",
                )
                self._check_bool_like(result, "filter(...) predicate result")
                if not isinstance(result.const_value, bool):
                    if exact_entries:
                        return UNKNOWN_CONST
                    tail_local_refs, tail_object_ids = self._static_iterable_child_facts_after_prefix(
                        iterable,
                        entries,
                        index,
                        env,
                    )
                    return self._iter_prefix_const(
                        filtered,
                        tail_local_ref_targets=tail_local_refs,
                        tail_contained_object_ids=tail_object_ids,
                        tail_child_facts_known=True,
                    )
                keep = result.const_value
            if keep:
                filtered.append(entry.with_type_set(entry.type_set, origin="filter item"))
        if exact_entries:
            return ("iter_static", tuple(filtered))
        tail_local_refs, tail_object_ids = self._static_iterable_child_facts_after_prefix(
            iterable,
            entries,
            len(entries),
            env,
        )
        return self._iter_prefix_const(
            filtered,
            tail_local_ref_targets=tail_local_refs,
            tail_contained_object_ids=tail_object_ids,
            tail_child_facts_known=True,
        )

    def _filter_predicate_is_none(self, predicate: AbstractValue) -> bool:
        return predicate.type_set == TypeSet.of("NoneType") and predicate.const_value is None

    def _infer_static_callable_item(
        self,
        callback: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> AbstractValue:
        self._static_callable_const_depth += 1
        try:
            return self._infer_invoke_with_values(
                callback,
                args,
                None,
                env,
                call_site=call_site,
            )
        finally:
            self._static_callable_const_depth -= 1

    def _infer_abs_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("abs(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="abs")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if self._primitive_is_numeric(operand_type):
                    const_value = self._static_unary_const("abs", value, operand_type, str(operand_type))
                    result = result.join(
                        AbstractValue.of_type(operand_type, const_value=const_value, origin="abs"),
                        max_members=self.max_variant_members,
                    )
                    continue
                overloaded = self._infer_class_unary_overload("abs", value, operand_type)
                if overloaded is None:
                    invalid.append(operand_type)
                else:
                    result = result.join(overloaded, max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"abs(...) expects numeric, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_round_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {1, 2}:
            raise TypeFlowError("round(...) expects 1 or 2 arguments")
        value = args[0]
        ndigits = args[1] if len(args) == 2 else None
        if ndigits is not None and not self._type_set_assignable_to(ndigits.type_set, "int64"):
            raise TypeFlowError(f"round(...) ndigits expects int64, got {ndigits.type_set.to_storage_type()}")
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="round")
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if not self._primitive_is_numeric(member):
                invalid.append(member)
                continue
            result_type = self._round_result_type(member, has_ndigits=ndigits is not None)
            result = result.join(
                AbstractValue.of_type(
                    result_type,
                    const_value=self._static_round_const(value, ndigits, result_type),
                    origin="round",
                ),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(f"round(...) expects numeric, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _round_result_type(self, value_type: TypeKey, *, has_ndigits: bool) -> str:
        if has_ndigits and value_type in _FLOAT_PRIMITIVES:
            return str(value_type)
        return "int64"

    def _static_round_const(
        self,
        value: AbstractValue,
        ndigits: AbstractValue | None,
        result_type: str,
    ) -> object:
        if value.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if ndigits is not None and ndigits.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if not self._is_static_numeric_const(value.const_value):
            return UNKNOWN_CONST
        if ndigits is not None and not self._is_static_int_const(ndigits.const_value):
            return UNKNOWN_CONST
        try:
            rounded = round(value.const_value) if ndigits is None else round(value.const_value, ndigits.const_value)
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        result_key = parse_type(result_type)
        if result_key in _INTEGER_PRIMITIVES:
            return rounded if self._const_value_fits_type(rounded, result_key) else UNKNOWN_CONST
        if result_key in _FLOAT_PRIMITIVES:
            return float(rounded) if self._const_value_fits_type(rounded, result_key) else UNKNOWN_CONST
        return UNKNOWN_CONST

    def _infer_min_max_call(self, name: str, args: list[AbstractValue]) -> AbstractValue:
        candidates, key, default, is_single_iterable = self._min_max_call_parts(name, args)
        if not candidates:
            raise TypeFlowError(f"{name}(...) expects at least 1 argument")
        if default is not None and not is_single_iterable:
            raise TypeFlowError(f"{name}(...) default is only valid for a single iterable argument")
        if is_single_iterable:
            iterable = candidates[0]
            entries = self._static_iterable_entries(iterable)
            if entries is not None:
                if not entries:
                    if default is not None:
                        return default.with_type_set(default.type_set, origin=f"{name} default")
                    raise TypeFlowError(f"{name}(...) cannot accept a statically empty iterable")
                return self._static_min_max_value(name, entries, key=key, env=TypeEnv())
            prefix_entries = self._static_iterable_prefix_entries(iterable)
            if prefix_entries:
                item = self._iter_element_value_from_storage(iterable, f"{name} item")
                if item.type_set.is_top:
                    tail_result = AbstractValue.unknown(origin=name)
                else:
                    if key is not None:
                        prefix_key_values = tuple(
                            self._infer_static_callable_item(
                                key,
                                [candidate],
                                TypeEnv(),
                                call_site=f"{name}:key-prefix{index}",
                            )
                            for index, candidate in enumerate(prefix_entries)
                        )
                        self._check_higher_order_callable_accepts_all(f"{name} key", key, [item], TypeEnv())
                        key_value = self._infer_invoke_with_values(
                            key,
                            [item],
                            None,
                            TypeEnv(),
                            call_site=f"{name}:key",
                        )
                        self._check_orderable_candidates(f"{name} key", (*prefix_key_values, key_value))
                    else:
                        self._check_orderable_candidates(name, (*prefix_entries, item))
                    tail_result = item.with_type_set(item.type_set, origin=name)
                return self._static_min_max_value(name, prefix_entries, key=key, env=TypeEnv()).join(
                    tail_result,
                    max_members=self.max_variant_members,
                )
            length = self._static_iterable_len(iterable)
            if length == 0:
                if default is not None:
                    return default.with_type_set(default.type_set, origin=f"{name} default")
                raise TypeFlowError(f"{name}(...) cannot accept a statically empty iterable")
            item = self._iter_element_value_from_storage(iterable, f"{name} item")
            if item.type_set.is_top:
                return AbstractValue.unknown(origin=name)
            if key is not None:
                self._check_higher_order_callable_accepts_all(f"{name} key", key, [item], TypeEnv())
                key_value = self._infer_invoke_with_values(
                    key,
                    [item],
                    None,
                    TypeEnv(),
                    call_site=f"{name}:key",
                )
                self._check_orderable_candidates(f"{name} key", (key_value,))
            else:
                self._check_orderable_candidates(name, (item,))
            result = item.with_type_set(item.type_set, origin=name)
            if default is not None and length is None:
                result = result.join(default.with_type_set(default.type_set, origin=f"{name} default"), max_members=self.max_variant_members)
            return result
        return self._static_min_max_value(name, tuple(candidates), key=key, env=TypeEnv())

    def _min_max_call_parts(
        self,
        name: str,
        args: list[AbstractValue],
    ) -> tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None, bool]:
        key: AbstractValue | None = None
        default: AbstractValue | None = None
        candidates = list(args)
        while candidates:
            marker_key = self._min_max_marker_value(candidates[-1], _MIN_MAX_KEY_MARKER)
            marker_default = self._min_max_marker_value(candidates[-1], _MIN_MAX_DEFAULT_MARKER)
            if marker_key is not None:
                if key is not None:
                    raise TypeFlowError(f"{name}(...) got multiple values for argument 'key'")
                key = None if self._value_is_none(marker_key) else marker_key
                candidates.pop()
                continue
            if marker_default is not None:
                if default is not None:
                    raise TypeFlowError(f"{name}(...) got multiple values for argument 'default'")
                default = marker_default
                candidates.pop()
                continue
            break
        return candidates, key, default, len(candidates) == 1

    def _check_orderable_candidates(self, name: str, candidates: tuple[AbstractValue, ...]) -> None:
        invalid: list[str] = []
        for left in candidates:
            if left.type_set.is_top:
                continue
            for right in candidates:
                if right.type_set.is_top:
                    continue
                for left_type in left.type_set.members:
                    for expanded_left in self._binop_candidate_types(left_type):
                        for right_type in right.type_set.members:
                            for expanded_right in self._binop_candidate_types(right_type):
                                if not self._types_support_comparison("<", expanded_left, expanded_right):
                                    invalid.append(f"{expanded_left} < {expanded_right}")
        if invalid:
            raise TypeFlowError(f"{name}(...) values are not orderable: {', '.join(sorted(set(invalid)))}")

    def _static_min_max_value(
        self,
        name: str,
        candidates: tuple[AbstractValue, ...],
        *,
        key: AbstractValue | None = None,
        env: TypeEnv,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        for candidate in candidates:
            result = result.join(candidate.with_type_set(candidate.type_set, origin=name), max_members=self.max_variant_members)
        if key is not None:
            keyed_candidates: list[tuple[AbstractValue, AbstractValue]] = []
            for index, candidate in enumerate(candidates):
                key_value = self._infer_static_callable_item(
                    key,
                    [candidate],
                    env,
                    call_site=f"{name}:key{index}",
                )
                keyed_candidates.append((key_value, candidate))
            self._check_orderable_candidates(f"{name} key", tuple(key for key, _ in keyed_candidates))
            if any(key.const_value is UNKNOWN_CONST for key, _ in keyed_candidates):
                return result
            try:
                chosen = (
                    min(keyed_candidates, key=lambda item: item[0].const_value)[1]
                    if name == "min"
                    else max(keyed_candidates, key=lambda item: item[0].const_value)[1]
                )
            except (TypeError, ValueError):
                return result
            return chosen.with_type_set(chosen.type_set, origin=name)
        self._check_orderable_candidates(name, candidates)
        if any(candidate.const_value is UNKNOWN_CONST for candidate in candidates):
            return result
        try:
            chosen = min(candidates, key=lambda candidate: candidate.const_value) if name == "min" else max(candidates, key=lambda candidate: candidate.const_value)
        except (TypeError, ValueError):
            return result
        return chosen.with_type_set(chosen.type_set, origin=name)

    def _infer_pow_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) not in {2, 3}:
            raise TypeFlowError("pow(...) expects 2 or 3 arguments")
        if len(args) == 3:
            return self._infer_pow_mod_call(args)
        value = self._infer_binop("**", args[0], args[1])
        return value.with_type_set(value.type_set, origin="pow")

    def _infer_pow_mod_call(self, args: list[AbstractValue]) -> AbstractValue:
        base, exp, mod = args
        if base.type_set.is_top or exp.type_set.is_top or mod.type_set.is_top:
            return AbstractValue.unknown(origin="pow")
        result = AbstractValue.bottom()
        invalid: list[str] = []
        for base_type in base.type_set.members:
            for expanded_base in self._binop_candidate_types(base_type):
                for exp_type in exp.type_set.members:
                    for expanded_exp in self._binop_candidate_types(exp_type):
                        for mod_type in mod.type_set.members:
                            for expanded_mod in self._binop_candidate_types(mod_type):
                                result_type = self._pow_mod_result_type(expanded_base, expanded_exp, expanded_mod)
                                if result_type is None:
                                    invalid.append(f"{expanded_base}, {expanded_exp}, {expanded_mod}")
                                    continue
                                result = result.join(
                                    AbstractValue.of_type(
                                        result_type,
                                        const_value=self._static_pow_mod_const(base, exp, mod, parse_type(result_type)),
                                        origin="pow",
                                    ),
                                    max_members=self.max_variant_members,
                                )
        if invalid:
            raise TypeFlowError(f"pow(...) with modulo expects integer primitive arguments, got possible type(s): {', '.join(sorted(set(invalid)))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _pow_mod_result_type(self, base_type: TypeKey, exp_type: TypeKey, mod_type: TypeKey) -> str | None:
        if base_type not in _INTEGER_PRIMITIVES or exp_type not in _INTEGER_PRIMITIVES or mod_type not in _INTEGER_PRIMITIVES:
            return None
        return self._modulo_result_type(base_type, mod_type)

    def _static_pow_mod_const(
        self,
        base: AbstractValue,
        exp: AbstractValue,
        mod: AbstractValue,
        result_type: TypeKey,
    ) -> object:
        if mod.const_value == 0 and self._is_static_int_const(mod.const_value):
            raise TypeFlowError("pow(...) modulo by zero")
        if (
            not self._is_static_int_const(base.const_value)
            or not self._is_static_int_const(exp.const_value)
            or not self._is_static_int_const(mod.const_value)
        ):
            return UNKNOWN_CONST
        try:
            value = pow(base.const_value, exp.const_value, mod.const_value)
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return value if self._const_value_fits_type(value, result_type) else UNKNOWN_CONST

    def _infer_divmod_call(self, args: list[AbstractValue], *, call_site: str | None = None) -> AbstractValue:
        if len(args) != 2:
            raise TypeFlowError("divmod(...) expects 2 arguments")
        site_prefix = call_site or "divmod"
        quotient = self._infer_binop("//", args[0], args[1], site_key=f"{site_prefix}:quotient")
        remainder = self._infer_binop("%", args[0], args[1], site_key=f"{site_prefix}:remainder")
        return self._tuple_literal_from_values([quotient, remainder])

    def _infer_ord_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("ord(...) expects 1 argument")
        value = args[0]
        if not self._type_set_assignable_to(value.type_set, "str"):
            raise TypeFlowError(f"ord(...) expects str, got {value.type_set.to_storage_type()}")
        const_value: object = UNKNOWN_CONST
        if isinstance(value.const_value, str):
            if len(value.const_value) != 1:
                raise TypeFlowError("ord(...) expects a single Unicode scalar")
            const_value = ord(value.const_value)
        return AbstractValue.of_type("int64", const_value=const_value, origin="ord")

    def _infer_chr_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("chr(...) expects 1 argument")
        value = args[0]
        if not self._type_set_assignable_to(value.type_set, "int64"):
            raise TypeFlowError(f"chr(...) expects int64, got {value.type_set.to_storage_type()}")
        const_value: object = UNKNOWN_CONST
        if self._is_static_int_const(value.const_value):
            if not self._is_valid_unicode_scalar(value.const_value):
                raise TypeFlowError(f"chr(...) expects a valid Unicode scalar, got {value.const_value!r}")
            const_value = chr(value.const_value)
        return AbstractValue.of_type("str", const_value=const_value, origin="chr")

    def _is_valid_unicode_scalar(self, value: int) -> bool:
        return 0 <= value <= 0x10FFFF and not 0xD800 <= value <= 0xDFFF

    def _infer_print_call(self, args: list[AbstractValue]) -> AbstractValue:
        args, sep, end = self._print_call_parts(args)
        for arg in args:
            converted = self._infer_str_constructor_call([arg])
            if converted.type_set.is_bottom:
                return AbstractValue.bottom()
        if sep is not None:
            self._check_print_separator(sep, "sep")
        if end is not None:
            self._check_print_separator(end, "end")
        return AbstractValue.of_type("NoneType", origin="print")

    def _check_print_separator(self, value: AbstractValue, name: str) -> None:
        if value.type_set.is_top:
            return
        valid = {parse_type("str"), parse_type("NoneType")}
        invalid = [member for member in value.type_set.members if member not in valid]
        if invalid:
            raise TypeFlowError(f"print {name} expects str or NoneType, got possible type(s): {', '.join(str(item) for item in sorted(invalid))}")

    def _direct_primitive_constructor_type(self, name: str) -> TypeKey | None:
        try:
            typ = parse_type(name)
        except ValueError:
            return None
        if typ in _INTEGER_LIKE_PRIMITIVES or typ in _FLOAT_PRIMITIVES:
            return typ
        return None

    def _infer_direct_primitive_constructor_call(self, typ: TypeKey, args: list[AbstractValue]) -> AbstractValue:
        if typ == parse_type("bool"):
            return self._infer_bool_constructor_call(args)
        if len(args) > 1:
            raise TypeFlowError(f"{typ}(...) expects 0 or 1 arguments")
        if not args:
            return self._primitive_zero_value(typ)
        coerced = self._coerce_numeric_value_to_declared_primitive((typ,), args[0])
        if coerced is None:
            raise TypeFlowError(f"{typ}(...) expects numeric primitive, got {args[0].type_set.to_storage_type()}")
        return coerced.with_type_set(coerced.type_set, origin=f"{typ} constructor")

    def _infer_none_type_constructor_call(self, args: list[AbstractValue]) -> AbstractValue:
        if args:
            raise TypeFlowError("NoneType(...) expects 0 arguments")
        return self._primitive_zero_value(parse_type("NoneType"))

    def _infer_bool_constructor_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) > 1:
            raise TypeFlowError("bool(...) expects 0 or 1 arguments")
        if not args:
            return self._primitive_zero_value(parse_type("bool"))
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="bool constructor")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if self._primitive_is_numeric(member):
                coerced = self._coerce_numeric_value_to_declared_primitive((parse_type("bool"),), value.with_type_set(TypeSet.of(member), origin="bool constructor"))
                if coerced is None:
                    invalid.append(member)
                else:
                    result = result.join(coerced.with_type_set(coerced.type_set, origin="bool constructor"), max_members=self.max_variant_members)
                continue
            overloaded = self._infer_class_bool_overload(value, member)
            if overloaded is None:
                invalid.append(member)
                continue
            if not self._type_set_assignable_to(overloaded.type_set, "bool"):
                raise TypeFlowError(f"bool(...) method '__bool__' must return bool, got {overloaded.type_set.to_storage_type()}")
            result = result.join(overloaded.with_type_set(overloaded.type_set, origin="bool constructor"), max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"bool(...) expects numeric primitive or __bool__ method, got {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_str_constructor_call(self, args: list[AbstractValue]) -> AbstractValue:
        if len(args) > 1:
            raise TypeFlowError("str(...) expects 0 or 1 arguments")
        if not args:
            return AbstractValue.of_type("str", const_value="", origin="str constructor")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("str", origin="str constructor")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.PRIMITIVE:
                primitive = self._infer_dunder_str_method(value.with_type_set(TypeSet.of(member), origin="str constructor"), [])
                if primitive is None:
                    invalid.append(member)
                else:
                    result = result.join(primitive.with_type_set(primitive.type_set, origin="str constructor"), max_members=self.max_variant_members)
                continue
            overloaded = self._infer_class_str_overload(value, member)
            if overloaded is None:
                invalid.append(member)
            else:
                result = result.join(overloaded.with_type_set(overloaded.type_set, origin="str constructor"), max_members=self.max_variant_members)
        if invalid:
            raise TypeFlowError(f"str(...) is not valid for possible type(s): {', '.join(str(item) for item in sorted(invalid))}")
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_repr_call(self, name: str, args: list[AbstractValue]) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("str", origin=name)
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            narrowed = value.with_type_set(TypeSet.of(member), origin=f"{name} receiver")
            if member.kind == TypeKind.CLASS:
                overloaded = self._infer_class_str_like_overload(name, "__repr__", narrowed, member)
                if overloaded is None:
                    raise TypeFlowError(f"{name}(...) is not valid for class {member}; missing __repr__(self) -> str")
                if name == "ascii" and isinstance(overloaded.const_value, str):
                    overloaded = replace(overloaded, const_value=overloaded.const_value.encode("ascii", "backslashreplace").decode("ascii"))
                result = result.join(overloaded.with_type_set(overloaded.type_set, origin=name), max_members=self.max_variant_members)
                continue
            result = result.join(
                AbstractValue.of_type(
                    "str",
                    const_value=self._static_repr_const(name, narrowed),
                    origin=name,
                ),
                max_members=self.max_variant_members,
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _static_repr_const(self, name: str, value: AbstractValue) -> object:
        if value.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if isinstance(value.const_value, (int, float, str, bool)) or value.const_value is None:
            return ascii(value.const_value) if name == "ascii" else repr(value.const_value)
        return UNKNOWN_CONST

    def _infer_container_constructor_call(
        self,
        name: str,
        args: list[AbstractValue],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        if name == "dict":
            return self._infer_dict_constructor_call(args, call_site=call_site)
        if len(args) > 1:
            raise TypeFlowError(f"{name}(...) expects 0 or 1 arguments")
        if name == "tuple":
            if not args:
                return self._tuple_literal_from_values([])
            entries = self._static_iterable_entries(args[0])
            if entries is not None:
                return self._tuple_literal_from_values(list(entries))
            if not args[0].type_set.is_top and len(args[0].type_set.members) == 1:
                typ = next(iter(args[0].type_set.members))
                if typ.kind == TypeKind.TUPLE:
                    return args[0].with_type_set(args[0].type_set, origin="tuple constructor")
            dynamic_entries = self._dynamic_tuple_entries_from_sized_iterable(args[0])
            if dynamic_entries is not None:
                return self._tuple_literal_from_values(list(dynamic_entries))
            raise TypeFlowError("tuple(...) requires a statically sized iterable")
        if not args:
            return AbstractValue.of_type(
                f"{name}[unknown]",
                object_ids=(call_site,) if call_site is not None else (),
                const_value=(),
                origin=f"{name} constructor",
            )
        element_set = self._iter_element_type_set(args[0])
        element_storage_type = self._container_constructor_element_storage(name, args[0], element_set)
        if name == "set":
            self._check_hashable_type_set(TypeSet.from_iterable(type_members_from_storage_type(element_storage_type)), "set element")
        result = AbstractValue.of_type(
            f"{name}[{element_storage_type}]",
            object_ids=(call_site,) if call_site is not None else (),
            local_ref_targets=args[0].local_ref_targets,
            contained_object_ids=self._iter_element_contained_object_ids(args[0]),
            origin=f"{name} constructor",
        )
        entries = self._static_iterable_entries(args[0])
        if entries is None:
            if name == "list":
                dynamic_entries = self._dynamic_entries_from_sized_iterable(args[0], "list constructor")
                if dynamic_entries is not None:
                    return replace(
                        result,
                        local_ref_targets=self._values_local_ref_targets(dynamic_entries),
                        contained_object_ids=self._values_contained_object_ids(dynamic_entries),
                        const_value=dynamic_entries,
                    )
                prefix = self._static_iterable_prefix_entries(args[0])
                if prefix is not None:
                    return replace(
                        result,
                        local_ref_targets=args[0].local_ref_targets | self._values_local_ref_targets(prefix),
                        contained_object_ids=args[0].contained_object_ids | self._values_contained_object_ids(prefix),
                        const_value=self._list_prefix_const_preserving_tail(args[0], prefix),
                    )
            if name == "set":
                dynamic_entries = self._dynamic_entries_from_sized_iterable(args[0], "set constructor")
                if dynamic_entries is not None:
                    set_entries = _join_static_set_entries(
                        (),
                        tuple(
                            self._static_set_maybe_present_entry(item)
                            if item.const_value is UNKNOWN_CONST
                            else item
                            for item in dynamic_entries
                        ),
                    )
                    return replace(
                        result,
                        local_ref_targets=args[0].local_ref_targets | self._values_local_ref_targets(set_entries),
                        contained_object_ids=args[0].contained_object_ids | self._values_contained_object_ids(set_entries),
                        const_value=set_entries,
                    )
                set_prefix_entries = self._static_set_prefix_update_entries((), args[0])
                if set_prefix_entries is None:
                    return result
                return replace(
                    result,
                    local_ref_targets=args[0].local_ref_targets | self._values_local_ref_targets(set_prefix_entries),
                    contained_object_ids=args[0].contained_object_ids | self._values_contained_object_ids(set_prefix_entries),
                    const_value=set_prefix_entries,
                )
            return result
        if name == "set":
            entries = _join_static_set_entries((), entries)
        return replace(
            result,
            local_ref_targets=self._values_local_ref_targets(entries),
            contained_object_ids=self._values_contained_object_ids(entries),
            const_value=entries,
        )

    def _dynamic_tuple_entries_from_sized_iterable(
        self,
        source: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        return self._dynamic_entries_from_sized_iterable(source, "tuple constructor")

    def _dynamic_entries_from_sized_iterable(
        self,
        source: AbstractValue,
        origin: str,
    ) -> tuple[AbstractValue, ...] | None:
        length = self._static_iterable_len(source)
        if length is None or length > self.max_static_iter_entries:
            return None
        if not self._can_expand_dynamic_sized_iterable(source):
            return None
        element_set = self._iter_element_type_set(source)
        element_storage_type = self._iter_element_storage_type(source, element_set)
        return tuple(
            self._iter_element_value_from_storage(
                source,
                f"{origin} item {index}",
                element_storage_type,
            )
            for index in range(length)
        )

    def _static_or_dynamic_sized_iterable_entries(
        self,
        source: AbstractValue,
        origin: str,
    ) -> tuple[AbstractValue, ...] | None:
        entries = self._static_iterable_entries(source)
        if entries is not None:
            return entries
        return self._dynamic_entries_from_sized_iterable(source, origin)

    def _can_expand_dynamic_sized_iterable(self, source: AbstractValue) -> bool:
        if source.type_set.is_top or source.type_set.is_bottom:
            return False
        for member in source.type_set.members:
            if member.kind == TypeKind.TUPLE:
                continue
            if member.kind == TypeKind.ARRAY and self._static_len_value(source, member) is not None:
                continue
            if member.kind == TypeKind.ITER and self._static_iter_len_value(source) is not None:
                continue
            return False
        return True

    def _container_constructor_element_storage(
        self,
        name: str,
        source: AbstractValue,
        fallback: TypeSet,
    ) -> str:
        if source.storage_type is None:
            return fallback.to_storage_type()
        storage = parse_type(source.storage_type)
        if storage.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY, TypeKind.ITER, TypeKind.DICT_KEYS, TypeKind.DICT_VALUES} and storage.args:
            return str(storage.args[0])
        if storage.kind == TypeKind.DICT and len(storage.args) == 2:
            return str(storage.args[0])
        if storage.kind == TypeKind.DICT_ITEMS and len(storage.args) == 2:
            return str(TypeKey(TypeKind.TUPLE, args=(storage.args[0], storage.args[1])))
        if name == "list" and storage.kind == TypeKind.TUPLE:
            return TypeSet.from_iterable(storage.args).to_storage_type()
        return fallback.to_storage_type()

    def _infer_dict_constructor_call(
        self,
        args: list[AbstractValue],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        object_ids = (call_site,) if call_site is not None else ()
        if not args:
            return AbstractValue.of_type(
                "dict[unknown, unknown]",
                object_ids=object_ids,
                const_value=(),
                origin="dict constructor",
            )
        if len(args) > 1:
            return self._infer_multi_source_dict_constructor_call(args, object_ids)
        source = args[0]
        result = AbstractValue.bottom()
        handled = False
        for typ in source.type_set.members:
            if typ.kind == TypeKind.DICT and len(typ.args) == 2:
                handled = True
                key_type, value_type = self._dict_constructor_storage_types(source, typ.args[0], typ.args[1])
                self._check_hashable_type(key_type, "dict key")
                entries = self._static_dict_entries(source)
                local_ref_targets = source.local_ref_targets
                const_value: object = UNKNOWN_CONST
                if entries is not None:
                    const_value = entries
                    local_ref_targets = local_ref_targets | self._values_local_ref_targets(value for _, value in entries)
                contained_object_ids = source.contained_object_ids
                if entries is not None:
                    contained_object_ids = contained_object_ids | self._values_contained_object_ids(value for _, value in entries)
                result = result.join(
                    AbstractValue.of_type(
                        f"dict[{key_type}, {value_type}]",
                        object_ids=object_ids,
                        local_ref_targets=local_ref_targets,
                        contained_object_ids=contained_object_ids,
                        const_value=const_value,
                        origin="dict constructor",
                    ),
                    max_members=self.max_variant_members,
                )
                continue
            pair_type = self._dict_constructor_pair_type(typ)
            if pair_type is None:
                continue
            handled = True
            key_type, value_type = pair_type
            key_type, value_type = self._dict_constructor_storage_types(source, key_type, value_type)
            self._check_hashable_type(key_type, "dict key")
            value = AbstractValue.of_type(
                f"dict[{key_type}, {value_type}]",
                object_ids=object_ids,
                local_ref_targets=source.local_ref_targets,
                contained_object_ids=source.contained_object_ids,
                origin="dict constructor",
            )
            entries = self._static_dict_constructor_entries(source)
            if entries is None:
                entries = self._static_dict_prefix_update_entries((), source)
            if entries is not None:
                value = replace(
                    value,
                    const_value=entries,
                    local_ref_targets=source.local_ref_targets | self._values_local_ref_targets(item for _, item in entries),
                    contained_object_ids=source.contained_object_ids | self._values_contained_object_ids(item for _, item in entries),
                )
            result = result.join(value, max_members=self.max_variant_members)
        if handled:
            return result
        if source.type_set.is_top:
            return AbstractValue.of_type(
                "dict[unknown, unknown]",
                object_ids=object_ids,
                local_ref_targets=source.local_ref_targets,
                contained_object_ids=source.contained_object_ids,
                origin="dict constructor",
            )
        raise TypeFlowError("dict(...) expects a dict or iterable of key/value pairs")

    def _infer_multi_source_dict_constructor_call(
        self,
        args: list[AbstractValue],
        object_ids: tuple[str, ...],
    ) -> AbstractValue:
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        local_ref_targets: frozenset[str] = frozenset()
        contained_object_ids: frozenset[str] = frozenset()
        static_entries: tuple[tuple[object, AbstractValue], ...] = ()
        static_known = True
        for source in args:
            source_handled = False
            source_key_set = TypeSet.bottom()
            source_value_set = TypeSet.bottom()
            for typ in source.type_set.members:
                update_types = self._dict_update_source_key_value_types(source, typ)
                if update_types is None:
                    continue
                source_handled = True
                key_type, value_type = update_types
                self._check_hashable_type(key_type, "dict key")
                source_key_set = source_key_set.join(TypeSet.of(key_type), max_members=self.max_variant_members)
                source_value_set = source_value_set.join(TypeSet.of(value_type), max_members=self.max_variant_members)
            if not source_handled:
                if source.type_set.is_top:
                    source_key_set = TypeSet.of("unknown")
                    source_value_set = TypeSet.of("unknown")
                else:
                    raise TypeFlowError("dict(...) expects a dict or iterable of key/value pairs")
            key_set = key_set.join(source_key_set, max_members=self.max_variant_members)
            value_set = value_set.join(source_value_set, max_members=self.max_variant_members)
            local_ref_targets = local_ref_targets | source.local_ref_targets
            contained_object_ids = contained_object_ids | source.contained_object_ids
            entries = self._static_dict_entries(source)
            if entries is None:
                entries = self._static_dict_constructor_entries(source)
            if entries is None:
                prefix_entries = self._static_dict_prefix_update_entries(static_entries, source)
                if prefix_entries is not None:
                    local_ref_targets = local_ref_targets | self._values_local_ref_targets(value for _, value in prefix_entries)
                    contained_object_ids = contained_object_ids | self._values_contained_object_ids(value for _, value in prefix_entries)
                    static_entries = prefix_entries
                    continue
            if entries is None:
                dynamic_entry = self._static_dict_dynamic_update_entry(static_entries, source)
                if dynamic_entry is None:
                    static_known = False
                    continue
                entries = (dynamic_entry,)
            local_ref_targets = local_ref_targets | self._values_local_ref_targets(value for _, value in entries)
            contained_object_ids = contained_object_ids | self._values_contained_object_ids(value for _, value in entries)
            merged_entries: tuple[tuple[object, AbstractValue], ...] = static_entries
            merge_failed = False
            for key, value in entries:
                if _is_dynamic_dict_key_marker(key):
                    key_value = AbstractValue.from_type_set(_dynamic_dict_key_type_set(key), origin="dict constructor dynamic key")
                    if not self._static_dict_dynamic_key_cannot_match(merged_entries, key_value):
                        merge_failed = True
                        break
                    merged_entries = _normalize_static_dict_entries((*merged_entries, (key, value)))
                    continue
                merged_entries = tuple((existing_key, existing_value) for existing_key, existing_value in merged_entries if existing_key != key)
                merged_entries = (*merged_entries, (key, value))
            if merge_failed:
                static_known = False
                continue
            static_entries = merged_entries
        key_type = key_set.to_storage_type() if not key_set.is_bottom else "unknown"
        value_type = value_set.to_storage_type() if not value_set.is_bottom else "unknown"
        return AbstractValue.of_type(
            f"dict[{key_type}, {value_type}]",
            object_ids=object_ids,
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            const_value=static_entries if static_known else UNKNOWN_CONST,
            origin="dict constructor",
        )

    def _dict_constructor_storage_types(
        self,
        source: AbstractValue,
        fallback_key: TypeKey,
        fallback_value: TypeKey,
    ) -> tuple[TypeKey, TypeKey]:
        if source.storage_type is None:
            return fallback_key, fallback_value
        storage = parse_type(source.storage_type)
        if storage.kind in {TypeKind.DICT, TypeKind.DICT_ITEMS} and len(storage.args) == 2:
            return storage.args[0], storage.args[1]
        if storage.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY, TypeKind.ITER} and storage.args:
            pair_type = self._dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        if storage.kind == TypeKind.TUPLE:
            pair_type = self._dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        return fallback_key, fallback_value

    def _dict_constructor_pair_type(self, typ: TypeKey) -> tuple[TypeKey, TypeKey] | None:
        if self._is_ref_like_type(typ):
            inner = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            if len(inner.members) != 1:
                return None
            return self._dict_constructor_pair_type(next(iter(inner.members)))
        if typ.kind == TypeKind.DICT_ITEMS and len(typ.args) == 2:
            return typ.args[0], typ.args[1]
        if typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.ITER,
        } and typ.args:
            element_members = type_members_from_storage_type(typ.args[0])
        elif typ.kind == TypeKind.TUPLE:
            element_members = typ.args
        else:
            return None
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        for element_type in element_members:
            if element_type.kind != TypeKind.TUPLE or len(element_type.args) != 2:
                return None
            key_set = key_set.join(TypeSet.of(element_type.args[0]), max_members=self.max_variant_members)
            value_set = value_set.join(TypeSet.of(element_type.args[1]), max_members=self.max_variant_members)
        if key_set.is_bottom or value_set.is_bottom:
            return None
        return parse_type(key_set.to_storage_type()), parse_type(value_set.to_storage_type())

    def _static_dict_constructor_entries(self, source: AbstractValue) -> tuple[tuple[object, AbstractValue], ...] | None:
        entries = self._static_or_dynamic_sized_iterable_entries(source, "dict constructor")
        if entries is None:
            return None
        dict_entries: list[tuple[object, AbstractValue]] = []
        for entry in entries:
            pair = self._static_pair_values(entry)
            if pair is None:
                return None
            key_value, item_value = pair
            if not _is_static_dict_key(key_value.const_value):
                if key_value.const_value is UNKNOWN_CONST:
                    dict_entries.append((_dynamic_dict_key_marker(key_value), item_value))
                    continue
                return None
            dict_entries.append((key_value.const_value, item_value))
        return _normalize_static_dict_entries(tuple(dict_entries))

    def _static_pair_values(self, value: AbstractValue) -> tuple[AbstractValue, AbstractValue] | None:
        entries = self._static_tuple_entries(value)
        if entries is not None:
            if len(entries) != 2:
                return None
            return entries[0], entries[1]
        if value.const_value is UNKNOWN_CONST and not value.type_set.is_top and len(value.type_set.members) == 1:
            typ = next(iter(value.type_set.members))
            if typ.kind == TypeKind.TUPLE and len(typ.args) == 2:
                return (
                    AbstractValue.of_type(str(typ.args[0]), origin="dict constructor key"),
                    AbstractValue.of_type(str(typ.args[1]), origin="dict constructor value"),
                )
        runtime_const = self._tuple_runtime_const(value)
        if not isinstance(runtime_const, tuple) or len(runtime_const) != 2:
            return None
        if any(item is UNKNOWN_CONST for item in runtime_const):
            return None
        if value.type_set.is_top or len(value.type_set.members) != 1:
            key_type = literal_type(runtime_const[0])
            value_type = literal_type(runtime_const[1])
        else:
            typ = next(iter(value.type_set.members))
            if typ.kind != TypeKind.TUPLE or len(typ.args) != 2:
                return None
            key_type = str(typ.args[0])
            value_type = str(typ.args[1])
        return (
            AbstractValue.of_type(key_type, const_value=runtime_const[0], origin="dict constructor key"),
            AbstractValue.of_type(value_type, const_value=runtime_const[1], origin="dict constructor value"),
        )

    def _infer_class_str_overload(self, value: AbstractValue, value_type: TypeKey) -> AbstractValue | None:
        return self._infer_class_str_like_overload("str", "__str__", value, value_type)

    def _infer_class_str_like_overload(
        self,
        builtin_name: str,
        method_name: str,
        value: AbstractValue,
        value_type: TypeKey,
    ) -> AbstractValue | None:
        receiver = value.with_type_set(TypeSet.of(value_type), origin=f"{builtin_name} receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(value_type):
            methods = self._lookup_methods(class_def, method_name)
            if not methods:
                continue
            for method in methods:
                narrowed = self._narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                str_value = self._solve_method_summary(class_def, method, narrowed[0], [])
                if not self._type_set_assignable_to(str_value.type_set, "str"):
                    raise TypeFlowError(f"{builtin_name}(...) method '{method_name}' must return str, got {str_value.type_set.to_storage_type()}")
                result = result.join(str_value, max_members=self.max_variant_members)
        return result if matched else None

    def _type_object_call_target(self, name: str, env: TypeEnv) -> AbstractValue | None:
        binding = env.lookup(name)
        if binding is None or not binding.initialized or binding.deleted or binding.moved:
            return None
        if self._is_type_object_value(binding.value):
            return binding.value
        return None

    def _infer_type_object_call_named(
        self,
        name: str,
        type_object: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        for typ in self._type_object_constructible_primitive_types(name, type_object):
            result = result.join(
                self._infer_type_object_primitive_constructor_call(typ, args, kwargs),
                max_members=self.max_variant_members,
            )
        for class_name in self._type_object_constructible_class_names(name, type_object):
            expr = NewObject(class_name, tuple(), tuple(), tuple())
            constructed = self._infer_new_object_with_values(
                expr,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                allocation_site_key=("type-object-call", call_site, class_name),
            )
            result = result.join(constructed, max_members=self.max_variant_members)
        return result

    def _infer_type_object_primitive_constructor_call(
        self,
        typ: TypeKey,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> AbstractValue:
        if kwargs:
            raise TypeFlowError(f"type-object call target '{typ}' does not accept keyword arguments")
        if typ == parse_type("str"):
            return self._infer_str_constructor_call(args)
        if typ == parse_type("NoneType"):
            return self._infer_none_type_constructor_call(args)
        return self._infer_direct_primitive_constructor_call(typ, args)

    def _type_object_constructible_primitive_types(self, name: str, type_object: AbstractValue) -> tuple[TypeKey, ...]:
        result: list[TypeKey] = []
        for member in sorted(self._type_object_value_members(type_object), key=str):
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                continue
            target = member.args[0]
            if self._primitive_zero_const(target) is not UNKNOWN_CONST:
                result.append(target)
        return tuple(result)

    def _primitive_zero_value(self, typ: TypeKey) -> AbstractValue:
        return AbstractValue.of_type(typ, const_value=self._primitive_zero_const(typ), origin=f"type object zero {typ}")

    def _primitive_zero_const(self, typ: TypeKey) -> object:
        if typ in _INTEGER_PRIMITIVES:
            return 0
        if typ in _FLOAT_PRIMITIVES:
            return 0.0
        if typ == parse_type("bool"):
            return False
        if typ == parse_type("str"):
            return ""
        if typ == parse_type("NoneType"):
            return None
        return UNKNOWN_CONST

    def _type_object_constructible_class_names(self, name: str, type_object: AbstractValue) -> tuple[str, ...]:
        class_names: list[str] = []
        invalid: list[str] = []
        for member in sorted(self._type_object_value_members(type_object), key=str):
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                invalid.append(str(member))
                continue
            target = member.args[0]
            class_name = str(target)
            if self._primitive_zero_const(target) is not UNKNOWN_CONST:
                continue
            if self._is_interface_type(target):
                dispatch_classes = self._type_object_dispatch_classes_for_target(target)
                if not dispatch_classes:
                    invalid.append(str(member))
                    continue
                class_names.extend(
                    self._constructible_class_name_for_type_object_target(target, class_def)
                    for class_def in dispatch_classes
                )
                continue
            if target.kind == TypeKind.CLASS and self._lookup_class_by_name(class_name) is not None:
                class_names.append(class_name)
                continue
            invalid.append(str(member))
        if invalid:
            raise TypeFlowError(f"type-object call target '{name}' contains non-constructible type object(s): {', '.join(invalid)}")
        return tuple(dict.fromkeys(class_names))

    def _constructible_class_name_for_type_object_target(self, target: TypeKey, class_def: ClassDef) -> str:
        if target.kind == TypeKind.CLASS and self._lookup_class_by_name(str(target)) is class_def:
            return str(target)
        return self._qualified_class_name(class_def)

    def _supports_len(self, typ: TypeKey) -> bool:
        if self._is_ref_like_type(typ):
            inner_types = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            return all(self._supports_len(inner) for inner in inner_types.members)
        return typ == parse_type("str") or typ == parse_type("range") or typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.TUPLE,
            TypeKind.DICT,
            TypeKind.ARRAY,
            TypeKind.ITER,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }

    def _static_len_value(self, value: AbstractValue, typ: TypeKey) -> int | None:
        if typ.kind == TypeKind.TUPLE:
            return len(typ.args)
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST}:
            entries = self._static_list_entries(value)
            return None if entries is None else len(entries)
        if typ.kind == TypeKind.SET:
            entries = self._static_list_entries(value)
            if entries is None or any(self._static_set_entry_maybe_present(entry) for entry in entries):
                return None
            return len(entries)
        if typ.kind == TypeKind.ARRAY:
            entries = self._static_list_entries(value)
            if entries is not None:
                return len(entries)
            if typ.name is not None and typ.name.isdigit():
                return int(typ.name)
            return None
        if typ.kind == TypeKind.DICT:
            entries = self._static_dict_entries(value)
            if entries is None or any(_is_dynamic_dict_key_marker(key) for key, _ in entries):
                return None
            return len({key for key, _ in entries})
        if typ.kind in {TypeKind.DICT_KEYS, TypeKind.DICT_VALUES, TypeKind.DICT_ITEMS}:
            entries = self._static_dict_view_entries(value)
            if entries is None or any(_is_dynamic_dict_key_marker(key) for key, _ in entries):
                return None
            return len({key for key, _ in entries})
        if typ.kind == TypeKind.ITER:
            return self._static_iter_len_value(value)
        if typ == parse_type("range"):
            bounds = self._static_range_bounds(value)
            if bounds is None:
                return None
            try:
                return len(range(*bounds))
            except ValueError:
                return None
        if typ == parse_type("str") and isinstance(value.const_value, str):
            return len(value.const_value.encode("utf-8"))
        return None

    def _static_iter_len_value(self, value: AbstractValue) -> int | None:
        entries = self._static_iter_entries(value)
        if entries is not None:
            return len(entries)
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 2:
            return None
        marker, length = value.const_value
        if marker != "iter_len" or not isinstance(length, int) or isinstance(length, bool):
            return None
        return length

    def _static_iter_const(self, value: AbstractValue) -> object:
        entries = self._static_iterable_entries(value)
        if entries is not None:
            return ("iter_static", entries)
        prefix_entries = self._static_iterable_prefix_entries(value)
        if prefix_entries is not None:
            tail_facts = self._static_iterable_prefix_tail_child_facts(value)
            if tail_facts is None:
                return self._iter_prefix_const(prefix_entries)
            tail_local_ref_targets, tail_contained_object_ids = tail_facts
            return self._iter_prefix_const(
                prefix_entries,
                tail_local_ref_targets=tail_local_ref_targets,
                tail_contained_object_ids=tail_contained_object_ids,
                tail_child_facts_known=True,
            )
        length = self._static_iterable_len(value)
        return ("iter_len", length) if length is not None else UNKNOWN_CONST

    def _static_enumerate_iter_const(self, value: AbstractValue, start: AbstractValue) -> object:
        static_start = start.const_value if isinstance(start.const_value, int) and not isinstance(start.const_value, bool) else None
        entries = self._static_iterable_entries(value)
        if entries is not None:
            enumerated = tuple(self._static_enumerate_entry(index, entry, static_start) for index, entry in enumerate(entries))
            return ("iter_static", enumerated)
        prefix_entries = self._static_iterable_prefix_entries(value)
        if prefix_entries is not None:
            enumerated_prefix = tuple(
                self._static_enumerate_entry(index, entry, static_start)
                for index, entry in enumerate(prefix_entries)
            )
            tail_facts = self._static_iterable_prefix_tail_child_facts(value)
            if tail_facts is None:
                return self._iter_prefix_const(enumerated_prefix)
            tail_local_ref_targets, tail_contained_object_ids = tail_facts
            return self._iter_prefix_const(
                enumerated_prefix,
                tail_local_ref_targets=tail_local_ref_targets,
                tail_contained_object_ids=tail_contained_object_ids,
                tail_child_facts_known=True,
            )
        dynamic_entries = self._dynamic_entries_from_sized_iterable(value, "enumerate")
        if dynamic_entries is not None:
            enumerated = tuple(
                self._static_enumerate_entry(index, entry, static_start)
                for index, entry in enumerate(dynamic_entries)
            )
            return ("iter_static", enumerated)
        length = self._static_iterable_len(value)
        return ("iter_len", length) if length is not None else UNKNOWN_CONST

    def _static_enumerate_entry(
        self,
        index: int,
        entry: AbstractValue,
        static_start: int | None,
    ) -> AbstractValue:
        index_value = AbstractValue.of_type(
            "int64",
            const_value=static_start + index if static_start is not None else UNKNOWN_CONST,
            origin="enumerate index",
        )
        values = (index_value, entry)
        const_value = self._tuple_const_from_values(values)
        if static_start is None and const_value is UNKNOWN_CONST:
            const_value = ("tuple_static", UNKNOWN_CONST, values)
        return AbstractValue.of_type(
            f"tuple[int64, {entry.type_set.to_storage_type()}]",
            local_ref_targets=entry.local_ref_targets,
            contained_object_ids=self._values_contained_object_ids(values),
            const_value=const_value,
            origin="enumerate item",
        )

    def _static_zip_iter_const(self, values: list[AbstractValue], env: TypeEnv) -> object:
        if not values:
            return ("iter_static", ())
        lengths = [self._static_iterable_len(value) for value in values]
        if any(length == 0 for length in lengths if length is not None):
            return ("iter_static", ())
        entry_sets: list[tuple[AbstractValue, ...]] = []
        prefix_sets: list[tuple[AbstractValue, ...]] = []
        for value in values:
            entries = self._static_iterable_entries(value)
            if entries is None:
                prefix_entries = self._static_iterable_prefix_entries(value)
                if prefix_entries is not None:
                    prefix_sets.append(prefix_entries)
                    continue
                if all(length is not None for length in lengths):
                    return ("iter_len", min(lengths))
                return UNKNOWN_CONST
            entry_sets.append(entries)
            prefix_sets.append(entries)
        if len(entry_sets) != len(values):
            min_prefix = min((len(entries) for entries in prefix_sets), default=0)
            if min_prefix <= 0:
                if all(length is not None for length in lengths):
                    return ("iter_len", min(lengths))
                return UNKNOWN_CONST
            known_lengths = [length for length in lengths if length is not None]
            if known_lengths and min(known_lengths) <= min_prefix:
                return ("iter_static", self._static_zip_entries(prefix_sets, min(known_lengths)))
            tail_local_refs, tail_object_ids = self._static_zip_tail_child_facts(values, prefix_sets, min_prefix, env)
            return self._iter_prefix_const(
                self._static_zip_entries(prefix_sets, min_prefix),
                tail_local_ref_targets=tail_local_refs,
                tail_contained_object_ids=tail_object_ids,
                tail_child_facts_known=True,
            )
        return ("iter_static", self._static_zip_entries(entry_sets, None))

    def _static_zip_tail_child_facts(
        self,
        values: list[AbstractValue],
        prefix_sets: list[tuple[AbstractValue, ...]],
        consumed_prefix_count: int,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        local_refs: set[str] = set()
        object_ids: set[str] = set()
        for value, prefix_entries in zip(values, prefix_sets, strict=True):
            tail_local_refs, tail_object_ids = self._static_iterable_child_facts_after_prefix(
                value,
                prefix_entries,
                consumed_prefix_count,
                env,
            )
            local_refs.update(tail_local_refs)
            object_ids.update(tail_object_ids)
        return frozenset(local_refs), frozenset(object_ids)

    def _zip_result_child_facts(
        self,
        values: list[AbstractValue],
        const_value: object,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        if isinstance(const_value, tuple) and len(const_value) in {2, 4}:
            tag, entries = const_value[:2]
            if tag == "iter_static" and isinstance(entries, tuple):
                return self._values_local_ref_targets(entries, env), self._values_contained_object_ids(entries, env)
            if tag == "iter_prefix" and isinstance(entries, tuple):
                tail_facts = self._iter_prefix_tail_child_facts_from_const(const_value)
                if tail_facts is not None:
                    tail_local_refs, tail_object_ids = tail_facts
                    return (
                        self._values_local_ref_targets(entries, env) | tail_local_refs,
                        self._values_contained_object_ids(entries, env) | tail_object_ids,
                    )
                return (
                    self._values_local_ref_targets(entries, env)
                    | frozenset(target for value in values for target in self._iter_element_local_ref_targets(value)),
                    self._values_contained_object_ids(entries, env)
                    | frozenset(
                        object_id
                        for value in values
                        for object_id in self._iter_element_contained_object_ids(value)
                    ),
                )
        return (
            frozenset(target for value in values for target in self._iter_element_local_ref_targets(value)),
            frozenset(
                object_id
                for value in values
                for object_id in self._iter_element_contained_object_ids(value)
            ),
        )

    def _static_zip_entries(
        self,
        entry_sets: list[tuple[AbstractValue, ...]],
        limit: int | None,
    ) -> tuple[AbstractValue, ...]:
        groups = zip(*(entries[:limit] if limit is not None else entries for entries in entry_sets))
        zipped_entries = tuple(
            AbstractValue.of_type(
                f"tuple[{', '.join(entry.type_set.to_storage_type() for entry in group)}]",
                local_ref_targets=frozenset(target for entry in group for target in entry.local_ref_targets),
                contained_object_ids=self._values_contained_object_ids(group),
                const_value=self._tuple_const_from_values(group),
                origin="zip item",
            )
            for group in groups
        )
        return zipped_entries

    def _zip_lazy_iterator_effects(self, values: list[AbstractValue]) -> tuple[LazyIteratorEffect, ...]:
        if not values:
            return ()
        lengths = [self._static_iterable_len(value) for value in values]
        known_lengths = [length for length in lengths if length is not None]
        if not known_lengths:
            return ()
        output_len = min(known_lengths)
        for value, length in zip(values, lengths, strict=True):
            if length is not None:
                continue
            prefix = self._static_iterable_prefix_entries(value)
            if prefix is None or len(prefix) < output_len:
                return ()
        first_stop_index = next(index for index, length in enumerate(lengths) if length == output_len)
        effects: list[LazyIteratorEffect] = []
        for index, value in enumerate(values):
            effects.extend(
                self._limit_lazy_iterator_effects(
                    value.lazy_iterator_effects,
                    output_len,
                    include_stop_arg_groups=index == first_stop_index,
                    include_next_batch_as_stop=(
                        index < first_stop_index
                        and (lengths[index] is None or lengths[index] > output_len)
                    ),
                )
            )
        return tuple(effects)

    def _limit_lazy_iterator_effects(
        self,
        effects: tuple[LazyIteratorEffect, ...],
        limit: int,
        *,
        include_stop_arg_groups: bool = False,
        include_next_batch_as_stop: bool = False,
    ) -> tuple[LazyIteratorEffect, ...]:
        if limit <= 0 and not include_stop_arg_groups and not include_next_batch_as_stop:
            return ()
        limited: list[LazyIteratorEffect] = []
        for effect in effects:
            stop_arg_groups = effect.stop_arg_groups if include_stop_arg_groups else ()
            pending_arg_groups: tuple[tuple[AbstractValue, ...], ...] = ()
            if effect.arg_group_batches:
                batches = effect.arg_group_batches[:limit]
                arg_group_count = sum(len(batch) for batch in batches)
                if include_next_batch_as_stop and len(effect.arg_group_batches) > limit:
                    stop_arg_groups = tuple(effect.arg_group_batches[limit])
                elif include_next_batch_as_stop and len(effect.arg_group_batches) <= limit:
                    pending_arg_groups = effect.pending_arg_groups
                limited.append(
                    replace(
                        effect,
                        arg_groups=effect.arg_groups[:arg_group_count],
                        arg_group_batches=batches,
                        pending_arg_groups=pending_arg_groups,
                        stop_arg_groups=stop_arg_groups,
                    )
                )
                continue
            if effect.arg_groups:
                if include_next_batch_as_stop and len(effect.arg_groups) > limit:
                    stop_arg_groups = (effect.arg_groups[limit],)
                limited.append(
                    replace(
                        effect,
                        arg_groups=effect.arg_groups[:limit],
                        stop_arg_groups=stop_arg_groups,
                    )
                )
                continue
            if include_next_batch_as_stop:
                pending_arg_groups = effect.pending_arg_groups
            limited.append(replace(effect, pending_arg_groups=pending_arg_groups, stop_arg_groups=stop_arg_groups))
        return tuple(limited)

    def _static_iter_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 2:
            return None
        marker, entries = value.const_value
        if marker != "iter_static" or not isinstance(entries, tuple):
            return None
        if not all(isinstance(entry, AbstractValue) for entry in entries):
            return None
        return entries

    def _static_iter_prefix_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if not isinstance(value.const_value, tuple) or len(value.const_value) not in {2, 4}:
            return None
        marker, entries = value.const_value[:2]
        if marker != "iter_prefix" or not isinstance(entries, tuple):
            return None
        if not all(isinstance(entry, AbstractValue) for entry in entries):
            return None
        return entries

    def _iter_prefix_const(
        self,
        entries: Iterable[AbstractValue],
        *,
        tail_local_ref_targets: frozenset[str] = frozenset(),
        tail_contained_object_ids: frozenset[str] = frozenset(),
        tail_child_facts_known: bool = False,
    ) -> tuple[str, tuple[AbstractValue, ...]] | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]:
        prefix = tuple(entries)
        if tail_child_facts_known or tail_local_ref_targets or tail_contained_object_ids:
            return ("iter_prefix", prefix, tail_local_ref_targets, tail_contained_object_ids)
        return ("iter_prefix", prefix)

    def _static_iter_prefix_tail_child_facts(
        self,
        value: AbstractValue,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        return self._iter_prefix_tail_child_facts_from_const(value.const_value)

    def _iter_prefix_tail_child_facts_from_const(
        self,
        const_value: object,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        if not isinstance(const_value, tuple) or len(const_value) != 4:
            return None
        marker, entries, local_ref_targets, contained_object_ids = const_value
        if marker != "iter_prefix" or not isinstance(entries, tuple):
            return None
        if not isinstance(local_ref_targets, frozenset) or not isinstance(contained_object_ids, frozenset):
            return None
        return local_ref_targets, contained_object_ids

    def _replace_iter_prefix_value(
        self,
        iterator: AbstractValue,
        entries: Iterable[AbstractValue],
        *,
        lazy_iterator_effects: tuple[LazyIteratorEffect, ...] | None = None,
    ) -> AbstractValue:
        prefix = tuple(entries)
        tail_facts = self._static_iter_prefix_tail_child_facts(iterator)
        if tail_facts is None:
            tail_facts = (
                iterator.local_ref_targets,
                iterator.contained_object_ids,
            )
        tail_local_ref_targets, tail_contained_object_ids = tail_facts
        return replace(
            iterator,
            const_value=self._iter_prefix_const(
                prefix,
                tail_local_ref_targets=tail_local_ref_targets,
                tail_contained_object_ids=tail_contained_object_ids,
                tail_child_facts_known=True,
            ),
            local_ref_targets=self._values_local_ref_targets(prefix) | tail_local_ref_targets,
            contained_object_ids=self._values_contained_object_ids(prefix) | tail_contained_object_ids,
            lazy_iterator_effects=iterator.lazy_iterator_effects if lazy_iterator_effects is None else lazy_iterator_effects,
        )

    def _static_iterable_prefix_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        entries = self._static_iterable_entries(value)
        if entries is not None:
            return entries
        iter_prefix = self._static_iter_prefix_entries(value)
        if iter_prefix is not None:
            return iter_prefix
        return self._static_list_prefix_entries(value)

    def _static_iterable_prefix_tail_child_facts(
        self,
        value: AbstractValue,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        return self._static_iter_prefix_tail_child_facts(value) or self._static_list_prefix_tail_child_facts(value)

    def _static_iterable_child_facts_after_prefix(
        self,
        value: AbstractValue,
        prefix_entries: tuple[AbstractValue, ...],
        consumed_prefix_count: int,
        env: TypeEnv | None = None,
    ) -> tuple[frozenset[str], frozenset[str]]:
        tail_entries = prefix_entries[consumed_prefix_count:]
        local_refs = set(self._values_local_ref_targets(tail_entries, env))
        object_ids = set(self._values_contained_object_ids(tail_entries, env))
        if self._static_iterable_entries(value) is not None:
            return frozenset(local_refs), frozenset(object_ids)
        tail_facts = self._static_iterable_prefix_tail_child_facts(value)
        if tail_facts is None:
            tail_facts = (
                self._iter_element_local_ref_targets(value),
                self._iter_element_contained_object_ids(value),
            )
        tail_local_refs, tail_object_ids = tail_facts
        local_refs.update(tail_local_refs)
        object_ids.update(tail_object_ids)
        return frozenset(local_refs), frozenset(object_ids)

    def _static_iterable_len(self, value: AbstractValue) -> int | None:
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        lengths: list[int] = []
        for typ in value.type_set.members:
            length = self._static_len_value(value, typ)
            if length is None:
                return None
            lengths.append(length)
        if not lengths or len(set(lengths)) != 1:
            return None
        return lengths[0]

    def _static_iterable_nonempty(self, expr: Expr, env: TypeEnv) -> bool | None:
        value = self.infer_expr(expr, env)
        length = self._static_iterable_len(value)
        if length is None:
            return None
        return length > 0

    def _static_iterable_entries(self, value: AbstractValue) -> tuple[AbstractValue, ...] | None:
        if value.type_set.is_top or value.type_set.is_bottom or len(value.type_set.members) != 1:
            return None
        typ = next(iter(value.type_set.members))
        if typ.kind == TypeKind.ITER:
            return self._static_iter_entries(value)
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY}:
            entries = self._static_list_entries(value)
            return entries if self._static_entries_within_limit(entries) else None
        if typ.kind == TypeKind.TUPLE:
            entries = self._static_tuple_entries(value)
            if entries is not None:
                return entries if self._static_entries_within_limit(entries) else None
            runtime_const = self._tuple_runtime_const(value)
            if isinstance(runtime_const, tuple) and len(runtime_const) == len(typ.args):
                if len(runtime_const) > self.max_static_iter_entries:
                    return None
                return tuple(
                    AbstractValue.of_type(str(arg_type), const_value=item, origin="tuple iter item")
                    for arg_type, item in zip(typ.args, runtime_const, strict=True)
                )
        if typ.kind == TypeKind.DICT:
            entries = self._static_dict_entries(value)
            if (
                entries is not None
                and not self._static_dict_entries_have_dynamic_remove_marker(entries)
                and self._static_entries_within_limit(entries)
            ):
                key_type = str(typ.args[0])
                return tuple(self._static_dict_entry_key_value(key, key_type, origin="dict iter key") for key, _ in entries)
        if typ.kind == TypeKind.DICT_KEYS:
            entries = self._static_dict_view_entries(value)
            if (
                entries is not None
                and not self._static_dict_entries_have_dynamic_remove_marker(entries)
                and self._static_entries_within_limit(entries)
            ):
                key_type = str(typ.args[0])
                return tuple(self._static_dict_entry_key_value(key, key_type, origin="dict keys iter item") for key, _ in entries)
        if typ.kind == TypeKind.DICT_VALUES:
            entries = self._static_dict_view_entries(value)
            if (
                entries is not None
                and not self._static_dict_entries_have_dynamic_remove_marker(entries)
                and self._static_entries_within_limit(entries)
            ):
                return tuple(item for _, item in entries)
        if typ.kind == TypeKind.DICT_ITEMS:
            entries = self._static_dict_view_entries(value)
            if (
                entries is not None
                and not self._static_dict_entries_have_dynamic_remove_marker(entries)
                and self._static_entries_within_limit(entries)
            ):
                key_type = str(typ.args[0])
                value_type = str(typ.args[1])
                return tuple(
                    AbstractValue.of_type(
                        f"tuple[{key_type}, {value_type}]",
                        local_ref_targets=item.local_ref_targets,
                        contained_object_ids=item.object_ids | item.contained_object_ids,
                        const_value=self._tuple_const_from_values((self._static_dict_entry_key_value(key, key_type, origin="dict item key"), item)),
                        origin="dict items iter item",
                    )
                    for key, item in entries
                )
        if typ == parse_type("range"):
            bounds = self._static_range_bounds(value)
            if bounds is not None:
                length = len(range(*bounds))
                if length > self.max_static_iter_entries:
                    return None
                return tuple(AbstractValue.of_type("int64", const_value=item, origin="range iter item") for item in range(*bounds))
        return None

    def _static_dict_entry_key_value(self, key: object, key_storage_type: str, *, origin: str) -> AbstractValue:
        if _is_dynamic_dict_key_marker(key):
            key_set = _dynamic_dict_key_type_set(key)
            if key_set.is_top or key_set.is_bottom:
                key_set = TypeSet.from_iterable(type_members_from_storage_type(key_storage_type))
            return AbstractValue.from_type_set(key_set, storage_type=key_storage_type, origin=origin)
        return AbstractValue.of_type(key_storage_type, const_value=key, origin=origin)

    def _static_dict_entries_have_dynamic_remove_marker(self, entries: tuple[tuple[object, AbstractValue], ...]) -> bool:
        return any(_is_dynamic_dict_remove_key_marker(key) for key, _ in entries)

    def _static_dict_remove_marker_may_affect_entry(self, marker_key: object, entry_key: object) -> bool:
        if not _is_dynamic_dict_remove_key_marker(marker_key):
            return False
        marker_static_key = _dynamic_dict_marker_static_key(marker_key)
        if marker_static_key is not UNKNOWN_CONST:
            marker_type = TypeSet.of(literal_type(marker_static_key))
            if _is_dynamic_dict_key_marker(entry_key):
                return self._type_sets_may_overlap(_dynamic_dict_key_type_set(entry_key), marker_type)
            return entry_key == marker_static_key
        entry_type = _dynamic_dict_key_type_set(entry_key) if _is_dynamic_dict_key_marker(entry_key) else TypeSet.of(literal_type(entry_key))
        return self._type_sets_may_overlap(_dynamic_dict_key_type_set(marker_key), entry_type)

    def _static_dict_remove_marker_may_affect_any_entry(
        self,
        marker_key: object,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool:
        return any(
            not _is_dynamic_dict_remove_key_marker(entry_key)
            and self._static_dict_remove_marker_may_affect_entry(marker_key, entry_key)
            for entry_key, _ in entries
        )

    def _static_dict_entry_may_be_absent_from_remove_markers(
        self,
        entry_key: object,
        remove_entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool:
        return any(self._static_dict_remove_marker_may_affect_entry(marker_key, entry_key) for marker_key, _ in remove_entries)

    def _static_dict_popitem_updated_entries(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[tuple[object, AbstractValue], ...]:
        if not entries:
            return entries
        trailing_start = len(entries)
        while trailing_start > 0 and _is_dynamic_dict_remove_key_marker(entries[trailing_start - 1][0]):
            trailing_start -= 1
        if trailing_start == len(entries):
            return entries[:-1]
        base_entries = entries[:trailing_start]
        trailing_remove_entries = entries[trailing_start:]
        if not base_entries:
            return ()

        updated_base = base_entries[:-1]
        retained_remove_entries = tuple(
            (marker_key, marker_value)
            for marker_key, marker_value in trailing_remove_entries
            if self._static_dict_remove_marker_may_affect_any_entry(marker_key, updated_base)
        )

        maybe_popped_entries: list[tuple[object, AbstractValue]] = []
        later_entries_may_be_absent = self._static_dict_entry_may_be_absent_from_remove_markers(
            base_entries[-1][0],
            trailing_remove_entries,
        )
        for entry_key, entry_value in reversed(updated_base):
            if not later_entries_may_be_absent:
                break
            if not _is_dynamic_dict_key_marker(entry_key) and _is_static_dict_key(entry_key):
                maybe_popped_entries.append((_dynamic_dict_remove_key_marker(entry_value, entry_key), entry_value))
            later_entries_may_be_absent = self._static_dict_entry_may_be_absent_from_remove_markers(
                entry_key,
                trailing_remove_entries,
            )

        return _normalize_static_dict_entries((*updated_base, *retained_remove_entries, *reversed(maybe_popped_entries)))

    def _apply_static_dict_update_entries(
        self,
        target_entries: tuple[tuple[object, AbstractValue], ...],
        update_entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[tuple[object, AbstractValue], ...]:
        if not self._static_dict_entries_have_dynamic_remove_marker(update_entries):
            updated = target_entries
            for update_key, update_value in update_entries:
                if _is_dynamic_dict_key_marker(update_key):
                    updated = _normalize_static_dict_entries((*updated, (update_key, update_value)))
                    continue
                updated = tuple((key, item) for key, item in updated if key != update_key)
                updated = (*updated, (update_key, update_value))
            return updated

        updated = target_entries
        remove_types = tuple(
            _dynamic_dict_key_type_set(key)
            for key, _ in update_entries
            if _is_dynamic_dict_remove_key_marker(key)
        )
        dynamic_possible_writes: list[tuple[object, AbstractValue]] = []
        for update_key, update_value in update_entries:
            if _is_dynamic_dict_remove_key_marker(update_key):
                continue
            if _is_dynamic_dict_key_marker(update_key):
                updated = _normalize_static_dict_entries((*updated, (update_key, update_value)))
                continue
            update_key_type = TypeSet.of(literal_type(update_key))
            maybe_absent = any(self._type_sets_may_overlap(update_key_type, remove_type) for remove_type in remove_types)
            if not maybe_absent:
                updated = tuple((key, item) for key, item in updated if key != update_key)
                updated = (*updated, (update_key, update_value))
                continue
            existing_value = None
            for key, item in reversed(updated):
                if key == update_key:
                    existing_value = item
                    break
            if existing_value is not None:
                joined = existing_value.join(update_value, max_members=self.max_variant_members)
                updated = tuple((key, item) for key, item in updated if key != update_key)
                updated = (*updated, (update_key, joined.with_type_set(joined.type_set, origin="dict.update maybe overwrite value")))
            else:
                updated = (*updated, (update_key, update_value))
                updated = _normalize_static_dict_entries(
                    (
                        *updated,
                        (
                            _dynamic_dict_remove_key_marker(
                                AbstractValue.of_type(literal_type(update_key), origin="dict.update maybe source key"),
                                static_key=update_key,
                            ),
                            update_value,
                        ),
                    )
                )
        if dynamic_possible_writes:
            updated = _normalize_static_dict_entries((*updated, *dynamic_possible_writes))
        return updated

    def _static_entries_within_limit(self, entries: tuple[object, ...] | None) -> bool:
        return entries is not None and len(entries) <= self.max_static_iter_entries

    def _static_range_const(self, args: list[AbstractValue]) -> object:
        if not all(isinstance(arg.const_value, int) and not isinstance(arg.const_value, bool) for arg in args):
            return UNKNOWN_CONST
        if len(args) == 1:
            bounds = (0, args[0].const_value, 1)
        elif len(args) == 2:
            bounds = (args[0].const_value, args[1].const_value, 1)
        else:
            bounds = (args[0].const_value, args[1].const_value, args[2].const_value)
        if bounds[2] == 0:
            return UNKNOWN_CONST
        return ("range", *bounds)

    def _static_range_bounds(self, value: AbstractValue) -> tuple[int, int, int] | None:
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 4:
            return None
        marker, start, stop, step = value.const_value
        if marker != "range":
            return None
        if not all(isinstance(item, int) and not isinstance(item, bool) for item in (start, stop, step)):
            return None
        if step == 0:
            return None
        return start, stop, step

    def _static_range_search_result(self, name: str, receiver: AbstractValue, target: AbstractValue) -> int | object | None:
        bounds = self._static_range_bounds(receiver)
        if bounds is None:
            return None
        if target.const_value is UNKNOWN_CONST:
            if not self._type_set_assignable_to(target.type_set, "int64"):
                return None
            empty = len(range(*bounds)) == 0
            if not empty:
                return None
            return 0 if name == "count" else _STATIC_SEARCH_MISSING
        if not isinstance(target.const_value, int) or isinstance(target.const_value, bool):
            return None
        value = target.const_value
        if value not in range(*bounds):
            return 0 if name == "count" else _STATIC_SEARCH_MISSING
        if name == "count":
            return 1
        if name == "index":
            start, _, step = bounds
            return (value - start) // step
        return None

    def _static_dict_view_entries(self, value: AbstractValue) -> tuple[tuple[object, AbstractValue], ...] | None:
        if not isinstance(value.const_value, tuple) or len(value.const_value) != 3:
            return None
        marker, _, entries = value.const_value
        if marker != "dict_view" or not isinstance(entries, tuple):
            return None
        pseudo_dict = replace(value, const_value=entries)
        return self._static_dict_entries(pseudo_dict)

    def _infer_sequence_len(self, receiver: AbstractValue, receiver_type: TypeKey) -> AbstractValue | None:
        result = AbstractValue.bottom()
        matched = False
        narrowed_receiver = receiver.with_type_set(TypeSet.of(receiver_type), origin="sequence __len__ receiver")
        for class_def in self._dispatch_classes_for_type(receiver_type):
            method = self._lookup_method(class_def, "__len__")
            if method is None:
                continue
            narrowed = self._narrow_args_for_params(method, [narrowed_receiver])
            if narrowed is None:
                continue
            matched = True
            length = self._solve_method_summary(class_def, method, narrowed[0], [])
            if not self._type_set_assignable_to(length.type_set, "int64"):
                raise TypeFlowError(f"sequence __len__ must return int64, got {length.type_set.to_storage_type()}")
            result = result.join(length, max_members=self.max_variant_members)
        return result if matched else None

    def _apply_call_effects(
        self,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        builtin_effect = self._apply_builtin_call_effects(
            name,
            arg_exprs,
            args,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        if builtin_effect is not None:
            return builtin_effect
        if name == "len":
            return env
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is None:
            type_object = self._type_object_call_target(name, env)
            if type_object is not None:
                return self._apply_type_object_call_effects_named(
                    name,
                    type_object,
                    arg_exprs,
                    (),
                    args,
                    (),
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
            if self.policy.unknown_external_calls == "allow":
                return self._apply_unknown_external_call_effects(arg_exprs, args, env)
            return env
        current = TypeEnv.unreachable()
        matched = False
        for function in self.functions[lookup_name]:
            ordered = self._complete_call_args(function.params, args, (), env)
            ordered_exprs = self._complete_call_exprs(function.params, arg_exprs, ())
            if ordered is None:
                continue
            for narrowed_args in self._function_call_narrowed_candidates(function, ordered, ordered_exprs, env):
                specialized = self._specialize_function(function, narrowed_args)
                self._record_generic_specialization(function, specialized, narrowed_args)
                if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                    continue
                key = self._function_key(specialized, narrowed_args)
                summary = self._summaries.get(key)
                if summary is None:
                    self._infer_function_candidate(function, narrowed_args)
                    summary = self._summaries.get(key)
                if summary is not None:
                    branch = self._apply_summary_effects(
                        summary,
                        ordered_exprs or arg_exprs,
                        narrowed_args,
                        env,
                        materialization_site=call_site,
                    )
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _apply_builtin_call_effects(
        self,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None:
        if name == "len":
            if len(args) == 1 and arg_exprs:
                return self._apply_sequence_len_effects(
                    arg_exprs[0],
                    self._read_ref_like_value(args[0], env),
                    env,
                    stop_iteration_only=stop_iteration_only,
                )
            return env
        if name == "next":
            if len(args) in {1, 2} and arg_exprs:
                return self._apply_iterator_next_effects(
                    arg_exprs[0],
                    args[0],
                    env,
                    stop_iteration_only=stop_iteration_only,
            )
            return env
        if name == "print":
            return self._apply_print_call_effects(
                arg_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        if self._dunder_backed_builtin_method_name(name) is not None:
            return self._apply_dunder_backed_builtin_call_effects(
                name,
                arg_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        if name == "sorted":
            try:
                iterable, key, reverse = self._sorted_key_reverse_args(args)
            except TypeFlowError:
                return env
            current = env
            if reverse is not None:
                reverse_expr = self._arg_expr_for_value_slot(args, arg_exprs, reverse)
                if stop_iteration_only:
                    branch, current = self._apply_bool_like_stop_prefix_and_normal_effects(
                        reverse_expr,
                        reverse,
                        current,
                        call_site="sorted:reverse",
                    )
                else:
                    branch = TypeEnv.unreachable()
                    current = self._apply_bool_like_value_effects(
                        reverse_expr,
                        reverse,
                        current,
                        call_site="sorted:reverse",
                    )
            else:
                branch = TypeEnv.unreachable()
            if arg_exprs:
                iterable_value = self._read_ref_like_value(iterable, current)
                if stop_iteration_only:
                    if self._iterable_consumption_may_raise_stop_iteration(iterable_value, current):
                        branch = branch.join(
                            self._apply_iterable_consumption_effects(
                                arg_exprs[0],
                                iterable_value,
                                current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    current = self._apply_iterable_consumption_effects(arg_exprs[0], iterable_value, current)
                else:
                    current = self._apply_iterable_consumption_effects(arg_exprs[0], iterable_value, current)
            if stop_iteration_only:
                iterable_value = self._read_ref_like_value(iterable, current)
                if self._sort_key_callback_may_raise_stop_iteration("sorted", key, iterable_value, current):
                    branch = branch.join(
                        self._apply_sort_key_callback_effects(
                            "sorted",
                            key,
                            iterable_value,
                            current,
                            call_site="sorted:key",
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                return branch if branch.reachable else env
            return self._apply_sort_key_callback_effects(
                "sorted",
                key,
                self._read_ref_like_value(iterable, current),
                current,
                call_site="sorted:key",
            )
        if name in {"min", "max"}:
            try:
                candidates, key, _, is_single_iterable = self._min_max_call_parts(name, args)
            except TypeFlowError:
                return env
            current = env
            if is_single_iterable and candidates and arg_exprs:
                current = self._apply_iterable_consumption_effects(
                    arg_exprs[0],
                    self._read_ref_like_value(candidates[0], current),
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                return self._apply_min_max_key_callback_effects(
                    name,
                    key,
                    [self._read_ref_like_value(candidates[0], current)],
                    True,
                    current,
                    call_site=f"{name}:key",
                    stop_iteration_only=stop_iteration_only,
                )
            return self._apply_min_max_key_callback_effects(
                name,
                key,
                candidates,
                False,
                current,
                call_site=f"{name}:key",
                stop_iteration_only=stop_iteration_only,
            )
        if name == "zip":
            _, strict = self._zip_call_parts(args)
            if strict is None:
                return env
            strict_expr = arg_exprs[-1] if arg_exprs else Literal(0)
            return self._apply_bool_like_value_effects(
                strict_expr,
                strict,
                env,
                call_site=f"{call_site or 'zip'}:strict",
                stop_iteration_only=stop_iteration_only,
            )
        if name in {"all", "any"} and len(args) == 1 and arg_exprs:
            return self._apply_iterable_bool_reduction_effects(
                name,
                arg_exprs[0],
                self._read_ref_like_value(args[0], env),
                env,
                stop_iteration_only=stop_iteration_only,
            )
        consumed_indices = self._builtin_consumed_iterable_indices(name, args)
        if consumed_indices:
            current = env
            if stop_iteration_only:
                branch = TypeEnv.unreachable()
                for index in consumed_indices:
                    if index >= len(args):
                        continue
                    iterable_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(index)
                    stopped, current = self._apply_iterable_consumption_stop_prefix_and_normal_effects(
                        iterable_expr,
                        self._read_ref_like_value(args[index], current),
                        current,
                    )
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                return branch if branch.reachable else env
            for index in consumed_indices:
                if index >= len(args):
                    continue
                iterable_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(index)
                current = self._apply_iterable_consumption_effects(
                    iterable_expr,
                    self._read_ref_like_value(args[index], current),
                    current,
                )
            return current
        if name != "dealloc":
            return None
        if len(args) != 1 or len(arg_exprs) != 1:
            return env
        value = args[0]
        current = self._mark_param_child_delete_fact(arg_exprs[0], env)
        if not value.object_ids:
            return current
        return self._mark_region_deleted(value, current)

    def _apply_print_call_effects(
        self,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        ordinary_args, _, _ = self._print_call_parts(args)
        ordinary_exprs = arg_exprs[: len(ordinary_args)]
        if stop_iteration_only:
            stopped = TypeEnv.unreachable()
            current = env
            for index, (arg_expr, arg) in enumerate(zip(ordinary_exprs, ordinary_args, strict=True)):
                if self._dunder_backed_builtin_value_may_raise_stop_iteration("str", arg, current):
                    stopped = stopped.join(
                        self._apply_dunder_backed_builtin_call_effects(
                            "str",
                            (arg_expr,),
                            [arg],
                            current,
                            call_site=f"{call_site or 'print'}:arg{index}",
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                current = self._apply_dunder_backed_builtin_call_effects(
                    "str",
                    (arg_expr,),
                    [arg],
                    current,
                    call_site=f"{call_site or 'print'}:arg{index}",
                )
            return stopped if stopped.reachable else env
        current = env
        for index, (arg_expr, arg) in enumerate(zip(ordinary_exprs, ordinary_args, strict=True)):
            current = self._apply_dunder_backed_builtin_call_effects(
                "str",
                (arg_expr,),
                [arg],
                current,
                call_site=f"{call_site or 'print'}:arg{index}",
            )
        return current

    def _apply_sort_key_callback_effects(
        self,
        name: str,
        key: AbstractValue | None,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if key is None:
            return env
        entries = self._static_iterable_entries(iterable)
        if entries is not None:
            current = env
            for index, entry in enumerate(entries):
                current = self._apply_invoke_effects(
                    key,
                    (Literal(index),),
                    [entry],
                    current,
                    call_site=f"{call_site or name}:item{index}",
                    stop_iteration_only=stop_iteration_only,
                )
            return current
        element_type = self._iter_element_storage_type(iterable, self._iter_element_type_set(iterable))
        item = self._iter_element_value_from_storage(iterable, f"{name} key item", element_type)
        return self._apply_invoke_effects(
            key,
            (Literal(0),),
            [item],
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_min_max_key_callback_effects(
        self,
        name: str,
        key: AbstractValue | None,
        candidates: list[AbstractValue],
        is_single_iterable: bool,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if key is None:
            return env
        if is_single_iterable:
            iterable = candidates[0]
            entries = self._static_iterable_entries(iterable)
            if entries is not None:
                callback_values = list(entries)
            else:
                element_type = self._iter_element_storage_type(iterable, self._iter_element_type_set(iterable))
                callback_values = [self._iter_element_value_from_storage(iterable, f"{name} key item", element_type)]
        else:
            callback_values = candidates
        current = env
        for index, candidate in enumerate(callback_values):
            current = self._apply_invoke_effects(
                key,
                (Literal(index),),
                [candidate],
                current,
                call_site=f"{call_site or name}:item{index}",
                stop_iteration_only=stop_iteration_only,
            )
        return current

    def _mark_region_deleted(self, value: AbstractValue, env: TypeEnv) -> TypeEnv:
        if not value.object_ids:
            return env
        current = env
        for binding_name, binding in sorted(env.bindings.items()):
            if binding.deleted or binding.moved:
                continue
            if binding.value.object_ids & value.object_ids:
                current = current.mark_deleted(binding_name)
        return current.mark_object_ids_deleted(value.object_ids)

    def _reject_deallocated_region_value(
        self,
        value: AbstractValue,
        env: TypeEnv | None,
        context: str,
    ) -> AbstractValue:
        if env is None or not env.reachable or not value.object_ids:
            return value
        deleted_ids = value.object_ids & env.deleted_object_ids
        if deleted_ids:
            regions = ", ".join(sorted(deleted_ids))
            raise TypeFlowError(f"{context} references deallocated allocation region(s): {regions}")
        return value

    def _apply_call_effects_named(
        self,
        name: str,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not kwargs:
            return self._apply_call_effects(
                name,
                positional_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        builtin_args = self._normalize_builtin_call_kwargs(name, args, kwargs)
        if builtin_args is not None:
            builtin_exprs = self._normalize_builtin_call_expr_kwargs(name, positional_exprs, kwarg_exprs)
            if builtin_exprs is not None:
                return self._apply_call_effects(
                    name,
                    tuple(builtin_exprs),
                    builtin_args,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
        lookup_name = self._resolve_function_lookup(name)
        if lookup_name is None:
            type_object = self._type_object_call_target(name, env)
            if type_object is not None:
                return self._apply_type_object_call_effects_named(
                    name,
                    type_object,
                    positional_exprs,
                    kwarg_exprs,
                    args,
                    kwargs,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
            if self.policy.unknown_external_calls == "allow":
                keyword_values = tuple(value for _, value in kwargs)
                keyword_expr_values = tuple(expr for _, expr in kwarg_exprs)
                return self._apply_unknown_external_call_effects(
                    (*positional_exprs, *keyword_expr_values),
                    [*args, *keyword_values],
                    env,
                )
            return env
        current = TypeEnv.unreachable()
        matched = False
        for function in self.functions[lookup_name]:
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = self._complete_call_exprs(function.params, positional_exprs, kwarg_exprs)
            if ordered is None or ordered_exprs is None:
                continue
            for narrowed_args in self._function_call_narrowed_candidates(function, ordered, ordered_exprs, env):
                specialized = self._specialize_function(function, narrowed_args)
                self._record_generic_specialization(function, specialized, narrowed_args)
                if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                    continue
                key = self._function_key(specialized, narrowed_args)
                summary = self._summaries.get(key)
                if summary is None:
                    self._infer_function_candidate(function, narrowed_args)
                    summary = self._summaries.get(key)
                if summary is not None:
                    branch = self._apply_summary_effects(
                        summary,
                        ordered_exprs,
                        narrowed_args,
                        env,
                        materialization_site=call_site,
                    )
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _apply_unknown_external_call_effects(
        self,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for arg_expr, arg in zip(arg_exprs, args, strict=True):
            if isinstance(arg_expr, Name):
                self._record_param_escape(arg_expr.name)
                current = current.mark_value_escaped(arg_expr.name)
            else:
                root_name = self._lvalue_expr_root_name(arg_expr)
                if root_name is not None:
                    self._record_param_escape(root_name)
            current = self._escape_value(arg, current)
            self._record_effect_escape_site(arg_expr, arg, current)
        return current

    def _apply_type_object_call_effects_named(
        self,
        name: str,
        type_object: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        class_names = self._type_object_constructible_class_names(name, type_object)
        if not class_names:
            return env
        current = TypeEnv.unreachable()
        for class_name in class_names:
            expr = NewObject(class_name, tuple(), tuple(), tuple())
            receiver = self._infer_new_object_with_values(
                expr,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                allocation_site_key=("type-object-call", call_site, class_name),
            )
            branch = self._apply_constructor_effects(
                expr,
                receiver,
                positional_exprs,
                kwarg_exprs,
                args,
                kwargs,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            current = current.join(branch, max_members=self.max_variant_members)
        return current

    def _apply_type_object_method_call_effects(
        self,
        method_name: str,
        receiver: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        try:
            builtin_args = self._normalize_builtin_method_kwargs(method_name, receiver, args, kwargs)
            if builtin_args is not None:
                builtin = self._infer_builtin_method(method_name, receiver, builtin_args)
                if builtin is not None:
                    builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                        method_name,
                        receiver,
                        positional_exprs,
                        kwarg_exprs,
                    )
                    return self._apply_builtin_method_iterable_consumption_effects(
                        method_name,
                        tuple(builtin_arg_exprs) if builtin_arg_exprs is not None else positional_exprs,
                        receiver,
                        builtin_args,
                        env,
                        stop_iteration_only=stop_iteration_only,
                    )
        except TypeFlowError:
            return env
        current = TypeEnv.unreachable()
        matched = False
        for typ in self._type_object_value_members(receiver):
            if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
                continue
            target = typ.args[0]
            for class_def in self._type_object_dispatch_classes_for_target(target):
                for method_owner, methods in self._lookup_method_layers(class_def, method_name):
                    layer_matched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, target, method_owner)
                        if self._method_expects_receiver(method):
                            continue
                        ordered = self._complete_call_args(method.params, args, kwargs, env)
                        ordered_exprs = self._complete_call_exprs(method.params, positional_exprs, kwarg_exprs)
                        if ordered is None or ordered_exprs is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, env):
                            specialized = self._specialize_function(method, narrowed_args)
                            self._record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=self._method_specialization_owner(method_owner, method),
                            )
                            key = self._method_key(method_owner, specialized, narrowed_args)
                            summary = self._summaries.get(key)
                            if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                                continue
                            if summary is None:
                                self._solve_static_method_summary(method_owner, specialized, narrowed_args)
                                summary = self._summaries.get(key)
                            if summary is None:
                                continue
                            branch = self._apply_summary_effects(
                                summary,
                                ordered_exprs,
                                narrowed_args,
                                env,
                                materialization_site=call_site,
                            )
                            current = current.join(branch, max_members=self.max_variant_members)
                            matched = True
                            layer_matched = True
                    if layer_matched:
                        break
        return current if matched else env

    def _apply_method_call_effects(
        self,
        expr: MethodCall,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        receiver = args[0]
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            root_name = self._field_assignment_root_name(expr.receiver)
            if root_name is not None:
                self._record_param_mutation(root_name)
            if self.policy.unknown_external_calls == "allow":
                current = self._apply_unknown_external_call_effects(arg_exprs[1:], args[1:], current)
            return current
        if self._is_type_object_value(receiver):
            return self._apply_type_object_method_call_effects(
                expr.method_name,
                receiver,
                arg_exprs[1:],
                (),
                args[1:],
                (),
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        if self._infer_builtin_method(expr.method_name, receiver, args[1:]) is not None:
            if self._builtin_method_mutates_receiver(expr.method_name, receiver):
                if stop_iteration_only:
                    if expr.method_name == "sort":
                        key, reverse = self._list_sort_key_reverse_args(args[1:])
                        branch = TypeEnv.unreachable()
                        current = env
                        if reverse is not None:
                            reverse_expr = self._arg_expr_for_value_slot(args[1:], arg_exprs[1:], reverse)
                            reverse_branch, current = self._apply_bool_like_stop_prefix_and_normal_effects(
                                reverse_expr,
                                reverse,
                                current,
                                call_site=f"{call_site}:reverse",
                            )
                            branch = branch.join(reverse_branch, max_members=self.max_variant_members)
                        if self._sort_key_callback_may_raise_stop_iteration("list.sort", key, receiver, current):
                            branch = branch.join(
                                self._apply_sort_key_callback_effects(
                                    "list.sort",
                                    key,
                                    receiver,
                                    current,
                                    call_site=call_site,
                                    stop_iteration_only=True,
                                ),
                                max_members=self.max_variant_members,
                            )
                        return branch if branch.reachable else env
                    return self._apply_builtin_method_iterable_consumption_effects(
                        expr.method_name,
                        arg_exprs[1:],
                        receiver,
                        args[1:],
                        env,
                        stop_iteration_only=True,
                    )
                root_name = self._field_assignment_root_name(expr.receiver)
                if root_name is not None:
                    self._record_param_mutation(root_name)
                current = env
                if expr.method_name == "sort":
                    _, reverse = self._list_sort_key_reverse_args(args[1:])
                    if reverse is not None:
                        current = self._apply_bool_like_value_effects(
                            self._arg_expr_for_value_slot(args[1:], arg_exprs[1:], reverse),
                            reverse,
                            current,
                            call_site=f"{call_site}:reverse",
                        )
                current = current.invalidate_value_fields(receiver)
                current = self._apply_builtin_method_iterable_consumption_effects(
                    expr.method_name,
                    arg_exprs[1:],
                    receiver,
                    args[1:],
                    current,
                )
                if expr.method_name == "sort":
                    key, _ = self._list_sort_key_reverse_args(args[1:])
                    current = self._apply_sort_key_callback_effects(
                        "list.sort",
                        key,
                        receiver,
                        current,
                        call_site=call_site,
                    )
                return self._update_static_builtin_method_fact(expr, receiver, args[1:], current)
            return self._apply_builtin_readonly_method_effects(
                expr.method_name,
                expr.receiver,
                arg_exprs[1:],
                receiver,
                args[1:],
                env,
                stop_iteration_only=stop_iteration_only,
            )
        current = TypeEnv.unreachable()
        matched = False
        for typ in self._method_receiver_dispatch_types(receiver):
            member_receiver = receiver.with_type_set(TypeSet.of(typ), origin=f"builtin method effects {typ}")
            if self._infer_builtin_method(expr.method_name, member_receiver, args[1:]) is not None:
                if self._builtin_method_mutates_receiver(expr.method_name, member_receiver):
                    if stop_iteration_only:
                        branch = self._apply_builtin_method_iterable_consumption_effects(
                            expr.method_name,
                            arg_exprs[1:],
                            member_receiver,
                            args[1:],
                            env,
                            stop_iteration_only=True,
                        )
                        if expr.method_name == "sort":
                            key, _ = self._list_sort_key_reverse_args(args[1:])
                            branch = self._apply_sort_key_callback_effects(
                                "list.sort",
                                key,
                                member_receiver,
                                branch,
                                call_site=call_site,
                                stop_iteration_only=True,
                            )
                        current = current.join(branch, max_members=self.max_variant_members)
                        matched = True
                        continue
                    root_name = self._field_assignment_root_name(expr.receiver)
                    if root_name is not None:
                        self._record_param_mutation(root_name)
                    branch = env.invalidate_value_fields(member_receiver)
                    branch = self._apply_builtin_method_iterable_consumption_effects(
                        expr.method_name,
                        arg_exprs[1:],
                        member_receiver,
                        args[1:],
                        branch,
                    )
                    if expr.method_name == "sort":
                        key, _ = self._list_sort_key_reverse_args(args[1:])
                        branch = self._apply_sort_key_callback_effects(
                            "list.sort",
                            key,
                            member_receiver,
                            branch,
                            call_site=call_site,
                        )
                    branch = self._clear_static_container_facts(
                        expr.receiver,
                        member_receiver,
                        branch,
                        extra_values=self._builtin_mutation_written_values(expr.method_name, args[1:]),
                    )
                else:
                    branch = self._apply_builtin_readonly_method_effects(
                        expr.method_name,
                        expr.receiver,
                        arg_exprs[1:],
                        member_receiver,
                        args[1:],
                        env,
                        stop_iteration_only=stop_iteration_only,
                    )
                current = current.join(branch, max_members=self.max_variant_members)
                matched = True
                continue
            for class_def in self._dispatch_classes_for_type(typ):
                for method_owner, methods in self._lookup_method_layers(class_def, expr.method_name):
                    layer_matched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, typ, method_owner)
                        if not self._method_expects_receiver(method):
                            ordered = self._complete_call_args(method.params, args[1:], (), env)
                            ordered_exprs = self._complete_call_exprs(method.params, arg_exprs[1:], ())
                            if ordered is None or ordered_exprs is None:
                                continue
                            for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, env):
                                specialized = self._specialize_function(method, narrowed_args)
                                self._record_generic_specialization(
                                    method,
                                    specialized,
                                    narrowed_args,
                                    owner_name=self._method_specialization_owner(method_owner, method),
                                )
                                key = self._method_key(method_owner, specialized, narrowed_args)
                                summary = self._summaries.get(key)
                                if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                                    continue
                                if summary is None:
                                    self._solve_static_method_summary(method_owner, specialized, narrowed_args)
                                    summary = self._summaries.get(key)
                                if summary is not None:
                                    branch = self._apply_summary_effects(
                                        summary,
                                        ordered_exprs,
                                        narrowed_args,
                                        env,
                                        materialization_site=call_site,
                                    )
                                    current = current.join(branch, max_members=self.max_variant_members)
                                    matched = True
                                    layer_matched = True
                            continue
                        ordered_tail = self._complete_call_args(method.params[1:], args[1:], (), env)
                        ordered_tail_exprs = self._complete_call_exprs(method.params[1:], arg_exprs[1:], ())
                        if ordered_tail is None or ordered_tail_exprs is None:
                            continue
                        dispatch_receiver = receiver.with_type_set(TypeSet.of(typ), origin=f"method effects {typ}")
                        if self._is_interface_type(typ):
                            dispatch_receiver = receiver.with_type_set(TypeSet.of(class_def.name), origin=f"interface method effects {typ}")
                        prepared_candidates = self._prepare_method_call_candidates(
                            method,
                            dispatch_receiver,
                            ordered_tail,
                            ordered_tail_exprs,
                            env,
                            class_def=method_owner,
                        )
                        for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                            call_args = [narrowed_receiver, *narrowed_tail]
                            call_exprs = (arg_exprs[0], *ordered_tail_exprs)
                            key = FunctionKey(
                                name=f"{method_owner.name}.{specialized.name}",
                                arg_storage_types=self._arg_storage_signature(call_args),
                                module=specialized.module,
                                param_signature=tuple(param.annotation for param in specialized.params),
                            )
                            summary = self._summaries.get(key)
                            if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                                continue
                            if summary is None:
                                self._solve_method_summary(method_owner, specialized, narrowed_receiver, narrowed_tail)
                                summary = self._summaries.get(key)
                            if summary is not None:
                                branch = self._apply_summary_effects(
                                    summary,
                                    call_exprs,
                                    call_args,
                                    env,
                                    materialization_site=call_site,
                                )
                                current = current.join(branch, max_members=self.max_variant_members)
                                matched = True
                                layer_matched = True
                    if layer_matched:
                        break
        return current if matched else env

    def _apply_method_call_effects_named(
        self,
        expr: MethodCall,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not kwargs:
            call_exprs = (expr.receiver, *positional_exprs)
            return self._apply_method_call_effects(
                expr,
                call_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        receiver = args[0]
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                keyword_values = tuple(value for _, value in kwargs)
                keyword_expr_values = tuple(expr for _, expr in kwarg_exprs)
                current = self._apply_unknown_external_call_effects(
                    (*positional_exprs, *keyword_expr_values),
                    [*args[1:], *keyword_values],
                    current,
                )
            return current
        if self._is_type_object_value(receiver):
            return self._apply_type_object_method_call_effects(
                expr.method_name,
                receiver,
                positional_exprs,
                kwarg_exprs,
                args[1:],
                kwargs,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        builtin_args = self._normalize_builtin_method_kwargs(expr.method_name, receiver, args[1:], kwargs)
        if builtin_args is not None:
            builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                expr.method_name,
                receiver,
                positional_exprs,
                kwarg_exprs,
            )
            return self._apply_method_call_effects(
                expr,
                (expr.receiver, *(tuple(builtin_arg_exprs) if builtin_arg_exprs is not None else positional_exprs)),
                [receiver, *builtin_args],
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        current = TypeEnv.unreachable()
        matched = False
        for typ in self._method_receiver_dispatch_types(receiver):
            member_receiver = receiver.with_type_set(TypeSet.of(typ), origin=f"builtin method effects {typ}")
            member_builtin_args = self._normalize_builtin_method_kwargs(expr.method_name, member_receiver, args[1:], kwargs)
            if member_builtin_args is not None and self._infer_builtin_method(expr.method_name, member_receiver, member_builtin_args) is not None:
                member_builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                    expr.method_name,
                    member_receiver,
                    positional_exprs,
                    kwarg_exprs,
                )
                member_arg_exprs = tuple(member_builtin_arg_exprs) if member_builtin_arg_exprs is not None else positional_exprs
                if self._builtin_method_mutates_receiver(expr.method_name, member_receiver):
                    if stop_iteration_only:
                        if expr.method_name == "sort":
                            key, reverse = self._list_sort_key_reverse_args(member_builtin_args)
                            branch = TypeEnv.unreachable()
                            prefix = env
                            if reverse is not None:
                                reverse_expr = self._arg_expr_for_value_slot(member_builtin_args, member_arg_exprs, reverse)
                                reverse_branch, prefix = self._apply_bool_like_stop_prefix_and_normal_effects(
                                    reverse_expr,
                                    reverse,
                                    prefix,
                                    call_site=f"{call_site}:reverse",
                                )
                                branch = branch.join(reverse_branch, max_members=self.max_variant_members)
                            if self._sort_key_callback_may_raise_stop_iteration("list.sort", key, member_receiver, prefix):
                                branch = branch.join(
                                    self._apply_sort_key_callback_effects(
                                        "list.sort",
                                        key,
                                        member_receiver,
                                        prefix,
                                        call_site=call_site,
                                        stop_iteration_only=True,
                                    ),
                                    max_members=self.max_variant_members,
                                )
                        else:
                            branch = self._apply_builtin_method_iterable_consumption_effects(
                                expr.method_name,
                                member_arg_exprs,
                                member_receiver,
                                member_builtin_args,
                                env,
                                stop_iteration_only=True,
                            )
                        current = current.join(branch, max_members=self.max_variant_members)
                        matched = True
                        continue
                    root_name = self._field_assignment_root_name(expr.receiver)
                    if root_name is not None:
                        self._record_param_mutation(root_name)
                    branch = env
                    if expr.method_name == "sort":
                        _, reverse = self._list_sort_key_reverse_args(member_builtin_args)
                        if reverse is not None:
                            branch = self._apply_bool_like_value_effects(
                                self._arg_expr_for_value_slot(member_builtin_args, member_arg_exprs, reverse),
                                reverse,
                                branch,
                                call_site=f"{call_site}:reverse",
                            )
                    branch = branch.invalidate_value_fields(member_receiver)
                    branch = self._apply_builtin_method_iterable_consumption_effects(
                        expr.method_name,
                        member_arg_exprs,
                        member_receiver,
                        member_builtin_args,
                        branch,
                    )
                    if expr.method_name == "sort":
                        key, _ = self._list_sort_key_reverse_args(member_builtin_args)
                        branch = self._apply_sort_key_callback_effects(
                            "list.sort",
                            key,
                            member_receiver,
                            branch,
                            call_site=call_site,
                        )
                    branch = self._clear_static_container_facts(
                        expr.receiver,
                        member_receiver,
                        branch,
                        extra_values=self._builtin_mutation_written_values(expr.method_name, member_builtin_args),
                    )
                    branch = self._update_static_builtin_method_fact(
                        expr,
                        member_receiver,
                        member_builtin_args,
                        branch,
                    )
                else:
                    branch = self._apply_builtin_readonly_method_effects(
                        expr.method_name,
                        expr.receiver,
                        member_arg_exprs,
                        member_receiver,
                        member_builtin_args,
                        env,
                        stop_iteration_only=stop_iteration_only,
                    )
                current = current.join(branch, max_members=self.max_variant_members)
                matched = True
                continue
            for class_def in self._dispatch_classes_for_type(typ):
                for method_owner, methods in self._lookup_method_layers(class_def, expr.method_name):
                    layer_matched = False
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(method, typ, method_owner)
                        if not self._method_expects_receiver(method):
                            ordered = self._complete_call_args(method.params, args[1:], kwargs, env)
                            ordered_exprs = self._complete_call_exprs(method.params, positional_exprs, kwarg_exprs)
                            if ordered is None or ordered_exprs is None:
                                continue
                            for narrowed_args in self._function_call_narrowed_candidates(method, ordered, ordered_exprs, env):
                                specialized = self._specialize_function(method, narrowed_args)
                                self._record_generic_specialization(
                                    method,
                                    specialized,
                                    narrowed_args,
                                    owner_name=self._method_specialization_owner(method_owner, method),
                                )
                                key = self._method_key(method_owner, specialized, narrowed_args)
                                summary = self._summaries.get(key)
                                if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                                    continue
                                if summary is None:
                                    self._solve_static_method_summary(method_owner, specialized, narrowed_args)
                                    summary = self._summaries.get(key)
                                if summary is not None:
                                    branch = self._apply_summary_effects(
                                        summary,
                                        ordered_exprs,
                                        narrowed_args,
                                        env,
                                        materialization_site=call_site,
                                    )
                                    current = current.join(branch, max_members=self.max_variant_members)
                                    matched = True
                                    layer_matched = True
                            continue
                        ordered_tail = self._complete_call_args(method.params[1:], args[1:], kwargs, env)
                        ordered_tail_exprs = self._complete_call_exprs(method.params[1:], positional_exprs, kwarg_exprs)
                        if ordered_tail is None or ordered_tail_exprs is None:
                            continue
                        dispatch_receiver = receiver.with_type_set(TypeSet.of(typ), origin=f"method effects {typ}")
                        if self._is_interface_type(typ):
                            dispatch_receiver = receiver.with_type_set(TypeSet.of(class_def.name), origin=f"interface method effects {typ}")
                        prepared_candidates = self._prepare_method_call_candidates(
                            method,
                            dispatch_receiver,
                            ordered_tail,
                            ordered_tail_exprs,
                            env,
                            class_def=method_owner,
                        )
                        for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                            call_args = [narrowed_receiver, *narrowed_tail]
                            call_exprs = (expr.receiver, *ordered_tail_exprs)
                            key = FunctionKey(
                                name=f"{method_owner.name}.{specialized.name}",
                                arg_storage_types=self._arg_storage_signature(call_args),
                                module=specialized.module,
                                param_signature=tuple(param.annotation for param in specialized.params),
                            )
                            summary = self._summaries.get(key)
                            if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                                continue
                            if summary is None:
                                self._solve_method_summary(method_owner, specialized, narrowed_receiver, narrowed_tail)
                                summary = self._summaries.get(key)
                            if summary is not None:
                                branch = self._apply_summary_effects(
                                    summary,
                                    call_exprs,
                                    call_args,
                                    env,
                                    materialization_site=call_site,
                                )
                                current = current.join(branch, max_members=self.max_variant_members)
                                matched = True
                                layer_matched = True
                    if layer_matched:
                        break
        return current if matched else env

    def _builtin_method_mutates_receiver(self, name: str, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top:
            return False
        for typ in receiver.type_set.members:
            if typ.kind == TypeKind.LIST and name in {"append", "extend", "insert", "remove", "pop", "reverse", "sort", "clear"}:
                return True
            if typ.kind == TypeKind.DICT and name in {"update", "remove", "pop", "popitem", "setdefault", "clear"}:
                return True
            if typ.kind == TypeKind.SET and name in {
                "add",
                "update",
                "intersection_update",
                "difference_update",
                "symmetric_difference_update",
                "remove",
                "discard",
                "pop",
                "clear",
            }:
                return True
        return False

    def _builtin_mutation_written_values(self, name: str, args: list[AbstractValue]) -> tuple[AbstractValue, ...]:
        if name in {"append", "extend", "add", "symmetric_difference_update"} and len(args) == 1:
            return (args[0],)
        if name == "update":
            return tuple(args)
        if name == "insert" and len(args) == 2:
            return (args[1],)
        if name == "setdefault":
            if len(args) == 2:
                return (args[1],)
            if len(args) == 1:
                return (AbstractValue.of_type("NoneType", const_value=None, origin="dict.setdefault default"),)
        return ()

    def _dict_receiver_key_value_types(self, receiver: AbstractValue, typ: TypeKey) -> tuple[TypeKey, TypeKey]:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return storage.args[0], storage.args[1]
        return typ.args[0], typ.args[1]

    def _dict_update_source_key_value_types(
        self,
        source: AbstractValue,
        member: TypeKey,
    ) -> tuple[TypeKey, TypeKey] | None:
        if source.storage_type is not None:
            storage = parse_type(source.storage_type)
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return storage.args[0], storage.args[1]
            pair_type = self._dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        if member.kind == TypeKind.DICT and len(member.args) == 2:
            return member.args[0], member.args[1]
        return self._dict_constructor_pair_type(member)

    def _static_dict_dynamic_update_entry(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        source: AbstractValue,
        *,
        require_disjoint: bool = True,
    ) -> tuple[object, AbstractValue] | None:
        if source.type_set.is_top or source.type_set.is_bottom:
            return None
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        for member in source.type_set.members:
            update_types = self._dict_update_source_key_value_types(source, member)
            if update_types is None:
                return None
            key_type, value_type = update_types
            key_set = key_set.join(TypeSet.of(key_type), max_members=self.max_variant_members)
            value_set = value_set.join(TypeSet.of(value_type), max_members=self.max_variant_members)
        if key_set.is_bottom or value_set.is_bottom:
            return None
        key_value = AbstractValue.from_type_set(
            key_set,
            storage_type=key_set.to_storage_type(),
            origin="dict.update dynamic key",
        )
        if require_disjoint and not self._static_dict_dynamic_key_cannot_match(entries, key_value):
            return None
        value = AbstractValue.from_type_set(
            value_set,
            storage_type=value_set.to_storage_type(),
            object_ids=source.contained_object_ids,
            contained_object_ids=source.contained_object_ids,
            local_ref_targets=source.local_ref_targets,
            origin="dict.update dynamic value",
        )
        return _dynamic_dict_key_marker(key_value), value

    def _static_dict_prefix_update_entries(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        source: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        prefix = self._static_iterable_prefix_entries(source)
        if prefix is None:
            return None
        updated = entries
        for entry in prefix:
            pair = self._static_pair_values(entry)
            if pair is None:
                return None
            key_value, item_value = pair
            if _is_static_dict_key(key_value.const_value):
                updated = tuple((key, value) for key, value in updated if key != key_value.const_value)
                updated = (*updated, (key_value.const_value, item_value))
                continue
            if key_value.const_value is UNKNOWN_CONST:
                updated = _normalize_static_dict_entries((*updated, (_dynamic_dict_key_marker(key_value), item_value)))
                continue
            return None
        dynamic_tail = self._static_dict_dynamic_update_entry(updated, source, require_disjoint=False)
        if dynamic_tail is None:
            return None
        return _normalize_static_dict_entries((*updated, dynamic_tail))

    def _dict_update_has_keyword_source(self, args: Sequence[AbstractValue]) -> bool:
        keyword_origins = {"dict.update keyword arguments", "dict.update dynamic keyword arguments"}
        return any(
            any(origin.reason in keyword_origins for origin in arg.origins)
            for arg in args
        )

    def _set_binary_result_local_ref_targets(
        self,
        name: str,
        receiver: AbstractValue,
        arguments: Sequence[AbstractValue],
    ) -> frozenset[str]:
        if name in {"union", "symmetric_difference", "intersection"}:
            targets = set(receiver.local_ref_targets)
            for argument in arguments:
                targets.update(argument.local_ref_targets)
            return frozenset(targets)
        if name == "difference":
            return receiver.local_ref_targets
        return frozenset()

    def _set_binary_result_contained_object_ids(
        self,
        name: str,
        receiver: AbstractValue,
        arguments: Sequence[AbstractValue],
    ) -> frozenset[str]:
        if name in {"union", "symmetric_difference", "intersection"}:
            object_ids = set(receiver.contained_object_ids)
            for argument in arguments:
                object_ids.update(self._iter_element_contained_object_ids(argument))
            return frozenset(object_ids)
        if name == "difference":
            return receiver.contained_object_ids
        return frozenset()

    def _container_copy_result_type(self, receiver: AbstractValue, typ: TypeKey) -> TypeKey:
        storage: TypeKey | None = None
        if receiver.storage_type is not None:
            parsed = parse_type(receiver.storage_type)
            if parsed.kind == typ.kind:
                storage = parsed
        if typ.kind == TypeKind.ILIST:
            source = storage if storage is not None else typ
            return TypeKey(TypeKind.LIST, args=source.args)
        return storage if storage is not None else typ

    def _single_container_element_storage(self, receiver: AbstractValue, kind: TypeKind) -> str | None:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind == kind and storage.args:
                return str(storage.args[0])
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        element_types = {
            str(member.args[0])
            for member in receiver.type_set.members
            if member.kind == kind and member.args
        }
        if len(element_types) != 1:
            return None
        return next(iter(element_types))

    def _iter_element_storage_type(self, value: AbstractValue, fallback: TypeSet | None = None) -> str:
        if value.storage_type is not None:
            storage = parse_type(value.storage_type)
            if storage.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
            } and storage.args:
                return str(storage.args[0])
            if storage.kind == TypeKind.DICT_ITEMS and len(storage.args) == 2:
                return str(TypeKey(TypeKind.TUPLE, args=(storage.args[0], storage.args[1])))
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return str(storage.args[0])
            if storage.kind == TypeKind.TUPLE:
                return TypeSet.from_iterable(storage.args).to_storage_type()
        return (fallback or self._iter_element_type_set(value)).to_storage_type()

    def _iter_element_value_from_storage(
        self,
        value: AbstractValue,
        origin: str,
        storage_type: str | None = None,
    ) -> AbstractValue:
        element_type = storage_type or self._iter_element_storage_type(value, self._iter_element_type_set(value))
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
            storage_type=element_type,
            object_ids=self._iter_element_contained_object_ids(value),
            local_ref_targets=value.local_ref_targets,
            origin=origin,
        )

    def _check_higher_order_callable_accepts_all(
        self,
        name: str,
        callback: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> None:
        missing_definition = False
        for callable_id in sorted(callback.callable_ids):
            lambda_def = self._lambda_defs.get(callable_id)
            if lambda_def is None:
                missing_definition = True
                continue
            function, _ = lambda_def
            ordered = self._complete_call_args(function.params, args, (), env)
            if ordered is None:
                raise TypeFlowError(f"{name}(...) callback does not accept {len(args)} argument(s)")
            self._check_function_params_accept_all(name, function, ordered)
        if not callback.callable_ids or missing_definition:
            signatures = self._callable_signature_members(callback)
            if signatures and not any(self._callable_signature_accepts_all_args(signature, args) for signature in signatures):
                arg_types = ", ".join(arg.storage_type or arg.type_set.to_storage_type() for arg in args)
                raise TypeFlowError(f"{name}(...) callback may receive argument type(s): {arg_types}")

    def _check_function_params_accept_all(
        self,
        name: str,
        function: FunctionDef,
        args: list[AbstractValue],
    ) -> None:
        type_params = set(function.type_params)
        generic_bindings: dict[str, TypeSet] = {}
        invariant_generic_bindings: set[str] = set()
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            for param, arg in zip(function.params, args, strict=True):
                param_annotation = self._effective_param_annotation(param, arg)
                if param_annotation is None:
                    continue
                if type_params and self._annotation_contains_generic(param_annotation, type_params):
                    pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param_annotation, module=self.current_module))
                    if self._bind_generic_annotation(
                        pattern,
                        self._accept_all_arg_type_set(arg),
                        type_params,
                        generic_bindings,
                        invariant_generic_bindings,
                    ):
                        continue
                elif self._value_assignable_to_storage(arg, param_annotation):
                    continue
                actual = arg.storage_type or arg.type_set.to_storage_type()
                raise TypeFlowError(
                    f"{name}(...) callback may receive {actual} but parameter '{param.name}' expects {param_annotation}"
                )
        finally:
            self.current_module = previous_module

    def _callable_signature_accepts_all_args(self, typ: TypeKey, args: list[AbstractValue]) -> bool:
        if typ.kind != TypeKind.CALLABLE or not typ.args:
            return False
        params = typ.args[:-1]
        if len(params) != len(args):
            return False
        generic_bindings: dict[str, TypeSet] = {}
        invariant_generic_bindings: set[str] = set()
        for param_type, arg in zip(params, args, strict=True):
            if self._callable_type_contains_generic(param_type):
                if self._bind_callable_generic_annotation(
                    param_type,
                    self._accept_all_arg_type_set(arg),
                    generic_bindings,
                    invariant_generic_bindings,
                ):
                    continue
                return False
            if not self._value_assignable_to_storage(arg, str(param_type)):
                return False
        return True

    def _accept_all_arg_type_set(self, value: AbstractValue) -> TypeSet:
        if value.storage_type is None:
            return value.type_set
        try:
            return TypeSet.from_iterable(type_members_from_storage_type(value.storage_type))
        except ValueError:
            return value.type_set

    def _coerce_value_for_static_container_storage(
        self,
        value: AbstractValue,
        storage_type: str | None,
    ) -> AbstractValue:
        if storage_type is None:
            return value
        expected_members = self._annotation_members(storage_type)
        coerced = self._coerce_numeric_value_to_declared_primitive(expected_members, value)
        if coerced is not None:
            return coerced
        if self._empty_container_assignable_to(value, storage_type):
            return self._coerce_value_for_declared_storage(storage_type, value)
        return value

    def _update_static_builtin_method_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        list_entries = self._static_list_entries(receiver)
        if list_entries is not None and self._receiver_has_kind(receiver, TypeKind.LIST):
            list_element_type = self._single_container_element_storage(receiver, TypeKind.LIST)
            if expr.method_name == "append" and len(args) == 1:
                item = self._coerce_value_for_static_container_storage(args[0], list_element_type)
                return self._replace_static_container_facts(expr.receiver, receiver, (*list_entries, item), env)
            if expr.method_name == "extend" and len(args) == 1:
                extension = self._static_iterable_entries(args[0])
                if extension is not None:
                    if list_element_type is not None:
                        extension = tuple(
                            self._coerce_value_for_static_container_storage(item, list_element_type)
                            for item in extension
                        )
                    return self._replace_static_container_facts(expr.receiver, receiver, (*list_entries, *extension), env)
                dynamic_extension = self._dynamic_entries_from_sized_iterable(args[0], "list.extend")
                if dynamic_extension is not None:
                    if list_element_type is not None:
                        dynamic_extension = tuple(
                            self._coerce_value_for_static_container_storage(item, list_element_type)
                            for item in dynamic_extension
                        )
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        (*list_entries, *dynamic_extension),
                        env,
                    )
                prefix_extension = self._static_iterable_prefix_entries(args[0])
                if prefix_extension is not None:
                    if list_element_type is not None:
                        prefix_extension = tuple(
                            self._coerce_value_for_static_container_storage(item, list_element_type)
                            for item in prefix_extension
                        )
                    tail_facts = self._static_iterable_prefix_tail_child_facts(args[0])
                    tail_local_ref_targets, tail_contained_object_ids = tail_facts if tail_facts is not None else (
                        self._iter_element_local_ref_targets(args[0]),
                        self._iter_element_contained_object_ids(args[0]),
                    )
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const(
                            (*list_entries, *prefix_extension),
                            tail_local_ref_targets=tail_local_ref_targets,
                            tail_contained_object_ids=tail_contained_object_ids,
                            tail_child_facts_known=True,
                        ),
                        env,
                        extra_values=(args[0],),
                    )
                tail_local_ref_targets = self._values_local_ref_targets((args[0],), env)
                tail_contained_object_ids = self._values_contained_object_ids((args[0],), env)
                return self._replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    self._list_prefix_const(
                        list_entries,
                        tail_local_ref_targets=tail_local_ref_targets,
                        tail_contained_object_ids=tail_contained_object_ids,
                        tail_child_facts_known=True,
                    ),
                    env,
                    extra_values=(args[0],),
                )
            if expr.method_name == "insert" and len(args) == 2:
                item = self._coerce_value_for_static_container_storage(args[1], list_element_type)
                if not isinstance(args[0].const_value, int):
                    if not list_entries and self._type_set_assignable_to(args[0].type_set, "int64"):
                        return self._replace_static_container_facts(expr.receiver, receiver, (item,), env)
                    if self._type_set_assignable_to(args[0].type_set, "int64"):
                        updated = self._dynamic_static_list_insert_entries(list_entries, item)
                        return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                    return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(item,))
                position = self._normalize_list_insert_index(args[0].const_value, len(list_entries))
                updated = list(list_entries)
                updated.insert(position, item)
                return self._replace_static_container_facts(expr.receiver, receiver, tuple(updated), env)
            if expr.method_name == "pop":
                if not list_entries:
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                if not args:
                    return self._replace_static_container_facts(expr.receiver, receiver, tuple(list_entries[:-1]), env)
                if len(args) == 1 and isinstance(args[0].const_value, int):
                    position = args[0].const_value
                    if position < 0:
                        position += len(list_entries)
                    if position < 0 or position >= len(list_entries):
                        raise TypeFlowError(f"list index {args[0].const_value} is out of range")
                    updated = list(list_entries)
                    updated.pop(position)
                    return self._replace_static_container_facts(expr.receiver, receiver, tuple(updated), env)
                if len(args) == 1 and self._type_set_assignable_to(args[0].type_set, "int64"):
                    updated = self._dynamic_static_list_pop_entries(list_entries)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "remove" and len(args) == 1:
                updated = self._static_list_remove_entries(list_entries, args[0])
                if updated is None:
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "reverse" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, tuple(reversed(list_entries)), env)
            if expr.method_name == "sort" and len(args) <= 2:
                key, reverse_arg = self._list_sort_key_reverse_args(args)
                reverse = False
                if reverse_arg is not None:
                    if not isinstance(reverse_arg.const_value, bool):
                        return self._clear_static_container_facts(expr.receiver, receiver, env)
                    reverse = reverse_arg.const_value
                updated = (
                    self._static_list_sort_entries_by_key(
                        list_entries,
                        key,
                        env,
                        reverse=reverse,
                        call_site=f"method:{id(expr)}",
                    )
                    if key is not None
                    else self._static_list_sort_entries(list_entries, reverse=reverse)
                )
                if updated is None:
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        list_prefix = self._static_list_prefix_entries(receiver)
        if list_prefix is not None and self._receiver_has_kind(receiver, TypeKind.LIST):
            if expr.method_name in {"append", "extend"} and len(args) == 1:
                return self._replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    self._list_prefix_const_preserving_tail(receiver, list_prefix),
                    env,
                    extra_values=(args[0],),
                )
            if expr.method_name == "pop":
                if not args:
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, list_prefix[:-1]),
                        env,
                    )
                if len(args) == 1 and isinstance(args[0].const_value, int) and args[0].const_value >= 0:
                    position = args[0].const_value
                    if position < len(list_prefix):
                        updated = list(list_prefix)
                        updated.pop(position)
                        return self._replace_static_container_facts(
                            expr.receiver,
                            receiver,
                            self._list_prefix_const_preserving_tail(receiver, updated),
                            env,
                        )
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, list_prefix),
                        env,
                    )
                if len(args) == 1 and isinstance(args[0].const_value, int) and args[0].const_value < 0:
                    keep = max(0, len(list_prefix) + args[0].const_value)
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                        env,
                    )
                if len(args) == 1 and self._type_set_assignable_to(args[0].type_set, "int64"):
                    updated = self._dynamic_static_list_pop_entries(list_prefix)
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, updated),
                        env,
                    )
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name == "insert" and len(args) == 2:
                list_element_type = self._single_container_element_storage(receiver, TypeKind.LIST)
                item = self._coerce_value_for_static_container_storage(args[1], list_element_type)
                if isinstance(args[0].const_value, int) and args[0].const_value >= 0:
                    position = args[0].const_value
                    if position <= len(list_prefix):
                        updated = list(list_prefix)
                        updated.insert(position, item)
                        return self._replace_static_container_facts(
                            expr.receiver,
                            receiver,
                            self._list_prefix_const_preserving_tail(receiver, updated),
                            env,
                        )
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, list_prefix),
                        env,
                        extra_values=(item,),
                    )
                if isinstance(args[0].const_value, int) and args[0].const_value < 0:
                    keep = max(0, len(list_prefix) + args[0].const_value)
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                        env,
                        extra_values=(item,),
                    )
                if self._type_set_assignable_to(args[0].type_set, "int64"):
                    updated = self._dynamic_list_prefix_insert_entries(list_prefix, item)
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._list_prefix_const_preserving_tail(receiver, updated),
                        env,
                        extra_values=(item,),
                    )
                return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=(item,))
            if expr.method_name == "remove" and len(args) == 1:
                updated = self._static_list_remove_entries(list_prefix, args[0])
                if updated is not None:
                    if not (isinstance(updated, tuple) and len(updated) == 2 and updated[0] == "list_prefix"):
                        updated = self._list_prefix_const_preserving_tail(receiver, updated)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name in {"reverse", "sort"}:
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        if self._receiver_has_kind(receiver, TypeKind.SET):
            set_entries = self._static_list_entries(receiver)
            if set_entries is not None:
                set_element_type = self._single_container_element_storage(receiver, TypeKind.SET)
                if expr.method_name == "add" and len(args) == 1:
                    item = self._coerce_value_for_static_container_storage(args[0], set_element_type)
                    if item.const_value is UNKNOWN_CONST:
                        maybe_item = self._static_set_maybe_present_entry(item)
                        return self._replace_static_container_facts(expr.receiver, receiver, (*set_entries, maybe_item), env)
                    if any(entry.const_value == item.const_value for entry in set_entries):
                        return self._replace_static_container_facts(expr.receiver, receiver, set_entries, env)
                    return self._replace_static_container_facts(expr.receiver, receiver, (*set_entries, item), env)
                if expr.method_name == "update":
                    updated = self._static_set_multi_entries("union", receiver, args)
                    if updated is None:
                        return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=args)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name in {"intersection_update", "difference_update", "symmetric_difference_update"}:
                    if expr.method_name == "symmetric_difference_update" and len(args) != 1:
                        return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=args)
                    op_name = expr.method_name.removesuffix("_update")
                    updated = self._static_set_multi_entries(op_name, receiver, args)
                    if updated is None:
                        extra_values = args if expr.method_name == "symmetric_difference_update" else ()
                        return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=extra_values)
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name in {"remove", "discard"} and len(args) == 1:
                    updated = self._static_set_remove_entries(set_entries, args[0])
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if expr.method_name == "pop" and not args:
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._dynamic_static_set_pop_entries(set_entries),
                        env,
                    )
                if expr.method_name == "clear" and not args:
                    return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            if expr.method_name == "update" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
            if expr.method_name == "update" and args:
                updated: tuple[tuple[object, AbstractValue], ...] = dict_entries
                for source in args:
                    updates = self._static_dict_entries(source)
                    if updates is None:
                        updates = self._static_dict_constructor_entries(source)
                    if updates is None:
                        prefix_updates = self._static_dict_prefix_update_entries(updated, source)
                        if prefix_updates is not None:
                            updated = prefix_updates
                            continue
                    if updates is None:
                        dynamic_update = self._static_dict_dynamic_update_entry(updated, source, require_disjoint=False)
                        if dynamic_update is not None:
                            updated = _normalize_static_dict_entries((*updated, dynamic_update))
                            continue
                        return self._clear_static_container_facts(expr.receiver, receiver, env, extra_values=args)
                    updated = self._apply_static_dict_update_entries(updated, updates)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "remove" and len(args) == 1 and _is_static_dict_key(args[0].const_value):
                updated = tuple((key, item) for key, item in dict_entries if key != args[0].const_value)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "remove" and len(args) == 1 and self._static_dict_dynamic_key_cannot_match(dict_entries, args[0]):
                return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
            if expr.method_name == "remove" and len(args) == 1:
                updated = self._static_dict_dynamic_remove_entries(dict_entries, args[0])
                if updated is not None:
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "pop" and len(args) in {1, 2}:
                if not _is_static_dict_key(args[0].const_value):
                    if self._static_dict_dynamic_key_cannot_match(dict_entries, args[0]):
                        return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
                    updated = self._static_dict_dynamic_remove_entries(dict_entries, args[0])
                    if updated is not None:
                        return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                updated = tuple((key, item) for key, item in dict_entries if key != args[0].const_value)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "popitem" and not args:
                updated = self._static_dict_popitem_updated_entries(dict_entries)
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            if expr.method_name == "setdefault" and len(args) in {1, 2}:
                default = args[1] if len(args) == 2 else AbstractValue.of_type("NoneType", const_value=None, origin="dict.setdefault default")
                if not _is_static_dict_key(args[0].const_value):
                    updated = _normalize_static_dict_entries((*dict_entries, (_dynamic_dict_key_marker(args[0]), default)))
                    return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
                if any(key == args[0].const_value for key, _ in dict_entries):
                    return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
                return self._replace_static_container_facts(expr.receiver, receiver, (*dict_entries, (args[0].const_value, default)), env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        if expr.method_name == "clear" and not args and (
            self._receiver_has_kind(receiver, TypeKind.LIST)
            or self._receiver_has_kind(receiver, TypeKind.DICT)
            or self._receiver_has_kind(receiver, TypeKind.SET)
        ):
            return self._replace_static_container_facts(expr.receiver, receiver, (), env)
        return self._clear_static_container_facts(
            expr.receiver,
            receiver,
            env,
            extra_values=self._builtin_mutation_written_values(expr.method_name, args),
        )
