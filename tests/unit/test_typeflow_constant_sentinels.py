"""验证抽象值哨兵跨复制、序列化和摘要重用的身份。"""

from __future__ import annotations

import copy
import json
import pickle
from typing import cast

import pytest

from typeflow import (
    BinOp,
    Call,
    ClassDef,
    Del,
    FieldAccess,
    FieldAssign,
    FieldDef,
    FunctionDef,
    FunctionParam,
    If,
    ListLiteral,
    Literal,
    ModuleDef,
    Name,
    NewObject,
    RefOf,
    Return,
    Stmt,
    TypeEnv,
    TypeFlowEngine,
    TypeFlowError,
    TypeFlowIncrementalSession,
    VarDecl,
)
from typeflow.domain import AbstractValue
from typeflow.engine_api import TypeFlowEngineFactory
from typeflow.value_metadata import DELETED_CONST, UNKNOWN_CONST


@pytest.mark.parametrize("sentinel", [UNKNOWN_CONST, DELETED_CONST])
def test_sentinel_identity_survives_copy_and_serialization(sentinel: object) -> None:
    """未知值和已删除槽在嵌套图及所有 pickle 协议中仍指向原哨兵。"""
    assert copy.copy(sentinel) is sentinel
    assert copy.deepcopy(sentinel) is sentinel
    nested: tuple[object, tuple[object, ...]] = (sentinel, (sentinel,))
    copied = copy.deepcopy(nested)
    assert copied[0] is sentinel
    assert copied[1][0] is sentinel
    for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
        restored = cast(
            tuple[object, tuple[object, ...]],
            pickle.loads(pickle.dumps(nested, protocol=protocol)),
        )
        assert restored[0] is sentinel
        assert restored[1][0] is sentinel


def test_sentinels_do_not_become_user_scalar_or_json_values() -> None:
    """内部状态保持独立且不冒充支持的源码字面量。"""
    assert UNKNOWN_CONST is not DELETED_CONST
    assert UNKNOWN_CONST != DELETED_CONST
    for sentinel in (UNKNOWN_CONST, DELETED_CONST):
        assert not isinstance(sentinel, (bool, int, float, str))
        with pytest.raises(TypeError):
            _ = json.dumps(sentinel)


def test_seeded_summary_preserves_unknown_nested_values() -> None:
    """重用函数摘要时，未知列表元素不能被当成确定不匹配的常量。"""
    library = ModuleDef(
        name="lib",
        functions=(
            FunctionDef(
                name="make",
                params=(FunctionParam("value", "int64"),),
                body=(Return(ListLiteral((Name("value"),))),),
            ),
        ),
    )
    app = ModuleDef(name="app", imports=("lib",))
    initial = TypeEnv().assign("input", AbstractValue.of_type("int64"))
    function_call = Call("lib.make", (Name("input"),))
    # 对外 API 协议隔离 engine 内部 mixin 的静态宿主边界。
    factory = cast(TypeFlowEngineFactory, cast(object, TypeFlowEngine))
    first = factory(modules=(library, app))
    _ = first.analyze_module("app", [Return(function_call)], initial_env=initial)
    summary = first.module_summary("lib")
    seeded = factory(modules=(library, app))
    seeded.seed_module_summary(summary)
    conditional: list[Stmt] = [
        If(
            BinOp("in", Literal(0), function_call),
            [Return(Literal("yes"))],
            [Return(Literal(0))],
        )
    ]
    cold_result = factory(modules=(library, app)).analyze_module(
        "app", conditional, initial_env=initial
    )
    seeded_result = seeded.analyze_module("app", conditional, initial_env=initial)
    assert cold_result.return_type == "variant[int64, str]"
    assert seeded_result.return_type == cold_result.return_type


def test_deepcopied_environment_still_rejects_deleted_field() -> None:
    """复制 TypeEnv 不得重新启用已经删除的字段槽。"""
    box = ClassDef(name="Box")
    holder = ClassDef(name="Holder", fields=(FieldDef("slot", "ref[Box]"),))
    # 对外 API 协议隔离 engine 内部 mixin 的静态宿主边界。
    factory = cast(TypeFlowEngineFactory, cast(object, TypeFlowEngine))
    engine = factory(classes=(box, holder))
    result = engine.analyze_cfg(
        [
            VarDecl("target", NewObject("Box")),
            VarDecl("holder", NewObject("Holder")),
            FieldAssign(Name("holder"), "slot", RefOf(Name("target"))),
            Del(FieldAccess(Name("holder"), "slot")),
        ]
    )
    for env in (result.env, copy.deepcopy(result.env)):
        with pytest.raises(TypeFlowError, match="field slot has been deleted"):
            _ = engine.analyze_cfg(
                [Return(FieldAccess(Name("holder"), "slot"))], initial_env=env
            )


def test_incremental_cached_summary_preserves_unknown_nested_values() -> None:
    """增量缓存命中后，未知列表元素仍能匹配条件分支。"""
    library = ModuleDef(
        name="lib",
        functions=(
            FunctionDef(
                name="make",
                params=(FunctionParam("value", "int64"),),
                body=(Return(ListLiteral((Name("value"),))),),
            ),
        ),
    )
    app = ModuleDef(name="app", imports=("lib",))
    initial = TypeEnv().assign("input", AbstractValue.of_type("int64"))
    statements: list[Stmt] = [
        If(
            BinOp("in", Literal(0), Call("lib.make", (Name("input"),))),
            [Return(Literal("yes"))],
            [Return(Literal(0))],
        )
    ]
    session = TypeFlowIncrementalSession(modules=(library, app))
    for index in range(3):
        result = session.analyze_module("app", statements, initial_env=initial)
        assert result.result.return_type == "variant[int64, str]"
        if index > 0:
            assert "lib" in result.reused_modules
            assert "lib" not in result.recomputed_modules
