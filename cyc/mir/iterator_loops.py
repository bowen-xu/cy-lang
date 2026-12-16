"""MIR lowering for class iterator protocol for-loops."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.call_resolution import lookup_method_overloads
from cyc.hir.class_layout import ordered_class_field_types
from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirConstType,
    HirCrefLoadExpr,
    HirDictType,
    HirExpression,
    HirFor,
    HirFunction,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirPtrType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import (
    clean_callable_storage_abi_for_type,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.eh import (
    MirEndCatchInstr,
    MirRethrowTerminator,
    build_iterator_next_eh_layout,
)
from cyc.mir.exception_context import CleanVrefInvokeMixin
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.exception_lowering_host import ExceptionLoweringHost
else:

    class ExceptionLoweringHost:
        """Runtime no-op host; static contract takes effect only during type checking."""

__all__: list[str] = ["IteratorLoopLoweringMixin"]


if TYPE_CHECKING:

    class _IteratorLoopHost(ExceptionLoweringHost, Protocol):
        """Declare loop/EH capabilities consumed by the iterator protocol fragment."""

        @property
        @override
        def _current_func(self) -> MirFunction: ...
        @_current_func.setter
        def _current_func(self, value: MirFunction) -> None: ...
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        @override
        def _class_fields(self) -> dict[str, dict[str, int]]: ...
        @_class_fields.setter
        def _class_fields(self, value: dict[str, dict[str, int]]) -> None: ...

        def _loop_value_target_specs(
            self,
            targets: list[str],
            value_type: HirType,
            error_message: str,
        ) -> list[tuple[str, HirType, str]]: ...
        def _resolved_iterator_methods(self, stmt: HirFor) -> tuple[HirFunction, HirFunction]: ...
        def _lower_iterator_object(
            self, iterable_expr: HirExpression, iter_method: HirFunction
        ) -> MirVar: ...
        def _lower_iterator_receiver(self, iterable_expr: HirExpression) -> MirVar: ...
        def _is_class_value_type(self, typ: HirType | None) -> bool: ...
        def _lower_iterator_loop(
            self,
            stmt: HirFor,
            iter_obj: MirVar,
            next_method: HirFunction,
            target_specs: list[tuple[str, HirType, str]],
        ) -> None: ...
        def _reject_unsupported_iterator_protocol_helper(
            self, method: HirFunction, role: str
        ) -> None: ...
        def _iterator_next_uses_zero_cost(
            self, iter_obj: MirVar, next_method: HirFunction
        ) -> bool: ...
        def _emit_zero_cost_iterator_next(
            self,
            iter_obj: MirVar,
            next_method: HirFunction,
            value_var: MirVar,
            body_block: MirBasicBlock,
            merge_block: MirBasicBlock,
        ) -> None: ...
        def _emit_zero_cost_iterator_next_call(
            self,
            iter_obj: MirVar,
            next_method: HirFunction,
            value_var: MirVar,
            *,
            unwind_label: str,
        ) -> None: ...
        def _emit_zero_cost_vref_iterator_next_call(
            self,
            iter_obj: MirVar,
            next_method: HirFunction,
            value_var: MirVar,
            *,
            unwind_label: str,
        ) -> None: ...
        def _emit_iterator_method_call(
            self,
            obj_var: MirVar,
            method: HirFunction,
            args: list[MirVar],
            result: MirVar,
            *,
            check_after: bool,
        ) -> None: ...
        def _iterator_vref_call_uses_clean_abi(self, method: HirFunction) -> bool: ...
        def _iterator_next_value_type(self, next_method: HirFunction) -> HirType: ...
        def _is_vref_type(self, typ: HirType | None) -> bool: ...
        def _zero_cost_scope_cleanup_rethrow_unwind_label(
            self, unwind_label: str
        ) -> str: ...
        @override
        def _zero_cost_function_needs_cleanup(self) -> bool: ...
        @override
        def _zero_cost_function_cleanup_unwind_label(
            self, *, force: bool = False
        ) -> str | None: ...
        def _mangle_method_name(self, method: HirFunction) -> str: ...
        def _emit_zero_cost_invoke_call(
            self,
            *,
            callee: MirOperand,
            args: list[MirVar],
            dest: MirVar,
            return_type: HirType | None,
            unwind_label: str,
            normal_label_prefix: str = "invoke_normal",
        ) -> MirBasicBlock: ...
        def _emit_clean_vref_method_invoke(
            self,
            obj_var: MirVar,
            method: HirFunction,
            args: list[MirVar],
            result: MirVar,
        ) -> bool: ...
        @override
        def _call_may_unwind_for_function_cleanup(
            self, function: HirFunction | None
        ) -> bool: ...
        def _current_function_can_use_clean_dynamic_dispatch(self) -> bool: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        @override
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        @override
        def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...
        def _store_loop_value_targets(
            self,
            target_specs: list[tuple[str, HirType, str]],
            target_allocs: dict[str, MirVar],
            value: MirVar,
            value_type: HirType,
            *,
            rearm_owned_targets: bool = False,
            rearm_owned_target_names: set[str] | None = None,
        ) -> None: ...
        @override
        def _register_uninitialized_owned_local(
            self,
            name: str,
            value_type: HirType | None,
        ) -> None: ...
        def _apply_iterator_next_opt_callable_abi(
            self,
            var: MirVar,
            value_type: HirType,
        ) -> None: ...
        @override
        def _enter_scope(self) -> None: ...
        @override
        def _leave_scope(self) -> None: ...
        @override
        def _lower_stmt(self, statement: object) -> None: ...

else:

    class _IteratorLoopHost:
        """Empty runtime base class; replaced by the iterator contract during static checking."""


_HEAP_ITERATOR_OR_VIEW_NAMES: frozenset[str] = frozenset(
    {
        "list.iterator",
        "dict.iterator",
        "set.iterator",
        "dict.values",
        "dict.items",
        "dict.values.iterator",
        "dict.items.iterator",
    }
)


def _type_acquires_ownership_on_ptr_init(
    host: _IteratorLoopHost,
    typ: HirType | None,
    visiting: set[str] | None = None,
) -> bool:
    """Return whether ``ptr_init[T]`` acquires new owned resources requiring loop-target cleanup.

    Plain value classes with only scalar fields and ``__del__`` (no ``__assign__`` or managed
    fields) are bitwise copied by ``ptr_init`` without running a constructor or copy hook, so
    destroying the loop binding on every iteration would fire spurious extra destructors.
    """

    canonical = host._canonical_type(typ)
    while isinstance(canonical, HirConstType):
        canonical = host._canonical_type(canonical.inner)
    if canonical is None:
        return False
    if isinstance(canonical, (HirFuncType, HirListType, HirDictType, HirSetType)):
        return True
    if isinstance(canonical, HirArrayType):
        return _type_acquires_ownership_on_ptr_init(host, canonical.inner, visiting)
    if isinstance(canonical, HirTupleType):
        return any(
            _type_acquires_ownership_on_ptr_init(host, elem, visiting)
            for elem in canonical.elements
        )
    if is_variant_family_type(canonical):
        return any(
            _type_acquires_ownership_on_ptr_init(host, member, visiting)
            for member in canonical.members
        )
    if not isinstance(canonical, HirUnresolvedType):
        return False
    if canonical.name in _HEAP_ITERATOR_OR_VIEW_NAMES:
        return True
    classes = host._classes
    cls = classes.get(canonical.name)
    if cls is None:
        return False
    active: set[str] = set() if visiting is None else visiting
    if cls.name in active:
        return False
    next_visiting = active | {cls.name}
    if (
        lookup_method_overloads(cls, "__assign__", classes) is not None
        or "__assign__" in cls.method_definitions
    ):
        return True
    for field_type in ordered_class_field_types(cls, classes).values():
        if _type_acquires_ownership_on_ptr_init(host, field_type, next_visiting):
            return True
    return False


class IteratorLoopLoweringMixin(CleanVrefInvokeMixin):
    """Lower loops using `__iter__`/`__next__` that terminate with StopIteration."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Match parameter name of property setter contract

    def _lower_for_iterator_protocol(
        self: _IteratorLoopHost, stmt: HirFor, _iterable_type: HirType
    ) -> None:
        iter_method, next_method = self._resolved_iterator_methods(stmt)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        iter_obj = self._lower_iterator_object(stmt.iterable, iter_method)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        value_type = self._iterator_next_value_type(next_method)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._lower_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            stmt,
            iter_obj,
            next_method,
            self._loop_value_target_specs(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                stmt.targets,
                value_type,
                "for over iterator protocol expects one target or tuple-arity targets",
            ),
        )
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract

    def _lower_for_enumerate_iterator_protocol(
        self: _IteratorLoopHost, stmt: HirFor, _source_type: HirType
    ) -> None:
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(iterator protocol) expects two targets")
        if not isinstance(stmt.iterable, HirCall) or not stmt.iterable.args:
            raise TypeError("enumerate(iterator protocol) requires a call source")
        iter_method, next_method = self._resolved_iterator_methods(stmt)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        iter_obj = self._lower_iterator_object(stmt.iterable.args[0], iter_method)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        value_type = self._iterator_next_value_type(next_method)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_iterator_loop(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            stmt,
            iter_obj,
            next_method,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract

    def _resolved_iterator_methods(
        self: _IteratorLoopHost,
        stmt: HirFor,
    ) -> tuple[HirFunction, HirFunction]:
        iter_method = stmt.loop_dispatch.iterator_iter_function
        next_method = stmt.loop_dispatch.iterator_next_function
        if not isinstance(iter_method, HirFunction) or not isinstance(
            next_method,
            HirFunction,
        ):
            raise TypeError("iterator protocol loop is missing resolved methods")
        return iter_method, next_method

    def _lower_iterator_object(
        self: _IteratorLoopHost,
        iterable_expr: HirExpression,
        iter_method: HirFunction,
    ) -> MirVar:
        self._reject_unsupported_iterator_protocol_helper(iter_method, "__iter__")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        obj_var = self._lower_iterator_receiver(iterable_expr)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        result = self._current_func.new_var("iter_obj")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        result.type = iter_method.return_type
        self._emit_iterator_method_call(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            obj_var, iter_method, [], result, check_after=True
        )
        ret_type = self._canonical_type(iter_method.return_type)
        if (
            isinstance(ret_type, HirUnresolvedType)
            and ret_type.name in self._class_fields  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            and result.type_hint is None
        ):
            iter_slot = self._current_func.new_var("iter_obj_slot")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            iter_slot.type = ret_type
            iter_slot.type_hint = ret_type.name
            entry = self._current_func.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            entry.instructions.insert(0, MirInstr(opcode=Opcode.ALLOCA, dest=iter_slot))
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=result),
                    rhs=MirOperand(kind="var", value=iter_slot),
                )
            )
            if (
                self._current_block.terminator is None  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                and self._class_has_cleanup_effect(ret_type.name)
            ):
                self._register_initialized_class_cleanup(iter_slot.name, ret_type.name)
            return iter_slot
        return result

    def _lower_iterator_receiver(
        self: _IteratorLoopHost, iterable_expr: HirExpression
    ) -> MirVar:
        if isinstance(iterable_expr, HirCrefLoadExpr) and self._is_class_value_type(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            iterable_expr.resolved_type
        ):
            ref_var, _ = self._lower_expr(iterable_expr.source)
            return ref_var
        obj_var, _ = self._lower_expr(iterable_expr)
        return obj_var

    def _is_class_value_type(self: _IteratorLoopHost, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract

    def _lower_iterator_loop(
        self: _IteratorLoopHost,
        stmt: HirFor,
        iter_obj: MirVar,
        next_method: HirFunction,
        target_specs: list[tuple[str, HirType, str]],
    ) -> None:
        next_opt_candidate = stmt.loop_dispatch.iterator_next_opt_function
        next_opt_method = (
            next_opt_candidate if isinstance(next_opt_candidate, HirFunction) else None
        )
        if next_opt_method is not None:
            self._reject_unsupported_iterator_protocol_helper(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                next_opt_method, "__next_opt__"
            )
        else:
            self._reject_unsupported_iterator_protocol_helper(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                next_method, "__next__"
            )
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        value_type = self._iterator_next_value_type(next_method)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        rearm_owned_target_names: set[str] = set()
        for target_name, target_type, source in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
            if next_opt_method is not None and source != "index":
                self._apply_iterator_next_opt_callable_abi(alloc, target_type)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                if _type_acquires_ownership_on_ptr_init(self, target_type):
                    rearm_owned_target_names.add(target_name)
                    if old_binding is None:
                        self._register_uninitialized_owned_local(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                            target_name, target_type
                        )

        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        idx_alloc = None
        if any(source == "index" for _, _, source in target_specs):
            idx_alloc = mf.new_var("iter_idx_addr")
            idx_alloc.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc)
            )
            zero = self._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=zero),
                    rhs=MirOperand(kind="var", value=idx_alloc),
                )
            )

        out_slot: MirVar | None = None
        if next_opt_method is not None:
            out_slot = mf.new_var("iter_opt_out")
            out_slot.type = value_type
            self._apply_iterator_next_opt_callable_abi(out_slot, value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            entry = mf.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            insert_at = 0
            while insert_at < len(entry.instructions):
                inst = entry.instructions[insert_at]
                if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
                    break
                insert_at += 1
            entry.instructions.insert(
                insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=out_slot)
            )

        loop_block = mf.new_block("for_iter_next")
        body_block = mf.new_block("for_iter_body")
        step_block = mf.new_block("for_iter_step")
        merge_block = mf.new_block("for_iter_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=loop_block.label),
        )

        self._current_block = loop_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        value_var = self._current_func.new_var("iter_next")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        value_var.type = value_type
        if next_opt_method is not None and out_slot is not None:
            self._apply_iterator_next_opt_callable_abi(value_var, value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            out_ptr_type = HirPtrType(inner=value_type)
            out_ptr = mf.new_var("iter_opt_out_ptr")
            out_ptr.type = out_ptr_type
            self._apply_iterator_next_opt_callable_abi(out_ptr, out_ptr_type)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(
                    opcode=Opcode.BITCAST,
                    dest=out_ptr,
                    lhs=MirOperand(kind="var", value=out_slot),
                    rhs=MirOperand(kind="const", value=out_ptr_type),
                )
            )
            has_next = mf.new_var("iter_has_next")
            has_next.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._emit_iterator_method_call(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                iter_obj,
                next_opt_method,
                [out_ptr],
                has_next,
                check_after=True,
            )
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=has_next),
                rhs=MirOperand(
                    kind="const", value=(body_block.label, merge_block.label)
                ),
            )
        elif self._iterator_next_uses_zero_cost(iter_obj, next_method):  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            self._emit_zero_cost_iterator_next(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                iter_obj, next_method, value_var, body_block, merge_block
            )
        else:
            name = next_method.source_name or next_method.name or "__next__"
            raise TypeError(
                f"{name}: unsupported legacy iterator protocol __next__; "
                + "use zero-cost iterator EH layout"
            )

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        if next_opt_method is not None and out_slot is not None:
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=value_var,
                    lhs=MirOperand(kind="var", value=out_slot),
                )
            )
        if idx_alloc is not None:
            idx_val = self._load_int64(idx_alloc, "iter_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            for target_name, _, source in target_specs:
                if source == "index":
                    self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                        MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind="var", value=idx_val),
                            rhs=MirOperand(
                                kind="var", value=target_allocs[target_name]
                            ),
                        )
                    )
        self._store_loop_value_targets(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            target_specs,
            target_allocs,
            value_var,
            value_type,
            rearm_owned_targets=bool(rearm_owned_target_names),
            rearm_owned_target_names=rearm_owned_target_names,
        )
        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        for s in stmt.body:
            self._lower_stmt(s)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=step_block.label),
            )

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        if idx_alloc is not None:
            idx_val = self._load_int64(idx_alloc, "iter_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            one = self._current_func.new_var("one")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            one.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(
                    opcode=Opcode.ADD,
                    dest=one,
                    lhs=MirOperand(kind="const", value=1, type=int64_type),
                    rhs=MirOperand(kind="const", value=0, type=int64_type),
                )
            )
            next_idx = self._current_func.new_var("iter_next_idx")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            next_idx.type = int64_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(
                    opcode=Opcode.ADD,
                    dest=next_idx,
                    lhs=MirOperand(kind="var", value=idx_val),
                    rhs=MirOperand(kind="var", value=one),
                )
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=next_idx),
                    rhs=MirOperand(kind="var", value=idx_alloc),
                )
            )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=loop_block.label),
        )

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        _ = self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract

    def _reject_unsupported_iterator_protocol_helper(
        self: _IteratorLoopHost,
        method: HirFunction,
        role: str,
    ) -> None:
        if not self._function_is_unsupported_exception_abi_boundary(method):
            return
        name = method.source_name or method.name or role
        raise TypeError(
            f"{name}: unsupported zero-cost iterator protocol {role} boundary"
        )

    def _iterator_next_uses_zero_cost(
        self: _IteratorLoopHost,
        iter_obj: MirVar,
        next_method: HirFunction,
    ) -> bool:
        del iter_obj, next_method
        if not self._uses_zero_cost_exceptions():
            return False
        return self._current_function_uses_zero_cost_exception_abi()

    def _emit_zero_cost_iterator_next(
        self: _IteratorLoopHost,
        iter_obj: MirVar,
        next_method: HirFunction,
        value_var: MirVar,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
    ) -> None:
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        layout = build_iterator_next_eh_layout(
            mf,
            name_prefix="for_iter_next_eh",
            stop_type_id=self._exception_type_id("StopIteration"),
        )
        unmatched_unwind = self._active_zero_cost_unwind_label()
        if unmatched_unwind is not None:
            unmatched_unwind = self._zero_cost_scope_cleanup_rethrow_unwind_label(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                unmatched_unwind
            )
        elif self._zero_cost_function_needs_cleanup():  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            unmatched_unwind = self._zero_cost_function_cleanup_unwind_label(force=True)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        with self._zero_cost_eh_region(layout.region):
            self._emit_zero_cost_iterator_next_call(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                iter_obj,
                next_method,
                value_var,
                unwind_label=layout.region.landing_label,
            )
        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=body_block.label),
            )

        self._current_block = layout.stop_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._current_block.instructions.append(MirEndCatchInstr())  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=merge_block.label),
        )

        self._current_block = layout.unmatched_block  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._current_block.terminator = MirRethrowTerminator(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            caught_exception=layout.landing_sequence.caught_exception,
            unwind_label=unmatched_unwind,
        )

    def _emit_zero_cost_iterator_next_call(
        self: _IteratorLoopHost,
        iter_obj: MirVar,
        next_method: HirFunction,
        value_var: MirVar,
        *,
        unwind_label: str,
    ) -> None:
        if self._is_vref_type(cast(HirType | None, iter_obj.type)):  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            self._emit_zero_cost_vref_iterator_next_call(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                iter_obj,
                next_method,
                value_var,
                unwind_label=unwind_label,
            )
            return
        lowered_args = [iter_obj]
        mangled = self._mangle_method_name(next_method)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        _ = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=value_var,
            return_type=cast(HirType | None, value_var.type),
            unwind_label=unwind_label,
        )

    def _emit_zero_cost_vref_iterator_next_call(
        self: _IteratorLoopHost,
        iter_obj: MirVar,
        next_method: HirFunction,
        value_var: MirVar,
        *,
        unwind_label: str,
    ) -> None:
        iter_type = self._canonical_type(cast(HirType | None, iter_obj.type))
        if not isinstance(iter_type, HirVrefType):
            raise TypeError("clean vref iterator call requires a vref receiver")
        target_type = iter_type.inner
        raw_obj = self._current_func.new_var("vref_obj")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        raw_obj.type = HirUrefType()
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=raw_obj,
                lhs=MirOperand(kind="var", value=iter_obj),
                rhs=MirOperand(kind="const", value={"extract_raw_object": True}),
            )
        )
        fn_var = self._current_func.new_var("vref_fn")  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=fn_var,
                lhs=MirOperand(kind="var", value=iter_obj),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "extract_method_ptr": True,
                        "method": next_method,
                        "target_type": target_type,
                        "vref_abi": "clean",
                    },
                ),
            )
        )
        _ = self._emit_zero_cost_invoke_call(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            callee=MirOperand(kind="var", value=fn_var),
            args=[raw_obj],
            dest=value_var,
            return_type=cast(HirType | None, value_var.type),
            unwind_label=unwind_label,
        )

    def _emit_iterator_method_call(
        self: _IteratorLoopHost,
        obj_var: MirVar,
        method: HirFunction,
        args: list[MirVar],
        result: MirVar,
        *,
        check_after: bool,
    ) -> None:
        obj_type = cast(HirType | None, obj_var.type)
        canonical_obj_type = self._canonical_type(obj_type)
        if isinstance(canonical_obj_type, HirVrefType):
            if self._iterator_vref_call_uses_clean_abi(method):  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                if self._emit_clean_vref_method_invoke(obj_var, method, args, result):  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                    return
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
                    MirInstr(
                        opcode=Opcode.VREF_CALL,
                        dest=result,
                        lhs=MirOperand(kind="var", value=obj_var),
                        rhs=MirOperand(
                            kind="const",
                            value={
                                "method": method,
                                "args": args,
                                "target_type": canonical_obj_type.inner,
                                "vref_abi": "clean",
                            },
                        ),
                    )
                )
                return
            name = method.source_name or method.name or "vref iterator method"
            raise TypeError(
                f"{name}: unsupported legacy vref iterator protocol call; use clean vref ABI"
            )

        lowered_args = [obj_var, *args]
        mangled = self._mangle_method_name(method)  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        if (
            not self._current_function_uses_zero_cost_exception_abi()
            and check_after
            and self._function_exception_effect_summary(
                method,
                set(),
            ).may_unwind
        ):
            name = method.source_name or method.name or mangled
            raise TypeError(
                f"{name}: unsupported clean iterator protocol helper in legacy "
                + "exception ABI function"
            )
        _ = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=cast(HirType | None, result.type),
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method),  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
        )

    def _iterator_vref_call_uses_clean_abi(
        self: _IteratorLoopHost, _method: HirFunction
    ) -> bool:
        if not self._current_function_can_use_clean_dynamic_dispatch():  # pyright: ignore[reportPrivateUsage]  # Narrow iterator-loop host contract
            return False
        return self._uses_zero_cost_exceptions()

    def _iterator_next_value_type(
        self: _IteratorLoopHost, next_method: HirFunction
    ) -> HirType:
        raw_type = (
            self._canonical_type(next_method.return_type)
            if next_method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        if raw_type is None:
            raise TypeError("iterator __next__ requires a resolved return type")
        return raw_type

    def _apply_iterator_next_opt_callable_abi(
        self: _IteratorLoopHost,
        var: MirVar,
        value_type: HirType,
    ) -> None:
        abi = clean_callable_storage_abi_for_type(
            value_type,
            canonical_type=self._canonical_type,
            classes=self._classes,
        )
        var.callable_storage_abi = abi
        if abi is None:
            return
        if abi.kind == "ref":
            var.ref_inner_callable_storage_abi = abi.child("ref")
        projected = project_callable_storage_fields_for_abi(abi)
        self._apply_projected_callable_storage_metadata(
            var,
            value_type,
            {**projected, "callable_storage_abi": abi},
        )

    def _is_vref_type(self: _IteratorLoopHost, typ: HirType | None) -> bool:
        from cyc.hir.nodes import HirVrefType

        return isinstance(self._canonical_type(typ), HirVrefType)
