"""Names and types that lowered MIR mentions.

Lowering a module on demand needs to know what the code it has already lowered refers to. A call
names its callee; a function value, a destructor pushed on the runtime cleanup stack and a dispatch
table name a function without calling it; and codegen resolves a few methods from a *type* instead
of from a name, so the classes a type names matter as well.

``MirReferenceScanner`` reads a lowered function, or one module-level value, once and hands every
string and every ``HirFunction`` it meets to a ``MirReferenceSink``. It reports names as they are
written in the MIR and does not decide what they stand for: the sink knows which names it waits for.

A vref construction is reported apart, by the type it names as its target. Codegen builds the
witness tables of that target from the classes and protocols of the HIR module, and no instruction
names the methods that end up in them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import fields, is_dataclass
from functools import cache
from operator import attrgetter
from typing import Final, Protocol, cast

from cyc.hir.nodes import (
    HirArrayIteratorType,
    HirArrayType,
    HirAssociatedTypeRef,
    HirClass,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirModule,
    HirPrimitiveType,
    HirProtocol,
    HirRefType,
    HirTupleIteratorType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode

__all__: list[str] = ["MirReferenceScanner", "MirReferenceSink"]

FieldReader = Callable[[object], tuple[object, ...]]

# The instructions codegen answers with a witness table: it reads the target type of the vref
# from the payload of the instruction.
_VREF_TABLE_OPCODES: Final[frozenset[Opcode]] = frozenset(
    {Opcode.VREF_CONSTRUCT, Opcode.TYPE_OBJECT_OWNED_RESULT_VREF}
)


class MirReferenceSink(Protocol):
    """Receiver of the names and functions that lowered MIR mentions."""

    def note_name(self, name: str) -> None:
        """Receive one name written in the MIR: a function symbol, a class name, or a string."""

    def note_function(self, function: HirFunction) -> None:
        """Receive a HIR function that the MIR carries as an object."""

    def note_vref_target(self, target: HirType) -> None:
        """Receive the target type of a vref construction, whose witness table codegen builds."""


@cache
def _field_reader(kind: type) -> FieldReader | None:
    """Return a function that yields the dataclass fields of an instance of ``kind``.

    Returns:
        A reader, or ``None`` when ``kind`` is not a dataclass. A value of another type is a leaf:
        a scope, an overload set or an enum member holds nothing that lowering wrote into the MIR.
    """

    if not is_dataclass(kind):
        return None
    names = [item.name for item in fields(kind)]
    if not names:
        return None
    if len(names) == 1:
        # ``attrgetter`` returns the attribute itself, not a one-element tuple, for a single name.
        return lambda value, name=names[0]: (getattr(value, name),)
    return attrgetter(*names)


def _contained_types(value: object) -> Iterator[HirType]:
    """Yield the types that one field of a type node holds, directly or in one container."""

    if isinstance(value, HirType):
        yield value
    elif isinstance(value, Mapping):
        # The narrowed type is a mapping of unknown arguments; what it holds is read as objects.
        for item in cast(Mapping[object, object], value).values():
            if isinstance(item, HirType):
                yield item
    elif isinstance(value, (list, tuple)):
        for item in cast(Iterable[object], value):
            if isinstance(item, HirType):
                yield item


class MirReferenceScanner:
    """Report every module-level name and type that lowered MIR mentions, reading each value once.

    The scanner stays valid across several reads: a variable or a type is reported the first time it
    is met, so a later function can be read without repeating what an earlier one already said.
    """

    def __init__(self, sink: MirReferenceSink) -> None:
        self._sink: MirReferenceSink = sink
        self._seen: set[int] = set()
        # The value keeps a reported type alive, so that a later type cannot reuse its id.
        self._types: dict[int, HirType] = {}

    def scan_module(self, mir: MirModule) -> None:
        """Report the names and types of the module-level storage and metadata."""

        for global_var in mir.global_vars:
            self.scan_type(global_var.type)
        self.scan_value(mir.callable_abi_metadata)
        for name in mir.legacy_callable_storage_target_names:
            self._sink.note_name(name)
        for class_name, origin in mir.external_dependency_value_type_origins:
            self._sink.note_name(class_name)
            self._sink.note_name(origin)

    def scan_function(self, function: MirFunction) -> None:
        """Report every name and type that one lowered function mentions."""

        if not function.blocks:
            # An external declaration has no body and mentions nothing.
            return
        for var in function.params:
            self._variable(var)
        for var in function.locals:
            self._variable(var)
        # The stack slots lowering allocated for declarations are the same variables as the
        # locals of a function in most cases; reading them costs one set lookup each.
        for var in function.decl_allocs.values():
            self._variable(var)
        self.scan_type(function.return_type)
        for region in function.eh_regions:
            self.scan_value(region)
        for landing_block in function.landing_blocks.values():
            self.scan_value(landing_block)
        for block in function.blocks.values():
            for instr in block.instructions:
                if type(instr) is MirInstr:
                    self._three_address(instr)
                else:
                    self.scan_value(instr)
            terminator = block.terminator
            if type(terminator) is MirInstr:
                self._three_address(terminator)
            elif terminator is not None:
                self.scan_value(terminator)

    def scan_value(self, value: object) -> None:
        """Report everything one value mentions, and the same for what it contains."""

        if isinstance(value, MirVar):
            self._variable(value)
        elif isinstance(value, MirOperand):
            # The kind of an operand is not a name; its type and what it holds are.
            self.scan_type(value.type)
            self.scan_value(value.value)
        elif isinstance(value, str):
            self._sink.note_name(value)
        elif isinstance(value, (int, float, bool, bytes)) or value is None:
            return
        else:
            self._scan_nested(value)

    def scan_type(self, typ: object) -> None:
        """Report every class a type names, directly or through what it contains."""

        if not isinstance(typ, HirType):
            return
        pending: list[HirType | None] = [typ]
        while pending:
            current = pending.pop()
            if current is None:
                continue
            marker = id(current)
            if marker in self._types:
                continue
            self._types[marker] = current
            if isinstance(current, HirUnresolvedType):
                self._sink.note_name(current.name)
            elif isinstance(current, HirGenericClassType):
                self._sink.note_name(current.name)
                pending.extend(current.type_args)
            elif isinstance(current, HirConstrainedProtocolType):
                self._sink.note_name(current.name)
                pending.extend(current.associated_types.values())
            elif isinstance(current, HirArrayType):
                pending.append(current.inner)
                self.scan_value(current.size)
            elif isinstance(current, HirTupleType):
                pending.extend(current.elements)
            elif isinstance(current, HirTupleIteratorType):
                pending.extend(current.elements)
                pending.append(current.value_type)
            elif isinstance(current, HirFuncType):
                pending.extend(current.params)
                pending.append(current.return_type)
            elif isinstance(current, HirUnionType) or is_variant_family_type(current):
                pending.extend(current.members)
            elif isinstance(
                current,
                (
                    HirRefType,
                    HirCrefType,
                    HirVrefType,
                    HirConstType,
                    HirTypeObjectType,
                    HirArrayIteratorType,
                ),
            ):
                pending.append(current.inner)
            elif isinstance(
                current, (HirPrimitiveType, HirUrefType, HirAssociatedTypeRef)
            ):
                continue
            else:
                # A type constructor this scanner does not know by name: read the types its
                # fields hold, so that a new one is not skipped silently.
                reader = _field_reader(type(current))
                if reader is not None:
                    for item in reader(current):
                        pending.extend(_contained_types(item))

    def _three_address(self, instr: MirInstr) -> None:
        """Read one ordinary instruction: its destination variable and its two operands."""

        if instr.opcode in _VREF_TABLE_OPCODES:
            self._vref_target(instr)
        dest = instr.dest
        if dest is not None:
            self._variable(dest)
        lhs = instr.lhs
        if lhs is not None:
            self.scan_type(lhs.type)
            self.scan_value(lhs.value)
        rhs = instr.rhs
        if rhs is not None:
            self.scan_type(rhs.type)
            self.scan_value(rhs.value)

    def _vref_target(self, instr: MirInstr) -> None:
        """Report the target type a vref construction carries in its payload."""

        payload = instr.rhs.value if instr.rhs is not None else None
        if isinstance(payload, dict):
            # A MIR operand carries an opaque payload; codegen reads this one the same way.
            target = cast(dict[str, object], payload).get("target_type")
            if isinstance(target, HirType):
                self._sink.note_vref_target(target)

    def _variable(self, var: MirVar) -> None:
        """Read one MIR variable: its type, its layout class and its runtime vref type."""

        marker = id(var)
        if marker in self._seen:
            return
        self._seen.add(marker)
        self.scan_type(var.type)
        if var.type_hint is not None:
            self._sink.note_name(var.type_hint)
        if var.vref_actual_type is not None:
            self.scan_value(var.vref_actual_type)

    def _scan_nested(self, value: object) -> None:
        """Read a value that is neither a variable nor a scalar, descending into what it holds."""

        if isinstance(value, HirType):
            self.scan_type(value)
            return
        if isinstance(value, HirFunction):
            self._sink.note_function(value)
            return
        if isinstance(value, HirClass):
            self._sink.note_name(value.name)
            return
        if (
            value is None
            # A module or a protocol is reached through a name that resolved to it. Its
            # declarations are not something this value refers to.
            or isinstance(value, (str, int, float, bool, bytes, HirModule, HirProtocol))
        ):
            return
        marker = id(value)
        if marker in self._seen:
            return
        self._seen.add(marker)
        if isinstance(value, Mapping):
            for item in cast(Mapping[object, object], value).values():
                self.scan_value(item)
            return
        if isinstance(value, (list, tuple, set, frozenset)):
            for item in cast(Iterable[object], value):
                self.scan_value(item)
            return
        reader = _field_reader(type(value))
        if reader is None:
            return
        for item in reader(value):
            self.scan_value(item)
