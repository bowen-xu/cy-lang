"""On-demand lowering of the standard-library prelude definitions of a module.

The standard-library prelude is copied into every module, and lowering emits its functions and
methods as definitions with internal linkage: they belong to this module alone, so nothing outside
it can reach them. Most of them are never called. ``PreludeDefinitionDemand`` lets module lowering
leave a prelude definition out at its declaration site and lower it only when the code that was
lowered refers to it.

A definition is lowered when the lowered MIR names it: a call, an invoke, a function value, a
cleanup entry or a dispatch table. Codegen also resolves a few methods of a class from the *type*
of a value rather than from a name in the MIR, so the destructor, the copy, the hash and the
equality method of every class the lowered code uses are lowered as well, and so are those of what
such a class contains.

The methods of a vref witness table are resolved the same way, from the HIR class that stands
behind a vref construction: every method that is named like an interface method of a vref target
of the lowered code is lowered, for every class of the module.

What refers to a definition is read from the MIR itself, so it does not depend on how a HIR call
is lowered: a method that lowering replaces by another symbol (``x.values()`` on a temporary calls
``__values_take__``) is found through the symbol the MIR names.

Everything that is not a prelude definition keeps its place and its linkage. User functions, class
methods and the methods a ``.cyd`` chunk emits for a requested instantiation are external: an
importer links them by symbol, and any external function may be named an entry symbol, so they are
always lowered.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Final

from cyc.hir.class_layout import class_linearization, ordered_class_field_types
from cyc.hir.nodes import (
    HirClass,
    HirConstrainedProtocolType,
    HirFunction,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirFunction, MirModule
from cyc.mir.mir_references import MirReferenceScanner

__all__: list[str] = ["PreludeDefinitionDemand", "is_prelude_definition"]

# The methods codegen looks up on a class when it emits a type descriptor, a copy thunk, a
# destructor wrapper, or a hash and equality callback for a value of that class. No MIR
# instruction names them.
_TYPE_RESOLVED_METHOD_NAMES: Final[frozenset[str]] = frozenset(
    {"__del__", "__hash__", "__eq__", "__assign__"}
)

# A definition lowered in place stands after every definition left out at the same point of the
# declaration walk, because it was appended after them.
_IN_PLACE: Final[int] = 1 << 62

# A function the on-demand rounds added to the module has no place in the declaration walk: it
# stays at the end, in the order it was added in.
_UNPLACED: Final[tuple[int, int, int]] = (_IN_PLACE, 0, 0)


def is_prelude_definition(function: HirFunction, owner: HirClass | None) -> bool:
    """Return whether lowering emits ``function`` as a definition with internal linkage.

    Only the prelude copied into the module is emitted that way: a top-level function carries the
    prelude mark itself, and a method does when its class or the method carries it. Every other
    definition is external.

    Args:
        function: The function or method about to be lowered.
        owner: The class that declares ``function``, or ``None`` for a top-level function.
    """

    if owner is None:
        return bool(function.provenance.is_std_prelude)
    return bool(owner.provenance.is_std_prelude or function.provenance.is_std_prelude)


@dataclass(slots=True)
class _DeferredDefinition:
    """A prelude definition left out at its declaration site until the lowered code refers to it."""

    function: HirFunction
    owner: HirClass | None
    # The place the definition takes in the module when it is lowered after all: the number of
    # definitions and declarations lowered before its declaration site, and its rank among the
    # ones left out at the same point.
    anchor: int
    rank: int
    # The nested functions lowered before its declaration site was reached.
    nested_before: int
    queued: bool = False
    # The nested functions lowering the definition creates, such as the body of a destructor.
    nested: list[MirFunction] = field(default_factory=list)


def _place(entry: _DeferredDefinition) -> tuple[int, int]:
    return (entry.anchor, entry.rank)


class PreludeDefinitionDemand:
    """Decide which prelude definitions a module lowering leaves out, and lower what refers to them.

    One instance belongs to one module lowering. The module orchestrator creates it after module
    preparation, hands it to the declaration sites, and calls ``resolve()`` once at the end.
    """

    def __init__(self, host: FunctionLoweringHost) -> None:
        self._host: FunctionLoweringHost = host
        # Lowering and codegen read these names before any function body is lowered: a target
        # stored in legacy callable storage, and a method a runtime vref call can dispatch to.
        # Their definitions are lowered in place.
        self._named_before_bodies: frozenset[str] = frozenset(
            host._legacy_callable_storage_target_names
            | host.function_runtime_vref_method_names
            | host.function_runtime_vref_reachable_method_names
        )
        # A definition that was left out, by the symbol the lowered MIR spells it with. An entry
        # leaves the table when its definition is lowered, so a later mention asks for nothing.
        self._waiting: dict[str, _DeferredDefinition] = {}
        self._by_function: dict[int, _DeferredDefinition] = {}
        self._pending: list[_DeferredDefinition] = []
        self._used_classes: set[str] = set()
        self._expanded_classes: set[str] = set()
        # The target types of the vref constructions met so far. The type keeps the entry alive,
        # so that a later type cannot reuse its id.
        self._vref_targets: dict[int, HirType] = {}
        self._vref_method_names: set[str] = set()
        # For each class the method sweep has read, by object, the names it read it for. The
        # class table is replaced while a definition is lowered and instantiates a class, so the
        # sweep reads the table of the host every time and meets the new classes.
        self._vref_swept: dict[int, set[str]] = {}
        self._order: dict[int, tuple[int, int, int]] = {}
        self._rank: int = 0
        self._lowered: list[_DeferredDefinition] = []

    def lower_definition(
        self, mir: MirModule, function: HirFunction, owner: HirClass | None
    ) -> None:
        """Lower one definition at its declaration site, or leave it out for ``resolve()``.

        Args:
            mir: The module being lowered.
            function: The top-level function or class method being lowered.
            owner: The class that declares ``function``, or ``None`` for a top-level function.
        """

        self._rank += 1
        internal = is_prelude_definition(function, owner)
        if internal and self._defer(
            function, owner, len(mir.functions), len(self._host._nested_functions)
        ):
            return
        mir_func = self._lower(function, owner)
        self._host._append_lowered_definition(mir, mir_func, internal=internal)

    def holds(self, symbol: str) -> bool:
        """Return whether ``symbol`` names a prelude definition left out and not lowered yet."""

        return symbol in self._waiting

    def resolve(self, mir: MirModule) -> None:
        """Lower the prelude definitions that the code lowered so far refers to.

        Call it once, after the declarations, the function values and the module lifecycle
        functions have been lowered: it reads their MIR. The definitions it lowers are appended
        to ``mir``, and the module is then put back in the order of the declaration walk, so that
        a definition stands where its declaration site would have put it.

        Args:
            mir: The module whose lowered code decides what else has to be lowered.
        """

        if not self._waiting:
            return
        host = self._host
        nested_before = len(host._nested_functions)
        witness_before = len(host._type_object_static_witness_tables)
        constructor_before = len(host._type_object_constructor_tables)
        # Every function lowered so far keeps the place it has now; the ones lowered after all
        # are sorted in among them.
        order = self._order
        for index, function in enumerate(mir.functions):
            order[id(function)] = (index, _IN_PLACE, 0)
        # The nested functions are the last ones the module took over. A definition lowered
        # after all brings its own, and they stand where its body would have put them.
        nested_start = len(mir.functions) - nested_before
        scanner = MirReferenceScanner(self)
        for function in mir.functions:
            scanner.scan_function(function)
        scanner.scan_module(mir)
        self._scan_tables(scanner, 0, 0)
        # A definition that is lowered can refer to another one. Reading what it refers to goes on
        # until nothing new is asked for.
        while True:
            self._demand_methods_resolved_from_types(scanner)
            self._demand_vref_witness_methods()
            if not self._pending:
                break
            batch, self._pending = self._pending, []
            nested_mark = len(host._nested_functions)
            witness_mark = len(host._type_object_static_witness_tables)
            constructor_mark = len(host._type_object_constructor_tables)
            for entry in sorted(batch, key=_place):
                self._lower_deferred(mir, entry, scanner)
            for function in host._nested_functions[nested_mark:]:
                scanner.scan_function(function)
            self._scan_tables(scanner, witness_mark, constructor_mark)
        # The module had taken over the nested functions and the dispatch tables before the
        # definitions of the last rounds were lowered: they get what was added since.
        mir.functions.extend(host._nested_functions[nested_before:])
        mir.type_object_static_witness_tables.extend(
            host._type_object_static_witness_tables[witness_before:]
        )
        mir.type_object_constructor_tables.extend(
            host._type_object_constructor_tables[constructor_before:]
        )
        if self._lowered:
            for entry in sorted(self._lowered, key=_place):
                for offset, function in enumerate(entry.nested):
                    order[id(function)] = (
                        nested_start + entry.nested_before,
                        entry.rank,
                        offset,
                    )
            mir.functions.sort(key=lambda function: order.get(id(function), _UNPLACED))

    def note_name(self, name: str) -> None:
        """Receive a name the MIR writes: queue the definition it names, and remember a class."""

        entry = self._waiting.get(name)
        if entry is not None:
            self._queue(entry)
        # A class a definition lowered late instantiates is in the table of the host only now.
        if name in self._host._classes:
            self._used_classes.add(name)

    def note_function(self, function: HirFunction) -> None:
        """Receive a HIR function the MIR carries as an object and queue it when it was left out."""

        entry = self._by_function.get(id(function))
        if entry is not None:
            self._queue(entry)

    def note_vref_target(self, target: HirType) -> None:
        """Receive the target type of a vref construction, whose witness table codegen builds."""

        self._vref_targets[id(target)] = target

    def _defer(
        self,
        function: HirFunction,
        owner: HirClass | None,
        anchor: int,
        nested_before: int,
    ) -> bool:
        """Leave a prelude definition out, unless its symbol is read before any body is lowered.

        Args:
            function: The definition about to be lowered at its declaration site.
            owner: The class that declares ``function``, or ``None`` for a top-level function.
            anchor: The number of functions the module holds at this point of the declaration walk.
            nested_before: The number of nested functions lowered before this point.
        """

        symbol = self._definition_symbol(function, owner)
        if symbol in self._named_before_bodies or symbol in self._waiting:
            return False
        entry = _DeferredDefinition(function, owner, anchor, self._rank, nested_before)
        self._waiting[symbol] = entry
        self._by_function[id(function)] = entry
        return True

    def _definition_symbol(self, function: HirFunction, owner: HirClass | None) -> str:
        """Return the symbol the declaration site lowers ``function`` under."""

        if owner is None:
            return self._host._lowered_function_name(function)
        return self._host._function_abi_symbol_name(
            function, fallback_owner_name=owner.name
        )

    def _lower(self, function: HirFunction, owner: HirClass | None) -> MirFunction:
        """Lower ``function`` the way its declaration site does: as a method, or as a function."""

        if owner is None:
            return self._host._lower_function(function)
        return self._host._lower_method(function, owner)

    def _lower_deferred(
        self, mir: MirModule, entry: _DeferredDefinition, scanner: MirReferenceScanner
    ) -> None:
        """Lower one definition the lowered code referred to, and read what it refers to in turn."""

        _ = self._waiting.pop(self._definition_symbol(entry.function, entry.owner))
        nested_from = len(self._host._nested_functions)
        mir_func = self._lower(entry.function, entry.owner)
        self._order[id(mir_func)] = (entry.anchor, entry.rank, 0)
        self._host._append_lowered_definition(mir, mir_func, internal=True)
        self._lowered.append(entry)
        entry.nested = self._host._nested_functions[nested_from:]
        scanner.scan_function(mir_func)

    def _queue(self, entry: _DeferredDefinition) -> None:
        if not entry.queued:
            entry.queued = True
            self._pending.append(entry)

    def _scan_tables(
        self, scanner: MirReferenceScanner, witness_from: int, constructor_from: int
    ) -> None:
        """Read the dispatch tables lowered so far: they name the functions they dispatch to."""

        host = self._host
        for table in host._type_object_static_witness_tables[witness_from:]:
            scanner.scan_value(table)
        for table in host._type_object_constructor_tables[constructor_from:]:
            scanner.scan_value(table)

    def _demand_methods_resolved_from_types(self, scanner: MirReferenceScanner) -> None:
        """Queue the destructor, copy, hash and equality methods of every class the code uses.

        A class brings in its base classes, its field types and its type arguments: codegen reaches
        them the same way when it emits the descriptor, the copy or the destructor of a value.
        """

        classes = self._host._classes
        while self._used_classes:
            name = self._used_classes.pop()
            if name in self._expanded_classes:
                continue
            self._expanded_classes.add(name)
            cls = classes.get(name)
            if cls is None:
                continue
            for current in class_linearization(cls, classes):
                self._demand_methods_of(current, _TYPE_RESOLVED_METHOD_NAMES)
                for field_type in ordered_class_field_types(current, classes).values():
                    scanner.scan_type(field_type)
            for type_arg in cls.generic_type_args:
                scanner.scan_type(type_arg)

    def _demand_vref_witness_methods(self) -> None:
        """Queue the methods codegen resolves from the HIR when it builds a vref witness table.

        Codegen fills every slot of the table with the implementation the actual class has for
        the interface method: the specialization made for the slot, a method of the class that
        accepts the call of the interface method, or the interface method itself. It finds them
        through the class, not through the MIR. A table is also looked up at run time by the type
        of a value, and codegen then tries every class of the module as the actual class, so the
        sweep does not tell one class from another.
        """

        names = self._vref_method_names
        while self._vref_targets:
            _, target = self._vref_targets.popitem()
            for method in self._vref_interface_methods(target):
                names.add(method.source_name or method.name)
                # A class that inherits the interface method uses it as it is.
                self.note_function(method)
                for (
                    instance
                ) in method.interface_implementations_by_actual_class.values():
                    self.note_function(instance)
        swept = self._vref_swept
        for name in names:
            for cls in self._host._classes.values():
                done = swept.setdefault(id(cls), set())
                if name not in done:
                    done.add(name)
                    self._demand_methods_of(cls, (name,))

    def _vref_interface_methods(self, target: HirType | None) -> list[HirFunction]:
        """Return the methods that occupy the witness slots of the vref target ``target`` names.

        Args:
            target: The type a vref construction names as its target.

        Returns:
            The interface methods of the protocol or the class it names. A protocol is also a
            target for the base protocols it has defaults for, so their methods are included.
        """

        if isinstance(target, HirConstrainedProtocolType):
            return self._protocol_interface_methods(target.name, set())
        if isinstance(target, HirUnresolvedType):
            return self._named_interface_methods(target.name)
        if isinstance(target, (HirRefType, HirVrefType)):
            return self._vref_interface_methods(target.inner)
        # Codegen names no target for any other type, and refuses the construction.
        return []

    def _named_interface_methods(self, name: str) -> list[HirFunction]:
        """Return the interface methods of the vref target called ``name``."""

        methods = list(self._host._vref_class_interface_methods_for_target_name(name))
        protocols = self._host._protocols
        protocol = protocols.get(name)
        if protocol is None:
            # A target can be spelled with the key of one set of associated types.
            protocol = next(
                (
                    candidate
                    for candidate in protocols.values()
                    if name in candidate.vref_interface_methods_by_key
                ),
                None,
            )
        if protocol is not None:
            methods.extend(self._protocol_interface_methods(protocol.name, set()))
        return methods

    def _protocol_interface_methods(
        self, name: str, seen: set[str]
    ) -> list[HirFunction]:
        """Return the interface methods of the protocol ``name`` and of its base protocols."""

        if name in seen:
            return []
        seen.add(name)
        protocol = self._host._protocols.get(name)
        if protocol is None:
            return []
        methods = list(protocol.vref_interface_methods)
        for keyed in protocol.vref_interface_methods_by_key.values():
            methods.extend(keyed)
        for base_type in protocol.base_types:
            if isinstance(base_type, (HirConstrainedProtocolType, HirUnresolvedType)):
                methods.extend(self._protocol_interface_methods(base_type.name, seen))
        return methods

    def _demand_methods_of(self, cls: HirClass, names: Collection[str]) -> None:
        """Queue the methods declared on ``cls`` under one of ``names``.

        Codegen finds a method through its class, so the members, the method definitions and the
        scope overloads are all read. A specialization made for an interface slot keeps the name
        of the method it specializes. The methods a base class declares are queued when the base
        is visited.
        """

        for member in cls.members:
            if (
                isinstance(member, HirFunction)
                and (member.source_name or member.name) in names
            ):
                self.note_function(member)
        for member in cls.method_definitions.values():
            if (member.source_name or member.name) in names:
                self.note_function(member)
        if cls.scope is None:
            return
        for name in names:
            overloads = cls.scope.overloads.get(name)
            if overloads is not None:
                for method in overloads.funcs:
                    self.note_function(method)
