"""Cy CLI 跨命令共享的不可变输入模型。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cyc.profiler import CompilerProfileConfig

__all__: list[str] = ['CommonCompilerOptions', 'DependencySourceArtifacts', 'LinkInputPaths']


@dataclass(frozen=True)
class LinkInputPaths:
    """描述链接阶段接收的依赖 IR、目标文件和 interface ABI 输入。"""

    dependency_ir_paths: tuple[str, ...] = ()
    dependency_object_paths: tuple[str, ...] = ()
    dependency_source_paths: tuple[str, ...] = ()
    discover_dependency_source_imports: bool = False
    interface_abi_ir_paths: tuple[str, ...] = ()

@dataclass(frozen=True)
class DependencySourceArtifacts:
    """保存依赖源码构建产生的 object 与 interface ABI 产物。"""

    object_paths: tuple[str, ...] = ()
    interface_abi_irs: tuple[str, ...] = ()

@dataclass(frozen=True)
class CommonCompilerOptions:
    """保存 CLI 子命令共享的编译、调试、profile 与 TypeFlow 选项。"""

    opt_level: int = 0
    debug_info: bool = False
    profile_config: CompilerProfileConfig | None = None
    link_inputs: LinkInputPaths = LinkInputPaths()
    typeflow_return_gate: str = "off"
