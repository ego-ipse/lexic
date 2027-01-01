"""Attempt-seam leaves — the admission test, the kernel scratch, the stack copy.

Shed from :mod:`lexic.parsing.pda.runtime.kernel.kernel` for the reason every leaf in
this package is shed: these take only plain values and frame lists, never the
``PdaKernel`` cursor, so ``runtime`` imports them and not the reverse. The
attempt/probe DRIVERS stay methods — their group writes the cursor's own state
(the ``PdaKernel._island`` precedent).
"""

from __future__ import annotations

from typing import Any, NamedTuple

from lexic.exceptions import EngineInvariantError
from lexic.ir import IrLeaf, IrSelf
from lexic.parsing.earley.kernel.loop.kernel import Delegate
from lexic.parsing.pda.compiler.program.flatten import FlatArm, FlatClone
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_FOLD,
)
from lexic.parsing.pda.runtime.build import (
    Frame,
    InternMemo,
)

__all__ = [
    "NESTING_DEPTH",
    "NO_ROUTE",
    "RunScope",
    "Audit",
    "Boundary",
    "Choice",
    "Floor",
    "RouteLane",
    "Side",
    "Witness",
    "control_signature",
    "count_key",
    "KernelCaches",
    "admits",
    "composes",
    "forks_deep",
    "frames_copy",
    "admitted",
    "sole_admitted",
]

NO_ROUTE = -1
"""No route is waiting here. A plain int rather than ``None`` so a routed
consumer's read stays one comparison against the dense route ids."""

type Floor = tuple[
    int,
    int,
    list[Any],
    list[Any],
    Frame | None,
    tuple[
        FlatClone,
        list[Any],
        int,
        tuple[int, list[Any]] | None,
        list[tuple[int, list[Any]]] | None,
    ]
    | None,
]
"""One attempt sub-run a boundary side was forked inside, as the side settles it.

``(depth, start, holder, live, loop, entry)``: the depth of the sub-run's root
frame; where it began; the side's list its root reports into; the live list's
prefix those values follow; and its caller — ``loop``, the side's frame whose
attempted iteration it is, or ``entry``, the attempt clone, the side's list
the winner splices into, the entry's index and — for an entry the attempt is
AUDITING — the winner's ``(end, values)`` and the rivals found so far. Exactly
one caller is set. The live drive keeps the same record for a sub-run it
suspended (:class:`~...core.errors.Suspended`)."""

type Audit = tuple[
    int, Any, int, int, tuple[int, list[Any]], list[tuple[int, list[Any]]] | None
]
"""One audit run in flight, as a fork inside it needs it: ``(depth, clone,
entry, pos, won, rivals)`` — the depth its sub-run roots at, the attempt clone,
the entry it runs, the attempt position, the winner's ``(end, values)`` and
the rivals found before this entry."""

type Side = tuple[
    list[Any],
    int,
    "RouteLane | None",
    list[Any],
    list[Floor],
    list[int],
    list[Frame],
    tuple[int, int] | tuple[()],
]
"""One resumable boundary side: its forked stack, its position, its route lane,
its root output, the attempt sub-runs it is still inside, its ledger — where
each frame the fork copied completed, by depth — and the copies themselves,
which keep where their items end; and the fork's own step when it is no loop
boundary's (the top frame's item it stands in, and where that ends; empty at a
loop boundary).

A UNIFORM shape. The lane slot is ``None`` for every program without route
continuations rather than the tuple changing arity by product, so the
boundary-decision path stays one shape and one call signature whatever is
being parsed. The root output is held apart from the stack because a side that
completes has emptied it."""


type Control = tuple[int, int, tuple[tuple[int, int, int, int, int], ...]]
"""A control state (:func:`control_signature`): the position, how many frames
stand, and each frame's arm, item, iteration count, clone and span start."""

type Boundary = tuple[int, int, tuple[tuple[int, int, int, int, int], ...], int]
"""A boundary a reading came to: its control state, and its number of ways."""


