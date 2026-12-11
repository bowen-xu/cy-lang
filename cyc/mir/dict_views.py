"""MIR lowering helpers for specialized dict view iteration."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, TypeVar, cast, override

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirExpression,
    HirFor,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.dict_view_model import (
    dict_view_iter_type,
    dict_view_key_type,
    dict_view_source_expr,
    dict_view_storage_type,
    dict_view_value_type,
    is_dict_view_type,
)
from cyc.mir.dict_view_values import (
    DictViewValueLoweringHost,
    DictViewValueLoweringMixin,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["DictViewLoweringMixin", "DictViewLoweringOrchestrator"]

_ResultT = TypeVar("_ResultT")


def _invoke_dict_view_kernel(
    method: Callable[..., _ResultT], host: object, *args: object
) -> _ResultT:
    """Invoke the legacy fragment kernel via an explicit callable contract."""

    return method(host, *args)


if TYPE_CHECKING:

    class _DictViewHost(LoweringHost, Protocol):
        """Declare the storage, loop, and metadata capabilities consumed by dict-view fragments."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _loop_stack: list[CleanupLoopInfo]

        def _is_dict_view_type(self, typ: HirType | None) -> bool: ...
        def _lower_dict_view_expr(
            self, expr: HirCall
        ) -> tuple[MirVar, HirUnresolvedType] | None: ...
        def _init_dict_view_storage(
            self,
            expr: HirCall,
            view_var: MirVar,
            view_type: HirType | None = None,
        ) -> None: ...
        def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...
        def _dict_view_target_uses_clean_callable_value(
            self, view_type: HirUnresolvedType, target_type: HirType, source: str
        ) -> bool: ...
        def _dict_view_target_uses_clean_callable_list_value(
            self, view_type: HirUnresolvedType, target_type: HirType, source: str
        ) -> bool: ...
        def _store_iterator_owned_flag(self, slot: MirVar, owned: bool) -> None: ...
        def _iterator_source_is_owned(self, expr: HirExpression) -> bool: ...
        def _dict_view_source_expr(self, expr: HirExpression) -> HirExpression: ...
        def _dict_view_storage_type(self, typ: HirType) -> HirType: ...
        def _dict_view_dict_slot(
            self, view_var: MirVar, view_type: HirUnresolvedType
        ) -> MirVar: ...
        def _dict_view_owned_slot(
            self, view_var: MirVar, view_type: HirUnresolvedType
        ) -> MirVar: ...
        def _load_dict_view_dict(
            self, view_var: MirVar, view_type: HirUnresolvedType
        ) -> MirVar: ...
        def _dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType: ...
        def _dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType: ...
        def _dict_view_iter_type(self, view_type: HirUnresolvedType) -> HirType: ...
        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _lower_dict_view_source(self, expr: HirExpression) -> MirVar: ...
        def _lower_dict_view_index_loop(
            self,
            stmt: HirFor,
            dict_var: MirVar,
            view_type: HirUnresolvedType,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _prepare_dict_view_loop_targets(
            self,
            view_type: HirUnresolvedType,
            target_specs: list[tuple[str, HirType, str]],
            dict_var: MirVar,
        ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]: ...
        def _initialize_dict_view_loop(
            self, dict_var: MirVar, int64_type: HirPrimitiveType
        ) -> tuple[MirVar, MirVar]: ...
        def _create_dict_view_loop_blocks(
            self,
        ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]: ...
        def _emit_dict_view_loop_condition(
            self,
            cond_block: MirBasicBlock,
            body_block: MirBasicBlock,
            merge_block: MirBasicBlock,
            idx_alloc: MirVar,
            len_var: MirVar,
            int64_type: HirPrimitiveType,
        ) -> MirVar: ...
        def _emit_dict_view_loop_body(
            self,
            stmt: HirFor,
            dict_var: MirVar,
            view_type: HirUnresolvedType,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            idx_val: MirVar,
            body_block: MirBasicBlock,
            key_type: HirType,
            value_type: HirType,
            iter_type: HirType,
            step_block: MirBasicBlock,
        ) -> None: ...
        def _lower_dict_view_step(
            self, step_block: MirBasicBlock, idx_alloc: MirVar, cond_label: str
        ) -> None: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(
            self, name: str, old_binding: MirVar | None
        ) -> None: ...
        @override
        def _project_dict_value_callable_metadata(
            self,
            value: MirVar | None,
            storage_abi: CallableStorageAbi | None = None,
        ) -> dict[str, object]: ...
        def _apply_dict_value_callable_metadata(
            self, target: MirVar, value_type: HirType | None, **metadata: object
        ) -> None: ...
        def _lower_dict_view_key(
            self, dict_var: MirVar, key_type: HirType, idx_val: MirVar
        ) -> MirVar: ...
        def _lower_dict_view_value(
            self, dict_var: MirVar, value_type: HirType, idx_val: MirVar
        ) -> MirVar: ...
        def _lower_dict_view_item_tuple(
            self,
            key_var: MirVar,
            value_var: MirVar,
            key_type: HirType,
            value_type: HirType,
            yielded_type: HirType,
        ) -> MirVar: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType,
        ) -> None: ...
        @override
        def _enter_scope(self) -> None: ...
        @override
        def _leave_scope(self) -> None: ...
        @override
        def _lower_stmt(self, statement: object) -> None: ...

