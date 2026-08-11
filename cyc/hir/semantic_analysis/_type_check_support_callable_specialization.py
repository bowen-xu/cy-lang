"""Type-check support 的 callable_specialization 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.type_identity import semantic_type_key

from cyc.hir.semantic_analysis.type_checks import (
    HirFuncType,
    HirFunction,
    HirNameRef,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    copy,
    itertools,
)


class _TypeCheckSupportCallableSpecialization:
    """封装类型检查的 callable_specialization 能力。"""

    def _prepare_callable_union_dispatch(self, declared: HirType, target: HirFunction) -> None:
        declared = self._resolve_type(declared)
        if not isinstance(declared, HirFuncType):
            return
        union_positions = [
            (index, self._resolve_type(param_type))
            for index, param_type in enumerate(declared.params)
            if isinstance(self._resolve_type(param_type), HirUnionType)
        ]
        if not union_positions:
            return
        self._ensure_function_inferred(target)
        params = [
            param for param in self._callable_params(target)
            if not param.is_args and not param.is_kwargs
        ]
        callable_param_count = len(declared.params)
        if len(params) < callable_param_count:
            raise self._type_error_cls(f"Cannot assign {target.name} to {declared}")

        cases = []
        member_lists = [union_type.members for _, union_type in union_positions]
        for combo_indices in itertools.product(*(range(len(members)) for members in member_lists)):
            combo = tuple(member_lists[position][member_index] for position, member_index in enumerate(combo_indices))
            concrete_types = dict(zip((index for index, _ in union_positions), combo))
            for index, member_type in concrete_types.items():
                self._check_assignable(params[index].type_annotation or HirUnresolvedType(name="?"), member_type)
            instance = self._callable_union_instance(target, concrete_types)
            cases.append({
                "tags": tuple(combo_indices),
                "types": tuple(combo),
                "function": instance,
            })
        dispatch_key = semantic_type_key(declared).stable_text()
        dispatches = getattr(target, "_callable_union_dispatches", {})
        dispatches[dispatch_key] = {
            "type": declared,
            "positions": tuple(index for index, _ in union_positions),
            "cases": cases,
        }
        target._callable_union_dispatches = dispatches

    def _specialize_function_value_for_callable_type(self, target: HirFunction, declared: HirType) -> HirFunction:
        declared = self._resolve_type(declared)
        if not isinstance(declared, HirFuncType):
            return target
        params = [
            param for param in self._callable_params(target)
            if not param.is_args and not param.is_kwargs
        ]
        if len(params) != len(declared.params):
            return target
        concrete_types: dict[str, HirType] = {}
        for param, declared_param in zip(params, declared.params):
            if param.type_annotation is None:
                concrete_types[param.name] = self._callable_runtime_param_type(declared_param)
        if not concrete_types:
            return target
        return self._callable_duck_instance(target, concrete_types)

    def _callable_duck_instance(self, target: HirFunction, concrete_types: dict[str, HirType]) -> HirFunction:
        if not concrete_types:
            return target
        key_parts = "_".join(f"{name}_{self._type_key(typ)}" for name, typ in sorted(concrete_types.items()))
        name = f"{target.name}__duck_{key_parts}"
        existing = next((item for item in getattr(self, "_mono_instances", []) if item.name == name), None)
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
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
        self._clear_inferred_function(instance)
        self._mono_instances.append(instance)
        return instance

    def _callable_union_instance(self, target: HirFunction, concrete_types: dict[int, HirType]) -> HirFunction:
        if not concrete_types:
            return target
        key_parts = "_".join(f"p{index}_{self._type_key(typ)}" for index, typ in sorted(concrete_types.items()))
        name = f"{target.name}__callable_union_{key_parts}"
        existing = next((item for item in getattr(self, "_mono_instances", []) if item.name == name), None)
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
                if getattr(instance.params[index], "_var_decl", None) is not None:
                    instance.params[index]._var_decl.type_annotation = instance.params[index].type_annotation
                    instance.params[index]._var_decl.resolved_type = instance.params[index].type_annotation
        self._clear_inferred_function(instance)
        self._mono_instances.append(instance)
        return instance

    def _function_value_target(self, value) -> HirFunction | None:
        target = getattr(value, "_function_value_target", None)
        if isinstance(target, HirFunction):
            return target
        if not isinstance(value, HirNameRef):
            return None
        if isinstance(value.resolved_def, HirFunction):
            return value.resolved_def
        if isinstance(value.resolved_def, HirVarDecl):
            target = getattr(value.resolved_def, "_function_alias", None)
            if isinstance(target, HirFunction):
                return target
        return None
