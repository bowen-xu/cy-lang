"""Implement HIR specialization and union dispatch preparation for callable types."""

from __future__ import annotations

import copy
import itertools
from typing import override

from cyc.hir.callable_dispatch import CallableUnionDispatchCase
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirExpression,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase
from cyc.hir.type_identity import semantic_type_key

__all__: list[str] = ["CallableSpecializationTypeCheckMixin"]


class CallableSpecializationTypeCheckMixin(TypeCheckMixinBase):
    """Prepare function specializations and union dispatch required for callable types."""

    @override
    def _prepare_callable_union_dispatch(
        self, declared: HirType, target: HirFunction
    ) -> None:
        declared = self._resolve_type(declared)
        if not isinstance(declared, HirFuncType):
            return
        union_positions: list[tuple[int, HirUnionType]] = []
        for index, param_type in enumerate(declared.params):
            resolved_param_type = self._resolve_type(param_type)
            if isinstance(resolved_param_type, HirUnionType):
                union_positions.append((index, resolved_param_type))
        if not union_positions:
            return
        self._ensure_function_inferred(target)
        params = [
            param
            for param in self._callable_params(target)
            if not param.is_args and not param.is_kwargs
        ]
        callable_param_count = len(declared.params)
        if len(params) < callable_param_count:
            raise self._type_error_cls(f"Cannot assign {target.name} to {declared}")

        cases: list[CallableUnionDispatchCase[HirFunction, HirType]] = []
        member_lists = [union_type.members for _, union_type in union_positions]
        for combo_indices in itertools.product(
            *(range(len(members)) for members in member_lists)
        ):
            combo = tuple(
                member_lists[position][member_index]
                for position, member_index in enumerate(combo_indices)
            )
            concrete_types = dict(zip((index for index, _ in union_positions), combo))
            for index, member_type in concrete_types.items():
                parameter_type = params[index].type_annotation or HirUnresolvedType(
                    name="?"
                )
                self._check_assignable(parameter_type, member_type)
            instance = self._callable_union_instance(target, concrete_types)
            cases.append(
                {
                    "tags": tuple(combo_indices),
                    "types": tuple(combo),
                    "function": instance,
                }
            )
        dispatch_key = semantic_type_key(declared).stable_text()
        target.callable_union_dispatches[dispatch_key] = {
            "type": declared,
            "positions": tuple(index for index, _ in union_positions),
            "cases": cases,
        }

    def _specialize_function_value_for_callable_type(
        self,
        target: HirFunction,
        declared: HirType,
    ) -> HirFunction:
        declared = self._resolve_type(declared)
        if not isinstance(declared, HirFuncType):
            return target
        params = [
            param
            for param in self._callable_params(target)
            if not param.is_args and not param.is_kwargs
        ]
        if len(params) != len(declared.params):
            return target
        concrete_types: dict[str, HirType] = {}
        for param, declared_param in zip(params, declared.params):
            if param.type_annotation is None:
                concrete_types[param.name] = self._callable_runtime_param_type(
                    declared_param
                )
        if not concrete_types:
            return target
        return self._callable_duck_instance(target, concrete_types)

    @override
    def _callable_duck_instance(
        self,
        target: HirFunction,
        concrete_types: dict[str, HirType],
    ) -> HirFunction:
        if not concrete_types:
            return target
        key_parts = "_".join(
            f"{name}_{self._type_key(typ)}"
            for name, typ in sorted(concrete_types.items())
        )
        name = f"{target.name}__duck_{key_parts}"
        existing = next(
            (item for item in self._mono_instances if item.name == name),
            None,
        )
        if existing is not None:
            return existing
        instance = copy.deepcopy(target)
        instance.name = name
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.DUCK_PARAMETER,
            template=target,
        )
        for param in instance.params:
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
        self._clear_inferred_function(instance)
        self._mono_instances.append(instance)
        return instance

    @override
    def _callable_union_instance(
        self,
        target: HirFunction,
        concrete_types: dict[int, HirType],
    ) -> HirFunction:
        if not concrete_types:
            return target
        key_parts = "_".join(
            f"p{index}_{self._type_key(typ)}"
            for index, typ in sorted(concrete_types.items())
        )
        name = f"{target.name}__callable_union_{key_parts}"
        existing = next(
            (item for item in self._mono_instances if item.name == name),
            None,
        )
        if existing is not None:
            return existing
        instance = copy.deepcopy(target)
        instance.name = name
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.UNION_PARAMETER,
            template=target,
        )
        for index, concrete_type in concrete_types.items():
            if index < len(instance.params):
                instance.params[index].type_annotation = copy.deepcopy(concrete_type)
                declaration = instance.params[index].declaration
                if declaration is not None:
                    declaration.type_annotation = instance.params[index].type_annotation
                    declaration.resolved_type = instance.params[index].type_annotation
        self._clear_inferred_function(instance)
        self._mono_instances.append(instance)
        return instance

    @override
    def _function_value_target(self, value: HirExpression) -> HirFunction | None:
        target = value.function_value_target
        if isinstance(target, HirFunction):
            return target
        if not isinstance(value, HirNameRef):
            return None
        if isinstance(value.resolved_def, HirFunction):
            return value.resolved_def
        if isinstance(value.resolved_def, HirVarDecl):
            target = value.resolved_def.function_alias_target
            if isinstance(target, HirFunction):
                return target
        return None
