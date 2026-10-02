"""加载与 Cy backend 匹配的本地或已安装 LLJIT 包。"""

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
    """声明已由 LLJIT loader 绑定签名的单个 native C ABI 函数。"""

    def __call__(self, *arguments: object) -> object:
        """调用 native C ABI 函数并返回其 ctypes 结果。"""

        ...


class _LLJITLoaderModule(Protocol):
    """声明 Cy public adapter 消费的 LLJIT loader 最小接口。"""

    def native(self) -> ctypes.CDLL:
        """返回 native LLJIT 动态库句柄。"""

        ...

    def take_error_message(self, error: object) -> str:
        """读取并释放 native error message。"""

        ...

    def take_string_result(self, result: object) -> str:
        """读取并释放 native owned string result。"""

        ...


class _LLJITProbeModule(Protocol):
    """声明 native IRBuilder 探针使用的 LLJIT 顶层接口。"""

    def cy_ir_builder_probe(self) -> str:
        """运行 native IRBuilder probe。"""

        ...


class _LLJITErrorModule(Protocol):
    """声明 LLJIT 错误模块在可选外部边界上的最小接口。"""

    LLJITError: type[Exception]


@dataclass(frozen=True, slots=True)
class LLJITNativeBindings:
    """保存一组经过精确白名单选择的 LLJIT native 绑定。"""

    functions: Mapping[str, NativeCall]
    error_message_decoder: Callable[[object], str]
    string_result_decoder: Callable[[object], str]

    def function(self, symbol: str) -> NativeCall:
        """返回白名单中的已绑定 C ABI 函数。

        Args:
            symbol: 已在创建 adapter 时登记的 C ABI 符号。

        Returns:
            保留 loader 已配置 ``argtypes`` 与 ``restype`` 的 ctypes 函数。

        Raises:
            KeyError: 符号不属于创建 adapter 时提供的固定集合。
        """

        return self.functions[symbol]

    def take_error_message(self, error: object) -> str:
        """读取并销毁 LLJIT native error。"""

        return self.error_message_decoder(error)

    def take_string_result(self, result: object) -> str:
        """读取并销毁 LLJIT native owned string result。"""

        return self.string_result_decoder(result)


def _is_usable_lljit_package(module: ModuleType) -> bool:
    try:
        _ = module.__version__
    except AttributeError:
        return False
    return True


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
    """清除可能来自 site-packages 的整组旧 LLJIT 模块。"""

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


def lljit_backend_error_types() -> tuple[type[Exception], ...]:
    """返回 native LLJIT backend 的统一错误基类（缺失时为空）。"""

    try:
        error_module = cast(
            _LLJITErrorModule,
            cast(object, importlib.import_module("lljit.errors")),
        )
    except (ImportError, OSError):
        return ()
    return (error_module.LLJITError,)


def load_lljit_native_bindings(symbols: Iterable[str]) -> LLJITNativeBindings:
    """加载一组固定的 LLJIT native C ABI 绑定。

    这里是 Cy 唯一依赖 ``lljit._loader`` 的适配边界。调用方只能取得显式传入的
    符号，且复用 loader 已配置签名的函数对象，不通过动态属性回退猜测 capability。

    Args:
        symbols: 调用方拥有的完整 C ABI 符号白名单。

    Returns:
        带错误与字符串所有权解码器的只读绑定集合。
    """

    _ = load_lljit()
    # LLJIT 顶层 facade 不公开底层 ctypes 绑定；该局部导入把私有包边界限制在
    # 单一 adapter 中，codegen provider 不再直接依赖 lljit 的私有模块。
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
    """运行 LLJIT 顶层公开的 Cy native IRBuilder 探针。"""

    module = cast(_LLJITProbeModule, cast(object, load_lljit()))
    return module.cy_ir_builder_probe()
