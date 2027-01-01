"""Lowering — a compiled clone set into the flat int-coded program.

The step between the compiler's records and the runtime's arrays: every gate,
arm, item and selector becomes ints in one pass. What it produces is defined in
``flatten``; what it consumes comes from ``clones``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple, Sequence, cast

from lexic.exceptions import EngineInvariantError
from lexic.parsing.pda.compiler.eligibility import extent_pattern
from lexic.parsing.pda.compiler.program.bake.lowering import FoldBuild
from lexic.parsing.pda.compiler.program.bake.product import bake_product_build
from lexic.parsing.pda.compiler.program.deferral import mark_deferred
from lexic.parsing.pda.compiler.program.flatten import (
    FlatArm,
    FlatClone,
    PdaProgram,
    WideSelect,
    can_nest,
    clone_arms,
    mark_sub_roots,
)
from lexic.parsing.pda.compiler.program.gating import (
    NoiseSkipSelect,
    flat_window,
    window_select,
)
from lexic.parsing.pda.compiler.program.opcodes import (
    BUILD_DISPATCH,
    BUILD_VALUE_STR,
    GATE_ATTEMPT,
    GATE_GREEDY,
    GATE_KWIN,
    GATE_PEEK,
    GATE_SCAN,
    GATE_STOP,
    HI_UNBOUNDED,
    OP_AVDISP,
    OP_AVSTR,
    OP_CC,
    OP_CC1,
    OP_FAIL,
    OP_GRP,
    OP_ISLAND,
    OP_LEAF1,
    OP_LIT,
    OP_LIT1,
    OP_REF,
    OP_REF1,
    OP_V1,
    OP_VDISP,
    OP_VRUN,
    OP_VSTR,
    TERMINAL_OPS,
)
from lexic.parsing.pda.compiler.program.specialize.passes import (
    convert_dispatch,
    optimize_program,
)
from lexic.parsing.pda.compiler.specs import (
    CC,
    GRP,
    LIT,
    ArmSpec,
    AttemptGate,
    CloneKey,
    CloneSpec,
    GreedyGate,
    GroupSpec,
    IslandRef,
    ItemSpec,
    KTupleGate,
    LoopGate,
    PeekGate,
    StopGate,
)
from lexic.parsing.pda.core.charsets import CharSet
from lexic.parsing.pda.core.loopback import Loopback
from lexic.parsing.pda.core.scanner import (
    Pattern,
    ScanGate,
    class_source,
    compile_admission,
    compile_source,
    literal_source,
)


def _flat_windows(
    windows: tuple[tuple[CharSet, ...], ...],
) -> tuple[tuple[tuple[frozenset[str], bool], ...], ...]:
    """Pre-resolve CharSet windows to the ``((chars, negated), ...)`` flat form."""
    return tuple(flat_window(win) for win in windows)


def _flatten_gate(gate: LoopGate) -> tuple[int, object]:
    """Lower a loop gate to its ``(code, data)`` flat pair."""
    if isinstance(gate, GreedyGate):
        return GATE_GREEDY, (gate.tail, gate.close, gate.starters)
    if isinstance(gate, KTupleGate):
        return GATE_KWIN, _flat_windows(gate.windows)
    if isinstance(gate, PeekGate):
        return GATE_PEEK, (
            (gate.w.chars, gate.w.negated),
            (gate.take.chars, gate.take.negated),
        )
    if isinstance(gate, ScanGate):
        return GATE_SCAN, gate  # runtime-ready; scan_gate_take reads it directly
    return _flatten_charset_gate(gate)


def _flatten_charset_gate(gate: AttemptGate | StopGate) -> tuple[int, object]:
    """The two gates whose payload is char sets alone."""
    if isinstance(gate, AttemptGate):
        return GATE_ATTEMPT, (
            (gate.charset.chars, gate.charset.negated),
            (gate.follow.chars, gate.follow.negated),
        )
    cs = gate.charset
    return GATE_STOP, (cs.chars, cs.negated)


class Lowering(NamedTuple):
    """The lowering walk's two accumulators, carried as one.

    :ivar shells: Clone key → its live shell; a ``ref`` payload resolves here,
        so recursion needs no id indirection.
    :ivar groups: Every ATTEMPTING inline-group clone, paired with the arm
        specs its entries are built from. Filled during the walk and drained
        after :func:`~lexic.parsing.pda.compiler.program.specialize.passes.optimize_program`,
        because an attempt's sub-clones copy their parent's FINAL baked state —
        and unlike a rule clone, a group has no key the second pass could look
        it up by.
    """

    shells: dict[CloneKey, FlatClone]
    groups: list[tuple[FlatClone, tuple[ArmSpec, ...]]]


def _flatten_arm(specs: Sequence[ItemSpec], low: Lowering) -> FlatArm:
    """Lower a sequence of :class:`ItemSpec` to a :class:`FlatArm` (refs
    resolve to the live shell objects, so recursion needs no id indirection)."""
    kinds: list[int] = []
    payloads: list[object] = []
    los: list[int] = []
    his: list[int] = []
    gate_kinds: list[int] = []
    gate_data: list[object] = []
    deferred: list[Loopback | None] = []
    for spec in specs:
        kind, payload = _flatten_item(spec, low)
        kinds.append(kind)
        payloads.append(payload)
        los.append(spec.lo)
        his.append(HI_UNBOUNDED if spec.hi is None else spec.hi)
        gate_kind, gate_body = _flatten_gate(spec.gate)
        gate_kinds.append(gate_kind)
        gate_data.append(gate_body)
        deferred.append(
            spec.gate.deferred
            if isinstance(spec.gate, (StopGate, KTupleGate))
            else None
        )
    arm = FlatArm.__new__(FlatArm)
    arm.n = len(kinds)
    arm.kinds = tuple(kinds)
    arm.payloads = tuple(payloads)
    arm.los = tuple(los)
    arm.his = tuple(his)
    arm.gate_kinds = tuple(gate_kinds)
    arm.gate_data = tuple(gate_data)
    # The deferred LOOP's own mark; `mark_deferred` lifts it to the arm of the
    # frame-level owner that commits the span, and clears it here.
    arm.deferred = tuple(deferred) if any(d is not None for d in deferred) else None
    return arm


def _flatten_item(spec: ItemSpec, low: Lowering) -> tuple[int, object]:
    """Lower one :class:`ItemSpec` to its ``(op-code, payload)`` flat pair."""
    kind = spec.kind
    payload = spec.payload
    if kind == LIT:
        return OP_LIT, str(payload)
    if kind == CC:
        cs = cast(CharSet, payload)
        return OP_CC, (cs.chars, cs.negated)
    if kind == GRP:
        return OP_GRP, _flatten_group(cast(GroupSpec, payload), low)
    target = payload  # REF
    if isinstance(target, IslandRef):
        # An OP_ISLAND payload is `(name, occurrence continuation, exact,
        # windows)`: the seam's two-ends check is about what may follow the
        # island HERE, which is a property of this reference and not of the
        # island rule; `exact` says that same set bounds the island's extent,
        # and `windows` is the continuation a few characters deep.
        return (OP_FAIL if target.fail else OP_ISLAND), (
            target.name,
            target.cont,
            target.exact,
            target.windows,
        )
    return OP_REF, low.shells[cast(CloneKey, target)]


def _flatten_selectors(
    arms: Sequence[ArmSpec], low: Lowering
) -> tuple[
    tuple[tuple[frozenset[str], bool, FlatArm], ...],
    WideSelect | None,
]:
    """Lower an alternation's arm selectors — single-char, k-window, or peek.

    P2 (:attr:`ArmSpec.windows`) lowers to a k-window selection (:func:`window_select`); P3
    (:attr:`ArmSpec.peek`) to a :class:`NoiseSkipSelect`; otherwise the
    FIRST-gated single-char triples are built.

    :returns: ``(selectors, wide_selectors)`` — exactly one of the two is set,
        which is why they share a slot on the record.
    """
    if arms and arms[0].windows is not None:
        kwin = tuple(
            (
                _flat_windows(cast("tuple[tuple[CharSet, ...], ...]", arm.windows)),
                _flatten_arm(arm.specs, low),
            )
            for arm in arms
        )
        return (), window_select(kwin)
    if arms and arms[0].peek is not None:
        w = cast("tuple[CharSet, CharSet]", arms[0].peek)[0]
        sels = tuple(
            (
                cast("tuple[CharSet, CharSet]", arm.peek)[1].chars,
                cast("tuple[CharSet, CharSet]", arm.peek)[1].negated,
                _flatten_arm(arm.specs, low),
            )
            for arm in arms
        )
        return (), NoiseSkipSelect((w.chars, w.negated), sels)
    selectors = tuple(
        (arm.first.chars, arm.first.negated, _flatten_arm(arm.specs, low))
        for arm in arms
    )
    return selectors, None


def _flatten_group(group: GroupSpec, low: Lowering) -> FlatClone:
    """Lower an inline group to a transparent :class:`FlatClone`.

    An attempting group gets its MARKER here and its entries later: the marker
    must exist before the optimizer runs (the vstr / leaf / dispatch licences
    all refuse an attempt clone), while the entries copy the parent's final
    baked state and so must wait for it — the same two-phase shape a rule
    clone's attempt has in :func:`flatten_clones`.
    """
    clone = FlatClone.__new__(FlatClone)
    clone.name = ""  # an inline group stands for no rule the grammar named
    clone.selectors, clone.wide_selectors = _flatten_selectors(group.arms, low)
    clone.default = (
        _flatten_arm(group.default, low) if group.default is not None else None
    )
    clone.struct_arm = None
    clone.sub_root = False
    clone.park_root = False
    clone.marks_start = False
    clone.entry = None
    clone.attempt = (
        (group.attempt_follow, ()) if group.attempt_follow is not None else None
    )
    if clone.attempt is not None:
        low.groups.append((clone, group.arms))
    bake_product_build(clone, None)
    return clone


_PREFIX_DEPTH = 6
"""How far an admission prefix follows references before it stops.

