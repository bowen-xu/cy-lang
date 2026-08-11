"""声明 IR factory capability 共享的显式宿主状态。"""

from __future__ import annotations

from cyc.codegen.ir_factory_provider import IRFactoryProviderMixin

__all__: list[str] = ["IRFactoryCapabilityHost"]


class IRFactoryCapabilityHost(IRFactoryProviderMixin):
    """集中声明 capability 消费的 module 与 builder 状态。"""

    _builder: object | None = None
    _llvm_module: object | None = None
