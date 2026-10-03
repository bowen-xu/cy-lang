"""External lifecycle prepare-07 的 IR 检查状态工厂。"""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = [
    "ExternalLifecyclePrepare07Checks",
    "initial_external_lifecycle_prepare_07_checks",
]


@dataclass(slots=True)
class ExternalLifecyclePrepare07Checks:
    """保存 prepare-07 六组模块生命周期 IR 检查结果。"""

    dependency_module_global_variant_list_rollback: dict[str, bool]
    dependency_module_global_array_list_lifecycle: dict[str, bool]
    dependency_module_global_array_list_rollback: dict[str, bool]
    dependency_module_global_tuple_set_lifecycle: dict[str, bool]
    dependency_module_global_tuple_set_rollback: dict[str, bool]
    dependency_module_global_tuple_dict_list_lifecycle: dict[str, bool]
    dependency_module_global_tuple_dict_list_rollback: dict[str, bool]


def initial_external_lifecycle_prepare_07_checks() -> (
    ExternalLifecyclePrepare07Checks
):
    """创建 prepare-07 的 fail-closed IR 检查初始状态。"""

    return ExternalLifecyclePrepare07Checks(
        dependency_module_global_variant_list_rollback={
            "has_module_init": False,
            "init_has_clean_signature": False,
            "init_has_personality": False,
            "init_invokes_throwing_constructor": False,
            "init_has_cleanup_landing": False,
            "init_cleanup_checks_active_member": False,
            "init_cleanup_calls_element_destructor": False,
            "init_cleanup_frees_active_list": False,
            "init_resumes_on_unwind": False,
        },
        dependency_module_global_array_list_lifecycle={
            "has_module_init": False,
            "has_module_fini": False,
            "init_has_clean_signature": False,
            "fini_has_clean_signature": False,
            "fini_calls_element_destructor": False,
            "fini_frees_inner_list": False,
        },
        dependency_module_global_array_list_rollback={
            "has_module_init": False,
            "init_has_clean_signature": False,
            "init_has_personality": False,
            "init_invokes_throwing_constructor": False,
            "init_has_cleanup_landing": False,
            "init_cleanup_calls_element_destructor": False,
            "init_cleanup_frees_inner_list": False,
            "init_resumes_on_unwind": False,
        },
        dependency_module_global_tuple_set_lifecycle={
            "has_module_init": False,
            "has_module_fini": False,
            "init_has_clean_signature": False,
            "fini_has_clean_signature": False,
            "fini_frees_inner_set": False,
            "module_ir_calls_element_destructor": False,
        },
        dependency_module_global_tuple_set_rollback={
            "has_module_init": False,
            "init_has_clean_signature": False,
            "init_has_personality": False,
            "init_invokes_throwing_constructor": False,
            "init_has_cleanup_landing": False,
            "init_cleanup_frees_inner_set": False,
            "init_resumes_on_unwind": False,
            "module_ir_calls_element_destructor": False,
        },
        dependency_module_global_tuple_dict_list_lifecycle={
            "has_module_init": False,
            "has_module_fini": False,
            "init_has_clean_signature": False,
            "fini_has_clean_signature": False,
            "fini_frees_outer_dict": False,
            "module_ir_calls_element_destructor": False,
            "module_ir_frees_inner_list": False,
        },
        dependency_module_global_tuple_dict_list_rollback={
            "has_module_init": False,
            "init_has_clean_signature": False,
            "init_has_personality": False,
            "init_invokes_throwing_constructor": False,
            "init_has_cleanup_landing": False,
            "init_cleanup_frees_outer_dict": False,
            "init_resumes_on_unwind": False,
            "module_ir_calls_element_destructor": False,
            "module_ir_frees_inner_list": False,
        },
    )
