"""HIR semantic analysis passes.

Reading guide: ``NameResolver`` binds names and overload candidates;
``TypeInferrer`` assigns/checks types and records resolved call metadata;
``ConstEvaluator`` and ``Monomorphizer`` run after enough semantic context is
available. MIR lowering expects these passes to have settled semantics already.
"""

from cyc.hir.diagnostics import DiagnosticSink

from ..const_eval import ConstEvaluator
from .monomorphize import Monomorphizer
from .name_resolution import NameResolutionError, NameResolver
from .type_inference import TypeInferError, TypeInferrer

__all__ = [
    "ConstEvaluator",
    "Monomorphizer",
    "NameResolutionError",
    "NameResolver",
    "TypeInferError",
    "TypeInferrer",
    "new_name_resolver",
    "new_type_inferrer",
]


def new_name_resolver(
    *, diagnostic_sink: DiagnosticSink | None = None
) -> NameResolver:
    """Construct the complete name-resolution root.

    ``NameResolver`` is composed of multiple semantic feature fragments; each
    fragment exposes a static contract via Protocol/ABC, so the type checker
    cannot infer from a single class declaration that runtime composition
    supplies all abstract methods. This factory is the sole root construction
    boundary.
    """

    return NameResolver(diagnostic_sink=diagnostic_sink)  # pyright: ignore[reportAbstractUsage] fragment root provides full implementation


def new_type_inferrer(
    *, diagnostic_sink: DiagnosticSink | None = None
) -> TypeInferrer:
    """Construct the complete type-inference root.

    The type-inference root is composed of explicit analyzer/session
    collaborators; callers use this factory as a stable construction entry
    point without knowing the internal assembly order.
    """

    return TypeInferrer(diagnostic_sink=diagnostic_sink)
