"""Island sub-parse + splice — the cold-path Earley escape for a PDA clone.

Shed from :class:`~lexic.parsing.pda.runtime.kernel.kernel.PdaKernel` as free functions,
for the reason every leaf in this package is shed: these take only plain values
and :mod:`earley <lexic.parsing.earley>` types, never the ``PdaKernel`` cursor,
so the module is a leaf — ``runtime`` imports it, not the reverse — and the
contract between the halves is the argument list rather than an implicit
``self`` nothing checks. The thin ``PdaKernel._island`` dispatcher (which owns
the cursor state — product completion, tables, position) calls
:func:`island_parse` here.

**Not for speed.** Neither shape costs anything measurable: CPython's inline
``LOAD_ATTR_METHOD_NO_DICT`` cache makes an extra MRO hop free on a ``__slots__``
class with a stable type version, so a mixin split and a free-function split
measure the same. Where a group *does* reach back for a private method, the
method stays — see ``PdaKernel._island`` and ``Kernel._try_leo``, both kept
because their groups write the cursor's own state.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType
from typing import Any, NamedTuple

from lexic.exceptions import LexicError
from lexic.ir import IrLiteral, IrNoneType, IrRuleRef, IrSeq
from lexic.parsing.earley.kernel.forest.fasttree import (
    FastTree,
    FirstTree,
    first_tree,
    streamed_first,
)
from lexic.parsing.earley.kernel.forest.forest import (
    ParseTree,
)
from lexic.parsing.earley.kernel.forest.support.ambiguity import (
    DEFAULT_CONFIG,
    MeaningBuilder,
    ParseConfig,
    different_meaning,
)
from lexic.parsing.earley.kernel.forest.support.readout import (
    handle_node,
    longest_start_completion,
    start_completion_ends,
    start_completions,
    to_chart,
)
from lexic.parsing.earley.kernel.loop.kernel import Delegate, Kernel
from lexic.parsing.earley.kernel.tables.records import ParserTables
from lexic.parsing.earley.resume import WindowKernel
from lexic.parsing.pda.analysis.gates.windows import Pref
from lexic.parsing.pda.compiler.program.gating import (
    FlatWindow,
    continuation_windows,
    window_admits,
)
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.errors import IslandRefusal, PdaFail, ProbeFork
from lexic.parsing.product import ProductExecutor
from lexic.parsing.product.tree import CompletionResult

__all__ = [
    "ISLAND_WINDOW",
    "island_derivation",
    "island_parse",
    "island_run",
    "island_value",
    "IslandEnds",
    "claim_ends",
]

ISLAND_WINDOW = 256
"""Initial character window for an island Earley sub-parse; doubles on demand
while the chart reaches past the window's stop and input remains."""


def island_value[T](compute: Callable[[], T], name: str, pos: int) -> T:
    """Run an island's completion step, failing SOFT on a library error.

    The last line of defence under the windowed sub-parse: should a window
    ever cut a token and splice a truncated completion (the growth predicate
    reads the chart's own evidence, but the completion is the final
    authority), the completion step is the first thing to notice — an unknown
    symbol, a refused field, a subtree that produces no value at all. Such a
    :class:`~lexic.exceptions.LexicError` reroutes to :class:`PdaFail`, so the
    Earley completion — which parses the WHOLE input and re-runs the same
    product — becomes the authority; a genuine completion error reproduces
    there identically. Non-library exceptions (authored-constructor bugs)
    still surface loudly.

    :param compute: The deferred completion.
    :param name: The island rule name (for the failure message).
    :param pos: The cursor position (for the failure message).
    :returns: The completed sub-value.
    :raises PdaFail: When ``compute`` raises a :class:`LexicError`.
    """
    try:
        return compute()
    except LexicError as exc:
        raise PdaFail(
            f"island {name!r} at {pos}: the product refused the completion", pos
        ) from exc