else:

    class _DictViewHost:
        """Empty runtime base class; substituted by the dict-view contract during static checking."""


class _DictViewKernel(Protocol):
    """Expose the static entry point of the legacy dict-view fragment as callable members."""

    _is_dict_view_type: Callable[..., object]
    _dict_view_source_expr: Callable[..., object]
    _lower_dict_view_expr: Callable[..., object]
    _init_dict_view_storage: Callable[..., object]
    _lower_dict_view_source: Callable[..., object]
    _dict_view_storage_type: Callable[..., object]
    _dict_view_dict_slot: Callable[..., object]
    _dict_view_owned_slot: Callable[..., object]
    _load_dict_view_dict: Callable[..., object]
    _dict_view_key_type: Callable[..., object]
    _dict_view_value_type: Callable[..., object]
    _dict_view_iter_type: Callable[..., object]
    _lower_for_dict_view: Callable[..., object]
    _lower_for_enumerate_dict_view: Callable[..., object]
    _lower_dict_view_index_loop: Callable[..., object]
    _prepare_dict_view_loop_targets: Callable[..., object]
    _initialize_dict_view_loop: Callable[..., object]
    _create_dict_view_loop_blocks: Callable[..., object]
    _emit_dict_view_loop_condition: Callable[..., object]
    _emit_dict_view_loop_body: Callable[..., object]
    _lower_dict_view_step: Callable[..., object]


class _DictViewValueKernel(Protocol):
    """Expose the static entry point of the dict-view value fragment as callable members."""

    _lower_dict_view_key: Callable[..., object]
    _lower_dict_view_value: Callable[..., object]
    _dict_view_target_uses_clean_callable_value: Callable[..., object]
    _dict_view_target_uses_clean_callable_list_value: Callable[..., object]
    _lower_dict_view_item_tuple: Callable[..., object]


