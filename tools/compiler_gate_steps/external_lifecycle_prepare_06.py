"""Stage implementation for a compiler gate."""

from __future__ import annotations

from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.normal_dict_variant_list_ir_checks = {
        "has_scope_function": False,
        "has_external_dict_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_dict_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_outer_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    state.unwind_dict_variant_list_ir_checks = {
        **state.normal_dict_variant_list_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    state.normal_dict_variant_list_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_dict_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_dict_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_outer_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    state.unwind_dict_variant_list_parameter_ir_checks = {
        **state.normal_dict_variant_list_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    state.normal_tuple_set_ir_checks = {
        "has_scope_function": False,
        "has_external_tuple_set_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_set_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_set": False,
    }
    state.unwind_tuple_set_ir_checks = {
        **state.normal_tuple_set_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    state.normal_tuple_set_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_tuple_set_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_set_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_set": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    state.unwind_tuple_set_parameter_ir_checks = {
        **state.normal_tuple_set_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    state.normal_tuple_dict_list_ir_checks = {
        "has_scope_function": False,
        "has_external_tuple_dict_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_dict_list_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    state.unwind_tuple_dict_list_ir_checks = {
        **state.normal_tuple_dict_list_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    state.normal_tuple_dict_list_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_tuple_dict_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_dict_list_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    state.unwind_tuple_dict_list_parameter_ir_checks = {
        **state.normal_tuple_dict_list_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    state.normal_array_ir_checks = {
        "has_scope_function": False,
        "has_external_array_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_array_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_list": False,
        "module_ir_calls_external_destructor": False,
    }
    state.unwind_array_ir_checks = {
        **state.normal_array_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    state.normal_array_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_array_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_array_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_list": False,
        "module_ir_calls_external_destructor": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    state.unwind_array_parameter_ir_checks = {
        **state.normal_array_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    state.normal_variant_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_variant_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_variant_make": False,
        "does_not_define_external_destructor": False,
        "consume_calls_external_destructor": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    state.unwind_variant_parameter_ir_checks = {
        **state.normal_variant_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    state.normal_variant_list_ir_checks = {
        "has_scope_function": False,
        "has_external_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_list": False,
    }
    state.unwind_variant_list_ir_checks = {
        **state.normal_variant_list_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    state.normal_variant_list_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_list": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    state.unwind_variant_list_parameter_ir_checks = {
        **state.normal_variant_list_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    state.normal_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_make": False,
        "does_not_define_external_destructor": False,
        "consume_uses_nested_dict_dtor": False,
        "consume_frees_outer_list": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_dict": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    state.unwind_parameter_ir_checks = {
        **state.normal_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    state.dependency_module_global_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_global_constructor": False,
        "init_has_cleanup_landing": False,
        "init_resumes_on_unwind": False,
        "fini_calls_global_destructor": False,
        "fini_has_clean_signature": False,
    }
    state.dependency_module_global_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_first_constructor": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_calls_first_destructor": False,
        "init_resumes_on_unwind": False,
    }
    state.dependency_module_global_container_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_calls_element_destructor": False,
        "fini_frees_global_list": False,
    }
    state.dependency_module_global_container_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_calls_element_destructor": False,
        "init_cleanup_frees_global_list": False,
        "init_resumes_on_unwind": False,
    }
    state.dependency_module_global_dict_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_uses_list_dtor": False,
        "fini_frees_global_dict": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    state.dependency_module_global_dict_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_uses_list_dtor": False,
        "init_cleanup_frees_global_dict": False,
        "init_resumes_on_unwind": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    state.dependency_module_global_variant_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_checks_active_member": False,
        "fini_calls_element_destructor": False,
        "fini_frees_active_list": False,
    }
