"""Call-expression inference helpers."""

import copy

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import *
from cyc.mir.exception_abi import function_uses_exception_abi, method_uses_exception_abi
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads, resolve_call_overload

BUILTIN_CALL_NAMES = {"range", "len", "enumerate", "iter"}


class CallExpressionInferenceMixin:
    """Infer function, method, constructor, and pointer-load call expressions."""

    def _infer_call_expr(self, expr: HirCall) -> None:
        self._infer_expr(expr.callee)
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)

        if self._infer_nullary_ref_load(expr):
            return

        type_object_class = self._type_object_expr_constructor_class(expr.callee)
        if type_object_class is not None:
            expr._type_object_constructor_class = type_object_class
            self._infer_constructor_call_expr(expr, type_object_class)
            return

        variant_type_object_cases = self._variant_type_object_constructor_cases(expr)
        if variant_type_object_cases:
            expr._variant_type_object_constructor_cases = variant_type_object_cases
            expr.resolved_type = variant_type_object_cases[0]["result_variant_type"]
            return

        if isinstance(expr.callee, HirAttr):
            self._infer_attr_call_expr(expr)
        elif isinstance(expr.callee, HirNameRef):
            self._infer_name_call_expr(expr)

        if expr.resolved_type is None:
            expr.resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

    def _infer_nullary_ref_load(self, expr: HirCall) -> bool:
        if expr.args or expr.kwargs:
            return False
        callee_type = self._resolve_type(expr.callee.resolved_type)
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        expr.resolved_type = callee_type.inner
        if isinstance(callee_type, HirCrefType):
            expr._readonly = True
        return True

    def _infer_attr_call_expr(self, expr: HirCall) -> None:
        if self._resolve_module_attr_call(expr):
            return
        if self._infer_builtin_attr_call(expr):
            return

        obj_type = expr.callee.obj.resolved_type
        if isinstance(self._resolve_type(obj_type), HirCrefType):
            original_obj = expr.callee.obj
            expr.callee.obj = self._coerce_cref_rvalue(expr.callee.obj)
            expr._cref_method_receiver = original_obj
            obj_type = expr.callee.obj.resolved_type

        variant_method = self._resolve_variant_method_call(expr, obj_type)
        if variant_method:
            expr._variant_method_cases = variant_method
            first_method = variant_method[0][2]
            expr.resolved_type = (
                self._resolve_type(first_method.return_type)
                if first_method.return_type
                else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
            )
            return

        if isinstance(obj_type, (HirUnresolvedType, HirVrefType, HirRefType)):
            self._infer_class_method_call(expr, obj_type)

    def _infer_class_method_call(self, expr: HirCall, obj_type: HirType) -> None:
        method_owner_type = obj_type.inner if isinstance(obj_type, (HirVrefType, HirRefType)) else obj_type
        if isinstance(obj_type, HirVrefType) and self._is_protocol_type(method_owner_type):
            self._infer_protocol_vref_method_call(expr, method_owner_type)
            return
        cls = self._classes.get(method_owner_type.name) if isinstance(method_owner_type, HirUnresolvedType) else None
        if cls is None:
            return

        const_receiver = getattr(expr, "_cref_method_receiver", None) is not None
        method_overloads = lookup_method_overloads(
            cls,
            expr.callee.name,
            self._classes,
            predicate=(lambda func: "const" in getattr(func, "decorators", [])) if const_receiver else None,
        )
        method = None
        if method_overloads:
            method = resolve_call_overload(
                method_overloads,
                f"{method_owner_type.name}.{expr.callee.name}",
                expr,
                resolve_type=self._resolve_type,
                check_assignable=self._check_assignable,
                skip_self=True,
                error_type=self._type_error_cls,
            )
        if method is None:
            method = getattr(cls, "_method_defs", {}).get(expr.callee.name)
        if method is None:
            return

        if const_receiver and "const" not in getattr(method, "decorators", []):
            raise self._type_error_cls("Cannot call non-const method through cref")
        if self._function_has_union_params(method, skip_self=True):
            method = self._monomorphize_union_params(method, expr.args, expr.kwargs, skip_self=True, owner_class=cls) or method
            self._infer_function(method)
        expr.resolved_func = method
        self._complete_and_coerce_call_args(expr, method, skip_self=True)
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)

    def _infer_protocol_vref_method_call(self, expr: HirCall, protocol_type: HirUnresolvedType) -> None:
        methods = [
            method for method in self._protocol_interface_methods(protocol_type)
            if (method.source_name or method.name) == expr.callee.name
        ]
        method = None
        for candidate in reversed(methods):
            try:
                self._complete_and_coerce_call_args(expr, candidate, skip_self=True)
                method = candidate
                break
            except Exception:
                continue
        if method is None:
            return
        expr.resolved_func = method
        expr.resolved_type = (
            self._resolve_type(method.return_type)
            if method.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(method)

    def _infer_name_call_expr(self, expr: HirCall) -> None:
        target = expr.callee.resolved_def
        if self._infer_builtin_name_call(expr):
            return
        if isinstance(target, HirVarDecl) and getattr(target, "_function_alias", None) is not None:
            target = target._function_alias
        if isinstance(target, HirVarDecl) and getattr(target, "_class_alias", None) is not None:
            target = target._class_alias
            expr.callee.resolved_def = target
        if isinstance(target, HirFunction):
            self._infer_function_call_expr(expr, target)
        elif isinstance(target, HirClass):
            self._infer_constructor_call_expr(expr, target)
        elif isinstance(target, HirVarDecl):
            type_object_class = self._type_object_constructor_class(target)
            if type_object_class is not None:
                expr._type_object_constructor_class = type_object_class
                self._infer_constructor_call_expr(expr, type_object_class)
            elif isinstance(self._resolve_type(target.resolved_type), HirFuncType):
                self._infer_function_value_call_expr(expr, self._resolve_type(target.resolved_type))
        elif (
            target is None
            and expr.callee.name not in BUILTIN_CALL_NAMES
            and expr.callee.name not in BUILTIN_EXCEPTIONS
            and not self._grounding.is_function(expr.callee.name)
        ):
            raise self._type_error_cls(f"Undefined function: {expr.callee.name}")

    def _type_object_constructor_class(self, target: HirVarDecl) -> HirClass | None:
        target_type = self._resolve_type(target.resolved_type)
        return self._type_object_type_constructor_class(target_type)

    def _type_object_expr_constructor_class(self, expr: HirExpression) -> HirClass | None:
        target_type = self._resolve_type(getattr(expr, "resolved_type", None))
        return self._type_object_type_constructor_class(target_type)

    def _type_object_type_constructor_class(self, target_type: HirType | None) -> HirClass | None:
        if not isinstance(target_type, HirTypeObjectType):
            return None
        inner = self._resolve_type(target_type.inner)
        if isinstance(inner, HirUnresolvedType):
            return self._classes.get(inner.name)
        return None

    def _variant_type_object_constructor_cases(self, expr: HirCall) -> list[dict] | None:
        callee_type = self._resolve_type(getattr(expr.callee, "resolved_type", None))
        if not isinstance(callee_type, HirVariantType):
            return None

        result_members: list[HirType] = []
        cases: list[dict] = []
        for type_object_index, member in enumerate(callee_type.members):
            member = self._resolve_type(member)
            target_class = self._type_object_type_constructor_class(member)
            if target_class is None:
                return None
            fake_call = HirCall(
                callee=HirNameRef(name=target_class.name, resolved_def=target_class),
                args=list(expr.args),
                kwargs=dict(expr.kwargs),
            )
            ctor = self._resolve_constructor(target_class, target_class.name, fake_call)
            if ctor:
                self._check_destructor_call_boundary(ctor)
            elif fake_call.args or fake_call.kwargs:
                raise self._type_error_cls(f"{target_class.name} has no __init__ accepting arguments")
            result_type = HirUnresolvedType(name=target_class.name)
            result_members.append(result_type)
            cases.append({
                "type_object_index": type_object_index,
                "class": target_class,
                "ctor": ctor,
                "args": fake_call.args,
                "kwargs": fake_call.kwargs,
            })

        if not cases:
            return None

        result_variant_type = HirVariantType(members=result_members)
        for case, result_type in zip(cases, result_members):
            result_index = self._select_variant_member(result_variant_type, result_type)
            if result_index is None:
                raise self._type_error_cls(f"Cannot construct {result_variant_type} from {result_type}")
            case["result_index"] = result_index
            case["result_variant_type"] = result_variant_type
        return cases

    def _infer_function_value_call_expr(self, expr: HirCall, func_type: HirFuncType) -> None:
        if self._current_function_is_destructor():
            raise self._type_error_cls("__del__ cannot call runtime function values in the current exception ABI")
        if expr.kwargs:
            raise self._type_error_cls("function value calls do not support keyword arguments yet")
        if len(expr.args) != len(func_type.params):
            raise self._type_error_cls(f"function value expects {len(func_type.params)} arguments, got {len(expr.args)}")
        coerced_args = []
        for arg, param_type in zip(expr.args, func_type.params):
            self._infer_expr(arg)
            runtime_param_type = self._callable_runtime_param_type(param_type)
            arg = self._coerce_argument_expr(arg, runtime_param_type)
            self._check_assignable(runtime_param_type, arg.resolved_type)
            coerced_args.append(arg)
        expr.args = coerced_args
        expr.resolved_type = self._resolve_type(func_type.return_type) if func_type.return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)

    def _infer_function_call_expr(self, expr: HirCall, target: HirFunction) -> None:
        selected = target if getattr(target, "_local_function", False) else self._resolve_function_call(expr) or target
        if selected.generic_params:
            type_args = self._infer_generic_args(selected, expr.args)
            if type_args and not hasattr(selected, "_monomorphized"):
                mono = self._monomorphize(selected, type_args)
                if mono:
                    self._mono_instances.append(mono)
                    selected = mono
        if self._function_has_union_params(selected):
            selected = self._monomorphize_union_params(selected, expr.args, expr.kwargs) or selected
            self._infer_function(selected)
        expr.resolved_func = selected
        expr.callee.resolved_def = selected
        self._complete_and_coerce_call_args(expr, selected)
        expr.resolved_type = (
            self._resolve_type(selected.return_type)
            if selected.return_type
            else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._check_destructor_call_boundary(selected)

    def _infer_constructor_call_expr(self, expr: HirCall, target: HirClass) -> None:
        ctor = self._resolve_constructor(target, target.name, expr)
        if ctor:
            expr.resolved_ctor = ctor
            self._check_destructor_call_boundary(ctor)
        elif expr.args or expr.kwargs:
            raise self._type_error_cls(f"{target.name} has no __init__ accepting arguments")
        expr.resolved_type = HirUnresolvedType(name=target.name)
        expr.resolved_type._field_types = getattr(target, "_field_types", {})

    def _infer_generic_class_cons_expr(self, expr: HirGenericClassConsExpr) -> None:
        target = getattr(expr, "resolved_def", None)
        for arg in expr.args:
            self._infer_expr(arg)
        for arg in expr.kwargs.values():
            self._infer_expr(arg)
        concrete = self._generic_class_instance_for_type(
            HirGenericClassType(name=expr.class_name, type_args=expr.type_args),
            target=target,
        )
        call = HirCall(
            callee=HirNameRef(name=concrete.name, resolved_def=concrete),
            args=expr.args,
            kwargs=expr.kwargs,
        )
        call.scope = getattr(expr, "scope", None)
        self._infer_constructor_call_expr(call, concrete)
        expr.resolved_call = call
        expr.args = call.args
        expr.kwargs = call.kwargs
        expr.resolved_type = call.resolved_type

    def _resolve_generic_class_type(self, typ: HirGenericClassType) -> HirUnresolvedType:
        concrete = self._generic_class_instance_for_type(typ)
        return HirUnresolvedType(name=concrete.name)

    def _generic_class_instance_for_type(self, typ: HirGenericClassType, target=None) -> HirClass:
        if target is None:
            target = self._classes.get(typ.name)
        if not isinstance(target, HirClass):
            raise self._type_error_cls(f"Undefined generic class: {typ.name}")
        if not target.generic_params:
            raise self._type_error_cls(f"class {target.name} is not generic")
        if len(typ.type_args) != len(target.generic_params):
            raise self._type_error_cls(
                f"class {target.name} expects {len(target.generic_params)} type arguments, got {len(typ.type_args)}"
            )
        type_args = {
            param.name: self._resolve_type(type_arg)
            for param, type_arg in zip(target.generic_params, typ.type_args)
        }
        return self._generic_class_instance(target, type_args)

    def _generic_class_instance(self, template: HirClass, type_args: dict[str, HirType]) -> HirClass:
        key = (template.name, tuple((name, repr(self._resolve_type(typ))) for name, typ in sorted(type_args.items())))
        instances = getattr(self, "_generic_class_instances", {})
        if key in instances:
            return instances[key]

        suffix = "_".join(self._generic_class_type_key(type_args[param.name]) for param in template.generic_params)
        concrete = copy.deepcopy(template)
        concrete.name = f"{template.name}__{suffix}"
        concrete.generic_params = []
        concrete.is_template = False
        concrete._generic_class_instance = True
        concrete._generic_class_template = template
        self._substitute_generic_class_types(concrete, type_args)
        self._rebuild_generic_class_scope(concrete, template)

        instances[key] = concrete
        self._generic_class_instances = instances
        self._classes[concrete.name] = concrete
        if self._module is not None and concrete not in self._module.declarations:
            self._module.declarations.append(concrete)
        self._infer_class(concrete)
        return concrete

    def _rebuild_generic_class_scope(self, cls: HirClass, template: HirClass) -> None:
        parent = getattr(getattr(template, "scope", None), "parent", None)
        cls.scope = HirScope(parent=parent)
        for member in cls.members:
            if isinstance(member, HirFunction):
                source_name = member.source_name or member.name
                cls.scope.define(source_name, member)
                cls.scope.add_definition(member)
            elif isinstance(member, HirAssociatedTypeDecl):
                cls.scope.define(member.name, member)

    def _generic_class_type_key(self, typ: HirType) -> str:
        text = repr(self._resolve_type(typ))
        return "".join(ch if ch.isalnum() else "_" for ch in text).strip("_") or "T"

    def _substitute_generic_class_types(self, cls: HirClass, type_args: dict[str, HirType]) -> None:
        cls.base_types = [self._substitute_type_args(base, type_args) for base in getattr(cls, "base_types", [])]
        cls.base_type = cls.base_types[0] if cls.base_types else None
        for member in cls.members:
            self._substitute_generic_class_node(member, type_args)

    def _substitute_generic_class_node(self, node, type_args: dict[str, HirType]) -> None:
        if isinstance(node, HirAssociatedTypeDecl) and node.type_annotation is not None:
            node.type_annotation = self._substitute_type_args(node.type_annotation, type_args)
            return
        if isinstance(node, HirFunction):
            node.generic_params = []
            for param in node.params:
                if param.type_annotation is not None:
                    param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
            if node.return_type is not None:
                node.return_type = self._substitute_type_args(node.return_type, type_args)
            for stmt in node.body:
                self._substitute_generic_class_node(stmt, type_args)
            return
        if isinstance(node, HirVarDecl) and node.type_annotation is not None:
            node.type_annotation = self._substitute_type_args(node.type_annotation, type_args)
            return
        if isinstance(node, HirReturn) and node.value is not None:
            self._substitute_generic_class_expr(node.value, type_args)
            return
        if isinstance(node, HirAssign):
            self._substitute_generic_class_expr(node.target, type_args)
            self._substitute_generic_class_expr(node.value, type_args)
            return
        if isinstance(node, HirExprStmt):
            self._substitute_generic_class_expr(node.expr, type_args)
            return
        for child in getattr(node, "body", []) or []:
            self._substitute_generic_class_node(child, type_args)

    def _substitute_generic_class_expr(self, expr, type_args: dict[str, HirType]) -> None:
        if isinstance(expr, HirGenericClassConsExpr):
            expr.type_args = [self._substitute_type_args(typ, type_args) for typ in expr.type_args]
        if isinstance(expr, HirArrayConsExpr):
            expr.element_type = self._substitute_type_args(expr.element_type, type_args)
        if isinstance(expr, HirVariantConsExpr):
            expr.variant_type = self._substitute_type_args(expr.variant_type, type_args)
        if isinstance(expr, HirVrefExpr):
            expr.target_type = self._substitute_type_args(expr.target_type, type_args)
        if isinstance(expr, HirNewExpr):
            expr.target_type = self._substitute_type_args(expr.target_type, type_args)
        for attr in ("args", "elements"):
            for child in getattr(expr, attr, []) or []:
                self._substitute_generic_class_expr(child, type_args)
        for child in getattr(expr, "kwargs", {}).values():
            self._substitute_generic_class_expr(child, type_args)
        for attr in ("value", "target", "obj", "index", "left", "right", "operand", "cond", "true_val", "false_val"):
            child = getattr(expr, attr, None)
            if isinstance(child, HirExpression):
                self._substitute_generic_class_expr(child, type_args)

    def _check_destructor_call_boundary(self, target: HirFunction | None) -> None:
        if target is None or not self._current_function_is_destructor():
            return
        if getattr(target, "_owner_class_name", None) or (target.params and target.params[0].name == "self"):
            uses_exception_abi = method_uses_exception_abi(target)
        else:
            uses_exception_abi = function_uses_exception_abi(target)
        if uses_exception_abi:
            public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
            raise self._type_error_cls(f"__del__ cannot call exception-propagating function {public_name}")
