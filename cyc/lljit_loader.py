"""Load the local or installed LLJIT package matching the Cy backend."""

from __future__ import annotations

import ctypes
import importlib
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

__all__: list[str] = [
    "LLJITNativeBindings",
    "NativeCall",
    "lljit_backend_error_types",
    "load_lljit",
    "load_lljit_native_bindings",
    "probe_lljit_native_ir_builder",
]


class NativeCall(Protocol):
    """Declare a single native C ABI function whose signature is bound by the LLJIT loader."""

    def __call__(self, *arguments: object) -> object:
        """Call the native C ABI function and return its ctypes result."""

        ...


class _LLJITLoaderModule(Protocol):
    """Declare the minimal LLJIT loader interface consumed by the Cy public adapter."""

    def native(self) -> ctypes.CDLL:
        """Return the native LLJIT dynamic library handle."""

        ...

    def take_error_message(self, error: object) -> str:
        """Read and free the native error message."""

        ...

    def take_string_result(self, result: object) -> str:
        """Read and free the native owned string result."""

        ...


class _LLJITProbeModule(Protocol):
    """Declare the top-level LLJIT interface used by the native IRBuilder probe."""

    def cy_ir_builder_probe(self) -> str:
        """Run the native IRBuilder probe."""

        ...


class _LLJITErrorModule(Protocol):
    """Declare the minimal interface of the LLJIT error module at optional external boundaries."""

    LLJITError: type[Exception]


@dataclass(frozen=True, slots=True)
class LLJITNativeBindings:
    """Store an exact allowlisted set of LLJIT native bindings."""

    functions: Mapping[str, NativeCall]
    error_message_decoder: Callable[[object], str]
    string_result_decoder: Callable[[object], str]

    def function(self, symbol: str) -> NativeCall:
        """Return a bound C ABI function from the allowlist.

        Args:
            symbol: C ABI symbol registered when creating the adapter.

        Returns:
            A ctypes function preserving the ``argtypes`` and ``restype`` configured by the loader.

        Raises:
            KeyError: The symbol is not in the fixed set provided when creating the adapter.
        """

        return self.functions[symbol]

    def take_error_message(self, error: object) -> str:
        """Read and destroy an LLJIT native error."""

        return self.error_message_decoder(error)

    def take_string_result(self, result: object) -> str:
        """Read and destroy an LLJIT native owned string result."""

        return self.string_result_decoder(result)


def _is_usable_lljit_package(module: ModuleType) -> bool:
    return isinstance(vars(module).get("__version__"), str)


def _workspace_submodule_src() -> Path:
    return Path(__file__).resolve().parents[1] / "lljit" / "src"


def _is_workspace_package(module: ModuleType, submodule_src: Path) -> bool:
    try:
        module_file = module.__file__
    except AttributeError:
        return False
    if not isinstance(module_file, str):
        return False
    return Path(module_file).resolve().is_relative_to(submodule_src.resolve())


def _discard_loaded_lljit_modules() -> None:
    """Purge the entire set of stale LLJIT modules that may come from site-packages."""

    for module_name in tuple(sys.modules):
        if module_name == "lljit" or module_name.startswith("lljit."):
            _ = sys.modules.pop(module_name, None)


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

    # Step 1: Do not remove only the top-level package; a cached stale lljit._loader would
    # keep binding current Python source to an outdated native ABI in site-packages.
    _discard_loaded_lljit_modules()
    return importlib.import_module("lljit")


def load_lljit() -> ModuleType:
    """Load the LLJIT package matching the current Cy source.

    In a source checkout, prefer loading the in-repo submodule to prevent a stale
    site-packages package from shadowing the current Python/native C ABI; when an
    installed Cy package has no submodule, use the installed ``lljit``.

    Returns:
        The LLJIT module from the current source checkout or installed environment.

    Raises:
        ModuleNotFoundError: Neither the workspace submodule nor an installed LLJIT is available.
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


def lljit_backend_error_types() -> tuple[type[Exception], ...]:
    """Return the unified error base class for the native LLJIT backend (empty if missing)."""

    try:
        error_module = cast(
            _LLJITErrorModule,
            cast(object, importlib.import_module("lljit.errors")),
        )
    except (ImportError, OSError):
        return ()
    return (error_module.LLJITError,)


def load_lljit_native_bindings(symbols: Iterable[str]) -> LLJITNativeBindings:
    """Load a fixed set of LLJIT native C ABI bindings.

    This is Cy's sole adapter boundary depending on ``lljit._loader``. Callers
    can only obtain explicitly passed symbols and reuse loader function objects
    with preconfigured signatures, without guessing capabilities via dynamic
    attribute fallbacks.

    Args:
        symbols: Complete C ABI symbol allowlist owned by the caller.

    Returns:
        Read-only binding collection with error and string-ownership decoders.
    """

    _ = load_lljit()
    # The top-level LLJIT facade hides raw ctypes bindings; this local import confines the private package boundary to
    # a single adapter so codegen providers no longer depend directly on private lljit modules.
    loader = cast(
        _LLJITLoaderModule,
        cast(object, importlib.import_module("lljit._loader")),
    )
    library = loader.native()
    bound_functions = vars(library)
    functions = {
        symbol: cast(NativeCall, bound_functions[symbol]) for symbol in tuple(symbols)
    }
    return LLJITNativeBindings(
        functions=functions,
        error_message_decoder=loader.take_error_message,
        string_result_decoder=loader.take_string_result,
    )


def probe_lljit_native_ir_builder() -> str:
    """Run the public top-level LLJIT Cy native IRBuilder probe."""

    module = cast(_LLJITProbeModule, cast(object, load_lljit()))
    return module.cy_ir_builder_probe()
