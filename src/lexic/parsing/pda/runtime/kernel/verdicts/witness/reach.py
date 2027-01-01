"""Reach — how far a stretch of text can be read by what a stack has left to read.

A drive that ended a frame at one place says nothing of the other ways it could
have gone. Where none of them can read the character standing there, none ends
the frame later. :func:`ends_by` asks that of the frames themselves, place by
place, over the text between a choice and the end, and no further.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from lexic.parsing.pda.compiler.program.flatten import (
    FlatArm,
    FlatClone,
    clone_arms,
    landing_targets,
)
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_DISPATCH,
    OP_LIT,
    OP_LIT1,
    TERMINAL_OPS,
)
from lexic.parsing.pda.runtime.build import Frame

__all__ = ["ends_by", "iterated"]

REACH_MAX = 256
"""How much text is read for one end at most: what it costs grows with the
square of the text where loops nest."""

REACH_DEPTH = 64
"""How many clones deep it reads, each level a call on the Python stack."""


def iterated(
    places: set[int],
    bounds: tuple[int, int],
    once: Callable[[set[int]], set[int] | None],
) -> set[int] | None:
    """Every place an item leads to from ``places``, taken from ``bounds[0]`` to
    ``bounds[1]`` times (negative: without bound), or more; ``None`` where
    ``once``, one iteration, says so."""
    low, high = bounds
    out = set(places) if low == 0 else set()
    now, count = places, 0
    while now and (high < 0 or count < high):
        after = once(now)
        if after is None:
            return None
        now, count = after - out, count + 1
        if count >= low:
            out |= now
    return out


def ends_by[Carry](text: str, frames: list[Frame[Carry]], start: int, end: int) -> bool:
    """Whether no way on from ``start`` ends the outermost of ``frames`` past
    ``end``, where one way ended it. ``False`` too where this cannot say, and
    where that way is not among those it finds: then it reads the frames
    otherwise than the drive did."""
    if end >= len(text):
        return True
    if end - start > REACH_MAX:
        return False
    return end in (_Reach(text, end).out_of(frames, start) or ())


class _Reach:
    """The places items lead to in ``text`` up to ``end``. Each method answers
    ``None`` where a way may read the character at ``end``, or runs what this
    does not read.

    :ivar depth: How many clones deep it is reading.
    :ivar found: What each clone led to from each place; ``None`` also while it
        is being found, so that a rule that comes back to itself is not read.
    """

    __slots__ = ("depth", "end", "found", "text")

    depth: int
    end: int
    found: dict[tuple[int, int], set[int] | None]
    text: str

    def __init__(self, text: str, end: int) -> None:
        """Nothing found yet."""
        self.text = text
        self.end = end
        self.depth = 0
        self.found = {}

    def out_of[Carry](self, frames: list[Frame[Carry]], start: int) -> set[int] | None:
        """Out of ``frames``, outermost first, as they stand at ``start``."""
        found: set[int] | None = {start}
        for frame in reversed(frames):
            arm, item = frame.arm, frame.suspended()
            if found and (frame is frames[-1] or arm.his[item] != 1):
                found = self.items(arm, range(item, item + 1), found, True)
            if found:
                found = self.items(arm, range(item + 1, arm.n), found, False)
        return found

    def items(
        self, arm: FlatArm, which: range, places: set[int], begun: bool
    ) -> set[int] | None:
        """Through the items ``which`` of ``arm``, in order; ``begun`` ones may
        have had every iteration they need."""
        found: set[int] | None = places
        for j in which:
            if not found:
                break
            bounds = (0 if begun else arm.los[j], arm.his[j])
            found = iterated(found, bounds, partial(self._once, arm, j))
        return found

    def _once(self, arm: FlatArm, j: int, places: set[int]) -> set[int] | None:
        """One iteration of item ``j``."""
        kind, load = arm.kinds[j], arm.payloads[j]
        if kind in TERMINAL_OPS:
            out = (
                self._literal(load, places)
                if kind in (OP_LIT, OP_LIT1)
                else self._class(load, places)
            )
            return None if any(at > self.end for at in out) else out
        return self._each(load, places) if isinstance(load, FlatClone) else None

    def _literal(self, load: str, places: set[int]) -> set[int]:
        """Past ``load``."""
        return {at + len(load) for at in places if self.text.startswith(load, at)}

    def _class(self, load: tuple[frozenset[str], bool], places: set[int]) -> set[int]:
        """Past one character of a class."""
        chars, negated = load
        return {at + 1 for at in places if (self.text[at] in chars) != negated}

    def _each[Carry](
        self, clone: FlatClone[Carry], places: set[int]
    ) -> set[int] | None:
        """Through ``clone`` from each of ``places``."""
        out: set[int] = set()
        for at in places:
            key = (id(clone), at)
            if key not in self.found:
                self.found[key] = None
                self.found[key] = self._through(clone, at)
            found = self.found[key]
            if found is None:
                return None
            out |= found
        return out

    def _through[Carry](self, clone: FlatClone[Carry], at: int) -> set[int] | None:
        """Through every arm ``clone`` has, whichever it would select."""
        if clone.struct_arm is not None or self.depth == REACH_DEPTH:
            return None
        self.depth += 1
        empty = clone.mode == BUILD_DISPATCH and clone.default is not None
        out = {at} if empty else set()
        landings = landing_targets(clone)
        ways = [self._each(one, {at}) for one in landings]
        if not landings:
            ways = [
                self.items(arm, range(arm.n), {at}, False) for arm in clone_arms(clone)
            ]
        self.depth -= 1
        for found in ways:
            if found is None:
                return None
            out |= found
        return out
