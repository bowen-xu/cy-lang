"""Flow inference 的 for_and_try 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.flow import (
    BUILTIN_EXCEPTIONS,
    HirFor,
    HirRefType,
    HirTry,
    HirUnresolvedType,
    HirVarDecl,
    exception_record_value_type,
)


class _FlowInferenceForAndTry:
    """封装控制流推导的 for_and_try 阶段。"""

    def _infer_for_stmt_flow(self, stmt: HirFor) -> None:
        incoming = self._flow_snapshot()
        self._infer_for_stmt(stmt)
        self._flow_restore(incoming)

    def _infer_try_stmt(self, stmt: HirTry) -> None:
        incoming = self._flow_snapshot()
        self._infer_predeclared_variant_unions(stmt)

        body_state = self._infer_flow_body(stmt.body)
        all_branch_states = [body_state]
        fallthrough_states = [body_state] if self._block_can_fallthrough(stmt.body) else []
        try_deleted_delta = body_state[1] - incoming[1]
        except_decls = getattr(stmt, "_except_decls", [])

        for index, (exc_type, as_name, body) in enumerate(stmt.except_clauses):
            self._flow_restore(incoming)
            self._deleted_refs.update(try_deleted_delta)
            self._check_except_exception_type(exc_type)
            if as_name:
                except_decl = except_decls[index] if index < len(except_decls) else None
                if isinstance(except_decl, HirVarDecl):
                    except_decl.resolved_type = self._except_binding_inferred_type(exc_type, except_decl)
                self._assigned.add(as_name)
            self._except_depth += 1
            try:
                assigned, deleted_refs, local_receivers, self_ref_receivers = self._infer_flow_body(body)
            finally:
                self._except_depth -= 1
            if as_name and as_name not in incoming[0]:
                assigned.discard(as_name)
                local_receivers.discard(as_name)
                self_ref_receivers.discard(as_name)
            except_state = (assigned, deleted_refs, local_receivers, self_ref_receivers)
            all_branch_states.append(except_state)
            if self._block_can_fallthrough(body):
                fallthrough_states.append(except_state)

        all_branch_state = self._flow_intersection(all_branch_states)
        if fallthrough_states:
            post_try_state = self._flow_intersection(fallthrough_states)
        else:
            post_try_state = incoming
        if stmt.finally_body:
            self._flow_restore(all_branch_state)
            self._infer_flow_body(stmt.finally_body)
            after_finally_state = self._flow_snapshot()
            finally_assigned = after_finally_state[0] - all_branch_state[0]
            finally_deleted_refs = after_finally_state[1] - all_branch_state[1]
            finally_local_receivers = after_finally_state[2] - all_branch_state[2]
            finally_self_ref_receivers = after_finally_state[3] - all_branch_state[3]
            self._flow_restore((
                post_try_state[0] | finally_assigned,
                post_try_state[1] | finally_deleted_refs,
                post_try_state[2] | finally_local_receivers,
                post_try_state[3] | finally_self_ref_receivers,
            ))
        else:
            self._flow_restore(post_try_state)

    def _try_can_fallthrough(self, stmt: HirTry) -> bool:
        if stmt.finally_body and not self._block_can_fallthrough(stmt.finally_body):
            return False
        if self._block_can_fallthrough(stmt.body):
            return True
        return any(self._block_can_fallthrough(body) for _exc_type, _as_name, body in stmt.except_clauses)

    def _except_binding_inferred_type(self, exc_type: str, except_decl: HirVarDecl) -> HirUnresolvedType | HirRefType:
        if except_decl.type_annotation is not None:
            return self._resolve_type(except_decl.type_annotation)
        if exc_type in getattr(self, "_classes", {}):
            return HirRefType(inner=HirUnresolvedType(name=exc_type))
        return exception_record_value_type()

    def _check_except_exception_type(self, exc_type: str) -> None:
        if exc_type in BUILTIN_EXCEPTIONS:
            return
        if exc_type in getattr(self, "_classes", {}) and self._is_exception_class_name(exc_type):
            return
        raise self._type_error_cls(f"except type {exc_type} must inherit BaseException")