class IslandPolicy[M](NamedTuple):
    """How an island's interior is run, and what may come out of it.

    ``executor`` is the bound product's completion, and it is here for the
    ambiguity question alone: whether two derivations are a real ambiguity is
    a question about the VALUES they build, and only the product can answer
    it. ``follow`` is what may follow the island AT THIS OCCURRENCE — the
    cross-span composition evidence; ``None`` (a caller without analysis)
    accepts plain longest-match. ``window`` is an EXACT width to parse at,
    settling the island in one sub-parse; ``None`` climbs from
    :data:`ISLAND_WINDOW` by doubling. ``None`` rather than ``0`` because a
    bound of zero is a real answer — a continuation character sitting AT the
    cursor bounds a nullable island to an empty window — and spelling it the
    same as "no bound" sent that island climbing instead. ``config`` is the
    caller's resolver and split decider.
    """

    delegates: dict[int, Delegate] | None = None
    config: ParseConfig = DEFAULT_CONFIG
    executor: ProductExecutor[M] | None = None
    follow: CharSet | None = None
    window: int | None = None
    windows: tuple[Pref, ...] = ()

    def for_island(
        self,
        delegates: dict[int, Delegate] | None,
        follow: CharSet | None,
        window: int | None = None,
        windows: tuple[Pref, ...] = (),
    ) -> IslandPolicy[M]:
        """This policy with the per-reference parts filled in — what one island
        reference hands to its sub-parse. The delegates, the continuation and
        the window belong to the reference; the configuration and the executor
        belong to the whole parse."""
        return IslandPolicy(
            delegates, self.config, self.executor, follow, window, windows
        )


def _admitted(
    ends: Sequence[int],
    text: str,
    pos: int,
    follow: CharSet,
    windows: tuple[FlatWindow, ...],
) -> list[int]:
    """The ``ends`` an island's occurrence at ``pos`` can go on from: its
    continuation ``follow`` admits the next character, and one of its
    ``windows``. Asked only with a continuation, and only of ends short of
    the input's end.

    The climb asks it of the shorter completion ends after every window
    rather than only after the last, which is sound because **completion
    ends only accumulate as the window grows**: a derivation over a prefix
    survives every longer window, so an alternative found at 256 characters is
    an alternative at every width, and the longest end is non-decreasing.
    Asking early can MISS a later-appearing alternative — the next window asks
    again — but it cannot invent one.

    :returns: The admitted ends, in ``ends``' order.
    """
    return [
        alt
        for alt in ends
        if follow.has(text[pos + alt]) and window_admits(text, pos + alt, windows)
    ]


def bounded_window(text: str, pos: int, cont: CharSet) -> int:
    """How far an island can reach when it cannot hold its own continuation.

    The distance from ``pos`` to the first continuation character at or after
    it, or the rest of the input when there is none. One ``str.find`` per
    continuation character, each a C-level scan — the sets that reach here are
    small (a newline, a closing bracket), and a set large enough for this to
    matter is one the caller declined to call bounded.

    **The end-of-input sentinel is skipped, and skipping it is the point.**
    It is spelled ``""``, and ``text.find("", pos)`` is ``pos`` — every string
    contains the empty one at every position — so scanning for it would bound
    every island that may run to the end of the document to a width of zero.
    A continuation of "the end of input" bounds the island at the end of the
    input, which is what falling through to ``len(text)`` gives.

    :param text: The full input.
    :param pos: Where the island opens.
    :param cont: The occurrence continuation, positive and non-empty.
    :returns: The exact window width.
    """
    found = len(text)
    for char in cont.chars:
        if not char:
            continue  # the EOF sentinel — see above
        at = text.find(char, pos)
        if 0 <= at < found:
            found = at
    return found - pos


