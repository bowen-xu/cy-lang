"""Control-flow ambiguity checks for name resolution."""

from __future__ import annotations

from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAssociatedTypeDecl,
    HirAttr,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFunction,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirRaise,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirStatement,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirType,
    HirTypeExpr,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr


class FlowNameResolutionMixin:
    """Detect branch-local bindings that conflict with outer reads."""

    def _record_outer_read_before_local_write(self, name: str) -> None:
        if not self._is_outer_binding_name(name):
            return
        reads = getattr(self._current_scope, "_outer_reads_before_local_write", None)
        if reads is None:
            reads = set()
            self._current_scope._outer_reads_before_local_write = reads
        reads.add(name)

    def _check_implicit_local_write_after_outer_read(self, name: str) -> None:
        reads = getattr(self._current_scope, "_outer_reads_before_local_write", set())
        if name not in reads:
            return
        raise self._name_error(
            f"ambiguous name {name}: read from an outer binding before creating a local binding"
        )

    def _outer_read_marker(self) -> set[str]:
        return set(getattr(self._current_scope, "_outer_reads_before_local_write", set()))

    def _set_outer_read_marker(self, reads: set[str]) -> None:
        self._current_scope._outer_reads_before_local_write = set(reads)

    def _merge_outer_read_marker(self, reads: set[str]) -> None:
        merged = self._outer_read_marker()
        merged.update(reads)
        self._set_outer_read_marker(merged)

    def _check_if_outer_read_local_write_ambiguity(self, stmt: HirIf) -> None:
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        self._check_branch_outer_read_local_write_ambiguity(branch_bodies)

    def _reachable_if_branch_bodies(self, stmt: HirIf) -> list[list[HirStatement]]:
        branch_bodies: list[list[HirStatement]] = []
        fallthrough_possible = True

        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            branch_bodies.append(stmt.then_body)
        if cond_value is True:
            fallthrough_possible = False

        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                branch_bodies.append(body)
            if cond_value is True:
                fallthrough_possible = False

        if stmt.else_body and fallthrough_possible:
            branch_bodies.append(stmt.else_body)
        return branch_bodies

    def _block_has_break_to_current_loop(self, body: list[HirStatement]) -> bool:
        for child in body:
            if isinstance(child, HirBreak):
                return True
            if isinstance(child, (HirContinue, HirRaise, HirReturn)):
                return False
            if isinstance(child, HirIf):
                branch_bodies = self._reachable_if_branch_bodies(child)
                if any(self._block_has_break_to_current_loop(branch) for branch in branch_bodies):
                    return True
                if not self._if_variant_union_has_implicit_fallthrough(child):
                    return False
                continue
            if isinstance(child, HirMatch):
                has_wildcard = False
                for case in child.cases:
                    if self._block_has_break_to_current_loop(case.body):
                        return True
                    if case.kind == "wildcard":
                        has_wildcard = True
                        break
                if has_wildcard and not self._name_resolution_match_can_fallthrough(child):
                    return False
                continue
            if isinstance(child, HirTry):
                if child.finally_body and self._block_has_break_to_current_loop(child.finally_body):
                    return True
                if child.finally_body and not self._name_resolution_block_can_fallthrough(child.finally_body):
                    return False
                if self._block_has_break_to_current_loop(child.body):
                    return True
                if any(self._block_has_break_to_current_loop(body) for _exc_type, _as_name, body in child.except_clauses):
                    return True
                if not self._name_resolution_try_can_fallthrough(child):
                    return False
                continue
            if isinstance(child, HirWhile):
                if self._name_resolution_stmt_stops_current_flow(child):
                    return False
        return False

    def _const_bool(self, expr) -> bool | None:
        static_value = self._static_condition_bool(expr)
        if static_value is not None:
            return static_value
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

    def _static_condition_bool(self, expr) -> bool | None:
        isinstance_value = self._static_isinstance_bool(expr)
        if isinstance_value is not None:
            return isinstance_value
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            operand_value = self._static_condition_bool(expr.operand)
            if operand_value is not None:
                return not operand_value
            return None
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left = self._static_condition_bool(expr.left)
            if expr.op == "and":
                if left is False:
                    return False
                if left is True:
                    return self._static_condition_bool(expr.right)
                return None
            if left is True:
                return True
            if left is False:
                return self._static_condition_bool(expr.right)
            return None
        return None

    def _static_isinstance_bool(self, expr) -> bool | None:
        if not isinstance(expr, HirIsinstance):
            return None
        subject_type = self._static_expr_type(expr.expr)
        target_type = self._static_type_annotation(expr.type)
        if subject_type is None or target_type is None:
            return None
        return self._static_type_matches_isinstance(subject_type, target_type)

    def _static_type_matches_isinstance(self, subject_type, target_type) -> bool | None:
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            subject_type = subject_type.inner
        if isinstance(target_type, (HirUnionType, HirVariantType)):
            saw_static = False
            for member in target_type.members:
                result = self._static_type_matches_isinstance(subject_type, member)
                if result is True:
                    return True
                if result is not None:
                    saw_static = True
            return False if saw_static else None
        if isinstance(subject_type, HirPrimitiveType) and isinstance(target_type, HirPrimitiveType):
            return subject_type.kind == target_type.kind
        if isinstance(subject_type, HirUnresolvedType) and isinstance(target_type, HirUnresolvedType):
            if subject_type.name == target_type.name:
                return True
            if self._is_static_subclass(subject_type.name, target_type.name):
                return True
            protocol_result = self._static_class_satisfies_protocol(subject_type.name, target_type.name)
            if protocol_result is not None:
                return protocol_result
            classes = getattr(self, "_classes", {})
            if subject_type.name in classes and target_type.name in classes:
                interface_result = self._static_class_satisfies_class_interface(
                    subject_type.name,
                    target_type.name,
                )
                if interface_result is not None:
                    return interface_result
                if self._static_class_has_interface_surface(classes[target_type.name], seen=set()):
                    return None
                return False
        return None

    def _is_static_subclass(self, cls_name: str, base_name: str) -> bool:
        if cls_name == base_name:
            return True
        classes = getattr(self, "_classes", {})
        seen: set[str] = set()
        stack = [cls_name]
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            seen.add(current_name)
            current = classes.get(current_name)
            if current is None:
                continue
            for parent in direct_nominal_base_names(current):
                if parent == base_name:
                    return True
                stack.append(parent)
        return False

    def _static_class_satisfies_protocol(self, cls_name: str, protocol_name: str) -> bool | None:
        classes = getattr(self, "_classes", {})
        protocols = getattr(self, "_protocols", {})
        cls = classes.get(cls_name)
        protocol = protocols.get(protocol_name)
        if cls is None or protocol is None:
            return None
        if not self._is_static_protocol_simple(protocol, seen=set()):
            return None
        for method in self._static_protocol_methods(protocol, seen=set()):
            if getattr(method, "body", None):
                continue
            if not self._static_class_has_method(cls, method.name, seen=set()):
                return False
        return True

    def _static_class_has_method(self, cls: HirClass, method_name: str, seen: set[str]) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        for member in cls.members:
            if isinstance(member, HirFunction) and (member.source_name or member.name) == method_name:
                return True
        classes = getattr(self, "_classes", {})
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is not None and self._static_class_has_method(base, method_name, seen):
                return True
        return False

    def _static_class_satisfies_class_interface(self, cls_name: str, interface_name: str) -> bool | None:
        classes = getattr(self, "_classes", {})
        cls = classes.get(cls_name)
        interface = classes.get(interface_name)
        if cls is None or interface is None:
            return None
        if not self._is_static_class_interface_simple(interface, seen=set()):
            return None
        methods = self._static_class_interface_methods(interface, seen=set())
        if not methods:
            return None
        for method in methods:
            if not self._static_class_has_method(cls, method.source_name or method.name, seen=set()):
                return False
        return True

    def _static_class_has_interface_surface(self, cls: HirClass, seen: set[str]) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        for member in cls.members:
            if isinstance(member, HirFunction) and getattr(member, "is_interface_abi", False):
                return True
        classes = getattr(self, "_classes", {})
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is not None and self._static_class_has_interface_surface(base, seen):
                return True
        return False

    def _is_static_class_interface_simple(self, cls: HirClass, seen: set[str]) -> bool:
        if cls.name in seen:
            return False
        seen.add(cls.name)
        if getattr(cls, "generic_params", None):
            return False
        for member in getattr(cls, "members", []):
            if isinstance(member, HirAssociatedTypeDecl):
                return False
            if isinstance(member, HirFunction) and getattr(member, "is_interface_abi", False):
                if getattr(member, "generic_params", None):
                    return False
        classes = getattr(self, "_classes", {})
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is None:
                return False
            if not self._is_static_class_interface_simple(base, seen):
                return False
        return True

    def _static_class_interface_methods(self, cls: HirClass, seen: set[str]) -> list[HirFunction]:
        if cls.name in seen:
            return []
        seen.add(cls.name)
        classes = getattr(self, "_classes", {})
        methods: list[HirFunction] = []
        seen_methods: set[str] = set()
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is None:
                continue
            for method in self._static_class_interface_methods(base, seen):
                method_name = method.source_name or method.name
                if method_name not in seen_methods:
                    seen_methods.add(method_name)
                    methods.append(method)
        for member in getattr(cls, "members", []):
            if not isinstance(member, HirFunction):
                continue
            if not getattr(member, "is_interface_abi", False):
                continue
            if decorators_mark_staticmethod(getattr(member, "decorator_calls", [])):
                continue
            method_name = member.source_name or member.name
            if method_name in seen_methods:
                continue
            seen_methods.add(method_name)
            methods.append(member)
        return methods

    def _is_static_protocol_simple(self, protocol: HirProtocol, seen: set[str]) -> bool:
        if protocol.name in seen:
            return False
        seen.add(protocol.name)
        if protocol.generic_params or protocol.associated_types:
            return False
        protocols = getattr(self, "_protocols", {})
        for method in protocol.methods:
            if method.generic_params:
                return False
        for base_type in getattr(protocol, "base_types", []) or []:
            if not isinstance(base_type, HirUnresolvedType):
                return False
            base_protocol = protocols.get(base_type.name)
            if base_protocol is None or not self._is_static_protocol_simple(base_protocol, seen):
                return False
        return True

    def _static_protocol_methods(self, protocol: HirProtocol, seen: set[str]) -> list[HirProtocolMethod]:
        if protocol.name in seen:
            return []
        seen.add(protocol.name)
        protocols = getattr(self, "_protocols", {})
        methods: list[HirProtocolMethod] = []
        seen_methods: set[str] = set()
        for base_type in getattr(protocol, "base_types", []) or []:
            base_protocol = protocols.get(base_type.name) if isinstance(base_type, HirUnresolvedType) else None
            if base_protocol is None:
                continue
            for method in self._static_protocol_methods(base_protocol, seen):
                if method.name not in seen_methods:
                    seen_methods.add(method.name)
                    methods.append(method)
        for method in protocol.methods:
            if method.name not in seen_methods:
                seen_methods.add(method.name)
                methods.append(method)
        return methods

    def _static_expr_type(self, expr) -> HirType | None:
        if isinstance(expr, HirLiteral):
            return self._literal_type(expr)
        if isinstance(expr, HirNameRef):
            target = expr.resolved_def or self._current_scope.lookup(expr.name)
            if isinstance(target, HirVarDecl):
                annotation = (
                    getattr(target, "_static_name_resolution_type", None)
                    or target.resolved_type
                    or target.type_annotation
                )
                if annotation is not None:
                    return self._static_type_annotation(annotation)
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            target = expr.callee.resolved_def or self._current_scope.lookup(expr.callee.name)
            if isinstance(target, HirClass):
                return HirUnresolvedType(name=target.name)
            if isinstance(target, HirVarDecl) and isinstance(getattr(target, "_class_alias", None), HirClass):
                return HirUnresolvedType(name=target._class_alias.name)
        return None

    def _literal_type(self, expr: HirLiteral) -> HirPrimitiveType:
        if expr.kind == "int":
            return HirPrimitiveType(kind=PrimitiveKind.INT64)
        if expr.kind == "float":
            return HirPrimitiveType(kind=PrimitiveKind.FLOAT64)
        if expr.kind == "str":
            return HirPrimitiveType(kind=PrimitiveKind.STR)
        if expr.kind == "bool":
            return HirPrimitiveType(kind=PrimitiveKind.BOOL)
        return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _static_type_annotation(self, typ) -> HirType | None:
        if isinstance(typ, HirUnresolvedType):
            primitive = self._primitive_type_for_name(typ.name)
            if primitive is not None:
                return primitive
            return typ
        if isinstance(typ, (HirRefType, HirCrefType)):
            inner = self._static_type_annotation(typ.inner)
            if inner is None:
                return None
            return type(typ)(inner=inner)
        if isinstance(typ, HirVariantType):
            members = [self._static_type_annotation(member) for member in typ.members]
            if any(member is None for member in members):
                return None
            return HirVariantType(members=members)
        if isinstance(typ, HirUnionType):
            members = [self._static_type_annotation(member) for member in typ.members]
            if any(member is None for member in members):
                return None
            return HirUnionType(members=members)
        if isinstance(typ, HirPrimitiveType):
            return typ
        return None

    def _primitive_type_for_name(self, name: str) -> HirPrimitiveType | None:
        primitives = {
            "int8": PrimitiveKind.INT8,
            "int16": PrimitiveKind.INT16,
            "int32": PrimitiveKind.INT32,
            "int64": PrimitiveKind.INT64,
            "uint8": PrimitiveKind.UINT8,
            "uint16": PrimitiveKind.UINT16,
            "uint32": PrimitiveKind.UINT32,
            "uint64": PrimitiveKind.UINT64,
            "float32": PrimitiveKind.FLOAT32,
            "float64": PrimitiveKind.FLOAT64,
            "bool": PrimitiveKind.BOOL,
            "str": PrimitiveKind.STR,
            "None": PrimitiveKind.NONETYPE,
            "NoneType": PrimitiveKind.NONETYPE,
        }
        kind = primitives.get(name)
        if kind is None:
            return None
        return HirPrimitiveType(kind=kind)

    def _check_try_outer_read_local_write_ambiguity(self, stmt: HirTry) -> None:
        branch_bodies = [stmt.body]
        branch_bodies.extend(body for _exc_type, _as_name, body in stmt.except_clauses)
        self._check_branch_outer_read_local_write_ambiguity(branch_bodies)

    def _check_branch_outer_read_local_write_ambiguity(self, branch_bodies: list[list[HirStatement]]) -> None:
        branch_reads = [self._outer_reads_in_branch(body) for body in branch_bodies]
        branch_writes = [self._implicit_local_writes_in_branch(body) for body in branch_bodies]

        for write_index, writes in enumerate(branch_writes):
            if not writes:
                continue
            for read_index, reads in enumerate(branch_reads):
                if read_index == write_index:
                    continue
                conflict = writes & reads
                if conflict:
                    name = sorted(conflict)[0]
                    raise self._name_error(
                        f"ambiguous name {name}: one branch reads an outer binding while another branch creates a local binding"
                    )

    def _outer_reads_in_branch(self, body: list[HirStatement]) -> set[str]:
        reads: set[str] = set()
        for stmt in body:
            self._collect_outer_reads(stmt, reads)
        return reads

    def _implicit_local_writes_in_branch(self, body: list[HirStatement]) -> set[str]:
        writes: set[str] = set()
        for stmt in body:
            self._collect_implicit_local_writes(stmt, writes)
        return writes

    def _collect_outer_reads(self, node, reads: set[str]) -> None:
        if isinstance(node, HirNameRef):
            if self._is_outer_binding_name(node.name):
                reads.add(node.name)
            return
        if isinstance(node, HirAssign):
            self._collect_outer_reads(node.value, reads)
            self._collect_outer_reads_from_assignment_target(node.target, reads)
            return
        if isinstance(node, HirVarDecl):
            if node.initializer:
                self._collect_outer_reads(node.initializer, reads)
            return
        if isinstance(node, HirReturn):
            if node.value:
                self._collect_outer_reads(node.value, reads)
            return
        if isinstance(node, HirExprStmt):
            self._collect_outer_reads(node.expr, reads)
            return
        if isinstance(node, HirIf):
            self._collect_outer_reads(node.cond, reads)
            for stmt in node.then_body:
                self._collect_outer_reads(stmt, reads)
            for cond, body in node.elif_clauses:
                self._collect_outer_reads(cond, reads)
                for stmt in body:
                    self._collect_outer_reads(stmt, reads)
            for stmt in node.else_body or []:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirWhile):
            self._collect_outer_reads(node.cond, reads)
            for stmt in node.body:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirFor):
            self._collect_outer_reads(node.iterable, reads)
            for stmt in node.body:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirTry):
            for stmt in node.body:
                self._collect_outer_reads(stmt, reads)
            for _exc_type, _as_name, body in node.except_clauses:
                for stmt in body:
                    self._collect_outer_reads(stmt, reads)
            for stmt in node.finally_body:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirRaise):
            if node.expr:
                self._collect_outer_reads(node.expr, reads)
            return
        if isinstance(node, HirFunction):
            return
        if isinstance(node, HirBinOp):
            self._collect_outer_reads(node.left, reads)
            self._collect_outer_reads(node.right, reads)
        elif isinstance(node, HirUnaryOp):
            self._collect_outer_reads(node.operand, reads)
        elif isinstance(node, HirCall):
            self._collect_outer_reads(node.callee, reads)
            for arg in node.args:
                self._collect_outer_reads(arg, reads)
            for arg in node.kwargs.values():
                self._collect_outer_reads(arg, reads)
            for arg in node.kw_unpack_args:
                self._collect_outer_reads(arg, reads)
            for arg in node.kw_unpack_args:
                self._collect_outer_reads(arg, reads)
        elif isinstance(node, HirStarArg):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, HirKwStarArg):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
            for element in node.elements:
                self._collect_outer_reads(element, reads)
        elif isinstance(node, HirDictLiteral):
            for key, value in node.entries:
                self._collect_outer_reads(key, reads)
                self._collect_outer_reads(value, reads)
        elif isinstance(node, HirArrayConsExpr):
            for element in node.elements:
                self._collect_outer_reads(element, reads)
        elif isinstance(node, HirTernary):
            self._collect_outer_reads(node.cond, reads)
            self._collect_outer_reads(node.true_val, reads)
            self._collect_outer_reads(node.false_val, reads)
        elif isinstance(node, HirSubscript):
            self._collect_outer_reads(node.obj, reads)
            self._collect_outer_reads(node.index, reads)
        elif isinstance(node, HirSlice):
            if node.start:
                self._collect_outer_reads(node.start, reads)
            if node.stop:
                self._collect_outer_reads(node.stop, reads)
            if node.step:
                self._collect_outer_reads(node.step, reads)
        elif isinstance(node, HirAttr):
            self._collect_outer_reads(node.obj, reads)
        elif isinstance(node, (HirRefExpr, HirCrefExpr)):
            self._collect_outer_reads(node.target, reads)
        elif isinstance(node, HirCrefLoadExpr):
            self._collect_outer_reads(node.source, reads)
        elif isinstance(node, HirVrefExpr):
            self._collect_outer_reads(node.target, reads)
        elif isinstance(node, HirVariantConsExpr):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, HirUnsafeCastExpr):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, HirNewExpr):
            if node.placement is not None:
                self._collect_outer_reads(node.placement, reads)
            for arg in node.args:
                self._collect_outer_reads(arg, reads)
            for arg in node.kwargs.values():
                self._collect_outer_reads(arg, reads)
        elif isinstance(node, HirIsinstance):
            self._collect_outer_reads(node.expr, reads)
        elif isinstance(node, HirTypeExpr):
            self._collect_outer_reads(node.expr, reads)
        elif isinstance(node, HirHasattr):
            self._collect_outer_reads(node.obj, reads)

    def _collect_outer_reads_from_assignment_target(self, target: HirExpression, reads: set[str]) -> None:
        if isinstance(target, HirNameRef):
            return
        self._collect_outer_reads(target, reads)

    def _collect_implicit_local_writes(self, node, writes: set[str]) -> None:
        if isinstance(node, HirVarDecl):
            if self._is_outer_binding_name(node.name):
                writes.add(node.name)
            return
        if isinstance(node, HirAssign):
            self._collect_implicit_local_writes_from_target(node.target, writes)
            return
        if isinstance(node, HirIf):
            for stmt in node.then_body:
                self._collect_implicit_local_writes(stmt, writes)
            for _cond, body in node.elif_clauses:
                for stmt in body:
                    self._collect_implicit_local_writes(stmt, writes)
            for stmt in node.else_body or []:
                self._collect_implicit_local_writes(stmt, writes)
            return
        if isinstance(node, HirWhile):
            for stmt in node.body:
                self._collect_implicit_local_writes(stmt, writes)
            return
        if isinstance(node, HirTry):
            for stmt in node.body:
                self._collect_implicit_local_writes(stmt, writes)
            for _exc_type, _as_name, body in node.except_clauses:
                for stmt in body:
                    self._collect_implicit_local_writes(stmt, writes)
            for stmt in node.finally_body:
                self._collect_implicit_local_writes(stmt, writes)

    def _collect_implicit_local_writes_from_target(self, target: HirExpression, writes: set[str]) -> None:
        if isinstance(target, HirNameRef):
            if self._is_outer_binding_name(target.name):
                writes.add(target.name)
            return
        if isinstance(target, HirTupleLiteral):
            for element in target.elements:
                self._collect_implicit_local_writes_from_target(element, writes)

    def _is_outer_binding_name(self, name: str) -> bool:
        return self._current_scope.lookup_local(name) is None and self._current_scope.lookup(name) is not None
