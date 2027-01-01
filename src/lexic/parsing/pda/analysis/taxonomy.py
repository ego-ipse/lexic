"""Taxonomy — the analysis' classified-notes + gate-spec result record.

Moved out of ``analysis.py`` by pure motion (C0302 headroom, Task 6.6). A leaf
w.r.t. the analysis: imports only :mod:`~lexic.parsing.pda.core.charsets` and
:mod:`~lexic.parsing.pda.core.scanner`; :class:`~lexic.parsing.pda.analysis.analysis.
GrammarAnalysis` owns the instance and re-exports the class.
"""

from __future__ import annotations

from typing import NamedTuple

from lexic.exceptions import UnsupportedConstructError
from lexic.ir import IrLeaf, IrSelf
from lexic.parsing.pda.analysis.gates.greedy import GreedySpec
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.core.scanner import ArmGate, ScanGate

__all__ = ["AttemptSpec", "LoopMarks", "Taxonomy"]


class AttemptSpec(NamedTuple):
    """One conflicted rule's ordered-attempt plan — the third gate class.

    Between k-window demotion (bounded lookahead decides) and islanding
    (Earley decides), an attemptable rule's arms are TRIED in this order with
    rollback; a second success is the ambiguity gate's question, asked at the
    decision point itself.

    :ivar order: Body-arm indices in attempt order — authored order with
        nullable arms last (a nullable arm tried first succeeds vacuously and
        makes every later arm dead).
    """

    order: tuple[int, ...]


def _spec_key(gate: ScanGate) -> tuple:
    """A :class:`ScanGate`'s stable identity — its spec fields, sans the
    recognizer object (built fresh per call, so identity-unstable). The
    conflicting-re-store tripwire compares these, not the whole gate."""
    return (gate.kind, gate.roots, gate.take, gate.probe)


def _ready_key(gate: ScanGate | GreedySpec) -> tuple:
    """A runtime-ready loop gate's stable identity, whichever kind it is.

    The two share a slot, so the tripwire has to read both: a
    :class:`ScanGate` by its spec fields, a
    :data:`~lexic.parsing.pda.analysis.gates.greedy.GreedySpec` by its own
    values, which are already hashable and stable. Tagged by kind so a ScanGate
    and a greedy spec can never compare EQUAL and slip past the conflict check
    — they are different decisions, and one node carrying both is exactly what
    the tripwire is for.
    """
    if isinstance(gate, ScanGate):
        return ("scan", _spec_key(gate))
    return ("greedy", gate)


def _arm_spec_key(arm: ArmGate) -> tuple:
    """An :class:`ArmGate`'s stable identity — its scan gate's spec plus the
    escape arm index; the conflicting-re-store tripwire compares these."""
    return (_spec_key(arm.gate), arm.escape)


Windows = tuple[tuple[tuple[CharSet, ...], ...], ...]
"""One alternation's per-arm k-window selection sets, in arm order."""

Peek = tuple[CharSet, tuple[CharSet, ...]]
"""One alternation's P3 noise-skip gate — ``(W, per-arm post-noise selectors)``."""

GroupAttempt = tuple[AttemptSpec, CharSet]
"""An inline group's ordered-attempt licence — the arm order, and the SOFT
continuation at the group item (the second-success gate). Not the compiler's
per-clone tail: that one omits repeat loopback, so an arm ending where another
iteration begins would read as dead."""

GroupGate = tuple[Windows | None, Peek | None, GroupAttempt | None]
"""An inline group's decision, all three families in one entry. The cascade
stops at the first licence that fires, so exactly one third is ever set —
keeping them together is what lets one node key address the whole decision."""


