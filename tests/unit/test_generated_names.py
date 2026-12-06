"""验证变参实例生成名称不会覆盖 HIR 中已有的绑定。"""

from __future__ import annotations

from typing import cast

from cyc.hir.nodes import (
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGlobal,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.generated_names import GeneratedNameAllocator
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer
from cyc.hir.traversal import walk_hir


def test_allocator_reserves_nested_bindings_and_defaults() -> None:
    """包含函数形参、作用域声明、循环、匹配、异常和默认值名称。"""
    nested = HirFunction(name="nested", params=[HirParam(name="_xs_4")])
    pattern = HirMatchCase(
        kind="tuple",
        body=[],
        pattern_elements=[HirMatchCase(kind="literal", body=[], bind_name="_xs_6")],
    )
    function = HirFunction(
        name="sample",
        params=[
            HirParam(name="_xs_0"),
            HirParam(name="p", default=HirNameRef(name="_xs_7")),
        ],
        body=[
            HirVarDecl(name="_xs_1"),
            HirExprStmt(expr=HirNameRef(name="_xs_2")),
            HirFor(target="_xs_3", iterable=HirNameRef(name="values"), body=[]),
            cast(HirStatement, cast(object, nested)),
            HirGlobal(names=["_xs_5"]),
            HirMatch(subject=HirLiteral(value=1, kind="int"), cases=[pattern]),
            HirTry(body=[], except_clauses=[("Error", "_xs_8", [])]),
        ],
    )
    allocator = GeneratedNameAllocator(function, reserved=["_xs_9"])
    for index in range(10):
        assert allocator.allocate(f"_xs_{index}") != f"_xs_{index}"
    assert allocator.allocate("_xs_10") == "_xs_10"
    assert allocator.allocate("_xs_10") != "_xs_10"
    assert function.params[0].name == "_xs_0"
    assert pattern.pattern_elements[0].bind_name == "_xs_6"


def test_post_inference_varargs_parameter_avoids_user_local() -> None:
    """后置实例不把合成形参与模板已有局部声明合并。"""
    integer = HirPrimitiveType(kind=PrimitiveKind.INT64)
    loop = HirFor(
        target="item",
        iterable=HirNameRef(name="xs"),
        body=[HirReturn(value=HirNameRef(name="item"))],
    )
    template = HirFunction(
        name="sample",
        params=[HirParam(name="xs", type_annotation=integer, is_args=True)],
        body=[
            HirVarDecl(name="_xs_0", initializer=HirLiteral(value=40, kind="int")),
            loop,
        ],
        is_template=True,
    )
    arg = HirLiteral(value=2, kind="int")
    arg.resolved_type = integer
    instance = Monomorphizer()._get_or_create_varargs_instance(template, [arg])  # pyright: ignore[reportPrivateUsage]  # 核对真实后置实例化入口
    assert instance is not None
    assert instance.params[0].name != "_xs_0"
    assert any(
        isinstance(node, HirNameRef) and node.name == instance.params[0].name
        for node in walk_hir(instance.body)
    )
    assert isinstance(template.body[0], HirVarDecl)
    assert template.body[0].name == "_xs_0"
