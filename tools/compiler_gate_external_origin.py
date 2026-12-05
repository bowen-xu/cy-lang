"""以类型分析和真实 IR 检查外部容器元素的来源传播。"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFunction,
    HirListType,
    HirModule,
    HirNode,
    HirParam,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.mir.function_external_dependency_types import (
    collect_external_dependency_value_type_origins,
)

__all__: list[str] = [
    "external_origin_reaches_cleanup",
    "external_origin_runtime_container_only",
]


class _CompileExternalized(Protocol):
    """描述 gate 编译外部依赖时使用的入口。"""

    def __call__(
        self,
        filepath: str,
        *,
        search_paths: list[str],
        compiled: dict[str, object],
        externalize_imported_dependencies: bool = False,
        opt_level: str | int | None = 0,
    ) -> str: ...


class _OriginProbeHost:
    """为独立 HIR 来源分析提供恒等类型规范化。"""

    @staticmethod
    def _canonical_type(typ: HirType | None) -> HirType | None:
        return typ

    @staticmethod
    def _should_externalize_imported_dependency(decl: HirNode) -> bool:
        return decl.provenance.imported_dependency


def external_origin_runtime_container_only() -> bool:
    """检查来源分析只收集外部运行时容器内的命名值类型。

    Returns:
        当来源集合与正负例预期完全一致时返回 True。
    """

    external = HirFunction(
        name="external",
        return_type=HirTupleType(
            elements=[
                HirUnresolvedType("Bare"),
                HirRefType(HirUnresolvedType("BareRef")),
                HirArrayType(HirUnresolvedType("BareArray"), 1),
                HirVariantType([HirUnresolvedType("BareVariant")]),
                HirListType(HirUnresolvedType("ListItem")),
                HirDictType(
                    HirUnresolvedType("DictKey"), HirUnresolvedType("DictValue")
                ),
                HirSetType(HirRefType(HirUnresolvedType("SetItem"))),
                HirListType(
                    HirTupleType([HirArrayType(HirUnresolvedType("Nested"), 1)])
                ),
                HirListType(HirUnresolvedType("int64")),
                HirListType(HirUnresolvedType("other.External")),
            ]
        ),
        params=[HirParam("values", HirListType(HirUnresolvedType("Parameter")))],
    )
    external.provenance.origin_module_name = "freight"
    external.provenance.imported_dependency = True
    local = HirFunction(
        name="local", return_type=HirListType(HirUnresolvedType("Local"))
    )
    local.provenance.origin_module_name = "local_module"
    missing_origin = HirFunction(
        name="missing_origin", return_type=HirListType(HirUnresolvedType("Unknown"))
    )
    missing_origin.provenance.imported_dependency = True
    module = HirModule(name="probe", declarations=[external, local, missing_origin])
    expected = {
        name: "freight"
        for name in (
            "ListItem",
            "DictKey",
            "DictValue",
            "SetItem",
            "Nested",
            "Parameter",
        )
    }
    return (
        collect_external_dependency_value_type_origins(_OriginProbeHost(), module)
        == expected
    )


def external_origin_reaches_cleanup(
    root: Path, compile_file: _CompileExternalized
) -> bool:
    """编译不同模块与类型名，验证外部析构符号被声明和调用。

    Args:
        root: 项目根目录，用于解析编译时依赖。
        compile_file: 支持外部依赖独立编译的 gate 编译入口。

    Returns:
        当各组外部析构符号均被声明并调用、且没有本地定义时返回 True。
    """

    with tempfile.TemporaryDirectory(prefix="cy_external_origin_") as directory:
        path = Path(directory)
        for module_name, class_name in (("freight", "Crate"), ("warehouse", "Parcel")):
            _ = (path / f"{module_name}.cy").write_text(
                f"""class {class_name}:
    def __init__(self):
        pass
    def __del__(self):
        pass

def load() -> list[{class_name}]:
    return [{class_name}()]
""",
                encoding="utf-8",
            )
            entry = path / f"case_{module_name}.cy"
            _ = entry.write_text(
                f"""from {module_name} import load

def main() -> int64:
    items = load()
    return len(items)
""",
                encoding="utf-8",
            )
            ir = compile_file(
                str(entry),
                search_paths=[str(path), str(root)],
                compiled={},
                externalize_imported_dependencies=True,
                opt_level=0,
            )
            symbol = f'@"{module_name}__{class_name}____del__"'
            if not (
                f"declare void {symbol}" in ir
                and f"call void {symbol}" in ir
                and f"define void {symbol}" not in ir
            ):
                return False
    return True
