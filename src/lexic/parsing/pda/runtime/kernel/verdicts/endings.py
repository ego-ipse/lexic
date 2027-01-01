"""Endings — where the frames of a stack end, and which way of a boundary ends them later.

Leftmost-longest ranks two ways of a boundary at the outermost frame they end
apart. A finished drive of one way says where that way ends each frame; what
the grammar still asks after an item, read back from the end of the text, can
say where every way has to. :class:`Endings` holds the two together, for the
one drive a live set may settle on (:mod:`.witness`).
"""

from __future__ import annotations

from typing import NamedTuple, Self

from lexic.parsing.pda.compiler.program.flatten import FlatArm, FlatClone
from lexic.parsing.pda.compiler.program.opcodes import OP_LIT, OP_LIT1, TERMINAL_OPS
from lexic.parsing.pda.runtime.admission import Boundary, Choice
from lexic.parsing.pda.runtime.build import Frame
from lexic.parsing.pda.runtime.kernel.verdicts.floors import PENDING

__all__ = ["Endings", "carried", "ends_longest", "item_end"]


class Endings[Carry](NamedTuple):
    """Where one finished drive of a boundary's way ends the boundary's frames.

    :ivar stack: The stack the boundary stands on.
    :ivar item: The top frame's item the boundary is about.
    :ivar ends: Where the drive ended each frame, by depth.
    :ivar fixed: Where every way has to end each frame, by depth, then the
        item itself; ``-1`` where the text does not say.
    :ivar last: Whether no way ends the frame later than the drive did.
    """

    stack: list[Frame[Carry]]
    item: int
    ends: list[int]
    fixed: list[int]
    last: list[bool]

    @classmethod
    def read(
        cls, text: str, stack: list[Frame[Carry]], item: int, ends: list[int]
    ) -> Self:
        """The endings of a drive that ended ``stack``'s frames at ``ends``."""
        fixed = [len(text)]
        fixed += [item_end(text, stack[: depth + 1]) for depth in range(len(stack))]
        last = [True]
        for depth in range(1, len(stack)):
            outer = last[-1] and ends[depth] == ends[depth - 1]
            last.append(outer or fixed[depth] == ends[depth])
        return cls(stack, item, ends, fixed, last)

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
            if not (self.last[depth] and self._ranks(depth)):
                return False
        arm = self.stack[-1].arm
        return (
            ends_longest(arm, self.item)
            or self.fixed[-1] >= 0
            or (self.item == arm.n - 1 and self.last[-1])
        )

    def proved(self, choices: list[Choice]) -> list[tuple[Boundary, int]]:
        """The drive's own choices past the boundary as the answers a decided
        set leaves (``RunScope.answers``), last first: up to the first one it
        does not prove, whose frames another way may end later."""
        plan: list[tuple[Boundary, int]] = []
        for key, way, depth in choices:
            if depth < 0 or not all(self.last[:depth]) or not self._ranks(depth):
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
        outer = self.stack[depth - 1]
        item = outer.suspended()
        return (
            outer.arm.his[item] == 1
            or self.fixed[depth] >= 0
            or (item == outer.arm.n - 1 and self.last[depth - 1])
        )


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
    it is taken once, or every iteration is one character."""
    return arm.his[item] == 1 or _one_character(arm, item)


def _one_character(arm: FlatArm, item: int) -> bool:
    """Whether every iteration of ``item`` is one character long."""
    kind, load = arm.kinds[item], arm.payloads[item]
    if kind in TERMINAL_OPS:
        return kind not in (OP_LIT, OP_LIT1) or len(load) == 1
    if not isinstance(load, FlatClone) or load.default is not None:
        return False
    if load.attempt or load.wide_selectors or load.struct_arm or not load.selectors:
        return False
    return all(_character(target) for *_first, target in load.selectors)


def _character(target: FlatArm | FlatClone) -> bool:
    """Whether a selector's target is an arm of one character."""
    return (
        isinstance(target, FlatArm)
        and target.n == 1
        and target.los[0] == target.his[0] == 1
        and target.kinds[0] in TERMINAL_OPS
        and _one_character(target, 0)
    )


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
        for j in range(frame.arm.n - 1, item, -1):
            found = _starts(text, frame.arm, j, ends)
            if found is None:
                return -1
            ends = found
    return next(iter(ends)) if len(ends) == 1 else -1


def _starts(text: str, arm: FlatArm, j: int, ends: set[int]) -> set[int] | None:
    """Every place item ``j`` of ``arm`` can start from to end in ``ends``, or
    more; ``None`` where it runs a rule this does not read."""
    low, high = arm.los[j], arm.his[j]
    out = set(ends) if low == 0 else set()
    now, count = ends, 0
    while now and (high < 0 or count < high):
        before = _once(text, arm, j, now)
        if before is None:
            return None
        now, count = before - out, count + 1
        if count >= low:
            out |= now
    return out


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
