"""HIR semantic analysis passes.

Reading guide: ``NameResolver`` binds names and overload candidates;
``TypeInferrer`` assigns/checks types and records resolved call metadata;
``ConstEvaluator`` and ``Monomorphizer`` run after enough semantic context is
available. MIR lowering expects these passes to have settled semantics already.
"""

from ..const_eval import ConstEvaluator
from .monomorphize import Monomorphizer
from .name_resolution import NameResolutionError, NameResolver
from .type_inference import TypeInferError, TypeInferrer

__all__ = [
    "ConstEvaluator",
    "Monomorphizer",
    "NameResolutionError",
    "NameResolver",
    "TypeInferError",
    "TypeInferrer",
    "new_name_resolver",
    "new_type_inferrer",
]


def new_name_resolver() -> NameResolver:
    """构造完整的名称解析 root。

    ``NameResolver`` 由多个语义 feature fragment 组合而成；各 fragment
    通过 Protocol/ABC 暴露静态 contract，因此类型检查器无法从单个类声明
    推断运行时组合已经补齐全部抽象方法。该工厂是唯一的 root 构造边界。
    """

    return NameResolver()  # pyright: ignore[reportAbstractUsage] fragment root 提供完整实现


def new_type_inferrer() -> TypeInferrer:
    """构造完整的类型推断 root。

    类型推断 root 与名称解析 root 一样由 feature fragments 组合，必须通过
    显式工厂构造，避免调用方复制静态分析 workaround。
    """

    return TypeInferrer()  # pyright: ignore[reportAbstractUsage] fragment root 提供完整实现