class _GateStore(IrLeaf[IrSelf, IrSelf]):
    """The seven gate-spec families, one slot each — :class:`Taxonomy`'s store.

    An arm decision is filed under a rule NAME when the alternation is a rule
    body and under the alternation node's ``id()`` when it is an inline group
    — two key spaces, because a group has no name and two groups in one rule
    share a label that would collide.

    :ivar arm: Rule name → per-arm k-window sets (P2).
    :ivar loop: ``id(item)`` → the ``taken`` k-window set (P2).
    :ivar pn_arm: Rule name → ``(W, per-arm post-noise selectors)`` (P3).
    :ivar pn_loop: ``id(item)`` → ``(W, take set)`` (P3).
    :ivar grp_arm: ``id(group)`` → an inline group's :data:`GroupGate` — the
        P2, P3 and attempt families in one entry, since one node key addresses
        all three.
    :ivar ready_loop: ``id(item)`` → a RUNTIME-READY loop gate: a folding-aware
        :class:`~lexic.parsing.pda.core.scanner.ScanGate` (P3 structured / P5) or
        a :data:`~lexic.parsing.pda.analysis.gates.greedy.GreedySpec` (the
        split-greedy licence). One slot for both because the demotion cascade
        stops at the first gate that answers, so an item has at most one.
    :ivar struct_arm: Rule name → a folding-aware :class:`ArmGate` (empty-arm
        structured-noise / probe demotion, P3/P5).
    """

    __slots__ = (
        "arm",
        "loop",
        "pn_arm",
        "pn_loop",
        "grp_arm",
        "ready_loop",
        "struct_arm",
    )

    arm: dict[str, Windows]
    loop: dict[int, tuple[tuple[CharSet, ...], ...]]
    pn_arm: dict[str, Peek]
    pn_loop: dict[int, tuple[CharSet, CharSet]]
    grp_arm: dict[int, GroupGate]
    ready_loop: dict[int, ScanGate | GreedySpec]
    struct_arm: dict[str, ArmGate]

    def __init__(self) -> None:
        """Seed every gate family empty."""
        self.arm = {}
        self.loop = {}
        self.pn_arm = {}
        self.pn_loop = {}
        self.grp_arm = {}
        self.ready_loop = {}
        self.struct_arm = {}


class RuleMarks(NamedTuple):
    """The rule-name sets a rule's notes mark it into, all flagged where the
    decision is made rather than read back from note text.

    :ivar fail: The fail-island rule names.
    :ivar policy_ends: Rules with a decision that picks an extent by policy.
    :ivar longest: Text-only rules a greedy match answers wherever its span
        holds none of the reference's followers, by name, each with its EXTEND
        (see :func:`~lexic.parsing.pda.analysis.conflicts.greedy_exact`).
    """

    fail: set[str]
    policy_ends: set[str]
    longest: dict[str, CharSet]


class LoopMarks(NamedTuple):
    """The loop decisions keyed by item node, one map per licence — the
    identity-key convention of :attr:`Taxonomy.loop_gates`: analysis and clone
    compiler walk the same lifted tree.

    :ivar attempt: ``id(item)`` of every ungatable-loop decision an attempt
        licence covers → the decision's SOFT continuation. Greedy attempted
        take is Earley's split answer (the first slot owns the text) — EXCEPT
        at a boundary whose char is viable both as another iteration and as
        the continuation: there a shorter extent may compose into a
        different-valued whole parse, which is an arm choice in loop clothing,
        so the runtime bails to the gated engine instead of committing. The
        stored set is that check's evidence.
    :ivar run: ``id(item)`` of every loop decided where its run ends
        (:mod:`~lexic.parsing.pda.analysis.gates.ends.sites`) → its run class.
    :ivar deferred: ``id(item)`` of every stop-set loop that meets a loopback no exit
        of its own decides → the :class:`~lexic.parsing.pda.core.loopback.Loopback` its
        stops are deferred to: the loop runs longest where it is matched, and
        the frame-level owner of its span parks the stops inside it.
    """

    attempt: dict[int, CharSet]
    run: dict[int, CharSet]
    deferred: dict[int, Loopback]


