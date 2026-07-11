"""Statement-level name resolution helpers."""

import copy
from dataclasses import field

from cyc.hir.nodes import (
    HirAssign,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirDel,
    HirDictLiteral,
    HirDictType,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFunction,
    HirGenericClassType,
    HirGlobal,
    HirIf,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNonlocal,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirReturn,
    HirScope,
    HirSetLiteral,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirWhile,
    PrimitiveKind,
)
from cyc.mir.exception_abi import exception_record_value_type


class StatementNameResolutionMixin:
    """Resolve statement contents and introduce statement-local bindings."""

    def _resolve_stmt(self, stmt: HirStatement) -> HirStatement:
        stmt.scope = self._current_scope
        if isinstance(stmt, HirVarDecl):
            self._resolve_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            replacement = self._type_alias_stmt_subscript_fallback(stmt)
            if replacement is not stmt:
                self._resolve_var_decl(replacement)
                return replacement
            self._resolve_type_alias_stmt(stmt)
        elif isinstance(stmt, HirReturn):
            if stmt.value:
                self._resolve_expr(stmt.value)
        elif isinstance(stmt, HirExprStmt):
            self._resolve_expr(stmt.expr)
        elif isinstance(stmt, HirDel):
            self._resolve_expr(stmt.target)
        elif isinstance(stmt, HirAssign):
            self._resolve_expr(stmt.value)
            self._resolve_assignment_target(stmt.target)
        elif isinstance(stmt, HirIf):
            self._resolve_if_stmt(stmt)
        elif isinstance(stmt, HirMatch):
            self._resolve_match_stmt(stmt)
        elif isinstance(stmt, HirWhile):
            self._resolve_expr(stmt.cond)
            for child in stmt.body:
                self._resolve_stmt(child)
        elif isinstance(stmt, HirFor):
            self._resolve_for_stmt(stmt)
        elif isinstance(stmt, HirTry):
            self._resolve_try_stmt(stmt)
        elif isinstance(stmt, HirRaise):
            if stmt.expr:
                self._resolve_expr(stmt.expr)
        elif isinstance(stmt, HirNonlocal):
            self._resolve_nonlocal_stmt(stmt)
        elif isinstance(stmt, HirGlobal):
            self._resolve_global_stmt(stmt)
        elif isinstance(stmt, HirFunction):
            self._resolve_local_function_stmt(stmt)
        return stmt

    def _resolve_if_stmt(self, stmt: HirIf) -> None:
        self._resolve_expr(stmt.cond)
        incoming_after_cond = self._outer_read_marker()
        branch_specs: list[tuple[list[HirStatement], set[str], bool]] = []
        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            branch_specs.append((stmt.then_body, incoming_after_cond, True))
        fallthrough_possible = cond_value is not True

        current_marker = set(incoming_after_cond)
        for cond, body in stmt.elif_clauses:
            if fallthrough_possible:
                self._set_outer_read_marker(current_marker)
                self._resolve_expr(cond)
                current_marker = self._outer_read_marker()
                cond_value = self._const_bool(cond)
                if cond_value is not False:
                    branch_specs.append((body, current_marker, True))
                if cond_value is True:
                    fallthrough_possible = False
            else:
                saved_marker = self._outer_read_marker()
                self._set_outer_read_marker(set())
                self._resolve_expr(cond)
                self._set_outer_read_marker(saved_marker)
                branch_specs.append((body, set(), False))
        if stmt.else_body:
            branch_specs.append((stmt.else_body, current_marker, fallthrough_possible))
        self._prepare_if_variant_union_bindings(stmt)
        self._check_if_outer_read_local_write_ambiguity(stmt)
        fallthrough_markers: list[set[str]] = []
        for body, marker, reachable in branch_specs:
            final_marker, can_fallthrough = self._resolve_body_with_outer_read_marker(
                body,
                marker if reachable else set(),
            )
            if reachable and can_fallthrough:
                fallthrough_markers.append(final_marker)
        if fallthrough_possible and not stmt.else_body:
            fallthrough_markers.append(current_marker)
        self._set_outer_read_marker(set().union(*fallthrough_markers) if fallthrough_markers else current_marker)

    def _resolve_body_with_outer_read_marker(
        self,
        body: list[HirStatement],
        incoming: set[str],
    ) -> tuple[set[str], bool]:
        self._set_outer_read_marker(incoming)
        for index, child in enumerate(body):
            body[index] = self._resolve_stmt(child)
            child = body[index]
            if self._name_resolution_stmt_stops_current_flow(child):
                return self._outer_read_marker(), False
        return self._outer_read_marker(), True

    def _name_resolution_stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        if isinstance(stmt, (HirBreak, HirContinue, HirRaise, HirReturn)):
            return True
        if isinstance(stmt, HirIf):
            return not self._name_resolution_if_can_fallthrough(stmt)
        if isinstance(stmt, HirMatch):
            return not self._name_resolution_match_can_fallthrough(stmt)
        if isinstance(stmt, HirTry):
            return not self._name_resolution_try_can_fallthrough(stmt)
        if isinstance(stmt, HirWhile):
            cond_value = self._const_bool(stmt.cond)
            return (
                cond_value is True
                and not self._name_resolution_block_can_fallthrough(stmt.body)
                and not self._block_has_break_to_current_loop(stmt.body)
            )
        return False

    def _name_resolution_block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        for child in body:
            if self._name_resolution_stmt_stops_current_flow(child):
                return False
        return True

    def _name_resolution_if_can_fallthrough(self, stmt: HirIf) -> bool:
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        if self._if_variant_union_has_implicit_fallthrough(stmt):
            return True
        return any(self._name_resolution_block_can_fallthrough(body) for body in branch_bodies)

    def _name_resolution_match_can_fallthrough(self, stmt: HirMatch) -> bool:
        has_wildcard = False
        for case in stmt.cases:
            if self._name_resolution_block_can_fallthrough(case.body):
                return True
            if case.kind == "wildcard":
                has_wildcard = True
                break
        return not has_wildcard

    def _name_resolution_try_can_fallthrough(self, stmt: HirTry) -> bool:
        if stmt.finally_body and not self._name_resolution_block_can_fallthrough(stmt.finally_body):
            return False
        if self._name_resolution_block_can_fallthrough(stmt.body):
            return True
        return any(
            self._name_resolution_block_can_fallthrough(body)
            for _exc_type, _as_name, body in stmt.except_clauses
        )

    def _prepare_if_variant_union_bindings(self, stmt: HirIf) -> None:
        branches = self._if_explicit_variant_union_branches(stmt)
        if not branches:
            return
        self._prepare_explicit_variant_union_binding(stmt, branches)

    def _prepare_explicit_variant_union_binding(
        self,
        stmt: HirStatement,
        branches: list[dict[str, list[HirVarDecl]]],
    ) -> None:
        name = next(iter(branches[0]))
        existing = self._current_scope.lookup(name)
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
        union_decl._explicit_variant_union_decl = True
        self._current_scope.define(name, union_decl)
        stmt._predeclare_explicit_variant_union_decls = [union_decl]
        for writes in branches:
            for decl in writes[name]:
                decl._is_redefinition = True
                decl._redefined_target = union_decl
                decl._variant_union_initial_write = True

    def _explicit_variant_union_branches_from_bodies(
        self,
        branch_bodies: list[list[HirStatement]],
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        if len(branch_bodies) < 2:
            return None
        per_branch = [self._explicit_variant_union_decls_in_branch(body) for body in branch_bodies]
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
        annotation_key = repr(explicit_annotations[0])
        for annotation in explicit_annotations[1:]:
            if repr(annotation) != annotation_key:
                return None
        for writes in per_branch:
            if len(writes[name]) != 1:
                return None
        return [{name: writes[name]} for writes in per_branch]

    def _if_explicit_variant_union_branches(
        self,
        stmt: HirIf,
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        if self._if_variant_union_has_implicit_fallthrough(stmt):
            return None
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        return self._explicit_variant_union_branches_from_bodies(branch_bodies)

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

    def _explicit_variant_union_decls_in_branch(self, body: list[HirStatement]) -> dict[str, list[HirVarDecl]]:
        writes: dict[str, list[HirVarDecl]] = {}
        repeated_names: set[str] = set()
        for stmt in body:
            stmt_writes = self._explicit_variant_union_decls_in_statement(stmt)
            if not stmt_writes:
                continue
            for name, candidates in stmt_writes.items():
                if name in writes or name in repeated_names:
                    writes.pop(name, None)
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
            if stmt.type_annotation is not None and not self._explicit_variant_union_annotation(stmt.type_annotation):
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
        return isinstance(self._explicit_variant_union_annotation_type(typ), (HirVariantType, HirUnionType))

    def _explicit_variant_union_annotation_type(self, typ: HirType, seen: set[str] | None = None) -> HirType:
        if isinstance(typ, HirUnresolvedType):
            alias_type = self._explicit_variant_union_alias_target(typ, seen or set())
            if alias_type is not None:
                return alias_type
        return typ

    def _explicit_variant_union_alias_target(self, typ: HirUnresolvedType, seen: set[str]) -> HirType | None:
        if typ.name in seen:
            return None
        seen.add(typ.name)
        scope = getattr(typ, "scope", None) or getattr(self, "_current_scope", None)
        target = scope.lookup(typ.name) if scope is not None else None
        if isinstance(target, HirTypeAlias):
            return self._explicit_variant_union_normalize_alias_target(target.target_type, seen)
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_type_alias", None)
            if isinstance(alias, HirTypeAlias):
                return self._explicit_variant_union_normalize_alias_target(alias.target_type, seen)
            alias_target = self._explicit_variant_union_alias_var_target(target)
            if alias_target is not None:
                return self._explicit_variant_union_normalize_alias_target(alias_target.target_type, seen)
        return None

    def _explicit_variant_union_normalize_alias_target(self, typ: HirType, seen: set[str]) -> HirType:
        typ = copy.deepcopy(typ)
        self._resolve_type_exprs(typ)
        typ = self._explicit_variant_union_annotation_type(typ, seen)
        if isinstance(typ, HirUnionType):
            return HirVariantType(members=typ.members)
        return typ

    def _explicit_variant_union_alias_var_target(self, decl: HirVarDecl) -> HirTypeAlias | None:
        initializer = getattr(decl, "initializer", None)
        if not isinstance(initializer, HirNameRef):
            return None
        target = getattr(initializer, "resolved_def", None)
        if isinstance(target, HirTypeAlias):
            return target
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_type_alias", None)
            if isinstance(alias, HirTypeAlias):
                return alias
            return self._explicit_variant_union_alias_var_target(target)
        return None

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
                return HirPrimitiveType(kind=PrimitiveKind.STR)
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
            if expr.op in ("+", "-", "~") and isinstance(operand_type, HirPrimitiveType) and operand_type.kind == PrimitiveKind.INT64:
                return operand_type
            if expr.op in ("+", "-") and isinstance(operand_type, HirPrimitiveType) and operand_type.kind == PrimitiveKind.FLOAT64:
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
                left_kind = left_type.kind if isinstance(left_type, HirPrimitiveType) else None
                right_kind = right_type.kind if isinstance(right_type, HirPrimitiveType) else None
                if left_kind == PrimitiveKind.FLOAT64 or right_kind == PrimitiveKind.FLOAT64:
                    if left_kind in (PrimitiveKind.INT64, PrimitiveKind.FLOAT64) and right_kind in (PrimitiveKind.INT64, PrimitiveKind.FLOAT64):
                        return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
                if left_kind == PrimitiveKind.INT64 and right_kind == PrimitiveKind.INT64:
                    return HirPrimitiveType(kind=PrimitiveKind.INT64)
                if expr.op == "+" and left_kind == PrimitiveKind.STR and right_kind == PrimitiveKind.STR:
                    return HirPrimitiveType(kind=PrimitiveKind.STR)
            return None
        if isinstance(expr, HirTernary):
            true_type = self._static_variant_union_member_type(expr.true_val)
            false_type = self._static_variant_union_member_type(expr.false_val)
            if true_type is not None and false_type is not None and repr(true_type) == repr(false_type):
                return true_type
            return None
        if isinstance(expr, HirCall):
            return self._static_call_return_variant_member_type(expr)
        if isinstance(expr, HirNameRef):
            return self._static_name_ref_variant_member_type(expr)
        return None

    def _static_tuple_literal_variant_member_type(self, expr: HirTupleLiteral) -> HirType | None:
        element_types = []
        for element in expr.elements:
            current = self._static_variant_union_member_type(element)
            if current is None or not self._static_trivial_variant_member_type(current):
                return None
            element_types.append(copy.deepcopy(current))
        return HirTupleType(elements=element_types)

    def _static_list_literal_variant_member_type(self, expr: HirListLiteral) -> HirType | None:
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
        return HirListType(inner=copy.deepcopy(elem_type))

    def _static_dict_literal_variant_member_type(self, expr: HirDictLiteral) -> HirType | None:
        if not expr.entries:
            return None
        key_type = None
        value_type = None
        for key, value in expr.entries:
            current_key = self._variant_union_member_type(key)
            current_value = self._variant_union_member_type(value)
            if current_key is None or current_value is None:
                return None
            if key_type is None:
                key_type = current_key
                if not self._static_hashable_variant_member_type(key_type):
                    return None
            else:
                if not self._static_variant_member_types_match(key_type, current_key):
                    return None
            if value_type is None:
                value_type = current_value
            else:
                if not self._static_variant_member_types_match(value_type, current_value):
                    return None
        return HirDictType(key=copy.deepcopy(key_type), value=copy.deepcopy(value_type))

    def _static_set_literal_variant_member_type(self, expr: HirSetLiteral) -> HirType | None:
        if not expr.elements:
            return None
        elem_type = None
        for element in expr.elements:
            current = self._variant_union_member_type(element)
            if current is None:
                return None
            if elem_type is None:
                elem_type = current
                if not self._static_hashable_variant_member_type(elem_type):
                    return None
                continue
            if not self._static_variant_member_types_match(elem_type, current):
                return None
        return HirSetType(inner=copy.deepcopy(elem_type))

    def _static_variant_member_types_match(self, left: HirType, right: HirType) -> bool:
        return repr(left) == repr(right)

    def _static_trivial_variant_member_type(self, typ: HirType) -> bool:
        if isinstance(typ, HirPrimitiveType):
            return True
        if isinstance(typ, HirTypeObjectType):
            return True
        if isinstance(typ, HirTupleType):
            return all(self._static_trivial_variant_member_type(element) for element in typ.elements)
        return False

    def _static_hashable_variant_member_type(self, typ: HirType) -> bool:
        if not isinstance(typ, HirPrimitiveType):
            return False
        return typ.kind in {
            PrimitiveKind.INT8,
            PrimitiveKind.INT16,
            PrimitiveKind.INT32,
            PrimitiveKind.INT64,
            PrimitiveKind.UINT8,
            PrimitiveKind.UINT16,
            PrimitiveKind.UINT32,
            PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32,
            PrimitiveKind.FLOAT64,
            PrimitiveKind.BOOL,
            PrimitiveKind.STR,
        }

    def _static_call_return_variant_member_type(self, expr: HirCall) -> HirType | None:
        if not isinstance(expr.callee, HirNameRef):
            return None
        target = expr.callee.resolved_def or self._current_scope.lookup(expr.callee.name)
        if isinstance(target, HirVarDecl) and isinstance(getattr(target, "_function_alias", None), HirFunction):
            target = target._function_alias
        if not isinstance(target, HirFunction) or target.return_type is None:
            return None
        return_type = copy.deepcopy(target.return_type)
        self._resolve_type_exprs(return_type)
        member_type = self._static_type_annotation_variant_member_type(return_type)
        if member_type is not None:
            return member_type
        return None

    def _static_name_ref_variant_member_type(self, expr: HirNameRef) -> HirType | None:
        target = expr.resolved_def or self._current_scope.lookup(expr.name)
        if not isinstance(target, HirVarDecl):
            return None
        annotation = target.resolved_type or target.type_annotation
        if annotation is None:
            return None
        annotation = copy.deepcopy(annotation)
        self._resolve_type_exprs(annotation)
        member_type = self._static_type_annotation_variant_member_type(annotation)
        if member_type is None or not self._static_trivial_variant_member_type(member_type):
            return None
        return member_type

    def _static_type_annotation_variant_member_type(self, typ: HirType) -> HirType | None:
        if isinstance(typ, HirUnresolvedType):
            primitive = self._primitive_variant_union_member_type(typ.name)
            if primitive is not None:
                return primitive
            type_scope = getattr(typ, "scope", None) or self._current_scope
            if isinstance(type_scope.lookup(typ.name) if type_scope is not None else None, HirClass):
                return typ
            return None
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return typ
        if isinstance(typ, HirTupleType) and self._static_trivial_variant_member_type(typ):
            return typ
        if self._is_trivial_variant_union_member_type(typ):
            return typ
        return None

    def _primitive_variant_union_member_type(self, name: str) -> HirPrimitiveType | None:
        if name == "NoneType":
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        primitive_kind = getattr(PrimitiveKind, name.upper(), None)
        if isinstance(primitive_kind, PrimitiveKind):
            return HirPrimitiveType(kind=primitive_kind)
        return None

    def _is_trivial_variant_union_member_type(self, typ: HirType) -> bool:
        if isinstance(typ, HirPrimitiveType):
            return True
        if isinstance(typ, HirTypeObjectType):
            return True
        return False

    def _constructor_class_for_name_ref_call(self, expr: HirExpression) -> HirClass | None:
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return None
        target = self._current_scope.lookup(expr.callee.name)
        if isinstance(target, HirClass):
            return target
        if isinstance(target, HirVarDecl) and isinstance(getattr(target, "_class_alias", None), HirClass):
            return target._class_alias
        return None

    def _class_target_name_ref(self, expr: HirExpression) -> HirClass | None:
        if not isinstance(expr, HirNameRef):
            return None
        target = self._current_scope.lookup(expr.name)
        return target if isinstance(target, HirClass) else None

    def _type_object_union_writes_in_branch(self, body: list[HirStatement]) -> dict[str, list[tuple[HirVarDecl, HirType]]]:
        writes: dict[str, list[tuple[HirVarDecl, HirType]]] = {}
        repeated_names: set[str] = set()
        for stmt in body:
            stmt_writes = self._type_object_union_writes_in_statement(stmt)
            if not stmt_writes:
                continue
            for name, candidates in stmt_writes.items():
                if name in writes or name in repeated_names:
                    writes.pop(name, None)
                    repeated_names.add(name)
                    continue
                writes[name] = candidates
        return writes

    def _type_object_union_writes_in_statement(
        self,
        stmt: HirStatement,
    ) -> dict[str, list[tuple[HirVarDecl, HirType]]] | None:
        if isinstance(stmt, HirVarDecl):
            if stmt.type_annotation is not None or stmt.initializer is None:
                return None
            target = self._class_target_name_ref(stmt.initializer)
            if target is None:
                return None
            member_type = HirTypeObjectType(inner=HirUnresolvedType(name=target.name))
            return {stmt.name: [(stmt, member_type)]}
        if isinstance(stmt, HirIf):
            return self._type_object_union_writes_from_nested_if(stmt)
        return None

    def _type_object_union_writes_from_nested_if(
        self,
        stmt: HirIf,
    ) -> dict[str, list[tuple[HirVarDecl, HirType]]] | None:
        branches = self._if_type_object_union_branches(stmt, require_distinct_classes=False)
        if not branches:
            return None
        name = next(iter(branches[0]))
        candidates: list[tuple[HirVarDecl, HirType]] = []
        for writes in branches:
            candidates.extend(writes[name])
        return {name: candidates}

    def _if_type_object_union_branches(
        self,
        stmt: HirIf,
        *,
        require_distinct_classes: bool = True,
    ) -> list[dict[str, list[tuple[HirVarDecl, HirType]]]] | None:
        if self._if_variant_union_has_implicit_fallthrough(stmt):
            return None
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        return self._type_object_union_branches_from_bodies(
            branch_bodies,
            require_distinct_classes=require_distinct_classes,
        )

    def _resolve_type_alias_stmt(self, stmt: HirTypeAlias) -> None:
        existing = self._current_scope.lookup_local(stmt.name)
        if existing is not None and existing is not stmt:
            raise self._name_error(f"Type alias {stmt.name} redefines an existing local symbol")
        self._current_scope.define(stmt.name, stmt)
        self._resolve_type_exprs(stmt.target_type)

    def _type_alias_stmt_subscript_fallback(self, stmt: HirTypeAlias) -> HirStatement:
        target = stmt.target_type
        if not isinstance(target, HirGenericClassType) or len(target.type_args) != 1:
            return stmt
        resolved = self._current_scope.lookup(target.name) if self._current_scope is not None else None
        if isinstance(resolved, (HirClass, HirTypeAlias)):
            return stmt
        if isinstance(resolved, HirVarDecl) and isinstance(getattr(resolved, "_type_alias", None), HirTypeAlias):
            return stmt
        index = self._subscript_fallback_index_from_type_arg(target.type_args[0])
        obj = HirNameRef(name=target.name, resolved_def=resolved)
        obj.scope = self._current_scope
        initializer = HirSubscript(obj=obj, index=index)
        initializer.scope = self._current_scope
        decl = HirVarDecl(name=stmt.name, initializer=initializer)
        decl.scope = getattr(stmt, "scope", None)
        return decl

    def _subscript_fallback_index_from_type_arg(self, type_arg: HirType) -> HirExpression:
        if isinstance(type_arg, HirUnresolvedType):
            resolved = None
            scope = getattr(type_arg, "scope", None) or self._current_scope
            if scope is not None:
                resolved = scope.lookup(type_arg.name)
            ref = HirNameRef(name=type_arg.name, resolved_def=resolved)
            ref.scope = scope
            return ref
        if isinstance(type_arg, HirLiteral):
            return type_arg
        raise self._name_error("Name[...] is not a type alias when Name resolves to a value")

    def _resolve_match_stmt(self, stmt: HirMatch) -> None:
        self._resolve_expr(stmt.subject)
        for case in stmt.cases:
            self._resolve_match_case_pattern(case)
            if case.guard is not None:
                self._resolve_expr(case.guard)
        self._prepare_match_variant_union_bindings(stmt)
        self._prepare_match_joined_local_bindings(stmt)
        for case in stmt.cases:
            prev = self._current_scope
            self._current_scope = HirScope(parent=prev)
            self._define_match_case_subject_narrowing(stmt, case)
            if case.bind_name:
                case.bind_decl = HirVarDecl(name=case.bind_name)
                self._current_scope.define(case.bind_name, case.bind_decl)
            self._define_match_pattern_bindings(case)
            for child in case.body:
                self._resolve_stmt(child)
            self._current_scope = prev

    def _prepare_match_variant_union_bindings(self, stmt: HirMatch) -> None:
        branches = self._match_explicit_variant_union_branches(stmt)
        if not branches:
            return
        self._prepare_explicit_variant_union_binding(stmt, branches)

    def _prepare_match_joined_local_bindings(self, stmt: HirMatch) -> None:
        if getattr(stmt, "_predeclare_explicit_variant_union_decls", None):
            return
        branches = self._match_joined_local_branches(stmt)
        if not branches:
            return
        self._prepare_unannotated_joined_local_binding(stmt, branches)

    def _prepare_unannotated_joined_local_binding(
        self,
        stmt: HirStatement,
        branches: list[dict[str, list[HirVarDecl]]],
    ) -> None:
        name = next(iter(branches[0]))
        if self._current_scope.lookup(name) is not None:
            return
        joined_decl = HirVarDecl(name=name)
        joined_decl._typeflow_joined_local_decl = True
        self._current_scope.define(name, joined_decl)
        stmt._predeclare_explicit_variant_union_decls = [joined_decl]
        for writes in branches:
            for decl in writes[name]:
                decl._is_redefinition = True
                decl._redefined_target = joined_decl
                decl._variant_union_initial_write = True

    def _match_explicit_variant_union_branches(self, stmt: HirMatch) -> list[dict[str, list[HirVarDecl]]] | None:
        branch_bodies = self._match_covered_branch_bodies(stmt)
        if branch_bodies is None:
            return None
        return self._explicit_variant_union_branches_from_bodies(branch_bodies)

    def _match_joined_local_branches(self, stmt: HirMatch) -> list[dict[str, list[HirVarDecl]]] | None:
        branch_bodies = self._match_covered_branch_bodies(stmt)
        if branch_bodies is None:
            return None
        return self._joined_local_branches_from_bodies(branch_bodies)

    def _joined_local_branches_from_bodies(
        self,
        branch_bodies: list[list[HirStatement]],
    ) -> list[dict[str, list[HirVarDecl]]] | None:
        if len(branch_bodies) < 2:
            return None
        per_branch = [self._joined_local_decls_in_branch(body) for body in branch_bodies]
        common_names = set(per_branch[0])
        for writes in per_branch[1:]:
            common_names &= set(writes)
        if len(common_names) != 1:
            return None
        name = next(iter(common_names))
        for writes in per_branch:
            if len(writes[name]) != 1:
                return None
        return [{name: writes[name]} for writes in per_branch]

    def _joined_local_decls_in_branch(self, body: list[HirStatement]) -> dict[str, list[HirVarDecl]]:
        writes: dict[str, list[HirVarDecl]] = {}
        repeated_names: set[str] = set()
        for stmt in body:
            stmt_writes = self._joined_local_decls_in_statement(stmt)
            if not stmt_writes:
                continue
            for name, candidates in stmt_writes.items():
                if name in writes or name in repeated_names:
                    writes.pop(name, None)
                    repeated_names.add(name)
                    continue
                writes[name] = candidates
        return writes

    def _joined_local_decls_in_statement(
        self,
        stmt: HirStatement,
    ) -> dict[str, list[HirVarDecl]] | None:
        if isinstance(stmt, HirVarDecl):
            if stmt.initializer is None:
                return None
            return {stmt.name: [stmt]}
        if isinstance(stmt, HirIf):
            return self._joined_local_decls_from_nested_if(stmt)
        return None

    def _joined_local_decls_from_nested_if(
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

    def _match_type_object_union_branches(self, stmt: HirMatch) -> list[dict[str, list[tuple[HirVarDecl, HirType]]]] | None:
        branch_bodies = self._match_covered_branch_bodies(stmt)
        if branch_bodies is None:
            return None
        return self._type_object_union_branches_from_bodies(branch_bodies)

    def _match_covered_branch_bodies(self, stmt: HirMatch) -> list[list[HirStatement]] | None:
        if not stmt.cases:
            return None
        branch_bodies = []
        has_wildcard = False
        for case in stmt.cases:
            branch_bodies.append(case.body)
            if case.kind == "wildcard":
                has_wildcard = True
                break
        if not has_wildcard:
            return None
        return branch_bodies

    def _type_object_union_branches_from_bodies(
        self,
        branch_bodies: list[list[HirStatement]],
        *,
        require_distinct_classes: bool = True,
    ) -> list[dict[str, list[tuple[HirVarDecl, HirType]]]] | None:
        if len(branch_bodies) < 2:
            return None
        per_branch = [self._type_object_union_writes_in_branch(body) for body in branch_bodies]
        common_names = set(per_branch[0])
        for writes in per_branch[1:]:
            common_names &= set(writes)
        if len(common_names) != 1:
            return None
        name = next(iter(common_names))
        seen_members = set()
        for writes in per_branch:
            for _decl, member_type in writes[name]:
                seen_members.add(repr(member_type))
        if require_distinct_classes and len(seen_members) < 2:
            return None
        return [{name: writes[name]} for writes in per_branch]

    def _resolve_match_case_pattern(self, case: HirMatchCase) -> None:
        if case.pattern_expr is not None:
            self._resolve_expr(case.pattern_expr)
        if case.pattern_type is not None:
            self._resolve_type_exprs(case.pattern_type)
        for element in getattr(case, "pattern_elements", []):
            self._resolve_match_case_pattern(element)
        for field in getattr(case, "pattern_fields", []):
            self._resolve_match_case_pattern(field)

    def _define_match_pattern_bindings(self, case: HirMatchCase) -> None:
        for element in getattr(case, "pattern_elements", []):
            if element.bind_name:
                element.bind_decl = HirVarDecl(name=element.bind_name)
                self._current_scope.define(element.bind_name, element.bind_decl)
            self._define_match_pattern_bindings(element)
        for field in getattr(case, "pattern_fields", []):
            if field.bind_name:
                field.bind_decl = HirVarDecl(name=field.bind_name)
                self._current_scope.define(field.bind_name, field.bind_decl)
            self._define_match_pattern_bindings(field)

    def _define_match_case_subject_narrowing(self, stmt: HirMatch, case) -> None:
        if case.kind != "type" or not isinstance(stmt.subject, HirNameRef):
            return
        if isinstance(case.pattern_type, HirUnionType):
            return
        original = stmt.subject.resolved_def
        if not isinstance(original, HirVarDecl):
            return
        narrowed = HirVarDecl(name=stmt.subject.name, type_annotation=case.pattern_type)
        narrowed._match_subject_decl = original
        narrowed._match_case = case
        case.narrowed_subject_decl = narrowed
        self._current_scope.define(stmt.subject.name, narrowed)

    def _resolve_for_stmt(self, stmt: HirFor) -> None:
        self._resolve_expr(stmt.iterable)
        prev = self._current_scope
        self._current_scope = HirScope(parent=prev)
        target_decls = []
        for target in stmt.targets:
            target_decl = HirVarDecl(name=target)
            target_decls.append(target_decl)
            self._current_scope.define(target, target_decl)
        stmt._target_decls = target_decls
        stmt._target_decl = target_decls[0] if target_decls else None
        for index, child in enumerate(stmt.body):
            stmt.body[index] = self._resolve_stmt(child)
        self._current_scope = prev

    def _resolve_try_stmt(self, stmt: HirTry) -> None:
        self._check_try_outer_read_local_write_ambiguity(stmt)
        self._prepare_try_joined_local_bindings(stmt)
        for index, child in enumerate(stmt.body):
            stmt.body[index] = self._resolve_stmt(child)
        except_decls = []
        for exc_type, as_name, body in stmt.except_clauses:
            prev = self._current_scope
            self._current_scope = HirScope(parent=prev)
            except_decl = None
            if as_name:
                except_decl = HirVarDecl(
                    name=as_name,
                    type_annotation=self._except_binding_type_annotation(exc_type),
                )
                except_decl._except_exception_binding = True
                except_decl._except_exception_type_name = exc_type
                self._current_scope.define(as_name, except_decl)
            except_decls.append(except_decl)
            for index, child in enumerate(body):
                body[index] = self._resolve_stmt(child)
            self._current_scope = prev
        for index, child in enumerate(stmt.finally_body):
            stmt.finally_body[index] = self._resolve_stmt(child)
        stmt._except_decls = except_decls

    def _prepare_try_joined_local_bindings(self, stmt: HirTry) -> None:
        if getattr(stmt, "_predeclare_explicit_variant_union_decls", None):
            return
        branch_bodies = [stmt.body]
        branch_bodies.extend(body for _exc_type, _as_name, body in stmt.except_clauses)
        branches = self._joined_local_branches_from_bodies(branch_bodies)
        if not branches:
            return
        name = next(iter(branches[0]))
        if not self._try_body_may_raise_before_joined_local(stmt.body, name):
            return
        self._prepare_unannotated_joined_local_binding(stmt, branches)

    def _try_body_may_raise_before_joined_local(self, body: list[HirStatement], name: str) -> bool:
        for stmt in body:
            if isinstance(stmt, HirVarDecl) and stmt.name == name:
                return False
            if self._statement_contains_visible_raise(stmt):
                return True
        return False

    def _statement_contains_visible_raise(self, stmt: HirStatement) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirIf):
            if any(self._statement_contains_visible_raise(child) for child in stmt.then_body):
                return True
            for _cond, body in stmt.elif_clauses:
                if any(self._statement_contains_visible_raise(child) for child in body):
                    return True
            return any(self._statement_contains_visible_raise(child) for child in stmt.else_body or [])
        if isinstance(stmt, HirMatch):
            return any(
                self._statement_contains_visible_raise(child)
                for case in stmt.cases
                for child in case.body
            )
        if isinstance(stmt, HirWhile):
            return any(self._statement_contains_visible_raise(child) for child in stmt.body)
        if isinstance(stmt, HirFor):
            return any(self._statement_contains_visible_raise(child) for child in stmt.body)
        if isinstance(stmt, HirTry):
            if any(self._statement_contains_visible_raise(child) for child in stmt.body):
                return True
            if any(
                self._statement_contains_visible_raise(child)
                for _exc_type, _as_name, body in stmt.except_clauses
                for child in body
            ):
                return True
            return any(self._statement_contains_visible_raise(child) for child in stmt.finally_body)
        return False

    def _except_binding_type_annotation(self, exc_type: str) -> HirType:
        target = self._current_scope.lookup(exc_type) if self._current_scope is not None else None
        if isinstance(target, HirClass):
            return HirRefType(inner=HirUnresolvedType(name=exc_type))
        return exception_record_value_type()

    def _resolve_nonlocal_stmt(self, stmt: HirNonlocal) -> None:
        for name in stmt.names:
            target = self._current_scope.parent.lookup(name) if self._current_scope.parent else None
            if target:
                is_current_function_local = (
                    isinstance(target, HirVarDecl)
                    and isinstance(self._current_function, HirFunction)
                    and self._current_function.scope is not None
                    and self._current_function.scope.lookup_local(target.name) is target
                )
                self._current_scope.define(name, target)
                if isinstance(target, HirVarDecl) and isinstance(self._current_function, HirFunction):
                    if is_current_function_local:
                        continue
                    if target not in self._current_function.captured_vars:
                        self._current_function.captured_vars.append(target)
                    if target not in self._current_function.captured_by_ref:
                        self._current_function.captured_by_ref.append(target)

    def _resolve_global_stmt(self, stmt: HirGlobal) -> None:
        for name in stmt.names:
            target = self._module_scope.lookup_local(name)
            if target is None:
                raise self._name_error(f"global variable {name} is not defined at module level")
            if not isinstance(target, HirVarDecl):
                raise self._name_error(f"global {name} does not name a module variable")
            self._current_scope.define(name, target)

    def _resolve_local_function_stmt(self, stmt: HirFunction) -> None:
        self._validate_non_module_function(stmt, context="local function")
        source_name = stmt.source_name or stmt.name
        stmt._local_function = True
        self._current_scope.define(source_name, stmt)
        self._resolve_function_body(stmt)
