"""Endings — where the frames of a stack end, and which way of a boundary ends them later.

Leftmost-longest ranks two ways of a boundary at the outermost frame they end
apart. A finished drive of one way says where that way ends each frame; what
the grammar still asks after an item, read back from the end of the text, can
say where every way has to, and what the frames have left to read, read forward
(:mod:`.reach`), that none goes further. :class:`Endings` holds the two
together, for the one drive a live set may settle on (:mod:`.witness`).
"""

from __future__ import annotations

from functools import partial
from typing import NamedTuple, Self

from lexic.parsing.pda.compiler.program.flatten import FlatArm, FlatClone
from lexic.parsing.pda.compiler.program.opcodes import OP_LIT, OP_LIT1, TERMINAL_OPS
from lexic.parsing.pda.runtime.admission import Boundary, Choice
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING
from lexic.parsing.pda.runtime.kernel.verdicts.witness.reach import ends_by, iterated

__all__ = ["Endings", "carried", "ends_longest", "item_end"]


class Endings[Carry](NamedTuple):
    """Where one finished drive of a boundary's way ends the boundary's frames.

    :ivar text: The text the drive read.
    :ivar stack: The stack the boundary stands on.
    :ivar item: The top frame's item the boundary is about.
    :ivar pos: Where the boundary stands.
    :ivar ends: Where the drive ended each frame, by depth.
    :ivar fixed: Where every way has to end each frame, by depth, then the
        item itself; ``-1`` where the text does not say.
    :ivar last: Whether no way ends the frame later than the drive did, by
        depth, as far in as it was asked (:meth:`_lasts`).
    """

    text: str
    stack: list[Frame[Carry]]
    item: int
    pos: int
    ends: list[int]
    fixed: list[int]
    last: list[bool]

    @classmethod
    def read(
        cls, text: str, boundary: tuple[list[Frame[Carry]], int, int], ends: list[int]
    ) -> Self:
        """The endings of a drive that ended the frames at ``ends``.

        :param boundary: The stack it stands on, the item it is about, and where.
        """
        stack, item, pos = boundary
        fixed = [len(text)]
        fixed += [item_end(text, stack[: depth + 1]) for depth in range(len(stack))]
        return cls(text, stack, item, pos, ends, fixed, [True])

    def _lasts(self, depth: int) -> bool:
        """Whether no way ends frame ``depth`` later than the drive did; the
        frames outside it are asked first."""
        while len(self.last) <= depth:
            self.last.append(self._ends_last(len(self.last)))
        return self.last[depth]

    def _ends_last(self, depth: int) -> bool:
        """Whether no way from the boundary on ends frame ``depth`` later: it ended
        where the one outside it did, at the one place the text leaves it, or
        where nothing in it can read on. The last says so of this frame alone,
        so it counts only where a later end of it would rank higher."""
        end = self.ends[depth]
        if self.fixed[depth] == end:
            return True
        if self.last[depth - 1] and end == self.ends[depth - 1]:
            return True
        item = self.stack[depth - 1].suspended()
        return self._reaches(depth - 1, item) and ends_by(
            self.text, self.stack[depth:], self.pos, end
        )

    def outlast(self, other: list[int]) -> bool:
        """Whether the drive's way is kept over a reading of another way whose
        frames ended at ``other`` so far: at the first frame, outermost first,
        that the two end apart, the drive ends it later."""
        carrying = carried(self.stack, self.item)
        for depth, (mine, theirs) in enumerate(zip(self.ends, other)):
            if depth >= carrying:  # it ends where the boundary's own way does
                return self._ranks(depth)
            if theirs == mine or theirs == PENDING and self.fixed[depth] == mine:
                continue
            if theirs != PENDING:
                return 0 <= theirs < mine and self._ranks(depth)
            if not (self._ranks(depth) and self._lasts(depth)):
                return False
        arm = self.stack[-1].arm
        return (
            ends_longest(arm, self.item)
            or self.fixed[-1] >= 0
            or (self.item == arm.n - 1 and self._lasts(len(self.stack) - 1))
        )

    def proved(self, choices: list[Choice]) -> list[tuple[Boundary, int]]:
        """The drive's own choices past the boundary as the answers a decided
        set leaves (``Ahead.answers``), last first: up to the first one it
        does not prove, whose frames another way may end later. The frame a
        choice was made under may have gone on since the boundary: its item is
        the choice's, not the one it stood in there."""
        plan: list[tuple[Boundary, int]] = []
        for key, way, depth, under in choices:
            if depth < 0 or not all(map(self._lasts, range(depth))):
                break
            if under >= 0 and not self._reaches(depth - 1, under):
                break
            plan.append((key, way))
        plan.reverse()
        return plan

    def _ranks(self, depth: int) -> bool:
        """Whether ending frame ``depth`` later ranks a way higher: the item it
        was pushed from is taken once, or ends in one place. A loop is ranked
        by its whole reach before any one iteration's."""
        if depth == 0:
            return True
        item = self.stack[depth - 1].suspended()
        return self.fixed[depth] >= 0 or self._reaches(depth - 1, item)

    def _reaches(self, depth: int, item: int) -> bool:
        """Whether a later end of what ``item`` of frame ``depth`` pushed is a
        later end of the item: it is taken once, or it ended where its frame
        did, and no way ends that later."""
        once = self.stack[depth].arm.his[item] == 1
        return once or (self._filled(depth, item) and self._lasts(depth))

    def _filled(self, depth: int, item: int) -> bool:
        """Whether ``item`` ended where its frame ``depth`` did: it is the last,
        or the text leaves the ones after it nothing to take."""
        ends = {self.ends[depth]}
        return _after(self.text, self.stack[depth].arm, item, ends) == ends


