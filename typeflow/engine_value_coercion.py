"""TypeFlow value and callable coercion responsibilities."""

from __future__ import annotations

__all__ = ["ValueCoercion"]

from dataclasses import replace
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    FLOAT_PRIMITIVES,
    INTEGER_PRIMITIVES,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _ValueCoercionHost(Protocol):
    """Minimal host collaboration contract required for value/callable coercion."""

    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _resolve_annotation_storage(self, annotation: str) -> str: ...

    def _type_assignable_to(
        self,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool: ...

    def _lookup_class_by_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _class_mro(
        self, class_def: ClassDef, stack: tuple[str, ...] = ()
    ) -> tuple[ClassDef, ...]: ...

    def _class_name_matches(self, class_def: ClassDef, name: str) -> bool: ...

    def _infer_callable_candidate(
        self,
        function: FunctionDef,
        captured_env: TypeEnv,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        call_env: TypeEnv | None = None,
        *,
        materialization_site: str | None = None,
    ) -> AbstractValue: ...

    def _primitive_is_numeric(self, typ: TypeKey) -> bool: ...

    def _integer_literal_fits_primitive(self, value: int, typ: TypeKey) -> bool: ...

    def _types_have_equivalent_class_identity(
        self, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool: ...

    def _type_set_assignable_to(
        self,
        actual: TypeSet,
        expected: str,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool: ...

    def _type_assignable_to_any(
        self,
        actual_type: TypeKey,
        expected_members: tuple[TypeKey, ...],
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool: ...

    def _type_equivalent_for_overlap(
        self, left_type: TypeKey, right_type: TypeKey
    ) -> bool: ...

    def _type_object_storage_coercion_preserves_witness(
        self, actual: TypeSet, expected_members: tuple[TypeKey, ...]
    ) -> bool: ...

    def _type_object_targets_share_class_identity(
        self, actual_target: TypeKey, expected_target: TypeKey
    ) -> bool: ...

    def _callable_id_assignable_to_type(
        self, callable_id: str, expected_type: TypeKey
    ) -> bool: ...

    def _abstract_value_for_callable_param_type(
        self, param_type: TypeKey
    ) -> AbstractValue: ...

    def _coerce_numeric_literal_to_declared_primitive(
        self, expected_members: tuple[TypeKey, ...], actual: AbstractValue
    ) -> AbstractValue | None: ...


class ValueCoercion:
    """Handle type-object, callable, numeric, and container value coercion."""

    def _coerce_ilist_list_storage(
        self: _ValueCoercionHost, expected: str, actual: AbstractValue
    ) -> AbstractValue | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        expected_members = annotation_members(expected)
        if len(expected_members) != 1:
            return None
        expected_type = expected_members[0]
        if (
            expected_type.kind not in {TypeKind.LIST, TypeKind.ILIST}
            or not expected_type.args
        ):
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if not all(
            member.kind in {TypeKind.LIST, TypeKind.ILIST}
            and member.args
            and type_assignable_to(member.args[0], expected_type.args[0])
            and type_assignable_to(expected_type.args[0], member.args[0])
            for member in actual.type_set.members
        ):
            return None
        coerced = AbstractValue.from_type_set(
            TypeSet.of(expected_type),
            storage_type=expected,
            object_ids=actual.object_ids,
            contained_object_ids=actual.contained_object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"declared storage {expected}",
        )
        return replace(coerced, const_value=actual.const_value)

    def _ref_type_storage_upcastable(
        self: _ValueCoercionHost, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_mro = (
            # Cross-responsibility host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        class_name_matches = (
            # Cross-responsibility host contract.
            self._class_name_matches  # pyright: ignore[reportPrivateUsage]
        )
        if (
            actual_type.kind != expected_type.kind
            or not actual_type.args
            or not expected_type.args
        ):
            return False
        actual_inner = actual_type.args[0]
        expected_inner = expected_type.args[0]
        if actual_inner.kind != TypeKind.CLASS or expected_inner.kind != TypeKind.CLASS:
            return False
        class_def = lookup_class_by_name(str(actual_inner))
        if class_def is None:
            return False
        mro = class_mro(class_def)
        for index, base in enumerate(mro):
            if index > 1 and class_name_matches(base, str(expected_inner)):
                return True
        return False

    def _coerce_type_object_to_declared_storage(
        self: _ValueCoercionHost, expected: str, actual: AbstractValue
    ) -> AbstractValue | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        type_object_storage_coercion_preserves_witness = (
            # Cross-responsibility host contract.
            self._type_object_storage_coercion_preserves_witness  # pyright: ignore[reportPrivateUsage]
        )
        expected_members = annotation_members(expected)
        if not expected_members or any(
            member.kind != TypeKind.TYPE_OBJECT for member in expected_members
        ):
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if any(
            member.kind != TypeKind.TYPE_OBJECT for member in actual.type_set.members
        ):
            return None
        if not type_set_assignable_to(actual.type_set, expected):
            return None
        if not type_object_storage_coercion_preserves_witness(
            actual.type_set, expected_members
        ):
            return None
        const_value = actual.const_value
        coerced_type_set = actual.type_set
        if len(expected_members) == 1:
            coerced_type_set = TypeSet.of(expected_members[0])
            if expected_members[0].args:
                const_value = str(expected_members[0].args[0])
        coerced = AbstractValue.from_type_set(
            coerced_type_set,
            storage_type=expected,
            object_ids=actual.object_ids,
            contained_object_ids=actual.contained_object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
            origin=f"declared type-object storage {expected}",
        )
        return replace(coerced, const_value=const_value)

    def _type_object_storage_coercion_preserves_witness(
        self: _ValueCoercionHost,
        actual: TypeSet,
        expected_members: tuple[TypeKey, ...],
    ) -> bool:
        type_object_targets_share_class_identity = (
            # Cross-responsibility host contract.
            self._type_object_targets_share_class_identity  # pyright: ignore[reportPrivateUsage]
        )
        if actual.is_top or actual.is_bottom:
            return False
        for actual_member in actual.members:
            if actual_member.kind != TypeKind.TYPE_OBJECT or not actual_member.args:
                return False
            actual_target = actual_member.args[0]
            if not any(
                expected.kind == TypeKind.TYPE_OBJECT
                and expected.args
                and type_object_targets_share_class_identity(
                    actual_target, expected.args[0]
                )
                for expected in expected_members
            ):
                return False
        return True

    def _type_object_targets_share_class_identity(
        self: _ValueCoercionHost, actual_target: TypeKey, expected_target: TypeKey
    ) -> bool:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        if (
            actual_target.kind != TypeKind.CLASS
            or expected_target.kind != TypeKind.CLASS
        ):
            return False
        return lookup_class_by_name(str(actual_target)) is lookup_class_by_name(
            str(expected_target)
        )

    def _callable_value_assignable_to_expected(
        self: _ValueCoercionHost, actual: AbstractValue, expected: str
    ) -> bool:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        callable_id_assignable_to_type = (
            # Cross-responsibility host contract.
            self._callable_id_assignable_to_type  # pyright: ignore[reportPrivateUsage]
        )
        if not actual.callable_ids:
            return False
        expected_members = annotation_members(expected)
        if not expected_members or any(
            member.kind != TypeKind.CALLABLE or not member.args
            for member in expected_members
        ):
            return False
        for callable_id in actual.callable_ids:
            if not any(
                callable_id_assignable_to_type(callable_id, member)
                for member in expected_members
            ):
                return False
        return True

    def _callable_id_assignable_to_type(
        self: _ValueCoercionHost, callable_id: str, expected_type: TypeKey
    ) -> bool:
        lambda_defs = (
            # Cross-responsibility host contract.
            self._lambda_defs  # pyright: ignore[reportPrivateUsage]
        )
        abstract_value_for_callable_param_type = (
            # Cross-responsibility host contract.
            self._abstract_value_for_callable_param_type  # pyright: ignore[reportPrivateUsage]
        )
        infer_callable_candidate = (
            # Cross-responsibility host contract.
            self._infer_callable_candidate  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        function_info = lambda_defs.get(callable_id)
        if (
            function_info is None
            or expected_type.kind != TypeKind.CALLABLE
            or not expected_type.args
        ):
            return False
        function, captured_env = function_info
        param_types = expected_type.args[:-1]
        return_type = expected_type.args[-1]
        if len(function.params) != len(param_types):
            return False
        args = [
            abstract_value_for_callable_param_type(param_type)
            for param_type in param_types
        ]
        try:
            result = infer_callable_candidate(
                function,
                captured_env,
                args,
                None,
                None,
                materialization_site=f"callable-check:{callable_id}:{expected_type}",
            )
        except TypeFlowError:
            return False
        return type_set_assignable_to(result.type_set, str(return_type))

    def _abstract_value_for_callable_param_type(
        self, param_type: TypeKey
    ) -> AbstractValue:
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(param_type)),
            storage_type=str(param_type),
            origin=f"callable param {param_type}",
        )

    def _owned_value_assignable_to_ref(
        self: _ValueCoercionHost, expected: str, actual: AbstractValue
    ) -> bool:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        expected_members = annotation_members(expected)
        if len(expected_members) != 1:
            return False
        expected_type = expected_members[0]
        if (
            expected_type.kind not in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF}
            or not expected_type.args
        ):
            return False
        if actual.type_set.is_top:
            return True
        if actual.type_set.is_bottom:
            return False
        inner_storage = str(expected_type.args[0])
        return type_set_assignable_to(actual.type_set, inner_storage)

    def _coerce_numeric_literal_to_declared_primitive(
        self: _ValueCoercionHost,
        expected_members: tuple[TypeKey, ...],
        actual: AbstractValue,
    ) -> AbstractValue | None:
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        integer_literal_fits_primitive = (
            # Cross-responsibility host contract.
            self._integer_literal_fits_primitive  # pyright: ignore[reportPrivateUsage]
        )
        if len(expected_members) != 1 or actual.const_value is UNKNOWN_CONST:
            return None
        expected = expected_members[0]
        if expected.kind != TypeKind.PRIMITIVE or not primitive_is_numeric(expected):
            return None
        if (
            expected in INTEGER_PRIMITIVES
            and actual.type_set.is_singleton
            and actual.type_set.singleton == parse_type("int64")
        ):
            if not isinstance(actual.const_value, int) or isinstance(
                actual.const_value, bool
            ):
                return None
            if not integer_literal_fits_primitive(actual.const_value, expected):
                raise TypeFlowError(
                    f"integer literal {actual.const_value} does not fit {expected}"
                )
            return replace(
                AbstractValue.of_type(
                    expected,
                    const_value=actual.const_value,
                    origin=f"declared storage {expected}",
                ),
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                callable_ids=actual.callable_ids,
            )
        if (
            expected in FLOAT_PRIMITIVES
            and actual.type_set.is_singleton
            and actual.type_set.singleton == parse_type("float64")
        ):
            if not isinstance(actual.const_value, float):
                return None
            return replace(
                AbstractValue.of_type(
                    expected,
                    const_value=actual.const_value,
                    origin=f"declared storage {expected}",
                ),
                object_ids=actual.object_ids,
                contained_object_ids=actual.contained_object_ids,
                ref_targets=actual.ref_targets,
                borrow_targets=actual.borrow_targets,
                lvalue_targets=actual.lvalue_targets,
                local_ref_targets=actual.local_ref_targets,
                callable_ids=actual.callable_ids,
            )
        return None

    def _coerce_numeric_value_to_declared_primitive(
        self: _ValueCoercionHost,
        expected_members: tuple[TypeKey, ...],
        actual: AbstractValue,
    ) -> AbstractValue | None:
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        coerce_numeric_literal_to_declared_primitive = (
            # Cross-responsibility host contract.
            self._coerce_numeric_literal_to_declared_primitive  # pyright: ignore[reportPrivateUsage]
        )
        if len(expected_members) != 1:
            return None
        expected = expected_members[0]
        if expected.kind != TypeKind.PRIMITIVE or not primitive_is_numeric(expected):
            return None
        if actual.type_set.is_top or actual.type_set.is_bottom:
            return None
        if not all(
            member.kind == TypeKind.PRIMITIVE and primitive_is_numeric(member)
            for member in actual.type_set.members
        ):
            return None
        literal = coerce_numeric_literal_to_declared_primitive(expected_members, actual)
        if literal is not None:
            return literal
        const_value = UNKNOWN_CONST
        if (
            actual.const_value is not UNKNOWN_CONST
            and actual.type_set.is_singleton
            and actual.type_set.singleton == expected
        ):
            const_value = actual.const_value
        coerced = AbstractValue.of_type(
            str(expected),
            const_value=const_value,
            origin=f"declared numeric storage {expected}",
        )
        return replace(
            coerced,
            object_ids=actual.object_ids,
            contained_object_ids=actual.contained_object_ids,
            ref_targets=actual.ref_targets,
            borrow_targets=actual.borrow_targets,
            lvalue_targets=actual.lvalue_targets,
            local_ref_targets=actual.local_ref_targets,
            param_ref_targets=actual.param_ref_targets,
            callable_ids=actual.callable_ids,
        )

    def _empty_container_assignable_to(
        self: _ValueCoercionHost, actual: AbstractValue, expected: str
    ) -> bool:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if actual.const_value != ():
            return False
        if (
            actual.type_set.is_top
            or actual.type_set.is_bottom
            or len(actual.type_set.members) != 1
        ):
            return False
        actual_type = next(iter(actual.type_set.members))
        if actual_type.kind not in {TypeKind.LIST, TypeKind.SET, TypeKind.DICT}:
            return False
        if not all(arg.kind == TypeKind.UNKNOWN for arg in actual_type.args):
            return False
        expected_members = annotation_members(expected)
        if (
            actual_type.kind == TypeKind.LIST
            and expected_members
            and all(member.kind == TypeKind.ILIST for member in expected_members)
        ):
            return True
        return bool(expected_members) and all(
            member.kind == actual_type.kind for member in expected_members
        )

    def _type_set_assignable_to(
        self: _ValueCoercionHost,
        actual: TypeSet,
        expected: str,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        resolve_annotation_storage = (
            # Cross-responsibility host contract.
            self._resolve_annotation_storage  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to_any = (
            # Cross-responsibility host contract.
            self._type_assignable_to_any  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if actual.is_bottom:
            return True
        if actual.is_top:
            return True
        expected_storage = parse_type(resolve_annotation_storage(expected))
        for actual_type in actual.members:
            if type_assignable_to(
                actual_type,
                expected_storage,
                allow_storage_container_variance=allow_storage_container_variance,
            ):
                continue
            if type_assignable_to_any(
                actual_type,
                annotation_members(expected),
                allow_storage_container_variance=allow_storage_container_variance,
            ):
                continue
            return False
        return True

    def _type_sets_may_overlap(
        self: _ValueCoercionHost, left: TypeSet, right: TypeSet
    ) -> bool:
        type_equivalent_for_overlap = (
            # Cross-responsibility host contract.
            self._type_equivalent_for_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if left.is_bottom or right.is_bottom:
            return False
        if left.is_top or right.is_top:
            return True
        return any(
            type_equivalent_for_overlap(left_type, right_type)
            for left_type in left.members
            for right_type in right.members
        )

    def _type_equivalent_for_overlap(
        self: _ValueCoercionHost, left_type: TypeKey, right_type: TypeKey
    ) -> bool:
        types_have_equivalent_class_identity = (
            # Cross-responsibility host contract.
            self._types_have_equivalent_class_identity  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if left_type == right_type:
            return True
        if types_have_equivalent_class_identity(left_type, right_type):
            return True
        if type_assignable_to(left_type, right_type):
            return True
        return bool(type_assignable_to(right_type, left_type))

    def _annotation_assignable_to(
        self: _ValueCoercionHost, actual: str, expected: str
    ) -> bool:
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        return type_set_assignable_to(
            TypeSet.from_iterable(annotation_members(actual)), expected
        )

    def _type_assignable_to_any(
        self: _ValueCoercionHost,
        actual_type: TypeKey,
        expected_members: tuple[TypeKey, ...],
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool:
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        return any(
            type_assignable_to(
                actual_type,
                expected,
                allow_storage_container_variance=allow_storage_container_variance,
            )
            for expected in expected_members
        )
