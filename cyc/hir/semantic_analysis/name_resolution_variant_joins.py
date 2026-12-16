"""Resolves explicit variant/union joins in branches."""

from __future__ import annotations

import copy
from typing import cast, override

from cyc.hir.nodes import (
    HirBinOp,
    HirCall,
    HirDictLiteral,
    HirExpression,
    HirGenericClassType,
    HirIf,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirScope,
    HirSetLiteral,
    HirStatement,
    HirTernary,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.name_resolution_statement_host import (
    StatementNameResolutionMixinBase,
)
from cyc.hir.type_identity import (
    is_str_hir_type,
    semantic_type_key,
    semantic_types_equal,
)

__all__: list[str] = ["VariantJoinNameResolutionMixin"]


class VariantJoinNameResolutionMixin(StatementNameResolutionMixinBase):
    """Encapsulates name-binding rules related to variant_union."""

    @override
    def _prepare_if_variant_union_bindings(self, stmt: HirIf) -> None:
        branches = self._if_explicit_variant_union_branches(stmt)
        if not branches:
            return
        self._prepare_explicit_variant_union_binding(stmt, branches)

    @override
    def _prepare_explicit_variant_union_binding(
        self,
        stmt: HirStatement,
        branches: list[dict[str, list[HirVarDecl]]],
    ) -> None:
        name = next(iter(branches[0]))
        existing = self._current_scope.lookup_in_function_scope(name)
        if existing is not None:
            return
        annotation = None
        for writes in branches:
            for decl in writes[name]:
                if decl.type_annotation is not None:
                    annotation = copy.deepcopy(decl.type_annotation)
                    break
            if annotation is not None:
                break
        if annotation is None:
            return
        self._resolve_type_exprs(annotation)
        if isinstance(annotation, HirUnionType):
            annotation = HirVariantType(members=annotation.members)
        union_decl = HirVarDecl(
            name=name,
            type_annotation=annotation,
        )
        self._current_scope.binding_scope().define(name, union_decl)
        stmt.predeclared_variant_union_decls = [union_decl]
        for writes in branches:
            for decl in writes[name]:
                decl.is_redefinition = True
                decl.redefined_target = union_decl
                decl.is_variant_union_initial_write = True

    @override
    def _explicit_variant_union_branches_from_bodies(
        self,
        branch_bodies: list[list[HirStatement]],
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        if len(branch_bodies) < 2:
            return None
        per_branch = [
            self._explicit_variant_union_decls_in_branch(body) for body in branch_bodies
        ]
        common_names = set(per_branch[0])
        for writes in per_branch[1:]:
            common_names &= set(writes)
        if len(common_names) != 1:
            return None
        name = next(iter(common_names))
        explicit_annotations = [
            decl.type_annotation
            for writes in per_branch
            for decl in writes[name]
            if decl.type_annotation is not None
        ]
        if not explicit_annotations:
            return None
        annotation_key = semantic_type_key(explicit_annotations[0])
        for annotation in explicit_annotations[1:]:
            if semantic_type_key(annotation) != annotation_key:
                return None
        for writes in per_branch:
            if len(writes[name]) != 1:
                return None
        return [{name: writes[name]} for writes in per_branch]

    @override
    def _if_explicit_variant_union_branches(
        self,
        stmt: HirIf,
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        if self._if_variant_union_has_implicit_fallthrough(stmt):
            return None
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        return self._explicit_variant_union_branches_from_bodies(branch_bodies)

    @override
    def _if_variant_union_has_implicit_fallthrough(self, stmt: HirIf) -> bool:
        fallthrough_possible = True
        cond_value = self._const_bool(stmt.cond)
        if cond_value is True:
            fallthrough_possible = False
        for cond, _body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            cond_value = self._const_bool(cond)
            if cond_value is True:
                fallthrough_possible = False
        return fallthrough_possible and not stmt.else_body

    def _explicit_variant_union_decls_in_branch(
        self, body: list[HirStatement]
    ) -> dict[str, list[HirVarDecl]]:
        writes: dict[str, list[HirVarDecl]] = {}
        repeated_names: set[str] = set()
        for stmt in body:
            stmt_writes = self._explicit_variant_union_decls_in_statement(stmt)
            if not stmt_writes:
                continue
            for name, candidates in stmt_writes.items():
                if name in writes or name in repeated_names:
                    _ = writes.pop(name, None)
                    repeated_names.add(name)
                    continue
                writes[name] = candidates
        return writes

    def _explicit_variant_union_decls_in_statement(
        self,
        stmt: HirStatement,
    ) -> dict[str, list[HirVarDecl]] | None:
        if isinstance(stmt, HirVarDecl):
            if stmt.initializer is None:
                return None
            if (
                stmt.type_annotation is not None
                and not self._explicit_variant_union_annotation(stmt.type_annotation)
            ):
                return None
            return {stmt.name: [stmt]}
        if isinstance(stmt, HirIf):
            return self._explicit_variant_union_decls_from_nested_if(stmt)
        return None

    def _explicit_variant_union_decls_from_nested_if(
        self,
        stmt: HirIf,
    ) -> dict[str, list[HirVarDecl]] | None:
        branches = self._if_explicit_variant_union_branches(stmt)
        if not branches:
            return None
        name = next(iter(branches[0]))
        candidates: list[HirVarDecl] = []
        for writes in branches:
            candidates.extend(writes[name])
        return {name: candidates}

    def _explicit_variant_union_annotation(self, typ: HirType) -> bool:
        return isinstance(
            self._explicit_variant_union_annotation_type(typ),
            (HirVariantType, HirUnionType),
        )

    def _explicit_variant_union_annotation_type(
        self, typ: HirType, seen: set[str] | None = None
    ) -> HirType:
        if isinstance(typ, HirUnresolvedType):
            alias_type = self._explicit_variant_union_alias_target(typ, seen or set())
            if alias_type is not None:
                return alias_type
        return typ

    def _explicit_variant_union_alias_target(
        self, typ: HirUnresolvedType, seen: set[str]
    ) -> HirType | None:
        if typ.name in seen:
            return None
        seen.add(typ.name)
        scope = (
            cast(HirScope, cast(object, typ.scope))
            if typ.scope is not None
            else self._current_scope
        )
        target = scope.lookup(typ.name)
        if isinstance(target, HirTypeAlias):
            return self._explicit_variant_union_normalize_alias_target(
                target.target_type, seen
            )
        if isinstance(target, HirVarDecl):
            alias = target.type_alias_target
            if isinstance(alias, HirTypeAlias):
                return self._explicit_variant_union_normalize_alias_target(
                    alias.target_type, seen
                )
            alias_target = self._explicit_variant_union_alias_var_target(target)
            if alias_target is not None:
                return self._explicit_variant_union_normalize_alias_target(
                    alias_target.target_type, seen
                )
        return None

    def _explicit_variant_union_normalize_alias_target(
        self, typ: HirType, seen: set[str]
    ) -> HirType:
        typ = copy.deepcopy(typ)
        self._resolve_type_exprs(typ)
        typ = self._explicit_variant_union_annotation_type(typ, seen)
        if isinstance(typ, HirUnionType):
            return HirVariantType(members=typ.members)
        return typ

    def _explicit_variant_union_alias_var_target(
        self, decl: HirVarDecl
    ) -> HirTypeAlias | None:
        initializer = decl.initializer
        if not isinstance(initializer, HirNameRef):
            return None
        target = initializer.resolved_def
        if isinstance(target, HirTypeAlias):
            return target
        if isinstance(target, HirVarDecl):
            alias = target.type_alias_target
            if isinstance(alias, HirTypeAlias):
                return alias
            return self._explicit_variant_union_alias_var_target(target)
        return None

    @override
    def _variant_union_member_type(self, expr: HirExpression) -> HirType | None:
        constructor_class = self._constructor_class_for_name_ref_call(expr)
        if constructor_class is not None:
            return HirUnresolvedType(name=constructor_class.name)
        inferred_type = self._static_variant_union_member_type(expr)
        if inferred_type is not None:
            return inferred_type
        return None

    def _static_variant_union_member_type(self, expr: HirExpression) -> HirType | None:
        if isinstance(expr, HirLiteral):
            if expr.kind == "int":
                return HirPrimitiveType(kind=PrimitiveKind.INT64)
            if expr.kind == "float":
                return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
            if expr.kind == "str":
                return HirUnresolvedType(name="str")
            if expr.kind == "bool":
                return HirPrimitiveType(kind=PrimitiveKind.BOOL)
            if expr.kind == "none":
                return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        if isinstance(expr, HirListLiteral):
            return self._static_list_literal_variant_member_type(expr)
        if isinstance(expr, HirTupleLiteral):
            return self._static_tuple_literal_variant_member_type(expr)
        if isinstance(expr, HirDictLiteral):
            return self._static_dict_literal_variant_member_type(expr)
        if isinstance(expr, HirSetLiteral):
            return self._static_set_literal_variant_member_type(expr)
        if isinstance(expr, HirUnaryOp):
            operand_type = self._static_variant_union_member_type(expr.operand)
            if (
                expr.op in ("+", "-", "~")
                and isinstance(operand_type, HirPrimitiveType)
                and operand_type.kind == PrimitiveKind.INT64
            ):
                return operand_type
            if (
                expr.op in ("+", "-")
                and isinstance(operand_type, HirPrimitiveType)
                and operand_type.kind == PrimitiveKind.FLOAT64
            ):
                return operand_type
            if expr.op == "not":
                return HirPrimitiveType(kind=PrimitiveKind.BOOL)
            return None
        if isinstance(expr, HirBinOp):
            left_type = self._static_variant_union_member_type(expr.left)
            right_type = self._static_variant_union_member_type(expr.right)
            if left_type is None or right_type is None:
                return None
            if expr.op in ("==", "!=", "<", ">", "<=", ">="):
                return HirPrimitiveType(kind=PrimitiveKind.BOOL)
            if expr.op in ("+", "-", "*", "/", "%"):
                left_kind = (
                    left_type.kind if isinstance(left_type, HirPrimitiveType) else None
                )
                right_kind = (
                    right_type.kind
                    if isinstance(right_type, HirPrimitiveType)
                    else None
                )
                number_kinds = (PrimitiveKind.INT64, PrimitiveKind.FLOAT64)
                if (
                    (
                        left_kind == PrimitiveKind.FLOAT64
                        or right_kind == PrimitiveKind.FLOAT64
                    )
                    and left_kind in number_kinds
                    and right_kind in number_kinds
                ):
                    return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
                if (
                    left_kind == PrimitiveKind.INT64
                    and right_kind == PrimitiveKind.INT64
                ):
                    return HirPrimitiveType(kind=PrimitiveKind.INT64)
                if (
                    expr.op == "+"
                    and is_str_hir_type(left_type)
                    and is_str_hir_type(right_type)
                ):
                    return left_type
            return None
        if isinstance(expr, HirTernary):
            true_type = self._static_variant_union_member_type(expr.true_val)
            false_type = self._static_variant_union_member_type(expr.false_val)
            if (
                true_type is not None
                and false_type is not None
                and semantic_types_equal(true_type, false_type)
            ):
                return true_type
            return None
        if isinstance(expr, HirCall):
            return self._static_call_return_variant_member_type(expr)
        if isinstance(expr, HirNameRef):
            return self._static_name_ref_variant_member_type(expr)
        return None

    def _static_tuple_literal_variant_member_type(
        self, expr: HirTupleLiteral
    ) -> HirType | None:
        element_types: list[HirType] = []
        for element in expr.elements:
            current = self._static_variant_union_member_type(element)
            if current is None or not self._static_trivial_variant_member_type(current):
                return None
            element_types.append(copy.deepcopy(current))
        return HirTupleType(elements=element_types)

    def _static_list_literal_variant_member_type(
        self, expr: HirListLiteral
    ) -> HirType | None:
        if not expr.elements:
            return None
        elem_type = None
        for element in expr.elements:
            current = self._variant_union_member_type(element)
            if current is None:
                return None
            if elem_type is None:
                elem_type = current
                continue
            if not self._static_variant_member_types_match(elem_type, current):
                return None
        assert elem_type is not None
        return HirGenericClassType(
            name="list", type_args=[copy.deepcopy(elem_type)]
        )