def admits(char: str, chars: Any, negated: Any) -> bool:
    """Whether an attempt entry's FIRST pre-filter admits the lookahead.

    ``chars is None`` is the nullable default entry — always admitted.
    """
    if chars is None:
        return True
    return (char != "" and char not in chars) if negated else char in chars


def admitted(entry: tuple[Any, ...], text: str, pos: int, char: str) -> bool:
    """Whether an attempt ``entry`` admits ``text`` at ``pos``, ``char`` there:
    its lead characters, its arm's literal prefix, and its window.

    The one statement of the test: :func:`sole_admitted` and the attempt's
    two entry loops read it in place, being the hottest sites that ask it."""
    chars, negated, prefix, window, _sub = entry
    if chars is not None and (
        (char == "" or char in chars) if negated else (char not in chars)
    ):
        return False
    if prefix is not None and prefix.match(text, pos) is None:
        return False
    return window is None or window.match(text, pos) is not None


def sole_admitted(entries: tuple[Any, ...], text: str, pos: int) -> Any:
    """The single admitted entry's clone, or ``None`` when several admit.

    Admission is the first-char pre-filter AND the leading-prefix pattern
    (one C-level match per candidate) AND the arm's FIRST_k window — most
    overlapping-FIRST decisions collapse to a single survivor at their
    discriminator, and a sole survivor has no fork to audit and no rollback
    to arm: the runtime enters it as an ordinary clone (frame push) instead
    of a sub-run.
    """
    char = text[pos : pos + 1]
    sole = None
    for chars, negated, prefix, window, sub in entries:
        # `admitted` read in place — this scan is the densest call site in the
        # engine (1.72 per character of vyx corpus), and the test is a set
        # membership either way.
        if chars is not None and (
            (char == "" or char in chars) if negated else (char not in chars)
        ):
            continue
        if prefix is not None and prefix.match(text, pos) is None:
            continue
        if window is not None and window.match(text, pos) is None:
            continue
        if sole is not None:
            return None
        sole = sub
    return sole


def composes(follow: Any, text: str, end: int) -> bool:
    """Whether an arm ending at ``end`` can be extended in ANY context.

    The rule's soft FOLLOW over-approximates what may come next, so a next
    character outside it proves this reading dead wherever the rule is used.
    End of input composes: nothing follows, and a rule that may end the parse
    carries the sentinel rather than a character.
    """
    return end >= len(text) or follow.has(text[end : end + 1])


class Choice(NamedTuple):
    """One boundary a witness came to, and the way it took.

    :ivar key: The boundary: its control state and its number of ways.
    :ivar way: The way taken, in the decider's order.
    :ivar depth: The least depth from which every frame on the stack ends where
        the choice does; ``-1`` where the choice proves nothing.
    :ivar under: The item of the frame before :attr:`depth` that pushed the
        rest; ``-1`` where the choice was made in that frame itself.
    """

    key: Boundary
    way: int
    depth: int
    under: int


class Witness:
    """One way of a boundary being driven to the end of the text, the most
    taken at every boundary it comes to (:mod:`~...verdicts.witness.witness`).

    :ivar forced: The ways its first choices take instead.
    :ivar audits: How many audit runs were in flight when it began.
    :ivar audited: Whether it made a choice inside a later one.
    :ivar choices: The choices it made, in order.
    :ivar forks: How often it chose to go on from a fork of the stack, where a
        choice stands in a frame the boundary did not; ``-1`` if it may not.
    """

    __slots__ = ("audited", "audits", "choices", "forced", "forks")

    audited: bool
    audits: int
    choices: list[Choice]
    forced: list[int]
    forks: int

    def __init__(self, forced: list[int], audits: int, forks: int = 0) -> None:
        """A drive that has come to no boundary yet."""
        self.forced = forced
        self.audited = False
        self.audits = audits
        self.choices = []
        self.forks = forks

    def unbroken(self) -> bool:
        """Whether each choice so far proves something: what comes after one
        that does not is handed on by no one."""
        return all(choice.depth >= 0 for choice in self.choices)

    def choose(self, key: Boundary, depth: int, under: int) -> int:
        """The way taken at the boundary ``key``: the forced one, else the last.

        A forced one was taken back from the last, of which one reading died.
        Another may live, by a choice made inside it at this same boundary or
        by an end no boundary asked about: none of them proves anything.
        """
        at = len(self.choices)
        way = self.forced[at] if at < len(self.forced) else key[-1] - 1
        if way != key[-1] - 1:
            self.missed(key[1], key[0])
            self.choices = [
                one._replace(depth=-1) if one.key[:-1] == key[:-1] else one
                for one in self.choices
            ]
            depth = -1
        self.choices.append(Choice(key, way, depth, under))
        return way

    def missed(self, depth: int, pos: int) -> None:
        """The sub-run rooted at ``depth`` since ``pos`` failed: the choices
        made inside it are no part of what the drive goes on as."""
        self.choices = [
            choice._replace(depth=-1)
            if choice.key[0] >= pos and choice.key[1] > depth
            else choice
            for choice in self.choices
        ]

    def taken_back(self) -> list[int]:
        """The ways to force next, the drive having died: its last choice that
        has an earlier way takes that, the ones after it are open again. Empty
        when none has."""
        ways = [choice.way for choice in self.choices]
        while ways and not ways[-1]:
            ways.pop()
        return [*ways[:-1], ways[-1] - 1] if ways else []


