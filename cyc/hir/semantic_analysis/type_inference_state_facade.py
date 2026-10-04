"""Function-session property facade for HIR type inference collaborators."""

from __future__ import annotations

from cyc.hir.nodes import HirClass, HirFunction, HirGenericParam, HirType
from cyc.hir.semantic_analysis.call_contract import GenericClassInstanceKey
from cyc.hir.semantic_analysis.type_inference_session import TypeInferenceState

__all__: list[str] = ["TypeInferenceStateFacade"]


class TypeInferenceStateFacade:
    """Expose function-level inference state owned by ``TypeInferenceState``."""

    @property
    def _state(self) -> TypeInferenceState:
        """Return the function-session state supplied by the root."""

        raise NotImplementedError

    @_state.setter
    def _state(self, value: TypeInferenceState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _assigned(self) -> set[str]:
        return self._state.assigned

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._state.assigned = value

    @property
    def _deleted_refs(self) -> set[str]:
        return self._state.deleted_refs

    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None:
        self._state.deleted_refs = value

    @property
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._state.destructor_local_constructor_receivers

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._state.destructor_local_constructor_receivers = value

    @property
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._state.destructor_self_ref_receivers

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._state.destructor_self_ref_receivers = value

    @property
    def _allow_builtin_exception_constructor_call(self) -> bool:
        return self._state.allow_builtin_exception_constructor_call

    @_allow_builtin_exception_constructor_call.setter
    def _allow_builtin_exception_constructor_call(self, value: bool) -> None:
        self._state.allow_builtin_exception_constructor_call = value

    @property
    def _allow_destructor_exception_constructor_call(self) -> bool:
        return self._state.allow_destructor_exception_constructor_call

    @_allow_destructor_exception_constructor_call.setter
    def _allow_destructor_exception_constructor_call(self, value: bool) -> None:
        self._state.allow_destructor_exception_constructor_call = value

    @property
    def _generic_class_instances(self) -> dict[GenericClassInstanceKey, HirClass]:
        return self._state.generic_class_instances

    @_generic_class_instances.setter
    def _generic_class_instances(
        self, value: dict[GenericClassInstanceKey, HirClass]
    ) -> None:
        self._state.generic_class_instances = value

    @property
    def _mono_instances(self) -> list[HirFunction]:
        return self._state.mono_instances

    @_mono_instances.setter
    def _mono_instances(self, value: list[HirFunction]) -> None:
        self._state.mono_instances = value

    @property
    def _current_return_type(self) -> HirType | None:
        return self._state.current_return_type

    @_current_return_type.setter
    def _current_return_type(self, value: HirType | None) -> None:
        self._state.current_return_type = value

    @property
    def _current_return_constraint_type(self) -> HirType | None:
        return self._state.current_return_constraint_type

    @_current_return_constraint_type.setter
    def _current_return_constraint_type(self, value: HirType | None) -> None:
        self._state.current_return_constraint_type = value

    @property
    def _current_return_closed_abi(self) -> bool:
        return self._state.current_return_closed_abi

    @_current_return_closed_abi.setter
    def _current_return_closed_abi(self, value: bool) -> None:
        self._state.current_return_closed_abi = value

    @property
    def _infer_current_return_type(self) -> bool:
        return self._state.infer_current_return_type

    @_infer_current_return_type.setter
    def _infer_current_return_type(self, value: bool) -> None:
        self._state.infer_current_return_type = value

    @property
    def _infer_current_return_none_seen(self) -> bool:
        return self._state.infer_current_return_none_seen

    @_infer_current_return_none_seen.setter
    def _infer_current_return_none_seen(self, value: bool) -> None:
        self._state.infer_current_return_none_seen = value

    @property
    def _current_class(self) -> HirClass | None:
        return self._state.current_class

    @_current_class.setter
    def _current_class(self, value: HirClass | None) -> None:
        self._state.current_class = value

    @property
    def _current_function(self) -> HirFunction | None:
        return self._state.current_function

    @_current_function.setter
    def _current_function(self, value: HirFunction | None) -> None:
        self._state.current_function = value

    @property
    def _const_method_self(self) -> bool:
        return self._state.const_method_self

    @_const_method_self.setter
    def _const_method_self(self, value: bool) -> None:
        self._state.const_method_self = value

    @property
    def _current_generic_params(self) -> list[HirGenericParam]:
        return self._state.current_generic_params

    @_current_generic_params.setter
    def _current_generic_params(self, value: list[HirGenericParam]) -> None:
        self._state.current_generic_params = value

    @property
    def _inferred_functions(self) -> set[int]:
        return self._state.inferred_functions

    @_inferred_functions.setter
    def _inferred_functions(self, value: set[int]) -> None:
        self._state.inferred_functions = value

    @property
    def _inferring_functions(self) -> set[int]:
        return self._state.inferring_functions

    @_inferring_functions.setter
    def _inferring_functions(self, value: set[int]) -> None:
        self._state.inferring_functions = value

    @property
    def _inferred_classes(self) -> set[int]:
        return self._state.inferred_classes

    @_inferred_classes.setter
    def _inferred_classes(self, value: set[int]) -> None:
        self._state.inferred_classes = value

    @property
    def _inferring_classes(self) -> set[int]:
        return self._state.inferring_classes

    @_inferring_classes.setter
    def _inferring_classes(self, value: set[int]) -> None:
        self._state.inferring_classes = value

    @property
    def _inferred_protocols(self) -> set[int]:
        return self._state.inferred_protocols

    @_inferred_protocols.setter
    def _inferred_protocols(self, value: set[int]) -> None:
        self._state.inferred_protocols = value

    @property
    def _inferring_protocols(self) -> set[int]:
        return self._state.inferring_protocols

    @_inferring_protocols.setter
    def _inferring_protocols(self, value: set[int]) -> None:
        self._state.inferring_protocols = value

    @property
    def _except_depth(self) -> int:
        return self._state.except_depth

    @_except_depth.setter
    def _except_depth(self, value: int) -> None:
        self._state.except_depth = value

    @property
    def _match_narrowing_stack(self) -> list[dict[str, HirType]]:
        return self._state.match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, HirType]]) -> None:
        self._state.match_narrowing_stack = value

    @property
    def _unpack_temp_counter(self) -> int:
        return self._state.unpack_temp_counter

    @_unpack_temp_counter.setter
    def _unpack_temp_counter(self, value: int) -> None:
        self._state.unpack_temp_counter = value

    def _next_unpack_temp_counter(self) -> int:
        """Allocate the next synthetic call-unpack temporary counter."""

        counter = self._state.unpack_temp_counter
        self._state.unpack_temp_counter = counter + 1
        return counter
