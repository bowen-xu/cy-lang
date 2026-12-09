"""Flow inference 的 for_and_try 职责分片。"""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.features.exceptions import exception_record_value_type
from cyc.hir.semantic_analysis.flow_contract import FlowState
from cyc.hir.statement_nodes import HirFor, HirTry, HirVarDecl
from cyc.hir.type_identity import semantic_types_equal
from cyc.hir.type_nodes import HirRefType, HirType, HirUnresolvedType

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.flow_contract import FlowInferenceContext

    class _FlowInferenceMixinBase(FlowInferenceContext, ABC):
        pass
else:

    class _FlowInferenceMixinBase:
        pass


__all__: list[str] = ["ForTryFlowInferenceMixin"]


class ForTryFlowInferenceMixin(_FlowInferenceMixinBase, ABC):
    """封装控制流推导的 for_and_try 阶段。"""

    @override
    def _infer_for_stmt_flow(
        self: FlowInferenceContext,
        stmt: HirFor,
    ) -> None:
        incoming = self._flow_snapshot()
        self._infer_for_stmt(stmt)
        # 函数作用域下 for 目标可能覆盖外层同名变量，退出后需撤销其析构本地构造/self-ref 特权。
        target_names = set(stmt.targets)
        self._flow_restore(
            FlowState(
                set(incoming.assigned),
                set(incoming.deleted_refs),
                incoming.local_constructor_receivers - target_names,
                incoming.self_ref_receivers - target_names,
            )
        )

    @override
    def _infer_try_stmt(
        self: FlowInferenceContext,
        stmt: HirTry,
    ) -> None:
        incoming = self._flow_snapshot()
        self._infer_predeclared_variant_unions(stmt)
        unannotated_joined = [
            decl
            for decl in self._predeclared_variant_union_decls(stmt)
            if decl.type_annotation is None and decl.resolved_type is None
        ]
        joined_branch_types: dict[int, list[HirType]] = {
            id(decl): [] for decl in unannotated_joined
        }

        for decl in unannotated_joined:
            decl.resolved_type = None
        try:
            body_state = self._infer_flow_body(stmt.body)
        finally:
            for decl in unannotated_joined:
                if decl.resolved_type is not None:
                    joined_branch_types[id(decl)].append(decl.resolved_type)
                    decl.resolved_type = None
        all_branch_states = [body_state]
        fallthrough_states = (
            [body_state] if self._block_can_fallthrough(stmt.body) else []
        )
        try_deleted_delta = body_state.deleted_refs - incoming.deleted_refs
        except_decls = stmt.except_decls

        for index, (exc_type, as_name, body) in enumerate(stmt.except_clauses):
            self._flow_restore(incoming)
            self._deleted_refs.update(try_deleted_delta)
            self._check_except_exception_type(exc_type)
            if as_name:
                except_decl = except_decls[index] if index < len(except_decls) else None
                if isinstance(except_decl, HirVarDecl):
                    except_decl.resolved_type = self._except_binding_inferred_type(
                        exc_type, except_decl
                    )
                self._assigned.add(as_name)
            for decl in unannotated_joined:
                decl.resolved_type = None
            # 流程宿主在进入 except 分支时更新嵌套深度。
            self._except_depth += 1  # pyright: ignore[reportUnannotatedClassAttribute]
            try:
                except_state = self._infer_flow_body(body)
            finally:
                self._except_depth -= 1
                for decl in unannotated_joined:
                    if decl.resolved_type is not None:
                        joined_branch_types[id(decl)].append(decl.resolved_type)
                        decl.resolved_type = None
            if as_name and as_name not in incoming.assigned:
                except_state.assigned.discard(as_name)
                except_state.local_constructor_receivers.discard(as_name)
                except_state.self_ref_receivers.discard(as_name)
            all_branch_states.append(except_state)
            if self._block_can_fallthrough(body):
                fallthrough_states.append(except_state)

        # 仅当 try 与各 except 分支推导为同一规范类型时才定型无标注合流声明，否则留给 TypeFlow 桥接处理。
        for decl in unannotated_joined:
            branch_types = joined_branch_types[id(decl)]
            if not branch_types:
                continue
            first_type = self._resolve_type(branch_types[0])
            if all(
                semantic_types_equal(first_type, self._resolve_type(branch_type))
                for branch_type in branch_types[1:]
            ):
                decl.resolved_type = first_type

        all_branch_state = self._flow_intersection(all_branch_states)
        if fallthrough_states:
            post_try_state = self._flow_intersection(fallthrough_states)
        else:
            post_try_state = incoming
        if stmt.finally_body:
            self._flow_restore(all_branch_state)
            _ = self._infer_flow_body(stmt.finally_body)
            after_finally_state = self._flow_snapshot()
            finally_assigned = after_finally_state.assigned - all_branch_state.assigned
            finally_deleted_refs = (
                after_finally_state.deleted_refs - all_branch_state.deleted_refs
            )
            finally_local_receivers = (
                after_finally_state.local_constructor_receivers
                - all_branch_state.local_constructor_receivers
            )
            finally_self_ref_receivers = (
                after_finally_state.self_ref_receivers
                - all_branch_state.self_ref_receivers
            )
            self._flow_restore(
                FlowState(
                    post_try_state.assigned | finally_assigned,
                    post_try_state.deleted_refs | finally_deleted_refs,
                    post_try_state.local_constructor_receivers
                    | finally_local_receivers,
                    post_try_state.self_ref_receivers | finally_self_ref_receivers,
                )
            )
        else:
            self._flow_restore(post_try_state)

    @override
    def _try_can_fallthrough(
        self: FlowInferenceContext,
        stmt: HirTry,
    ) -> bool:
        if stmt.finally_body and not self._block_can_fallthrough(stmt.finally_body):
            return False
        if self._block_can_fallthrough(stmt.body):
            return True
        return any(
            self._block_can_fallthrough(body)
            for _exc_type, _as_name, body in stmt.except_clauses
        )

    @override
    def _except_binding_inferred_type(
        self: FlowInferenceContext,
        exc_type: str,
        except_decl: HirVarDecl,
    ) -> HirType:
        if except_decl.type_annotation is not None:
            return self._resolve_type(except_decl.type_annotation)
        if exc_type in self._classes:
            return HirRefType(inner=HirUnresolvedType(name=exc_type))
        return exception_record_value_type()

    @override
    def _check_except_exception_type(
        self: FlowInferenceContext,
        exc_type: str,
    ) -> None:
        if exc_type in BUILTIN_EXCEPTIONS:
            return
        if exc_type in self._classes and self._is_exception_class_name(exc_type):
            return
        raise self._type_error_cls(f"except type {exc_type} must inherit BaseException")
