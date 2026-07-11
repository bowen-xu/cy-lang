"""const[T] compile-time evaluation pass.

Only ``const`` initializers must be compile-time evaluable. Ordinary global
variables are initialized after function/class signatures have been loaded, so
their initializers may contain runtime expressions such as function calls.
"""

from cyc.hir.nodes import (
    HirBinOp,
    HirClass,
    HirExpression,
    HirFor,
    HirFunction,
    HirIf,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirNode,
    HirStatement,
    HirTry,
    HirUnaryOp,
    HirVarDecl,
    HirWhile,
)


class ConstEvalError(Exception):
    def __init__(self, msg: str):
        super().__init__(f"const eval error: {msg}")


def eval_const_expr(expr: HirExpression):
    return _ConstExprEvaluator().eval(expr)


class _ConstExprEvaluator:
    def eval(self, expr: HirExpression):
        if isinstance(expr, HirLiteral):
            return expr.value
        if isinstance(expr, HirBinOp):
            left = self.eval(expr.left)
            right = self.eval(expr.right)
            if left is None or right is None:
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
                return ops[expr.op](left, right)
            raise ConstEvalError(f"Unsupported const op: {expr.op}")
        if isinstance(expr, HirUnaryOp):
            value = self.eval(expr.operand)
            if value is None:
                raise ConstEvalError(f"Cannot evaluate {expr}")
            if expr.op == '-':
                return -value
            if expr.op == '+':
                return +value
            if expr.op == 'not':
                return not bool(value)
            if expr.op == '~':
                return ~value
            raise ConstEvalError(f"Unsupported const unary op: {expr.op}")
        if isinstance(expr, HirNameRef):
            if expr.resolved_def and isinstance(expr.resolved_def, HirVarDecl):
                if getattr(expr.resolved_def, 'is_const', False):
                    if hasattr(expr.resolved_def, '_const_value'):
                        return expr.resolved_def._const_value
                    if expr.resolved_def.initializer is not None:
                        value = self.eval(expr.resolved_def.initializer)
                        expr.resolved_def._const_value = value
                        return value
            raise ConstEvalError(f"Cannot evaluate non-const reference: {expr.name}")
        raise ConstEvalError(f"Cannot evaluate expression: {type(expr).__name__}")


class ConstEvaluator:
    """Evaluates const[T] initializers at compile time."""
    
    def evaluate(self, module: HirModule):
        """
        类型推断之后，`ConstEvaluator().evaluate(hir_module)` 会计算编译期常量。
        当前 `load_semantic_hir` 在这里先做一次常量求值。后面的 `compile_file()` 里还有 `_run_post_inference_hir_passes()`，会在单态化等 pass 后再跑一轮相关语义处理。
        """
        for decl in module.declarations:
            self._eval_decl(decl)
        return module
    
    def _eval_decl(self, node: HirNode):
        if isinstance(node, HirVarDecl):
            if node.is_const and node.initializer:
                value = eval_const_expr(node.initializer)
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
                stmt._const_value = eval_const_expr(stmt.initializer)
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
            for _, _, body in stmt.except_clauses:
                for nested in body:
                    self._eval_stmt(nested)
            for nested in stmt.finally_body:
                self._eval_stmt(nested)
    
