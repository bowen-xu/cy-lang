"""为动态 owned result 生成异常安全的释放封装。"""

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
    """构造析构失败时继续释放 data 并传播异常的包装函数。

    Args:
        host: 当前模块的 codegen 清理协作对象。
        header_type: owned result header 的 LLVM 类型。

    Returns:
        供调用及异常传播路径复用的内部包装函数。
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
        # runtime 的 type id 为 0 表示对象未构造；重试只释放 data，
        # 不再次调用已抛异常的析构回调，然后原异常继续传播。
        type_id = host._gep(header, [host._const_i32(0), host._const_i32(0)])
        _ = host._store(host._const_i64(0), type_id)
        _ = host._call(destroy, [header])
        _ = host._resume(exception)
        host._position_at_end(done)
        _ = host._ret_void()
    finally:
        host._set_codegen_builder(saved)
    return wrapper