class Ahead:
    """What one run's live sets have found out ahead of its live drive.

    :ivar answers: The answers a decided live set left for the boundaries the
        live drive meets next, last first, each with the boundary it answers
        (:func:`~...verdicts.readings.planned`).
    :ivar failed: How much text stood before the early witnesses that were none.
    """

    __slots__ = ("answers", "failed")

    answers: list[tuple[Boundary, int]]
    failed: int

    def __init__(self) -> None:
        """Nothing found out yet."""
        self.answers = []
        self.failed = 0

    def answered[Carry](self, stack: list[Frame[Carry]], pos: int, ways: int) -> int:
        """The way a decided set already chose at this boundary, or ``-1``.

        The next planned answer is the one for the boundary the live drive
        meets next; a boundary that is not it drops the plan.
        """
        answers = self.answers
        if not answers:
            return -1
        planned, kept = answers.pop()
        if planned == (*control_signature(stack, pos), ways):
            return kept
        answers.clear()
        return -1

    def affords(self, most: int) -> bool:
        """Whether one more early witness may fail, ``most`` characters being
        what all of them may have had before them."""
        return self.failed < most


class RunScope:
    """Where one kernel's run stands in its parse — whether its text and root
    are the document's — and what its live sets already know.

    :ivar delegate: Whether the run is a delegate's sub-run inside a parse,
        whose root may end anywhere in the island's window.
    :ivar cut: Whether the run reads a truncated text, whose end is not the
        document's.
    :ivar ahead: What its live sets found out ahead (:class:`Ahead`).
    :ivar nested: How many attempt sub-runs stand on the Python stack.
    :ivar bound: How many may before one drives the rest by settling them
        (``Attempting._attempt_run``) — the parse's in-place depth, set by
        the kernel.
    :ivar catching: Which drive a sub-run settling the suspended ones stands
        in — one past the probing level it drives at, ``0`` for none: once
        one does, every sub-run past it in the same drive suspends. A side's
        drive is a level of its own, and a context that puts state back
        clears it.
    :ivar witness: The drive that takes the most at every boundary, while one
        runs (:class:`Witness`).
    """

    __slots__ = (
        "ahead",
        "bound",
        "catching",
        "cut",
        "delegate",
        "nested",
        "witness",
    )

    ahead: Ahead
    bound: int
    catching: int
    cut: bool
    delegate: bool
    nested: int
    witness: Witness | None

    def __init__(self, delegate: bool = False) -> None:
        """A run over the whole text, its sets knowing nothing yet."""
        self.ahead = Ahead()
        self.bound = 0
        self.catching = 0
        self.cut = False
        self.delegate = delegate
        self.nested = 0
        self.witness = None

    def whole(self) -> bool:
        """Whether the text is the whole document and the stack's root its
        root: not a delegate's run, whose root may end anywhere in a window,
        nor a run over a truncated text. Only then may a stop side be refuted
        against the text (:func:`~...matchers.stop_side_dead`)."""
        return not (self.delegate or self.cut)

    def asks(self) -> bool:
        """Whether a set may ask for a witness here: over the whole document,
        and not inside another one's drive."""
        return self.witness is None and self.whole()


