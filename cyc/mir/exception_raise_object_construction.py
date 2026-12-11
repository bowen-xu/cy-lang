"""Responsibility slice 4 of raise_construction for exception lowering."""

from __future__ import annotations

from dataclasses import replace

from cyc.mir.exception_lowering_host import ExceptionLoweringHost

__all__: list[str] = ["ExceptionRaiseObjectConstructionMixin"]

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.features.exceptions.contract import exception_object_value_type
from cyc.hir.nodes import (
    HirCall,
    HirFunction,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.exception_abi import (
    ExceptionObjectSlots,
    exception_object_slots,
    exception_object_values,
)
from cyc.mir.exception_lowering_mode import ExceptionLoweringMode
from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class ExceptionRaiseObjectConstructionMixin:
    """Encapsulate zero-cost EH behavior related to raise_construction."""

    def _zero_cost_builtin_raise_supported_before_catch_cleanup(
        self: ExceptionLoweringHost,
        stmt: HirRaise,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in BUILTIN_EXCEPTIONS or expr.kwargs:
            return False
        if not expr.args:
            return True
        if len(expr.args) != 1:
            return False
        message_expr = expr.args[0]
        if self._expr_uses_dynamic_exception_abi_call(
            message_expr,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        current_func = current_func or self._current_hir_func
        if (
            current_func is not None
            and self._expr_calls_explicit_exception_abi_function(
                message_expr,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        ):
            return False
        for node in self._walk_expressions(message_expr):
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                return False
            for target in targets:
                if self._call_target_uses_unbridgeable_explicit_exception_abi(
                    node, target
                ):
                    return False
        return True

    def _build_zero_cost_builtin_cold_throw_helper_function(
        self: ExceptionLoweringHost,
        helper_name: str,
        exception_name: str,
        message_key: tuple[str, str | None],
    ) -> MirFunction:
        previous_state = self.capture_function_execution_state()

        mf = MirFunction(
            name=helper_name,
            return_type=None,
            is_synthetic_helper=True,
        )
        mf.exception_lowering_mode = ExceptionLoweringMode.ZERO_COST
        mf.attributes.update({"cold", "noreturn"})
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self.apply_function_execution_state(
            replace(
                previous_state,
                current_function=mf,
                current_block=entry,
                variables={},
                cleanup_entries=[],
            )
        )

        obj = MirVar(name="%throw_exc_obj", type=exception_object_value_type())
        mf.locals.append(obj)
        entry.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=obj))
        slots = exception_object_slots(obj)
        self._bind_exception_object_field_slots(obj, slots)
        self._store_active_exception_object(
            slots,
            exception_object_values(
                type_id=self._exception_type_id(exception_name),
                message=self._zero_cost_builtin_throw_helper_message(message_key),
                payload=None,
                payload_class_name=None,
            ),
        )
        entry.terminator = MirInstr(
            opcode=Opcode.THROW,
            lhs=MirOperand(kind="var", value=obj),
        )

        self.apply_function_execution_state(previous_state)
        return mf

    def _zero_cost_builtin_throw_helper_message(
        self: ExceptionLoweringHost, message_key: tuple[str, str | None]
    ) -> MirVar | None:
        kind, value = message_key
        if kind == "none":
            return None
        if kind != "literal" or value is None:
            raise NotImplementedError(
                "cold builtin throw helper currently supports only literal messages"
            )
        literal = HirLiteral(value=value, kind="str")
        literal.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
        message, _ = self._lower_expr(literal)
        return message

    def _build_zero_cost_raise_object(
        self: ExceptionLoweringHost,
        stmt: HirRaise,
        *,
        prelowered_user_exception_args: list[MirVar] | None = None,
        prelowered_builtin_message: MirVar | None = None,
    ) -> ExceptionObjectSlots | None:
        if self._is_user_exception_object_raise(stmt):
            return self._build_zero_cost_user_exception_object_raise_object(stmt)
        if self._is_user_exception_raise(stmt):
            return self._build_zero_cost_user_exception_object(
                stmt,
                prelowered_args=prelowered_user_exception_args,
            )
        return self._build_zero_cost_builtin_exception_object(
            stmt,
            prelowered_message=prelowered_builtin_message,
        )

    def _build_zero_cost_user_exception_object_raise_object(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> ExceptionObjectSlots:
        class_name, payload = self._lower_zero_cost_user_exception_object_payload(stmt)
        return self._build_zero_cost_exception_object_from_values(
            exception_object_values(
                type_id=self._type_id(HirUnresolvedType(name=class_name)),
                message=None,
                payload=payload,
                payload_class_name=class_name,
            ),
            "throw_user_obj_exc",
        )

    def _lower_zero_cost_user_exception_object_payload(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> tuple[str, MirVar]:
        class_name = stmt.raise_metadata.object_class_name
        mode = stmt.raise_metadata.object_mode
        if class_name is None or mode is None:
            raise TypeError("user exception object raise is missing lowering metadata")
        expression = stmt.expr
        if expression is None:
            raise TypeError("user exception object raise requires an expression")
        if mode == "ref":
            obj, _ = self._lower_expr(expression)
        else:
            obj = self._current_func.new_var("exception_obj")
            obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
            source = (
                self._raise_cref_value_source(stmt)
                if mode == "cref"
                else self._raise_value_source(stmt)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.NEW_OBJECT,
                    dest=obj,
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "class_name": class_name,
                            "copy_from": source,
                            "ctor": None,
                        },
                    ),
                )
            )
        payload = self._current_func.new_var("exception_payload")
        payload.type = HirUrefType()
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.BITCAST,
                dest=payload,
                lhs=MirOperand(kind="var", value=obj),
                rhs=MirOperand(kind="type", value=HirUrefType()),
            )
        )
        return class_name, payload

    def _build_zero_cost_user_exception_object(
        self: ExceptionLoweringHost,
        stmt: HirRaise,
        *,
        prelowered_args: list[MirVar] | None = None,
    ) -> ExceptionObjectSlots:
        class_name, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
        args = prelowered_args
        if args is None:
            args = self._lower_constructor_arg_exprs(ctor, ctor_call)
        obj_ref = self._current_func.new_var("exception_obj")
        obj_ref.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.NEW_OBJECT,
                dest=obj_ref,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "class_name": class_name,
                        "skip_ctor": True,
                    },
                ),
            )
        )
        needs_ctor_cleanup = ctor is not None and (
            self._active_zero_cost_unwind_label() is not None
            or self._function_exception_effect_summary(
                ctor,
                set(),
            ).may_unwind
        )
        cleanup_landing = (
            self._build_zero_cost_payload_ctor_cleanup_landing(
                obj_ref,
                class_name,
                initialized_fields=[],
            )
            if needs_ctor_cleanup
            else None
        )
        self._emit_constructor_call(
            class_name=class_name,
            self_var=obj_ref,
            ctor=ctor,
            args=args,
            unwind_label=cleanup_landing.label if cleanup_landing is not None else None,
        )
        payload = self._current_func.new_var("exception_payload")
        payload.type = HirUrefType()
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.BITCAST,
                dest=payload,
                lhs=MirOperand(kind="var", value=obj_ref),
                rhs=MirOperand(kind="type", value=HirUrefType()),
            )
        )

        thrown_object = self._build_zero_cost_exception_object_from_values(
            exception_object_values(
                type_id=self._type_id(HirUnresolvedType(name=class_name)),
                message=None,
                payload=payload,
                payload_class_name=class_name,
            ),
            "throw_user_exc",
        )
        return thrown_object
