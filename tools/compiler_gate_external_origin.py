"""Verify provenance propagation of external container elements using type analysis and real IR."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirFunction,
    HirModule,
    HirNode,
    HirParam,
    HirRefType,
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
    """Describe the entry point used by the gate when compiling external dependencies."""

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
    """Provide identity type normalization for standalone HIR provenance analysis."""

    @staticmethod
    def _canonical_type(typ: HirType | None) -> HirType | None:
        return typ

    @staticmethod
    def _should_externalize_imported_dependency(decl: HirNode) -> bool:
        return decl.provenance.imported_dependency


def _make_std_container_class(
    name: str, template_name: str, type_args: list[HirType]
) -> tuple[HirClass, HirUnresolvedType]:
    """Create a synthetic stdlib container specialization class for provenance analysis."""

    template = HirClass(name=template_name)
    template.provenance.is_std_prelude = True
    cls = HirClass(name=name)
    cls.provenance.is_std_prelude = True
    cls.is_generic_class_instance = True
    cls.generic_class_template = template
    cls.generic_type_args = tuple(type_args)
    return cls, HirUnresolvedType(name)


def external_origin_runtime_container_only() -> bool:
    """Verify that provenance analysis collects only named value types inside external runtime containers.

    Returns:
        True when the provenance set matches all positive and negative expectations.
    """

    container_classes: list[HirClass] = []

    def std_list(inner: HirType, suffix: str) -> HirUnresolvedType:
        cls, ref = _make_std_container_class(f"std_list__{suffix}", "list", [inner])
        container_classes.append(cls)
        return ref

    def std_dict(key: HirType, value: HirType, suffix: str) -> HirUnresolvedType:
        cls, ref = _make_std_container_class(f"std_dict__{suffix}", "dict", [key, value])
        container_classes.append(cls)
        return ref

    def std_set(inner: HirType, suffix: str) -> HirUnresolvedType:
        cls, ref = _make_std_container_class(f"std_set__{suffix}", "set", [inner])
        container_classes.append(cls)
        return ref

    external = HirFunction(
        name="external",
        return_type=HirTupleType(
            elements=[
                HirUnresolvedType("Bare"),
                HirRefType(HirUnresolvedType("BareRef")),
                HirArrayType(HirUnresolvedType("BareArray"), 1),
                HirVariantType([HirUnresolvedType("BareVariant")]),
                std_list(HirUnresolvedType("ListItem"), "list_item"),
                std_dict(
                    HirUnresolvedType("DictKey"),
                    HirUnresolvedType("DictValue"),
                    "dict_kv",
                ),
                std_set(HirRefType(HirUnresolvedType("SetItem")), "set_item"),
                std_list(
                    HirTupleType([HirArrayType(HirUnresolvedType("Nested"), 1)]),
                    "nested",
                ),
                std_list(HirUnresolvedType("int64"), "int64"),
                std_list(HirUnresolvedType("other.External"), "other_external"),
            ]
        ),
        params=[HirParam("values", std_list(HirUnresolvedType("Parameter"), "param"))],
    )
    external.provenance.origin_module_name = "freight"
    external.provenance.imported_dependency = True
    local = HirFunction(
        name="local", return_type=std_list(HirUnresolvedType("Local"), "local")
    )
    local.provenance.origin_module_name = "local_module"
    missing_origin = HirFunction(
        name="missing_origin",
        return_type=std_list(HirUnresolvedType("Unknown"), "unknown"),
    )
    missing_origin.provenance.imported_dependency = True
    module = HirModule(
        name="probe",
        declarations=[*container_classes, external, local, missing_origin],
    )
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
    """Compile distinct modules and type names to verify that external destructor symbols are declared and called.

    Args:
        root: Project root directory used to resolve compile-time dependencies.
        compile_file: Gate compilation entry point supporting separate compilation of external dependencies.

    Returns:
        True when all external destructor symbols are declared and called with no local definitions.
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