class KernelCaches[Carry](IrLeaf[IrSelf, IrSelf]):
    """One kernel run's scratch — the memos and the stop-probe depth.

    :ivar deleg: Island name → its wrapped interior delegate table.
    :ivar intern: The sub-model intern memo (repeated identical sub-models
        built once and shared within one run).
    :ivar probing: How many side drives are live. Non-zero means a
        both-viable boundary splits the reading being driven rather than
        deciding (:class:`~...verdicts.readings.Split`). A counter rather than
        a flag because each :meth:`_advance` counts its own drive.
    :ivar audits: The audit runs in flight, innermost last — one record per
        audited entry run, pushed around it, read only by a fork inside one.
    :ivar side: The side being driven, or ``None`` outside a side's drive —
        what a fork inside it copies its unsettled sub-runs and root from.
    :ivar scope: Where this kernel's run stands in its parse (:class:`RunScope`).
    """

    __slots__ = (
        "audits",
        "deleg",
        "intern",
        "probing",
        "scope",
        "side",
    )

    audits: list[Audit]
    deleg: dict[str, dict[int, Delegate]]
    intern: InternMemo[Carry]
    probing: int
    scope: RunScope
    side: Side | None

    def __init__(self, delegate: bool = False) -> None:
        """Seed the memos empty, the probe depth zero, and the run's scope —
        a delegate's sub-run when a parse runs this kernel inside it."""
        self.audits = []
        self.deleg = {}
        self.intern = {}
        self.probing = 0
        self.scope = RunScope(delegate)
        self.side = None


NESTING_DEPTH = 16
"""How many forks deep a stack copy may already be — how many splits a live
set's reading may come through (:class:`~...verdicts.readings.Split`).

A STACK bound, not a cost one: the set's own bounds bound the cost, while a
copy's build reads its prefix back through every level, so sixteen stay far
inside the recursion limit. A split past it is a bound the set names."""


def forks_deep(stack: list[Frame[Any]]) -> int:
    """How many forks deep ``stack``'s copies already are, read off its ROOT
    frame: never popped before the drive reaches end of input, where the top
    frame is fresh and would prove nothing."""
    depth, origin = 0, stack[0].inherited if stack else None
    while origin is not None:
        depth += 1
        origin = origin.inherited
    return depth