Also what terminates the walk on a recursive rule: a prefix is a *necessary*
condition, so stopping early only weakens the filter, never breaks it."""

_PREFIX_SOURCE_CAP = 20_000
"""Widest prefix source that earns a compiled pattern. A fan-out of wide
alternations can spell a very large source for very little discrimination;
past this the entry keeps its first-char test and its window instead."""

_PREFIX_REF_OPS = frozenset(
    {
        OP_REF,
        OP_REF1,
        OP_LEAF1,
        OP_VSTR,
        OP_VRUN,
        OP_V1,
        OP_VDISP,
        OP_AVSTR,
        OP_AVDISP,
    }
)
"""Item op-codes whose payload is a clone the prefix may descend into.

Every code that stands for a REFERENCE belongs here — this is one of the
consumers that see through references, and a code missing from the set costs
an attempt its skip silently rather than loudly."""


def _quantified(atom: str, lo: int, hi: int) -> tuple[str, bool]:
    """``atom`` under ``{lo,hi}``, and whether that bound is unbounded.

    Greedy and BACKTRACKABLE, never possessive: a prefix pattern is a
    necessary condition, and a possessive run that over-ate what a later
    item needs would turn it into a false rejection.
    """
    if (lo, hi) == (1, 1):
        return atom, False
    if hi < 0:
        return f"{atom}{{{lo},}}", True
    return f"{atom}{{{lo},{hi}}}", False


def _terminal_source(arm: FlatArm, j: int) -> tuple[str, bool] | None:
    """Item ``j``'s source when it is a terminal, else ``None``."""
    k = arm.kinds[j]
    if k == OP_LIT1:
        return literal_source(arm.payloads[j]), False
    if k == OP_CC1:
        return class_source(*arm.payloads[j]), False
    if k == OP_LIT:
        atom = literal_source(arm.payloads[j])
    elif k == OP_CC:
        atom = class_source(*arm.payloads[j])
    else:
        return None
    return _quantified(atom, arm.los[j], arm.his[j])


