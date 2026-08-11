"""Native IR provider 的句柄、错误与 capability 探针基础模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from cyc.lljit_loader import load_lljit

__all__: list[str] = [
    "NativeIRCatchClause",
    "NativeIRHandle",
    "NativeIRMetadataUnavailableError",
    "NativeIRProviderNotImplementedError",
    "UNKNOWN_CONSTANT_VALUE",
    "native_ir_builder_probe_report",
]


UNKNOWN_CONSTANT_VALUE: object = object()


class NativeIRProviderNotImplementedError(NotImplementedError):
    """表示 native provider 尚不支持请求的值构造。"""


class NativeIRMetadataUnavailableError(LookupError):
    """表示有效 native handle 没有请求的可选类型 metadata。"""


class _NativeIRHandleOwner(Protocol):
    """声明 handle 反向调用 provider 时使用的最小契约。"""

    def _value_name(self, value: NativeIRHandle) -> str: ...

    def _value_set_name(self, value: NativeIRHandle, name: str) -> None: ...

    def _function_is_declaration(self, value: NativeIRHandle) -> bool: ...

    def _value_type(self, value: NativeIRHandle) -> NativeIRHandle: ...

    def _type_int_width(self, typ: NativeIRHandle) -> int: ...

    def _type_pointee_type(self, typ: NativeIRHandle) -> NativeIRHandle: ...

    def _type_elements(self, typ: NativeIRHandle) -> tuple[NativeIRHandle, ...]: ...

    def _phi_add_incoming(
        self,
        phi: NativeIRHandle,
        value: NativeIRHandle,
        block: NativeIRHandle,
    ) -> None: ...

    def _landingpad_add_clause(
        self,
        landingpad: NativeIRHandle,
        clause: NativeIRCatchClause,
    ) -> None: ...

    def _switch_add_case(
        self,
        switch: NativeIRHandle,
        value: NativeIRHandle,
        block: NativeIRHandle,
    ) -> None: ...

    def builder_add(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_sub(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_mul(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_fadd(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_fsub(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_fmul(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_fdiv(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_sdiv(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_udiv(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_srem(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_urem(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_and_(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_or_(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_xor(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_shl(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_lshr(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_ashr(
        self,
        builder: NativeIRHandle,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...

    def builder_not_(
        self,
        builder: NativeIRHandle,
        value: NativeIRHandle,
        name: str = "",
    ) -> NativeIRHandle: ...


@dataclass(frozen=True)
class NativeIRCatchClause:
    """保存 landingpad catch clause 的 native value。"""

    value: NativeIRHandle


@dataclass(eq=False)
class NativeIRHandle:
    """封装由同一 native provider context 拥有的 opaque IR handle。"""

    ptr: int
    kind: str
    class_names: tuple[str, ...] = ()
    owner: _NativeIRHandleOwner | None = field(default=None, repr=False, compare=False)
    supports_add_incoming: bool = False
    supports_add_clause: bool = False
    supports_add_case: bool = False
    constant: object = field(default=UNKNOWN_CONSTANT_VALUE, repr=False, compare=False)

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, NativeIRHandle)
            and self.kind == other.kind
            and self.ptr == other.ptr
        )

    def __hash__(self) -> int:
        return hash((self.kind, self.ptr))

    @property
    def name(self) -> str:
        """返回 native value 名称。"""

        return self._require_owner()._value_name(self)

    @name.setter
    def name(self, value: str) -> None:
        self._require_owner()._value_set_name(self, value)

    @property
    def is_declaration(self) -> bool:
        """返回 handle 是否为函数声明。"""

        return self._require_owner()._function_is_declaration(self)

    @property
    def type(self) -> NativeIRHandle:
        """返回 value 的 native 类型 handle。"""

        return self._require_owner()._value_type(self)

    @property
    def width(self) -> int:
        """返回整数类型位宽。"""

        return self._require_owner()._type_int_width(self)

    @property
    def pointee(self) -> NativeIRHandle:
        """返回 pointer 的 Cy producer pointee metadata。"""

        try:
            return self._require_owner()._type_pointee_type(self)
        except NativeIRMetadataUnavailableError as error:
            raise AttributeError("native Cy IR type does not carry pointee metadata") from error

    @property
    def elements(self) -> tuple[NativeIRHandle, ...]:
        """返回 aggregate 类型的元素 metadata。"""

        try:
            return self._require_owner()._type_elements(self)
        except NativeIRMetadataUnavailableError as error:
            raise AttributeError("native Cy IR type does not have elements") from error

    @property
    def element(self) -> NativeIRHandle:
        """返回 array 类型的元素 metadata。"""

        elements = self.elements
        if not elements:
            raise AttributeError("native Cy IR type does not have an element type")
        return elements[0]

    @property
    def count(self) -> int:
        """返回 aggregate 类型的元素数量。"""

        return len(self.elements)

    def add(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成整数加法。"""

        return self._require_owner().builder_add(self, lhs, rhs, name=name)

    def sub(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成整数减法。"""

        return self._require_owner().builder_sub(self, lhs, rhs, name=name)

    def mul(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成整数乘法。"""

        return self._require_owner().builder_mul(self, lhs, rhs, name=name)

    def fadd(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成浮点加法。"""

        return self._require_owner().builder_fadd(self, lhs, rhs, name=name)

    def fsub(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成浮点减法。"""

        return self._require_owner().builder_fsub(self, lhs, rhs, name=name)

    def fmul(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成浮点乘法。"""

        return self._require_owner().builder_fmul(self, lhs, rhs, name=name)

    def fdiv(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成浮点除法。"""

        return self._require_owner().builder_fdiv(self, lhs, rhs, name=name)

    def sdiv(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成有符号整数除法。"""

        return self._require_owner().builder_sdiv(self, lhs, rhs, name=name)

    def udiv(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成无符号整数除法。"""

        return self._require_owner().builder_udiv(self, lhs, rhs, name=name)

    def srem(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成有符号整数余数。"""

        return self._require_owner().builder_srem(self, lhs, rhs, name=name)

    def urem(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成无符号整数余数。"""

        return self._require_owner().builder_urem(self, lhs, rhs, name=name)

    def and_(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成按位与。"""

        return self._require_owner().builder_and_(self, lhs, rhs, name=name)

    def or_(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成按位或。"""

        return self._require_owner().builder_or_(self, lhs, rhs, name=name)

    def xor(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成按位异或。"""

        return self._require_owner().builder_xor(self, lhs, rhs, name=name)

    def shl(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成左移。"""

        return self._require_owner().builder_shl(self, lhs, rhs, name=name)

    def lshr(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成逻辑右移。"""

        return self._require_owner().builder_lshr(self, lhs, rhs, name=name)

    def ashr(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成算术右移。"""

        return self._require_owner().builder_ashr(self, lhs, rhs, name=name)

    def not_(
        self,
        value: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """在当前 builder 上生成按位取反。"""

        return self._require_owner().builder_not_(self, value, name=name)

    def add_incoming(self, value: NativeIRHandle, block: NativeIRHandle) -> None:
        """向 PHI handle 添加 incoming edge。"""

        if not self.supports_add_incoming:
            raise AttributeError("native Cy IR handle does not support add_incoming")
        self._require_owner()._phi_add_incoming(self, value, block)

    def add_clause(self, clause: NativeIRCatchClause) -> None:
        """向 landingpad handle 添加 catch clause。"""

        if not self.supports_add_clause:
            raise AttributeError("native Cy IR handle does not support add_clause")
        self._require_owner()._landingpad_add_clause(self, clause)

    def add_case(self, value: NativeIRHandle, block: NativeIRHandle) -> None:
        """向 switch handle 添加 case。"""

        if not self.supports_add_case:
            raise AttributeError("native Cy IR handle does not support add_case")
        self._require_owner()._switch_add_case(self, value, block)

    def _require_owner(self) -> _NativeIRHandleOwner:
        owner = self.owner
        if owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        return owner


def native_ir_builder_probe_report() -> dict[str, object]:
    """返回 native LLVM C++ IRBuilder 的最小 capability 报告。"""

    try:
        lljit = load_lljit()
        probe_ir = lljit.cy_ir_builder_probe()
    except Exception as error:  # pragma: no cover - native loader 错误依赖平台环境。
        return {
            "available": False,
            "ok": False,
            "message": f"{type(error).__name__}: {error}",
        }
    return {
        "available": True,
        "ok": "define i64 @main()" in probe_ir and "ret i64 42" in probe_ir,
        "message": "native C++ LLVM IRBuilder probe succeeded",
        "module_ir_bytes": len(probe_ir.encode("utf-8")),
    }