class Taxonomy(IrLeaf[IrSelf, IrSelf]):
    """The classified per-rule notes + gate specs — the taxonomy result.

    Also the **gate-spec channel** (Task 6.3 part c, option a): when P2 demotion
    is on, the k-window gates the classification consulted are *stored* here —
    single source of truth — and the clone compiler reads them back instead of
    recomputing (which would risk a divergent second derivation). The seven gate
    families live on one :class:`_GateStore`; the named accessors below are the
    public channel.

    :ivar conflicts: Rule name → island-worthy notes (presence marks an island).
    :ivar demoted: Rule name → stop-set / window demotion notes.
    :ivar marks: The rule-name sets, read through :attr:`fail` (semantic rules
        that fired the F1 stop-set-escape branch, a subset of
        :attr:`conflicts`' keys) and :attr:`policy_ends` (rules with a decision
        that picks an EXTENT by policy, such as a stop-set or greedy exit or a
        greedy arm over an empty one, rather than by what the text holds; such
        a rule can end at more than one place a continuation accepts, so no
        single run of it stands for all of them).
    :ivar attempts: Conflicted-but-attemptable rule name → its
        :class:`AttemptSpec`. A subset of :attr:`conflicts`' keys: rules whose
        EVERY island-worthy note an attempt can settle — a body-arm FIRST
        overlap (ordered attempt + the second-success gate) or an ungatable
        loop (greedy take + rollback; a loop extent is a SPLIT with a defined
        answer, so no gate). Never left-recursive rules (no arm order helps
        re-entry at the same position) and never fail islands.
    :ivar delegated: Whether this is an island interior's classification.
    :ivar loops: The loop decisions keyed by item node (:class:`LoopMarks`).
    :ivar gates: The :class:`_GateStore` behind the per-family accessors.
    """

    __slots__ = (
        "conflicts",
        "demoted",
        "marks",
        "attempts",
        "loops",
        "gates",
        "delegated",
    )

    conflicts: dict[str, list[str]]
    demoted: dict[str, list[str]]
    marks: RuleMarks
    attempts: dict[str, AttemptSpec]
    loops: LoopMarks
    delegated: bool
    gates: _GateStore

    def __init__(self, delegated: bool = False) -> None:
        """Seed the note maps, the fail-island set and the gate store empty.

        :param delegated: This classification is an ISLAND INTERIOR's, compiled
            with the island as its start rule and run over a window whose end
            is not the document's. A gate that reasons about where the INPUT
            ends is not certified against that boundary and is withheld.
        """
        self.delegated = delegated
        self.conflicts = {}
        self.demoted = {}
        self.marks = RuleMarks(set(), set(), {})
        self.attempts = {}
        self.loops = LoopMarks({}, {}, {})
        self.gates = _GateStore()

    @property
    def fail(self) -> set[str]:
        """The fail-island rule names (see :class:`RuleMarks`)."""
        return self.marks.fail

    @property
    def policy_ends(self) -> set[str]:
        """Rules whose extent a policy picks (see :class:`RuleMarks`)."""
        return self.marks.policy_ends

    @property
    def longest(self) -> dict[str, CharSet]:
        """Rules a greedy match answers short of the island (see
        :class:`RuleMarks`)."""
        return self.marks.longest

    @property
    def arm_gates(self) -> dict[str, Windows]:
        """Rule name → per-arm k-window sets (aligned to the rule body's arms)
        for a demoted rule-body arm selection. An inline group's demotion is
        keyed by node identity instead — :attr:`grp_arm_gates`."""
        return self.gates.arm

    @property
    def grp_arm_gates(self) -> dict[int, GroupGate]:
        """``id(group)`` → a settled INLINE GROUP's ``(windows, peek, attempt)``.

        The group twin of :attr:`arm_gates` / :attr:`pn_arm_gates`, keyed like
        :attr:`loop_gates` because a group has no name. It exists because
        ``@lexical`` inlining relocates a rule body's alternation into a group:
        without it, the very decision the k-window settles one level up becomes
        a hard note and the enclosing rule islands.
        """
        return self.gates.grp_arm

    @property
    def loop_gates(self) -> dict[int, tuple[tuple[CharSet, ...], ...]]:
        """``id(item)`` (the looping :class:`~lexic.ir.grammar.nodes.IrItem` node —
        analysis and clone compiler walk the same lifted tree, so node identity
        is the exact decision key) → the ``taken`` k-window set for a demoted
        loop take/skip decision."""
        return self.gates.loop

    @property
    def pn_arm_gates(self) -> dict[str, Peek]:
        """Rule name → ``(W, per-arm post-noise selectors)`` for a P3 noise-skip
        rule-body arm demotion (aligned like :attr:`arm_gates`)."""
        return self.gates.pn_arm

    @property
    def pn_loop_gates(self) -> dict[int, tuple[CharSet, CharSet]]:
        """``id(item)`` → ``(W, take set)`` for a P3 noise-skip loop demotion."""
        return self.gates.pn_loop

    @property
    def ready_loop_gates(self) -> dict[int, ScanGate | GreedySpec]:
        """``id(item)`` → a runtime-ready loop gate the clone compiler passes
        through: the folding-aware
        :class:`~lexic.parsing.pda.core.scanner.ScanGate` of a P3 *structured*
        noise-skip (comment-bearing / LWS folding) or P5 rulename-probe
        demotion (Task 6.6), or the
        :data:`~lexic.parsing.pda.analysis.gates.greedy.GreedySpec` of a loop
        whose exit the SPLIT RULE settles — no ``k`` separates that one, and
        none has to."""
        return self.gates.ready_loop

    @property
    def struct_arm_gates(self) -> dict[str, ArmGate]:
        """Rule name → the folding-aware
        :class:`~lexic.parsing.pda.core.scanner.ArmGate` for an empty-arm alternation
        demoted by structured noise-skip / rulename-probe — the scan gate plus
        the escape arm index, stored verbatim for the clone compiler. Rule
        bodies only (the store key is the rule name); an inline group's empty
        arm stays a hard note (the rule islands)."""
        return self.gates.struct_arm

    def store_arm_windows(self, at: str | int, windows: Windows) -> None:
        """File a demoted arm selection's per-arm k-window sets.

        ``at`` is the alternation's key in whichever space it belongs to — a
        rule name for a body, the node's ``id()`` for an inline group.

        :raises UnsupportedConstructError: When a group node already carries a
            *different* spec. ``@lexical`` inlining splices one body into
            several sites, so one node CAN stand at two decision points with
            distinct continuations, which the identity key cannot express; a
            confident-wrong gate would be silent, so the grammar opts out.
        """
        if isinstance(at, str):
            self.gates.arm[at] = windows
            return
        self._store_group_gate(at, (windows, None, None))

    def store_arm_peek(self, at: str | int, peek: Peek) -> None:
        """File a demoted arm selection's P3 noise-skip gate.

        Keyed and tripwired exactly like :meth:`store_arm_windows`.

        :raises UnsupportedConstructError: When a group node already carries a
            different spec.
        """
        if isinstance(at, str):
            self.gates.pn_arm[at] = peek
            return
        self._store_group_gate(at, (None, peek, None))

    def store_group_attempt(self, at: int, attempt: GroupAttempt) -> None:
        """File an inline group's ordered-attempt licence under its node id.

        The third settlement an arm overlap can take, after the k-window and
        the noise-skip peek: try the arms in order with rollback, and let the
        runtime's audit refuse what an order cannot decide.

        :raises UnsupportedConstructError: On a conflicting re-store — see
            :meth:`store_arm_windows`.
        """
        self._store_group_gate(at, (None, None, attempt))

    def _store_group_gate(self, at: int, gate: GroupGate) -> None:
        """File one group node's demotion, refusing a conflicting re-store."""
        prior = self.gates.grp_arm.get(at)
        if prior is not None and prior != gate:
            raise UnsupportedConstructError(
                "pda analysis: conflicting group arm gates for one alternation node"
            )
        self.gates.grp_arm[at] = gate

    def store_ready_loop(self, key: int, gate: ScanGate | GreedySpec) -> None:
        """File a runtime-ready loop gate under the looping item node's identity.

        :raises UnsupportedConstructError: If the node already carries a
            *different* spec — a shared node at two decision sites with
            distinct FOLLOWs, which the identity key cannot express (a
            confident-wrong gate would be silent, so the whole grammar opts
            out instead).
        """
        prior = self.gates.ready_loop.get(key)
        if prior is not None and _ready_key(prior) != _ready_key(gate):
            raise UnsupportedConstructError(
                "pda analysis: conflicting runtime-ready loop gates for one item node"
            )
        self.gates.ready_loop[key] = gate

    def store_struct_arm(self, name: str, gate: ArmGate) -> None:
        """File a structured empty-arm gate under its enclosing rule name.

        :raises UnsupportedConstructError: If the rule already carries a
            *different* spec — the identity key (rule name) cannot express two
            distinct arm decisions for one rule, so the whole grammar opts out
            rather than carry a confident-wrong gate.
        """
        prior = self.gates.struct_arm.get(name)
        if prior is not None and _arm_spec_key(prior) != _arm_spec_key(gate):
            raise UnsupportedConstructError(
                "pda analysis: conflicting structured arm gates for one rule"
            )
        self.gates.struct_arm[name] = gate
