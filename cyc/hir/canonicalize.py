"""HIR canonicalization passes for optimization-friendly source shapes."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirBinOp,
    HirClass,
    HirFor,
    HirFunction,
    HirIf,
    HirLiteral,
    HirMatch,
    HirModule,
    HirNameRef,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
    PrimitiveKind,
)


_SIGNED_INTEGER_KINDS = {
    PrimitiveKind.INT8,
    PrimitiveKind.INT16,
    PrimitiveKind.INT32,
    PrimitiveKind.INT64,
}


class HirCanonicalizer:
    """Rewrite small high-level patterns into optimizer-friendly HIR."""

    def __init__(self) -> None:
        self.changed = False

    def process(self, module: HirModule) -> HirModule:
        self.changed = False
        for decl in module.declarations:
            self._canonicalize_decl(decl)
        return module

    def _canonicalize_decl(self, node) -> None:
        if isinstance(node, HirFunction):
            node.body = self._canonicalize_statements(node.body, nonnegative_names=set())
            return
        if isinstance(node, HirClass):
            for member in node.members:
                self._canonicalize_decl(member)
            return
        if isinstance(node, HirProtocol):
            for method in node.methods:
                self._canonicalize_protocol_method(method)

    def _canonicalize_protocol_method(self, method: HirProtocolMethod) -> None:
        method.body = self._canonicalize_statements(method.body, nonnegative_names=set())

    def _canonicalize_statements(
        self,
        statements: list[HirStatement],
        *,
        nonnegative_names: set[str],
    ) -> list[HirStatement]:
        result: list[HirStatement] = []
        i = 0
        facts = set(nonnegative_names)
        while i < len(statements):
            stmt = statements[i]
            rewritten = self._try_rewrite_identity_base_cases(stmt, statements[i + 1 :], facts)
            if rewritten is not None:
                self.changed = True
                result.append(rewritten)
                i += 2
                continue
            stmt = self._canonicalize_statement(stmt, facts)
            result.append(stmt)
            self._update_linear_facts(stmt, facts)
            i += 1
        return result

    def _canonicalize_statement(self, stmt: HirStatement, nonnegative_names: set[str]) -> HirStatement:
        if isinstance(stmt, HirIf):
            then_facts = set(nonnegative_names)
            self._apply_then_branch_fact(stmt.cond, then_facts)
            stmt.then_body = self._canonicalize_statements(stmt.then_body, nonnegative_names=then_facts)
            stmt.elif_clauses = [
                (cond, self._canonicalize_statements(body, nonnegative_names=set(nonnegative_names)))
                for cond, body in stmt.elif_clauses
            ]
            stmt.else_body = (
                self._canonicalize_statements(stmt.else_body, nonnegative_names=set(nonnegative_names))
                if stmt.else_body is not None
                else None
            )
            return stmt
        if isinstance(stmt, HirWhile):
            stmt.body = self._canonicalize_statements(stmt.body, nonnegative_names=set(nonnegative_names))
            return stmt
        if isinstance(stmt, HirFor):
            stmt.body = self._canonicalize_statements(stmt.body, nonnegative_names=set(nonnegative_names))
            return stmt
        if isinstance(stmt, HirTry):
            stmt.body = self._canonicalize_statements(stmt.body, nonnegative_names=set(nonnegative_names))
            stmt.except_clauses = [
                (exc, name, self._canonicalize_statements(body, nonnegative_names=set(nonnegative_names)))
                for exc, name, body in stmt.except_clauses
            ]
            stmt.finally_body = self._canonicalize_statements(
                stmt.finally_body,
                nonnegative_names=set(nonnegative_names),
            )
            return stmt
        if isinstance(stmt, HirMatch):
            for case in stmt.cases:
                case.body = self._canonicalize_statements(case.body, nonnegative_names=set(nonnegative_names))
            return stmt
        return stmt

    def _try_rewrite_identity_base_cases(
        self,
        stmt: HirStatement,
        following: list[HirStatement],
        nonnegative_names: set[str],
    ) -> HirIf | None:
        if not following:
            return None
        first = self._identity_return_case(stmt)
        if first is None:
            return None
        name, name_type, first_value = first
        if name not in nonnegative_names:
            return None
        second = self._identity_return_case(following[0])
        if second is None or second[0] != name:
            return None
        if not self._same_type(name_type, second[1]):
            return None
        if {first_value, second[2]} != {0, 1}:
            return None
        condition = HirBinOp("<", HirNameRef(name), HirLiteral(2, "int"))
        return HirIf(condition, [HirReturn(HirNameRef(name))])

    def _identity_return_case(self, stmt: HirStatement) -> tuple[str, object, int] | None:
        if not isinstance(stmt, HirIf):
            return None
        if stmt.elif_clauses or stmt.else_body is not None:
            return None
        if len(stmt.then_body) != 1:
            return None
        returned = stmt.then_body[0]
        if not isinstance(returned, HirReturn):
            return None
        comparison = self._name_literal_comparison(stmt.cond)
        if comparison is None:
            return None
        op, name, name_type, literal_value, _name_on_left = comparison
        if op != "==" or literal_value not in {0, 1}:
            return None
        if not (
            self._is_literal_return(returned.value, literal_value)
            or self._is_same_name_return(returned.value, name)
        ):
            return None
        return name, name_type, literal_value

    def _is_literal_return(self, value, expected_value: int) -> bool:
        return (
            isinstance(value, HirLiteral)
            and value.kind == "int"
            and value.value == expected_value
        )

    def _is_same_name_return(self, value, name: str) -> bool:
        return isinstance(value, HirNameRef) and value.name == name

    def _update_linear_facts(self, stmt: HirStatement, nonnegative_names: set[str]) -> None:
        if isinstance(stmt, HirIf):
            self._apply_fallthrough_fact(stmt, nonnegative_names)
        elif isinstance(stmt, HirVarDecl):
            nonnegative_names.discard(stmt.name)

    def _apply_fallthrough_fact(self, stmt: HirIf, nonnegative_names: set[str]) -> None:
        name = self._negative_guard_name(stmt)
        if name is not None:
            nonnegative_names.add(name)

    def _apply_then_branch_fact(self, cond, nonnegative_names: set[str]) -> None:
        name = self._nonnegative_condition_name(cond)
        if name is not None:
            nonnegative_names.add(name)

    def _negative_guard_name(self, stmt: HirIf) -> str | None:
        if stmt.elif_clauses or stmt.else_body is not None:
            return None
        if not stmt.then_body or not all(isinstance(child, (HirRaise, HirReturn)) for child in stmt.then_body):
            return None
        return self._negative_condition_name(stmt.cond)

    def _negative_condition_name(self, cond) -> str | None:
        comparison = self._name_literal_comparison(cond)
        if comparison is None:
            return None
        op, name, _name_type, literal_value, name_on_left = comparison
        if name_on_left and op == "<" and literal_value == 0:
            return name
        if not name_on_left and op == ">" and literal_value == 0:
            return name
        if name_on_left and op == "<=" and literal_value == -1:
            return name
        if not name_on_left and op == ">=" and literal_value == -1:
            return name
        return None

    def _nonnegative_condition_name(self, cond) -> str | None:
        comparison = self._name_literal_comparison(cond)
        if comparison is None:
            return None
        op, name, _name_type, literal_value, name_on_left = comparison
        if name_on_left and op == ">=" and literal_value == 0:
            return name
        if not name_on_left and op == "<=" and literal_value == 0:
            return name
        if name_on_left and op == ">" and literal_value == -1:
            return name
        if not name_on_left and op == "<" and literal_value == -1:
            return name
        return None

    def _name_literal_comparison(self, cond) -> tuple[str, str, object, int, bool] | None:
        if not isinstance(cond, HirBinOp):
            return None
        if (
            isinstance(cond.left, HirNameRef)
            and isinstance(cond.right, HirLiteral)
            and cond.right.kind == "int"
        ):
            name_type = getattr(cond.left, "resolved_type", None)
            if not self._is_signed_integer_type(name_type):
                return None
            return cond.op, cond.left.name, name_type, cond.right.value, True
        if (
            isinstance(cond.left, HirLiteral)
            and cond.left.kind == "int"
            and isinstance(cond.right, HirNameRef)
        ):
            name_type = getattr(cond.right, "resolved_type", None)
            if not self._is_signed_integer_type(name_type):
                return None
            return cond.op, cond.right.name, name_type, cond.left.value, False
        return None

    def _is_signed_integer_type(self, typ) -> bool:
        return isinstance(typ, HirPrimitiveType) and typ.kind in _SIGNED_INTEGER_KINDS

    def _same_type(self, left, right) -> bool:
        return (
            isinstance(left, HirPrimitiveType)
            and isinstance(right, HirPrimitiveType)
            and left.kind == right.kind
        )