def island_parse(
    tables: ParserTables,
    text: str,
    pos: int,
    name: str,
    policy: IslandPolicy = IslandPolicy(),
) -> tuple[ParseTree, int, CompletionResult[Any] | None]:
    """Longest completion of island ``name`` over a doubling window from ``pos``.

    Grows the window while the chart reaches past its stop and input remains
    (the ambiguous-longest-match risk), then decodes the winning
    completion to a :class:`~lexic.parsing.earley.kernel.forest.forest.ParseTree`.

    Longest-match is only a DEFINED answer while no shorter completion could
    also compose: with ``policy.follow`` set, a second completion end whose
    next character the continuation accepts is a cross-span arm choice this
    seam cannot settle — it raises :class:`ProbeFork`, undecidable rather than a
    miss, so no enclosing attempt reads it as this island failing; the engine's
    gated completion over the whole input refuses or answers with the full
    picture.

    :param tables: The island rule's :class:`~lexic.parsing.earley.kernel.tables.ParserTables`.
    :param text: The full input.
    :param pos: The cursor position the window opens at.
    :param name: The island rule name (for the failure message).
    :param policy: The interior delegate table, and the caller's resolver, if
        any. An island is the ONE place the model path chooses between
        derivations — everywhere else it is predictive and produces one by
        construction — so it is where the refusal (or the resolver) applies.
        ``policy.window``, when it is not ``None``, is an EXACT width: the
        island cannot derive a character of its own continuation, so no
        completion reaches past the first one — see
        :meth:`~lexic.parsing.pda.compiler.continuation.IslandContinuations.bounds`
        — and one sub-parse at that width settles it. ``None`` climbs from
        :data:`ISLAND_WINDOW` by doubling, growing one chart
        (:class:`~lexic.parsing.earley.resume.WindowKernel`) so each width scans
        only the characters it adds.
    :returns: ``(tree, end, value)`` — the derivation, its consumed length,
        and the completed value when the settle step already built one
        (``None`` when it did not, and the caller completes the tree itself).
    :raises PdaFail: When the island completes over no window, or refuses
        at an end its occurrence cannot go on from (:func:`_goes_on`): no
        parse continues there, so the refusal is a miss.
    :raises ProbeFork: When a shorter completion could compose with the caller.
    :raises IslandRefusal: On an ambiguous island with no resolver.
        The round-trip invariant cannot catch a wrong choice here:
        ``to_text()`` reproduces the input for whichever derivation was taken.
    """
    remaining = len(text) - pos
    exact = policy.window is not None
    window = ISLAND_WINDOW if policy.window is None else policy.window
    kern = island_run(tables, text, pos, min(window, remaining), policy.delegates)
    follow = policy.follow
    alts: list[int] = []
    while True:
        best = longest_start_completion(kern)
        if best is not None and follow is not None:
            ends = start_completion_ends(kern)
            windows = continuation_windows(policy.windows)
            alts = _admitted(
                ends[: bisect_left(ends, best[1])], text, pos, follow, windows
            )
        if exact or window >= remaining or not kern.live:
            break
        window *= 2
        kern.grow(min(window, remaining))
    if best is None:
        raise PdaFail(f"island {name!r}: no match at {pos}", pos)
    if not alts:
        try:
            return _decoded(kern, best, name, policy)
        except IslandRefusal:
            if _goes_on(text, pos, best[1], policy):
                raise
        raise PdaFail(f"island {name!r} at {pos}: refuses where it cannot end", pos)
    return _settled_ends(Climb(kern, best, alts), text, pos, name, policy)


class Climb(NamedTuple):
    """A window climb whose longest completion leaves shorter ends unsettled.

    :ivar kern: The finished kernel.
    :ivar best: The longest completion, ``(item, end)``.
    :ivar alts: The shorter ends its occurrence can go on from, ascending.
    """

    kern: Kernel
    best: tuple[int, int]
    alts: list[int]


def _settled_ends(
    climb: Climb, text: str, pos: int, name: str, policy: IslandPolicy
) -> Extent:
    """The one end of ``climb`` the occurrence can go on from, decoded.

    A longest end the occurrence cannot go on from is dropped where it
    refuses: it is in no parse. Any other end that refuses stays an end, its
    refusal the verdict's to raise if it keeps that end.

    :raises IslandEnds: Where more than one end is left.
    :raises ProbeFork: Where the one end left refuses: a parse past it may
        keep it or die, which only the gated engine can tell here — or where an
        end builds nothing.
    """
    kern, best, alts = climb
    items = start_completions(kern)
    ends: list[Extent] = []
    refused: dict[int, IslandRefusal] = {}
    for one in [*((items[alt], alt) for alt in alts), best]:
        try:
            ends.append(_decoded(kern, one, name, policy))
        except IslandRefusal as refusal:
            if one is best and not _goes_on(text, pos, best[1], policy):
                continue  # the longest end is in no parse: its refusal decides nothing
            refused[one[1]] = refusal.with_traceback(None)
        except LexicError, PdaFail:  # a completion that builds nothing is no answer
            raise _two_ends(name, pos, alts[0], best[1]) from None
    if len(ends) + len(refused) > 1:
        raise IslandEnds(name, pos, tuple(ends), refused)
    if refused:  # only the parse past the island can tell whether that end is kept
        ((end, refusal),) = refused.items()
        raise ProbeFork(
            f"island {name!r} at {pos}: its one followable end {end} refuses", pos
        ) from refusal
    return ends[0]


def _goes_on(text: str, pos: int, end: int, policy: IslandPolicy) -> bool:
    """Whether the occurrence of an island opened at ``pos`` may go on from
    its end ``end``: by the test a shorter end passes (:func:`_admitted`) — at
    the end of the input, where the continuation holds the EOF sentinel;
    always, with no continuation evidence. A completion it cannot go on from
    is in no parse, so a refusal there decides nothing."""
    follow = policy.follow
    if follow is None:
        return True
    if pos + end >= len(text):
        return follow.has("")
    windows = continuation_windows(policy.windows)
    return bool(_admitted((end,), text, pos, follow, windows))


type Extent = tuple[ParseTree, int, CompletionResult[Any] | None]
"""One completion of an island: its derivation, its length, and the value the
settle step built (``None`` where it built none)."""


