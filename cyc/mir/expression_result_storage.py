"""Result storage ABI and ownership propagation for expression helpers."""

from __future__ import annotations

__all__: list[str] = ["ExpressionResultStorageMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    CallableStorageAbiResolver,
)
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.expression_helper_contract import callable_storage_metadata_for_abi
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirVar


class ExpressionResultStorageMixin:
    """Encapsulate MIR helpers related to result_storage."""

    # Owned by the lowering session; declared here for hosts that compose this mixin alone.
    _callable_storage_abi_resolver: CallableStorageAbiResolver | None = None

    def _mark_callable_result_storage_abi(
        self: FunctionLoweringHost,
        result: MirVar,
        result_type: HirType | None,
        *,
        returns_clean_callable: bool = False,
        returns_clean_storage: bool = False,
    ) -> None:
        result_type = self._canonical_type(result_type)
        if isinstance(result_type, HirFuncType):
            result.mark_callable_environment_owned(True)
            if returns_clean_callable or returns_clean_storage:
                result.callable_abi = "clean"
                result.callable_storage_abi = CallableStorageAbi.callable()
            return
        if isinstance(result_type, HirTupleType):
            if returns_clean_storage:
                self._mark_clean_callable_storage_abi(result, result_type)
            if self._tuple_needs_cleanup(result_type):
                result.mark_tuple_environment_owned(True)
            return
        if isinstance(result_type, HirArrayType):
            if returns_clean_storage:
                self._mark_clean_callable_storage_abi(result, result_type)
            return
        if returns_clean_storage:
            self._mark_clean_callable_storage_abi(result, result_type)
        if self._tuple_needs_cleanup(result_type):
            result.mark_tuple_environment_owned(True)
            return
        if self._class_name_from_type(result_type) is not None:
            result.mark_cleanup_resource_owned("class")

    def _mark_callable_result_storage_abi_from_function(
        self: FunctionLoweringHost,
        result: MirVar,
        result_type: HirType | None,
        func: HirFunction | None,
    ) -> None:
        if not isinstance(func, HirFunction):
            return
        result_type = self._canonical_type(result_type)
        self._mark_callable_result_storage_abi(
            result,
            result_type,
            returns_clean_callable=isinstance(result_type, HirFuncType)
            and self._function_returns_clean_callable_value(func),
            returns_clean_storage=self._function_returns_clean_callable_storage_value(
                func
            ),
        )
        self._mark_ref_inner_callable_result_storage_abi_from_functions(
            result, result_type, [func]
        )

    def _mark_callable_result_storage_abi_from_functions(
        self: FunctionLoweringHost,
        result: MirVar,
        result_type: HirType | None,
        funcs: list[HirFunction],
    ) -> None:
        result_type = self._canonical_type(result_type)
        has_funcs = bool(funcs)
        self._mark_callable_result_storage_abi(
            result,
            result_type,
            returns_clean_callable=isinstance(result_type, HirFuncType)
            and has_funcs
            and all(
                self._function_returns_clean_callable_value(func) for func in funcs
            ),
            returns_clean_storage=has_funcs
            and all(
                self._function_returns_clean_callable_storage_value(func)
                for func in funcs
            ),
        )
        self._mark_ref_inner_callable_result_storage_abi_from_functions(
            result, result_type, funcs
        )

    def _mark_ref_inner_callable_result_storage_abi_from_functions(
        self: FunctionLoweringHost,
        result: MirVar,
        result_type: HirType | None,
        funcs: list[HirFunction],
    ) -> None:
        result_type = self._canonical_type(result_type)
        if not funcs or not isinstance(
            result_type, (HirRefType, HirCrefType, HirPtrType)
        ):
            return
        if not all(
            self._function_returns_clean_ref_callable_storage_value(func)
            for func in funcs
        ):
            return
        ref_storage_abi = self._callable_storage_abi_for_clean_signature(
            result_type.inner
        )
        if ref_storage_abi is None:
            return
        projected = callable_storage_metadata_for_abi(
            self._callable_storage_abi_for_clean_signature(result_type)
        )
        result.ref_inner_callable_storage_abi = ref_storage_abi
        self._apply_projected_callable_storage_metadata(result, result_type, projected)

    def _mark_clean_callable_storage_abi(
        self: FunctionLoweringHost, result: MirVar, typ: HirType | None
    ) -> None:
        typ = self._canonical_type(typ)
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(typ)
        result.callable_storage_abi = callable_storage_abi
        self._apply_projected_callable_storage_metadata(
            result,
            typ,
            callable_storage_metadata_for_abi(callable_storage_abi),
        )

    def _callable_storage_abi_for_clean_signature(
        self: FunctionLoweringHost,
        typ: HirType | None,
    ) -> CallableStorageAbi | None:
        # The resolver is rebuilt when the module class table is replaced, since every
        # memoized entry was resolved against the table the resolver was created with.
        classes = self._classes
        resolver = self._callable_storage_abi_resolver
        if resolver is None or resolver.classes is not classes:
            resolver = CallableStorageAbiResolver(
                classes=classes, canonical_type=self._canonical_type
            )
            self._callable_storage_abi_resolver = resolver
        return resolver.for_type(typ)

    def _mark_ref_inner_clean_callable_storage_abi(
        self: FunctionLoweringHost, result: MirVar, ref_type: HirType | None
    ) -> None:
        ref_type = self._canonical_type(ref_type)
        if not isinstance(ref_type, (HirRefType, HirCrefType, HirPtrType)):
            return
        inner_type = self._canonical_type(ref_type.inner)
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(
            inner_type
        )
        if callable_storage_abi is None:
            return
        result.ref_inner_callable_storage_abi = callable_storage_abi
        if (
            isinstance(inner_type, HirFuncType)
            and callable_storage_abi.kind == "callable"
        ):
            result.ref_inner_callable_abi = "clean"
        projected = callable_storage_metadata_for_abi(
            self._callable_storage_abi_for_clean_signature(ref_type)
        )
        self._apply_projected_callable_storage_metadata(result, ref_type, projected)

    def _apply_ref_inner_callable_storage_abi(
        self: FunctionLoweringHost,
        target: MirVar,
        target_type: HirType | None,
        ref_var: MirVar,
    ) -> None:
        callable_storage_abi = ref_var.ref_inner_callable_storage_abi
        if callable_storage_abi is None:
            return
        target.callable_storage_abi = callable_storage_abi
        if (
            isinstance(self._canonical_type(target_type), HirFuncType)
            and callable_storage_abi.kind == "callable"
        ):
            target.callable_abi = "clean"
        projected = callable_storage_metadata_for_abi(callable_storage_abi)
        self._apply_projected_callable_storage_metadata(target, target_type, projected)

    def _type_can_use_clean_callable_storage_context(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirFuncType)
            or self._callable_storage_abi_for_clean_signature(typ) is not None
        )

    def _copy_callable_storage_abi(
        self: FunctionLoweringHost,
        target: MirVar,
        source: MirVar | None,
    ) -> None:
        if source is None:
            return
        _copy_callable_storage_metadata(target, source, preserve_existing=False)

    def _copy_callable_storage_abi_preserving_existing(
        self: FunctionLoweringHost, target: MirVar, source: MirVar | None
    ) -> None:
        if source is None:
            return
        _copy_callable_storage_metadata(target, source, preserve_existing=True)

    def _reject_clean_callable_to_legacy_slot_if_needed(
        self: FunctionLoweringHost,
        alloc: MirVar,
        value: MirVar,
        source_expr: HirExpression | None = None,
        *,
        force_legacy_slot: bool = False,
    ) -> MirVar:
        alloc_type = self._canonical_type(mir_hir_type(alloc))
        if not isinstance(alloc_type, HirFuncType):
            return value
        if alloc.callable_abi == "clean":
            return value
        source_is_clean = value.callable_abi == "clean"
        if not source_is_clean:
            source_is_clean = bool(self._expr_is_clean_callable_value(source_expr))
        if not source_is_clean:
            return value
        value.callable_abi = "clean"
        if not force_legacy_slot:
            return value
        prefix = "clean callable value cannot be written into legacy callable storage"
        boundary_action = "migrate the storage or reject this boundary before MIR lowering"
        message = f"{prefix}; {boundary_action}"
        raise NotImplementedError(message)


def _copy_callable_storage_metadata(
    target: MirVar,
    source: MirVar,
    *,
    preserve_existing: bool,
) -> None:
    """Copy recursive and boundary callable storage metadata between MIR variables."""

    target.callable_storage_abi = _selected_metadata_value(
        source.callable_storage_abi,
        target.callable_storage_abi,
        preserve_existing,
    )
    target.callable_abi = _selected_metadata_value(
        source.callable_abi, target.callable_abi, preserve_existing
    )
    target.legacy_callable_boundary = source.legacy_callable_boundary
    target.ref_inner_callable_abi = _selected_metadata_value(
        source.ref_inner_callable_abi, target.ref_inner_callable_abi, preserve_existing
    )
    target.ref_inner_callable_storage_abi = _selected_metadata_value(
        source.ref_inner_callable_storage_abi,
        target.ref_inner_callable_storage_abi,
        preserve_existing,
    )


def _selected_metadata_value[ValueT](
    source: ValueT,
    current: ValueT,
    preserve_existing: bool,
) -> ValueT:
    """Ignore ``None`` in preserving copy while keeping original copy semantics otherwise."""

    if preserve_existing and source is None:
        return current
    return source