def carried[Carry](stack: list[Frame[Carry]], item: int) -> int:
    """The least depth from which every frame of ``stack`` ends where a choice
    at ``item`` of the top one does; ``len(stack)`` where not even that does.

    The top frame, when the item is its last and its longest iteration its
    longest reach; then each frame whose last item, taken once, is the next."""
    depth = len(stack)
    arm = stack[-1].arm
    if item != arm.n - 1 or not ends_longest(arm, item):
        return depth
    depth -= 1
    while depth:
        arm, item = stack[depth - 1].arm, stack[depth - 1].suspended()
        if item != arm.n - 1 or arm.his[item] != 1:
            break
        depth -= 1
    return depth


def ends_longest(arm: FlatArm, item: int) -> bool:
    """Whether taking ``item``'s longest iteration each time reaches furthest:
    it is taken once, or an iteration has one place to end, which leaves the
    loop one chain of ends."""
    return arm.his[item] == 1 or _one_end(arm, item)


def _one_end(arm: FlatArm, item: int) -> bool:
    """Whether an iteration of ``item`` from any one place can end in one place
    only."""
    kind, load = arm.kinds[item], arm.payloads[item]
    return kind in TERMINAL_OPS or (isinstance(load, FlatClone) and _selects_one(load))


def _selects_one(load: FlatArm | FlatClone) -> bool:
    """Whether ``load`` is a clone whose next character selects, through any
    further dispatch, one arm of terminals, each taken a fixed number of
    times."""
    if isinstance(load, FlatArm):
        counts = zip(load.kinds, load.los, load.his)
        return all(kind in TERMINAL_OPS and lo == hi for kind, lo, hi in counts)
    if load.default is not None or load.attempt or not load.selectors:
        return False
    if load.wide_selectors or load.struct_arm:
        return False
    return all(_selects_one(target) for *_first, target in load.selectors)


def item_end[Carry](text: str, frames: list[Frame[Carry]]) -> int:
    """The one place the item the last of ``frames`` is suspended in can end,
    for the outermost of them to end where ``text`` does; ``-1`` if several.

    Every frame above the last stands in an item that repeats no more: one
    that could would leave the text after it to another iteration."""
    ends = {len(text)}
    for frame in frames:
        item = frame.suspended()
        if frame is not frames[-1] and frame.arm.his[item] != 1:
            return -1
        found = _after(text, frame.arm, item, ends)
        if found is None:
            return -1
        ends = found
    return next(iter(ends)) if len(ends) == 1 else -1


def _after(text: str, arm: FlatArm, item: int, ends: set[int]) -> set[int] | None:
    """Every place the items of ``arm`` after ``item`` can start from to end in
    ``ends``, as :func:`_starts` says it of one."""
    found: set[int] | None = ends
    for j in range(arm.n - 1, item, -1):
        if found is None:
            return None
        found = _starts(text, arm, j, found)
    return found


def _starts(text: str, arm: FlatArm, j: int, ends: set[int]) -> set[int] | None:
    """Every place item ``j`` of ``arm`` can start from to end in ``ends``, or
    more; ``None`` where it runs a rule this does not read."""
    return iterated(ends, (arm.los[j], arm.his[j]), partial(_once, text, arm, j))


def _once(text: str, arm: FlatArm, j: int, ends: set[int]) -> set[int] | None:
    """:func:`_starts` for one iteration of the item."""
    kind, load = arm.kinds[j], arm.payloads[j]
    if kind in (OP_LIT, OP_LIT1):
        return {end - len(load) for end in ends if text.endswith(load, 0, end)}
    if kind in TERMINAL_OPS:
        chars, negated = load
        return {
            end - 1 for end in ends if end and (text[end - 1] in chars) != bool(negated)
        }
    if not isinstance(load, FlatClone) or load.entry is None:
        return None
    found: set[int] | None = ends
    for k in range(load.entry.n - 1, -1, -1):
        if found is None:
            return None
        found = _starts(text, load.entry, k, found)
    return found
