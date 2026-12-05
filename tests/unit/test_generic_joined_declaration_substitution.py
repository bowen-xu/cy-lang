"""验证泛型特化遍历共享的 HIR 合流声明。"""

import unittest
from copy import deepcopy
from typing import cast

from cyc.hir.generic_binding import ResolvedGenericBindings, TypeSubstitutionSession
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCall,
    HirFor,
    HirGenericClassConsExpr,
    HirGenericParam,
    HirIf,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNode,
    HirPrimitiveType,
    HirScope,
    HirTry,
    HirTypeAlias,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.semantic_analysis.monomorphize import (
    Monomorphizer,
    _PostInferenceTypeObjectSubstitution,  # pyright: ignore[reportPrivateUsage]  # 验证后置特化消费同一遍历契约。
)
from cyc.hir.type_nodes import PrimitiveKind


def test_shared_join_is_specialized_once_across_nested_control_flow() -> None:
    """同一槽即使被多个语句引用也只经历一次类型实参替换。"""
    shared = HirVarDecl(name="joined", type_annotation=HirUnresolvedType(name="T"))
    alias = HirTypeAlias(name="Alias", target_type=HirUnresolvedType(name="T"))
    flag = HirLiteral(value=True, kind="bool")
    branch = HirIf(cond=flag, then_body=[shared, alias, alias])
    loop = HirWhile(cond=flag, body=[branch])
    each = HirFor(target="item", iterable=flag, body=[loop])
    match = HirMatch(subject=flag, cases=[HirMatchCase(kind="wildcard", body=[each])])
    handler = HirIf(cond=flag, then_body=[])
    final = HirIf(cond=flag, then_body=[])
    root = HirTry(
        body=[match],
        except_clauses=[("Exception", None, [handler])],
        finally_body=[final],
    )
    for stmt in (root, match, each, loop, branch, handler, final):
        stmt.predeclared_variant_union_decls.append(shared)
    root.predeclared_variant_union_decls.append(shared)
    cloned = deepcopy(root)
    cloned_shared = cloned.predeclared_variant_union_decls[0]
    assert cloned_shared is not shared

    # T→U 与 U→int64 不应因共享引用被错误串联为 T→int64。
    substitute = _PostInferenceTypeObjectSubstitution(
        Monomorphizer()._substitute_type_args  # pyright: ignore[reportPrivateUsage]
    )
    _ = substitute.substitute(
        cloned,
        {
            "T": HirUnresolvedType(name="U"),
            "U": HirPrimitiveType(kind=PrimitiveKind.INT64),
        },
    )

    assert isinstance(cloned_shared.type_annotation, HirUnresolvedType)
    assert cloned_shared.type_annotation.name == "U"
    assert shared.type_annotation == HirUnresolvedType(name="T")
    cloned_match = cloned.body[0]
    assert isinstance(cloned_match, HirMatch)
    cloned_for = cloned_match.cases[0].body[0]
    assert isinstance(cloned_for, HirFor)
    cloned_while = cloned_for.body[0]
    assert isinstance(cloned_while, HirWhile)
    cloned_if = cloned_while.body[0]
    assert isinstance(cloned_if, HirIf)
    cloned_alias = cloned_if.then_body[1]
    assert isinstance(cloned_alias, HirTypeAlias)
    assert cloned_if.then_body[2] is cloned_alias
    assert cloned_alias.target_type == HirUnresolvedType(name="U")


def test_reusing_bindings_starts_a_fresh_specialization_session() -> None:
    """共享映射跨重推断可复用；同轮兄弟语句共享声明只替换一次。"""
    joined = HirVarDecl(name="joined", type_annotation=HirUnresolvedType(name="T"))
    first = HirIf(cond=HirLiteral(value=True, kind="bool"), then_body=[])
    second = HirIf(cond=HirLiteral(value=True, kind="bool"), then_body=[])
    first.predeclared_variant_union_decls.append(joined)
    second.predeclared_variant_union_decls.append(joined)
    bindings = ResolvedGenericBindings(
        {
            "T": HirUnresolvedType(name="U"),
            "U": HirPrimitiveType(kind=PrimitiveKind.INT64),
        },
        [HirGenericParam(name="T"), HirGenericParam(name="U")],
    )
    substitute = _PostInferenceTypeObjectSubstitution(
        Monomorphizer()._substitute_type_args  # pyright: ignore[reportPrivateUsage]
    )
    session = bindings.new_session()
    bindings["T"] = HirPrimitiveType(kind=PrimitiveKind.STR)
    _ = substitute.substitute(first, session)
    _ = substitute.substitute(second, session)
    assert joined.type_annotation == HirUnresolvedType(name="U")

    joined.type_annotation = HirUnresolvedType(name="T")
    _ = substitute.substitute(first, bindings)
    assert joined.type_annotation == HirPrimitiveType(kind=PrimitiveKind.STR)


def test_shared_expression_and_resolved_call_are_rewritten_once() -> None:
    """源构造和已解析调用共享同一实参时不得串联替换。"""
    argument = HirArrayConsExpr(element_type=HirUnresolvedType(name="T"), size=0)
    call = HirCall(callee=HirNameRef(name="Box"), args=[argument])
    expr = HirGenericClassConsExpr(
        class_name="Box", args=[argument], resolved_call=call
    )
    substitute = _PostInferenceTypeObjectSubstitution(
        Monomorphizer()._substitute_type_args  # pyright: ignore[reportPrivateUsage]
    )

    _ = substitute.substitute(
        expr,
        {
            "T": HirUnresolvedType(name="U"),
            "U": HirPrimitiveType(kind=PrimitiveKind.INT64),
        },
    )

    assert expr.args[0] is call.args[0]
    assert argument.element_type == HirUnresolvedType(name="U")


