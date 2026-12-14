"""Runtime value-witness / type-descriptor generic dynamic entrypoints for `.cyd`.

A witness-generic dynamic entrypoint is compiled *once* per generic template
into `.cyd` and serves arbitrary caller types without per-``T`` recompilation.
Callers pass a pointer to a runtime ``RuntimeTypeDescriptor`` record per type
parameter::

    { i64 size, i64 align, ptr copy_fn(dst, src), ptr drop_fn(slot), ptr proto_vtable }

Null ``copy_fn`` falls back to ``memcpy(dst, src, size)``; null ``drop_fn`` is a
no-op. A per-call witness frame ensures every wrapped value is destroyed via
``drop_fn`` on both normal return and zero-cost exception unwind.
"""

from __future__ import annotations

import ctypes
import hashlib
import re
from typing import Final, final

from cyc.cylib.cyd_shims import DynamicEntryRequest, ShimEntry, SpecializationShim
from cyc.cylib.errors import CydCacheError
from cyc.cylib.manifest import CylibManifest, FunctionSignature

__all__: list[str] = [
    "WITNESS_RT_LLVM_IR",
    "WITNESS_RT_MODULE_NAME",
    "WITNESS_RT_STUB_SOURCE",
    "RuntimeTypeDescriptor",
    "render_witness_generic_shim",
]

WITNESS_RT_MODULE_NAME: Final[str] = "_cyd_vw_rt"
_IDENTIFIER: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

WITNESS_RT_STUB_SOURCE: Final[str] = """\
def vw_frame_begin() -> uref:
    return None

def vw_frame_wrap(frame: uref, slot: uref, desc: uref) -> uref:
    return slot

def vw_copy_out(dst: uref, src: uref, desc: uref) -> None:
    return None

def vw_frame_end(frame: uref) -> None:
    return None
"""

