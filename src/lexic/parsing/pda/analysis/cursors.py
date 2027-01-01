"""Analysis context cursors — the small data records that ride the ``nc`` channel.

Split out of :mod:`lexic.parsing.pda.analysis.analysis` by pure motion (the
noise/structured/taxonomy/kwindow precedent, for C0302 headroom). These are
inert :class:`~lexic.ir.base.IrLeaf` records — a FOLLOW pass constant, the
FOLLOW-feed / conflict-walk contexts, and the note accumulators — carrying no
behaviour and no dependency on :mod:`analysis`, so they move cleanly and the
analysis (and its dispatch bodies) import them back.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from lexic.ir import IrAtom, IrItem, IrLeaf, IrSelf
from lexic.parsing.earley.kernel.tables.decider import LEFTMOST_LONGEST
from lexic.parsing.pda.analysis.gates.greedy import GateGrammar
from lexic.parsing.pda.analysis.gates.windows import FollowWindows
from lexic.parsing.pda.analysis.taxonomy import Taxonomy
from lexic.parsing.pda.core.charsets import CharSet


class FollowPass(IrLeaf[IrSelf, IrSelf]):
    """The fixpoint constants of one FOLLOW pass.

    :ivar tgt: The FOLLOW table being grown.
    :ivar hard: ``True`` for a *hard* FOLLOW pass (nullable followers skipped).
    :ivar loopback: Whether a repeated item's own FIRST is a contribution. It
        is present in classical soft FOLLOW, absent from hard and structural
        FOLLOW because another optional occurrence is a split, not an authored
        continuation.
    :ivar nullable_first: Whether nullable-follower FIRST may contribute. The
        structural pass admits it only for once-only optional followers; repeat
        followers are generated split edges.
    :ivar units: The unit-run rules whose repeated reference's loopback this
        pass leaves out (:func:`~.predicates.unit_runs`): the audit pass's.
    """

    __slots__ = ("tgt", "hard", "loopback", "nullable_first", "units")

    tgt: dict[str, CharSet]
    hard: bool
    loopback: bool
    nullable_first: bool
    units: frozenset[str]

    def __init__(
        self,
        tgt: dict[str, CharSet],
        hard: bool,
        loopback: bool,
        nullable_first: bool,
        units: frozenset[str] = frozenset(),
    ) -> None:
        self.tgt = tgt
        self.hard = hard
        self.loopback = loopback
        self.nullable_first = nullable_first
        self.units = units


class FeedCtx(IrLeaf[IrSelf, IrSelf]):
    """FOLLOW-feed context riding ``nc`` for the ``_FOLLOW_FEED`` bodies.

    :ivar eff: The continuation char set feeding this atom's FOLLOW.
    :ivar rule: The enclosing rule name (the recursion anchor).
    :ivar pass_: The FOLLOW pass constant (target table + hard flag).
    """

    __slots__ = ("eff", "rule", "pass_")

    eff: CharSet
    rule: str
    pass_: FollowPass

    def __init__(self, eff: CharSet, rule: str, pass_: FollowPass) -> None:
        self.eff = eff
        self.rule = rule
        self.pass_ = pass_


class Notes(IrLeaf[IrSelf, IrSelf]):
    """The conflict-note accumulators for one rule, appended in place.

    :ivar hard: Island-worthy conflict notes (their presence marks an island).
    :ivar soft: Stop-set / window demotion notes.
    :ivar f1: Set when the F1 stop-set-escape branch fired (fail-island seed).
    :ivar covered: How many of :attr:`hard` an attempt licence covers (the
        ungatable-loop notes filed into ``Taxonomy.loops.attempt``); a rule
        whose every hard note is covered or a body-arm overlap is attemptable.
    :ivar policy: Set when a decision picks an EXTENT by policy (a greedy or
        stop-set exit) rather than by what the text holds.
    :ivar stop_sets: Stop-set notes awaiting the rule-level check that decides
        whether a first-exit is invisible (:meth:`GrammarAnalysis._settle`).
    :ivar grants: The licence kinds the parse's decider grants; a decision that
        picks an extent by a kind outside them is island-worthy instead.
    """

    __slots__ = ("hard", "soft", "f1", "covered", "policy", "stop_sets", "grants")

    hard: list[str]
    soft: list[str]
    f1: bool
    covered: int
    policy: bool
    stop_sets: list[str]
    grants: frozenset[str]

    def __init__(self, grants: frozenset[str] = LEFTMOST_LONGEST.grants) -> None:
        self.hard = []
        self.soft = []
        self.f1 = False
        self.covered = 0
        self.policy = False
        self.stop_sets = []
        self.grants = grants

    def picks_extent(self, note: str, kind: str) -> None:
        """File a demotion whose decision picks an extent by policy — the
        licence ``kind`` names — or, where the decider does not grant that
        kind, the island-worthy conflict the shortcut would have settled."""
        if kind not in self.grants:
            self.hard.append(f"{note}: {kind} not granted")
            return
        self.soft.append(note)
        self.policy = True


class Site(IrLeaf[IrSelf, IrSelf]):
    """WHICH alternation a decision belongs to — for the note, and for the store.

    One alternation, addressed two ways because the two audiences differ: a
    reader wants a label they can find in the grammar, the gate store wants a
    key that cannot collide. A rule body is both (its name); an inline group's
    label is a bracketed tag that repeats across nested groups, so its key is
    the node's identity instead — the convention the loop gates use.

    :ivar label: The note-label prefix — a rule name, or ``rule[k]grp``.
    :ivar at: The gate-store key — the rule name, or ``id(group node)``.
    :ivar follow: The SOFT continuation at the alternation's end — what the
        k-window extends short arms against, and what an ordered attempt
        audits its second success by. For a group item this already carries
        the item's own FIRST when it repeats, which the compiler's hard tail
        deliberately drops.
    """

    __slots__ = ("label", "at", "follow")

    label: str
    at: str | int
    follow: CharSet

    def __init__(self, label: str, at: str | int, follow: CharSet) -> None:
        self.label = label
        self.at = at
        self.follow = follow


class Scope(IrLeaf[IrSelf, IrSelf]):
    """The enclosing rule and its FOLLOW tail — the conflict-walk context.

    :ivar rule: The enclosing rule name (the note-label anchor).
    :ivar tail: The (soft) FOLLOW char set at the arm's end.
    :ivar cont: The three continuation views at the arm's end. ``tail`` is its
        soft view; ``hard_tail`` the per-clone tail the PDA compiler bakes (a
        char in ``tail`` but not ``hard_tail`` is a soft-only follower, the F1
        escape route); ``structural_tail`` the soft view with generated repeat
        loopback omitted, so overlap found only in ``tail`` is a greedy split
        rather than an arm fork.
    :ivar body: ``True`` for a rule-body scope (``tail`` IS the rule's FOLLOW);
        ``False`` inside an inline group. The P6 noise-greedy licence is
        rule-body-only.
    """

    __slots__ = ("rule", "cont", "body")

    rule: str
    cont: Cont
    body: bool

    def __init__(self, rule: str, cont: Cont, body: bool) -> None:
        self.rule = rule
        self.cont = cont
        self.body = body

    @property
    def tail(self) -> CharSet:
        """The soft (classical) FOLLOW at the arm's end."""
        return self.cont.soft

    @property
    def hard_tail(self) -> CharSet:
        """The hard FOLLOW — the per-clone tail the compiler bakes."""
        return self.cont.hard

    @property
    def structural_tail(self) -> CharSet:
        """The soft FOLLOW with generated repeat loopback omitted."""
        return self.cont.structural


class Cont(IrLeaf[IrSelf, IrSelf]):
    """The three continuation views a decision is cut against.

    :ivar soft: The soft (classical) continuation char set.
    :ivar hard: The hard continuation — the per-clone tail a nested loop cuts to.
    :ivar structural: Soft continuation with repeat loopback omitted.
    """

    __slots__ = ("soft", "hard", "structural")

    soft: CharSet
    hard: CharSet
    structural: CharSet

    def __init__(self, soft: CharSet, hard: CharSet, structural: CharSet) -> None:
        self.soft = soft
        self.hard = hard
        self.structural = structural


class ConflictCtx(IrLeaf[IrSelf, IrSelf]):
    """Per-item conflict-classification context for the ``_SEQ_ATOM`` bodies.

    :ivar notes: The rule's note accumulators.
    :ivar cont: The group's effective soft/hard continuation (for a group recurse).
    :ivar rule: The enclosing rule name.
    :ivar index: The item's positional index (for note labelling).
    """

    __slots__ = ("notes", "cont", "rule", "index")

    notes: Notes
    cont: Cont
    rule: str
    index: int

    def __init__(self, notes: Notes, cont: Cont, rule: str, index: int) -> None:
        self.notes = notes
        self.cont = cont
        self.rule = rule
        self.index = index


ContinuationAt = Callable[[Sequence[IrItem], int, CharSet], CharSet]
"""What follows item ``k`` of an arm, the arm's own tail given."""


class WindowSource(Protocol):
    """An analysis' FOLLOW views, as a classifier asks them."""

    @property
    def audit(self) -> Mapping[str, CharSet]:
        """Each rule's audit FOLLOW."""
        raise NotImplementedError

    def windows(self, k: int) -> FollowWindows:
        """FOLLOW\\ :sub:`k` as window sets."""
        raise NotImplementedError


class Oracle(GateGrammar, Protocol):
    """What a classifier or a demotion asks of the analysis it files for —
    :class:`~lexic.parsing.pda.analysis.analysis.GrammarAnalysis` is one, and
    says what each means.
    """

    taxonomy: Taxonomy
    item_nullable: Callable[[IrItem], bool]
    atom_first: Callable[[IrAtom], CharSet]
    seq_first: Callable[[Sequence[IrItem]], CharSet]
    cont_at: ContinuationAt
    hard_cont_at: ContinuationAt
    structural_cont_at: ContinuationAt
    beyond_at: Callable[[Sequence[IrItem], int, Scope], CharSet]

    @property
    def follows(self) -> WindowSource:
        """The FOLLOW views."""
        raise NotImplementedError
