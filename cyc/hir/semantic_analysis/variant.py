"""Variant type support: tagged union + vtable dispatch.

variant[A, B] is lowered to:
  struct { i32 tag; union { A; B; } data; }
  
Method calls dispatch via switch on tag → vtable lookup.
"""

from cyc.hir.nodes import *


class VariantLowerer:
    """Lowers variant types to MIR constructs."""
    
    def __init__(self):
        self._variant_types: dict[str, list[HirType]] = {}  # name → member types
        self._vtables: dict[str, dict[str, int]] = {}  # variant_name → {method: func_idx}
    
    def register_variant(self, name: str, members: list[HirType]):
        """Register a variant type for lowering."""
        self._variant_types[name] = members
    
    def register_vtable(self, variant_name: str, methods: dict[str, int]):
        """Register a vtable mapping method names to indices."""
        self._vtables[variant_name] = methods
    
    def build_vtable(self, variant_name: str) -> dict[str, int]:
        """Build vtable for a variant from its member types.
        
        For each method name that appears in any member, assign an index.
        Returns {method_name: index}.
        """
        if variant_name in self._vtables:
            return self._vtables[variant_name]
        
        members = self._variant_types.get(variant_name, [])
        method_set: dict[str, int] = {}
        idx = 0
        for member_type in members:
            if isinstance(member_type, HirUnresolvedType):
                cls_name = member_type.name
                # In full implementation, look up class methods
                # For now, just track that this variant exists
                pass
        
        self._vtables[variant_name] = method_set
        return method_set


def is_variant_type(type_ann: HirType) -> bool:
    """Check if a type annotation is a variant type."""
    return False  # Placeholder — full implementation needed
