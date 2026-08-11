"""提供 set container fragments 的 runtime-empty 组合基类。"""

from cyc.codegen.container_runtime_host import ContainerRuntimeHost

__all__: list[str] = ["SetContainerHost"]


class SetContainerHost(ContainerRuntimeHost):
    """承载 set fragments 的静态能力声明，不提供运行时实现。"""
