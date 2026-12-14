"""Entry-point dispatch and static argument unpacking for call expressions."""

from __future__ import annotations

import copy
from typing import override

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirCallSourceEntry,
    HirClass,
    HirCrefType,
    HirExpression,
    HirFuncType,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirKwStarArg,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirStarArg,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallDispatchMixin"]


class CallDispatchMixin(CallExpressionInferenceMixinBase):
    """Dispatch the call entry point and expand static positional and keyword arguments."""

    def _infer_call_expr(self, expr: HirCall) -> None:
        # Re-inference may change the callee type; stale zero-value call decisions must not carry over to the new dispatch.
        expr.is_type_object_zero_call = False
        alias_constructor_class = self._type_alias_call_constructor_class(expr)
        if alias_constructor_class is not None:
            if not isinstance(expr.callee, HirNameRef):
                raise TypeError("type alias constructor requires a name callee")
            for arg in expr.args:
                self._infer_expr(arg)
            for arg in expr.kwargs.values():
                self._infer_expr(arg)
            for arg in expr.kw_unpack_args:
                self._infer_expr(arg)
            self._expand_star_call_args(expr)
            self._expand_kw_star_call_args(expr)
            expr.type_alias_constructor_class = alias_constructor_class
            expr.callee.resolved_def = alias_constructor_class
            self._infer_constructor_call_expr(expr, alias_constructor_class)
            return

        if isinstance(expr.callee, HirAttr):
            self._infer_expr(expr.callee.obj)
        else:
            self._infer_expr(expr.callee)
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)
        for arg in expr.kw_unpack_args:
            self._infer_expr(arg)
        self._expand_star_call_args(expr)
        self._expand_kw_star_call_args(expr)

        if self._infer_nullary_ref_load(expr):
            return

        imported_class = self._class_name_call_target(expr)
        if imported_class is not None:
            if imported_class.generic_params:
                imported_class = self._generic_class_instance_for_type(
                    HirGenericClassType(name=imported_class.name, type_args=[]),
                    target=imported_class,
                )
                expr.callee.resolved_def = imported_class
            self._infer_constructor_call_expr(expr, imported_class)
            return

        interface_type_object_cases = self._interface_type_object_constructor_cases(
            expr
        )
        if interface_type_object_cases:
            expr.runtime_dispatch.interface_type_object_constructor_cases = (
                interface_type_object_cases
            )
            expr.resolved_type = interface_type_object_cases[0].result_variant_type
            return
        type_object_class = self._type_object_expr_constructor_class(expr.callee)
        if type_object_class is not None:
            if type_object_class.generic_params:
                type_object_class = self._generic_class_instance_for_type(
                    HirGenericClassType(name=type_object_class.name, type_args=[]),
                    target=type_object_class,
                )
            expr.type_object_constructor_class = type_object_class
            self._infer_constructor_call_expr(expr, type_object_class)
            return

        variant_type_object_cases = self._variant_type_object_constructor_cases(expr)
        if variant_type_object_cases:
            expr.runtime_dispatch.variant_type_object_constructor_cases = (
                variant_type_object_cases
            )
            expr.resolved_type = variant_type_object_cases[0].result_variant_type
            return

        if self._infer_type_object_zero_call(expr):
            return

        if isinstance(expr.callee, HirAttr):
            self._infer_attr_call_expr(expr)
        elif isinstance(expr.callee, HirNameRef):
            self._infer_name_call_expr(expr)

        if (
            expr.resolved_type is None
            and self._infer_builtin_exception_constructor_call(expr)
        ):
            return

        if expr.resolved_type is None:
            callee_type = self._resolve_type(expr.callee.resolved_type)
            if isinstance(callee_type, HirFuncType):
                self._infer_function_value_call_expr(expr, callee_type)

        if expr.resolved_type is None:
            self._raise_unresolved_call(expr)

    def _raise_unresolved_call(self, expr: HirCall) -> None:
        if isinstance(expr.callee, HirAttr):
            receiver_type = self._resolve_type(expr.callee.obj.resolved_type)
            if isinstance(receiver_type, HirVrefType):
                raise self._type_error_cls(
                    f"{self._call_type_display(receiver_type)} has no method {expr.callee.name}"
                )
            if isinstance(receiver_type, HirPtrType):
                raise self._type_error_cls(
                    f"{self._call_type_display(receiver_type)} has no method {expr.callee.name}"
                )
            if isinstance(receiver_type, HirRefType):
                receiver_type = self._resolve_type(receiver_type.inner)
            if isinstance(receiver_type, HirUnresolvedType):
                raise self._type_error_cls(
                    f"{receiver_type.name} has no method {expr.callee.name}"
                )
            raise self._type_error_cls(
                f"{self._call_type_display(receiver_type)} has no method {expr.callee.name}"
            )
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if callee_type is not None:
            raise self._type_error_cls(
                f"{self._call_type_display(callee_type)} is not callable"
            )
        raise self._type_error_cls("unresolved call expression")

    def _infer_builtin_exception_constructor_call(self, expr: HirCall) -> bool:
        if (
            not isinstance(expr.callee, HirNameRef)
            or expr.callee.name not in BUILTIN_EXCEPTIONS
        ):
            return False
        if not self._allow_builtin_exception_constructor_call:
            raise self._type_error_cls(
                "built-in exception constructor calls are only valid in raise statements"
            )
        if expr.kwargs:
            raise self._type_error_cls("built-in exception messages must be positional")
        if len(expr.args) > 1:
            raise self._type_error_cls(
                "built-in exception constructor accepts at most one message"
            )
        if expr.args:
            argument_type = expr.args[0].resolved_type
            if argument_type is None:
                raise self._type_error_cls("exception message type is unresolved")
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.STR),
                argument_type,
            )
        expr.resolved_type = HirUnresolvedType(name=expr.callee.name)
        return True

    def _call_type_display(self, typ: HirType | None) -> str:
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirPtrType):
            return f"ptr[{self._call_type_display(typ.inner)}]"
        if isinstance(typ, HirRefType):
            return f"ref[{self._call_type_display(typ.inner)}]"
        if isinstance(typ, HirCrefType):
            return f"cref[{self._call_type_display(typ.inner)}]"
        if isinstance(typ, HirVrefType):
            return f"vref[{self._call_type_display(typ.inner)}]"
        if isinstance(typ, HirTypeObjectType):
            return f"type[{self._call_type_display(typ.inner)}]"
        return repr(typ)

    def _type_alias_call_constructor_class(self, expr: HirCall) -> HirClass | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        if expr.callee.generic_type_object_type is not None:
            return None
        alias_decl = None
        target = expr.callee.resolved_def
        if isinstance(target, HirTypeAlias):
            alias_decl = target
        elif isinstance(target, HirVarDecl):
            alias = target.type_alias_target
            if isinstance(alias, HirTypeAlias):
                alias_decl = alias
        if alias_decl is None:
            return None
        declared_type = alias_decl.declared_target_type or alias_decl.target_type
        template = alias_decl.generic_class_template
        if isinstance(declared_type, HirGenericClassType) and isinstance(
            template, HirClass
        ):
            return self._generic_class_instance_for_type(
                copy.deepcopy(declared_type), target=template
            )
        target_type = alias_decl.target_type
        resolved = self._resolve_type(target_type)
        if isinstance(resolved, HirUnresolvedType):
            return self._classes.get(resolved.name)
        return None

    @override
    def _class_name_call_target(self, expr: HirCall) -> HirClass | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        if expr.callee.generic_type_object_type is not None:
            return None
        target = expr.callee.resolved_def
        if isinstance(target, HirClass):
            return target
        if isinstance(target, HirVarDecl) and isinstance(
            target.class_alias_target,
            HirClass,
        ):
            target = target.class_alias_target
            expr.callee.resolved_def = target
            return target
        return None

    def _expand_star_call_args(self, expr: HirCall) -> None:
        if not any(isinstance(arg, HirStarArg) for arg in expr.args):
            return
        expanded: list[HirExpression] = []
        unpack_temps: list[HirVarDecl] = []
        star_replacements: dict[int, list[HirCallSourceEntry]] = {}
        for arg in expr.args:
            if not isinstance(arg, HirStarArg):
                expanded.append(arg)
                continue
            tuple_type = self._resolve_type(arg.value.resolved_type)
            if not isinstance(tuple_type, HirTupleType):
                raise self._type_error_cls(
                    "call argument unpacking with * requires a tuple value"
                )
            if isinstance(arg.value, HirTupleLiteral):
                expanded.extend(arg.value.elements)
                star_replacements[id(arg.value)] = [
                    HirCallSourceEntry(kind="pos", expr=elem)
                    for elem in arg.value.elements
                ]
                continue
            if isinstance(arg.value, HirNameRef):
                projections: list[HirCallSourceEntry] = []
                for index in range(len(tuple_type.elements)):
                    item = HirSubscript(
                        obj=copy.deepcopy(arg.value),
                        index=HirLiteral(value=index, kind="int"),
                    )
                    item.scope = arg.value.scope
                    self._infer_expr(item)
                    expanded.append(item)
                    projections.append(HirCallSourceEntry(kind="pos", expr=item))
                star_replacements[id(arg.value)] = projections
                continue
            temp = self._make_call_unpack_temp(arg.value, tuple_type)
            unpack_temps.append(temp)
            entries: list[HirCallSourceEntry] = [
                HirCallSourceEntry(kind="star", expr=arg.value, unpack_temp=temp)
            ]
            for index in range(len(tuple_type.elements)):
                item = HirSubscript(
                    obj=HirNameRef(name=temp.name, resolved_def=temp),
                    index=HirLiteral(value=index, kind="int"),
                )
                item.scope = arg.value.scope
                self._infer_expr(item)
                expanded.append(item)
                entries.append(HirCallSourceEntry(kind="pos", expr=item))
            star_replacements[id(arg.value)] = entries
        expr.args = expanded
        if unpack_temps:
            expr.unpack_temporaries.extend(unpack_temps)
        if expr.source_entries and star_replacements:
            rebuilt: list[HirCallSourceEntry] = []
            for entry in expr.source_entries:
                if entry.kind == "star" and id(entry.expr) in star_replacements:
                    rebuilt.extend(star_replacements.pop(id(entry.expr)))
                else:
                    rebuilt.append(entry)
            expr.source_entries = rebuilt

    def _make_call_unpack_temp(
        self, value: HirExpression, value_type: HirType
    ) -> HirVarDecl:
        # The composition root maintains the temporary variable counter for call expansion.
        counter = self._next_unpack_temp_counter()
        name = f"__cy_unpack_tmp_{counter}"
        temp = HirVarDecl(
            name=name,
            type_annotation=copy.deepcopy(value_type),
            initializer=value,
        )
        temp.resolved_type = copy.deepcopy(value_type)
        temp.scope = value.scope
        temp.is_synthetic_call_unpack_temp = True
        self._assigned.add(name)
        return temp

    @override
    def _expand_kw_star_call_args(
        self,
        expr: HirCall | HirGenericClassConsExpr,
    ) -> None:
        if not expr.kw_unpack_args:
            return
        pending: list[HirKwStarArg] = []
        prior_keys = set(expr.kwargs.keys())
        literal_replacements: dict[int, list[HirCallSourceEntry]] = {}
        for unpack in expr.kw_unpack_args:
            source = unpack.value
            literal = self._static_keyword_unpack_literal(source)
            if literal is None:
                pending.append(unpack)
                continue
            literal_keys: set[str] = set()
            literal_entries: list[HirCallSourceEntry] = []
            last_index_by_key: dict[str, int] = {}
            for key_expr, value_expr in literal.entries:
                if not isinstance(key_expr, HirLiteral) or key_expr.kind != "str":
                    raise self._type_error_cls(
                        "call keyword unpacking with ** requires string literal keys"
                    )
                if not isinstance(key_expr.value, str):
                    raise self._type_error_cls(
                        "call keyword unpacking with ** requires string literal keys"
                    )
                key_name = key_expr.value
                if key_name in prior_keys:
                    raise self._type_error_cls(
                        f"Keyword argument {key_name} passed multiple times"
                    )
                self._infer_expr(value_expr)
                if key_name in last_index_by_key:
                    prev_idx = last_index_by_key[key_name]
                    literal_entries[prev_idx] = HirCallSourceEntry(
                        kind="effect_only",
                        expr=literal_entries[prev_idx].expr,
                    )
                last_index_by_key[key_name] = len(literal_entries)
                literal_entries.append(
                    HirCallSourceEntry(kind="kw", expr=value_expr, keyword=key_name)
                )
                literal_keys.add(key_name)
                expr.kwargs[key_name] = value_expr
            prior_keys.update(literal_keys)
            literal_replacements[id(source)] = literal_entries
        expr.kw_unpack_args = pending
        if expr.source_entries and literal_replacements:
            rebuilt: list[HirCallSourceEntry] = []
            for entry in expr.source_entries:
                if entry.kind == "kwstar" and id(entry.expr) in literal_replacements:
                    rebuilt.extend(literal_replacements.pop(id(entry.expr)))
                else:
                    rebuilt.append(entry)
            expr.source_entries = rebuilt
