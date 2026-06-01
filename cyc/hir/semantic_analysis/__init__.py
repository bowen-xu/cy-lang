"""HIR semantic analysis passes."""

from .name_resolution import NameResolutionError, NameResolver
from .type_inference import TypeInferError, TypeInferrer
from .const_eval import ConstEvaluator
from .monomorphize import Monomorphizer

__all__ = [
    "NameResolver",
    "NameResolutionError",
    "TypeInferError",
    "TypeInferrer",
    "ConstEvaluator",
    "Monomorphizer",
]
