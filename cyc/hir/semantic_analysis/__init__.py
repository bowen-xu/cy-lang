"""HIR semantic analysis passes.

Reading guide: ``NameResolver`` binds names and overload candidates;
``TypeInferrer`` assigns/checks types and records resolved call metadata;
``ConstEvaluator`` and ``Monomorphizer`` run after enough semantic context is
available. MIR lowering expects these passes to have settled semantics already.
"""

from ..const_eval import ConstEvaluator
from .monomorphize import Monomorphizer
from .name_resolution import NameResolutionError, NameResolver
from .type_inference import TypeInferError, TypeInferrer

__all__ = [
    "NameResolver",
    "NameResolutionError",
    "TypeInferError",
    "TypeInferrer",
    "ConstEvaluator",
    "Monomorphizer",
]