class DictViewLoweringMixin(DictViewValueLoweringMixin):
    """Lower ``dict.values()`` / ``dict.items()`` borrowed views."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Parameter name matching the property setter contract

    def _is_dict_view_type(self: _DictViewHost, typ: HirType | None) -> bool:
        return is_dict_view_type(typ)

    def _dict_view_source_expr(self: _DictViewHost, expr: HirExpression) -> HirExpression:
        return dict_view_source_expr(expr)

    def _lower_dict_view_expr(
        self: _DictViewHost,
        expr: HirCall,
    ) -> tuple[MirVar, HirUnresolvedType] | None:
        view_type = self._canonical_type(expr.resolved_type)
        if not isinstance(view_type, HirUnresolvedType) or not self._is_dict_view_type(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            view_type
        ):
            return None
        view_var = self._current_func.new_var("dict_view")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        view_var.type = self._dict_view_storage_type(view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=view_var)
        )
        self._init_dict_view_storage(expr, view_var, view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        return view_var, view_type

    def _init_dict_view_storage(
        self: _DictViewHost,
        expr: HirCall,
        view_var: MirVar,
        view_type: HirType | None = None,
    ) -> None:
        candidate_type = view_type or self._canonical_type(expr.resolved_type)
        view_type = (
            candidate_type if isinstance(candidate_type, HirUnresolvedType) else None
        )
        if not isinstance(view_type, HirUnresolvedType) or not self._is_dict_view_type(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            view_type
        ):
            raise TypeError(
                f"dict view initializer expected dict view type, got {view_type}"
            )
        source_expr = self._dict_view_source_expr(expr)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        dict_var, _ = self._lower_expr(source_expr)
        self._copy_callable_storage_abi(view_var, dict_var)
        dict_slot = self._dict_view_dict_slot(view_var, view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._copy_callable_storage_abi(dict_slot, dict_var)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(kind="var", value=dict_slot),
            )
        )
        self._store_iterator_owned_flag(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            self._dict_view_owned_slot(view_var, view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            self._iterator_source_is_owned(source_expr),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        )

    def _lower_dict_view_source(self: _DictViewHost, expr: HirExpression) -> MirVar:
        if isinstance(expr, HirCall):
            lowered = self._lower_dict_view_expr(expr)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            if lowered is None:
                raise TypeError("dict view source requires a dict view call")
            view_var, view_type = lowered
            dict_var = self._load_dict_view_dict(view_var, view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            return dict_var
        view_var = self._lower_lvalue_addr(expr)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        view_type = self._canonical_type(expr.resolved_type)
        if not isinstance(view_type, HirUnresolvedType):
            raise TypeError("dict view source requires a resolved view type")
        return self._load_dict_view_dict(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            view_var, view_type
        )

    def _dict_view_storage_type(self: _DictViewHost, typ: HirType | None) -> HirType:
        canonical_type = self._canonical_type(typ)
        if canonical_type is None:
            raise TypeError("dict view storage requires a resolved type")
        return dict_view_storage_type(canonical_type)

    def _dict_view_dict_slot(
        self: _DictViewHost, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        slot = self._current_func.new_var("dict_view_dict_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        slot.type = HirDictType(
            key=self._dict_view_key_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            value=self._dict_view_value_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        )
        self._copy_callable_storage_abi(slot, view_var)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=view_var),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return slot

    def _dict_view_owned_slot(
        self: _DictViewHost, view_var: MirVar, _view_type: HirUnresolvedType
    ) -> MirVar:
        slot = self._current_func.new_var("dict_view_owned_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=view_var),
                rhs=MirOperand(kind="const", value=1),
            )
        )
        return slot

    def _load_dict_view_dict(
        self: _DictViewHost, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        dict_slot = self._dict_view_dict_slot(view_var, view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        dict_var = self._current_func.new_var("dict_view_dict")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        dict_var.type = HirDictType(
            key=self._dict_view_key_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            value=self._dict_view_value_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        )
        self._copy_callable_storage_abi(dict_var, view_var)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=dict_var,
                lhs=MirOperand(kind="var", value=dict_slot),
            )
        )
        return dict_var

    def _dict_view_key_type(self: _DictViewHost, view_type: HirUnresolvedType) -> HirType:
        return dict_view_key_type(view_type)

    def _dict_view_value_type(self: _DictViewHost, view_type: HirUnresolvedType) -> HirType:
        return dict_view_value_type(view_type)

    def _dict_view_iter_type(self: _DictViewHost, view_type: HirUnresolvedType) -> HirType:
        return dict_view_iter_type(view_type)

    def _lower_for_dict_view(
        self: _DictViewHost, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        if view_type.name == "dict.items" and len(stmt.targets) == 2:
            target_specs = [
                (stmt.targets[0], self._dict_view_key_type(view_type), "key"),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                (stmt.targets[1], self._dict_view_value_type(view_type), "dict_value"),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            ]
        else:
            target_specs = self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                stmt.targets,
                self._dict_view_iter_type(view_type),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                f"for over {view_type.name} expects one target or tuple-arity targets",
            )
        dict_var = self._lower_dict_view_source(stmt.iterable)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._lower_dict_view_index_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            stmt,
            dict_var,
            view_type,
            target_specs,
        )

    def _lower_for_enumerate_dict_view(
        self: _DictViewHost, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError(f"enumerate({view_type.name}) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(dict view) requires a call source")
        dict_var = self._lower_dict_view_source(stmt.iterable.args[0])  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_dict_view_index_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            stmt,
            dict_var,
            view_type,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], self._dict_view_iter_type(view_type), "value"),  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            ],
        )

    def _lower_dict_view_index_loop(
        self: _DictViewHost,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        key_type = self._dict_view_key_type(view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        value_type = self._dict_view_value_type(view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        iter_type = self._dict_view_iter_type(view_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract

        old_bindings, target_allocs = self._prepare_dict_view_loop_targets(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            view_type,
            target_specs,
            dict_var,
        )
        len_var, idx_alloc = self._initialize_dict_view_loop(dict_var, int64_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        cond_block, body_block, step_block, merge_block = (
            self._create_dict_view_loop_blocks()  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        )
        idx_val = self._emit_dict_view_loop_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            cond_block,
            body_block,
            merge_block,
            idx_alloc,
            len_var,
            int64_type,
        )
        self._emit_dict_view_loop_body(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            stmt,
            dict_var,
            view_type,
            target_specs,
            target_allocs,
            idx_val,
            body_block,
            key_type,
            value_type,
            iter_type,
            step_block,
        )
        self._lower_dict_view_step(step_block, idx_alloc, cond_block.label)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract

    def _prepare_dict_view_loop_targets(
        self: _DictViewHost,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
        dict_var: MirVar,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        """Bind dict view loop target and propagate callable storage metadata."""

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        dict_callable_storage_abi = dict_var.callable_storage_abi
        value_metadata = self._project_dict_value_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            dict_var, dict_callable_storage_abi
        )
        value_callable_abi = cast(str | None, value_metadata["value_callable_abi"])
        value_list_elem_callable_abi = cast(
            str | None, value_metadata["value_list_elem_callable_abi"]
        )
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            if self._dict_view_target_uses_clean_callable_value(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                view_type, target_type, source
            ):
                alloc.callable_abi = value_callable_abi
            if self._dict_view_target_uses_clean_callable_list_value(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                view_type, target_type, source
            ):
                self._apply_dict_value_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                    alloc,
                    target_type,
                    value_list_elem_callable_abi=value_list_elem_callable_abi,
                )
            if (
                source == "value"
                and view_type.name == "dict.items"
                and isinstance(self._canonical_type(target_type), HirTupleType)
            ):
                alloc.tuple_elem_callable_abis = (None, value_callable_abi)
                alloc.tuple_elem_ref_inner_callable_abis = (
                    None,
                    cast(
                        str | None,
                        value_metadata.get("value_ref_inner_callable_abi"),
                    ),
                )
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        return old_bindings, target_allocs

    def _initialize_dict_view_loop(
        self: _DictViewHost, dict_var: MirVar, int64_type: HirPrimitiveType
    ) -> tuple[MirVar, MirVar]:
        """Emit initialization for dict view length and index address."""

        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        len_var = mf.new_var("dict_view_len")
        len_var.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.DICT_LEN,
                dest=len_var,
                lhs=MirOperand(kind="var", value=dict_var),
            )
        )

        idx_alloc = mf.new_var("dict_view_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc)
        )
        zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        return len_var, idx_alloc

    def _create_dict_view_loop_blocks(
        self: _DictViewHost,
    ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]:
        """Create dict view loop control-flow blocks and emit entry branch."""

        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        cond_block = mf.new_block("for_dict_view_cond")
        body_block = mf.new_block("for_dict_view_body")
        step_block = mf.new_block("for_dict_view_step")
        merge_block = mf.new_block("for_dict_view_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )
        return cond_block, body_block, step_block, merge_block

    def _emit_dict_view_loop_condition(
        self: _DictViewHost,
        cond_block: MirBasicBlock,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
        idx_alloc: MirVar,
        len_var: MirVar,
        int64_type: HirPrimitiveType,
    ) -> MirVar:
        """Emit condition block for dict view index loop and return current index value."""

        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        idx_val = mf.new_var("dict_view_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=idx_val,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        cond_val = mf.new_var("dict_view_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=cond_val,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_val),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )
        return idx_val

    def _emit_dict_view_loop_body(
        self: _DictViewHost,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        idx_val: MirVar,
        body_block: MirBasicBlock,
        key_type: HirType,
        value_type: HirType,
        iter_type: HirType,
        step_block: MirBasicBlock,
    ) -> None:
        """Emit current element binding, loop body, and implicit backedge."""

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=idx_val),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )

        needs_key = view_type.name == "dict.items" or any(
            source == "key" for _, _, source in target_specs
        )
        key_var = (
            self._lower_dict_view_key(dict_var, key_type, idx_val)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            if needs_key
            else None
        )
        value_var = self._lower_dict_view_value(dict_var, value_type, idx_val)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        iter_var = value_var
        if view_type.name == "dict.items":
            if key_var is None:
                raise RuntimeError("dict.items loop requires a lowered key")
            iter_var = self._lower_dict_view_item_tuple(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                key_var, value_var, key_type, value_type, iter_type
            )

        for target_name, _, source in target_specs:
            if source == "key":
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=key_var),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
                continue
            if source == "dict_value":
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=value_var),
                        rhs=MirOperand(kind="var", value=target_allocs[target_name]),
                    )
                )
                continue
        self._store_loop_value_targets(target_specs, target_allocs, iter_var, iter_type)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract

        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        for statement in stmt.body:
            self._lower_stmt(statement)  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

    def _lower_dict_view_step(
        self: _DictViewHost,
        step_block: MirBasicBlock,
        idx_alloc: MirVar,
        cond_label: str,
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        step_idx = self._current_func.new_var("dict_view_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        step_idx.type = int64_type
        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=step_idx,
                lhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        one = self._current_func.new_var("one")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        one.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        next_idx = self._current_func.new_var("dict_view_next_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
        next_idx.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.ADD,
                dest=next_idx,
                lhs=MirOperand(kind="var", value=step_idx),
                rhs=MirOperand(kind="var", value=one),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_idx),
                rhs=MirOperand(kind="var", value=idx_alloc),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow dict-view host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_label),
        )


_DICT_VIEW_KERNEL = cast(_DictViewKernel, cast(object, DictViewLoweringMixin))
_DICT_VIEW_VALUE_KERNEL = cast(
    _DictViewValueKernel, cast(object, DictViewValueLoweringMixin)
)


class DictViewLoweringOrchestrator:
    """Forward the full responsibility closure for dict-view lowering via an explicit host."""

    _host: _DictViewHost

    def __init__(self, host: object) -> None:
        """Store the narrow dict-view host provided by the composition root."""

        self._host = cast(_DictViewHost, host)

    def is_dict_view_type(self, typ: HirType | None) -> bool:
        """Check whether the type is a borrowed dict view."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., bool], _DICT_VIEW_KERNEL._is_dict_view_type),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            typ,
        )

    def dict_view_source_expr(self, expr: HirExpression) -> HirExpression:
        """Extract the canonical source expression of a dict-view."""

        return _invoke_dict_view_kernel(
            cast(
                Callable[..., HirExpression],
                _DICT_VIEW_KERNEL._dict_view_source_expr,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            self._host,
            expr,
        )

    def lower_dict_view_expr(
        self, expr: HirCall
    ) -> tuple[MirVar, HirUnresolvedType] | None:
        """Lower a dict.values/items view construction expression."""

        return _invoke_dict_view_kernel(
            cast(
                Callable[..., tuple[MirVar, HirUnresolvedType] | None],
                _DICT_VIEW_KERNEL._lower_dict_view_expr,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            self._host,
            expr,
        )

    def init_dict_view_storage(
        self,
        expr: HirCall,
        view_var: MirVar,
        view_type: HirType | None = None,
    ) -> None:
        """Initialize the underlying storage of a borrowed dict view."""

        _invoke_dict_view_kernel(
            cast(Callable[..., None], _DICT_VIEW_KERNEL._init_dict_view_storage),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            expr,
            view_var,
            view_type,
        )

    def lower_dict_view_source(self, expr: HirExpression) -> MirVar:
        """Lower a dict-view source to the underlying dict value."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_KERNEL._lower_dict_view_source),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            expr,
        )

    def dict_view_storage_type(self, typ: HirType | None) -> HirType:
        """Return the storage type of a dict-view."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., HirType], _DICT_VIEW_KERNEL._dict_view_storage_type),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            typ,
        )

    def dict_view_dict_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """Return the address of the internal dict slot in the view."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_KERNEL._dict_view_dict_slot),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            view_var,
            view_type,
        )

    def dict_view_owned_slot(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """Return the address of the internal ownership flag in the view."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_KERNEL._dict_view_owned_slot),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            view_var,
            view_type,
        )

    def load_dict_view_dict(
        self, view_var: MirVar, view_type: HirUnresolvedType
    ) -> MirVar:
        """Load the underlying dict value from view storage."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_KERNEL._load_dict_view_dict),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            view_var,
            view_type,
        )

    def dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType:
        """Return the view key type."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., HirType], _DICT_VIEW_KERNEL._dict_view_key_type),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            view_type,
        )

    def dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType:
        """Return the view value type."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., HirType], _DICT_VIEW_KERNEL._dict_view_value_type),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            view_type,
        )

    def dict_view_iter_type(self, view_type: HirUnresolvedType) -> HirType:
        """Return the yielded element type of view iteration."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., HirType], _DICT_VIEW_KERNEL._dict_view_iter_type),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            view_type,
        )

    def lower_for_dict_view(
        self, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        """Lower a for statement iterating directly over a dict view."""

        _invoke_dict_view_kernel(
            cast(Callable[..., None], _DICT_VIEW_KERNEL._lower_for_dict_view),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            stmt,
            view_type,
        )

    def lower_for_enumerate_dict_view(
        self, stmt: HirFor, view_type: HirUnresolvedType
    ) -> None:
        """Lower a for statement over enumerate(dict view)."""

        _invoke_dict_view_kernel(
            cast(
                Callable[..., None],
                _DICT_VIEW_KERNEL._lower_for_enumerate_dict_view,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            self._host,
            stmt,
            view_type,
        )

    def lower_dict_view_index_loop(
        self,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        """Lower an index-based dict-view loop kernel."""

        _invoke_dict_view_kernel(
            cast(
                Callable[..., None],
                _DICT_VIEW_KERNEL._lower_dict_view_index_loop,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            self._host,
            stmt,
            dict_var,
            view_type,
            target_specs,
        )

    def prepare_dict_view_loop_targets(
        self,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
        dict_var: MirVar,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]:
        """Prepare target storage for a dict-view loop."""

        return _invoke_dict_view_kernel(
            cast(
                Callable[..., tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]],
                _DICT_VIEW_KERNEL._prepare_dict_view_loop_targets,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            self._host,
            view_type,
            target_specs,
            dict_var,
        )

    def initialize_dict_view_loop(
        self, dict_var: MirVar, int64_type: HirPrimitiveType
    ) -> tuple[MirVar, MirVar]:
        """Initialize length and index slots for a dict-view loop."""

        return _invoke_dict_view_kernel(
            cast(
                Callable[..., tuple[MirVar, MirVar]],
                _DICT_VIEW_KERNEL._initialize_dict_view_loop,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            self._host,
            dict_var,
            int64_type,
        )

    def create_dict_view_loop_blocks(
        self,
    ) -> tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]:
        """Create condition/body/step/merge blocks for a dict-view loop."""

        return _invoke_dict_view_kernel(
            cast(
                Callable[..., tuple[MirBasicBlock, MirBasicBlock, MirBasicBlock, MirBasicBlock]],
                _DICT_VIEW_KERNEL._create_dict_view_loop_blocks,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            self._host,
        )

    def emit_dict_view_loop_condition(
        self,
        cond_block: MirBasicBlock,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
        idx_alloc: MirVar,
        len_var: MirVar,
        int64_type: HirPrimitiveType,
    ) -> MirVar:
        """Emit bounds check for a dict-view loop."""

        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_KERNEL._emit_dict_view_loop_condition),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            cond_block,
            body_block,
            merge_block,
            idx_alloc,
            len_var,
            int64_type,
        )

    def emit_dict_view_loop_body(
        self,
        stmt: HirFor,
        dict_var: MirVar,
        view_type: HirUnresolvedType,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        idx_val: MirVar,
        body_block: MirBasicBlock,
        key_type: HirType,
        value_type: HirType,
        iter_type: HirType,
        step_block: MirBasicBlock,
    ) -> None:
        """Emit body and cleanup for a dict-view loop."""

        _invoke_dict_view_kernel(
            cast(Callable[..., None], _DICT_VIEW_KERNEL._emit_dict_view_loop_body),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            stmt,
            dict_var,
            view_type,
            target_specs,
            target_allocs,
            idx_val,
            body_block,
            key_type,
            value_type,
            iter_type,
            step_block,
        )

    def lower_dict_view_step(
        self, step_block: MirBasicBlock, idx_alloc: MirVar, cond_label: str
    ) -> None:
        """Emit the index increment edge for a dict-view loop."""

        _invoke_dict_view_kernel(
            cast(Callable[..., None], _DICT_VIEW_KERNEL._lower_dict_view_step),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            self._host,
            step_block,
            idx_alloc,
            cond_label,
        )

    def lower_dict_view_key(
        self, dict_var: MirVar, key_type: HirType, idx_val: MirVar
    ) -> MirVar:
        """Read the key in a dict-view loop."""

        host = cast(DictViewValueLoweringHost, cast(object, self._host))
        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_VALUE_KERNEL._lower_dict_view_key),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            host, dict_var, key_type, idx_val
        )

    def lower_dict_view_value(
        self, dict_var: MirVar, value_type: HirType, idx_val: MirVar
    ) -> MirVar:
        """Read the value in a dict-view loop."""

        host = cast(DictViewValueLoweringHost, cast(object, self._host))
        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_VALUE_KERNEL._lower_dict_view_value),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            host, dict_var, value_type, idx_val
        )

    def dict_view_target_uses_clean_callable_value(
        self, view_type: HirUnresolvedType, target_type: HirType, source: str
    ) -> bool:
        """Determine whether the dict-view value target uses the clean callable ABI."""

        host = cast(DictViewValueLoweringHost, cast(object, self._host))
        return _invoke_dict_view_kernel(
            cast(
                Callable[..., bool],
                _DICT_VIEW_VALUE_KERNEL._dict_view_target_uses_clean_callable_value,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            host, view_type, target_type, source
        )

    def dict_view_target_uses_clean_callable_list_value(
        self, view_type: HirUnresolvedType, target_type: HirType, source: str
    ) -> bool:
        """Determine whether the dict-view list target uses the clean callable ABI."""

        host = cast(DictViewValueLoweringHost, cast(object, self._host))
        return _invoke_dict_view_kernel(
            cast(
                Callable[..., bool],
                _DICT_VIEW_VALUE_KERNEL._dict_view_target_uses_clean_callable_list_value,  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            ),
            host, view_type, target_type, source
        )

    def lower_dict_view_item_tuple(
        self,
        key_var: MirVar,
        value_var: MirVar,
        key_type: HirType,
        value_type: HirType,
        iter_type: HirType,
    ) -> MirVar:
        """Materialize the tuple iteration value of dict.items()."""

        host = cast(DictViewValueLoweringHost, cast(object, self._host))
        return _invoke_dict_view_kernel(
            cast(Callable[..., MirVar], _DICT_VIEW_VALUE_KERNEL._lower_dict_view_item_tuple),  # pyright: ignore[reportPrivateUsage]  # Explicit kernel contract
            host, key_var, value_var, key_type, value_type, iter_type
        )
