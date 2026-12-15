"""Built-in call and container method inference helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, override

from cyc.grounding.grounded import GroundedFunction
from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.ptr_intrinsic_calls import (
    infer_ptr_attr_call,
    infer_ptr_free_call,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.builtin_call_host import BuiltinCallInferenceHost

    _BuiltinCallInferenceHostBase = BuiltinCallInferenceHost
else:

    class _BuiltinCallInferenceHostBase:
        pass

__all__: list[str] = ["BuiltinCallInferenceMixin"]


class BuiltinCallInferenceMixin(_BuiltinCallInferenceHostBase):
    """Infer built-in functions and container/primitive method calls."""

    def _infer_builtin_name_call(self, expr: HirCall) -> bool:
        name = cast(HirNameRef, expr.callee).name
        if name == "len":
            self._infer_len_call(expr)
            return True
        if name == "enumerate":
            self._infer_enumerate_call(expr)
            return True
        if name == "iter":
            self._infer_iter_call(expr)
            return True
        if name == "range":
            self._infer_range_call(expr)
            return True
        if infer_ptr_free_call(self, expr, name):
            return True
        grounded_type = self._grounded_call_type(name)
        if grounded_type:
            expr.resolved_type = grounded_type
            return True
        return False

    def _infer_builtin_attr_call(self, expr: HirCall) -> bool:
        if infer_ptr_attr_call(self, expr):
            return True
        callee = cast(HirAttr, expr.callee)
        obj_type = callee.obj.resolved_type
        resolved_obj_type = self._resolve_type(obj_type)
        if isinstance(resolved_obj_type, HirCrefType):
            inner_type = self._resolve_type(resolved_obj_type.inner)
            mutating_methods = {"append", "add", "remove"}
            readonly_builtin_methods = {"contains", "values", "items"}
            primitive_method = self._primitive_method_target(
                inner_type, callee.name
            )

            if callee.name in mutating_methods:
                raise self._type_error_cls("Cannot call non-const method through cref")
            if (
                callee.name not in readonly_builtin_methods
                and primitive_method is False
            ):
                return False

            callee.obj = self._coerce_cref_rvalue(callee.obj)
            obj_type = callee.obj.resolved_type
            resolved_obj_type = self._resolve_type(obj_type)

        if isinstance(resolved_obj_type, HirListType) and callee.name == "append":
            self._infer_list_append(expr, resolved_obj_type)
            return True
        if isinstance(resolved_obj_type, HirSetType) and callee.name == "add":
            self._infer_set_add(expr, resolved_obj_type)
            return True
        if (
            isinstance(
                resolved_obj_type,
                (HirListType, HirArrayType, HirTupleType, HirDictType, HirSetType),
            )
            and callee.name == "contains"
        ):
            self._infer_contains(expr, resolved_obj_type)
            return True
        if (
            isinstance(resolved_obj_type, (HirDictType, HirSetType))
            and callee.name == "remove"
        ):
            self._infer_remove(expr, resolved_obj_type)
            return True
        if isinstance(resolved_obj_type, HirDictType) and callee.name in {
            "values",
            "items",
        }:
            self._infer_dict_view_call(expr, resolved_obj_type)
            return True

        primitive_method = self._primitive_method_function(obj_type, callee.name, expr.args)
        if primitive_method is not False:
            if primitive_method is None:
                raise self._type_error_cls(
                    f"No overload of primitive method {callee.name} matches arguments"
                )
            if not isinstance(primitive_method, GroundedFunction):
                raise self._type_error_cls(
                    f"Invalid primitive method metadata for {callee.name}"
                )
            expr.resolved_type = self._grounded_return_type(primitive_method.return_type)
            return True
        return False

    @override
    def _infer_len_call(self, expr: HirCall) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            raise self._type_error_cls("len expects exactly one positional argument")
        original_arg = expr.args[0]
        expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
        arg_type = self._resolve_type(expr.args[0].resolved_type)
        if arg_type is None:
            raise self._type_error_cls("len argument has no inferred type")
        if (
            isinstance(arg_type, HirPrimitiveType)
            and arg_type.kind == PrimitiveKind.STR
        ):
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
            return
        if isinstance(
            arg_type, (HirListType, HirArrayType, HirTupleType, HirDictType, HirSetType)
        ) or self._is_dict_view_type(arg_type):
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
            return
        len_method = self._len_protocol_method(original_arg, arg_type)
        if len_method is None:
            sequence_methods = self._sequence_protocol_methods(arg_type)
            if sequence_methods is not None:
                len_method, _ = sequence_methods
        if len_method is not None:
            if len_method.return_type is None:
                raise self._type_error_cls("sequence __len__ has no return type")
            self._check_assignable(
                HirPrimitiveType(kind=PrimitiveKind.INT64),
                self._resolve_type(len_method.return_type),
            )
            expr.resolved_func = len_method
            if expr.args[0] is not original_arg:
                expr.cref_protocol_receiver = original_arg
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
            return
        raise self._type_error_cls(f"len is not supported for {arg_type}")

    @override
    def _infer_enumerate_call(self, expr: HirCall) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            raise self._type_error_cls(
                "enumerate expects exactly one positional argument"
            )
        original_arg = expr.args[0]
        expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
        if expr.args[0] is not original_arg:
            expr.cref_protocol_receiver = original_arg
        arg_type = self._resolve_type(expr.args[0].resolved_type)
        if arg_type is None:
            raise self._type_error_cls("enumerate argument has no inferred type")
        if self._is_supported_for_iterable_type(arg_type):
            expr.resolved_type = HirUnresolvedType(name="enumerate")
            return
        if self._iterator_protocol_methods(arg_type):
            expr.resolved_type = HirUnresolvedType(name="enumerate")
            return
        if self._sequence_protocol_methods(arg_type):
            expr.resolved_type = HirUnresolvedType(name="enumerate")
            return
        raise self._type_error_cls(
            "enumerate currently supports list[T], array[T, N], tuple[...], "
            + "dict[K, V], dict.values(), dict.items(), set[T], sequence protocol "
            + "objects, and iterator protocol objects"
        )

    @override
    def _infer_iter_call(self, expr: HirCall) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            raise self._type_error_cls("iter expects exactly one positional argument")
        original_arg = expr.args[0]
        expr.args[0] = self._coerce_cref_rvalue(expr.args[0])
        arg_type = self._resolve_type(expr.args[0].resolved_type)
        if arg_type is None:
            raise self._type_error_cls("iter argument has no inferred type")
        iterator_methods = self._iterator_protocol_methods(arg_type)
        if iterator_methods:
            iter_method, _ = iterator_methods
            expr.resolved_func = iter_method
            if expr.args[0] is not original_arg:
                expr.cref_protocol_receiver = original_arg
            expr.resolved_type = (
                self._resolve_type(iter_method.return_type)
                if iter_method.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            return
        if isinstance(arg_type, HirListType):
            expr.resolved_type = self._list_iterator_type(arg_type)
            return
        if isinstance(arg_type, HirArrayType):
            expr.resolved_type = self._array_iterator_type(arg_type)
            return
        if isinstance(arg_type, HirTupleType):
            expr.resolved_type = self._tuple_iterator_type(arg_type)
            return
        if isinstance(arg_type, HirDictType):
            expr.resolved_type = self._dict_iterator_type(arg_type)
            return
        if isinstance(arg_type, HirSetType):
            expr.resolved_type = self._set_iterator_type(arg_type)
            return
        if isinstance(arg_type, HirUnresolvedType) and self._is_dict_view_type(arg_type):
            expr.resolved_type = self._dict_view_iterator_type(arg_type)
            return
        raise self._type_error_cls(
            "iter currently supports list[T], array[T, N], tuple[...], dict[K, V], "
            + "dict views, set[T], and class/ref/cref/vref objects with __iter__ "
            + "and __next__"
        )

    @override
    def _infer_range_call(self, expr: HirCall) -> None:
        if len(expr.args) not in (1, 2, 3) or expr.kwargs:
            raise self._type_error_cls(
                "range expects range(stop), range(start, stop), or range(start, stop, step)"
            )
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for arg in expr.args:
            arg_type = arg.resolved_type
            if arg_type is None:
                raise self._type_error_cls("range argument has no inferred type")
            self._check_assignable(int64_type, arg_type)
        expr.resolved_type = HirUnresolvedType(name="range")

    @override
    def _infer_list_append(self, expr: HirCall, list_type: HirListType) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            raise self._type_error_cls(
                "list.append expects exactly one positional argument"
            )
        expr.args[0] = self._coerce_storage_value(expr.args[0], list_type.inner)
        arg_type = expr.args[0].resolved_type
        if arg_type is None:
            raise self._type_error_cls("list.append argument has no inferred type")
        self._check_assignable(list_type.inner, arg_type)
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    @override
    def _infer_set_add(self, expr: HirCall, set_type: HirSetType) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            raise self._type_error_cls(
                "set.add expects exactly one positional argument"
            )
        self._check_hashable_runtime_type(set_type.inner, "set element")
        expr.args[0] = self._coerce_storage_value(expr.args[0], set_type.inner)
        arg_type = expr.args[0].resolved_type
        if arg_type is None:
            raise self._type_error_cls("set.add argument has no inferred type")
        self._check_assignable(set_type.inner, arg_type)
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _infer_contains(
        self,
        expr: HirCall,
        collection_type: HirListType
        | HirArrayType
        | HirTupleType
        | HirDictType
        | HirSetType,
    ) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            callee = cast(HirAttr, expr.callee)
            raise self._type_error_cls(
                f"{callee.name} expects exactly one positional argument"
            )
        if isinstance(collection_type, HirDictType):
            key_type = collection_type.key
            self._check_hashable_runtime_type(key_type, "dict key")
            expr.args[0] = self._coerce_storage_value(expr.args[0], key_type)
            arg_type = expr.args[0].resolved_type
            if arg_type is None:
                raise self._type_error_cls("contains argument has no inferred type")
            self._check_assignable(key_type, arg_type)
        elif isinstance(collection_type, HirSetType):
            key_type = collection_type.inner
            self._check_hashable_runtime_type(key_type, "set element")
            expr.args[0] = self._coerce_storage_value(expr.args[0], key_type)
            arg_type = expr.args[0].resolved_type
            if arg_type is None:
                raise self._type_error_cls("contains argument has no inferred type")
            self._check_assignable(key_type, arg_type)
        elif isinstance(collection_type, (HirListType, HirArrayType)):
            arg_type = expr.args[0].resolved_type
            if arg_type is None:
                raise self._type_error_cls("contains argument has no inferred type")
            self._check_assignable(collection_type.inner, arg_type)
        else:
            arg_type = expr.args[0].resolved_type
            if arg_type is None:
                raise self._type_error_cls("contains argument has no inferred type")
            self._check_tuple_membership_comparable(
                arg_type, collection_type
            )
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)

    @override
    def _infer_remove(
        self, expr: HirCall, collection_type: HirDictType | HirSetType
    ) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            callee = cast(HirAttr, expr.callee)
            raise self._type_error_cls(
                f"{callee.name} expects exactly one positional argument"
            )
        key_type = (
            collection_type.key
            if isinstance(collection_type, HirDictType)
            else collection_type.inner
        )
        self._check_hashable_runtime_type(
            key_type,
            "dict key" if isinstance(collection_type, HirDictType) else "set element",
        )
        expr.args[0] = self._coerce_storage_value(expr.args[0], key_type)
        arg_type = expr.args[0].resolved_type
        if arg_type is None:
            raise self._type_error_cls("remove argument has no inferred type")
        self._check_assignable(key_type, arg_type)
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)

    @override
    def _infer_dict_view_call(self, expr: HirCall, dict_type: HirDictType) -> None:
        callee = cast(HirAttr, expr.callee)
        if expr.args or expr.kwargs:
            raise self._type_error_cls(f"dict.{callee.name} expects no arguments")
        expr.resolved_type = self._dict_view_type(dict_type, callee.name)

    @override
    def _infer_alloc_call(self, expr: HirCall) -> None:
        if len(expr.args) != 2 or expr.kwargs:
            raise self._type_error_cls("alloc expects alloc(Type, count)")
        type_arg = expr.args[0]
        type_arg_type = self._resolve_type(type_arg.resolved_type)
        if not isinstance(type_arg_type, HirTypeObjectType):
            raise self._type_error_cls("alloc first argument must be a type object")
        count_type = self._resolve_type(expr.args[1].resolved_type)
        if count_type is None:
            raise self._type_error_cls("alloc count has no inferred type")
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), count_type)
        elem_type = self._resolve_type(type_arg_type.inner)
        expr.alloc_element_type = elem_type
        expr.resolved_type = HirRefType(inner=elem_type)

    @override
    def _infer_dealloc_call(self, expr: HirCall) -> None:
        if len(expr.args) != 1 or expr.kwargs:
            raise self._type_error_cls("dealloc expects exactly one ref argument")
        ref_type = self._resolve_type(expr.args[0].resolved_type)
        if not isinstance(ref_type, HirRefType):
            raise self._type_error_cls("dealloc argument must be ref[T]")
        expr.dealloc_reference_type = ref_type
        expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    @override
    def _grounded_call_type(self, name: str) -> HirType | None:
        grounded = self._grounding.function(name)
        if grounded is None:
            return None
        return self._grounded_return_type(grounded.return_type)

    @override
    def _primitive_method_target(
        self,
        obj_type: HirType | None,
        method_name: str,
    ) -> str | None | bool:
        if not isinstance(obj_type, HirPrimitiveType):
            return False
        return self._grounding.primitive_method(obj_type.kind.name.lower(), method_name)

    @override
    def _primitive_method_function(
        self,
        obj_type: HirType | None,
        method_name: str,
        args: list[HirExpression],
    ) -> GroundedFunction | None | bool:
        if not isinstance(obj_type, HirPrimitiveType):
            return False
        arg_type_names: list[str] = []
        for arg in args:
            arg_type = self._resolve_type(arg.resolved_type)
            if not isinstance(arg_type, HirPrimitiveType):
                return None
            arg_type_names.append(arg_type.kind.name.lower())
        return self._grounding.primitive_method_function(
            obj_type.kind.name.lower(),
            method_name,
            tuple(arg_type_names),
        )

    @override
    def _grounded_return_type(self, name: str) -> HirType | None:
        if name == "uref":
            return HirUrefType()
        primitive = {
            "int8": PrimitiveKind.INT8,
            "int16": PrimitiveKind.INT16,
            "int32": PrimitiveKind.INT32,
            "int64": PrimitiveKind.INT64,
            "uint8": PrimitiveKind.UINT8,
            "uint16": PrimitiveKind.UINT16,
            "uint32": PrimitiveKind.UINT32,
            "uint64": PrimitiveKind.UINT64,
            "float32": PrimitiveKind.FLOAT32,
            "float64": PrimitiveKind.FLOAT64,
            "bool": PrimitiveKind.BOOL,
            "str": PrimitiveKind.STR,
            "None": PrimitiveKind.NONETYPE,
            "NoneType": PrimitiveKind.NONETYPE,
        }.get(name)
        if primitive is None:
            return None
        return self._resolve_type(HirPrimitiveType(kind=primitive))
