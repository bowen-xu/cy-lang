"""Load the local or installed lljit package for Cy backend integration."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import ModuleType


def _is_usable_lljit_package(module: ModuleType) -> bool:
    return hasattr(module, "__version__")


def load_lljit() -> ModuleType:
    """Import ``lljit``, falling back to the checked-out submodule package."""

    try:
        module = importlib.import_module("lljit")
    except ModuleNotFoundError as exc:
        if exc.name != "lljit":
            raise
    else:
        if _is_usable_lljit_package(module):
            return module

    submodule_src = Path(__file__).resolve().parents[1] / "lljit" / "src"
    if not submodule_src.is_dir():
        raise ModuleNotFoundError(
            "lljit is not installed and the lljit/src submodule package was not found"
        ) from None
    submodule_path = str(submodule_src)
    if submodule_path not in sys.path:
        sys.path.insert(0, submodule_path)
    sys.modules.pop("lljit", None)
    return importlib.import_module("lljit")
