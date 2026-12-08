"""在覆盖旧存储前暂存带所有权的赋值右值。"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "OwnedAssignmentStagingHost",
    "replace_throwing_owned_value",
    "staged_owned_assignment",
]


class OwnedAssignmentStagingHost(Protocol):
    """声明右值暂存所需的 MIR 和 cleanup 协作能力。"""

    @property
    def _current_func(self) -> MirFunction: ...

    @property
    def _current_block(self) -> MirBasicBlock: ...

    @property
    def _cleanup_vars(self) -> list[CleanupEntry]: ...

    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _type_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _owned_cleanup_may_unwind(
        self, typ: HirType, visiting: set[str] | None = None
    ) -> bool: ...
    def _tuple_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _variant_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _copy_callable_storage_abi(self, target: MirVar, source: MirVar) -> None: ...
    def _class_name_from_type(self, typ: HirType | None) -> str | None: ...
    def _class_fields_have_cleanup_effect(
        self, class_name: str, visiting: set[str] | None = None
    ) -> bool: ...
    def _register_initialized_class_cleanup(
        self,
        variable_name: str,
        class_name: str,
        *,
        initialized: bool = True,
    ) -> None: ...
    def _register_owned_container(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _register_owned_array(self, name: str, value_type: HirType | None) -> None: ...
    def _register_owned_tuple(self, name: str, value_type: HirType | None) -> None: ...
    def _register_owned_variant(
        self, name: str, value_type: HirType | None, *, initialized: bool = True
    ) -> None: ...
    def _register_owned_callable(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _register_owned_iterator(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _emit_dynamic_cleanup_deactivate_for_alloc(self, alloc: MirVar) -> None: ...


_HEAP_ITERATOR_NAMES: frozenset[str] = frozenset({
    "list.iterator",
    "dict.iterator",
    "set.iterator",
    "dict.values.iterator",
    "dict.items.iterator",
})


def _is_heap_iterator_type(typ: HirType | None) -> bool:
    """判断类型是否为需要共享引用计数管理的堆分配迭代器。"""

    return isinstance(typ, HirUnresolvedType) and typ.name in _HEAP_ITERATOR_NAMES


def replace_throwing_owned_value(
    host: OwnedAssignmentStagingHost,
    address: MirVar,
    value: MirVar,
    target_type: HirType | None,
) -> MirVar | None:
    """先安装新值，并将旧 owned 值转移到待析构的独立槽。

    Args:
        host: 提供当前 MIR 与所有权分析的 lowering 宿主。
        address: 将被覆盖的 owned 存储地址。
        value: 已经取得所有权的赋值右值。
        target_type: 目标值的已解析类型。

    Returns:
        需要清理的旧值槽；无需事务式替换时返回 ``None``。
    """
    target_type = host._canonical_type(target_type)  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
    if target_type is None:
        return None
    if isinstance(target_type, HirListType):
        kind = "list"
    elif isinstance(target_type, HirDictType):
        kind = "dict"
    elif isinstance(target_type, HirSetType):
        kind = "set"
    elif isinstance(target_type, HirTupleType) and host._tuple_needs_cleanup(target_type):  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主
        kind = "tuple"
    elif isinstance(target_type, HirArrayType) and host._type_needs_cleanup(target_type):  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主
        kind = "array"
    elif (
        target_type is not None
        and is_variant_family_type(target_type)
        and host._variant_needs_cleanup(target_type)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主
    ):
        kind = "variant"
    elif _is_heap_iterator_type(target_type):
        kind = "iterator"
    else:
        class_name = host._class_name_from_type(target_type)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主
        if class_name is None or not host._class_fields_have_cleanup_effect(class_name):  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主
            return None
        kind = "class"
    if not host._owned_cleanup_may_unwind(target_type):  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
        return None
    function = host._current_func  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
    block = host._current_block  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
    retired = function.new_var("retired_owner")
    retired.type = target_type
    host._copy_callable_storage_abi(retired, address)  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
    entry = function.entry_block or block
    entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=retired))
    old = function.new_var("retired_owner_value")
    old.type = target_type
    if kind == "tuple":
        old.mark_tuple_environment_owned()
    else:
        old.mark_cleanup_resource_owned(kind)
    block.instructions.extend(
        [
            MirInstr(
                opcode=Opcode.LOAD, dest=old, lhs=MirOperand(kind="var", value=address)
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=old),
                rhs=MirOperand(kind="var", value=retired),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=address),
            ),
        ]
    )
    return retired


@contextmanager
def staged_owned_assignment(
    host: OwnedAssignmentStagingHost,
    value: MirVar,
    target_type: HirType | None,
) -> Generator[MirVar, None, None]:
    """先取得右值的所有权，再允许调用方清理并覆盖目标。

    Args:
        host: 持有当前 MIR 块与词法 cleanup 栈的 lowering 宿主。
        value: 已求值的赋值右侧。
        target_type: 目标存储的已解析类型；空值表示无需暂存。

    Yields:
        可安全写入目标的右值。暂存项在覆盖期间参与异常 cleanup，
        正常写入后由目标接管其所有权。
    """

    value_type = host._canonical_type(target_type)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    class_name = host._class_name_from_type(value_type)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    is_owned_class = (
        class_name is not None
        and host._class_fields_have_cleanup_effect(class_name)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    )
    is_heap_iterator = _is_heap_iterator_type(value_type)
    supported = (
        is_owned_class
        or is_heap_iterator
        or isinstance(
            value_type,
            (HirListType, HirDictType, HirSetType, HirTupleType, HirArrayType, HirFuncType),
        )
        or (value_type is not None and is_variant_family_type(value_type))
    )
    if not supported:
        yield value
        return
    if (
        isinstance(value_type, HirTupleType)
        and not host._tuple_needs_cleanup(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            value_type
        )
    ):
        yield value
        return
    if (
        isinstance(value_type, HirArrayType)
        and not host._type_needs_cleanup(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            value_type
        )
    ):
        yield value
        return
    if (
        value_type is not None
        and is_variant_family_type(value_type)
        and not host._variant_needs_cleanup(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            value_type
        )
    ):
        yield value
        return
    if value_type is None:
        raise TypeError("owned assignment staging requires a resolved type")

    function = host._current_func  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    slot = function.new_var("assignment_staging")
    slot.type = value_type
    host._copy_callable_storage_abi(slot, value)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    entry = function.entry_block or (
        host._current_block  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    )
    entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=slot))
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=slot),
        )
    )

    cleanup_vars = host._cleanup_vars  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    cleanup_start = len(cleanup_vars)
    if is_owned_class and class_name is not None:
        host._register_initialized_class_cleanup(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            slot.name, class_name
        )
    elif is_heap_iterator:
        host._register_owned_iterator(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            slot.name, value_type
        )
    else:
        host._register_owned_container(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            slot.name, value_type
        )
        host._register_owned_array(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            slot.name, value_type
        )
        host._register_owned_tuple(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            slot.name, value_type
        )
        host._register_owned_variant(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            slot.name, value_type
        )
        host._register_owned_callable(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            slot.name, value_type
        )
    if len(cleanup_vars) != cleanup_start + 1:
        raise RuntimeError("owned assignment staging must register exactly one cleanup")

    staged = function.new_var("assignment_value")
    staged.type = value_type
    host._copy_callable_storage_abi(staged, slot)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
    if is_owned_class:
        staged.mark_cleanup_resource_owned("class")
    elif is_heap_iterator:
        staged.mark_cleanup_resource_owned("iterator")
    elif isinstance(value_type, HirFuncType):
        staged.mark_callable_environment_owned()
    elif isinstance(value_type, HirTupleType):
        staged.mark_tuple_environment_owned()
    elif isinstance(value_type, HirListType):
        staged.mark_cleanup_resource_owned("list")
    elif isinstance(value_type, HirDictType):
        staged.mark_cleanup_resource_owned("dict")
    elif isinstance(value_type, HirSetType):
        staged.mark_cleanup_resource_owned("set")
    elif isinstance(value_type, HirArrayType):
        staged.mark_cleanup_resource_owned("array")
    else:
        staged.mark_cleanup_resource_owned("variant")
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
        MirInstr(
            opcode=Opcode.LOAD,
            dest=staged,
            lhs=MirOperand(kind="var", value=slot),
        )
    )
    try:
        yield staged
    finally:
        if (
            len(cleanup_vars) != cleanup_start + 1
            or cleanup_vars[-1].variable_name != slot.name
        ):
            raise RuntimeError(
                "owned assignment staging cleanup stack changed unexpectedly"
            )
        if host._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
            host._emit_dynamic_cleanup_deactivate_for_alloc(slot)  # pyright: ignore[reportPrivateUsage]  # 窄赋值宿主契约
        _ = cleanup_vars.pop()