def test_shared_call_setup_and_runtime_source_are_rewritten_once() -> None:
    """参数展开临时与运行时关键字来源属于调用的自有图。"""
    argument = HirArrayConsExpr(element_type=HirUnresolvedType(name="T"), size=0)
    temporary = HirVarDecl(name="unpack", initializer=argument)
    call = HirCall(callee=HirNameRef(name="consume"), args=[argument])
    call.unpack_temporaries.append(temporary)
    call.runtime_kwarg_sources.append(argument)
    substitute = _PostInferenceTypeObjectSubstitution(
        Monomorphizer()._substitute_type_args  # pyright: ignore[reportPrivateUsage]
    )

    _ = substitute.substitute(
        call,
        {
            "T": HirUnresolvedType(name="U"),
            "U": HirPrimitiveType(kind=PrimitiveKind.INT64),
        },
    )

    assert temporary.initializer is call.args[0] is call.runtime_kwarg_sources[0]
    assert argument.element_type == HirUnresolvedType(name="U")


def test_recursive_call_setup_preserves_graph_identity() -> None:
    """即使自有临时回指调用，替换也终止并保留共享边。"""
    argument = HirArrayConsExpr(element_type=HirUnresolvedType(name="T"), size=0)
    call = HirCall(callee=HirNameRef(name="consume"), args=[argument])
    temporary = HirVarDecl(name="unpack", initializer=call)
    call.unpack_temporaries.append(temporary)
    call.runtime_kwarg_sources.append(argument)
    substitute = _PostInferenceTypeObjectSubstitution(
        Monomorphizer()._substitute_type_args  # pyright: ignore[reportPrivateUsage]
    )

    _ = substitute.substitute(
        call,
        {
            "T": HirUnresolvedType(name="U"),
            "U": HirPrimitiveType(kind=PrimitiveKind.INT64),
        },
    )

    assert temporary.initializer is call
    assert call.args[0] is call.runtime_kwarg_sources[0]
    assert argument.element_type == HirUnresolvedType(name="U")


def test_shared_match_case_pattern_is_rewritten_once() -> None:
    """共用 pattern 节点在一次特化中只消费一次类型实参。"""
    case = HirMatchCase(kind="type", body=[], pattern_type=HirUnresolvedType(name="T"))
    match = HirMatch(subject=HirLiteral(value=0, kind="int"), cases=[case, case])
    substitute = _PostInferenceTypeObjectSubstitution(
        Monomorphizer()._substitute_type_args  # pyright: ignore[reportPrivateUsage]
    )

    _ = substitute.substitute(
        match,
        {
            "T": HirUnresolvedType(name="U"),
            "U": HirPrimitiveType(kind=PrimitiveKind.INT64),
        },
    )

    assert case.pattern_type == HirUnresolvedType(name="U")


def test_session_from_session_preserves_lexical_parameter_identity() -> None:
    """复制 session 后局部同名 alias 不会被外围泛型形参替换。"""
    parameter = HirGenericParam(name="T")
    outer = HirScope(parent=None)
    outer.define("T", parameter)
    inner = HirScope(parent=outer)
    alias = HirTypeAlias(name="T", target_type=HirPrimitiveType(kind=PrimitiveKind.STR))
    inner.define("T", alias)
    outer_type = HirUnresolvedType(name="T")
    outer_type.scope = cast(SemanticScopeView[HirNode, HirNode], cast(object, outer))
    inner_type = HirUnresolvedType(name="T")
    inner_type.scope = cast(SemanticScopeView[HirNode, HirNode], cast(object, inner))
    outer_decl = HirVarDecl(name="outer", type_annotation=outer_type)
    inner_decl = HirVarDecl(name="inner", type_annotation=inner_type)
    root = HirIf(cond=HirLiteral(value=True, kind="bool"), then_body=[])
    root.predeclared_variant_union_decls.extend([outer_decl, inner_decl])
    bindings = ResolvedGenericBindings(
        {"T": HirPrimitiveType(kind=PrimitiveKind.INT64)}, [parameter]
    )
    copied = TypeSubstitutionSession(bindings.new_session())
    substitute = _PostInferenceTypeObjectSubstitution(
        Monomorphizer()._substitute_type_args  # pyright: ignore[reportPrivateUsage]
    )

    _ = substitute.substitute(root, copied)

    assert outer_decl.type_annotation == HirPrimitiveType(kind=PrimitiveKind.INT64)
    assert isinstance(inner_decl.type_annotation, HirUnresolvedType)
    assert inner_decl.type_annotation.scope is inner
    assert inner.lookup("T") is alias


def test_session_binding_snapshot_rejects_mutation() -> None:
    """单轮替换的实参与词法声明始终读取同一不可变映射。"""
    parameter = HirGenericParam(name="T")
    int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
    str_type = HirPrimitiveType(kind=PrimitiveKind.STR)
    session = ResolvedGenericBindings({"T": int_type}, [parameter]).new_session()
    snapshot = session.resolved_bindings
    assert snapshot is not None
    case = unittest.TestCase()
    for mapping in (session, snapshot):
        # 模拟不可信调用方显式使用 dict 基类入口，不能绕过只读封装。
        as_dict = cast(dict[str, HirPrimitiveType], cast(object, mapping))
        with case.assertRaises(TypeError):
            dict.__setitem__(as_dict, "T", str_type)  # pyright: ignore[reportUnknownMemberType]  # 测试不可信调用绕过。
        assert session == {"T": int_type}
        assert snapshot == {"T": int_type}
        assert snapshot.contains_parameter(parameter)
