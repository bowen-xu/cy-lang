"""Generate an exception-safe release wrapper for dynamic owned results."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRFunctionLike
from cyc.mir.eh import DEFAULT_EH_PERSONALITY
from cyc.vref_abi import TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL

__all__: list[str] = ["owned_result_destroy_wrapper"]


def owned_result_destroy_wrapper(
    host: ContainerCleanupHost, header_type: object
) -> ContainerIRFunctionLike:
    """Build a wrapper that still frees data and propagates exceptions if destruction fails.

    Args:
        host: Codegen cleanup collaborator for the current module.
        header_type: LLVM type of the owned result header.

    Returns:
        Internal wrapper function reused by call and exception-propagation paths.
    """
    name = "__cy_owned_result_destroy_with_unwind"
    existing = host._func_cache.get(name)
    if existing is not None:
        return cast(ContainerIRFunctionLike, existing)
    ptr_type = host._ptr_to(header_type)
    wrapper = host._create_function(name, host._void, [ptr_type])
    host._set_linkage(wrapper, "internal")
    host._func_cache[name] = wrapper
    saved = host._builder
    try:
        entry = host._append_basic_block(wrapper, "entry")
        done = host._append_basic_block(wrapper, "done")
        landing = host._append_basic_block(wrapper, "cleanup")
        host._set_codegen_builder(host._ir_builder_at(entry))
        host._register_extra_personality_function(wrapper.name, DEFAULT_EH_PERSONALITY)
        header = host._function_args(wrapper)[0]
        destroy = host._get_global(TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL)
        _ = host._invoke(destroy, [header], done, landing)
        host._position_at_end(landing)
        exception = host._landingpad(host._eh_landingpad_type(), cleanup=True)
        # A runtime type id of 0 marks an unconstructed object; retry only frees data
        # without reinvoking the failing destructor callback, then rethrows the original exception.
        type_id = host._gep(header, [host._const_i32(0), host._const_i32(0)])
        _ = host._store(host._const_i64(0), type_id)
        _ = host._call(destroy, [header])
        _ = host._resume(exception)
        host._position_at_end(done)
        _ = host._ret_void()
    finally:
        host._set_codegen_builder(saved)
    return wrapper