def _ref_source(arm: FlatArm, j: int, depth: int) -> tuple[str, bool, bool] | None:
    """Item ``j``'s referenced clone as ``(source, spans_item, unbounded)``.

    ``spans_item`` is what licenses the caller to keep going past this item.
    A quantified item may only carry its bound when the inner source spans
    the whole clone AND has no unbounded quantifier of its own: repeating a
    PREFIX is not a prefix of the repetition, and nesting one unbounded
    quantifier in another is where a backtracking engine goes exponential.
    """
    if depth <= 0 or arm.kinds[j] not in _PREFIX_REF_OPS:
        return None
    inner = _clone_prefix_source(arm.payloads[j], depth - 1)
    if inner is None:
        return None
    source, whole, unbounded = inner
    lo, hi = arm.los[j], arm.his[j]
    if (lo, hi) == (1, 1):
        return source, whole, unbounded
    if not whole or unbounded:
        # only a MANDATORY iteration is certainly present; an optional one
        # constrains nothing, so the prefix ends before it rather than at it.
        return (source, False, unbounded) if lo >= 1 else None
    bounded, grew = _quantified(source, lo, hi)
    return bounded, True, grew


def _arm_prefix_source(arm: FlatArm, depth: int) -> tuple[str, bool, bool]:
    """The arm's leading items as ``(source, spans_arm, unbounded)``.

    A NECESSARY condition, not an exact one: the source transcribes a PREFIX
    of the item sequence, so every string the arm derives is matched by it,
    and stopping early only widens what the filter admits.
    """
    parts: list[str] = []
    unbounded = False
    for j in range(arm.n):
        term = _terminal_source(arm, j)
        if term is not None:
            parts.append(term[0])
            unbounded = unbounded or term[1]
            continue
        grown = _ref_source(arm, j, depth)
        if grown is None:
            return "".join(parts), False, unbounded
        parts.append(grown[0])
        unbounded = unbounded or grown[2]
        if not grown[1]:
            return "".join(parts), False, unbounded
    return "".join(parts), True, unbounded


