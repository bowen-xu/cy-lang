"""Concrete adapter from Cy HIR nodes into the independent TypeFlow model."""

from __future__ import annotations

from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.functions import FunctionDef, FunctionParam, ModuleDef
from typeflow.model import (
    Assign,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Break,
    Call,
    Continue,
    ConditionalExpr,
    Del,
    DictLiteral,
    Deref,
    ExceptHandler,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    GlobalDecl,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    IsInstance,
    KwStarArg,
    Literal,
    ListLiteral,
    Match,
    MatchCase,
    MatchPattern,
    MethodCall,
    Name,
    NewObject,
    NonlocalDecl,
    Raise,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
    TupleAssign,
    Try,
    TupleLiteral,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
)

try:
    from cyc.hir import nodes as cy
except Exception as exc:  # pragma: no cover - exercised only outside Cy repo.
    cy = None
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None


class CyHIRAdapter:
    """Adapt the supported Cy HIR subset without coupling TypeFlow's core to Cy."""

    def __init__(self) -> None:
        if cy is None:
            raise RuntimeError("cyc.hir.nodes is not importable") from _IMPORT_ERROR

    def adapt_module_body(self, nodes: object) -> list[Stmt]:
        if isinstance(nodes, cy.HirModule):
            nodes = nodes.body or nodes.declarations
        if not isinstance(nodes, list):
            raise UnsupportedHIRNode(nodes)
        statements: list[Stmt] = []
        for node in nodes:
            if isinstance(node, (cy.HirImport, cy.HirFunction, cy.HirClass, cy.HirProtocol, cy.HirTypeAlias)):
                continue
            statements.append(self.adapt_stmt(node))
        return statements

    def adapt_module(self, node: object) -> ModuleDef:
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = node.body or node.declarations
        functions = tuple(self.adapt_function(item) for item in body if isinstance(item, cy.HirFunction))
        globals_ = tuple(self.adapt_stmt(item) for item in body if isinstance(item, cy.HirVarDecl))
        imports = tuple(item.module for item in body if isinstance(item, cy.HirImport))
        return ModuleDef(node.name, functions=functions, imports=imports, globals=globals_)

    def adapt_classes(self, node: object) -> tuple[ClassDef, ...]:
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = node.body or node.declarations
        return tuple(self.adapt_class(item) for item in body if isinstance(item, cy.HirClass))

    def adapt_protocols(self, node: object) -> tuple[InterfaceDef, ...]:
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = node.body or node.declarations
        return tuple(self.adapt_protocol(item) for item in body if isinstance(item, cy.HirProtocol))

    def adapt_function(self, node: object, *, module: str | None = None) -> FunctionDef:
        if not isinstance(node, cy.HirFunction):
            raise UnsupportedHIRNode(node)
        return FunctionDef(
            name=node.name,
            params=tuple(self.adapt_param(param) for param in node.params),
            body=tuple(self.adapt_stmt(stmt) for stmt in node.body),
            return_annotation=self.adapt_type(node.return_type),
            module=module,
            type_params=tuple(param.name for param in node.generic_params),
            type_param_bounds={
                param.name: self.adapt_type(param.constraint)
                for param in node.generic_params
                if param.constraint is not None
            },
        )

    def adapt_class(self, node: object, *, module: str | None = None) -> ClassDef:
        if not isinstance(node, cy.HirClass):
            raise UnsupportedHIRNode(node)
        fields = []
        methods = []
        associated_types: dict[str, str] = {}
        for member in node.members:
            if isinstance(member, cy.HirVarDecl):
                annotation = self.adapt_type(member.type_annotation)
                if annotation is None:
                    raise UnsupportedHIRNode(member)
                fields.append(FieldDef(member.name, annotation))
            elif isinstance(member, cy.HirFunction):
                methods.append(self.adapt_function(member, module=module))
            elif isinstance(member, cy.HirAssociatedTypeDecl):
                if member.type_annotation is not None:
                    associated_types[member.name] = self.adapt_type(member.type_annotation)
        bases = tuple(self.adapt_type(base) for base in (node.base_types or ([node.base_type] if node.base_type else [])))
        implements = tuple(self.adapt_type(base) for base in node.protocol_impls)
        return ClassDef(
            node.name,
            fields=tuple(fields),
            methods=tuple(methods),
            bases=bases,
            implements=implements,
            associated_types=associated_types,
            module=module,
        )

    def adapt_protocol(self, node: object, *, module: str | None = None) -> InterfaceDef:
        if not isinstance(node, cy.HirProtocol):
            raise UnsupportedHIRNode(node)
        methods = tuple(
            FunctionDef(
                name=method.name,
                params=tuple(self.adapt_param(param) for param in method.params),
                body=tuple(self.adapt_stmt(stmt) for stmt in method.body),
                return_annotation=self.adapt_type(method.return_type),
                module=module,
                type_params=tuple(param.name for param in method.generic_params),
                type_param_bounds={
                    param.name: self.adapt_type(param.constraint)
                    for param in method.generic_params
                    if param.constraint is not None
                },
            )
            for method in node.methods
        )
        associated_types = {
            associated.name: self.adapt_type(associated.type_annotation) if associated.type_annotation is not None else None
            for associated in node.associated_types
        }
        bases = tuple(self.adapt_type(base) for base in node.base_types)
        return InterfaceDef(node.name, methods=methods, associated_types=associated_types, bases=bases, module=module)

    def adapt_param(self, node: object) -> FunctionParam:
        if not isinstance(node, cy.HirParam):
            raise UnsupportedHIRNode(node)
        return FunctionParam(
            node.name,
            self.adapt_type(node.type_annotation),
            self.adapt_expr(node.default) if node.default is not None else None,
        )

    def adapt_stmt(self, node: object) -> Stmt:
        if isinstance(node, cy.HirVarDecl):
            return VarDecl(node.name, self.adapt_expr(node.initializer) if node.initializer is not None else None, self.adapt_type(node.type_annotation))
        if isinstance(node, cy.HirAssign):
            return self._adapt_assignment(node.target, node.value)
        if isinstance(node, cy.HirDel):
            return Del(self.adapt_expr(node.target))
        if isinstance(node, cy.HirGlobal):
            return GlobalDecl(tuple(node.names))
        if isinstance(node, cy.HirNonlocal):
            return NonlocalDecl(tuple(node.names))
        if isinstance(node, cy.HirReturn):
            return Return(self.adapt_expr(node.value) if node.value is not None else None)
        if isinstance(node, cy.HirExprStmt):
            return ExprStmt(self.adapt_expr(node.expr))
        if isinstance(node, cy.HirIf):
            return self._adapt_if(node)
        if isinstance(node, cy.HirWhile):
            return While(self.adapt_expr(node.cond), self.adapt_stmts(node.body))
        if isinstance(node, cy.HirFor):
            targets = tuple(node.targets)
            return For(targets[0] if len(targets) == 1 else targets, self.adapt_expr(node.iterable), self.adapt_stmts(node.body))
        if isinstance(node, cy.HirBreak):
            return Break()
        if isinstance(node, cy.HirContinue):
            return Continue()
        if isinstance(node, cy.HirRaise):
            return Raise(self.adapt_expr(node.expr) if node.expr is not None else None)
        if isinstance(node, cy.HirTry):
            return Try(
                try_body=self.adapt_stmts(node.body),
                handlers=[
                    ExceptHandler(self.adapt_stmts(body), exc_type, as_name)
                    for exc_type, as_name, body in node.except_clauses
                ],
                finally_body=self.adapt_stmts(node.finally_body),
            )
        if isinstance(node, cy.HirMatch):
            return Match(
                self.adapt_expr(node.subject),
                [self._adapt_match_case(case) for case in node.cases],
            )
        if isinstance(node, cy.HirPass):
            return ExprStmt(Literal(None))
        raise UnsupportedHIRNode(node)

    def _adapt_match_case(self, case: object) -> MatchCase:
        guard = self.adapt_expr(case.guard) if case.guard is not None else None
        if case.kind == "type":
            return MatchCase(
                self.adapt_stmts(case.body),
                type_name=self.adapt_type(case.pattern_type),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "literal":
            if case.pattern_expr is None:
                raise UnsupportedHIRNode(case)
            return MatchCase(
                self.adapt_stmts(case.body),
                literal=self.adapt_expr(case.pattern_expr),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "tuple":
            return MatchCase(
                self.adapt_stmts(case.body),
                tuple_pattern=tuple(self._adapt_match_pattern(element) for element in case.pattern_elements),
                guard=guard,
                bind_name=case.bind_name,
            )
        if case.kind == "class":
            return MatchCase(
                self.adapt_stmts(case.body),
                class_pattern=self._adapt_match_pattern(case),
                guard=guard,
            )
        if case.kind == "wildcard":
            return MatchCase(self.adapt_stmts(case.body), guard=guard, bind_name=case.bind_name)
        raise UnsupportedHIRNode(case)

    def _adapt_match_pattern(self, case: object) -> MatchPattern:
        if getattr(case, "guard", None) is not None:
            raise UnsupportedHIRNode(case)
        if getattr(case, "is_rest", False):
            return MatchPattern("rest", bind_name=case.bind_name)
        if case.kind == "wildcard":
            return MatchPattern("wildcard", bind_name=case.bind_name)
        if case.kind == "type":
            if case.pattern_type is None:
                raise UnsupportedHIRNode(case)
            return MatchPattern("type", type_name=self.adapt_type(case.pattern_type), bind_name=case.bind_name)
        if case.kind == "literal":
            if case.pattern_expr is None:
                raise UnsupportedHIRNode(case)
            return MatchPattern("literal", literal=self.adapt_expr(case.pattern_expr), bind_name=case.bind_name)
        if case.kind == "tuple":
            return MatchPattern(
                "tuple",
                elements=tuple(self._adapt_match_pattern(element) for element in case.pattern_elements),
                bind_name=case.bind_name,
            )
        if case.kind == "class":
            if case.pattern_type is None:
                raise UnsupportedHIRNode(case)
            if any(field.field_name is None for field in case.pattern_fields):
                raise UnsupportedHIRNode(case)
            return MatchPattern(
                "class",
                type_name=self.adapt_type(case.pattern_type),
                elements=tuple(self._adapt_match_pattern(element) for element in case.pattern_elements),
                fields=tuple(
                    (field.field_name, self._adapt_match_pattern(field))
                    for field in case.pattern_fields
                    if field.field_name is not None
                ),
                bind_name=case.bind_name,
            )
        raise UnsupportedHIRNode(case)

    def adapt_stmts(self, nodes: list[object]) -> list[Stmt]:
        return [self.adapt_stmt(node) for node in nodes]

    def adapt_expr(self, node: object) -> Expr:
        if isinstance(node, cy.HirLiteral):
            return BoolLiteral(node.value) if node.kind == "bool" else Literal(node.value)
        if isinstance(node, cy.HirNameRef):
            return Name(node.name)
        if isinstance(node, cy.HirBinOp):
            return BinOp(node.op, self.adapt_expr(node.left), self.adapt_expr(node.right))
        if isinstance(node, cy.HirUnaryOp):
            return UnaryOp(node.op, self.adapt_expr(node.operand))
        if isinstance(node, cy.HirTernary):
            return ConditionalExpr(
                self.adapt_expr(node.cond),
                self.adapt_expr(node.true_val),
                self.adapt_expr(node.false_val),
            )
        if isinstance(node, cy.HirListLiteral):
            return ListLiteral(tuple(self.adapt_expr(element) for element in node.elements))
        if isinstance(node, cy.HirSetLiteral):
            return SetLiteral(tuple(self.adapt_expr(element) for element in node.elements))
        if isinstance(node, cy.HirTupleLiteral):
            return TupleLiteral(tuple(self.adapt_expr(element) for element in node.elements))
        if isinstance(node, cy.HirDictLiteral):
            return DictLiteral(tuple((self.adapt_expr(key), self.adapt_expr(value)) for key, value in node.entries))
        if isinstance(node, cy.HirSubscript):
            return IndexAccess(self.adapt_expr(node.obj), self.adapt_expr(node.index))
        if isinstance(node, cy.HirSlice):
            return SliceExpr(
                self.adapt_expr(node.start) if node.start is not None else None,
                self.adapt_expr(node.stop) if node.stop is not None else None,
                self.adapt_expr(node.step) if node.step is not None else None,
            )
        if isinstance(node, cy.HirAttr):
            return FieldAccess(self.adapt_expr(node.obj), node.name)
        if isinstance(node, cy.HirCall):
            return self._adapt_call(node)
        if isinstance(node, cy.HirRefExpr):
            return RefOf(self.adapt_expr(node.target), "ref")
        if isinstance(node, cy.HirCrefExpr):
            return RefOf(self.adapt_expr(node.target), "cref")
        if isinstance(node, cy.HirCrefLoadExpr):
            return Deref(self.adapt_expr(node.source))
        if isinstance(node, cy.HirVrefExpr):
            return RefOf(self.adapt_expr(node.target), "vref")
        if isinstance(node, cy.HirUnsafeCastExpr):
            return UnsafeCast(self.adapt_type(node.target_type) or "unknown", self.adapt_expr(node.value))
        if isinstance(node, cy.HirArrayConsExpr):
            return ArrayLiteral(
                self.adapt_type(node.element_type) or "unknown",
                tuple(self.adapt_expr(element) for element in node.elements),
                self._array_size(node.size),
                node.default_initialized,
            )
        if isinstance(node, cy.HirVariantConsExpr):
            return VariantCons(
                self.adapt_type(node.variant_type) or "unknown",
                self.adapt_expr(node.value),
                node.selected_index,
            )
        if isinstance(node, cy.HirNewExpr):
            return NewObject(
                self.adapt_type(node.target_type),
                self._adapt_call_args(node.args),
                self._adapt_call_kwargs(node.kwargs),
                self._adapt_kwarg_unpacks(node.kw_unpack_args),
            )
        if isinstance(node, cy.HirGenericClassConsExpr):
            return NewObject(
                self._generic_class_name(node.class_name, node.type_args),
                self._adapt_call_args(node.args),
                self._adapt_call_kwargs(node.kwargs),
                self._adapt_kwarg_unpacks(node.kw_unpack_args),
            )
        if isinstance(node, cy.HirIsinstance):
            return IsInstance(self.adapt_expr(node.expr), self.adapt_type(node.type))
        if isinstance(node, cy.HirHasattr):
            return HasAttr(self.adapt_expr(node.obj), node.name)
        if isinstance(node, cy.HirTypeExpr):
            return TypeOf(self.adapt_expr(node.expr))
        if isinstance(node, cy.HirGenericClassTypeObjectExpr):
            return TypeLiteral(self._generic_class_name(node.class_name, node.type_args))
        if isinstance(node, cy.HirVarDecl):
            return Name(node.name)
        raise UnsupportedHIRNode(node)

    def adapt_type(self, node: object | None) -> str | None:
        if node is None:
            return None
        if isinstance(node, cy.HirPrimitiveType):
            return _primitive_name(node.kind)
        if isinstance(node, cy.HirUnresolvedType):
            return node.name
        if isinstance(node, cy.HirRefType):
            return f"ref[{self.adapt_type(node.inner)}]"
        if isinstance(node, cy.HirCrefType):
            return f"cref[{self.adapt_type(node.inner)}]"
        if isinstance(node, cy.HirUrefType):
            return "uref"
        if isinstance(node, cy.HirVrefType):
            return f"vref[{self.adapt_type(node.inner)}]"
        if isinstance(node, cy.HirConstType):
            return self.adapt_type(node.inner)
        if isinstance(node, cy.HirTypeObjectType):
            return f"type[{self.adapt_type(node.inner)}]"
        if isinstance(node, cy.HirFuncType):
            params = ", ".join(self.adapt_type(param) for param in node.params)
            ret = self.adapt_type(node.return_type) or "NoneType"
            return f"callable[[{params}], {ret}]"
        if isinstance(node, (cy.HirListType, cy.HirIListType)):
            return f"list[{self.adapt_type(node.inner)}]"
        if isinstance(node, cy.HirDictType):
            return f"dict[{self.adapt_type(node.key)}, {self.adapt_type(node.value)}]"
        if isinstance(node, cy.HirSetType):
            return f"set[{self.adapt_type(node.inner)}]"
        if isinstance(node, cy.HirArrayType):
            return f"array[{self.adapt_type(node.inner)}, {self._array_size(node.size)}]"
        if isinstance(node, cy.HirTupleType):
            return f"tuple[{', '.join(self.adapt_type(element) for element in node.elements)}]"
        if isinstance(node, cy.HirVariantType):
            return f"variant[{', '.join(self.adapt_type(member) for member in node.members)}]"
        if isinstance(node, cy.HirUnionType):
            return " | ".join(self.adapt_type(member) for member in node.members)
        if isinstance(node, cy.HirGenericClassType):
            return self._generic_class_name(node.name, node.type_args)
        if isinstance(node, cy.HirAssociatedTypeRef):
            return f"{node.protocol_name}.{node.name}"
        if isinstance(node, cy.HirConstrainedProtocolType):
            if not node.associated_types:
                return node.name
            bindings = ", ".join(
                f"{name}={self.adapt_type(typ)}"
                for name, typ in sorted(node.associated_types.items())
            )
            return f"{node.name}[{bindings}]"
        raise UnsupportedHIRNode(node)

    def _adapt_assignment(self, target: object, value: object) -> Stmt:
        if isinstance(target, cy.HirNameRef):
            return Assign(target.name, self.adapt_expr(value))
        if isinstance(target, cy.HirAttr):
            return FieldAssign(self.adapt_expr(target.obj), target.name, self.adapt_expr(value))
        if isinstance(target, cy.HirSubscript):
            return IndexAssign(self.adapt_expr(target.obj), self.adapt_expr(target.index), self.adapt_expr(value))
        if isinstance(target, cy.HirTupleLiteral):
            return TupleAssign(tuple(self.adapt_expr(element) for element in target.elements), self.adapt_expr(value))
        raise UnsupportedHIRNode(target)

    def _adapt_if(self, node: object) -> If:
        else_body = self.adapt_stmts(node.else_body or [])
        for cond, body in reversed(node.elif_clauses):
            else_body = [If(self.adapt_expr(cond), self.adapt_stmts(body), else_body)]
        return If(self.adapt_expr(node.cond), self.adapt_stmts(node.then_body), else_body)

    def _adapt_call(self, node: object) -> Expr:
        args = self._adapt_call_args(node.args)
        kwargs = self._adapt_call_kwargs(node.kwargs)
        kwarg_unpacks = self._adapt_kwarg_unpacks(node.kw_unpack_args)
        if isinstance(node.callee, cy.HirNameRef):
            if node.callee.name == "type" and len(args) == 1 and not kwargs and not kwarg_unpacks:
                return TypeOf(args[0])
            return Call(node.callee.name, args, kwargs, kwarg_unpacks)
        if isinstance(node.callee, cy.HirAttr):
            return MethodCall(self.adapt_expr(node.callee.obj), node.callee.name, args, kwargs, kwarg_unpacks)
        if not args and not kwargs and not kwarg_unpacks:
            return Deref(self.adapt_expr(node.callee))
        raise UnsupportedHIRNode(node)

    def _adapt_call_args(self, args: list[object]) -> tuple[Expr, ...]:
        adapted: list[Expr] = []
        for arg in args:
            if isinstance(arg, cy.HirStarArg):
                adapted.append(StarArg(self.adapt_expr(arg.value)))
            else:
                adapted.append(self.adapt_expr(arg))
        return tuple(adapted)

    def _adapt_call_kwargs(self, kwargs: dict[str, object]) -> tuple[tuple[str, Expr], ...]:
        adapted: list[tuple[str, Expr]] = []
        seen: set[str] = set()
        for name, value in kwargs.items():
            if name in seen:
                raise UnsupportedHIRNode(value)
            seen.add(name)
            adapted.append((name, self.adapt_expr(value)))
        return tuple(adapted)

    def _adapt_kwarg_unpacks(self, kw_unpack_args: list[object]) -> tuple[KwStarArg, ...]:
        adapted: list[KwStarArg] = []
        for kw_unpack in kw_unpack_args:
            value = kw_unpack.value if isinstance(kw_unpack, cy.HirKwStarArg) else kw_unpack
            adapted.append(KwStarArg(self.adapt_expr(value)))
        return tuple(adapted)

    def _generic_class_name(self, name: str, type_args: list[object]) -> str:
        if not type_args:
            return name
        return f"{name}[{', '.join(self.adapt_type(arg) for arg in type_args)}]"

    def _array_size(self, size: object) -> int | str | None:
        if size is None or size == "...":
            return size
        if isinstance(size, int):
            return size
        if isinstance(size, cy.HirLiteral) and isinstance(size.value, int):
            return int(size.value)
        raise UnsupportedHIRNode(size)


def _primitive_name(kind: object) -> str:
    if kind is cy.PrimitiveKind.NONETYPE or kind is cy.PrimitiveKind.VOID:
        return "NoneType"
    return kind.name.lower()
