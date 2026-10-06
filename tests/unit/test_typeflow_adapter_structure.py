"""TypeFlow Cy HIR adapter 与 bridge 的职责边界结构测试。"""

from __future__ import annotations

import ast
from pathlib import Path

from typeflow.adapters import CyHIRAdapter

_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
_ADAPTER_DIRECTORY = _REPOSITORY_ROOT / "typeflow" / "adapters"
_TYPEFLOW_DIRECTORY = _REPOSITORY_ROOT / "typeflow"

_ADAPTER_BASES = (
    "CyHIRModuleAdapter",
    "CyHIRDeclarationAdapter",
    "CyHIRProtocolAdapter",
    "CyHIRReturnEffectAdapter",
    "CyHIRMutationEffectAdapter",
    "CyHIRDeleteEffectAdapter",
    "CyHIRStatementAdapter",
    "CyHIRExpressionAdapter",
    "CyHIRCallResolutionAdapter",
    "CyHIRCallArgumentAdapter",
)


def _imported_modules(path: Path) -> tuple[str, ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.append(node.module)
    return tuple(modules)


def test_cy_hir_adapter_uses_responsibility_named_bases() -> None:
    """组合根应显式列出职责名，不得恢复机械编号分片。"""

    direct_bases = tuple(base.__name__ for base in CyHIRAdapter.__bases__)

    assert direct_bases == _ADAPTER_BASES
    assert not tuple(_ADAPTER_DIRECTORY.glob("cy_hir_adapter_part_*.py"))


def test_cy_hir_adapter_roles_do_not_import_facade() -> None:
    """职责实现不得反向依赖 adapter facade。"""

    role_modules = tuple(_ADAPTER_DIRECTORY.glob("cy_hir_*_adapter.py"))

    forbidden_imports = {"cy_hir", "typeflow.adapters.cy_hir"}

    assert role_modules
    assert all(
        forbidden_imports.isdisjoint(_imported_modules(path))
        for path in role_modules
    )


def test_cy_bridge_uses_responsibility_named_modules() -> None:
    """Cy bridge 应只从职责模块装配，且职责模块不得反向依赖 facade。"""

    role_modules = (
        _TYPEFLOW_DIRECTORY / "cy_bridge_return_analysis.py",
        _TYPEFLOW_DIRECTORY / "cy_bridge_type_mapping.py",
        _TYPEFLOW_DIRECTORY / "cy_bridge_return_gate.py",
    )

    forbidden_imports = {"cy_bridge", "typeflow.cy_bridge"}

    assert all(path.is_file() for path in role_modules)
    assert not tuple(_TYPEFLOW_DIRECTORY.glob("cy_bridge_part_*.py"))
    assert all(
        forbidden_imports.isdisjoint(_imported_modules(path))
        for path in role_modules
    )