# Companion LLVM IR linked into witness-generic `.cyd` chunks. Uses only
# allowlisted `cy_alloc`/`cy_dealloc` runtime primitives and LLVM memcpy.
WITNESS_RT_LLVM_IR: Final[str] = """\
declare ptr @cy_alloc(i64)
declare void @cy_dealloc(ptr)
declare void @llvm.memcpy.p0.p0.i64(ptr noalias nocapture writeonly, ptr noalias nocapture readonly, i64, i1 immarg)

define internal void @__cyd_copy_bytes(ptr %dst, ptr %src, ptr %desc) {
entry:
  %size_ptr = getelementptr inbounds { i64, i64, ptr, ptr, ptr }, ptr %desc, i32 0, i32 0
  %size = load i64, ptr %size_ptr, align 8
  %copy_ptr = getelementptr inbounds { i64, i64, ptr, ptr, ptr }, ptr %desc, i32 0, i32 2
  %copy_fn = load ptr, ptr %copy_ptr, align 8
  %has_copy = icmp ne ptr %copy_fn, null
  br i1 %has_copy, label %custom, label %trivial
custom:
  call void %copy_fn(ptr %dst, ptr %src)
  ret void
trivial:
  call void @llvm.memcpy.p0.p0.i64(ptr align 1 %dst, ptr align 1 %src, i64 %size, i1 false)
  ret void
}

define ptr @_cyd_vw_rt__vw_frame_begin() {
entry:
  %frame = call ptr @cy_alloc(i64 8)
  store ptr null, ptr %frame, align 8
  ret ptr %frame
}

define ptr @_cyd_vw_rt__vw_frame_wrap(ptr %frame, ptr %slot, ptr %desc) {
entry:
  %size_ptr = getelementptr inbounds { i64, i64, ptr, ptr, ptr }, ptr %desc, i32 0, i32 0
  %size = load i64, ptr %size_ptr, align 8
  %positive = icmp sgt i64 %size, 1
  %alloc_size = select i1 %positive, i64 %size, i64 1
  %payload = call ptr @cy_alloc(i64 %alloc_size)
  call void @__cyd_copy_bytes(ptr %payload, ptr %slot, ptr %desc)
  %node = call ptr @cy_alloc(i64 24)
  %head = load ptr, ptr %frame, align 8
  store ptr %head, ptr %node, align 8
  %node_desc = getelementptr inbounds { ptr, ptr, ptr }, ptr %node, i32 0, i32 1
  store ptr %desc, ptr %node_desc, align 8
  %node_payload = getelementptr inbounds { ptr, ptr, ptr }, ptr %node, i32 0, i32 2
  store ptr %payload, ptr %node_payload, align 8
  store ptr %node, ptr %frame, align 8
  ret ptr %payload
}

define void @_cyd_vw_rt__vw_copy_out(ptr %dst, ptr %src, ptr %desc) {
entry:
  %ok1 = icmp ne ptr %dst, null
  %ok2 = icmp ne ptr %src, null
  %both = and i1 %ok1, %ok2
  br i1 %both, label %copy, label %done
copy:
  call void @__cyd_copy_bytes(ptr %dst, ptr %src, ptr %desc)
  br label %done
done:
  ret void
}

define void @_cyd_vw_rt__vw_frame_end(ptr %frame) {
entry:
  %first = load ptr, ptr %frame, align 8
  br label %loop
loop:
  %cur = phi ptr [ %first, %entry ], [ %next, %after_node ]
  %done = icmp eq ptr %cur, null
  br i1 %done, label %finish, label %body
body:
  %next = load ptr, ptr %cur, align 8
  %desc_ptr = getelementptr inbounds { ptr, ptr, ptr }, ptr %cur, i32 0, i32 1
  %desc = load ptr, ptr %desc_ptr, align 8
  %payload_ptr = getelementptr inbounds { ptr, ptr, ptr }, ptr %cur, i32 0, i32 2
  %payload = load ptr, ptr %payload_ptr, align 8
  %drop_ptr = getelementptr inbounds { i64, i64, ptr, ptr, ptr }, ptr %desc, i32 0, i32 3
  %drop_fn = load ptr, ptr %drop_ptr, align 8
  %has_drop = icmp ne ptr %drop_fn, null
  br i1 %has_drop, label %call_drop, label %after_node
call_drop:
  call void %drop_fn(ptr %payload)
  br label %after_node
after_node:
  call void @cy_dealloc(ptr %payload)
  call void @cy_dealloc(ptr %cur)
  br label %loop
finish:
  call void @cy_dealloc(ptr %frame)
  ret void
}
"""


@final
class RuntimeTypeDescriptor(ctypes.Structure):
    """C-ABI runtime value-witness table passed to witness-generic `.cyd` entrypoints."""

    _fields_ = [
        ("size", ctypes.c_int64),
        ("align", ctypes.c_int64),
        ("copy_fn", ctypes.c_void_p),
        ("drop_fn", ctypes.c_void_p),
        ("proto_vtable", ctypes.c_void_p),
    ]


def render_witness_generic_shim(
    manifest: CylibManifest,
    requests: list[DynamicEntryRequest],
    *,
    shim_module: str,
) -> SpecializationShim:
    """Render a type-erased value-witness shim for generic provider functions.

    Raises:
        CydCacheError: If a request does not name an eligible generic function.
    """

    if not _IDENTIFIER.match(shim_module):
        raise CydCacheError(f"invalid shim module name {shim_module!r}")
    imported: set[str] = set()
    max_arity = 0
    bodies: list[str] = []
    entries: list[ShimEntry] = []
    for request in requests:
        signature = _validate_witness_signature(manifest, request)
        imported.add(signature.name)
        max_arity = max(max_arity, len(signature.generic_params))
        fn_name = f"vw_entry_{hashlib.sha256(request.key().encode('utf-8')).hexdigest()[:12]}"
        bodies.append(_render_witness_entry(signature, fn_name))
        entries.append(
            ShimEntry(
                request=request,
                function_name=fn_name,
                symbol=f"{shim_module}__{fn_name}",
            )
        )
    carriers = "\n\n".join(_carrier_class(index) for index in range(max_arity))
    header = (
        f"from {WITNESS_RT_MODULE_NAME} import "
        + "vw_frame_begin, vw_frame_wrap, vw_copy_out, vw_frame_end\n"
        + f"from {manifest.module_name} import {', '.join(sorted(imported))}\n"
    )
    return SpecializationShim(
        module_name=shim_module,
        source=f"{header}\n{carriers}\n\n" + "\n\n".join(bodies) + "\n",
        entries=tuple(entries),
        requires_witness_runtime=True,
    )


