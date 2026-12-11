"""On-demand monomorphization of template functions and static varargs."""

import copy
from collections.abc import Callable, Mapping
from typing import final, overload, override

from cyc.hir.class_assignment import clear_resolved_class_assignment
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.generic_binding import ResolvedGenericBindings, resolved_generic_bindings
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericClassType,
    HirGenericParam,
    HirIf,
    HirIListType,
    HirListType,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirParam,
    HirPrimitiveType,
    HirProtocol,
    HirRefType,
    HirReturn,
    HirSetType,
    HirStatement,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.generated_names import GeneratedNameAllocator
from cyc.hir.semantic_analysis.generic_substitution import GenericSubstitutionMixin
from cyc.hir.symbol_identity import FunctionCapability, FunctionInstanceKind
from cyc.hir.traversal import walk_hir
from cyc.hir.type_identity import semantic_type_spelling

from .monomorphize_scanning import MonomorphizationCallScanner

__all__: list[str] = ["Monomorphizer"]


def _named_declarations(module: HirModule) -> set[str]:
    """Return the set of top-level declarations with stable names in the module."""

    named_types = (
        HirClass,
        HirFunction,
        HirProtocol,
        HirTypeAlias,
        HirVarDecl,
    )
    return {
        declaration.name
        for declaration in module.declarations
        if isinstance(declaration, named_types)
    }


@final
class _PostInferenceTypeObjectSubstitution(GenericSubstitutionMixin):
    """Reuse syntactic substitution rules from the semantic phase without introducing a separate expression traversal."""

    def __init__(
        self, substitute_type: Callable[[HirType, Mapping[str, HirType]], HirType]
    ) -> None:
        self._substitute_type = substitute_type

    @override
    def _substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        return self._substitute_type(typ, type_args)

    def substitute[NodeT: (HirExpression, HirStatement)](
        self, node: NodeT, type_args: Mapping[str, HirType]
    ) -> NodeT:
        """Substitute syntactic expressions and their types in a post-monomorphization instance."""
        return self._substitute_type_object_exprs(node, type_args)


