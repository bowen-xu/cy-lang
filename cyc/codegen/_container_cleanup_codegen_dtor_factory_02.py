"""Container cleanup codegen 的 dtor_factory 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import storage_abi_type_key

from cyc.codegen.container_cleanup import (
    CallableStorageAbi,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    abi_identity_hash,
    dict_value_callable_storage_abi,
    list_element_callable_storage_abi,
    projected_dict_value_fields,
    projected_list_element_fields,
    projected_set_element_fields,
    set_element_callable_storage_abi,
)

class _ContainerCleanupCodegenDtorFactory02:
    """封装 dtor_factory 相关的 cleanup 与析构生成。"""

    def _container_dtor_for_type(
        self,
        hir_type,
        *,
        elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        if isinstance(hir_type, HirListType):
            kind = "list"
            projected = projected_list_element_fields(list_element_callable_storage_abi(callable_storage_abi))
            elem_callable_abi = projected.get("elem_callable_abi") or elem_callable_abi
            tuple_elem_callable_abis = projected.get("elem_tuple_elem_callable_abis") or tuple_elem_callable_abis
            tuple_elem_list_elem_callable_abis = (
                projected.get("elem_tuple_elem_list_elem_callable_abis")
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_tuple_elem_tuple_elem_callable_abis")
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.get("elem_tuple_elem_dict_value_callable_abis")
                or tuple_elem_dict_value_callable_abis
            )
            elem_dict_value_callable_abi = (
                projected.get("elem_dict_value_callable_abi")
                or elem_dict_value_callable_abi
            )
            elem_dict_value_list_elem_callable_abi = (
                projected.get("elem_dict_value_list_elem_callable_abi")
                or elem_dict_value_list_elem_callable_abi
            )
            elem_dict_value_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_list_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
                or elem_dict_value_tuple_elem_list_elem_callable_abis
            )
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_dict_value_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
                or elem_dict_value_tuple_elem_dict_value_callable_abis
            )
            list_elem_callable_abi = elem_callable_abi if isinstance(hir_type.inner, HirFuncType) else None
            list_elem_list_elem_callable_abi = elem_callable_abi if isinstance(hir_type.inner, HirListType) else None
            list_elem_dict_value_callable_abi = None
            list_elem_dict_value_list_elem_callable_abi = None
            if isinstance(hir_type.inner, HirDictType):
                dict_value_type = hir_type.inner.value
                list_elem_dict_value_callable_abi = elem_dict_value_callable_abi or (
                    elem_callable_abi if isinstance(dict_value_type, HirFuncType) else None
                )
                list_elem_dict_value_list_elem_callable_abi = elem_dict_value_list_elem_callable_abi or (
                    elem_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None
                )
            list_elem_dict_value_tuple_elem_callable_abis = (
                (elem_dict_value_tuple_elem_callable_abis or tuple_elem_callable_abis)
                if isinstance(hir_type.inner, HirDictType)
                else None
            )
            list_elem_tuple_elem_list_elem_callable_abis = (
                tuple_elem_list_elem_callable_abis if isinstance(hir_type.inner, HirTupleType) else None
            )
            list_elem_tuple_elem_dict_value_callable_abis = (
                tuple_elem_dict_value_callable_abis if isinstance(hir_type.inner, HirTupleType) else None
            )
            list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
                elem_dict_value_tuple_elem_list_elem_callable_abis if isinstance(hir_type.inner, HirDictType) else None
            )
            list_elem_tuple_elem_tuple_elem_callable_abis = (
                tuple_elem_tuple_elem_callable_abis if isinstance(hir_type.inner, HirTupleType) else None
            )
            list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                elem_dict_value_tuple_elem_tuple_elem_callable_abis if isinstance(hir_type.inner, HirDictType) else None
            )
            list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
                elem_dict_value_tuple_elem_dict_value_callable_abis if isinstance(hir_type.inner, HirDictType) else None
            )
            dict_value_callable_abi = None
            dict_value_list_elem_callable_abi = None
            dict_value_tuple_elem_callable_abis = None
            dict_value_tuple_elem_list_elem_callable_abis = None
            dict_value_tuple_elem_tuple_elem_callable_abis = None
            dict_value_tuple_elem_dict_value_callable_abis = None
        elif isinstance(hir_type, HirDictType):
            kind = "dict"
            projected = projected_dict_value_fields(dict_value_callable_storage_abi(callable_storage_abi))
            elem_callable_abi = projected.get("value_callable_abi") or elem_callable_abi
            elem_dict_value_callable_abi = (
                projected.get("value_callable_abi")
                or elem_dict_value_callable_abi
            )
            elem_dict_value_list_elem_callable_abi = (
                projected.get("value_list_elem_callable_abi")
                or elem_dict_value_list_elem_callable_abi
            )
            elem_dict_value_tuple_elem_callable_abis = (
                projected.get("value_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_list_elem_callable_abis = (
                projected.get("value_tuple_elem_list_elem_callable_abis")
                or elem_dict_value_tuple_elem_list_elem_callable_abis
            )
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                projected.get("value_tuple_elem_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_dict_value_callable_abis = (
                projected.get("value_tuple_elem_dict_value_callable_abis")
                or elem_dict_value_tuple_elem_dict_value_callable_abis
            )
            value_type = hir_type.value
            list_elem_callable_abi = elem_callable_abi
            list_elem_list_elem_callable_abi = None
            list_elem_dict_value_callable_abi = None
            list_elem_dict_value_list_elem_callable_abi = None
            list_elem_dict_value_tuple_elem_callable_abis = None
            list_elem_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_dict_value_callable_abis = None
            list_elem_dict_value_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_dict_value_callable_abis = None
            dict_value_callable_abi = elem_dict_value_callable_abi or (elem_callable_abi if isinstance(value_type, HirFuncType) else None)
            dict_value_list_elem_callable_abi = elem_dict_value_list_elem_callable_abi or (
                elem_callable_abi if isinstance(value_type, (HirListType, HirDictType)) else None
            )
            dict_value_tuple_elem_callable_abis = elem_dict_value_tuple_elem_callable_abis or tuple_elem_callable_abis
            dict_value_tuple_elem_list_elem_callable_abis = elem_dict_value_tuple_elem_list_elem_callable_abis or tuple_elem_list_elem_callable_abis
            dict_value_tuple_elem_tuple_elem_callable_abis = elem_dict_value_tuple_elem_tuple_elem_callable_abis or tuple_elem_tuple_elem_callable_abis
            dict_value_tuple_elem_dict_value_callable_abis = elem_dict_value_tuple_elem_dict_value_callable_abis or tuple_elem_dict_value_callable_abis
        elif isinstance(hir_type, HirSetType):
            kind = "set"
            projected = projected_set_element_fields(set_element_callable_storage_abi(callable_storage_abi))
            elem_callable_abi = projected.get("elem_callable_abi") or elem_callable_abi
            tuple_elem_callable_abis = projected.get("elem_tuple_elem_callable_abis") or tuple_elem_callable_abis
            tuple_elem_list_elem_callable_abis = (
                projected.get("elem_tuple_elem_list_elem_callable_abis")
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_tuple_elem_tuple_elem_callable_abis")
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.get("elem_tuple_elem_dict_value_callable_abis")
                or tuple_elem_dict_value_callable_abis
            )
            elem_dict_value_callable_abi = (
                projected.get("elem_dict_value_callable_abi")
                or elem_dict_value_callable_abi
            )
            elem_dict_value_list_elem_callable_abi = (
                projected.get("elem_dict_value_list_elem_callable_abi")
                or elem_dict_value_list_elem_callable_abi
            )
            elem_dict_value_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_list_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
                or elem_dict_value_tuple_elem_list_elem_callable_abis
            )
            elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
                or elem_dict_value_tuple_elem_tuple_elem_callable_abis
            )
            elem_dict_value_tuple_elem_dict_value_callable_abis = (
                projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
                or elem_dict_value_tuple_elem_dict_value_callable_abis
            )
            list_elem_callable_abi = elem_callable_abi
            list_elem_list_elem_callable_abi = None
            list_elem_dict_value_callable_abi = None
            list_elem_dict_value_list_elem_callable_abi = None
            list_elem_dict_value_tuple_elem_callable_abis = None
            list_elem_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_dict_value_callable_abis = None
            list_elem_dict_value_tuple_elem_list_elem_callable_abis = None
            list_elem_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            list_elem_dict_value_tuple_elem_dict_value_callable_abis = None
            dict_value_callable_abi = None
            dict_value_list_elem_callable_abi = None
            dict_value_tuple_elem_callable_abis = None
            dict_value_tuple_elem_list_elem_callable_abis = None
            dict_value_tuple_elem_tuple_elem_callable_abis = None
            dict_value_tuple_elem_dict_value_callable_abis = None
        else:
            return None
        if callable_storage_abi is not None:
            abi_parts = [callable_storage_abi.describe()]
        else:
            abi_parts = []
            if list_elem_callable_abi:
                abi_parts.append(f"elem_{list_elem_callable_abi}")
            if list_elem_list_elem_callable_abi:
                abi_parts.append(f"elem_list_elem_{list_elem_list_elem_callable_abi}")
            if list_elem_dict_value_callable_abi:
                abi_parts.append(f"elem_dict_value_{list_elem_dict_value_callable_abi}")
            if list_elem_dict_value_list_elem_callable_abi:
                abi_parts.append(f"elem_dict_value_list_elem_{list_elem_dict_value_list_elem_callable_abi}")
            if list_elem_dict_value_tuple_elem_callable_abis:
                abi_parts.extend(f"elem_dict_tuple_{abi or 'legacy'}" for abi in list_elem_dict_value_tuple_elem_callable_abis)
            if list_elem_tuple_elem_list_elem_callable_abis:
                abi_parts.extend(f"elem_tuple_list_{abi or 'legacy'}" for abi in list_elem_tuple_elem_list_elem_callable_abis)
            if list_elem_tuple_elem_tuple_elem_callable_abis:
                for inner_abis in list_elem_tuple_elem_tuple_elem_callable_abis:
                    abi_parts.append("elem_tuple_tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ())))
            if list_elem_tuple_elem_dict_value_callable_abis:
                abi_parts.extend(f"elem_tuple_dict_{abi or 'legacy'}" for abi in list_elem_tuple_elem_dict_value_callable_abis)
            if list_elem_dict_value_tuple_elem_list_elem_callable_abis:
                abi_parts.extend(f"elem_dict_tuple_list_{abi or 'legacy'}" for abi in list_elem_dict_value_tuple_elem_list_elem_callable_abis)
            if list_elem_dict_value_tuple_elem_tuple_elem_callable_abis:
                for inner_abis in list_elem_dict_value_tuple_elem_tuple_elem_callable_abis:
                    abi_parts.append("elem_dict_tuple_tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ())))
            if list_elem_dict_value_tuple_elem_dict_value_callable_abis:
                abi_parts.extend(f"elem_dict_tuple_dict_{abi or 'legacy'}" for abi in list_elem_dict_value_tuple_elem_dict_value_callable_abis)
            if dict_value_callable_abi:
                abi_parts.append(f"value_{dict_value_callable_abi}")
            if dict_value_list_elem_callable_abi:
                abi_parts.append(f"value_list_elem_{dict_value_list_elem_callable_abi}")
            if dict_value_tuple_elem_callable_abis:
                abi_parts.extend(f"value_tuple_{abi or 'legacy'}" for abi in dict_value_tuple_elem_callable_abis)
            if dict_value_tuple_elem_list_elem_callable_abis:
                abi_parts.extend(f"value_tuple_list_{abi or 'legacy'}" for abi in dict_value_tuple_elem_list_elem_callable_abis)
            if dict_value_tuple_elem_tuple_elem_callable_abis:
                for inner_abis in dict_value_tuple_elem_tuple_elem_callable_abis:
                    abi_parts.append("value_tuple_tuple_" + "_".join(abi or "legacy" for abi in (inner_abis or ())))
            if dict_value_tuple_elem_dict_value_callable_abis:
                abi_parts.extend(f"value_tuple_dict_{abi or 'legacy'}" for abi in dict_value_tuple_elem_dict_value_callable_abis)
            abi_parts.extend(abi or "legacy" for abi in tuple_elem_callable_abis or ())
        abi_key = "_".join(abi_parts)
        suffix = f"_{abi_key}" if abi_key else ""
        identity = storage_abi_type_key(hir_type).stable_text() + suffix
        name = f"__cy_{kind}_dtor_{abi_identity_hash(identity):016x}"
        existing = self._func_cache.get(name)
        if existing is not None:
            return existing
        i8_ptr = self._ptr_to(self._int8)
        wrapper = self._create_function(name, self._void, [i8_ptr])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper

        saved_builder = self._builder
        block = self._append_basic_block(wrapper, "entry")
        self._builder = self._ir_builder_at(block)
        raw = self._function_args(wrapper)[0]
        raw.name = "raw"
        container_ptr = self._bitcast(
            raw,
            self._ptr_to(self._llvm_type(hir_type)),
            name=f"{kind}_slot",
        )
        container = self._load(container_ptr, name=f"{kind}_value")
        if kind == "list":
            self._emit_container_free_value(
                container,
                kind,
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "list" else None,
                elem_callable_abi=list_elem_callable_abi,
                elem_list_elem_callable_abi=list_elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=list_elem_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=list_elem_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=list_elem_tuple_elem_dict_value_callable_abis,
                elem_dict_value_callable_abi=list_elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=list_elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=list_elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=list_elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
        elif kind == "dict":
            self._emit_container_free_value(
                container,
                kind,
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "dict_value" else None,
                value_callable_abi=dict_value_callable_abi,
                value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
                value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
                value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
                value_tuple_elem_tuple_elem_callable_abis=dict_value_tuple_elem_tuple_elem_callable_abis,
                value_tuple_elem_dict_value_callable_abis=dict_value_tuple_elem_dict_value_callable_abis,
            )
        else:
            self._emit_container_free_value(
                container,
                kind,
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "set" else None,
                elem_callable_abi=list_elem_callable_abi,
                elem_list_elem_callable_abi=list_elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=list_elem_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=list_elem_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=list_elem_tuple_elem_dict_value_callable_abis,
                elem_dict_value_callable_abi=list_elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=list_elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=list_elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=list_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=list_elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
        if not self._block_is_terminated():
            self._ret_void()
        self._builder = saved_builder
        return wrapper
