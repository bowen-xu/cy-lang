"""const[T] compile-time evaluation pass.

Only ``const`` initializers must be compile-time evaluable. Ordinary global
variables are initialized after function/class signatures have been loaded, so
their initializers may contain runtime expressions such as function calls.
"""

from cyc.hir.nodes import *


class ConstEvalError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"const eval error: {msg}")


class ConstEvaluator:
    """Evaluates const[T] initializers at compile time."""
    
    def evaluate(self, module: HirModule):
        for decl in module.declarations:
            self._eval_decl(decl)
        return module
    
    def _eval_decl(self, node: HirNode):
        if isinstance(node, HirVarDecl):
            if node.is_const and node.initializer:
                value = self._eval_expr(node.initializer)
                node._const_value = value
        elif isinstance(node, HirFunction):
            for stmt in node.body:
                self._eval_stmt(stmt)
        elif isinstance(node, HirClass):
            for member in node.members:
                self._eval_decl(member)
    
    def _eval_stmt(self, stmt: HirStatement):
        if isinstance(stmt, HirVarDecl) and stmt.is_const:
            if stmt.initializer:
                stmt._const_value = self._eval_expr(stmt.initializer)
            return
        if isinstance(stmt, HirIf):
            for nested in stmt.then_body:
                self._eval_stmt(nested)
            for _, body in stmt.elif_clauses:
                for nested in body:
                    self._eval_stmt(nested)
            for nested in stmt.else_body or []:
                self._eval_stmt(nested)
            return
        if isinstance(stmt, HirWhile):
            for nested in stmt.body:
                self._eval_stmt(nested)
            return
        if isinstance(stmt, HirFor):
            for nested in stmt.body:
                self._eval_stmt(nested)
            return
        if isinstance(stmt, HirTry):
            for nested in stmt.body:
                self._eval_stmt(nested)
            for _, _, body in stmt.catch_clauses:
                for nested in body:
                    self._eval_stmt(nested)
    
    def _eval_expr(self, expr: HirExpression):
        if isinstance(expr, HirLiteral):
            return expr.value
        elif isinstance(expr, HirBinOp):
            l = self._eval_expr(expr.left)
            r = self._eval_expr(expr.right)
            if l is None or r is None:
                raise ConstEvalError(f"Cannot evaluate {expr}")
            ops = {
                '+': lambda a, b: a + b,
                '-': lambda a, b: a - b,
                '*': lambda a, b: a * b,
                '/': lambda a, b: a / b,
                '//': lambda a, b: a // b,
                '%': lambda a, b: a % b,
                '**': lambda a, b: a ** b,
                '==': lambda a, b: a == b,
                '!=': lambda a, b: a != b,
                '<': lambda a, b: a < b,
                '<=': lambda a, b: a <= b,
                '>': lambda a, b: a > b,
                '>=': lambda a, b: a >= b,
                'and': lambda a, b: bool(a) and bool(b),
                'or': lambda a, b: bool(a) or bool(b),
            }
            if expr.op in ops:
                return ops[expr.op](l, r)
            raise ConstEvalError(f"Unsupported const op: {expr.op}")
        elif isinstance(expr, HirUnaryOp):
            v = self._eval_expr(expr.operand)
            if v is None:
                raise ConstEvalError(f"Cannot evaluate {expr}")
            if expr.op == '-':
                return -v
            if expr.op == '+':
                return +v
            if expr.op == 'not':
                return not bool(v)
            if expr.op == '~':
                return ~v
            raise ConstEvalError(f"Unsupported const unary op: {expr.op}")
        elif isinstance(expr, HirNameRef):
            if expr.resolved_def and isinstance(expr.resolved_def, HirVarDecl):
                if getattr(expr.resolved_def, 'is_const', False):
                    val = getattr(expr.resolved_def, '_const_value', None)
                    if val is not None:
                        return val
            raise ConstEvalError(f"Cannot evaluate non-const reference: {expr.name}")
        raise ConstEvalError(f"Cannot evaluate expression: {type(expr).__name__}")
