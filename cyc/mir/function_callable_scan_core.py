"""Core callable storage scanning for functions.

A collection scans an expression under the type it is expected to have. The rules for
calls, constructors, and containers hand an expected type to their children. The
descendants that no rule reaches are covered by a walk that scans them with no expected
type and goes on below each of them, so an expression that a walk reaches does not walk
again. Each (expression, expected type, allow clean callable ABI) combination is scanned
once per collection, and a walk does not enter a subtree that an earlier walk reached.
"""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableScanCoreMixin"]

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAssign,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListLiteral,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirProtocol,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirStatement,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVarDecl,
    HirVariantConsExpr,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.function_contract import (
    LegacyCallableScanContext as _LegacyCallableScanContext,
)
from cyc.mir.function_contract import LegacyCallableStorageTargetCollection
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableScanCoreMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _collect_legacy_callable_storage_target_names(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> set[str]:
        """Collect runtime callable targets that still require legacy storage ABI."""
        collection = LegacyCallableStorageTargetCollection()
        functions = self._all_runtime_callable_scan_functions(hir_module)
        for func in functions:
            runtime_callable_names = self._runtime_callable_local_names(func)
            for stmt in self._walk_statements(func.body):
                self._collect_legacy_callable_storage_target_names_from_stmt(
                    stmt,
                    collection,
                    current_func=func,
                    runtime_callable_names=runtime_callable_names,
                )
        for decl in hir_module.declarations:
            if isinstance(decl, HirVarDecl):
                self._collect_legacy_callable_storage_target_names_from_var_decl(
                    decl, collection
                )
        return collection.names

    def _all_runtime_callable_scan_functions(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> list[HirFunction]:
        functions: list[HirFunction] = []
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                functions.append(decl)
                continue
            if isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        functions.append(member)
                continue
            if isinstance(decl, HirProtocol):
                functions.extend(
                    default
                    for method in decl.all_methods or decl.methods
                    for default in [protocol_default_function(decl, method)]
                    if default is not None
                )
        return functions

    def _runtime_callable_local_names(
        self: FunctionLoweringHost, func: HirFunction
    ) -> set[str]:
        names = {
            param.name
            for param in (func).params
            if isinstance(
                self._canonical_type(param.type_annotation or (param).resolved_type),
                HirFuncType,
            )
        }
        for stmt in self._walk_statements(func.body):
            if (
                isinstance(stmt, HirVarDecl)
                and isinstance(
                    self._canonical_type(stmt.type_annotation or (stmt).resolved_type),
                    HirFuncType,
                )
                and (
                    stmt.type_annotation is not None
                    or stmt.function_alias_target is None
                )
            ):
                names.add(stmt.name)
        return names

    def _collect_legacy_callable_storage_target_names_from_stmt(
        self: FunctionLoweringHost,
        stmt: HirStatement,
        collection: LegacyCallableStorageTargetCollection,
        *,
        current_func: HirFunction | None = None,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if isinstance(stmt, HirVarDecl):
            self._collect_legacy_callable_storage_target_names_from_var_decl(
                stmt,
                collection,
                runtime_callable_names=runtime_callable_names,
            )
        elif isinstance(stmt, HirAssign):
            self._collect_legacy_callable_storage_target_names_from_expr(
                stmt.target, collection
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                stmt.value,
                collection,
                expected_type=self._runtime_callable_assignment_target_type(
                    stmt.target, current_func
                ),
            )
        elif isinstance(stmt, HirReturn) and stmt.value is not None:
            self._collect_legacy_callable_storage_target_names_from_expr(
                stmt.value,
                collection,
                expected_type=(
                    current_func.return_type if current_func is not None else None
                ),
            )
        else:
            for expr in self._stmt_expressions(stmt):
                self._collect_legacy_callable_storage_target_names_from_expr(
                    expr, collection
                )

    def _collect_legacy_callable_storage_target_names_from_var_decl(
        self: FunctionLoweringHost,
        decl: HirVarDecl,
        collection: LegacyCallableStorageTargetCollection,
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if decl.initializer is None:
            return
        if (
            decl.function_alias_target is not None
            and not self._function_alias_decl_is_runtime_value(
                decl,
                runtime_callable_names=runtime_callable_names,
            )
        ):
            return
        target_type = self._canonical_type(decl.type_annotation or (decl).resolved_type)
        self._collect_legacy_callable_storage_target_names_from_expr(
            decl.initializer,
            collection,
            expected_type=target_type,
        )

    def _runtime_callable_assignment_target_type(
        self: FunctionLoweringHost,
        target: HirExpression,
        current_func: HirFunction | None,
    ) -> HirType | None:
        target_type = (target).resolved_type
        if target_type is not None:
            return target_type
        if isinstance(target, HirNameRef) and isinstance(
            target.resolved_def, HirVarDecl
        ):
            return (
                target.resolved_def.type_annotation
                or (target.resolved_def).resolved_type
            )
        if isinstance(target, HirNameRef) and current_func is not None:
            for stmt in self._walk_statements(current_func.body):
                if isinstance(stmt, HirVarDecl) and stmt.name == target.name:
                    return stmt.type_annotation or (stmt).resolved_type
        return None

    def _function_alias_decl_is_runtime_value(
        self: FunctionLoweringHost,
        decl: HirVarDecl,
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> bool:
        target = decl.function_alias_target
        if not isinstance(target, HirFunction):
            return False
        if runtime_callable_names is not None and decl.name in runtime_callable_names:
            return True
        if (target).captured_vars:
            return True
        if decl.type_annotation is None and self._function_alias_has_duck_params(
            target
        ):
            return False
        return decl.type_annotation is not None and isinstance(
            self._canonical_type(decl.type_annotation), HirFuncType
        )

    def _function_alias_has_duck_params(
        self: FunctionLoweringHost, target: HirFunction
    ) -> bool:
        return any(
            param.type_annotation is None
            for param in target.params
            if not param.is_args and not param.is_kwargs
        )

    def _collect_legacy_callable_storage_target_names_from_expr(
        self: FunctionLoweringHost,
        expr: HirExpression,
        collection: LegacyCallableStorageTargetCollection,
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ) -> None:
        """Scan an expression for runtime callable targets that still require legacy storage.

        The rule of the expression hands an expected type to its arguments and elements.
        The other descendants are reached by a walk at the end, which scans them with no
        expected type.

        Args:
            expr: Expression to scan.
            collection: Receives the targets that are found and remembers which
                combinations were scanned and which subtrees were walked.
            expected_type: Type the expression is stored or passed as; a callable type
                makes the expression a callable boundary.
            allow_clean_callable: Whether the storage at this position may use the clean
                callable ABI.
        """

        if not collection.start_scan(
            expr, expected_type, allow_clean_callable=allow_clean_callable
        ):
            return
        context = self._legacy_callable_scan_context(
            expr,
            expected_type,
            allow_clean_callable=allow_clean_callable,
        )

        # Step 1: Record static function targets at callable boundaries that cannot use clean ABI.
        if context.is_callable_boundary:
            self._collect_legacy_callable_boundary_target(expr, collection.names)

        # Step 2: Recurse on storage construction via child rules under their expected types.
        if isinstance(expr, HirListLiteral):
            list_args = std_container_type_args(
                context.expected_type, self._classes, "list"
            )
            element_expected = (
                list_args[0] if list_args is not None and len(list_args) == 1 else None
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                collection,
                element_expected=element_expected,
                allow_clean_callable=context.field_pointer_allows_clean_callable(
                    "__data"
                ),
            )
            return
        if isinstance(expr, HirTupleLiteral):
            self._collect_legacy_callable_storage_target_names_from_tuple(
                expr, collection, context
            )
            return
        if isinstance(expr, HirSetLiteral):
            set_args = std_container_type_args(
                context.expected_type, self._classes, "set"
            )
            element_expected = (
                set_args[0] if set_args is not None and len(set_args) == 1 else None
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                collection,
                element_expected=element_expected,
                allow_clean_callable=context.field_pointer_allows_clean_callable(
                    "__elems"
                ),
            )
            return
        if isinstance(expr, HirArrayConsExpr):
            element_expected = (
                context.expected_type.inner
                if isinstance(context.expected_type, HirArrayType)
                else expr.element_type
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                collection,
                element_expected=element_expected,
                allow_clean_callable=context.child_allows_clean_callable("array", 0),
            )
            return
        if isinstance(expr, HirDictLiteral):
            self._collect_legacy_callable_storage_target_names_from_dict(
                expr, collection, context
            )
            return
        if isinstance(expr, HirVariantConsExpr):
            self._collect_legacy_callable_storage_target_names_from_variant(
                expr, collection, context
            )
            return
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            self._collect_legacy_callable_storage_target_names_from_reference(
                expr, collection, context
            )
            return
        if isinstance(expr, HirCrefLoadExpr):
            self._collect_legacy_callable_storage_target_names_from_cref_load(
                expr, collection, context
            )
            return

        # Step 3: call/new consumes resolved metadata.
        if isinstance(expr, HirCall):
            self._collect_legacy_callable_storage_target_names_from_call(
                expr, collection
            )
        if isinstance(expr, HirNewExpr):
            self._collect_legacy_callable_storage_target_names_from_new(
                expr, collection
            )
        if context.is_callable_boundary or id(expr) in collection.walked_subtrees:
            return

        # Step 4: Reach the descendants that no child rule hands an expected type to.
        # Each is scanned with no expected type at most once per collection. The walk goes
        # on below every expression it reaches, so that expression does not walk again, and
        # it stays out of a subtree that an earlier walk reached. Walking the whole subtree
        # on every nesting level instead scanned a node once per ancestor and the argument
        # chain of every call it reached.
        for node in self._walk_expressions(
            expr, skipped_subtrees=collection.walked_subtrees
        ):
            # The walk starts at ``expr``, which this scan already covers.
            if node is expr:
                continue
            collection.cover_descendants(node)
            self._collect_legacy_callable_storage_target_names_from_expr(
                node, collection
            )
        collection.cover_descendants(expr)

    def _legacy_callable_scan_context(
        self: FunctionLoweringHost,
        expr: HirExpression,
        expected_type: HirType | None,
        *,
        allow_clean_callable: bool,
    ) -> _LegacyCallableScanContext:
        """Normalize the expected type of the current expression and establish recursive storage scanning constraints."""

        normalized_expected = self._canonical_type(expected_type)
        is_callable_boundary = isinstance(normalized_expected, HirFuncType)
        if normalized_expected is None:
            normalized_expected = self._canonical_type((expr).resolved_type)
        storage_abi = (
            self._callable_storage_abi_for_clean_signature(normalized_expected)
            if allow_clean_callable
            else None
        )
        return _LegacyCallableScanContext(
            expected_type=normalized_expected,
            storage_abi=storage_abi,
            is_callable_boundary=is_callable_boundary,
        )

    def _collect_legacy_callable_boundary_target(
        self: FunctionLoweringHost,
        expr: HirExpression,
        names: set[str],
    ) -> None:
        """Record static function targets that must retain legacy storage at the current callable boundary."""

        target = expr.function_value_target
        if not isinstance(target, HirFunction) and isinstance(expr, HirNameRef):
            if isinstance(expr.resolved_def, HirFunction):
                target = expr.resolved_def
            elif isinstance(expr.resolved_def, HirVarDecl):
                target = expr.resolved_def.function_alias_target
        if isinstance(
            target, HirFunction
        ) and not self._callable_target_can_use_clean_abi(target):
            names.add(self._lowered_function_name(target))

    def _collect_legacy_callable_storage_target_names_from_tuple(
        self: FunctionLoweringHost,
        expr: HirTupleLiteral,
        collection: LegacyCallableStorageTargetCollection,
        context: _LegacyCallableScanContext,
    ) -> None:
        """Propagate the expected type and corresponding child ABI by tuple index."""

        expected_elements = (
            context.expected_type.elements
            if isinstance(context.expected_type, HirTupleType)
            else []
        )
        for index, element in enumerate(expr.elements):
            self._collect_legacy_callable_storage_target_names_from_expr(
                element,
                collection,
                expected_type=(
                    expected_elements[index] if index < len(expected_elements) else None
                ),
                allow_clean_callable=context.child_allows_clean_callable(
                    "tuple", index
                ),
            )
