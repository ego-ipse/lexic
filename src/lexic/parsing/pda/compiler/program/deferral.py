"""Deferral — which frame-level items own a deferred loop's span, and the loopbacks they stop at.

A deferred loop (:attr:`~lexic.parsing.pda.analysis.taxonomy.LoopMarks.deferred`)
runs longest where it is matched, and its stops are held by the item whose
frame-less descent reaches it: the OWNER, the one place the kernel can park the
state the take commits and resume a stop from. Marking lifts each loop's mark
(:attr:`~lexic.parsing.pda.compiler.program.flatten.FlatArm.deferred`, set
per item by the flattener) onto its owner's arm, and clears it everywhere else,
so a frame-less run carries no mark and the kernel tests one slot per span.
"""

from __future__ import annotations

from lexic.parsing.pda.compiler.program.flatten import (
    FlatArm,
    FlatClone,
    all_clones,
    clone_arms,
    landing_targets,
    sub_run_roots,
)
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_DISPATCH,
    GATE_ATTEMPT,
    OP_GRP,
    OP_LEAF1,
    OP_REF,
    OP_V1,
    OP_VDISP,
    OP_VRUN,
    OP_VSTR,
)
from lexic.parsing.pda.core.loopback import Loopback

__all__ = ["Deferral", "mark_deferred"]

SPAN_OPS = (OP_V1, OP_VRUN, OP_VSTR, OP_VDISP, OP_LEAF1)
"""The item codes whose frame-less descent the driver matches as ONE span
(``PdaKernel._match_span``): where a deferred run stands inside the payload,
the item owns the span's stops."""


class Deferral:
    """What a program defers, as one record read once per parse.

    :ivar loopbacks: Every distinct :class:`Loopback` an owner carries.
    :ivar shared: Whether every owner carries the same loopback — then a
        window position inside a span is a candidate stop of it, untested.
    :ivar withheld: The marked items no owner takes, named ``clone[i]``: a
        loop the attempt-inline path runs, a framed loop whose iterations
        push frames, or an owner a repetition encloses — each runs the base
        way, longest, and the stops inside it are not held.
    """

    __slots__ = ("loopbacks", "shared", "withheld")

    def __init__(self, loopbacks: tuple[Loopback, ...], withheld: tuple[str, ...]):
        """Bind the distinct loopbacks and the items no owner took."""
        self.loopbacks = loopbacks
        self.shared = len(loopbacks) == 1
        self.withheld = withheld

    def positions(self, text: str) -> list[int]:
        """Every candidate stop in ``text``, ascending: a position some
        loopback stands at (:meth:`Loopback.positions`). Empty where the text
        can defer nothing — the parse then runs the plain kernel."""
        if len(self.loopbacks) == 1:
            return self.loopbacks[0].positions(text)
        found: set[int] = set()
        for loopback in self.loopbacks:
            found.update(loopback.positions(text))
        return sorted(found)

    def __repr__(self) -> str:
        """The loopbacks, and how many items were withheld."""
        return f"Deferral({list(self.loopbacks)}, withheld={len(self.withheld)})"


def mark_deferred(roots: list[FlatClone]) -> Deferral | None:
    """Lift every deferred loop's mark onto its owner's arm, mark the attempt
    sub-run roots that can hold a park, and return the program's deferral —
    ``None`` where no owner commits a deferred span.

    An owner is an item of a FRAMED clone's arm: a span item whose frame-less
    payload holds a deferred run (:data:`SPAN_OPS`), an attempt-gated
    iteration whose leaf payload holds one, or a marked loop of the arm
    itself. An owner a repetition encloses inside its own payload is withheld:
    the repeated item's spans are the parkable ones, and the enclosing take
    is not a carving the loop's stops can choose.

    :param roots: The program's clones, as :func:`flatten_clones` returns them.
    """
    clones = all_clones(roots)
    marks = _Marks(clones)
    owners: dict[int, dict[int, Loopback]] = {}
    arms: dict[int, FlatArm] = {}
    withheld: list[str] = []
    for clone in clones:
        if clone.leaf:
            continue
        for arm in clone_arms(clone):
            found = _owned(arm, marks, withheld, clone.name)
            if found:
                owners[id(arm)] = found
                arms[id(arm)] = arm
    for arm in marks.arms:
        arm.deferred = None
    if not owners:
        return None
    loopbacks: dict[Loopback, None] = {}
    for key, found in owners.items():
        arm = arms[key]
        arm.deferred = tuple(found.get(i) for i in range(arm.n))
        loopbacks.update(dict.fromkeys(found.values()))
    _mark_park_roots(clones, {id(arms[key]) for key in owners})
    return Deferral(tuple(loopbacks), tuple(withheld))


