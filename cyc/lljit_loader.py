"""Load the local or installed lljit package for Cy backend integration."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import ModuleType

__all__: list[str] = ["load_lljit"]


def _is_usable_lljit_package(module: ModuleType) -> bool:
    return hasattr(module, "__version__")


def _workspace_submodule_src() -> Path:
    return Path(__file__).resolve().parents[1] / "lljit" / "src"


def _is_workspace_package(module: ModuleType, submodule_src: Path) -> bool:
    module_file = getattr(module, "__file__", None)
    if not isinstance(module_file, str):
        return False
    return Path(module_file).resolve().is_relative_to(submodule_src.resolve())


def _discard_loaded_lljit_modules() -> None:
    """清除可能来自 site-packages 的整组旧 LLJIT 模块。"""

    for module_name in tuple(sys.modules):
        if module_name == "lljit" or module_name.startswith("lljit."):
            sys.modules.pop(module_name, None)


def _import_workspace_lljit(submodule_src: Path) -> ModuleType:
    loaded_module = sys.modules.get("lljit")
    if (
        loaded_module is not None
        and _is_usable_lljit_package(loaded_module)
        and _is_workspace_package(loaded_module, submodule_src)
    ):
        return loaded_module

    submodule_path = str(submodule_src)
    if submodule_path not in sys.path:
        sys.path.insert(0, submodule_path)

    # Step 1: 不能只移除顶层包。旧 lljit._loader 若留在缓存中，会让当前
    # Python 源码继续绑定 site-packages 中过期的 native ABI。
    _discard_loaded_lljit_modules()
    return importlib.import_module("lljit")


def load_lljit() -> ModuleType:
    """加载与当前 Cy 源码匹配的 LLJIT 包。

    在源码 checkout 中优先加载同仓库 submodule，避免旧 site-packages 包
    覆盖当前 Python/native C ABI；安装后的 Cy 包没有 submodule 时使用已安装
    的 ``lljit``。

    Returns:
        当前源码 checkout 或安装环境中的 LLJIT 模块。

    Raises:
        ModuleNotFoundError: 工作区 submodule 与已安装 LLJIT 都不可用。
    """

    submodule_src = _workspace_submodule_src()
    if submodule_src.is_dir():
        return _import_workspace_lljit(submodule_src)

    try:
        module = importlib.import_module("lljit")
    except ModuleNotFoundError as exc:
        if exc.name != "lljit":
            raise
    else:
        if _is_usable_lljit_package(module):
            return module

    raise ModuleNotFoundError(
        "lljit is not installed and the lljit/src submodule package was not found"
    ) from None
