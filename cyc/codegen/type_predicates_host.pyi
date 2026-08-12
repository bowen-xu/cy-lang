"""声明 LLVM 类型判定职责依赖的宿主能力。"""

__all__: list[str] = ["LLVMTypePredicateHost"]

class LLVMTypePredicateHost:
    """声明 IR backend 类型查询能力。"""

    _void: object

    def _is_backend_instance(self, value: object, class_name: str) -> bool: ...
    def _function_type_arg_types(self, function_type: object) -> tuple[object, ...]: ...
    def _function_type_return_type(self, function_type: object) -> object: ...