class IslandEnds(ProbeFork):
    """An island whose occurrence may follow more than one of its completions.

    Which one the parse keeps is the split decider's question, asked of the
    whole parse rather than of the island: the shorter end may be what an
    enclosing frame needs to end later. A kernel site that can fork the live
    parse at the reference answers it with the boundary verdict, from
    :attr:`ends`; anywhere else it is the :class:`ProbeFork` it subclasses —
    undecidable here, so the gated engine answers.

    :ivar name: The island rule.
    :ivar ends: The completions, each an :data:`Extent`, shortest first.
    :ivar refused: The ends whose completion refuses, each with its refusal:
        a reading with no value of its own, which refuses only where the
        verdict keeps it.
    :ivar sink: The list the island was asked to report into, where no item of
        a frame owns it — set by the site that could not place it.
    :ivar root: The clone of the attempt sub-run the island is the whole
        outcome of — its sink was that sub-run's holder — or ``None``.
    """

    __slots__ = ("name", "ends", "refused", "sink", "root")

    def __init__(
        self,
        name: str,
        pos: int,
        ends: tuple[Extent, ...],
        refused: Mapping[int, IslandRefusal] = MappingProxyType({}),
    ) -> None:
        """Bind the island, its completions and its refusing ends at ``pos``."""
        spans = sorted([*(extent[1] for extent in ends), *refused])
        super().__init__(_two_ends(name, pos, spans[0], spans[-1]).args[0], pos)
        self.name = name
        self.ends = ends
        self.refused = refused
        self.sink: list[Any] | None = None
        self.root: Any = None


def claim_ends(fork: ProbeFork, holder: list[Any] | None, sub: Any) -> None:
    """Mark ``fork``, when it is an island's ends, the whole outcome of the
    attempt sub-run of ``sub`` if it was asked straight into that run's
    ``holder`` (``None``: asked for the run itself); any other refusal is no
    sub-run's outcome."""
    if isinstance(fork, IslandEnds) and (holder is None or fork.sink is holder):
        fork.root = sub


def _two_ends(name: str, pos: int, shorter: int, longer: int) -> ProbeFork:
    """The refusal of two followable ends, in words."""
    return ProbeFork(
        f"island {name!r} at {pos}: arm choice spans two ends "
        f"({shorter}, {longer}) and the shorter could compose",
        pos,
    )


def _decoded(
    kern: Kernel, best: tuple[int, int], name: str, policy: IslandPolicy
) -> tuple[ParseTree, int, CompletionResult[Any] | None]:
    """The winning completion as a derivation, its length and its value.

    Split from the window loop because the two answer different questions: the
    loop decides HOW MUCH text the island covers, and this decides what that
    span MEANS. Only the second one builds anything.

    :param kern: The finished kernel whose chart holds the completion.
    :param best: The accepting ``(item, end)``.
    :param name: The island rule name (for the failure message).
    :param policy: The resolver and the product completion.
    :returns: ``(tree, end, value)``; the value is ``None`` where none was
        built, which is the executor-less path.
    """
    item, end = best
    if policy.executor is not None:
        text = kern.text[:end]
        own = policy.executor.matched_value(name, text)
        if own is not None:  # the value is the text: no derivation says more
            return ParseTree(IrRuleRef(name), IrSeq(IrLiteral(text))), end, own
    handle = (item << kern.tables.packing.bits) | end
    build = FastTree(kern, None, policy.config.decide)
    tree = build.build(handle)
    if not isinstance(tree, ParseTree):
        # The fast path declining is NOT ambiguity — it also declines when a key
        # packs more than one family or the root has many productions.
        slow, value = island_derivation(kern, item, end, name, policy=policy)
        return slow, end, value
    # The fast path SUCCEEDING is not proof of unambiguity: `FastTree` builds
    # a tree for a completion whose arms mean different things. It is not an
    # oracle — `different_meaning` asks that question separately, and the
    # model path asks it too.
    first = FirstTree(handle, tree, build.memo)
    settled, value = _settle_two_meanings(kern, first, name, policy)
    return settled, end, value


