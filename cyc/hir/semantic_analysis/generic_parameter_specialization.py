"""Parameter specialization responsibility for generic call inference."""

from __future__ import annotations

import copy

from cyc.hir.declaration_nodes import HirClass, HirFunction
from cyc.hir.expression_nodes import HirExpression
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.semantic_analysis.generic_call_host import GenericCallInferenceMixinBase
from cyc.hir.traversal import clone_hir_subtree
from cyc.hir.type_nodes import HirType, HirUnresolvedType

__all__: list[str] = ["ParameterSpecializationMixin"]


class ParameterSpecializationMixin(GenericCallInferenceMixinBase):
    """Encapsulate specialization and substitution rules for the parameter_specialization phase."""

    def _function_has_duck_params(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool:
        params = (
            func.params[1:]
            if skip_self and func.params and func.params[0].name == "self"
            else func.params
        )
        return any(
            param.type_annotation is None
            for param in params
            if not param.is_args and not param.is_kwargs
        )

    def _monomorphize_duck_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs if kwargs is not None else {}
        params = (
            func.params[1:]
            if skip_self and func.params and func.params[0].name == "self"
            else func.params
        )
        params = [
            param for param in params if not param.is_args and not param.is_kwargs
        ]
        param_args: dict[str, HirExpression] = {}
        for index, arg in enumerate(args):
            if index >= len(params):
                break
            param_args[params[index].name] = arg
        for name, arg in kwargs.items():
            param_args[name] = arg

        concrete_types: dict[str, HirType] = {}
        for param in params:
            if param.type_annotation is not None:
                continue
            arg = param_args.get(param.name)
            if arg is None and param.default is not None:
                arg = param.default
                if arg.resolved_type is None:
                    self._infer_expr(arg)
            if arg is None:
                raise self._type_error_cls(
                    f"Cannot specialize duck parameter {param.name} without an argument"
                )
            arg_type = arg.resolved_type
            if arg_type is None:
                raise self._type_error_cls(
                    f"Cannot infer type for duck parameter {param.name}"
                )
            concrete_types[param.name] = self._resolve_type(arg_type)
        if not concrete_types:
            return None

        type_key = "_".join(
            f"{name}_{self._type_key(typ)}"
            for name, typ in sorted(concrete_types.items())
        )
        key = f"{func.name}__duck_{type_key}"
        existing = next(
            (item for item in self._mono_instances if item.name == key), None
        )
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next(
                (
                    item
                    for item in owner_class.members
                    if isinstance(item, HirFunction) and item.name == key
                ),
                None,
            )
            if existing is not None:
                return existing

        instance = clone_hir_subtree(func, classes=self._classes)
        instance.name = key
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.DUCK_PARAMETER,
            template=func,
        )
        for param in instance.params:
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
        self._clear_inferred_function(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance

    def _function_has_class_constraint_params(
        self,
        func: HirFunction,
        *,
        skip_self: bool = False,
    ) -> bool:
        if func.is_interface_abi:
            return False
        params = (
            func.params[1:]
            if skip_self and func.params and func.params[0].name == "self"
            else func.params
        )
        for param in params:
            if param.type_annotation is None or param.is_args or param.is_kwargs:
                continue
            annotation = self._resolve_type(param.type_annotation)
            if isinstance(annotation, HirUnresolvedType) and annotation.name in self._classes:
                target_cls = self._classes[annotation.name]
                if (
                    target_cls.provenance.is_std_prelude
                    or target_cls.provenance.origin_module_name == "std"
                ) and target_cls.name in {
                    "str",
                    "slice",
                }:
                    continue
                return True
            if self._class_interface_target_has_surface(annotation):
                return True
        return False

    def _monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None:
        kwargs = kwargs if kwargs is not None else {}
        param_offset = (
            1 if skip_self and func.params and func.params[0].name == "self" else 0
        )
        params = [
            param
            for param in func.params[param_offset:]
            if not param.is_args and not param.is_kwargs
        ]
        param_args: dict[str, HirExpression] = {}
        for index, arg in enumerate(args):
            if index >= len(params):
                break
            param_args[params[index].name] = arg
        for name, arg in kwargs.items():
            param_args[name] = arg

        concrete_types: dict[str, HirType] = {}
        for param in params:
            if param.type_annotation is None:
                continue
            annotation = self._resolve_type(param.type_annotation)
            if not (
                (
                    isinstance(annotation, HirUnresolvedType)
                    and annotation.name in self._classes
                )
                or self._class_interface_target_has_surface(annotation)
            ):
                continue
            arg = param_args.get(param.name)
            if arg is None:
                continue
            arg_type = arg.resolved_type
            if arg_type is None:
                self._infer_expr(arg)
                arg_type = arg.resolved_type
            if arg_type is None:
                raise self._type_error_cls(
                    f"Cannot infer type for class-constrained parameter {param.name}"
                )
            arg_type = self._resolve_type(arg_type)
            if (
                not isinstance(arg_type, HirUnresolvedType)
                or arg_type.name not in self._classes
            ):
                continue
            self._check_assignable(annotation, arg_type)
            concrete_types[param.name] = arg_type
        if not concrete_types:
            return None

        type_key = "_".join(
            f"{name}_{self._type_key(typ)}"
            for name, typ in sorted(concrete_types.items())
        )
        key = f"{func.name}__class_{type_key}"
        existing = next(
            (item for item in self._mono_instances if item.name == key), None
        )
        if existing is not None:
            return existing
        if owner_class is not None:
            existing = next(
                (
                    item
                    for item in owner_class.members
                    if isinstance(item, HirFunction) and item.name == key
                ),
                None,
            )
            if existing is not None:
                return existing

        instance = clone_hir_subtree(func, classes=self._classes)
        instance.name = key
        instance.is_template = False
        instance.specialization.mark_instance(
            FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER,
            template=func,
        )
        for param in instance.params:
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if param.declaration is not None:
                    param.declaration.type_annotation = param.type_annotation
                    param.declaration.resolved_type = param.type_annotation
        self._clear_inferred_function(instance)
        if owner_class is not None:
            owner_class.members.append(instance)
        else:
            self._mono_instances.append(instance)
        return instance