def frames_copy[Carry](
    stack: list[Frame[Carry]],
    every_end: bool = False,
    remap: dict[int, list[Any]] | None = None,
) -> list[Frame[Carry]]:
    """A structural copy of the frame stack, aliasing topology preserved.

    Frames alias each other: a frame's ``out`` IS the run holder, a parent's
    per-item sink list, or (through a transparent frame) an ancestor's — so a
    plain per-frame copy would break the funnels. Every container is mapped
    once via an identity map and every reference re-resolved through it, so a
    list two frames share is one list on the far side too.

    **The containers fork EMPTY.** A fork needs the values it BUILDS; the
    prefix it inherited is common to every side by construction, which is the
    same fact the live set's meetings rely on to compare what each reading
    built rather than whole states. Copying that prefix made a linear number of
    forks each copy a linearly-growing sink — and it is a prefix almost nothing
    goes on to read, so the work was quadratic in the fork count and wasted
    besides. On a 256 KB gbnf-meta document the copies moved 407 M list
    elements, of which the builds read 14,632 back. That is what the eighth
    :class:`~lexic.parsing.pda.runtime.build.Frame` slot buys: ``inherited``
    costs one pointer per frame and removes the copy entirely.

    Each copy keeps a reference to the frame it came from
    (:attr:`~lexic.parsing.pda.runtime.build.Frame.inherited`) and takes the
    prefix back — by copying it in front of its own values, never by writing
    through the original — at the one moment it is read, which is its build.
    Two live universes therefore still append only to their own lists.

    :param stack: The stack to copy.
    :param every_end: Give every copy an ``ends`` of its own, kept or not —
        what a side the rank reads needs.
    :param remap: Filled with each original container's copy, by ``id``, for
        a caller that must find the copies of lists it holds off the stack.
    """
    # Raised rather than asserted because `-O` strips asserts and a nested fork builds a
    # SHORT model silently; the class says why it is outside the LexicError
    # family. See `invariants.md`.
    depth = forks_deep(stack)
    if depth > NESTING_DEPTH:
        raise EngineInvariantError(
            f"frames_copy: a fork {depth + 1} deep — forks nest "
            f"{NESTING_DEPTH} levels at most"
        )
    if remap is None:
        remap = {}
    copies: list[Frame[Carry]] = []
    for frame in stack:
        new = Frame(frame.arm, _fork(frame.out, remap), frame.clone, 0)
        new.i = frame.i
        new.count = frame.count
        new.inherited = frame
        # `ends` is written by INDEX (``ends[i + 1] = pos``) and is fixed at
        # ``arm.n + 1``, so it neither grows with the document nor survives
        # being started empty. Copied whole, for a constant. With `every_end`
        # a copy of a frame that keeps none gets its own, so a side records
        # where its items end for the verdict's rank, starting at ``-1`` where
        # the span start stood.
        ends = frame.ends
        if ends is not None:
            new.ends = _dup(ends, remap)
        elif every_end:
            new.ends = [-1] * (frame.arm.n + 1)
        sinks = frame.sinks
        if sinks is not None:
            new.sinks = [slot if slot is None else _fork(slot, remap) for slot in sinks]
        copies.append(new)
    return copies


class _Published(NamedTuple):
    """One route waiting in a parent frame for the child that reads it.

    :ivar frame: The publishing frame ITSELF, not its depth. Depth alone
        aliases: a later frame arriving at the same depth would inherit a
        route published for the one before it.
    :ivar path: The descendant slot chain from this frame to the consumer.
        A one-element path is the sibling case; a longer one is why routing
        does not depend on the producer and consumer being adjacent.
    :ivar route: The dense route id the consumer enters on.
    """

    frame: Frame
    path: tuple[int, ...]
    route: int


class RouteLane:
    """Where a producer's route waits between publication and consumption.

    Cursor-side rather than a frame slot: a frame is one program-independent
    flat list, so widening it would tax every product's every frame push —
    including the generated-model product, which routes nothing, ever. This
    lives on the kernel instead and is ``None`` there for any program without
    route continuations, so the unrouted path pays one attribute and one test
    at a fork.

    Two independent guards keep a route from reaching the wrong occurrence,
    because they catch different mistakes:

    - **The frame identity** stops a LATER frame at the same depth reading a
      route published by one that has since popped.
    - **Clearing on advance** stops a later SIBLING under the same live parent
      reading a route the first routed child already consumed.

    Neither subsumes the other: the first leaves the parent alive, the second
    replaces it.
    """

    __slots__ = ("_table",)

    def __init__(self, table: dict[int, _Published] | None = None) -> None:
        """Open an empty lane, or adopt an already-remapped table."""
        self._table: dict[int, _Published] = {} if table is None else table

    def publish(
        self, depth: int, frame: Frame, path: tuple[int, ...], route: int
    ) -> None:
        """Record the route ``frame`` just classified, for its descendant."""
        self._table[depth] = _Published(frame, path, route)

    def route_at(self, depth: int, frame: Frame) -> int:
        """The route waiting in ``frame``, or :data:`NO_ROUTE`.

        :param depth: Where the publishing frame sits.
        :param frame: The frame the caller believes published it — checked by
            identity, so a recycled depth cannot serve a stale route.
        :returns: The dense route id, or :data:`NO_ROUTE`.
        """
        found = self._table.get(depth)
        if found is None or found.frame is not frame:
            return NO_ROUTE
        return found.route

    def path_at(self, depth: int, frame: Frame) -> tuple[int, ...]:
        """The consumer path waiting in ``frame``, empty when none is."""
        found = self._table.get(depth)
        if found is None or found.frame is not frame:
            return ()
        return found.path

    def clear(self, depth: int) -> None:
        """Drop the route at ``depth`` — its routed occurrence has advanced."""
        self._table.pop(depth, None)

    def discard_above(self, depth: int) -> None:
        """Drop everything published deeper than ``depth``.

        An abandoned attempt runs ON the live stack under a depth watermark
        rather than on a discarded copy, so unwinding the stack is not enough:
        whatever the attempt published below the watermark has to go with it.
        """
        for at in [key for key in self._table if key > depth]:
            del self._table[at]

    def forked(self, copies: list[Frame]) -> RouteLane:
        """This lane rebound to a forked stack's frames.

        :param copies: The forked stack, positionally matching the original —
            which is what :func:`frames_copy` guarantees, and why a
            depth-indexed lane needs no identity map of its own.
        :returns: A lane whose entries name the copied frames.
        """
        return RouteLane(
            {
                depth: _Published(copies[depth], entry.path, entry.route)
                for depth, entry in self._table.items()
                if depth < len(copies)
            }
        )


