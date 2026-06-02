"""Scoped cleanup lowering for RAII values and owned containers."""

from __future__ import annotations

from cyc.hir.nodes import HirDictType, HirListType, HirSetType
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class CleanupLoweringMixin:
    """Emit cleanup instructions for scope-owned values."""

    def _emit_pending_destructors(self):
        """Emit scoped cleanup calls for constructed class values and owned containers."""
        if not self._current_func or not self._current_block:
            return
        self._emit_cleanup_range(0, len(self._cleanup_vars))
        self._cleanup_vars.clear()

    def _enter_scope(self):
        """Mark the current cleanup stack length before entering a new scope."""
        self._scope_stack.append(len(self._cleanup_vars))

    def _leave_scope(self):
        """Emit cleanup calls for values created in the current scope, then pop."""
        if not self._scope_stack or not self._current_block:
            return
        saved_len = self._scope_stack.pop()
        current_len = len(self._cleanup_vars)
        if current_len <= saved_len:
            return
        self._emit_cleanup_range(saved_len, current_len)
        del self._cleanup_vars[saved_len:current_len]

    def _emit_cleanup_range(self, start: int, end: int):
        for idx in range(end - 1, start - 1, -1):
            kind, var_name, metadata = self._cleanup_vars[idx]
            if kind == "class":
                self._emit_class_destructor(var_name, metadata)
            elif kind in {"list", "dict", "set"}:
                self._emit_container_free(var_name, kind, metadata)

    def _emit_class_destructor(self, var_name: str, cls_name: str | None):
        if cls_name is None:
            return
        mangled_dtor = f"{cls_name}____del__"
        if mangled_dtor not in self._class_methods.get(cls_name, set()):
            return
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        dtor_call = self._current_func.new_var("dtor")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=dtor_call,
            lhs=MirOperand(kind='const', value=mangled_dtor),
            rhs=MirOperand(kind='const', value=[alloc]),
        ))

    def _emit_container_free(self, var_name: str, kind: str, container_type):
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        value_var = self._current_func.new_var(f"{kind}_cleanup")
        value_var.type = container_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value_var,
            lhs=MirOperand(kind='var', value=alloc),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CONTAINER_FREE,
            lhs=MirOperand(kind='var', value=value_var),
            rhs=MirOperand(kind='const', value={
                "kind": kind,
                "type": container_type,
            }),
        ))

    def _alloc_for_name(self, name: str):
        alloc = self._var_map.get(name)
        if alloc is not None:
            return alloc
        if self._current_func is None:
            return None
        for local in self._current_func.locals:
            if local.name == name:
                return local
        return None

    def _register_owned_container(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            self._cleanup_vars.append(("list", name, typ))
        elif isinstance(typ, HirDictType):
            self._cleanup_vars.append(("dict", name, typ))
        elif isinstance(typ, HirSetType):
            self._cleanup_vars.append(("set", name, typ))
