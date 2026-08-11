"""提供 exception payload 别名传播所需的无互递归叶子查询。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirExprStmt,
    HirFunction,
    HirIListType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirParam,
    HirRefExpr,
    HirSetLiteral,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVarDecl,
)
from cyc.mir.exception_contract import RECORD_ONLY_BINDING_FIELDS
from cyc.mir.exception_payload_borrow_host import PayloadBorrowHost

__all__: list[str] = ["PayloadAliasQueries"]


@dataclass(slots=True)
class PayloadAliasQueries:
    """提供 payload 别名、存储与调用映射的叶子查询。"""

    host: PayloadBorrowHost

    @property
    def class_fields(self) -> dict[str, dict[str, int]]:
        """返回当前模块已解析的类字段布局。"""
        return self.host._class_fields

    def canonical_type(self, typ: HirType | None) -> HirType | None:
        """委托宿主规范化 HIR 类型。"""
        return self.host._canonical_type(typ)

    def call_target_functions(self, call: HirCall) -> list[HirFunction]:
        """返回调用表达式的全部静态候选。"""
        return self.host._call_target_functions(call)

    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]:
        """委托宿主补齐静态调用参数。"""
        return self.host._complete_call_args(func, args, kwargs, skip_self=skip_self)

    def expression_is_payload_ref_container_literal(
        self, expr: HirExpression | None, payload_ref_names: set[str]
    ) -> bool:
        """委托宿主识别直接承载 payload 引用的容器 literal。"""
        return self.host._expr_is_payload_ref_container_literal(expr, payload_ref_names)

    def expression_references_names(
        self, expr: HirExpression | None, names: set[str]
    ) -> bool:
        """查询表达式是否引用目标名称集合。"""
        return self.host._expr_references_names(expr, names)

    def statement_expressions(self, stmt: HirStatement) -> list[HirExpression]:
        """返回语句直接拥有的表达式。"""
        return self.host._stmt_expressions(stmt)

    def type_contains_ref_to_user_exception_class(
        self, typ: HirType | None, class_name: str, visiting: set[int] | None = None
    ) -> bool:
        """委托宿主检查类型是否递归承载异常对象引用。"""
        return self.host._type_contains_ref_to_user_exception_class(
            typ, class_name, visiting
        )

    def walk_expressions(self, expr: HirExpression) -> Iterator[HirExpression]:
        """遍历表达式树。"""
        return self.host._walk_expressions(expr)

    def walk_statements(self, body: list[HirStatement]) -> Iterator[HirStatement]:
        """遍历语句树。"""
        return self.host._walk_statements(body)

    def global_payload_ref_mutation_value(
        self, stmt: HirStatement, *, persistent_alias_names: set[str] | None = None
    ) -> HirExpression | None:
        """返回写入全局 payload 引用的赋值值。"""
        persistent_alias_names = persistent_alias_names or set()
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirSubscript)
            and self.expression_targets_persistent_storage(
                stmt.target.obj, persistent_alias_names
            )
        ):
            return stmt.value
        if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
            call = stmt.expr
            callee = call.callee
            if (
                isinstance(callee, HirAttr)
                and callee.name in {"append", "add"}
                and self.expression_targets_persistent_storage(
                    callee.obj, persistent_alias_names
                )
                and (len(call.args) == 1)
            ):
                return call.args[0]
        return None

    def persistent_storage_alias_names(
        self, body: list[HirStatement], *, until_stmt: HirStatement | None = None
    ) -> set[str]:
        """收集指向持久存储的局部 payload 别名。"""
        aliases: set[str] = set()
        for stmt in self.walk_statements(body):
            if until_stmt is not None and stmt is until_stmt:
                break
            target_name = None
            value = None
            if isinstance(stmt, HirVarDecl):
                target_name = stmt.name
                value = stmt.initializer
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
                target_name = stmt.target.name
                value = stmt.value
            if target_name is None:
                continue
            if self.expression_targets_persistent_storage(value, aliases):
                aliases.add(target_name)
            else:
                aliases.discard(target_name)
        return aliases

    def payload_ref_method_receiver(self, call: HirCall) -> HirExpression | None:
        """返回 payload 方法调用的接收者表达式。"""
        callee = call.callee
        if not isinstance(callee, HirAttr):
            return None
        receiver = call.runtime_dispatch.cref_method_receiver or callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            return receiver.source
        return receiver

    def payload_ref_call_arg_is_safe_builtin_container_len(
        self, call: HirCall, arg: HirExpression, caught_name: str
    ) -> bool:
        """判断调用参数是否仅用于安全的内建容器长度查询。"""
        if not isinstance(call.callee, HirNameRef) or call.callee.name != "len":
            return False
        if call.kwargs or call.kw_unpack_args:
            return False
        raw_args = call.args
        if len(raw_args) != 1 or raw_args[0] is not arg:
            return False
        typ = self.canonical_type(arg.resolved_type)
        if not isinstance(
            typ,
            (
                HirListType,
                HirIListType,
                HirDictType,
                HirTupleType,
                HirSetType,
                HirArrayType,
            ),
        ):
            return False
        return self.type_contains_ref_to_user_exception_class(typ, caught_name)

    def payload_ref_call_param_for_arg(
        self, call: HirCall, target: HirFunction, arg: HirExpression
    ) -> HirParam | None:
        """返回调用实参与静态目标对应的形参。"""
        raw_args = call.args
        kwargs = call.kwargs
        if call.kw_unpack_args:
            return None
        params = [
            param
            for param in target.params
            if not param.is_args and (not param.is_kwargs)
        ]
        skip_self = (
            bool(params)
            and params[0].name == "self"
            and (len(params) == len(raw_args) + 1)
        )
        completed_args = self._complete_call_args(
            target, raw_args, kwargs, skip_self=skip_self
        )
        if arg in raw_args:
            raw_index = raw_args.index(arg)
            param_index = raw_index + (1 if skip_self else 0)
            if param_index < len(params):
                return params[param_index]
        if arg in kwargs.values():
            for name, value in kwargs.items():
                if value is not arg:
                    continue
                return next((param for param in params if param.name == name), None)
        if arg in completed_args:
            index = completed_args.index(arg)
            if skip_self:
                index += 1
            if index < len(params):
                return params[index]
        return None

    def type_is_user_exception_payload_ref_container(
        self, typ: HirType | None, caught_name: str
    ) -> bool:
        """判断类型是否为用户异常 payload 引用容器。"""
        typ = self.canonical_type(typ)
        return isinstance(
            typ,
            (
                HirListType,
                HirIListType,
                HirDictType,
                HirTupleType,
                HirSetType,
                HirArrayType,
            ),
        ) and self.type_contains_ref_to_user_exception_class(typ, caught_name)

    def return_syntactically_escapes_user_exception_payload_ref(
        self,
        expr: HirExpression | None,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
    ) -> bool:
        """判断 return 表达式是否在语法上逃逸 payload 引用。"""
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            return expr.name in ref_alias_names or expr.name in container_alias_names
        if isinstance(expr, HirAttr):
            if self.expression_references_names(expr.obj, container_alias_names):
                return self.expression_yields_payload_ref_alias(
                    expr, ref_alias_names, container_alias_names, caught_name
                ) or self.expression_yields_payload_ref_container_alias(
                    expr, container_alias_names
                )
            return False
        if self.expression_yields_payload_ref_container_alias(
            expr, container_alias_names
        ):
            return True
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self.expression_references_names(
                expr.target, ref_alias_names | container_alias_names
            )
        if self.expression_yields_payload_ref_alias(
            expr, ref_alias_names, container_alias_names, caught_name
        ):
            return True
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(
                self.return_syntactically_escapes_user_exception_payload_ref(
                    element, ref_alias_names, container_alias_names, caught_name
                )
                for element in expr.elements
            )
        if isinstance(expr, HirArrayConsExpr):
            return any(
                self.return_syntactically_escapes_user_exception_payload_ref(
                    element, ref_alias_names, container_alias_names, caught_name
                )
                for element in expr.elements or []
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                (
                    self.return_syntactically_escapes_user_exception_payload_ref(
                        key, ref_alias_names, container_alias_names, caught_name
                    )
                    or self.return_syntactically_escapes_user_exception_payload_ref(
                        value, ref_alias_names, container_alias_names, caught_name
                    )
                    for key, value in expr.entries
                )
            )
        return False

    def assignment_targets_user_exception_record_field_shadow(
        self, target: HirExpression, ref_alias_names: set[str], caught_name: str | None
    ) -> bool:
        """判断赋值是否覆盖用户异常 record 字段影子。"""
        if caught_name is None or not isinstance(target, HirAttr):
            return False
        if target.name not in RECORD_ONLY_BINDING_FIELDS:
            return False
        if target.name not in self.class_fields.get(caught_name, {}):
            return False
        return self.expression_references_names(target.obj, ref_alias_names)

    def _expression_targets_global_storage(
        self,
        expr: HirExpression | None,
    ) -> bool:
        """判断表达式是否定位全局存储。"""
        if isinstance(expr, HirNameRef):
            declaration = expr.resolved_def
            return isinstance(declaration, HirVarDecl) and declaration.is_global
        if isinstance(expr, HirSubscript):
            return self._expression_targets_global_storage(expr.obj)
        if isinstance(expr, HirAttr):
            return self._expression_targets_global_storage(expr.obj)
        return False

    def expression_targets_persistent_storage(
        self, expr: HirExpression | None, aliases: set[str]
    ) -> bool:
        """判断表达式是否定位持久存储。"""
        if self._expression_targets_global_storage(expr):
            return True
        if isinstance(expr, HirNameRef):
            return expr.name in aliases
        if isinstance(expr, HirSubscript):
            return self.expression_targets_persistent_storage(expr.obj, aliases)
        if isinstance(expr, HirAttr):
            return self.expression_targets_persistent_storage(expr.obj, aliases)
        return False

    def payload_ref_mutated_container_name(
        self, expr: HirExpression | None
    ) -> str | None:
        """返回被修改的 payload 容器名称。"""
        if isinstance(expr, HirNameRef):
            return expr.name
        return None

    def payload_ref_container_mutation(
        self, expr: HirExpression | None
    ) -> tuple[str, HirExpression] | None:
        """返回 payload 容器修改调用的信息。"""
        if not isinstance(expr, HirCall):
            return None
        callee = expr.callee
        if (
            isinstance(callee, HirAttr)
            and callee.name in {"append", "add"}
            and (len(expr.args) == 1)
            and (not expr.kwargs)
            and (not expr.kw_unpack_args)
        ):
            target_name = self.payload_ref_mutated_container_name(callee.obj)
            if target_name is not None:
                return (target_name, expr.args[0])
        return None

    def expression_is_payload_ref_alias(
        self, expr: HirExpression | None, payload_ref_names: set[str]
    ) -> bool:
        """判断表达式是否为 payload 引用别名。"""
        return isinstance(expr, HirNameRef) and expr.name in payload_ref_names

    def expression_is_payload_ref_container_alias(
        self, expr: HirExpression | None, container_names: set[str]
    ) -> bool:
        """判断表达式是否为 payload 容器别名。"""
        return isinstance(expr, HirNameRef) and expr.name in container_names

    def expression_yields_payload_ref_container_alias(
        self, expr: HirExpression | None, container_names: set[str]
    ) -> bool:
        """判断表达式是否产生 payload 容器别名。"""
        if not isinstance(expr, HirExpression):
            return False
        if isinstance(expr, HirNameRef):
            return expr.name in container_names
        if isinstance(expr, HirAttr):
            return self.expression_references_names(expr.obj, container_names)
        if isinstance(expr, HirSubscript):
            return self.expression_references_names(expr.obj, container_names)
        return False

    def expression_yields_payload_ref_alias(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
        container_names: set[str],
        caught_name: str,
    ) -> bool:
        """判断表达式是否产生 payload 引用别名。"""
        if not isinstance(expr, HirExpression):
            return False
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self.expression_references_names(
                expr.target, payload_ref_names | container_names
            )
        if not self.expression_references_names(
            expr, payload_ref_names | container_names
        ):
            return False
        return self.type_contains_ref_to_user_exception_class(
            expr.resolved_type, caught_name
        )