def _union_source(
    branches: list[tuple[str, bool, bool] | None],
) -> tuple[str, bool, bool] | None:
    """``branches`` as one alternation, or ``None`` when one spells nothing.

    A union is only as constraining as its loosest member, so a branch that
    spells nothing — or that could not be built at all — makes the whole
    alternation vacuous, and dropping it would NARROW the pattern below what
    the clone derives, which is the one way this filter could go unsound.
    """
    if not branches or any(b is None or not b[0] for b in branches):
        return None
    kept = [b for b in branches if b is not None]
    joined = "(?:" + "|".join(source for source, _w, _u in kept) + ")"
    if len(joined) > _PREFIX_SOURCE_CAP:
        return None
    return (
        joined,
        all(whole for _s, whole, _u in kept),
        any(unbounded for _s, _w, unbounded in kept),
    )


def _dispatch_prefix_source(
    clone: FlatClone, depth: int
) -> tuple[str, bool, bool] | None:
    """A frame-less dispatch alternation's targets, unioned.

    A WIDE dispatch is refused by the empty-``selectors`` test below rather
    than enumerated: its targets are chosen by a window or a post-noise peek,
    so the prefix a caller would read off them is not the prefix the selection
    actually admits, and a wrong prefix here widens a pattern silently.
    """
    if depth <= 0 or not clone.selectors:
        return None
    return _union_source(
        [
            _clone_prefix_source(target, depth - 1)
            for _chars, _negated, target in clone.selectors
        ]
    )


def _clone_prefix_source(clone: Any, depth: int) -> tuple[str, bool, bool] | None:
    """``clone``'s arms as one alternation source, or ``None``.

    A nullable default is refused: the clone then derives ε, so any honest
    union carries an empty branch and admits everything.
    """
    if not isinstance(clone, FlatClone) or clone.default is not None:
        return None
    if clone.mode == BUILD_DISPATCH:
        return _dispatch_prefix_source(clone, depth)
    # `clone_arms` is a SUPERSET of what this needs — it appends the default
    # and answers `[]` for a dispatch clone — and both differences are
    # unreachable from here: the guard above returns on a non-`None` default,
    # and the branch above that returns on `BUILD_DISPATCH`. The safety is
    # this CALLER's property, not the function's; move either guard and the
    # union silently widens.
    return _union_source([_arm_prefix_source(arm, depth) for arm in clone_arms(clone)])


def _arm_prefix(arm: FlatArm) -> Pattern | None:
    """The arm's leading prefix as one compiled pattern, or ``None``.

    The attempt entries' cheap admission: one C-level match decides whether
    the arm can reach past what its leading items must spell — a miss skips
    the arm's sub-run AND its audit, soundly, because the pattern matches
    everything the arm derives (:func:`_arm_prefix_source`).

    Spelling it as a regex rather than a possessive step walk is what lets
    the discriminator through: a rule's leading reference is usually an
    ALTERNATION (``kv-pair`` is ``key '+=' … | key '=' …``), which no
    single-arm step list can carry, and the discriminating character sits on
    the far side of an unbounded run that only backtracking can give back.
    """
    source, _whole, _unbounded = _arm_prefix_source(arm, _PREFIX_DEPTH)
    if not source or len(source) > _PREFIX_SOURCE_CAP:
        return None
    return compile_source(source)


