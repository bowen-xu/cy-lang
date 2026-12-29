"""Provide common traversal helpers for HIR trees."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator, Mapping
from itertools import chain

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDel,
    HirDictLiteral,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirMatch,
    HirMatchCase,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
    HirWhile,
)
from cyc.hir.scope_contract import (
    CLONE_BOUNDARY_SCOPE_KEY,
    CLONE_EXTERNAL_DECLARATION_KEY,
    CloneKeepsRule,
    CloneScopeBoundary,
    ParentScopeView,
    scope_is_within,
)

__all__: list[str] = [
    "clone_hir_subtree",
    "direct_hir_children",
    "walk_functions",
    "walk_hir",
    "walk_hir_children",
]


def walk_hir(nodes: Iterable[HirNode]) -> Iterator[HirNode]:
    """Traverse the given nodes and their expression and statement children in preorder.

    The walk keeps its own stack of nodes to visit instead of nesting one generator per level
    of the tree. A nested ``yield from`` chain hands every node through every level above it,
    which made walking a deeply nested expression cost the square of its depth. The children
    of a node are still read after the node was yielded, so the walk sees what the caller did
    to the node in between, as it did before.
    """

    roots = iter(nodes)
    pending: list[HirNode] = []
    while True:
        if pending:
            node = pending.pop()
        else:
            node = next(roots, None)
            if node is None:
                return
        yield node
        children = direct_hir_children(node)
        if children:
            # The stack gives back its last node first, so the children go on it reversed.
            pending.extend(reversed(children))


def walk_hir_children(node: HirNode) -> Iterator[HirNode]:
    """Recursively traverse the semantic children of an HIR node."""
    children = direct_hir_children(node)
    if children:
        yield from walk_hir(children)


def direct_hir_children(node: HirNode) -> list[HirNode]:
    """Return direct HIR child nodes of common expression or statement nodes."""
    if isinstance(node, HirArrayConsExpr):
        return list(node.elements)
    if isinstance(node, HirGenericClassConsExpr):
        return [*node.args, *node.kwargs.values(), *node.kw_unpack_args]
    if isinstance(node, HirCall):
        return [node.callee, *node.args, *node.kwargs.values(), *node.kw_unpack_args]
    if isinstance(node, HirNewExpr):
        children: list[HirNode] = []
        if node.placement is not None:
            children.append(node.placement)
        children.extend(node.args)
        children.extend(node.kwargs.values())
        children.extend(node.kw_unpack_args)
        return children
    if isinstance(node, HirStarArg):
        return [node.value]
    if isinstance(node, HirKwStarArg):
        return [node.value]
    if isinstance(node, HirReturn):
        return [node.value] if node.value else []
    if isinstance(node, HirExprStmt):
        return [node.expr]
    if isinstance(node, HirDel):
        return [node.target]
    if isinstance(node, HirVarDecl):
        return [node.initializer] if node.initializer else []
    if isinstance(node, HirAssign):
        return [node.target, node.value]
    if isinstance(node, HirIf):
        children = [node.cond, *node.then_body]
        for cond, body in node.elif_clauses:
            children.extend([cond, *body])
        if node.else_body:
            children.extend(node.else_body)
        return children
    if isinstance(node, HirMatch):
        children = [node.subject]
        for case in node.cases:
            children.extend(_match_pattern_expr_children(case))
            if case.guard is not None:
                children.append(case.guard)
            children.extend(case.body)
        return children
    if isinstance(node, HirWhile):
        return [node.cond, *node.body]
    if isinstance(node, HirFor):
        return [node.iterable, *node.body]
    if isinstance(node, HirTry):
        children = list(node.body)
        for _, _, body in node.except_clauses:
            children.extend(body)
        children.extend(node.finally_body)
        return children
    if isinstance(node, HirRaise):
        return [node.expr] if node.expr else []
    if isinstance(node, HirFunction):
        return list(node.body)
    if isinstance(node, HirClass):
        return list(node.members)
    if isinstance(node, HirBinOp):
        return [node.left, node.right]
    if isinstance(node, HirUnaryOp):
        return [node.operand]
    if isinstance(node, HirTernary):
        return [node.cond, node.true_val, node.false_val]
    if isinstance(node, HirAttr):
        return [node.obj]
    if isinstance(node, HirSubscript):
        return [node.obj, node.index]
    if isinstance(node, HirSlice):
        return [
            child for child in (node.start, node.stop, node.step) if child is not None
        ]
    if isinstance(node, HirIsinstance):
        return [node.expr]
    if isinstance(node, HirHasattr):
        return [node.obj]
    if isinstance(node, HirTypeExpr):
        return [node.expr]
    if isinstance(node, HirVariantConsExpr):
        return [node.value]
    if isinstance(node, (HirRefExpr, HirCrefExpr)):
        return [node.target]
    if isinstance(node, HirCrefLoadExpr):
        return [node.source]
    if isinstance(node, HirUnsafeCastExpr):
        return [node.value]
    if isinstance(node, HirVrefExpr):
        return [node.target]
    if isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
        return list(node.elements)
    if isinstance(node, HirDictLiteral):
        children = []
        for key, value in node.entries:
            children.extend([key, value])
        return children
    return []


def _match_pattern_expr_children(case: HirMatchCase) -> list[HirNode]:
    children: list[HirNode] = []
    if case.pattern_expr is not None:
        children.append(case.pattern_expr)
    for element in case.pattern_elements:
        children.extend(_match_pattern_expr_children(element))
    for field in case.pattern_fields:
        children.extend(_match_pattern_expr_children(field))
    return children


def walk_functions(nodes: Iterable[HirNode]) -> Iterator[HirFunction]:
    """Return all function declarations in HIR preorder traversal order."""
    for node in walk_hir(nodes):
        if isinstance(node, HirFunction):
            yield node


def _pin_external_scope_chain(
    scope: ParentScopeView | None,
    *,
    root_scope: ParentScopeView | None,
    memo: dict[int, object],
) -> None:
    if scope is None or scope_is_within(scope, root_scope):
        return
    current: ParentScopeView | None = scope
    while current is not None and id(current) not in memo:
        memo[id(current)] = current
        current = current.parent


def _pin_external_target(
    target: HirNode | None,
    *,
    internal_funcs: set[int],
    internal_classes: set[int],
    root_scope: ParentScopeView | None,
    memo: dict[int, object],
) -> None:
    if target is None:
        return
    if isinstance(target, HirFunction) and id(target) not in internal_funcs:
        memo[id(target)] = target
        _pin_external_scope_chain(target.scope, root_scope=root_scope, memo=memo)
    elif isinstance(target, HirClass) and id(target) not in internal_classes:
        memo[id(target)] = target
        _pin_external_scope_chain(target.scope, root_scope=root_scope, memo=memo)
        for member in target.members:
            if id(member) not in internal_funcs:
                memo[id(member)] = member
                if isinstance(member, HirFunction):
                    _pin_external_scope_chain(
                        member.scope,
                        root_scope=root_scope,
                        memo=memo,
                    )
    elif (isinstance(target, HirVarDecl) and target.is_global) or isinstance(
        target, HirModule
    ):
        memo[id(target)] = target


def _pin_item_external_references(
    item: HirNode,
    *,
    internal_funcs: set[int],
    internal_classes: set[int],
    root_scope: ParentScopeView | None,
    memo: dict[int, object],
) -> None:
    if isinstance(
        item,
        (HirNameRef, HirGenericClassConsExpr, HirGenericClassTypeObjectExpr),
    ):
        _pin_external_target(
            item.resolved_def,
            internal_funcs=internal_funcs,
            internal_classes=internal_classes,
            root_scope=root_scope,
            memo=memo,
        )
    elif isinstance(item, HirVarDecl):
        _pin_external_target(
            item.redefined_target,
            internal_funcs=internal_funcs,
            internal_classes=internal_classes,
            root_scope=root_scope,
            memo=memo,
        )
    elif isinstance(item, HirClass):
        _pin_external_target(
            item.generic_class_template,
            internal_funcs=internal_funcs,
            internal_classes=internal_classes,
            root_scope=root_scope,
            memo=memo,
        )
    elif isinstance(item, HirFunction):
        _pin_external_target(
            item.lambda_enclosing_function,
            internal_funcs=internal_funcs,
            internal_classes=internal_classes,
            root_scope=root_scope,
            memo=memo,
        )
        for kind in FunctionSpecializationKind:
            _pin_external_target(
                item.specialization.template_for(kind),
                internal_funcs=internal_funcs,
                internal_classes=internal_classes,
                root_scope=root_scope,
                memo=memo,
            )
        if item.specialization.interface_slot is not None:
            _pin_external_target(
                item.specialization.interface_slot.template,
                internal_funcs=internal_funcs,
                internal_classes=internal_classes,
                root_scope=root_scope,
                memo=memo,
            )
    elif isinstance(item, HirCall):
        for call_target in (
            item.resolved_func,
            item.resolved_ctor,
            item.type_alias_constructor_class,
            item.type_object_constructor_class,
            item.class_assign_function,
        ):
            _pin_external_target(
                call_target,
                internal_funcs=internal_funcs,
                internal_classes=internal_classes,
                root_scope=root_scope,
                memo=memo,
            )
    elif isinstance(item, HirBinOp):
        _pin_external_target(
            item.resolved_operator_function,
            internal_funcs=internal_funcs,
            internal_classes=internal_classes,
            root_scope=root_scope,
            memo=memo,
        )
    elif isinstance(item, HirSubscript):
        for subscript_target in (
            item.resolved_setitem,
            item.resolved_getitem_function,
        ):
            _pin_external_target(
                subscript_target,
                internal_funcs=internal_funcs,
                internal_classes=internal_classes,
                root_scope=root_scope,
                memo=memo,
            )


def _external_declaration_rule(
    root: HirNode,
    module: HirModule | None,
    classes: Mapping[str, HirClass] | None,
    internal_nodes: frozenset[int],
) -> CloneKeepsRule:
    """Return what tells the nodes of one clone which declarations around it they keep.

    These are the declarations the clone used to pin into its memo one by one before
    copying: of the declarations of ``module`` and the classes of ``classes``, every
    function, class with its members and global variable declaration, and a member of such
    a class; the module itself. A node of the cloned subtree is copied. The references of
    the subtree are pinned before the copy, so the copy reaches one of these declarations
    in rare cases only, and it is looked for then.
    """

    def keeps_declaration(node: HirNode, memo: dict[int, object]) -> bool:
        if isinstance(node, HirFunction | HirClass):
            if isinstance(node, HirClass):
                for member in node.members:
                    if id(member) not in internal_nodes:
                        memo[id(member)] = member
        elif not (isinstance(node, HirVarDecl) and node.is_global):
            return False
        memo[id(node)] = node
        return True

    def keeps(memo: dict[int, object], node: object) -> bool:
        if node is root or id(node) in internal_nodes:
            return False
        if isinstance(node, HirModule):
            return node is module
        if not isinstance(node, HirFunction | HirClass | HirVarDecl):
            return False
        declarations = module.declarations if module is not None else ()
        for owner in chain(
            declarations, classes.values() if classes is not None else ()
        ):
            if owner is node:
                return keeps_declaration(node, memo)
            if (
                isinstance(owner, HirClass)
                and id(owner) not in internal_nodes
                and any(member is node for member in owner.members)
            ):
                memo[id(node)] = node
                return True
        return False

    return keeps


def clone_hir_subtree[NodeT: HirNode](
    root: NodeT,
    *,
    module: HirModule | None = None,
    classes: Mapping[str, HirClass] | None = None,
) -> NodeT:
    """Deep-copy an HIR class or function subtree without cloning outer scopes or declarations.

    A declaration outside the subtree is kept by identity when the copy reaches it, which
    ``HirNode.__deepcopy__`` decides with the rule of ``_external_declaration_rule``. The
    scopes around the subtree are kept before the copy.

    Args:
        root: Subtree root (typically ``HirFunction`` or ``HirClass``) to clone.
        module: Optional enclosing ``HirModule``; it, its scope and its sibling declarations
            are kept by identity.
        classes: Optional class table whose external class definitions are kept by identity.

    Returns:
        A freshly cloned ``NodeT`` with internal nodes/scopes duplicated and external
        declarations and ancestor scopes preserved by identity.
    """

    memo: dict[int, object] = {}
    root_scope: ParentScopeView | None = (
        root.scope
        if isinstance(root, (HirExpression, HirFunction, HirClass, HirModule))
        else None
    )
    if root_scope is not None:
        memo[CLONE_BOUNDARY_SCOPE_KEY] = CloneScopeBoundary(root_scope)
        ancestor = root_scope.parent
        while ancestor is not None and id(ancestor) not in memo:
            memo[id(ancestor)] = ancestor
            ancestor = ancestor.parent

    internal_nodes: set[int] = set()
    internal_funcs: set[int] = set()
    internal_classes: set[int] = set()
    for node in walk_hir([root]):
        internal_nodes.add(id(node))
        if isinstance(node, HirFunction):
            internal_funcs.add(id(node))
        elif isinstance(node, HirClass):
            internal_classes.add(id(node))

    if module is not None:
        memo[id(module)] = module
        if module.scope is not None:
            memo[id(module.scope)] = module.scope
    # The declarations around the subtree are kept when the copy reaches them instead of
    # being pinned here one by one: pinning every class of the class table made a clone cost
    # what the table costs.
    memo[CLONE_EXTERNAL_DECLARATION_KEY] = _external_declaration_rule(
        root, module, classes, frozenset(internal_nodes)
    )

    for item in walk_hir([root]):
        item_scope = (
            item.scope
            if isinstance(item, (HirExpression, HirFunction, HirClass, HirModule))
            else None
        )
        _pin_external_scope_chain(item_scope, root_scope=root_scope, memo=memo)
        _pin_item_external_references(
            item,
            internal_funcs=internal_funcs,
            internal_classes=internal_classes,
            root_scope=root_scope,
            memo=memo,
        )

    return copy.deepcopy(root, memo)
