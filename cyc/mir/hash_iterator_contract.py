"""Shared static specification for hash iterator lowering."""

from dataclasses import dataclass

from cyc.hir.nodes import HirType
from cyc.mir.ir import Opcode

__all__: list[str] = ["HashIteratorSpec"]


@dataclass(frozen=True)
class HashIteratorSpec:
    """Describe the static specification required by hash iterator lowering."""

    prefix: str
    collection_type: HirType
    value_type: HirType
    len_opcode: Opcode
    addr_opcode: Opcode
    addr_meta_key: str
