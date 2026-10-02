"""Module-session property facade for HIR type inference collaborators."""

from __future__ import annotations

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import HirClass, HirModule, HirProtocol, HirType
from cyc.hir.semantic_analysis.type_inference_session import (
    TypeInferenceModuleSession,
)

__all__: list[str] = ["TypeInferenceModuleSessionFacade"]


class TypeInferenceModuleSessionFacade:
    """Expose module-session state without making feature mixins own it."""

    @property
    def _module_session(self) -> TypeInferenceModuleSession:
        """Return the session owner supplied by the composition root."""

        raise NotImplementedError

    @_module_session.setter
    def _module_session(self, value: TypeInferenceModuleSession) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _module(self) -> HirModule | None:
        """Return the module currently being inferred."""

        return self._module_session.module

    @_module.setter
    def _module(self, value: HirModule | None) -> None:
        self._module_session.module = value

    @property
    def _classes(self) -> dict[str, HirClass]:
        """Return the current module's class index."""

        return self._module_session.classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._module_session.classes = value

    def _replace_class_bindings(
        self, classes: dict[str, HirClass]
    ) -> dict[str, HirClass]:
        """Replace class bindings and return the previous index."""

        original = self._module_session.classes
        self._module_session.classes = classes
        return original

    @property
    def _class_aliases(self) -> dict[str, HirClass]:
        """Return the current module's class-alias index."""

        return self._module_session.class_aliases

    @_class_aliases.setter
    def _class_aliases(self, value: dict[str, HirClass]) -> None:
        self._module_session.class_aliases = value

    @property
    def _type_aliases(self) -> dict[str, HirType]:
        """Return the current module's type-alias index."""

        return self._module_session.type_aliases

    @_type_aliases.setter
    def _type_aliases(self, value: dict[str, HirType]) -> None:
        self._module_session.type_aliases = value

    @property
    def _protocols(self) -> dict[str, HirProtocol]:
        """Return the current module's protocol index."""

        return self._module_session.protocols

    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None:
        self._module_session.protocols = value

    @property
    def _resolving_type_aliases(self) -> set[str]:
        """Return aliases currently being resolved."""

        return self._module_session.resolving_type_aliases

    @_resolving_type_aliases.setter
    def _resolving_type_aliases(self, value: set[str]) -> None:
        self._module_session.resolving_type_aliases = value

    @property
    def _module_assigned(self) -> set[str]:
        """Return names definitely assigned at module scope."""

        return self._module_session.module_assigned

    @_module_assigned.setter
    def _module_assigned(self, value: set[str]) -> None:
        self._module_session.module_assigned = value

    @property
    def _grounding(self) -> GroundingSpace:
        """Return the module grounding space."""

        return self._module_session.grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._module_session.grounding = value