class _Marks:
    """The flattener's item-level marks, and what each clone HOLDS through its
    frame-less descent: the union of the marks on its own arms and on every
    leaf payload and dispatch target below, memoised per clone."""

    def __init__(self, clones: list[FlatClone]) -> None:
        """Read every arm's marks once."""
        self.arms: list[FlatArm] = []
        self.own: dict[int, Loopback] = {}
        self._held: dict[int, Loopback | None] = {}
        for clone in clones:
            for arm in clone_arms(clone):
                if arm.deferred is None:
                    continue
                self.arms.append(arm)
                self.own[id(arm)] = _union(arm.deferred)

    def holds(self, clone: FlatClone) -> Loopback | None:
        """The loopback of every deferred run ``clone`` reaches frame-lessly."""
        if id(clone) in self._held:
            return self._held[id(clone)]
        self._held[id(clone)] = None  # a cycle holds nothing through itself
        found: list[Loopback] = []
        for arm in clone_arms(clone):
            own = self.own.get(id(arm))
            if own is not None:
                found.append(own)
            found.extend(
                held for held in map(self.holds, _frameless(arm)) if held is not None
            )
        if clone.mode == BUILD_DISPATCH:
            found.extend(
                held
                for held in map(self.holds, landing_targets(clone))
                if held is not None
            )
        self._held[id(clone)] = held = _union(found) if found else None
        return held

    def encloses(self, payload: FlatClone, skip: tuple[FlatArm, int]) -> bool:
        """Whether a repeated item inside ``payload``'s frame-less subtree,
        other than ``skip``, holds a deferred run."""
        for clone in _frameless_closure(payload):
            for arm in clone_arms(clone):
                for j, item in enumerate(arm.payloads):
                    if not isinstance(item, FlatClone) or (
                        arm is skip[0] and j == skip[1]
                    ):
                        continue
                    if arm.his[j] != 1 and self.holds(item) is not None:
                        return True
        return False


def _owned(
    arm: FlatArm, marks: _Marks, withheld: list[str], name: str
) -> dict[int, Loopback]:
    """The items of a framed clone's ``arm`` that own a deferred span, each with
    its loopback; the marked items no owner takes are appended to ``withheld``."""
    found: dict[int, Loopback] = {}
    own = arm.deferred
    for i, (kind, payload) in enumerate(zip(arm.kinds, arm.payloads)):
        mark = own[i] if own is not None else None
        held = marks.holds(payload) if isinstance(payload, FlatClone) else None
        if mark is None and held is None:
            continue
        gated = kind in (OP_REF, OP_GRP) and arm.gate_kinds[i] == GATE_ATTEMPT
        if held is not None and (gated or kind in SPAN_OPS):
            if marks.encloses(payload, (arm, i)):
                withheld.append(f"{name}[{i}]")
                continue
            found[i] = held if mark is None else mark.union(held)
        elif mark is not None and kind in SPAN_OPS:
            found[i] = mark
        elif mark is not None or isinstance(payload, FlatClone) and payload.leaf:
            withheld.append(f"{name}[{i}]")
    return found


def _frameless_closure(payload: FlatClone) -> list[FlatClone]:
    """``payload`` and every clone its frame-less descent reaches, each once."""
    found: dict[int, FlatClone] = {id(payload): payload}
    work = [payload]
    while work:
        for arm in clone_arms(work.pop()):
            for item in _frameless(arm):
                if id(item) not in found:
                    found[id(item)] = item
                    work.append(item)
    return list(found.values())


def _frameless(arm: FlatArm) -> list[FlatClone]:
    """The clone payloads of ``arm`` the driver runs without a frame."""
    return [p for p in arm.payloads if isinstance(p, FlatClone) and p.leaf]


def _union(loopbacks: tuple[Loopback | None, ...] | list[Loopback]) -> Loopback:
    """One loopback over several (:meth:`Loopback.union`)."""
    found = [lb for lb in loopbacks if lb is not None]
    whole = found[0]
    for loopback in found[1:]:
        whole = whole.union(loopback)
    return whole


def _mark_park_roots(clones: list[FlatClone], owner_arms: set[int]) -> None:
    """Set :attr:`FlatClone.park_root` on every attempt sub-run root (closed
    under landing targets, as ``sub_root`` is) from which an owner arm is
    reachable and which ``sub_root`` leaves unmarked: the deferring kernel
    marks such a root's start, so a park inside the sub-run names it."""
    reaches = {id(c) for c in clones if any(id(a) in owner_arms for a in clone_arms(c))}
    changed = True
    while changed:
        changed = False
        for clone in clones:
            if id(clone) in reaches:
                continue
            below = landing_targets(clone)
            for arm in clone_arms(clone):
                below.extend(p for p in arm.payloads if isinstance(p, FlatClone))
            if any(id(b) in reaches for b in below):
                reaches.add(id(clone))
                changed = True
    for clone in sub_run_roots(clones):
        if id(clone) in reaches and not clone.sub_root:
            clone.park_root = True
            clone.marks_start = True