def _attempt_sub(clone: FlatClone) -> FlatClone:
    """A single-arm sub-clone shell copying ``clone``'s FINAL baked state.

    Called after the optimizer, so the copied build plan is what the parent
    actually runs with. ``selectors``/``default`` are the caller's to set.
    """
    sub = FlatClone.__new__(FlatClone)
    sub.name = clone.name  # the sub-run stands for the parent's rule
    sub.wide_selectors = None
    sub.struct_arm = None
    sub.attempt = None
    sub.mode = clone.mode
    sub.ctor = clone.ctor
    sub.matched = clone.matched
    sub.n_items = clone.n_items
    sub.fields = clone.fields
    sub.plan = clone.plan
    sub.fast = clone.fast
    sub.build = clone.build
    sub.defaults = clone.defaults
    sub.leaf = False
    sub.chartable = None  # the sub runs framed — no leaf licence, no table
    sub.chartotal = True
    sub.runarm = None
    sub.needs_ends = clone.needs_ends
    sub.longest = None  # an attempt sub-run's rule has a choice to try, no take
    sub.sub_root = False
    sub.park_root = False
    sub.marks_start = False
    sub.entry = None  # entered through the attempt order, never straight
    return sub


def _attempt_entries(
    clone: FlatClone, arms: "tuple[ArmSpec, ...]"
) -> tuple[tuple[Any, Any, Any, Any, FlatClone], ...]:
    """An attempt clone's ordered entry list — one single-arm sub-clone each,
    with a leading-terminal prefix regex as its C-speed admission
    (:func:`_arm_prefix_re`) and the arm's FIRST\\ :sub:`k` admission windows
    (:attr:`~lexic.parsing.pda.compiler.specs.ArmSpec.attempt_window`).

    Every sub-clone SHARES the parent's :class:`FlatArm` (op specialisation
    reached it once, through the parent) and the parent's baked build plan, so
    a sub-run builds exactly the model the rule would. ``arms`` is the spec's
    arm list — 1:1 with ``clone.selectors``, the single-char lowering — so
    the window rides its own arm. The nullable default, when present, is the
    last entry, always admitted (``chars is None``).
    """
    entries: list[tuple[Any, Any, Any, Any, FlatClone]] = []
    take = clone.longest
    for (chars, negated, arm), spec in zip(clone.selectors, arms):
        sub = _attempt_sub(clone)
        sub.selectors = ((chars, negated, arm),)
        sub.default = None
        if take is not None:
            # A sole admitted arm is entered as this sub, not attempted, and
            # every arm runs as one in a sub-run. One of terminals matches as
            # a leaf on the path that checks its span, stealing or not; any
            # other runs framed, and where the rule steals a sub-run it roots
            # that misses asks the island (`Attempting._attempt_run`).
            sub.leaf = _checked_arm(clone, arm)
            sub.longest = take
        window = (
            compile_admission(_flat_windows(spec.attempt_window))
            if spec.attempt_window is not None
            else None
        )
        entries.append((chars, negated, _arm_prefix(arm), window, sub))
    if clone.default is not None:
        sub = _attempt_sub(clone)
        sub.selectors = ()
        sub.default = clone.default
        entries.append((None, None, None, None, sub))
    return tuple(entries)


def _checked_arm(clone: FlatClone, arm: FlatArm) -> bool:
    """Whether ``clone``'s ``arm`` is matched whole on the path that checks a
    take: a ``value_str`` arm of two items or more, every one a terminal."""
    return (
        clone.mode == BUILD_VALUE_STR
        and arm.n > 1
        and all(kind in TERMINAL_OPS for kind in arm.kinds)
    )


def _consults(clones: dict[CloneKey, CloneSpec], low: Lowering) -> dict[int, Pattern]:
    """Each proved clone's own extent pattern, keyed by the shell it belongs to.

    A clone is a rule compiled for ONE continuation and the proof was taken
    against that continuation, so the pattern rides the shell rather than the
    rule name — two clones of one rule can differ on whether it holds at all.
    """
    return {
        id(low.shells[key]): extent_pattern(spec.consult)
        for key, spec in clones.items()
        if spec.consult is not None
    }