def _validate_witness_signature(
    manifest: CylibManifest,
    request: DynamicEntryRequest,
) -> FunctionSignature:
    signature = manifest.find_function(request.template)
    if signature is None or "." in signature.qualified_name:
        raise CydCacheError(
            f"witness dynamic entries must name a generic module function: {request.template!r}"
        )
    if not signature.generic_params:
        raise CydCacheError(f"{request.template!r} is not generic")
    if any(param.kind != "positional" for param in signature.params):
        raise CydCacheError(f"{request.template!r}: variadic templates have no witness entry")
    return signature


def _carrier_class(index: int) -> str:
    return (
        f"class _CydCarrier{index}:\n"
        "    slot: uref\n\n"
        "    def __init__(self, slot: uref):\n"
        "        self.slot = slot"
    )


def _render_witness_entry(signature: FunctionSignature, fn_name: str) -> str:
    type_names = [_generic_param_name(raw) for raw in signature.generic_params]
    index_by_name = {name: idx for idx, name in enumerate(type_names)}
    for param in signature.params:
        annotation = (param.annotation or "").strip()
        if annotation not in index_by_name and any(
            re.search(rf"\b{re.escape(name)}\b", annotation) for name in index_by_name
        ):
            raise CydCacheError(
                f"{signature.qualified_name!r}: composite parameter {annotation!r} requires "
                + "concrete TypeDescriptor specialization"
            )
    ret_type = (signature.return_type or "").strip()
    ret_generic_idx = index_by_name.get(ret_type)
    if (
        ret_type
        and ret_generic_idx is None
        and any(re.search(rf"\b{re.escape(name)}\b", ret_type) for name in index_by_name)
    ):
        raise CydCacheError(
            f"{signature.qualified_name!r}: composite return {ret_type!r} requires "
            + "concrete TypeDescriptor specialization"
        )

    abi_params = [f"__cyd_desc_{idx}: uref" for idx in range(len(type_names))]
    if ret_generic_idx is not None:
        abi_params.append("__cyd_out_ret: uref")
    call_args: list[str] = []
    wrap_lines: list[str] = []
    for param in signature.params:
        ann = (param.annotation or "").strip()
        g_idx = index_by_name.get(ann)
        if g_idx is not None:
            abi_params.append(f"{param.name}: uref")
            wrapped = f"__cyd_w_{param.name}"
            wrap_lines.append(
                f"        {wrapped} = _CydCarrier{g_idx}("
                + f"vw_frame_wrap(__cyd_frame, {param.name}, __cyd_desc_{g_idx}))"
            )
            call_args.append(wrapped)
        else:
            abi_params.append(f"{param.name}: {ann}" if ann else param.name)
            call_args.append(param.name)

    ret_annotation = "None" if (not ret_type or ret_generic_idx is not None) else ret_type
    call_expr = f"{signature.name}({', '.join(call_args)})"
    body = [
        f"def {fn_name}({', '.join(abi_params)}) -> {ret_annotation}:",
        "    __cyd_frame = vw_frame_begin()",
        "    try:",
        *wrap_lines,
    ]
    if ret_generic_idx is not None:
        body.append(f"        __cyd_res = {call_expr}")
        body.append(
            f"        vw_copy_out(__cyd_out_ret, __cyd_res.slot, __cyd_desc_{ret_generic_idx})"
        )
    elif ret_type and ret_type != "None":
        body.append(f"        return {call_expr}")
    else:
        body.append(f"        {call_expr}")
    body.extend(["    finally:", "        vw_frame_end(__cyd_frame)"])
    return "\n".join(body)


def _generic_param_name(declaration: str) -> str:
    return declaration.split(":", 1)[0].split("=", 1)[0].strip()