def _dup(lst: list[Any], remap: dict[int, list[Any]]) -> list[Any]:
    """``lst``'s one copy — the identity map keeps aliases aliased."""
    got = remap.get(id(lst))
    if got is None:
        got = list(lst)
        remap[id(lst)] = got
    return got


def _fork(lst: list[Any], remap: dict[int, list[Any]]) -> list[Any]:
    """``lst``'s empty fork — one per original, so aliases stay aliased.

    The contents are not copied; see :func:`frames_copy` for why, and
    :meth:`~lexic.parsing.pda.runtime.build.Frame.adopt_inherited` for where
    they come back.
    """
    got = remap.get(id(lst))
    if got is None:
        got = []
        remap[id(lst)] = got
    return got


def control_signature(stack: list[Frame], pos: int) -> Control:
    """What a probe side must SHARE with the other to have a common future.

    The stack IS the continuation, so two sides at the same position with the
    same control state consume the same remaining text and build the same
    additional values — which is what lets a boundary be settled without
    running either side to end-of-input.

    Deliberately excludes every value container (``out`` / ``sinks``): the
    two sides differing THERE is the fact being measured, and folding it into
    the signature would mean the sides never converge. Arm and clone enter by
    identity — the flat program is immutable and shared across every parse, so
    ``id`` is a stable key here rather than an accident of allocation.

    The iteration count is normalised by :func:`count_key`, and that is what
    makes convergence possible at all: the take side has taken one iteration
    the stop side has not, so their raw counts differ FOREVER and no two states
    would ever match.
    """
    return (
        pos,
        len(stack),
        tuple(
            (
                id(frame.arm),
                frame.i,
                count_key(frame.arm, frame.i, frame.count, frame.clone),
                id(frame.clone),
                frame.span_start(),
            )
            for frame in stack
        ),
    )


_COUNT_FREE = -1
"""The count key of a loop whose exact iteration count can no longer constrain
anything — past its mandatory floor with no ceiling to hit."""


def count_key(arm: FlatArm, i: int, count: int, clone: FlatClone) -> int:
    """A frame's iteration count — at item ``i`` of ``arm``, ``count`` done,
    building ``clone`` — or :data:`_COUNT_FREE` when it cannot matter. Over
    the scalars rather than the frame, so a saved state is keyed as a live one.

    A count constrains the future only while it can still decide something: it
    is below the item's mandatory ``lo``, or the item has a ``hi`` to run into.
    Past ``lo`` on an unbounded item every further iteration is permitted, so
    the exact number is not part of the state — and collapsing it is what lets
    a side that took one more iteration converge with one that did not.

    Except where the count IS a value: a capture-free fold (one synthetic slot,
    no per-iteration values in any sink) keeps its depth in the count through
    its last loop and past it, so two sides differing there built different
    models and must not merge as one state.
    """
    if i + 1 >= arm.n and clone.mode == BUILD_FOLD and clone.n_items == 1:
        return count
    if i >= arm.n:
        return _COUNT_FREE
    if arm.his[i] >= 0 or count < arm.los[i]:
        return count
    return _COUNT_FREE