def flatten_clones(
    clones: dict[CloneKey, CloneSpec], folds: Mapping[str, FoldBuild] | None = None
) -> dict[CloneKey, FlatClone]:
    """Lower a compiled clone table to its live :class:`FlatClone` shells.

    Two passes: create an empty shell per clone key, then fill each (refs
    resolve to the live shells — no runtime id lookup), then run
    :func:`optimize_program`. Shared by :func:`flatten_program` and the
    per-island delegate compile, which each own an independent shell set the
    optimiser mutates in place.

    Attempt entries are built in a third pass, after the optimizer, because
    each sub-clone copies its parent's FINAL baked state. Inline groups attempt
    too and are drained from :attr:`Lowering.groups` in the same pass — they
    are minted mid-walk and have no key to be looked up by.

    ``folds`` names the rules the left-recursion rewrite turned into loops, so
    their clones complete by folding the iterations back through the recursive
    arm's own build instead of constructing one node from one arm's items.
    """
    low = Lowering({key: FlatClone.__new__(FlatClone) for key in clones}, [])
    for key, spec in clones.items():
        clone = low.shells[key]
        clone.name = spec.name
        clone.selectors, clone.wide_selectors = _flatten_selectors(spec.arms, low)
        clone.default = (
            _flatten_arm(spec.default, low) if spec.default is not None else None
        )
        clone.struct_arm = spec.struct_arm
        # The attempt MARKER must exist before the optimizer runs (the vstr /
        # leaf / dispatch licences all refuse attempt clones); the entries are
        # built after it, from the parent's final baked state.
        clone.attempt = (
            (spec.attempt_follow, ()) if spec.attempt_follow is not None else None
        )
        bake_product_build(
            clone, spec.routine, None if folds is None else folds.get(key.name)
        )
        clone.longest = spec.longest
        clone.sub_root = False
        clone.park_root = False
        clone.marks_start = False
        clone.entry = None
    # Before the entries exist: the optimiser walks `all_clones`, which follows
    # attempt entries, and those are lowered and optimised on their own below.
    optimize_program(list(low.shells.values()), _consults(clones, low))
    _require_checked_takes(low.shells.values())
    attempting = [
        (low.shells[key], spec.arms, spec.attempt_follow)
        for key, spec in clones.items()
        if spec.attempt_follow is not None
    ]
    attempting += [(clone, arms, clone.attempt[0]) for clone, arms in low.groups]
    for clone, arms, follow in attempting:
        entries = _attempt_entries(clone, arms)
        _optimize_entries(entries)
        clone.attempt = (follow, entries)
    # Last, after the optimiser: `all_clones` walks attempt entries, which
    # exist on the clones only once `_attempt_entries` has lowered them.
    mark_sub_roots(list(low.shells.values()))
    return low.shells


def _require_checked_takes(shells: Iterable[FlatClone]) -> None:
    """Refuse a longest-take clone the runtime would not check.

    Its span is checked on the matcher's multi-item path only, so an arm the
    optimizer left one item wide would commit a span unchecked. The analysis
    admits only arms of two items or more; this says so where it could fail.

    :raises EngineInvariantError: On a longest-take clone with a one-item arm.
    """
    for clone in shells:
        take = clone.longest
        if take is None or take.steals:
            continue  # a stealing rule's one-item arm matches its run whole
        if any(arm.n < 2 for arm in clone_arms(clone)):
            raise EngineInvariantError(
                f"flatten: longest-take clone {clone.name!r} has a one-item arm"
            )


def _optimize_entries(entries: tuple[Any, ...]) -> None:
    """Give the attempt sub-clones the specialisations the main pass missed.

    :func:`optimize_program` runs over the shell set, and these sub-clones are
    built after it — so without this they enter with a frame each, though every
    one is a single-arm pass-through, the exact shape dispatch conversion
    exists to remove. On the vyx grammar that is a quarter of all clone entries.

    """
    for entry in entries:
        convert_dispatch(entry[-1])


def flatten_program(
    clones: dict[CloneKey, CloneSpec],
    start_key: CloneKey | IslandRef,
    folds: Mapping[str, FoldBuild] | None = None,
) -> PdaProgram:
    """Lower the compiled clone table to the flat runtime :class:`PdaProgram`."""
    shells = flatten_clones(clones, folds)
    start: FlatClone | IslandRef = (
        shells[start_key] if isinstance(start_key, CloneKey) else start_key
    )
    roots = list(shells.values())
    nests = isinstance(start, FlatClone) and can_nest(roots)
    deferral = mark_deferred(roots) if isinstance(start, FlatClone) else None
    return PdaProgram(start, nests=nests, deferral=deferral)
