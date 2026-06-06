"""MIR lowering helpers for explicit object/array lifetime operations."""

from __future__ import annotations

from cyc.hir.nodes import HirArrayType, HirDel, HirNameRef, HirNewExpr, HirPrimitiveType, HirRefType, PrimitiveKind
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class LifetimeLoweringMixin:
    """Lower ``new`` and ``del`` into lifetime-specific MIR opcodes."""

    def _lower_del(self, stmt: HirDel):
        target_var, _ = self._lower_expr(stmt.target)
        target_type = self._canonical_type(stmt.target.resolved_type)
        if not isinstance(target_type, HirRefType):
            raise TypeError("del target must be ref[T]")

        self._emit_delete(target_var, self._canonical_type(target_type.inner))
        if isinstance(stmt.target, HirNameRef):
            self._clear_deleted_name_slot(stmt.target.name, target_type)

    def _emit_delete(self, target_var, inner_type) -> None:
        if isinstance(inner_type, HirArrayType):
            elem_class_name = self._class_name_from_type(inner_type.inner)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.DELETE_ARRAY,
                lhs=MirOperand(kind="var", value=target_var),
                rhs=MirOperand(kind="const", value={
                    "array_type": inner_type,
                    "elem_class_name": elem_class_name,
                }),
            ))
            return

        class_name = self._class_name_from_type(inner_type)
        if class_name is None:
            raise TypeError("del currently supports only ref[class] and ref[array[T, N]]")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.DELETE_OBJECT,
            lhs=MirOperand(kind="var", value=target_var),
            rhs=MirOperand(kind="const", value={"class_name": class_name}),
        ))

    def _clear_deleted_name_slot(self, name: str, target_type: HirRefType) -> None:
        target_slot = self._var_map.get(name)
        if target_slot is None:
            return
        null_ref = self._current_func.new_var("null_ref")
        null_ref.type = target_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=null_ref,
            lhs=MirOperand(kind="const", value=0, type=target_type),
            rhs=MirOperand(kind="const", value=0, type=target_type),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=null_ref),
            rhs=MirOperand(kind="var", value=target_slot),
        ))

    def _lower_new_expr(self, expr: HirNewExpr):
        target_type = self._canonical_type(expr.target_type)
        if isinstance(target_type, HirArrayType):
            if expr.placement is not None:
                return self._lower_placement_new_array_expr(expr, target_type)
            return self._lower_new_array_expr(expr, target_type)
        if expr.placement is not None:
            return self._lower_placement_new_object_expr(expr)
        return self._lower_new_object_expr(expr)

    def _lower_new_array_expr(self, expr: HirNewExpr, target_type: HirArrayType):
        meta = self._new_array_meta(expr, target_type, owns_storage=True)
        var = self._current_func.new_var("newarray")
        var.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.NEW_ARRAY,
            dest=var,
            rhs=MirOperand(kind="const", value=meta),
        ))
        if meta.get("elem_ctor_exception") is not None:
            self._emit_exception_check_after_call()
        return var, expr.resolved_type

    def _lower_placement_new_array_expr(self, expr: HirNewExpr, target_type: HirArrayType):
        placement_type = self._canonical_type(getattr(expr.placement, "resolved_type", None))
        if isinstance(placement_type, HirRefType):
            place_var, _ = self._lower_expr(expr.placement)
        else:
            place_var = self._lower_lvalue_addr(expr.placement)
        meta = self._new_array_meta(expr, target_type, owns_storage=False)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.PLACEMENT_ARRAY,
            lhs=MirOperand(kind="var", value=place_var),
            rhs=MirOperand(kind="const", value=meta),
        ))
        if meta.get("elem_ctor_exception") is not None:
            self._emit_exception_check_after_call()
        if isinstance(placement_type, HirRefType):
            return place_var, expr.resolved_type
        result = self._current_func.new_var("placement_array")
        result.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.PTR_ADD,
            dest=result,
            lhs=MirOperand(kind="var", value=place_var),
            rhs=MirOperand(kind="const", value=0, type=HirPrimitiveType(kind=PrimitiveKind.INT64)),
        ))
        return result, expr.resolved_type

    def _new_array_meta(self, expr: HirNewExpr, target_type: HirArrayType, *, owns_storage: bool) -> dict:
        values = []
        if expr.args:
            initializer = expr.args[0]
            for element in initializer.elements:
                element_var, _ = self._lower_expr(element)
                values.append(element_var)
        elem_class_name = self._class_name_from_type(target_type.inner)
        ctor = getattr(expr, "resolved_elem_ctor", None)
        ctor_args = []
        if ctor is not None and not expr.args:
            for arg in self._complete_call_args(ctor, [], {}, skip_self=True):
                arg_var, _ = self._lower_expr(arg)
                ctor_args.append(arg_var)
        ctor_exception = None
        if ctor is not None and elem_class_name is not None:
            ctor_exception = self._constructor_exception_meta(
                ctor,
                self._constructor_name(elem_class_name, ctor),
            )
            if ctor_exception is not None:
                ctor_exception["owns_storage"] = owns_storage
        return {
            "array_type": target_type,
            "values": values,
            "elem_class_name": elem_class_name,
            "elem_ctor": ctor,
            "elem_ctor_args": ctor_args,
            "elem_ctor_exception": ctor_exception,
        }

    def _lower_placement_new_object_expr(self, expr: HirNewExpr):
        class_name = self._class_name_from_type(expr.target_type)
        if class_name is None:
            raise TypeError("placement new currently supports only class types or array[T, N]")

        placement_type = self._canonical_type(getattr(expr.placement, "resolved_type", None))
        if isinstance(placement_type, HirRefType):
            place_var, _ = self._lower_expr(expr.placement)
        else:
            place_var = self._lower_lvalue_addr(expr.placement)
        ctor = getattr(expr, "resolved_ctor", None)
        ctor_args = list(expr.args)
        if ctor is not None:
            ctor_args = self._complete_call_args(ctor, ctor_args, expr.kwargs, skip_self=True)

        lowered_args = []
        for arg in ctor_args:
            arg_var, _ = self._lower_expr(arg)
            lowered_args.append(arg_var)

        self._emit_constructor_call(
            class_name=class_name,
            self_var=place_var,
            ctor=ctor,
            args=lowered_args,
        )
        if isinstance(placement_type, HirRefType):
            return place_var, expr.resolved_type
        result = self._current_func.new_var("placement_obj")
        result.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.PTR_ADD,
            dest=result,
            lhs=MirOperand(kind="var", value=place_var),
            rhs=MirOperand(kind="const", value=0, type=HirPrimitiveType(kind=PrimitiveKind.INT64)),
        ))
        return result, expr.resolved_type

    def _lower_new_object_expr(self, expr: HirNewExpr):
        class_name = self._class_name_from_type(expr.target_type)
        if class_name is None:
            raise TypeError("new currently supports only class types or array[T, N]")

        ctor = getattr(expr, "resolved_ctor", None)
        ctor_args = list(expr.args)
        if ctor is not None:
            ctor_args = self._complete_call_args(ctor, ctor_args, expr.kwargs, skip_self=True)

        lowered_args = []
        for arg in ctor_args:
            arg_var, _ = self._lower_expr(arg)
            lowered_args.append(arg_var)

        var = self._current_func.new_var("newobj")
        var.type = expr.resolved_type
        ctor_exception = self._constructor_exception_meta(
            ctor,
            self._constructor_name(class_name, ctor),
        )
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.NEW_OBJECT,
            dest=var,
            rhs=MirOperand(kind="const", value={
                "class_name": class_name,
                "args": lowered_args,
                "ctor": ctor,
                "ctor_exception": ctor_exception,
            }),
        ))
        if ctor_exception is not None:
            self._emit_exception_check_after_call()
        return var, expr.resolved_type