def _settle_two_meanings(
    kern: Kernel, first: FirstTree, name: str, policy: IslandPolicy
) -> tuple[ParseTree, CompletionResult[Any] | None]:
    """The derivation to keep when this completion may mean a second thing.

    :param kern: The island's Earley kernel.
    :param first: The derivation already in hand, its handle and its build's
        memo.
    :param name: The island rule name (for the failure message).
    :param policy: Carries the product completion that answers the question,
        and the caller's resolver.
    :returns: ``(derivation, its completed value)`` — the value ``None`` only
        where none was built, which is the executor-less path. Everywhere else
        the answer came FROM a built value, and :func:`different_meaning`
        retains it so the seam can splice that rather than build it again.
    :raises IslandRefusal: When the span means two things and no
        resolver was supplied.
    """
    executor = policy.executor
    tree = first.tree
    if executor is None:
        return tree, None
    # The value-once route, and the OCCURRENCE completion within it. Value-once
    # because the baseline is built once and an alternate replays only what it
    # changed, where the tree-consumer view rebuilt the whole span per
    # alternative. Occurrence because an island rule may honestly produce no
    # value, so the compared meaning is the presence-carrying result — which
    # also keeps "produced nothing" distinct from "produced None", a difference
    # the fold could not express and a resolver should not be asked to guess.
    pair = different_meaning(
        kern,
        first,
        MeaningBuilder(executor.splice, executor.splice_replay),
        policy.config.decide,
    )
    if pair.witness is None:
        return tree, pair.first.value
    resolve = policy.config.resolve
    if isinstance(resolve, IrNoneType):
        raise IslandRefusal(
            f"parsing: island {name!r} derives the same text two ways that mean "
            "different things — supply a resolver to choose between them"
        )
    chosen = resolve(tree, pair.witness.tree)
    # Both candidates arrive built, so a resolver that returns one of them
    # returns a value too. One that returns some third tree is answering a
    # question this seam did not ask, and is completed the ordinary way.
    if chosen is tree:
        return chosen, pair.first.value
    if chosen is pair.witness.tree:
        return chosen, pair.witness.value
    return chosen, None


def island_run(
    tables: ParserTables,
    text: str,
    pos: int,
    width: int,
    delegates: dict[int, Delegate] | None = None,
) -> WindowKernel:
    """Run the island start rule over a window of ``width`` characters at
    ``pos`` — the chart a wider window grows (:meth:`WindowKernel.grow`).

    :param tables: The island rule's compiled tables.
    :param text: The full input.
    :param pos: Where the window opens.
    :param width: The window's width.
    :param delegates: The island-interior delegate table, or ``None``.
    :returns: The windowed kernel; its chart is the growth evidence even on a
        miss, and :func:`longest_start_completion` reads its longest origin-0
        completion.
    """
    return WindowKernel(tables, text, pos, width, delegates).run()


def island_derivation(
    kern: Kernel,
    item: int,
    end: int,
    name: str,
    *,
    policy: IslandPolicy = IslandPolicy(),
) -> tuple[ParseTree, CompletionResult[Any] | None]:
    """First derivation of an island completion the fast path did not build.

    Under the default setting a SECOND derivation is refused — but only when it
    builds a DIFFERENT value. A grammar routinely derives one text several ways
    without meaning anything by it: an inline group like
    ``([0-9] | [1-9] [0-9]*)`` carves a single digit two ways and folds to the
    same model both times, because the arms never materialise a class. Refusing
    that refuses ``{"a":1}`` for a difference no consumer can observe. What is
    worth refusing is a second derivation that means something ELSE, which is a
    question about values, not about trees.

    The stream is lazy, so this costs one extra derivation and one fold, and
    only where the fast path already declined.

    :param kern: The island's Earley kernel.
    :param item: The accepting item.
    :param end: The completion's consumed length.
    :param name: The island rule name (for the failure message).
    :param policy: Carries the product completion that answers the question,
        and the caller's resolver.
    :returns: ``(derivation, its completed value)`` — the value ``None`` on
        the executor-less path, where none is built. The settle step builds it
        to answer the ambiguity question and it is handed on rather than
        rebuilt, exactly as on the fast path.
    :raises PdaFail: When the completion decodes to no derivation.
    :raises IslandRefusal: When a second derivation builds a
        different value and no resolver was supplied.
    """
    handle = (item << kern.tables.packing.bits) | end
    decide = policy.config.decide
    if policy.executor is None:
        bail = FastTree(kern, None, decide).build(handle)
        if isinstance(bail, ParseTree):
            return bail, None
        return _streamed(kern, handle, name).tree, None
    first = first_tree(kern, (handle,), decide) or _streamed(kern, handle, name)
    return _settle_two_meanings(kern, first, name, policy)


def _streamed(kern: Kernel, handle: int, name: str) -> FirstTree:
    """The decoded island chart's first derivation of ``handle``.

    :raises PdaFail: When the chart derives none.
    """
    first = streamed_first(handle_node(kern, handle), to_chart(kern), handle)
    if first is None:
        raise PdaFail(f"island {name!r}: no derivation")
    return first