class Monomorphizer:
    """Scan static call sites and generate concrete functions for the actually used types."""

    def __init__(self) -> None:
        self._instances: dict[str, HirFunction] = {}

    def process(self, module: HirModule) -> HirModule:
        """Generate and append first-seen specializations within the module.

        Args:
            module: HIR module that has completed initial name resolution and type inference.

        Returns:
            The same module object with generated functions appended.
        """

        existing_names = _named_declarations(module)
        pending_names: set[str] = set()
        pending: list[HirFunction] = []
        for decl in module.declarations:
            if isinstance(decl, HirFunction):
                self._find_and_monomorphize(
                    decl,
                    pending,
                    existing_names,
                    pending_names,
                )

        module.declarations.extend(pending)
        return module

    def _find_and_monomorphize(
        self,
        func: HirFunction,
        pending: list[HirFunction],
        existing_names: set[str],
        pending_names: set[str],
    ) -> None:
        # Step 1: traversal owns only source-order discovery and pending queues.
        # Step 2: this object remains the sole owner of instance construction.
        scanner = MonomorphizationCallScanner(
            self._get_or_create_varargs_instance,
            self._infer_type_args,
            self._get_or_create_instance,
            pending,
            existing_names,
            pending_names,
        )
        scanner.scan_function(func)

    def _infer_type_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
    ) -> dict[str, HirType] | None:
        if not func.generic_params:
            return None
        type_args: dict[str, HirType] = {}
        for i, gp in enumerate(func.generic_params):
            if i < len(args):
                arg = args[i]
                if isinstance(arg, HirLiteral):
                    k = arg.kind
                    if k == "int":
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.INT64)
                    elif k == "float":
                        type_args[gp.name] = HirPrimitiveType(
                            kind=PrimitiveKind.FLOAT64
                        )
                    elif k == "bool":
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                    elif k == "str":
                        type_args[gp.name] = HirPrimitiveType(kind=PrimitiveKind.STR)
                elif isinstance(arg, HirNameRef) and arg.resolved_def:
                    if (
                        isinstance(arg.resolved_def, HirVarDecl)
                        and arg.resolved_def.resolved_type
                    ):
                        type_args[gp.name] = arg.resolved_def.resolved_type
        return type_args if len(type_args) == len(func.generic_params) else None

    def _get_or_create_instance(
        self,
        func: HirFunction,
        type_args: Mapping[str, HirType],
    ) -> HirFunction:
        type_key = "_".join(
            semantic_type_spelling(value).replace(" ", "")
            for value in type_args.values()
        )
        key = f"{func.name}_{type_key}"
        if key in self._instances:
            return self._instances[key]

        instance = copy.deepcopy(func)
        type_args = ResolvedGenericBindings(
            type_args, instance.generic_params
        ).new_session()
        instance.name = key
        instance.symbol_identity.instance_kind = FunctionInstanceKind.VARARGS
        if func.symbol_identity.source_name == "print":
            instance.symbol_identity.add(FunctionCapability.VARIADIC_PRINT)
            instance.symbol_identity.grounding_module = "print"
        instance.generic_params = []
        instance.is_template = False
        instance.return_type = (
            self._substitute_type_args(instance.return_type, type_args)
            if instance.return_type is not None
            else None
        )
        substituter = _PostInferenceTypeObjectSubstitution(self._substitute_type_args)
        for param in instance.params:
            if param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(
                    param.type_annotation, type_args
                )
            if param.default is not None:
                param.default = substituter.substitute(param.default, type_args)
        instance.body = [
            substituter.substitute(stmt, type_args) for stmt in instance.body
        ]
        self._clear_class_assignment_resolutions(instance)
        self._instances[key] = instance
        return instance

    def _substitute_type_args(
        self, typ: HirType, type_args: Mapping[str, HirType]
    ) -> HirType:
        scoped_bindings = resolved_generic_bindings(type_args)
        if (
            isinstance(typ, HirUnresolvedType)
            and scoped_bindings is not None
            and typ.scope is not None
        ):
            target = typ.scope.lookup(typ.name)
            if target is not None and (
                not isinstance(target, HirGenericParam)
                or not scoped_bindings.contains_parameter(target)
            ):
                return copy.deepcopy(typ, {id(typ.scope): typ.scope})
        memo = scoped_bindings.deepcopy_memo() if scoped_bindings is not None else {}
        if typ.scope is not None:
            memo[id(typ.scope)] = typ.scope
        typ = copy.deepcopy(typ, memo)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self._substitute_type_args(type_arg, type_args)
                for type_arg in typ.type_args
            ]
            return typ
        if isinstance(
            typ,
            (
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirConstType,
                HirTypeObjectType,
                HirListType,
                HirIListType,
                HirSetType,
            ),
        ):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._substitute_type_args(typ.key, type_args)
            typ.value = self._substitute_type_args(typ.value, type_args)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [
                self._substitute_type_args(element, type_args)
                for element in typ.elements
            ]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [
                self._substitute_type_args(member, type_args) for member in typ.members
            ]
            return typ
        return typ

    def _get_or_create_varargs_instance(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs or {}
        vararg_index = next((i for i, p in enumerate(func.params) if p.is_args), None)
        if vararg_index is None:
            return None
        fixed_prefix = func.params[:vararg_index]
        vararg_args = args[vararg_index:]
        type_key = (
            "_".join(self._type_key(arg.resolved_type) for arg in vararg_args)
            or "empty"
        )
        kw_key = "_".join(
            f"{name}_{self._expr_key(value)}" for name, value in sorted(kwargs.items())
        )
        key = (
            f"{func.name}__va_{len(vararg_args)}_{type_key}"
            f"{'__kw_' + kw_key if kw_key else ''}"
        )
        if key in self._instances:
            return self._instances[key]

        instance = copy.deepcopy(func)
        vararg_name = func.params[vararg_index].name
        allocator = GeneratedNameAllocator(func, kwargs)
        generated_params = [
            HirParam(
                name=allocator.allocate(f"_{vararg_name}_{i}"),
                type_annotation=arg.resolved_type,
            )
            for i, arg in enumerate(vararg_args)
        ]
        post_defaults = {
            param.name: copy.deepcopy(param.default)
            for param in func.params[vararg_index + 1 :]
            if param.default is not None
        }
        for name, value in kwargs.items():
            if name in post_defaults:
                post_defaults[name] = copy.deepcopy(value)
            elif not any(p.name == name for p in fixed_prefix):
                raise ValueError(f"Unknown keyword argument {name} for {func.name}")
        instance.name = key
        instance.params = copy.deepcopy(fixed_prefix) + generated_params
        instance.generic_params = []
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.VARARGS,
            template=func,
        )
        instance.body = self._rewrite_varargs_body(
            instance.body,
            vararg_name,
            generated_params,
            post_defaults,
            func.name,
        )
        for stmt in instance.body:
            self._clear_inferred(stmt)
        self._clear_class_assignment_resolutions(instance)
        self._instances[key] = instance
        return instance

    def _rewrite_varargs_body(
        self,
        body: list[HirStatement],
        vararg_name: str,
        generated_params: list[HirParam],
        defaults: dict[str, HirExpression],
        func_name: str,
    ) -> list[HirStatement]:
        """Unroll static varargs loops and substitute default arguments consumed at the call site."""

        rewritten: list[HirStatement] = []
        for stmt in body:
            if (
                isinstance(stmt, HirFor)
                and isinstance(stmt.iterable, HirNameRef)
                and stmt.iterable.name == vararg_name
            ):
                for i, param in enumerate(generated_params):
                    loop_body = copy.deepcopy(stmt.body)
                    if func_name == "print":
                        loop_body = self._without_print_sep(loop_body)
                        if i > 0 and "sep" in defaults:
                            rewritten.append(
                                HirExprStmt(
                                    expr=HirCall(
                                        callee=HirNameRef(name="_print"),
                                        args=[copy.deepcopy(defaults["sep"])],
                                    )
                                )
                            )
                    replacement = HirNameRef(name=param.name)
                    replacement.resolved_type = param.type_annotation
                    for inner in loop_body:
                        rewritten.append(
                            self._substitute_names(
                                inner,
                                {stmt.target: replacement, **defaults},
                            )
                        )
            else:
                rewritten.append(self._substitute_names(copy.deepcopy(stmt), defaults))
        return rewritten

    def _without_print_sep(self, body: list[HirStatement]) -> list[HirStatement]:
        result: list[HirStatement] = []
        for stmt in body:
            if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
                call = stmt.expr
                if (
                    isinstance(call.callee, HirNameRef)
                    and call.callee.name == "_print"
                    and len(call.args) == 1
                ):
                    arg = call.args[0]
                    if isinstance(arg, HirNameRef) and arg.name == "sep":
                        continue
            result.append(stmt)
        return result

    @overload
    def _substitute_names(
        self,
        node: HirExpression,
        replacements: dict[str, HirExpression],
    ) -> HirExpression: ...

    @overload
    def _substitute_names(
        self,
        node: HirStatement,
        replacements: dict[str, HirExpression],
    ) -> HirStatement: ...

    def _substitute_names(
        self,
        node: HirExpression | HirStatement,
        replacements: dict[str, HirExpression],
    ) -> HirExpression | HirStatement:
        if isinstance(node, HirNameRef) and node.name in replacements:
            return copy.deepcopy(replacements[node.name])
        if isinstance(node, HirVarDecl):
            if node.initializer:
                node.initializer = self._substitute_names(
                    node.initializer, replacements
                )
            return node
        if isinstance(node, HirAssign):
            node.target = self._substitute_names(node.target, replacements)
            node.value = self._substitute_names(node.value, replacements)
            return node
        if isinstance(node, HirReturn):
            if node.value:
                node.value = self._substitute_names(node.value, replacements)
            return node
        if isinstance(node, HirExprStmt):
            node.expr = self._substitute_names(node.expr, replacements)
            return node
        if isinstance(node, HirCall):
            node.callee = self._substitute_names(node.callee, replacements)
            node.args = [self._substitute_names(arg, replacements) for arg in node.args]
            node.kwargs = {
                name: self._substitute_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            return node
        if isinstance(node, HirNewExpr):
            if node.placement is not None:
                node.placement = self._substitute_names(node.placement, replacements)
            node.args = [self._substitute_names(arg, replacements) for arg in node.args]
            node.kwargs = {
                name: self._substitute_names(arg, replacements)
                for name, arg in node.kwargs.items()
            }
            return node
        if isinstance(node, HirAttr):
            node.obj = self._substitute_names(node.obj, replacements)
            return node
        if isinstance(node, HirBinOp):
            node.left = self._substitute_names(node.left, replacements)
            node.right = self._substitute_names(node.right, replacements)
            return node
        if isinstance(node, HirUnaryOp):
            node.operand = self._substitute_names(node.operand, replacements)
            return node
        if isinstance(node, HirIf):
            node.cond = self._substitute_names(node.cond, replacements)
            node.then_body = [
                self._substitute_names(s, replacements) for s in node.then_body
            ]
            node.elif_clauses = [
                (
                    self._substitute_names(condition, replacements),
                    [self._substitute_names(stmt, replacements) for stmt in body],
                )
                for condition, body in node.elif_clauses
            ]
            if node.else_body:
                node.else_body = [
                    self._substitute_names(stmt, replacements)
                    for stmt in node.else_body
                ]
            return node
        if isinstance(node, HirMatch):
            node.subject = self._substitute_names(node.subject, replacements)
            for case in node.cases:
                self._substitute_match_pattern_names(case, replacements)
                if case.guard is not None:
                    case.guard = self._substitute_names(case.guard, replacements)
                case.body = [
                    self._substitute_names(stmt, replacements) for stmt in case.body
                ]
            return node
        return node

    def _substitute_match_pattern_names(
        self,
        case: HirMatchCase,
        replacements: dict[str, HirExpression],
    ) -> None:
        if case.pattern_expr is not None:
            case.pattern_expr = self._substitute_names(case.pattern_expr, replacements)
        for element in case.pattern_elements:
            self._substitute_match_pattern_names(element, replacements)
        for pattern_field in case.pattern_fields:
            self._substitute_match_pattern_names(pattern_field, replacements)

    def _type_key(self, typ: HirType | None) -> str:
        if typ is None:
            return "unknown"
        return (
            semantic_type_spelling(typ)
            .replace(" ", "")
            .replace("[", "")
            .replace("]", "")
            .replace(",", "_")
        )

    def _expr_key(self, expr: HirExpression) -> str:
        if isinstance(expr, HirLiteral):
            return (
                f"{expr.kind}_{expr.value!r}".replace(" ", "")
                .replace("/", "_")
                .replace("\\", "bs")
            )
        return self._type_key(expr.resolved_type)

    def _clear_class_assignment_resolutions(self, func: HirFunction) -> None:
        # Re-inferred after post-monomorphization; instances must not inherit template copy hooks or arguments.
        for current in walk_hir([func]):
            if isinstance(current, HirFunction):
                for param in current.params:
                    clear_resolved_class_assignment(param)
            elif isinstance(current, (HirAssign, HirVarDecl)):
                clear_resolved_class_assignment(current)

    def _clear_inferred(self, node: HirNode) -> None:
        for current in walk_hir([node]):
            if isinstance(current, HirExpression):
                current.resolved_type = None
            if isinstance(current, HirCall):
                current.is_type_object_zero_call = False
            if isinstance(current, HirNameRef):
                current.resolved_def = None
