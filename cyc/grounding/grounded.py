"""Grounded symbols and primitive native support bindings."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class GroundedFunctionKind(str, Enum):
    RUNTIME = "runtime"
    INLINE_PRIMITIVE = "inline_primitive"


class InlinePolicy(str, Enum):
    NORMAL = "normal"
    ALWAYS = "always"


class Purity(str, Enum):
    UNKNOWN = "unknown"
    READNONE = "readnone"


@dataclass(frozen=True)
class GroundedFunction:
    """
    所有需要在编译Cy代码时直接使用的C函数都应该使用GroundedFunction进行声明，并且在support目录下提供相应的C实现。
    这些函数可以是对底层系统调用、内存管理、字符串处理等功能的封装，供Cy代码调用。
    编译器在编译过程中会根据需要将这些函数内联到生成的LLVM IR中，以实现对底层功能的访问。
    """

    name: str
    params: tuple[str, ...]
    return_type: str
    c_symbol: str | None = None
    support_source: str = ""
    overloadable: bool = True
    kind: GroundedFunctionKind = GroundedFunctionKind.RUNTIME
    inline_policy: InlinePolicy = InlinePolicy.NORMAL
    purity: Purity = Purity.UNKNOWN

    def __post_init__(self):
        if isinstance(self.params, str):
            object.__setattr__(self, "params", (self.params,))


@dataclass(frozen=True)
class GroundedPrimitiveType:
    """
    基本类型的接口。
    每个基本类型都需要声明其在C中的类型名称，以及其magic functions（如__str__）对应的GroundedFunction名称，
    以便编译器在需要调用这些方法时能够正确地生成调用代码。
    """

    name: str
    c_type: str
    llvm_type: str
    methods: dict[str, tuple[GroundedFunction, ...]] = field(default_factory=dict)
