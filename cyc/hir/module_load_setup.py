"""HIR 模块加载的初始设置步骤。

本模块只负责把当前源模块置于可解析的初始状态：记录声明来源、注入
builtin 与入口声明，并预声明签名作用域。递归 import 和后续语义分析由
``cyc.hir.modules`` 编排，避免这些准备步骤反向依赖编排根。
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from typing import cast

from cyc.hir.builder import HirBuilder
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirLiteral,
    HirModule,
    HirNode,
    HirPrimitiveType,
    HirScope,
    HirTypeAlias,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.overload_metadata import prepare_overload_metadata
from cyc.hir.scope_contract import SemanticScopeView

__all__: list[str] = [
    "inject_builtin_declarations",
    "inject_entry_declarations",
    "predeclare_signature_scope",
    "tag_module_origin",
]


def inject_builtin_declarations(
    hir_module: HirModule,
    builtins_hir: Mapping[str, Sequence[HirNode]],
) -> None:
    """将目标 builtin 声明的独立副本注入模块。

    只有 ``print`` 是当前模块的隐式 builtin；深复制保持每个模块的声明、
    provenance 和后续类型推导状态彼此隔离。

    Args:
        hir_module: 待注入 builtin 的 HIR 模块。
        builtins_hir: 由 builtin 编译阶段填充的声明缓存。
    """
    builtins: list[HirNode] = []
    for name, decls in builtins_hir.items():
        if name != "print":
            continue
        for decl in decls:
            builtins.append(copy.deepcopy(decl))
    hir_module.declarations = builtins + hir_module.declarations
    hir_module.body = builtins + hir_module.body


def inject_entry_declarations(
    hir_module: HirModule,
    module_name: str,
    runtime_name: str,
    builder: HirBuilder,
) -> None:
    """注入 ``__name__`` 全局变量和 builder 收集的 lambda 辅助函数。

    Args:
        hir_module: 当前正在加载的模块。
        module_name: 模块的逻辑名称。
        runtime_name: ``__name__`` 的运行时值。
        builder: 当前模块使用的 HIR builder。
    """
    name_decl = HirVarDecl(
        name="__name__",
        initializer=HirLiteral(value=runtime_name, kind="str"),
        type_annotation=HirPrimitiveType(kind=PrimitiveKind.STR),
    )
    name_decl.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
    name_decl.provenance.origin_module_name = module_name
    name_decl.provenance.module_order = len(hir_module.body)
    hir_module.declarations.append(name_decl)
    hir_module.body.append(name_decl)
    for lam in builder.lambda_functions:
        lam.provenance.origin_module_name = module_name
        lam.provenance.module_order = len(hir_module.body)
        hir_module.declarations.append(lam)
        hir_module.body.append(lam)


def tag_module_origin(hir_module: HirModule) -> None:
    """记录顶层声明及类成员的来源模块和稳定顺序。"""
    for index, decl in enumerate(hir_module.body):
        decl.provenance.origin_module_name = hir_module.name
        decl.provenance.origin_source_path = hir_module.source_path
        decl.provenance.origin_source_digest = hir_module.source_digest
        decl.provenance.module_order = index
        if isinstance(decl, HirClass):
            for member_index, member in enumerate(decl.members):
                member.provenance.origin_module_name = hir_module.name
                member.provenance.origin_source_path = hir_module.source_path
                member.provenance.origin_source_digest = hir_module.source_digest
                member.provenance.module_order = index
                member.provenance.class_member_order = member_index


def predeclare_signature_scope(hir_module: HirModule) -> None:
    """建立 import 解析所需的签名级作用域和 overload 元数据。"""
    prepare_overload_metadata(hir_module)
    scope = HirScope(parent=None)
    hir_module.scope = scope
    for decl in hir_module.declarations:
        if isinstance(decl, HirFunction):
            source_name = decl.source_name or decl.name
            _ = scope.add_definition(decl)
            scope.define(source_name, decl)
        elif isinstance(decl, HirClass):
            scope.define(decl.name, decl)
            cls_scope = HirScope(parent=scope)
            decl.scope = cast(
                "SemanticScopeView[HirNode, HirFunction]",
                cast(object, cls_scope),
            )
            for member in decl.members:
                if isinstance(member, HirFunction):
                    source_name = member.source_name or member.name
                    _ = cls_scope.add_definition(member)
                    cls_scope.define(source_name, member)
        elif isinstance(decl, (HirTypeAlias, HirVarDecl)):
            scope.define(decl.name, decl)
