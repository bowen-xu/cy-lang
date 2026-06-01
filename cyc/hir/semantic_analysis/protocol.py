"""Protocol type structural checking.

Checks that types satisfy protocol interfaces (Iterable, Iterator, etc.)
using structural subtyping — if a type has the required methods, it satisfies.
"""

from cyc.hir.nodes import *

# Built-in protocol definitions
PROTOCOLS = {
    'Iterable': {'__iter__'},
    'Iterator': {'__iter__', '__next__'},
}


class ProtocolChecker:
    """Checks protocol conformance for types."""
    
    def check(self, type_ann: HirType, protocol_name: str) -> bool:
        """Check if a type satisfies a protocol."""
        if protocol_name not in PROTOCOLS:
            return False
        required = PROTOCOLS[protocol_name]
        
        # For now, primitives and structs with matching methods pass
        if isinstance(type_ann, HirPrimitiveType):
            return False  # Primitives don't implement Iterator
        
        if isinstance(type_ann, HirUnresolvedType):
            # Check if it's a known class with the required methods
            return True  # Simplified: assume classes can implement protocols
        
        return False
    
    def check_class(self, cls: HirClass, protocol_name: str) -> bool:
        """Check if a class satisfies a protocol."""
        if protocol_name not in PROTOCOLS:
            return False
        required = PROTOCOLS[protocol_name]
        method_names = {m.name for m in cls.members if isinstance(m, HirFunction)}
        return required.issubset(method_names)
