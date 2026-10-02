"""Hash iterator lowering 的共享静态规格。"""

from dataclasses import dataclass

from cyc.hir.nodes import HirType
from cyc.mir.ir import Opcode

__all__: list[str] = ["HashIteratorSpec"]


@dataclass(frozen=True)
class HashIteratorSpec:
    """描述 hash iterator lowering 需要的静态规格。"""

    prefix: str
    collection_type: HirType
    value_type: HirType
    len_opcode: Opcode
    addr_opcode: Opcode
    addr_meta_key: str
