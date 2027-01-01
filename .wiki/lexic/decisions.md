# Design Decisions

**When to load:** understanding why something is designed a specific way; before reversing or changing a design choice; after landing a non-obvious decision (add an entry).

Significant choices with reasoning. Add an entry whenever a non-obvious decision is made or reversed.

---

## Ambiguity is a question about VALUES, and it is asked in one place

**Two derivations that build the same value are not an ambiguity.** A grammar
routinely derives one text several ways without meaning anything by it: an
inline group carves a digit two ways and folds identically, and two adjacent
nullable slots split a gap two ways to the same end. Refusing those refuses
valid input for a difference no consumer can observe — under the `plain` target,
where a fold builds dicts, it is not even hypothetical.

**Nor is it asked by counting.** The check compares the values built, not the
number of derivations found. `repr()` is not the value either: two dicts of one
content in different key orders are one value and two spellings.

**`same_value` is type-aware and structural**, because bare `==` is wrong in
both directions. It calls `IrStr("a")` and `"a"` equal — the IR wraps `str` and
`int`, so a leaf and its text compare equal while a consumer reading the field
sees two different things. And it calls a float NaN different from itself, and
two instances of any class that never defined `__eq__` different from each
other. A type that declined to define equality has declined to answer, and
"cannot tell" reads as no observable difference, hence no refusal.

**It lives in `parsing/earley/kernel/forest/support/ambiguity.py`** so the island
sub-parse, the reduce path and the Earley model completion decide it once and
the same way. The reduce path used to count derivations, and the cost was the
whole EBNF fallback: that self-grammar has adjacent nullable `ws` slots, so
every whitespace-carrying EBNF file derived at least two ways, reduced to
exactly one value, and was refused. The model completion used to not ask at
all — it took the first derivation, and the PDA took a different "first", so
an ambiguous arm choice was answered two ways in silence; `first_built_meaning`
(`earley/engine.py`) now asks on that path too, where the values it compares
are built.

**The opt-out is a resolver, not a flag.** `different_meaning` returns a
`MeaningPair` carrying the baseline and, when the span means two things, the
differing derivation itself — the witness — with both values already built.
`chosen_meaning` is the one place that settles such a pair: it refuses by
default, and a caller opting out supplies a deterministic `Resolver` that is
handed both derivations and picks; how it picks is the caller's concern. That
`Resolver` reaches wherever a derivation is chosen: `parse_model`, the PDA's
`IslandPolicy`, and the Earley completion. There is no policy record beside it
— a build and a resolver bundled as one carrier was a second route to the same
decision, and the tree route asks nothing (`first_meaning` returns the
deterministic first, and only the value route can answer what a span MEANS).

**A flipped point is consumed where a chain first takes it.** A unit cycle's
same-span completions make the chart CYCLIC (`a ::= b | "x"` / `b ::= a | "y"`),
and a pin that re-applied at its own key would name no finite derivation — the
pinned build walked `a → b → a` forever. Consumed (`splits.leftmost_chain`
spends the pins on the chain it chose; `FastTree` copies the caller's map), a
pin names the one-lap unroll, exactly the alternative whose value answers the
question. A key a level DAG only passes through keeps its pin: one arm's
handles with one origin share their prefix keys, so an outer handle's splits
can pass a key that only an inner handle's chain takes, and spending the pin
there flipped nothing (`a ::= y z w` / `y ::= a | ""` / `z ::= "" | "x"` /
`w ::= "" | "x"` over "xx" answered without a resolver).
Family 0 needs no guard: the first family recorded for a key can only
reference completions recorded strictly earlier, so the default walk is
acyclic by causality.

**A many-production root is compared at its own end.** Sibling productions
of the start symbol live in other accepting items, which no walk down from
one of them reaches, so `_sibling_roots` reads them off the chart: every
origin-0 start item in the HANDLE's end column (`readout.start_items`, packed
by `start_handles`), never only the whole input's. An island's window runs
past its kept end whenever the island can derive its own continuation, and a
whole-input-only read compared none of its productions there:
`root ::= z ";"` / `z ::= z "a" | p | q | ";"` / `p ::= "a"` / `q ::= "a"`
over `a;` spliced `Q('a')` where Earley refuses.

**An island's refusal belongs to the reading that refuses.** Comparing every
production at the kept end makes an island refuse a span it derives two ways,
but that refusal answers only for a parse that keeps that end. So the
refusal is raised where a reading could keep it, and nowhere else:

- **An end the occurrence cannot go on from is in no parse.** When the
  island's longest completion refuses at an end its continuation rejects —
  the next character, or one of its windows; at the end of the input, the
  EOF sentinel (`islands._goes_on`, the test `_admitted` asks of a
  shorter end) — the refusal is a miss, and among several ends that end is
  dropped. `root ::= [a;]+ x* | y+` / `x ::= [a;]* | y [ab]*` /
  `y ::= [ab]? | z+ [ab]*` / `z ::= "a"` over `a;`: the audit's island `y+`
  refused at end 1, where only end of input may follow.
- **An end it can go on from is a reading, and the verdict decides.** A
  refusing end stays one of the island's ends (`IslandEnds.refused`), read
  with no value of its own; `Verdicts._kept_end` raises its refusal only if
  the decider keeps that end. `root ::= x? "ab"` / `x ::= z?` /
  `z ::= [a;]+ | x x+` over `aab`: `x` refuses at end 2, which its
  over-approximate continuation admits but the parse cannot go on from, so
  the verdict keeps end 1. Inside a live-set reading a refused end keeps the
  undecidable fork, and so does a kept end that built nothing beside a
  refused one: a reading with no value could rank, or merge, as a model.

**The forest already records where to look.** A key packing more than one family
IS an ambiguity point (Scott 2008), so the question is answered by a walk rather
than by enumerating derivations and hoping the interesting one comes early. One
flip per point suffices: a fold is compositional, so if no single alternative
changes the value, no combination does — linear in ambiguity points where
enumerating derivations is exponential in them.

**A many-production root is not an ambiguity point.** Its sibling productions
live in other accepting *items*, so `s ::= s s | "a"` over `"aaa"` reads
unambiguous to a walk that only follows links. Checked separately.

---

## A directive is not a privilege of surfaces with a line comment

`@start` and `@non-semantic` are read from source comments before the parser
runs. The scan used to take the flavour's `line_comment`, and ISO EBNF has only
`(* *)` block comments — so directive parsing was disabled for every EBNF
grammar, and a mechanism GBNF and ABNF could express, EBNF structurally could
not. That is a privileged formulation.

It was not academic. `json.ebnf` could not mark `ws` structural, so `ws` stayed
semantic, the stop-set analysis correctly refused to resolve it predictively and
compiled it as a fail-island, and since `json-text` references `ws` as its first
item, EVERY parse escaped to Earley at position 0. The same language as
`json.gbnf`, which compiles 126 clones and no islands.

A flavour now declares whichever comment form it has — `line_comment` or
`block_comment` — and the scanner reads directives from either. All three JSON
formulations now compile to byte-identical clone tables.

**The directives are also an argument**, not only a source comment: `Directives`
overrides what the grammar says, and keys the compile memo, because one source
compiled two ways must not hand back the first. `Vocabulary` bundles
`tokenizer` + `registry`, which were never two channels — they compose over a
default `unicode` before anything reads a terminal.

---

## The compiled artefact's four rulings

**The target is inferred, never a flag.** `classes` / `ir` / `plain` are one
projection over one symbol table, decided by the codomain of the reduction that
produced the value. A `target=` parameter would be a channel beside a real one:
the caller already chose, by choosing a product, and asking again invites the
two answers to disagree. The rule generalises — if a flag appears in the
projection, a wrong turn has been taken.

**The `.pyc` is written at export.** `UNCHECKED_HASH` makes byte-compiled output
outrank its source unconditionally, which is what buys the fast import. Its
price is that whoever writes the `.py` must write the `.pyc`: leaving it to the
first importer is how a reader silently gets yesterday's value. The same rule
orders the two files on disk — the stale cache is dropped before the new source
lands, and the fresh cache after, so no crash window leaves them disagreeing.

**`src/` carries no regex engine.** Field naming, name mangling and every other
text transform in the compile path are written as explicit character walks. A
regex is a second, opaque grammar engine living inside a grammar engine: the
one thing this codebase should never need to reach for is a different notation
for "what does this text mean". A static check enforces the absence, and it is a
floor — it catches an import, not a rewrite of one under another name.

**Record sharing is keyed on identity, plus equal-and-immutable.** Two nodes
share a record when the source shared the object, OR when they are equal and not
in-place mutable. Not identity alone: value-sharing is what keeps the tables
small. Not equality alone: that would merge two lists a caller intends to mutate
apart. The memo carries a **keepalive** with each key, because a memo key is
valid only while something holds the object — synthesized children are freed as
their frame pops, and their ids get handed straight back to different objects.

---

## 2026-07-31 — Structured-gate licences are selection-side: the semantic flag gates attribution, not recognition

**Decision:** the P3/P5 structured gate family (scan / probe / arm escape)
derives its run-forming noise roots from the ``semantic`` flag as before,
but falls back to a flag-independent derivation (``run_roots`` — any rule
referenced with a nullable quantifier) when the flag yields nothing; the
P5 header match (``ref(R) noise* lit(L)``) likewise accepts a SEMANTIC
middle rule on a second pass, strict pass first. The value-attribution
licences (``_match_gate`` and its noise↔noise clauses) keep the strict
flag — an over-take there re-splits value content.

**Why:** a self-emitted meta grammar declares no ``@non-semantic`` rules —
its noise is semantic on purpose (round-trip keeps exact spacing) — so
every noise-aware licence silently vanished for the whole formulation and
its decision points fell to attempts and islands (correct-by-fallback,
never predictive). But scan/probe gates are recognition-only: the winner
re-parses its own noise, so the flag's job (who owns the chars in the
MODEL) is simply not in question at selection time. With the fallback, the
GBNF meta grammar's loop boundaries license the P5 rulename-probe gate
(the ``rulename n* "::="`` header refutes the take reading) and the
empty-first-arm alternation (``ws ::= | " " ...``) licenses the arm
escape — all decided on the compiled scanner hot path.

**What it bought, measured:** gbnf-meta from refused to 5.2 µs/char
(0.08× Earley); abnf-meta 8.1 → 6.0 (0.10×); every bench row at
0.05–0.10× Earley; raw parity 194 checked / 0 divergent, PDA fallbacks
11 → 6. Directive-carrying grammars are unchanged by construction: the
fallback fires only when the strict derivation is empty, and the strict
header pass wins whenever it is unique.

**The rejected alternative:** deciding these boundaries at runtime
(bounded frontier simulation over the upcoming text, probe backtracking).
It reached correctness but cost 35–65 µs/char on the meta rows —
re-deriving at every boundary what the compile can bake once. Runtime
search is a slower Earley; the gate artifact is the PDA's way.

## 2026-07-31 — The attempt gate: ordered trying is the third answer beyond demotion and islanding

**Decision:** a decision point the k-window cannot settle and left recursion
does not forbid may be classified `attempts` (analysis `Taxonomy.attempts`,
`AttemptSpec.order` with nullable arms last) instead of islanding: the runtime
tries the arms in order as self-contained sub-runs and commits the first
success — after an **audit** of the remaining admitted arms. A second success
on the same span with a different value raises `PdaFail` — the gated engine
then refuses iff the ambiguity is real — and one with the same value lets the
winner stand. An arm whose greedy run overshoots the winner is asked whether it
also derives the winner's span (`_spanned`); there too only another value is
the question. The same value is the winner's reading again: a nullable arm is
both an admitted entry and the rule's default, and audited as the default it
re-derives the winner's empty span (a fuzz grammar's `x ::= … | z*`, whose 128
texts declined). One on a different span whose next character the rule's soft
FOLLOW accepts is a carving the decider ranks against the winner (*"An
attempt's arms that end apart are ranked by the decider"* below). Licensed optional loops run the same way per iteration
(`GATE_ATTEMPT`): a failing iteration closes the loop instead of failing the
arm, and a boundary where taking AND stopping are both viable is resolved by
comparing the VALUES the two sides build (`same_value`, exactly the forest
gate's question) — equal is a benign split, one side dead forces the other,
different values raise `ProbeFork`. That comparison is reached by CONVERGENCE
rather than by running both sides to end-of-input; see *"A both-viable boundary
is settled by convergence"* below.

**The choices this rests on:**

- **Sub-runs are watermarked, not severed.** An attempt runs ON TOP of the
  live stack (`_drive(floor)`); nested viability walks and probes see the true
  continuation. A severed fresh stack mis-resolves any fork whose alternative
  lives in an enclosing frame.
- **A boundary inside a reading splits it.** Nothing inside a live set's
  reading guesses: a both-viable boundary there replaces the reading by one
  child per way, and the set prunes, merges and ranks them (*"A both-viable
  boundary is settled by a live set of its readings"*). Before that, a boundary
  whose stop side the TEXT refutes needs no split at all:
  `matchers.stop_side_dead` reads the stop side's continuation against the
  text — literals and once-only classes matched, optional ones both ways, the
  walk undecided at anything wider — and a dead stop side makes taking forced.
  Only where the run's text and root are the document's (`RunScope.whole`):
  never in a delegate's window or over a truncated text.
- **No memoization.** A sub-run's outcome depends on the enclosing
  continuation, so `(clone, pos)` is not a sound packrat key — and the memo
  measured zero hits before removal. The prototype's memoized numbers priced
  recognition without model building or the value-ambiguity invariant.
- **Attempt clones are canonical.** Every reference to an attemptable rule
  redirects to one clone compiled at the analysis' hard FOLLOW
  (`_spec_ruleref`); per-call-site clones fragmented the table ~60% for
  nothing.
- **Optimizer licences exclude gated clones — except dispatch conversion.**
  `OP_VSTR` inlining and leaf marking require `attempt`/`kwin`/`pn`/`struct`
  to be absent: `select_arm` reads plain selectors, which gated clones leave
  empty, and inlining one mis-parses (the abnf `defined` regression).
  **Dispatch conversion does not**, because it does not read `selectors` to
  decide — it asks whether every arm is a single unit reference, which is a
  question about what the alternation BUILDS, not about how it chooses. A
  `kwin`/`pn` clone qualifying on those terms converts and keeps its
  selection, its targets rebuilt into it; `attempt` and `struct` still refuse,
  since both make a decision that must precede any dispatch.
- **A dispatch clone's targets sit where its selection does.** Lead-char:
  `selectors`. Window or post-noise peek: the selection itself, with
  `selectors` empty. Every consumer enumerating a dispatch clone's outgoing
  edges must read whichever holds them — one reading `selectors` alone sees a
  wide clone's default and would licence targets it never examined.
- **`ProbeFork` is a `PdaFail` subtype meaning UNDECIDABLE, not failed** — an
  arm miss must not swallow it, or a later arm commits what the gated engine
  may refuse. Public soundness is unchanged: `parse_model` falls back on any
  `PdaFail` to gated Earley.
- **An island's refusal inside an attempt forks; a refusing build misses.**
  An island refuses a span that derives two ways meaning different things
  with `IslandRefusal`, an `UnsupportedConstructError`. On the plain path that
  is the document's refusal. An attempted arm or iteration, or a live set's
  reading, that meets it raises `ProbeFork` from it, and the document declines
  to gated Earley, which refuses it. A build that refuses the values it was
  handed raises its own `LexicError`: the arm's or the reading's miss inside an
  attempt, and the document's refusal on the plain path. It is never a
  decline: the gated engine's fold need not refuse what the predictive one
  did, so declining a refusal can turn it into a model.

## 2026-07-29 — The island seam declares cross-span uncertainty instead of longest-matching through it

**Decision:** after `island_parse` picks the longest completion end `E`, any
other origin-0 completion end `E' < E` whose next character the island's
continuation accepts raises `PdaFail`. The continuation evidence is the
analysis' soft FOLLOW of the island rule, carried as
`PdaTables.island_follow` (whose key set IS the island set; `islands` is a
derived property) and threaded per reference via `IslandPolicy.follow`.
`follow=None` (a caller without analysis — the direct-call test seam) keeps
plain longest-match; every runtime route passes the real set.

**Why:** longest-match is only a DEFINED answer while no shorter completion
could also compose. A cross-span arm choice (`item ::= "a" | "ab"` then
`tail ::= "bc" | "c"` over `abc`) never shows the same-span gate one span
with two meanings — the PDA answered what gated Earley refuses, a public
invariant breach. `parse_model` falls back on `PdaFail` to **gated**
`earley_model`, so bailing is fully correct: the fallback refuses iff the
ambiguity is real. Soundness of the candidate set is the edge-liveness
window predicate (no completion reachable beyond `E`); soundness of the
check is FOLLOW ⊇ any one site's continuation — every error is a spurious
bail, never a wrong commit.

**The accepted cost:** k=1 FOLLOW over-approximates. vyx's benchmark corpus
trips it at the first island (`template-def`, ends 9/30, a space genuinely
in rule-level FOLLOW), so the vyx PDA route bails and the row runs gated
Earley until the ordered-attempt gate lands — correctness now, the speed
returns with the attempt design, which SEES each cross-span point and can
try the alternative composition instead of guessing from one character.
With the bail, vyx holds raw parity (0/194 divergent; row added for real —
its old "exclusion" subtracted a stem that was never in the list).

## 2026-09-23 — An island's end is judged two characters deep, and only against sites that can meet it

**Decision:** the two-ends check (`islands._unsettled_end`) refuses a shorter
completion only if the continuation admits it TWO characters deep, and only
counts continuations from reference sites that can stand at the same document
position. `IslandContinuations` computes both on the document grammar.
`windows(name, site)` is FIRST-2 of each site's arm rest, END-extended by its
rule's FOLLOW-2, with the next occurrence's windows grown to a fixpoint where
the reference repeats. `follow(name, site)` and `windows(name, site)` union
only sites whose position intervals meet (`site_positions`: the start rule at
0, a reference at its rule's start plus its prefix's span, the hull over every
path). A delegate's analysis never narrows: its window rebases positions.

**Why:** the one-character, all-sites test refused ends no continuation could
take, sending whole documents to Earley. abnf-meta's ` ` was followed by `/`,
which begins no continuation. gbnf-meta's `#` came only from a site that
follows a whole rule, never the document's first position. Both remain over-
approximations, so a refusal still happens whenever some continuation could
compose. The windows had one bug on the way: extending the next occurrence by
the RULE's FOLLOW instead of the arm's rest dropped `;a` in
`sec ::= stmt+ end`, and the random differential caught a wrong model from it.
Both fixpoints (`rule_spans`, `site_positions`) run until nothing moves and
update monotonically: a fixed round count left a widened `inf` unpropagated,
and a high end recomputed from not-yet-widened arms oscillated. A reference
inside an inline group is a site too, followed by what follows its groups.

**Scope:** vyx's `envelope` refusal survives to four characters. It is genuine,
and item 36's route owns it.

## 2026-09-23 — What follows an island is what follows ONE occurrence of it

**Decision:** `IslandContinuations.follow` adds the island's own FIRST at every
reference site where the reference can repeat (`sec+`, `sec{2,3}`).

**Why:** the set is what `_unsettled_end` asks when deciding whether a shorter
completion could compose with the caller. `cont_at` gives what follows the
reference ITEM as a whole, so for `doc ::= sec+` it said only end-of-input. A
shorter `sec` that another `sec` would continue is a second carving of `doc`,
and longest-match settled it unchecked: `;!;;;!` came back as two sections
where Earley builds three. The next occurrence is a different node, so it is
not the island continuing itself, which is what the rule's own arms are
excluded for. A reference inside a repeated GROUP needs nothing: the group
arrives hoisted, and its rule's FOLLOW already carries the loopback.

**Cost:** an island that can spell its own first character no longer has an
exact window at a repeating site. The first continuation character no longer
bounds it, so the window climbs. Of the benches and ground truth, only
backtrack's `stmt` goes from exact to climbing; c.gbnf's four sites were
already climbing. Answers are unchanged on both.

## 2026-09-23 — A delegate stands for its rule only if the rule has one end

**Decision:** an island-interior rule is delegated only if no rule in its
reachable interior picks an EXTENT by policy. That covers a stop-set exit, a
greedy loop split, and a split-greedy licence. The analysis declares these as `Taxonomy.policy_ends`, flagged where the
decision is made (`Notes.picks_extent`), never read back from note text, and
`is_delegable` refuses a reachable member.

**Why:** a delegate injects ONE completion into the island's chart, at the end
its PDA run reaches, and skips the rule's own seeding. Being conflict-free
gives one derivation per end, not one end. A policy-picked exit can stop where
another end is also followable: `term ::= [a-z]+` under `op ::= "and"` stops
at the first `a`. The whole-word end then never reaches the chart, the arm
choice it belonged to vanishes, and the island returned `a and b` for `aandb`,
which Earley refuses. Exact-lookahead demotions (k-window, noise-skip,
FOLLOW-window, structured-noise) decide from the text, so the rule keeps one
followable end and still delegates.

**Cost:** vyx loses `nl-escape` and `nl-force` as delegates in each of its 25
islands. No other bench or ground-truth grammar loses one.

## 2026-10-28 — The left-recursion fold takes several recursive arms

**Decision:** `A ::= A β1 | A β2 | … | γ` folds over every recursive arm, each
iteration built through the arm it took, by that arm's own routine. The boundary
proof (`leftrec.shape.settled`) already makes one character choose between the
arms: two βs whose FIRST sets meet put their alphabets into the pieces' EXTEND
(`extend.lengthen.arms_extension`), which then meets the βs' FIRST.

**How the arm is known:** the rewritten rule is `(γ)(β1 | β2 …)*`, and each
iteration of the step group runs one of its arms. The step group is baked
`BUILD_FOLD` with `n_items` −1 (`bake.product._bake_fold_arms`), so it keeps its
own captures and completes as a `flatten.FoldIteration`: that arm's build and its
per-item values, through `flatten.FoldArms`, a record mapping each arm to its
`FoldStep` (a worker's private table copy rebuilds a record; a `partial` it
refuses). The folded
clone (`n_items` 0) folds those records left-nested (`execution._folded_arms`).
A flat sink could not say which arm an iteration took — two arms can capture the
same number of values of the same kinds — so the record carries it.

**Why one character matters:** with disjoint FIRSTs the step group's arms lower
to plain selectors in authored order, which is how a FlatArm maps back to its
recursive arm. Overlapping βs would be windowed or tried by attempt, and
reordered; such a rule is refused by the boundary proof and islands, and the bake
raises `EngineInvariantError` if the proof and the compiler ever disagree.

**What does not change:** a fold over ONE recursive arm keeps the flat sink, the
width cut and the count path — no record per iteration on the rows that fold one
arm (dense-earley, arithmetic). No mode, opcode or FlatClone slot is added: the
step group reuses `BUILD_FOLD`, whose completion branch already exists.

**The bench:** `start-fallback`, `interior-exact` and `interior-climb` keep their
grammars, corpora and every competitor seat, and now fold; they price this. The
engine routes they witnessed move to `relay-fallback`, `relay-exact` and
`relay-climb` — the same languages, left-recursive through a relay rule the fold
does not read through. ANTLR rewrites direct left recursion only, so the relay
rows carry no ANTLR seat; PEG and pyparsing fail them as they fail the direct
rows.

## 2026-10-28 — An island climbs on one chart

**Decision:** an island whose width no continuation proves climbs by growing one
chart, `resume.WindowKernel`, rather than re-parsing the same characters at every
width. The window opens at `ISLAND_WINDOW` and doubles while the chart reaches
past its stop. Each width drives only the columns it adds.

**Why:** the climb re-parsed its prefix at every width. On interior-climb that
was 6,242 characters scanned per parse against the 2,404 the island holds, and
the four discarded windows were a quarter of the PDA seat's parse, which lost to
the Earley seat it islands into.

**Why growing equals re-parsing:** a window's chart is exactly the one a wider
window builds over the same columns, so a growth is a continuation, not a
repair.

- **No rollback, so the families stay.** `ResumableKernel.extend` refuses SPPF
  families because a rollback cannot truncate them. A window only grows, so
  nothing is ever truncated, and every family recorded stays true of the wider
  window.
- **The stop column is closed as an interior one.** Its seeds are gated on the
  document's next character, not on the empty slice of an input end, so the
  column the next width scans from is already the one a wider window closes.
  There is nothing to re-open.
- **A scan near the stop reads past it.** The window's text carries the longest
  literal's reach beyond the stop, so no literal is cut short there.
- **A delegate reads the document.** Its sub-run decides its own extent whatever
  the width, and its completion is filed where it lands, past the stop too.
- **What lands past the stop is held aside** while the window stands, so between
  widths every reader sees a parse of the window's text: the text ends at the
  stop, and no column past it is in sight.
- **No run terminal can occur.** A run's maximal munch depends on input past any
  stop, but island tables are compiled plain (`PdaTables._island_miss` →
  `compile_tables`; only the tree route collapses runs). The window refuses
  run-collapsed tables loudly rather than handle a case that cannot arise.

**When it grows:** the chart reaches past the stop when something landed beyond
it, or an item at the stop faces a terminal the next character starts. That is
exact where the edge-zone test below was conservative: it read a zone of columns
short of an input end, because a cut literal filed nothing. Some islands stop a
width sooner.

**What moved:** over the parsing, parity, token and adversarial suites, 10,559
island parses answer the same end and value. Four carry a delegated leaf where
the re-run walked the chart: a delegate that needed lookahead past its window
declined there and now reads it.

**Pinned:** every climb the suites drive, regrown width by width, equals a window
opened at its final width — columns, families and delegated completions, in
order (`test_island_windows`), with a delegate whose word lands past the first
stop. Every roster island's tables are plain.

## 2026-07-29 — Island window growth: chart liveness at the edge zone, not a completion-column probe

**Superseded** by the entry above: the window grows on one chart and reads
liveness past its stop, so `_may_extend` and the edge zone are gone.

**Decision:** `island_parse` grows its doubling window iff the windowed chart
has an item filed in the edge zone — the last `max(terms.lens)` columns
(`_may_extend` in `pda/runtime/islands.py`). The three old signals (no
completion yet; completion touches the edge; `can_extend_at` at the completion
column) are deleted, along with `can_extend_at` itself.

**Why it is sound:** the island's run scans the whole window, so
every completion inside it is already known — more input can only add a
completion that consumes past the edge, and any derivation doing so leaves
visible evidence: a scanner filed at the edge column, or a multi-char literal
the window cut, whose scanner files nothing but sits at most the longest
literal short of the edge (hence the zone, not the single column). Runs cut by
the window land ON the edge; a declined delegate falls through to normal
seeding, so its continuations are ordinary items.

**Why the old probe was wrong twice.** Divergent: probing the completion
column re-answers identically at every window size (columns are a function of
the text prefix), so one persistent scanner — vyx's line interiors — grew the
window to the end of the input, re-parsing from scratch each time (~37× the
corpus through `island_run` on the vyx benchmark; the "anomaly" of the PDA
measuring slower than Earley there). Unsound: a multi-char literal can jump
the probed column without filing an item in it, so the probe answered "don't
grow" while a longer completion was reachable — a truncated longest match
spliced as the answer (`test_island_parse_grows_past_a_window_cut_multi_char_literal`
pins the shape).

**Impact:** `island_run` returns `(kern, completion | None)` — the kernel is
the predicate's evidence even on a miss, and a dead-chart no-match now fails
fast instead of growing to the end of the input first. `island_value`'s
fold-refusal reroute stays as the last line of defence.

## 2026-07-21 — Micro-perf floor: in-process A/B only; model count, not per-model cost, bounds the win

**Finding:** the only trustworthy way to measure a parse-engine change below roughly 15% is an **in-process, interleaved A/B** — baseline and candidate run in the same warm process, order randomized per sample, best-of-N reported. Cross-process comparisons (including git-stash-based before/after) and `cProfile` self-time both mislead at this scale: cross-process runs showed an apparent 6–11% win that vanished (and in one case reversed) under in-process A/B, because cold-start and allocator noise dominate a delta that small; `cProfile`'s per-call overhead inflates exactly the highest-call-count helper functions, misdirecting effort toward code that isn't the real steady-state bottleneck.

**Corollary — the parse-time floor is model count, not construction cost.** Runtime micro-optimization of the trusted PDA instance-build path (per-parse interning, call-site fast paths) stacks to roughly 10–12% cumulative before diminishing. The dominant remaining cost is *how many* model objects a parse builds, not the cost of building each one: a typical instance parse builds on the order of 1.5 models per input character, and most of that is one leaf model per character inside a quantified single-charclass run (whitespace, unescaped string content). Reaching substantially further requires collapsing a maximal single-charclass run into one span model instead of one model per character — which changes the generated model API (a `list[Char]`-shaped field becomes a `str`-shaped field), needs matching support in the analysis and clone-compiler layers, and has to account for escape-run heterogeneity (a string containing `\`-escapes is a span/escape/span sequence, not one clean span). Not yet built.

**Why it matters:** any future claim of a double-digit-percent parse-engine speedup should be treated as unproven until re-measured with an in-process interleaved harness; a structural (model-count) change is the only lever known to reach a 30%+ win.

---

## 2026-07-20 — FOLLOW-k arm gates: bounded lookahead windows, not a single FOLLOW char

**Decision:** where a nullable-greedy alternation's escape arm and body arm can't be told apart by each arm's single-character FOLLOW set, the PDA analysis computes a bounded `FOLLOW_k` window (k ≤ 3: a tuple of per-position character sets, EOF/END-tagged, lazily fixpointed only for rules that actually hit this branch) instead of demoting the decision to the Earley completion. The mechanism generalizes the existing single-CharSet `extend_follow` to windows (a single CharSet is the k=1 special case — one code path, not two).

**Why:** the GBNF charclass range-tail choice (does `-` start a range, or is it a literal dash right before the closing `]`?) is exactly this shape — the character that actually disambiguates is one position past the dash, not the dash itself, so a k=1 FOLLOW set can't separate the arms and every hit fell back to a full Earley completion. Reshaping the charclass grammar to route this choice through one empty-arm rule made it a single, analyzable decision point instead of two duplicated concrete-vs-negated rule pairs.

**Impact:** GBNF self-grammar-text parsing, which regressed to superlinear scaling from this one un-gated decision, returns to flat µs/char. The generalization from single FOLLOW to `FOLLOW_k` windows is additive — every previously-gated decision keeps its k=1 gate unchanged; only decisions that previously had no gate at all pick up a new one.

---

## 2026-07-20 — Shared fold idioms as IR bodies, except the absent-tail fill (`IrNone` is a legal value, not just an absence marker)

**Decision:** three fold idioms were duplicated across two hand-authored micro-grammars (the IR-constructor notation and the generated-module self-grammar): first+rest list collection, integer decoding, and filling an omitted trailing optional. The first two were single-homed as pure IR algebra bodies in a shared module and now drive both grammars. The third — filling an omitted optional — stays a small keyword-constructing procedural body, duplicated once, rather than becoming a fourth shared IR body.

**Why:** the naive shared form ("an omitted optional argument becomes `IrNone`") is lossy: `IrNone` is also a value an author can pass *explicitly* in this notation (constructing `IrQuantifier(0, IrNone)` for an open-ended upper bound is legitimate, valid notation), so a generic fill-with-`IrNone` body can't distinguish "the caller wrote `IrNone`" from "the trailing argument was absent" — collapsing the two would silently change what a round-trip reconstructs.

**Impact:** the shared module hosts the two idioms that are genuinely representable as pure IR bodies, plus a named-callable escape hatch for surface-specific procedural logic; the absent-tail idiom is duplicated exactly once instead of copied per call site, and `IrQuantifier(0, IrNone)` continues to round-trip correctly.

---

## 2026-07-11 — Reduction bodies are pure IR algebra; type-branching pipes into an `IrTypeMap` (Task 6.5)

**Decision (user ruling, hard):** flavour reduction bodies contain **zero Python functions**. A left-factored rule whose fold must branch on *what the tail matched* does it in the algebra: the tail rules reduce to type-distinct markers (a decoded `IrInt`, `IrNone`, an `IrChr`, a joined `IrStr`, or a sentinel like `_Q_MIRROR = IrStr("=")` — data, not code), and the parent's body is `IrPipe(IrArg(i), IrTypeMap(IrAction(<type>, <branch>), …))` — `IrPipe` rebinds the focus to the marker, `IrTypeMap` dispatches on its concrete type, and the argument channel rides through so branches still read the shared leading run (`IrThis()` is the marker itself, `IrArg(0)` the lead). An `IrLambda(def …)` in a grammar module is a review-blocking offence — **with no legacy exemption** (user escalation, same day): the HEAD-era handlers were purged in the same landing. Emit-side spelling went to its architectural homes — the class-point escape cascade and quoted-form spellability are now generic `EscapeCodec` algorithms (`encode_point`/`spellable`, ir/escapes.py) over per-flavour ClassVar *data* (`CLASS_SHORT`/`CLASS_META`/`QUOTE_SAFE`), reached from the actions via the dispatcher-codec leaves `IrEscapePoint`/`IrSpellable` (ir/flavour.py, the `IrEscape` pattern); the `=/` rule merge became the generic `IrMerge` action node; and the algebra gained the generic fillers `IrRadix` (emit-side inverse of `IrUnradix`), `IrOrd` (inverse of `IrGlyph`), `IrLen`, and `IrEach` (the variadic sibling of `IrAt`). Emit output byte-parity (22 artefacts: both self-emits + all GT canonical emits under both flavours) pinned the purge as observably free.

**Why:** grammar modules are data (the flavour = metadata + grammar + reducer + emit actions ruling). A Python `isinstance` ladder hides fold semantics from every IR consumer (no walk, no rebuild, no repr-as-codegen), silently swaps error typing (`int()` `ValueError` vs `IrUnradix`'s `UnsupportedConstructError`), and erodes the self-hosting endgame (an auto-generated flavour module cannot contain hand-written procedures). Task 6.5's six lambda folds were all expressible: `IrTypeMap`-over-a-piped-marker was sufficient for every branch shape (`q-counted`, `repeat-num`, `num-x/d/b`).

**Corollary — channel flattening comes from the grammar, not the fold.** Where a fold seems to need per-element mapping or arg slicing (ABNF `cvbody`: leading chars become *items* only when an alpha follows), restructure the *authored grammar* instead: an **inline group** desugars (`normalize`) to a synthetic rule whose parts **splice flat** into the parent's channel — the same machinery every quantified ref already rides — so `cvnac* (cvalpha cvany*)?` hands `cvbody` lead chars and case items in one flat channel, `IrArg(-1)`'s type picks the branch, and `IrSequence`'s authoring coercion (bare `IrLiteral` atoms lift to `IrItem`s) rebuilds the per-char expansion byte-identically. First inline group in an authored self-grammar; the reduce path treats it exactly like the quantifier synthetics it has always spliced.

**Impact:** `gbnf.py`/`abnf.py` reductions are def-free; `IrThis` joined both import blocks; `cvbody-tail` never existed in the landed shape. GT `parse_grammar` output byte-identical to pre-task HEAD (oracle-verified), so the decision cost nothing observable.

---

## 2026-07-11 — P6/P3 noise levers: attribution over hardcoding; peeks are fail-soft (Task 6.4)

**Decision 1 — the P6 licence carries a third clause.** SIM_60's pinned two-clause condition (`hard_follow ∩ FIRST = ∅` ∧ `gap ⊆ FIRST`) is sufficient for json but unsound in general: it would license a non-semantic loop eating into a *semantic* optional follower (`root ::= x "ab"?`, `x ::= [a-c]*` noise — `semantic_dump` changes). The plan's own risk note demands precision, so the licence adds `gap ∩ sem_follow(rule) = ∅`, where `sem_follow` is a FOLLOW fixpoint over *semantically-attributable* chars only (`pda/noise.py`): terminals count only inside semantic rules; a ref to a non-semantic rule contributes nothing (its subtree is excluded from `semantic_dump` wholesale, so chars stolen from it are noise↔noise by construction); a ref to a semantic rule contributes its *decomposition*, not its noise-polluted raw FIRST. This reproduces the SIM's json justification ("ws is the sole whitespace-leading rule") without hardcoding it. The greedy licence (`noise_greedy_licensed`, through `noise_split_safe`) carries a fourth: no eatable char may start a follower that cannot give it back — the same fixpoints under a *rigid* attribution, where every terminal counts and an optional or repeated single-character class counts nothing, since the run it is shortens. Without it a noise run eats the first character of a required noise token (`ws ::= [ \n]*` before `sep ::= "\n" "-"`), and a reading that dies of it is pruned as certain. The exact-match gate (`_match_gate`) keeps the semantic clause and adds a follower check (`exact_against_follower`): it takes another iteration wherever a complete unit matches, so it takes the follower F's text where a complete unit is the whole of, or a proper prefix of, an F string (`ws ::= " " | cl` before `nl ::= cl`; `ws ::= " " | cm` before `nl ::= cm "\n"`), or runs on past a shorter complete unit into one (`[ ]+` before `" " "\n"`), the exact, local form of EXTEND. F ends at its first item that is required and cannot vanish; where the arm runs out first it reads on into what follows the rule at its reference sites (`RunIndex.rests`, built only when a walk needs it), past an inline group into one character of its FOLLOW and then anything, and past an end of the input into nothing. `extend/prefix.py` decides it as one walk over Thompson NFAs of both sides, built only as far as the walk goes, with `Σ*` where a reference recurs on its path, so it errs only toward refusing; a unit's side is built once per analysis (`Follows.spelled`) with its lead characters, and a follower starting with none is answered unbuilt. A refused loop falls to the attempt licence, and the attempt verdict settles take against stop; that landing is pinned, not structural. abnf-meta's `c-wsp ::= WSP | c-nl WSP` before `c-nl` keeps its gate. The reverse case, an F string that is a proper prefix of a unit running on into what follows F, is not read.

**Decision 2 — W is grammar-derived, not per-flavour.** The P3 skippable alphabet is ⋃FIRST over **nullable** non-semantic rules: nullability is what separates a noise *run* (ws, filler) from a required-but-dropped token marker (dquote, defined) — exactly the ⚠ 6.0 constraint, with W itself derived. Gives json whitespace, ABNF ws+`;`, GBNF ws+`#` (matching the SIM's hand-pinned sets).

**Decision 3 — the P3 peek is non-consuming, hence fail-soft by construction.** The runtime skips the maximal W run only to *look*; the winning arm/iteration re-parses its noise from the original position. A wrong pick can therefore only fail-then-fallback, never silently mis-build — so the analysis separability conditions are a *determinism* (zero-fallback perf) guarantee, and mixed-terminal poisoning / end-open bailing in `ResidualFirst` err conservative without soundness pressure. Corollary: comment-bearing noise (GBNF `#…`, ABNF `;…`) poisons the char-set residual FIRST (the skip could land inside a comment body), so the GBNF/ABNF spine's P3 decisions stay islands until the folding-aware structured scanner lands with P5 (which needs it regardless). The loop gate reads both sides alike: the take as one more iteration's residual FIRST, the exit as the rest of the arm's own, so a required W character on the exit (`tag? " " content`) is skipped as the runtime skips it, not subtracted away, which left nothing to meet the take. Past the arm's end the exit reads a W-free tail as it stands, a rule body's residual FOLLOW (`residual_follow`, read at the rule's sites through `RunIndex.rests` and solved over the rules above it) where the tail holds W, and nothing inside an inline group, whose tail is one char set. An item is transparent wherever it can derive a W-only string (`ResidualFirst.pure`), not only where its FIRST lies within W: `x ::= "dd" | " "` can be noise, and a walk that closed at it granted a gate whose take parses an iteration and dies later, which fail-soft does not cover. A literal shows its first non-W character, where the skip stops.

**Decision 4 — stored gates are honored in every clone.** The compiler consulted taxonomy gates only under its per-clone hard-cont overlap heuristic; a clone whose hard tail didn't overlap the loop FIRST silently baked a stop-set that ate the soft-only noise run the gate exists to adjudicate (caught live by a `\t`-bearing json input). Rule: a stored gate is the analysis's decision for that node — judged against the rule's soft FOLLOW, which covers every clone — and is read back unconditionally.

**Decision 5 — staging flags die once their lever lands.** `P2_DEMOTION_ENABLED` deleted (user ruling: pre-v1, no legacy); flag-seam tests deleted with their symbol. `DELEGATES_ENABLED` stays until Task 8 — it is the still-standing delegation A/B gate, not a landed lever's leftover.

**Impact:** json island-free (16× vs 6.2 on the instance path: 751→46 ms); `Taxonomy` carries four gate channels; `pda/noise.py` + `test_noise.py` new; `_gate_take`/`_select_gated` shared runtime helpers in `flatten.py`.

---

## 2026-07-11 — P2 gate-spec channel: analysis stores, compiler reads (unified-parse-engine Task 6.3c)

**Decision:** The k-window gates the analysis consults during demotion are **stored on the taxonomy** and read back by the clone compiler — never recomputed. `GrammarAnalysis.taxonomy` (the renamed `_tax` slot, now a public **attribute** — deliberately not a property/method, so the R0904 20-public-method and R0902 7-slot caps are both untouched) is a `Taxonomy` carrying `arm_gates: dict[str, windows-per-arm]` and `loop_gates: dict[int, taken-windows]`.

- **Why option (a) (store) over recompute-in-compiler?** Dual derivation of the same soundness-critical spec is a divergence risk (task63fix F1: the seam previously carried *no* spec — the gates were computed and discarded). Single source of truth; the compiler's only job is alignment.
- **Arm gates keyed by rule name, licensed for rule bodies ONLY.** `arm_conflicts`' `label` for a rule body IS the rule name (`label in self.rules` is the discriminator — bracketed group labels can never collide with rule names). An inline group's arm overlap now stays a **hard note → the rule islands**, which strictly dominates the old part-(b) whole-grammar opt-out (the engine parses one rule instead of everything). Corpus has no such group.
- **Loop gates keyed by `id(IrItem)` — node identity.** Analysis and clone compiler walk the *same* lifted tree (`compile_pda` builds the analysis from the `lifted` it compiles), so the item node is the exact decision identity; label-keying (`rule[idx]`) is ambiguous between a rule arm's item k and a group sub-arm's item k. A conflicting re-store under one id raises (`UnsupportedConstructError` → whole-grammar opt-out) — the shared-node hazard is closed, not assumed away.
- **Specs stored cooked** (`kwindow.windows_of`: END/MORE/UNK tags dropped — the runtime's positionwise consistency test never reads them (task63fix finding 4) — dedup'd, deterministically sorted so specs compare with `!=`).
- **Alignment lives inside `compile_arms`' own enumeration** (`windows[idx]` attached in the same loop that drops empty-FIRST arms) — window↔arm drift is structurally impossible rather than checked after the fact. A FIRST-overlapping alternation reaching the compiler with **no** spec raises — the anti-trap tripwire (F2: an empty gate mis-parses, PdaFail-falls-back, and passes island-move + parity gates while unsound and slower).
- **Verified live:** chess `nonpawn` (loop, k=3) 0.0% fallback + 8.6× faster than the 6.2 island-hit path; `lo>k` EOF-exact arm selection end-to-end; GBNF-self 17→8 / ABNF-self 9→7 island moves exactly per the coverage map.

**Impact:** `Taxonomy` is public (`analysis.__all__`); `KTupleGate`/`ArmSpec.windows` reinstated in `clones.py` as read-side only; LL(2) 2-prefix machinery now lives in `kwindow.py` as free fns (`loop_policy` calls across); `_bake_reduce`/`_reduce_rewrite` live in `reduce_pda.py`. `P2_DEMOTION_ENABLED` defaults **True**; `False` is the A/B seam. See [[architecture]] and log 2026-07-11.

---

## 2026-09-04 — The product ABI replaces the instance fold; §4 rulings

**Decision:** `ModelFold`/`ModelBody`/`RuleFold` (`parsing/fold.py`) are deleted. What a parse runs is a **product program** (`parsing/product/`): authored per-rule operations (`RuleProduct`), lowered once to flat int-coded tables, verified cold at binding (`verify_program` checks the PASS/RECORD/optional/matched-text/field-order relations), and read back as one `RuleRoutine` per rule for BOTH engines — the PDA bakes it into clones, the tree route runs it over the `ParseTree`. Binding (`compile/product/registry.py`'s `register_model` → `ModelExecutable`, memoised in a `ProductRegistry`) is the one moment an authored program becomes executable; the executable is **immutable after verification** (rebinding raises `UnsupportedConstructError`, the defective-artefact error, not the model-field one). A class's fast construction is a structural `ConstructionLicence`, never reflection. Rulings recorded with it: the PDA frame is a typed slotted `Frame` (seven lanes; slot reads beat list subscripts) whose boundary list exists only when the clone's build reads a position (`needs_ends`, which covers `value_str` clones — a value-string model IS its extent); a split parse's worker takes the table replica bound to its THREAD, never to the task's index (`worker_parse`); `cores=AUTO` stays the logical CPU count; the performance gate is paired log ratios against a byte-identical control envelope with NO minimum effect size and no growth for faster/ok rows; the PDA route lane (`RouteLane`, `admission.py`) stays in `src/` unconsumed until its §6 consumer.

**Why:** one program both engines execute removes the privileged model-construction vocabulary the fold was, makes every target a specialisation of the same data, and lets a defect be refused cold with words instead of carried as `source == -1`.

**Impact:** `CompiledGrammar.fold` → `CompiledGrammar.product`; `parse_model(grammar, text, binding)`, `pda_tables(grammar, binding)`, `watch(tables, text, executor)`; new packages `parsing/product/`, `compile/product/`; `pipeline/binding.py` → `pipeline/rulemap.py`, `module/bind.py` → `module/attach.py`; `parsing/lift.py` split out; `stitch/plan.py` split out of `stitch/model.py`. The 2026-07-06 decision below is superseded.

---

## A completion's memo holds each value as it is

**Decision:** the product completion's memo (`parsing/product/tree.py`,
`ResultMemo`) keeps each tree node's completed value as it is, with
`EMPTY_RESULT` standing for a node that completes to no value. `Completed`
wraps only the one result a caller receives, and a ONE capture reads its
slot's value directly, without a one-item list.

**Why:** the memo is filled once per tree node. A `Completed` per node, and a
list per ONE capture, are tracked objects the free-threaded collector counts:
on a 9.6 k-character document they are about 28.8 k wrappers and as many lists,
against a peak of about 230 k tracked objects. That is enough to move a
long-document seat from two collector passes a round to three, which reads as
a wall-clock slowdown with no change in the parse.

## 2026-07-06 — One IR fold type: `ModelFold` + `ModelBody` (unified-parse-engine Task 3) — SUPERSEDED 2026-09-04

**Decision:** The instance fold's authored form is now **one IR-native type**, `ModelFold` (`parsing/fold.py`), whose `bodies` is a per-rule `IrMap[IrRuleRef, ModelBody]` — the *same shape* the grammar-text `Reducer` carries its `reductions` in (a per-rule `IrMap` to `IrSelf` bodies). A `ModelBody(kind, ctor, n_items, fields, fast)` (an `IrNamedTuple`, `_child_attrs=()`) carries the model constructor as an `IrLambda` (`IrNone` for an `alternation`, which has none) plus structural metadata. On construction `ModelFold` **bakes** every body (`ModelBody.bake()`) to the flat-runtime `config: dict[str, RuleFold]` (`.baked`) — the record the PDA clone compiler and the engine-fallback `apply` consume **byte-for-byte unchanged**. `RuleFold`/`FieldFold`/`FastCtor` survive as that lowered/baked representation; `ModelBody.of(rf)` is the inverse lift and `ModelFold.from_config(dict)` the direct-from-baked (lowered) constructor.

- **Why merge `PositionalFold` into `ModelFold` rather than add a wrapper?** The task called for *one* fold type; the old `PositionalFold` was only the runtime executor over `dict[str, RuleFold]`. Absorbing its `apply`/`run_ok` onto `ModelFold` (which reads the same `self.config`) keeps the runtime logic unchanged while making the authored form the IR body-table. `collapsed_fold_tables(grammar, fold)` re-signs to `ModelFold`; nothing else in the engine changes.
- **Why `IrLambda(cls)` for the ctor?** It is the sanctioned procedural escape and `IrLambda(cls).eval IS cls` (free unwrap) — so baking recovers the exact constructor with zero indirection. Proven by `spike_bake.py` (176 rules across all 10 ground truths bake runtime-identically; 0 rules need an arbitrary body).
- **Name reclaimed.** The retired wrapper-rule `ModelFold` (`parsing/models.py`, deleted 2026-07-04) is unrelated; the name is now the one authored instance-fold.
- **Behavior-frozen.** A differential over 600 generated samples × both parse paths (PDA + engine) is byte-identical before/after; no perf loss (the flat clone is unchanged).

**Why:** unify the *authored* fold to an IR body-table so Task 4 can express the `Reducer` as the same per-rule `IrMap`-to-`IrSelf`-body type. The lowered `RuleFold` int-mode contract with the flat clone is deliberately preserved — the change is at the authoring seam, not the runtime.

**Impact:** New public exports `ModelFold`, `ModelBody` (`parsing/fold.py`); `PositionalFold` removed. `compile._fold_config` now returns the `IrMap` body-table; `_build_pda` takes `fold.baked`. See [[public-api]], [[architecture]].

---

## 2026-06-05 — Phase-0a algebra: `IrScalar`/`IrInt`, `IrOp` (no `Cmp` enum), `IrTuple.eval -> IrSelf`

**Decision:** Added the value-aware action algebra, deviating from the plan's prescribed shapes on four points:

1. **`IrScalar(IrLeaf)`** is the value-leaf base; it hosts `eval` *and* the type-aware `__eq__`/`__ne__`/`__hash__`/`__repr__` (consolidated up from `IrStr`). `IrStr(IrScalar, str)` and `IrInt(IrScalar, int)` carry only `_bound`. `IrStr.__new__`/`eval` removed. Added `__ne__` to fix a latent inconsistency (`str`/`int` supply their own `__ne__`, which ignored the leaf-kind check, so `a != b` disagreed with `not (a == b)`).
2. **`IrField.out: type[IrScalar]`** (default `IrStr`), made constructor-callable by a forwarding **`IrScalar.__new__(*args)`** — NOT the plan's `type[IrStr] | type[IrInt]` union (closed-set, forbidden) and NOT generic (a concrete default on a generic `out` is unsound for pyright).
3. **`IrOp(IrStr)`** operator leaf instead of the plan's **`Cmp` enum** (user directive: no Enum). The operator IS its string (`IrOp(">")`); `_OPS` maps it to an `operator` builtin; `eval` applies it to the operands in `nc`. `IrCompare(left, op: IrOp, right)` supplies both operands; `IrAnd` is short-circuit conjunction. A truth value is `IrInt ∈ {0,1}` — no `IrBool`. (User directive: comparison ops are a string-leaf node, never a Python `Enum`.)
4. **`IrTuple.eval` relaxed `-> Self` → `-> IrSelf`** so reducer subclasses (`IrAnd(IrTuple[IrSelf])`) can override `eval` to return `IrInt` — NOT the plan's `IrTuple[T, R]` two-param generic + `cast`. `IrSequence`/`IrAlternation` are untouched.

**Why:** Open classes over closed-set dispatch (no enum, no enumerated leaf union); avoid the plan's heavier generics where a one-line return-type relaxation suffices. All verified empirically (apply→pyright→suite).

**Impact:** `IrCond` now takes `test: IrSelf` (was `field: str`). New public exports: `IrScalar`, `IrInt`, `IrOp`, `IrCompare`, `IrAnd`. Full suite green (593), `pyright src/ tests/` = 0. See [[ir-shapes]].

---

## 2026-06-04 — Primitive-node model (V2): a node IS its payload

**Decision:** Replace the coercion-based node model with one where nodes *are* their payload. Three tiers: str-leaves (`IrLiteral`/`IrCharClass`/`IrRuleRef`) subclass `str` via `IrStr`; variadic collections (`IrSequence`/`IrAlternation`) subclass `tuple` via `IrTuple`; fixed-arity records (`IrItem`/`IrQuantifier`/`IrGroup`/`IrNot`/`IrRule`/`IrAst`) are frozen `IrComposite` dataclasses. Removed: `IrType`, `coerce`, the coercing `*args/**kwargs` `IrNode.__init__`, `_ir_field_types`, `IrStrLeaf`, `IrCollection`/`_items_attr`, and the `_str_name`/`_inner_str`/`__str__` cascade (replaced by `__repr__`-is-codegen). There are **no** `.value`/`.items`/`.arms` accessors — use the node directly.

**Why:** The old `__init__(*args, **kwargs)` masked ~174 pyright errors (standard-mode 0 was a lie). Making nodes their payload eliminates coercion, that init, and the variance that produced those errors. Construction is now honest per-field dataclass `__init__`/`__new__`; whole-tree pyright is genuinely 0.

**Impact:** Every consumer reads leaves as `str` and collections as `tuple`; construction is variadic (`IrSequence(*items)`, `IrAlternation(*arms)`, `IrAst(IrTuple(*rules), start)`). Full suite green (572 tests), `pyright src/ tests/` = 0. See [[ir-shapes]].

---

## 2026-06-04 — Type-aware `IrStr.__eq__`

**Decision:** `IrStr.__eq__` is type-aware against other `IrStr` (distinct leaf kinds never compare equal — `IrLiteral("x") != IrRuleRef("x")`) but falls back to native `str` equality against a plain `str` (`IrLiteral("x") == "x"`). `__hash__` stays native `str.__hash__`.

**Why:** With leaves subclassing `str`, `IrLiteral("x") == IrRuleRef("x")` was `True`, poisoning structural tree equality and hashing (a `@cache` on `has_ruleref` returned stale results because structurally-distinct trees compared equal). The transitivity tension — `leaf == "x"` for both kinds *forces* `IrLiteral("x") == IrRuleRef("x")` — is resolved by making equality type-aware only among `IrStr` while preserving plain-`str` compatibility. Native hash means same-text different-kind leaves collide but compare unequal (eq is the tiebreaker), and leaves still match plain-`str` dict keys.

---

## 2026-06-04 — `IrThis` + lazy `IrReturn` for find-first (no callable)

**Decision:** Added `IrThis` — an identity body whose `eval` returns the dispatched node `n`. `IrReturn` lazy-evaluates its body against `(d, n, nc)` and re-raises the result, defaulting `value=IrThis()` so `IrReturn()` surfaces the matched node. `has_ruleref`'s visitor is pure algebra: `IrAction(IrRuleRef, IrReturn())`.

**Why:** Returning the *found* node from a predicate visitor needs access to `n` at eval time, which a constant `IrReturn(x)` cannot capture. An `IrCallable` raising `IrReturn(n)` was rejected — keep the action table declarative, no procedural escape hatch where algebra suffices. `IrThis` is the declarative "current node" primitive; `IrReturn` evaluating its body composes it cleanly and stays backward-compatible (`IrReturn(IrLiteral("v"))` still returns the literal).

---

## 2026-06-04 — Two type parameters `[Iri, Ir_co]`; `_bound` from the last

**Decision:** Generic nodes/actions carry two PEP 695 parameters `[Iri: IrSelf, Ir_co: …]` — `Iri` the input node type, `Ir_co` the covariant return type. `IrSelf.__init_subclass__` derives `_bound` from the class's **last** own type parameter (i.e. `Ir_co`), not the first.

**Why:** Adding `Iri` first shifted `Ir_co` to second position; the old `params[0]` derivation then resolved `_bound` to `IrSelf` (Iri's bound), breaking `IrField`/`IrConcat`/`IrJoin`/`IrEmitter` (`IrSelf() takes no arguments`, `'IrSelf' has no attribute 'join'`). `Ir_co` is conventionally last (sole param on single-parameter nodes, second in the pair), so taking the last is correct and keeps the existing `_Probe[T: …]` contract test passing.

---

## 2026-06-04 — No `cast`, no suppressions (reaffirmed)

**Decision:** During the V2 port, type errors are fixed at the root — correct annotations, `isinstance` guards that `raise` on the unexpected branch, or constructing the real node. No `cast`, no `# type: ignore`/`# noqa`/`# pylint: disable`. Owner instruction: "absolutely no cast."

**Why:** A `cast` re-hides exactly the variance the V2 model exists to expose. An `isinstance`-guard-then-`raise` documents the invariant and fails loudly if violated; a cast asserts it silently.

---

## 2026-06-04 — Open-set consumer rework deferred

**Decision:** The V2 migration is a mechanical port; IR consumers (`derive`, `codegen`, `parsing`, `generate`) keep their closed-set `isinstance` ladders and `dict[type, …]` tables for now. A **separate** spec/plan will re-home node-intrinsic logic onto the nodes and consumer policy onto open `IrDispatch` tables.

**Why:** Finish the migration green first (the safety net), then refactor — two independently-verifiable passes rather than one giant change. These ladders are legacy, not the target.

---

## 2026-05-28 — P12: IR passes are action tables, not closed subclasses

**Decision:** Every IR pass — transformer, emitter, visitor — is a `tuple[IrAction, ...]` plugged into a single concrete `IrDispatch[Ir_co]` (via `IrVisitor` / `IrTransformer` / `IrEmitter` presets). Passes are **constructed**, not subclassed. New IR types are added by extending the action tuple; no dispatcher subclassing required.

**Why:** Strengthens the original "open classes" rule. A closed pass-subclass forces every consumer to know every node type at subclass-definition time; an action table lets the table grow per-flavour or per-pass without touching the dispatcher. New AST node types ripple through table-builders, not through case statements.

**Impact:** `IrFlavour` IS-AN `IrEmitter`, configured by `actions = <FLAVOUR>_ACTIONS`. Adding a flavour means writing a new action tuple, not a new dispatcher class.

---

## 2026-05-28 — P13: Action bodies AND dispatcher are IR nodes

**Decision:** Both the per-target action body and the dispatcher itself live on the `IrNode` substrate. `IrDispatch[Ir_co]` IS-AN `IrCollection[Ir_co]` whose `_items_attr = "actions"`. Action bodies (`IrField`, `IrCallable`, `IrConcat`, `IrJoin`, etc.) are `IrNode`s with overridden `eval`.

> **Superseded (2026-06-04, V2):** `IrCollection`/`_items_attr` are gone. `IrDispatch[Iri, Ir_co]` is now an `IrComposite` whose `actions` is a plain tuple field (NOT a dispatched child). The "dispatcher and bodies are IR nodes" principle stands; only the base tier changed.

**Why:** Self-describing system. Dispatchers can be walked, rebuilt, printed via the same machinery as any IR tree. No special-case "outside the IR" objects.

**Impact:** The action-algebra modules (`ir/action.py`) and the dispatcher module (`ir/walk.py`) compose freely. `IrTransformer` can rewrite a flavour's action table just like any other IR tree.

---

## 2026-05-28 — P14: Dispatcher is generic in result type with LSP-compatible signature

**Decision:** `IrDispatch[Ir_co: IrSelf]` is generic in the produced type. Every dispatcher method follows the protocol shape `eval(d, n, nc) -> Ir_co` — identical for the dispatcher itself and every action body.

**Why:** A single `(d, n, nc) -> Ir_co` signature lets action bodies invoke `d.eval(d, child, ())` without any cast or shape conversion. Substitutability across the algebra is automatic.

**Impact:** Presets bind `Ir_co`: `IrVisitor` inherits `IrSelf`, `IrTransformer` binds `IrNode`, `IrEmitter` binds `IrLiteral`. `apply(root)` is the friendly entry that seeds `d = self`.

---

## 2026-05-28 — P15: Concrete-first MRO resolution; `IrAction` is a default-override unit

**Decision:** `IrDispatch._resolve(type(n))` walks `type(n).__mro__` left-to-right (concrete-first) and returns the first matching `IrAction`. Memoised per dispatcher instance. Misses fall through to `self.default` wrapped in a synthetic `IrAction`.

**Why:** A more specific `target_type` beats an ancestor without table reordering. Default-override is a single field swap on the preset; no special "default branch" mechanism is needed.

**Impact:** Adding a specialised action for `IrCharClass` doesn't break the generic `IrLeaf` action it inherits from. `default=IrRaise()` (strict) and `default=IrEmit()` (lenient) are interchangeable in one line.

---

## 2026-05-28 — P16: Short-circuit is intrinsic to `IrReturn` via `ReturnSignal`

**Decision:** `IrReturn` mixes `IrLeaf` and a private `ReturnSignal(BaseException)`. `eval` raises `self`; the surrounding `IrDispatch.apply` catches it and surfaces `.value` (or the instance, depending on the bound).

**Why:** Short-circuit needs no protocol participation from every other node. Any nested action can raise `IrReturn` and unwind to the dispatcher. `ReturnSignal` is a `BaseException` subclass so `IrCallable` handlers' `except Exception:` clauses cannot swallow it.

**Impact:** Conditional emission becomes trivial: `IrCond(field, IrReturn(IrStr("")), normal_op)` short-circuits cleanly. The `IrReturn` instance IS-AN `IrNode`, fitting the dispatcher's bound when surfaced.

---

## 2026-05-28 — P17: `IrLiteral` carries dual role (grammar literal + action constant)

**Decision:** `IrLiteral` is used both as a grammar AST leaf (the literal string in a rule body) and as an action-language constant (e.g. `IrConcat(parts=(IrLiteral("("), ...))`). The two are distinguished at eval time by `nc`-marker semantics: lazy `IrChild` puts a dispatched literal through `d.eval` (action body fires); direct calls inside action algebra short-circuit to `self.value`.

**Why:** Refusing to introduce a separate `IrText` constant node keeps the algebra small and uniform. Reusing `IrLiteral` means any constant string in an action body could be the target of an `IrTransformer` rewrite (e.g. "change all parenthesisation").

**Impact:** No `IrText` exists. Constants are just `IrLiteral(value)`. The role disambiguation is implicit in the calling convention, not in the type.

---

## 2026-05-28 — P18: Every IR node is callable

**Decision:** Every node implements `__call__(d, n, nc) -> Ir_co`. The default — inherited from `IrSelf` — is identity (`return self`). Value-producing nodes override. `Ir_co` defaults to `IrSelf`.

**Why:** A unified call shape lets *anything* in the IR be the body of an `IrAction`. The substrate has one protocol; specialisation is opt-in.

**Impact:** `IrAction(target, IrLiteral("x"))` is a valid action body — the dispatcher invokes `IrLiteral("x")(d, n, nc)` and gets `IrLiteral("x")` back. Pure-data nodes need no boilerplate to participate in dispatch.

---

## Vendor formats never enter `ir/`

A tokenizer pipeline was once modelled in `ir/encoding.py` by transliterating
**one vendor's** stages into IR nodes — a hand-implemented GPT-2 regex, its
byte table, and node types named after that vendor's pipeline steps. It got
there the obvious way: the goal was "reference-exact against this vendor",
and copying that vendor's stages is the shortest path to it.

The cost is not cosmetic. The spine then knows one product's answer instead
of the question, so a *different* vocabulary reads as unsupported even when
the concept is identical — and a format's serialization field names start
leaking onto IR nodes.

The rule: `ir/` models what a thing IS (`IrPretoken` — a spec whose `split`
partitions text). A format's own vocabulary lives with the reader for that
format, which `IrPretoken`'s open-set design already anticipates. Reading a
vendor's file is an application of lexic; being one is not.

Corollary for readers: a reader takes the grammar+reducer that parse its
document as **parameters**, so it privileges no formulation. That is what
makes a third-party format reader legitimate inside `src` at all.

---

## 2026-05-08 — Grammar is the ground truth, not the class

**Decision:** Grammar files are canonical. Generated classes are Python representations of a grammar, not sources of truth.

**Why:** The alternative ("class is canonical") biases every design toward "make the class more expressive" and demotes non-GBNF users (the llama.cpp population who come with existing `.gbnf` files). It also breaks cleanly once ABNF or other flavours land — "the class implies a flavour" only works if there's one notation.

**Impact:** `to_grammar(flavour)` is a first-class method on every generated class. `@grammar_rule` decorator (Slice D) produces the same `RuleSpec` shape as codegen-from-file — two authoring paths, one IR.

---

## 2026-05-08 — Parallel-track IR cutover (not in-place migration)

**Decision:** New IrItem-based pipeline built in `new_gbnf/` and future `new_codegen/` alongside the old pipeline. Single cutover commit (Task 18) replaces everything atomically.

**Why:** In-place migration would require every intermediate commit to satisfy both old and new tests simultaneously, creating complex invariant juggling. The parallel track lets each component be built and tested independently; the cutover is a rename + delete.

**Tradeoff:** Temporary code duplication (`new_gbnf/` mirrors parts of `gbnf/`). Acceptable given the cutover is planned and bounded.

---

## 2026-05-08 — Tasks 3 and 5 deleted (no parser wrapper, no adapter for new pipeline)

**Decision:** Deleted `new_gbnf/parser.py` (wrapper around `MetaGrammarParser`) and `new_gbnf/adapter.py` (adapter bridging old registry) from the plan.

**Why:** The new pipeline calls `MetaGrammarParser.for_flavour(GbnfFlavour)` directly. A wrapper would be a thin passthrough with no behaviour of its own. The adapter was needed only because the old `flavours.py` registry exists — once `flavours.py` is deleted at cutover, the adapter concept disappears too.

---

## 2026-05-08 — `_FIELD_BASE` lookup table replacing if/elif chain in `_field_map`

**Decision:** Replaced a 13-branch `if isinstance(atom, X)` chain with a `_FIELD_BASE: dict[type, Callable]` dispatch table.

**Why:** pylint flagged the chain as too many branches. The table is also consistent with `_ATOM_HINT` (already a table) and with the architecture's prescribed dispatch pattern (`BUILDER_BY_ATOM`).

**Contract distinction:** `_ATOM_HINT` always returns `str` (used for naming only); `_FIELD_BASE` returns `str | None` where `None` signals "fall through to Tier-3 positional". This difference is documented in comments and in [[field-naming]].

---

## 2026-05-08 — `CHARCLASS_NAMES` ground truth: 9 entries, `letter` not `alpha`

**Decision:** `[a-zA-Z]` → `"letter"` (not `"alpha"`). 9 entries total; `[a-zA-Z0-9_]` → `"alnum"` (only `_0-9` ordering, not `0-9_`).

**Why:** `letter` is more natural English than `alpha` (which implies "alphabetic" in a more technical sense). `alnum` captures the common identifier char class. The table is intentionally small — any unknown pattern falls back to `_sanitize_pattern`.

**Note:** Both orderings of hex digits (`[0-9a-fA-F]` and `[a-fA-F0-9]`) map to `"hex"` — intentional normalisation.

---

## 2026-04-29 — IrItem shape: quantifier on wrapper, not on leaves

**Decision:** `IrItem(atom, quantifier)` wraps every atom; leaves (`IrLiteral`, `IrCharClass`, `IrRuleRef`) carry no quantifier.

**Why:** In the old shape, quantifiers were fields on `CharClassAtom`, `QuantifiedLiteralAtom`, `RuleRefAtom`. This meant `LiteralAtom` had no quantifier (special case), and adding quantifiers to a new atom type required touching the dataclass. The new shape separates concerns: leaves are pure values, `IrItem` owns repetition.

**Impact:** An unquantified `IrLiteral` is `IrItem(IrLiteral("x"), Quantifier(1,1))`. A quantified literal is `IrItem(IrLiteral("-"), Quantifier(0,1))`. `_field_map` skips only `IrLiteral` with exactly `(1,1)`.

---

## 2026-05-08 — Cutover commitments (CQ #1, #2, #4)

**Decision:** Three named commitments enforced by Tasks 9–17 of the cutover plan.

- **CQ #1 — No `# FIXME` placeholders in emitted Python source.** `_repr_iritem` (in `new_codegen/model_emitter.py`) produces real Python for every IR shape; emitted modules never carry placeholder comments.
- **CQ #2 — No name-string hardcoding in `parsing/lark_builder.py`.** Non-semantic optionality flows from `RuleSpec.non_semantic_fields` + `IrItem.quantifier`. No `atom.name == "ws"` checks. Enforced by `test_no_ws_string_check_in_source`.
- **CQ #4 — Fixed canonical import block in every generated module.** `model_emitter.CANONICAL_IMPORTS` is a constant emitted unconditionally; no per-module import inference. Includes `Annotated`, `StringConstraints`, `Literal`, `ClassVar`, the full IR-AST surface (`IrAlternation, IrAst, IrCharClass, IrGroup, IrItem, IrLiteral, IrRule, IrRuleRef, IrSequence, Quantifier`), `RuleSpec`, and `GrammarModel`.

**Why:** All three are anti-temptation rules. Without CQ #1 emitters reach for placeholder text in unfamiliar shapes; without CQ #2 the lark builder accumulates one-off rule-name special cases; without CQ #4 import lists drift between generated modules.

---

## 2026-04-29 — `Flavour` ABC with class attributes only

**Decision:** Each flavour is a class with class attributes (`meta_grammar`, `escapes`, `emitter`, …) and two static methods (`parse_quantifier`, `parse_charclass`). No `__init__`, no instances as configuration.

**Why:** Flavours have no mutable state — they are configuration bundles. Class attributes are readable, introspectable, and don't require instantiation. `MetaGrammarParser.for_flavour(Cls)` takes the class, not an instance.

**Tradeoff:** The `emitter` class attribute uses `ClassVar[Any]` (typed loosely) to avoid an import cycle. Acceptable — the type is checked at test time.

---

## 2026-07-28 — Engine parity is RAW model equality, not semantic equality

**Decision:** The PDA and the Earley engine must build the *same model*, field for field. `deep_semantic` — which drops `semantic=False` binds at every level — is no longer the parity bar.

This retires "ruling 1", which had licensed the two paths to disagree: *"the PDA's greedy stop-set loop may split a `semantic=False` run differently from the engine's ambiguity resolution."* That licence lived only in a test module's docstring, which is why it could hold for a month without being a decision anyone could find.

**Why:** `@non-semantic ws` does **not** remove whitespace from the model. It is preserved as `Ws('')` *fields*, because `to_text()` round-trip needs the characters stored. So a consumer reading `.ws` can observe a difference the semantic bar declares invisible — the bar was hiding a real disagreement rather than describing an irrelevant one. Under the standing ruling that the engines are *required* to agree, a comparator that passes either way cannot be the test for it.

**What made it affordable:** the adjacent-nullable split fix. A *split* — one production carved two ways, same arm, different boundary — has a defined answer: the first slot owns the text. `is_arm_choice()` (`parsing/earley/kernel/tables/splits.py`) is the structural test that separates it from an *arm* choice, which is two different productions and is still refused. Once both engines resolved splits the same way, all three JSON formulations agreed at raw equality and the semantic licence had nothing left to excuse.

**Impact:**

- `tests/integration/lexic/parity/test_pda_parity.py` carries two tests that own different invariants and do not subsume each other: the wide differential (semantic bar) owns fallback behaviour, round-trip and the opt-out branch; `test_both_engines_build_the_same_model_not_just_the_same_meaning` owns raw equality.
- The semantic licence had been hiding 47 of 200 JSON inputs — the same characters landing in different `Ws` fields.
- Ambiguity is still **refused by default**. The engines are not permitted to pick. A caller may supply a deterministic resolver, and that resolver's behaviour is the caller's concern, not the engine's — it is not a fallback and not a flag.
- `RAW_PARITY_STEMS` excludes a stem only with a written reason. Exclusions are debts, not licences.

---

## A codegen pass may not overrule an authored quantifier

**Decision:** `relax_non_semantic` relaxes an arm-level ref to a `semantic=False`
rule to `min=0` **only when that rule is nullable**. A required ref to a
non-nullable noise rule keeps its bound. A grammar that means "optional" writes
`ws?`.

**Why:** the flag buys a model-shape ergonomic — noise reads as an absence
rather than an empty node — and that is free exactly when the noise already
derives ε: once `ε ∈ L(N)`, `L(N)^{lo..hi} == L(N)^{0..hi}`, so the rewrite
cannot change what the grammar accepts. Over a non-nullable rule the same
rewrite strictly widens the language, and a widening can make an unambiguous
formulation ambiguous. That is not hypothetical: it was happening to the GBNF
metagrammar, which engineers maximal munch structurally because it has no lexer
to grant it. `seq-rest ::= n item` (an item may follow another without real
whitespace only if it is a non-name atom) was relaxed to `n? item`, and
`n ::= nunit+` to `nunit*` — after which `a ::= bc` derives either one rule
reference or two. Every grammar read through the metagrammar needed an
ambiguity resolver, and the PDA — correctly — probe-forked one character into
the first rulename and handed the whole document to Earley, which is
superlinear on this grammar (~n³·²). Narrowing the pass put all ten
ground-truth grammars back on the predictive route with no resolver: vyx
4.561 s → 0.028 s.

The general form: **the codegen passes may restructure a grammar, never
re-author it.** `hoist_groups` and `hoist_arms` preserve the language by
construction; `relax_non_semantic` is the one that could not, and the
nullability condition is what buys it the same standing.

**Nullability is solved on the INCOMING grammar,** never the result — relaxing
`n ::= nunit+` to `nunit*` makes `n` nullable, which would then license
relaxing every reference to it. The pass would bootstrap its own licence.
The set is `IrAst.nullable()`, the grammar's one exact nullability fact, which
`lift_optional_nullables` reads too.

**Cost, accepted:** a grammar whose noise rule is non-nullable narrows. With
`ws ::= [ \t]+` and `root ::= "a" ws "b"`, the text `ab` was silently accepted
and is now refused. Among the ground-truth corpus only `c.gbnf` has a
non-nullable `ws`; its own fixtures are unaffected. This is not the cost of the
fix so much as the fix itself — the previous behaviour was the engine
second-guessing an authored quantifier.

**Still open, deliberately unbundled:** an attemptable rule carries ONE
canonical clone with a rule-level union FOLLOW as its attempt licence
(`beyond_at`, `_spec_ruleref` — per-tail clones cost 60% of sub-runs on the vyx
corpus). So a rule that is genuinely ambiguous at one reference site
probe-forks at *every* site, and the fallback is whole-document rather than an
island. Narrowing the pass removed the trigger, not the mechanism.


---

## A both-viable boundary is settled by a live set of its readings

**Decision:** a both-viable boundary in the live drive (a loop's take or stop,
an attempt's arms that end apart, an island's followable ends) is settled by
carrying every way it can go forward at once, as a flat set of readings
(`verdicts/liveset.py`). A boundary met INSIDE a reading does not decide and is
not guessed: the reading splits (`Split`), one child per way, built where it
stood. Three rules settle the set:

- **a reading that dies is pruned** — certainly, since nothing in a set
  guesses;
- **readings that meet merge** — at one position, in one control state, inside
  the same sub-runs, they share their future. Equal values keep the take.
  Values are what each built since the split they parted at and still holds
  (`built_since`): a copy's containers start empty, so a reading that came
  through later splits keeps what it built before them in the frames it was
  forked from, and is read down that fork chain. Read from its own containers
  alone, a vyx reading that kept `k=`'s value and one that settled `value?`
  without it met as equal past a later split, and the merge kept the one
  without (`!R k=\n-:\n# c >`). A sub-run left to settle is part of the
  future too: an attempt entry under audit meets only one with the same winner
  and rivals, else a reading whose entry had missed stood for one whose entry
  had won, and the attempt lost an arm Earley derives (a fuzz grammar's
  `babb`). Different values are ranked at the split where they parted, on ledgers kept
  through every split since (`Level`): the composite of the frames frozen as
  they completed and the reading's own. Two readings part where they went
  different ways, or one way to different ends (`_parted`): a resumed stop asks
  its boundary again with ends of its own, so way 0 ends at 1 for one reading
  and at 2 for another. Told apart by their ways alone, the two were compared
  at later splits that stood at different places, and the set declined
  (`bbb;ab` under `p ::= x y | x`, `x ::= [b;]+ | "c" "c"`). A split whose frames both readings
  rolled back (equal completions below, unreadable on both from one depth up)
  decided nothing, and the next split they part at is ranked, if it is the same
  split on both (one position, one control state). A tie forks by name,
  unless a third reading that meets both is ranked above them, in whichever
  order the three come;
- **the boundary is decided** once every survivor descends from one way.

Readings step in sync: those furthest behind go to where the next one stands,
so readings that can meet do, the smallest way's first, and a step ends once
one way is left. At a loop boundary the reading ahead leads one step first
(`LEAD_STEP`), so a take that dies a character later costs the stop nothing.
The set is bounded — `SET_MAX` readings, `SET_STEPS` steps, `NESTING_DEPTH`
splits deep — and past any bound it asks for a witness (below), and without one
raises a `ProbeFork` that names it. Before it forks past `SET_MAX`, the readings that stand together ahead without
meeting are each driven one character on (`_relieved`): two readings at one
place can differ only in a frame about to close, and the step keeps them
waiting for the readings behind. A run of vyx lines that each run on through
every separator added two readings a separator, one per body-line arm that
reads the line, and declined. The relief goes round by round, merging after
each, while the set is past its bound, holds two ways and has a crowded place
ahead: the readings a round drives on split into pairs of their own further
ahead, and one round left longer runs of such lines past the bound. Driven on
every step instead, the readings ahead skip meetings with those arriving from
behind and the set grows elsewhere, so it is the bound's last resort.

Within a round, what stands at a place is merged before it is driven on. Merged
only at the round's end, the readings each place sent on were driven from every
place after it without having met, and doubled there: `q* r*` with `q ::= r s |
s` over repeated `a` took 298 drives at 8 repetitions and 14,784 at 16, and now
takes 33 and 35. Two that tie at a place both stay for that step, since one
ranked above both may still arrive. And where a witness has settled the
boundary, the set is relieved only for what it can hand on beyond the
witness's own choices, and given up once more than `SET_MAX` stay at one place
after merging (`s? q+ r*` with `q ::= s+ | s+` over repeated `b` grew with the
cube of the text). The count is one place's, never the round's: a round passes
more places the longer the text, so a bound on its growth took right answers
from texts of five repeated units that four still had.

**A set past its bounds asks for a witness** (`verdicts/witness/witness.py`). Many equal
vyx lines give every line's value an end at every later separator, so the
readings never meet, though the longest way is plainly the one kept. What the
set does not know is whether that way lives. So its last way is driven once to
the end of the text, taking the most at every boundary instead of splitting, and
kept if it gets there and outlasts every other reading (`verdicts/witness/endings.py`):
at the outermost frame where the two end apart it ends later, and an end still
open counts as equal only where the text leaves that frame one place to end. The
choices it proves are left as the set's answers, so one witness serves every
line after it and the cost grows with the text, not with its square.

- **Asked from four readings on** (`WITNESS_FROM`), not first past the bound: a
  set that grows that far mostly grows on, and short packets never reach the
  bound though they pay for most of it. On the benchmark's vyx packets that is
  half the bytecodes of asking at the bound only. An early one that fails is
  counted by the text before it, and the run asks early only while the failures
  had less than four texts (`WITNESS_TEXTS`). One that is found is not counted,
  since it takes the place of the set; counting it made each later set run full
  and ask at its bound anyway.
- **A witness leaves nothing behind.** It files no lane, or the stops in it
  would stand as untried and every later witness of the set be refused. And it
  ends where a parked stop is resumed: it takes one way at each boundary, so a
  state that dies under it is not dead for the readings that try them all.
- **Two drives at most.** If the first dies, its last choice is taken back once,
  for a run that read its own closer. Three, four and nine drives answered the
  same texts, over 50,244 random texts and 466 long ones.
- **A drive that went on as another reading is no witness**: a parked stop was
  resumed in it, or an attempt it began inside failed or settled elsewhere. A
  choice made in an arm or iteration that was not kept proves nothing either,
  since the arm's other ends were never compared.
- **A choice is ranked where it was made.** A frame the boundary stands in may
  have gone on to a later item since, so each choice carries the item it was
  made under. The boundary's own item, often one taken once, would prove a longer
  iteration of a loop behind it, which need not be the loop's longest reach.
- **A choice taken back proves nothing, nor does what was chosen inside it.** One
  reading of the way left died; another may live, by another end of its iteration
  or arm or by a stop no boundary asked about. With `q? q+` the first `q` over the
  whole rest dies, a shorter one does not.
- **Nothing may be missing from the set.** No witness is asked for where a loop's
  stops are held by no owner (`Deferral.unowned`), a parked stop is untried, or
  a rule can match nothing in two ways of which the program runs one
  (`PdaTables.empty_twice`). A decline used to hide what was missing; an answer
  would not, and was wrong or accepted an ambiguous text.
- Only for leftmost-longest, over the whole text.
- **Proved in frames the boundary did not stand in.** A ledger holds the frames
  of the stack it was forked from. A choice in a frame that began since proved
  nothing, so the next `\n` of a vyx packet asked for a witness of its own. The
  drive goes on from a fork of the stack there, as a reading splits, along the
  way it chose; the fork's ledger holds every frame, and its leg of the drive is
  read as the boundary's own is. An attempt that fails in a fork of the stack it
  began on is no longer told from another reading, so such a drive is made again
  without forks, as is one whose fork cannot be built, and not counted: a fork must not cost a boundary the witness it
  has without one. A drive that dies with no fork in an attempt begun since the
  boundary would die the same way again, and is not repeated. - **One reading from the boundary to the end.** The ends of two legs are put
  together only if one reading has both: each attempt a leg began in, known by its
  depth and where it began, still runs at the fork or is settled. One that ended
  and then tries another arm is another reading, and its drive ends there. Joined
  by depth alone, the end of the text was credited to an arm that had been
  dropped, and a text with two meanings was accepted. Where no frame of the fork
  could carry an attempt's mark, nothing tells, and the drive ends there too.
- **No fork past an untried stop.** A leg is read from its fork on. Where the drive
  came through a run's longest end while a shorter one is still held, that proves
  the leg's choices for the longest end alone; the reading that takes the stop
  never meets them. Read from the boundary, the stop is one of the ways compared.
- **A frame nothing can read on in ends last.** Read back from the end of the
  text, a list item's end is open, since a loop around it could take the rest.
  Read forward from the choice, what its frames have left cannot take the
  character standing there, so no way ends it later (`verdicts/witness/reach.py`).
  By places, not by characters: an escape's second character may be a blank,
  which no other may. It counts only where a later end ranks higher, and only if
  the place the drive ended at is among those found. 192 lines of `- k=\na:
  b=|k|c` ask 15 sets for 195.
- **When a loop is trusted.** A choice inside a later iteration is proved only if
  taking the most there makes the loop reach furthest. Two facts say so: an
  iteration has one place to end from any one start (the next character selects
  an arm of fixed length, as a character or `\` and one more), and the loop
  ended where its frame did, being the last item or followed only by items the
  text leaves nothing to take (`("|" item)* "|"?` before a letter). Without them
  a line of pipes proved nothing and every line asked again.
- **The live drive forces what a reading forces.** Where no stop can go on, the
  take is no choice (`stop_side_dead`), in a reading and live alike. A live set
  asked there was one the plan did not hold, and dropped it.

**What a set pays is what it needs**, measured on vyx (the bench row that asks
boundaries, three sets a parse), where the first build cost the decision path
+117 µs a parse over the lockstep and now costs 10–25 µs less:

- **one run a set** — every side keeps its ledger from its fork. A set that ran
  without them and started over at the first rank did its work twice, and its
  second run was not the first one's: an arm choice nested in the first had
  cleared the outer choice's parks (`owned.arm_parks`), so the arms' stops went
  untried and an ambiguous text could answer (`baaba;` over `q ::= "a" | [ab]+
  | r s`);
- **the plan** — a decided set's survivors are the live parse's own
  continuation, so the splits they all came through the same way are the next
  boundaries the live drive meets, already answered (`planned`, keyed by the
  split's control signature and number of ways; a mismatch drops the plan);
- **the lead step once** — leading on every step split the take at each
  boundary before the stop's death decided the set;
- **the smallest way first**, and the step ends once one way is left.

**Why:** the lockstep it replaces settled a nested boundary greedily and
marked the outcome `uncertain`, so any convergence reached through a guess
forked, and a forked verdict was asked again with verdicts nested inside its
sides. Two shapes defeated that: an envelope whose every line carries two
marks (W1), and pairs that reopen (W2), where the nested verdicts multiplied
and the predictive engine handed the document to Earley. A set keeps each way
a guess would have dropped, so every death and meeting is certain. Measured on
the PDA against whole-document Earley, models equal: W1 at 2,600 entries
0.64 s vs 0.78 s; W2 at 3,200 pairs 0.34 s vs 13.7 s, linear.

**Why the rank needed the pushing item named.** A frame just past an
exactly-once item with a loop next may stand in either; the frame above it is
named by identity (`_pushed_by`) where no other candidate's payload can land on
that clone (`flatten.lands_on`: dispatch targets and attempt entries, chased).
W2's second and later pairs rank only with it.

## A both-viable boundary is settled by convergence, not by running to end-of-input

> **Superseded** by the live set (entry above): the lockstep, its long way and
> its retry are gone; the control-signature notes below still describe how two
> readings meet.

**Decision:** when taking and stopping are both viable at a licensed loop
boundary (`GATE_ATTEMPT`), the two sides are driven in LOCKSTEP and the verdict
is taken at the first of: one side dying, or both reaching the same position
with the same control state. Running both to end-of-input remains, as the
fallback when neither happens inside a budget.

**Why:** the old shape cost O(remaining input) per boundary, and boundary count
grows with the input, so the predictive parse was **quadratic** — an 11 KB vyx
packet took 73 seconds with no fork, no fallback and no resolver: the fast path
succeeding, slowly. It is not one grammar's problem either: a `ws` rule pays 94%
of all fork verdicts across the suite, so any grammar with noise in a repeated
position was paying it, usually on inputs too short to notice.

**Why it is sound.** The stack IS the continuation. Two sides at the same
position with the same control state consume the same remaining text and build
the same additional values, so the whole question collapses to the values each
built on the way there — the same question, asked earlier. Three outcomes are
decidable, and each is the answer the end-of-input comparison would have given:

| at convergence | verdict | why |
|---|---|---|
| values agree | TAKE | one value; a benign split. The common case, now O(1) |
| values differ | run the COMMON remainder once | completing makes it a real fork; dying means neither side completes, which was already TAKE |
| the STOP side died first, no guess | TAKE | stopping derives nothing |
| the TAKE side died first, no guess, outside a side | STOP_FORCED | taking derives nothing; whether stopping completes is the live drive's next question |
| either died through a guess, or the take side inside a side | not settled here | a guessed stop death forks; the rest takes the long way |

Settling the dead TAKE side here spares the long way, which would drive the
stop side to end of input only to reach the same STOP. Inside a side it stays
unsettled, because a take side's seed — the iteration's own sub-run — may have
been guessed there, and its death would then be the guess's.

Everything else — no convergence inside the budget, a `ProbeFork` from deeper —
falls through to the untouched comparison. **That escape is what makes the
change unable to regress correctness:** the worst case is the behaviour and the
answer that shipped before it. What the escape does NOT protect is the
convergence predicate itself, so that is tested directly rather than through a
parse (`tests/unit/lexic/parsing/pda/runtime/test_lockstep.py`).

**Three things the predicate has to get right**, each found by measurement and
each silently disabling the optimisation while every test stayed green:

- **Values are excluded from the control signature.** The sides differing there
  is the fact being measured; folding it in means they never converge.
- **The iteration count is normalised** (`_count_key`). The take side has taken
  an iteration the stop side has not, so raw counts differ FOREVER. Past its
  mandatory floor with no ceiling to run into, a count cannot constrain the
  future and is not part of the state.
- **The drive bound is a parameter, not a cursor field.** On the cursor it
  leaks into nested attempt sub-runs, which then stop early and never converge.
  The bound belongs to one call; a nested drive must be unbounded.

**Only the delta is compared.** Both sides are copies of ONE live stack, so
everything already in a value container at fork time is identical between them
by construction. A fork's containers start empty, so what a reading built
since a split is read down each frame's fork chain to the frame the split was
taken on (`readings.built_since`) — O(built-since), not O(built). Comparing the
whole state was 92% of a large parse and the whole of its residual
superlinearity.

**Measured**, on a boundary-dense vyx packet: 11,281 chars **73.4s → 0.49s**,
and the growth is linear — 44 µs/char flat from 719c to 11,281c, where it had
been ×2.6 rising to ×3.6 per doubling. Ordinary vyx traffic (`bench --only vyx`,
5.658 µs/char) is UNMOVED and always was fine: a real 3.5 KB packet has few
both-viable boundaries. What changed is that the bad case is no longer
catastrophic, and no longer superlinear, so it cannot become catastrophic at
scale.

**Ruled out on the way, recorded so nobody re-runs them:** the number of
operations (every counted component grows exactly ×4.0 for ×4 input) and the
garbage collector (identical with `gc.disable()`).

## Reference op-codes: one code, every consumer that sees through it (2026-08-18)

The PDA's specialisation passes give an item its own op-code whenever the
runtime would otherwise re-derive a COMPILE-time fact per occurrence:
`OP_LIT1`/`OP_CC1` (an exactly-once terminal), `OP_VSTR` (a reference the
matcher can run frame-lessly), `OP_VRUN`/`OP_V1` (that reference known to be
exactly-once, tabled or not), `OP_VDISP` (a dispatch chase whose targets are
all inlinable) and `OP_LEAF1` (an exactly-once reference to a frame-less LEAF
clone — `_enter` would ask the gated/leaf/mode questions and then call
`_run_leaf`, so the code says the answers already).

**The rule, and it is not a style preference.** A new code standing for a
REFERENCE must be listed beside `OP_REF1` in every consumer that reads THROUGH
references. Today those are:

- `pda/compiler/lower.py::_arm_prefix_steps` — admission prefixes. Its reach
  decides whether `sole_admitted` can prove a single survivor, and therefore
  whether an attempt is SKIPPED.
- `pda/compiler/specialize.py::_unit_ref_target` — dispatch conversion. It runs
  again for attempt sub-clones, which share their parent's already-specialised
  arm.
- `pda/compiler/specialize.py::_mark_leaves` — the frame-less licence, with the
  matching arm in `PdaKernel._run_leaf`.

An omission does not make the parse slower in the ordinary sense: it silently
costs an alternation its frame-less chase, or an attempt its SKIP — a frame and
a model per occurrence, and a different tier doing the parsing. Both omissions
found this way presented as pure slowdowns while being control-flow changes:
one took `backtrack` from 90 to 270 clone entries, the other cost +10.6% with
the entry count already restored. Correctness held throughout, which is exactly
what made them hard to see.

**Why an array was rejected for `OP_LEAF1`.** A parallel `leafrefs` boolean on
`FlatArm` avoids widening the driver's op-code RANGE tests (`k >= OP_VRUN`
routes the span family) — but it puts the decision where every consumer must
remember to consult it, which is the same trap one level down. A code numbered
into the span range costs the driver nothing and is visible to everything that
already dispatches on kind.

**Measured** (`8ed6f256`, `1bc2ce70`): csv −1.95%, vyx −0.91% against per-row
A/A controls, floor on the other eight bench rows and across all fourteen
ground-truth grammars, compile time at floor. The remaining population is
0.05 calls/char at most, so extending the licence to QUANTIFIED references buys
under a tenth of a percent — the avenue is exhausted, not merely unexplored.

## A repeat's own next occurrence is a split, not a follower (2026-08-18)

Both engines answered `root ::= item+ / item ::= [a-z]+` on `"ab"` wrongly, in
opposite directions, and the invariant page had already said what the right
answer was: a split's first slot owns the text, so `Item('ab')`. The PDA built
`Item('a'), Item('b')`; the gated Earley path REFUSED. Neither is a defensible
reading of a rule that carves one production two ways.

**PDA side.** A repeated item's own FIRST was unioned into its clone's HARD
continuation, so a repeated child stopped before its next possible occurrence —
last slot owns, the exact inverse of the stated policy. Loopback is a MAY-follow
and now leaves the hard tail (`_spec_ruleref`, `_spec_alternation`, and the
FOLLOW fixpoint's repeat edge). A third `structural_follow` channel carries the
soft view WITHOUT generated repeat loopback, so `_loop_conflict` can tell a
greedy split from an arm fork.

**Earley side.** `is_arm_choice` compared arm ids, and normalisation mints one
helper rule per quantifier — so two EXTENTS of one item looked like two arms and
were refused as structural ambiguity. `CodeTables` now carries `code_choice`:
authored and inline-group arms keep distinct ids, while every arm of one
`__rep_*`/`__opt_*` helper shares a negative rule identity. Different extents of
one item are a split again.

**What it cost and bought.** Clone counts fell ~30% (json 126→87,
arithmetic.gbnf 32→22, vyx 160→151) because the loopback union was what had been
splitting the tails; island sets were IDENTICAL, so nothing was demoted to
Earley to get there. 5315 generated inputs across 14 grammars: zero
disagreements.

**The shape that is still refused**, and must be: adjacent required references
to the same variable-width rule (`root ::= item item+`). A one-character stop
set cannot cut it — that assigns all shared FIRST text to the right child — so
the analysis islands it and Earley owns the boundary. No shipped grammar
exhibits it; the synthetic case is pinned in
`tests/adversarial/lexic/test_split_ownership.py`.


---

## The parallel layer reads the fold's shape analysis, not a fourth split kind

A left recursion `A ::= A β | γ` carries a repetition the grammar never states.
The predictive path already recovers it — the fold rewrites `A` as `(γ)(β)*` and
builds the iterations back through the arm's own routine — so the split layer
asks that same analysis where the spine is, rather than deriving a second
opinion or adding a plan kind for it.

The decision is about RESPONSIBILITY, not case count. `plan/folded.py` is a
region SOURCE: it locates the spine's extent and preserves the shell around it.
Certification and partition stay where they are, and the stitch reconstructs
through the original binding. That is why it is a third source beside
`plan/routed.py`'s two shapes and not a third way to split.

It does NOT share `routed.py`'s extent arithmetic. A whole-extent terminated
interior ends where its enclosing node's tail begins, with every unit's final
mark inside it, because its units own their final character; a separated spine
has no such tail, and the offset nearest it is the last OPERATOR, with
everything past it the final term. Reusing it would drop that term silently
rather than decline.

**The boundary proof is per character, deliberately.** `rule_spells` answers
"can spell" for any mark wider than `MARK_ARITY`, so a three-character mark
like `" + "` cannot be asked as a whole. Exclusion on a substring implies
exclusion on every superstring, so asking every character separately is both
askable and the stronger statement; with a non-empty remainder between two
marks it proves each occurrence is aligned. No border theory is involved:
`" + "` and `"aba"` have the same border structure, and what separates them is
whether an owner can emit the character a spurious occurrence would need.

**A fold's boundaries are proved, not assumed.** `(γ)(β)*` turns the choice
between `A`'s arms into where a piece ends, and the descent settles that
greedily, as it settles a split. That matches the grammar only when the text
fixes every boundary. `leftrec/shape.settled` asks for that by analysis: the
EXTEND of γ, and of the steps, must be disjoint from FIRST(β). EXTEND is the
set of characters at which a complete match can be lengthened and still match
(`analysis/extend/lengthen.rule_extensions`, a least fixpoint bounded by ALPHABET).
Take the first boundary where two carvings differ. The shorter piece there is
lengthened by the character that starts a β, so disjointness leaves one
carving at every width. A rule that fails it is not folded and islands, where
Earley answers, or refuses. The parallel layer reads the same `foldable`, so a
spine it would split is one whose carving is certain. The alternative, a
runtime probe at the loop, is not taken: the greedy choice happens INSIDE the
piece (a `"a"*` in γ, or a lexical run), where the loop's entry cannot see it.

The bordered widening — exclude `mark[0]`, then for each border offset exclude
the character at `len - k` — is sound and NOT taken. It is what a grammar whose
owners legitimately emit a mark character (`"->"` over a term emitting `"-"`)
would need, and nothing on the roster does.

**A spine of bare steps is a RUN, cut before the character that begins a
step.** `item ::= item "a" | item "b" | "z"` has no separator rule: nothing
spells a removable mark and nothing re-parses one, so the led proof above has
nothing to ask. `folded._run` asks instead whether a step's first character
can only stand FIRST: `starts`, the union of the βs' FIRST sets, must miss
NON_INITIAL of every base arm and every β (`extend.inner.rule_non_initials`, the
characters a string of the language carries past its first position, a least
fixpoint bounded by ALPHABET), and no base arm may be nullable. Then every
`starts` character past the spine's start begins an iteration, and `settled`
already says the iteration before it ends there. The cut KEEPS that character;
a later piece re-wears the shell and the base's own text (the text before the
spine's first `starts` character), and the join drops that stand-in base and
rebuilds the piece's left edge through each node's own class
(`stitch.interior.fold_runs`). The left fold is associative over the iteration
sequence, so the result is the sequential model by construction. The proof is
read once per grammar, in the plan's memo.

It is the fallback when the led proof refuses, and it needs no shell
exclusion: it removes no mark, and the extent is the shell's fixed widths, so a
tail the spine can also spell does not move it. The join rebuilds every node on
a later piece's left edge, which is all of that piece's nodes: one tuple
construction each, serial after the pieces parse. Immutable left-nested records
leave no cheaper join, so the run's MT seats are priced with it against their
sequential seats.

## A stop-set is granted only where its first exit is the split answer

A stop-set loop leaves at the first character its continuation can start with:
the SHORTEST take. The split answer is the longest take that completes. The
analysis (`analysis/analysis.py`, `_stop_set` then `_settle`) grants a stop-set
under one of four conditions, tried in this order, and files every other one
hard, so its rule islands and Earley answers:

1. **The exit is decided two deep** (`gates/kwindow.stop_exit_gate`). No text
   continues both ways: with `c` an exit character, no window `(c, d)` of the
   continuation also fits a take of `c`. Then at most one of the two completes,
   and the two characters say which, so the loop is gated by them: at an exit
   it takes iff `(c, d)` fits a take window, elsewhere it takes as the stop set
   does. A stop set alone would stop at every exit, and the take a later
   character needs would die there; inside a live set's reading that death is a
   prune, and the reading kept is the wrong one. Each reference site is proved
   alone, through `FollowWindows.site_windows` (`stop_exit_settles`): the other
   carving differs only in where this loop ends, so it keeps the enclosing arm
   and continues through the same site. The gate is one per item across every
   clone, so the sites' windows must also separate as a union. Arithmetic's
   `ws` does not — its take at the end of `e` is continued by the letter after
   `= ws` at another site — and is decided where its run ends (2) instead. A
   nullable one-class run keeps its one-call match: a two-deep window is a
   regex lookahead (`gating.window_source`). The audit set an attempt loop keeps
   reads the same proof (`beyond_at`): where it holds, an iteration that parsed
   read both characters, except one that is a single exit character
   (`kwindow.lone_iterations`), which stays audited. A take and a stop that
   both end the input right after `c` are refused as a guard. That is never realised, since `c` is a
   hard continuation character of the clone that exits. It costs nothing
   because the FOLLOW_k fixpoint treats an empty tail as its bottom rather than
   as "the input may end here": a rule only gets an end window if the input
   can really end after it. A delegate's analysis withholds this grant,
   because its end is not the document's. The gate answers for its exits alone.
   At any other character it takes, so where the next round of an enclosing
   repetition can start there, the loop is marked as in 3: without the mark a
   program called itself complete while this loop ran past stops
   (`conflicts.file_exit_gate`).
2. **It is decided where its run ends** (`gates/sites.run_decides`, below).
3. **It runs longest.** FIRST of the loop's atom misses the hard continuation,
   so no clone subtracts anything and the loop takes every character it can.
4. **The carving is invisible** (`_settle`). The rule's model is its text (no
   reference anywhere in its body, groups included), and its end is fixed:
   EXTEND of the rule is disjoint from its FOLLOW. Every carving then builds the
   same model.

**An unexited stop-set that meets a loopback runs longest, DEFERRED**
(`conflicts.defer_stop_set`, the `unexited` branch). A loop with no hard exit
in reach takes every character it can; where a character of its FIRST is a
loopback — in the soft continuation and not the structural one, so only a
repetition's next iteration takes it after the loop (vyx's `\` before ` n`
under @lexical, where `nl-inner*` runs inside `inline-content`'s separated
lines) — the longest take is right whenever its continuation completes and
wrong only when that continuation dies, arbitrarily far right. No bounded
lookahead decides it, and the decider's answer is: TAKE where some carving that
takes completes, else the LATEST stop that completes. The analysis files the
loopback (`LoopMarks.deferred`, `deferred_loopback`: the head characters, read
through the rule's FOLLOW windows that start with one) and the stop-set is
still granted; the flattener marks the frame-level item that OWNS the span —
the span item whose frame-less descent reaches the loop, or the attempt-gated
iteration with a leaf payload — and the items a repeated item inside the
payload would also own are withheld (`program/deferral.py`, `mark_deferred`;
`PdaProgram.deferral`, `FlatArm.deferred`, `FlatClone.park_root`). A loop
that something else than an owner runs, somewhere, still runs longest there and
parks nothing: an item that owns nothing, an attempt's entry that lands on a
leaf, the mandatory rounds of an attempted loop. The program names it
(`Deferral.unowned`), also where it has no owner at all, so that whoever
compares a reading's ends can know that one may be missing. The parse
entry (`kernel.kernel_for`) finds the candidate window positions once per text
(`Loopback.positions`); a text with none runs the plain kernel and pays
nothing. On a text with one the DEFERRING kernel (`runtime/kernel/deferral/`)
runs: an owner whose committed span crosses a candidate PARKS a snapshot by
reference (original frames, scalars, sink lengths, marks, audits, routes, and
the live-set side it was made in); where the take dies — the run, an attempt
sub-run that owns the park, a non-composing entry, a reading of the live set —
the parks are resumed youngest first, each at its latest candidate first: the
snapshot copied, the owner re-run against the text cut there, the floors read
back, and the drive gone on from the commit. A park lives exactly as long as
the sub-run that made it is the one the parse keeps (a losing arm's, an
audit's and a span check's die with it); a park whose control state has died
at every cut is dead at its take, and a drained state proven dead once is a
lookup for the next cut that drains to it. The kernel family is four — plain,
nesting, deferring, deferring-nesting — the two deferring kernels one class
apart by the counted drive, imported on the first parse that defers (the family
holds a loader, not the classes): a process whose programs defer nothing
never loads the deferral, whose code would otherwise sit live in every parse's
heap and move where the collector fires, and the plain kernel carries none of the
deferral's tests: its span match, iteration settle and attempt loop are the
base's, bytecode-identical to a kernel without the deferral. The deferring
kernel's per-span and per-iteration work sits in its own overrides of the
span match and the iteration settle (one slot read on an owner arm, nothing
elsewhere), the attempt's failing compose branch asks a hook for the other
ends a kernel holds (`_other_ends`: none on the base kernel), the
sub-run's miss hook (`_missed`) is the death site, where the resume stands in
the nesting count as the sub-run did, and the live set's step loop is the
base's: the deferring kernel's drive knows the step's readings by their sides
(`SetState.readings`) and revives a dead reading's lane after the step, on
the reading's own way. A fork reads a span check's floor on the audit path
alone (a root marked below zero), which the base kernel already walked. A park seeded into an arm's side — the sides of an attempt's arm
rank — settles the ranked arm's floor bare on resume (`RANKED`): the set's
sides ARE the arms, so no entry is tried or audited again, and the resumed arm
is that side's own continuation. Nothing on this path goes to Earley.
A stop resumed inside the live set is a side of the set BEFORE its owner is
re-run: its floors are settled and its ledger opened from the copies the park
took, and it stands as the side being driven while the re-run goes. A boundary
inside that re-run splits the resumed side; built after it, the split forked
the side that had died and its readings carried a ledger of other frames.
Ledger and rank copies are taken together or not at all. A dead or split
reading's parks wait in the set's `Lineages` until nothing goes on from it:
a reading merged into another lives on as the one kept, and a reading whose
park was revived lives on as what the revival made. Counting either as dead
revives the same park beside its own living result, once per meeting.
Once every reading stands on one side of the set's own choice, a reading of the
other side no longer lives on in one of them: its stops are tried before the set
settles, unless they have all read the whole text: then each stop would only
merge into them again (`babbabbb` ran out of steps that way). A cut that revived
readings is noted per control state (`Lineages.taken`), and a reading that goes
on from one of them does not take it again: that state would revive itself
without end. The note is the reading's own, since another reading in the same
state may be the one Earley keeps (`bb;ab;` over `q ::= r [b;]* | [ab]+ | "b"`).
A resumed iteration ended at its stop, so the ledger says so
(`parks.rolled_back`); with the dropped take's end the rank kept the wrong
reading. The splits the reading came through keep what they froze: with their
frames open again the rank had nothing to tell the readings apart by (`b;;ab`).
A park out of stops marks its state dead even where one of them revived a
reading. An undecidable question in the re-run of a stop inside the set is no
death: it goes to the gated engine. A boundary that goes two ways inside a live
resume's re-run has no set to carry it, and declines too.

Known limits. Frames deeper inside a resumed iteration keep the ends the dropped
take gave them: read as unseen, `bccc;` (`p ::= q? q r | "a"? [ac]+ | [a;]+ q`)
declines. In the live drive an undecidable question in a stop's re-run still
counts as its death, so another stop can win where the parse should decline. A
loop is left before a dead take's own earlier stops are tried (`ababb;bb;`
answers wrong).

**A deferred stop-set that meets a loopback is filed hard** where the loop has
an exit (`conflicts.defer_stop_set`, the exited branch): where a character of the loop's FIRST is in its
soft continuation and not its structural one, only a repetition's next
iteration takes it after the loop, so the stop at it may be the carving that
completes, and a longest take's span check cannot see past the rule. The rule
islands instead, where at some site it is followed at every character that may
follow is one the loop takes, so its run swallows that closer whole
(`_swallows_a_site`; a rule that is only ever a whole arm is read at its owner's
sites, and a site the text may end at closes nothing). Vyx's `nl-escape` and
`nl-force` before ` >` are the case (the separator `\`); `unquoted` swallows no
closer and keeps its longest take, which as an island had cost the @lexical
rows about ten times. Their islands' ends are ranked
where they stand; one that is the whole of an attempt's only admitted entry,
under a pass-through root, is the attempt's outcome and reaches the attempted
iteration it runs for (`Verdicts._extent`, `Attempting.attempt`), so the
iteration ranks its ends beside its stop.

**A longest take's island settles its own ends.** Where an exactly-once
value-string item's longest take asks its island (`_match_once`), the island's
undecided ends go to the extent verdict as the item's own reference would send
them, with the frame moved past the item first, so each end's side goes on from
there instead of matching the item again.

`LEFTMOST_LONGEST` grants `STOP_SET` on that basis. What the conditions
refuse costs Earley time where a real grammar's run can hold its closer.
Vyx's `nl-escape` and `nl-force` are the case: the third character separates
the exit from the take there, and `FOLLOW_LOOP_K` is 2 by measurement, not by
budget. So those runs island rather than widen the window.

### A loop decided where its run ends

An unbounded loop over one class `C` meets the rest of the parse at the end of
its maximal `C`-run, at a character `t` outside `C`. A follower reached only
through a soft edge — `entry+`'s loopback after a tail's `"," e`, where the
next entry is `e ";"` again — may need part of the run before `t`: taking it
whole leaves the next entry nothing, the predictive parse fails, and the whole
document falls back to Earley, at quadratic cost. If every follower needs at least `j` of the
run before `t`, the leftmost answer leaves exactly `j` — **but only where the
prefixes followers accept before `t` are closed under keeping their last `j`
characters, with the same text accepted after `t`.**

`gates/leads.py` tracks that closure as a kind per ending character: FIXED
(every derivation reaches `t` at one length), FULL (and accepts every
`C`-string of it), FREE (every `C`-string of length `j` or more), or MIXED —
`t` reached at two lengths, or after a restricted prefix of varying length.
MIXED is unknown, and no gate stops for it: `[0-9] [a-z]* ";"` on `q5ab;`
needs `5ab` where its minimum would leave `b`, and `[a-z] ";" "!" | [a-z] [a-z]
";" "?"` on `qab;?` needs `ab`. Passages (how a construct is crossed on `C`
alone) carry the same kinds, since they shift a later `t`.

The lead is read per context: `gates/sites.py` walks every reference chain a
loop can see past its rule's end and solves the contexts each rule is reached
in. A clone key carries the context (`CloneKey.runs`) only for the rules a
decided loop can see, so every other key, and every program with no closed
`t`, is as before. The gate (`compiler/contexts.py`) is a k-window whose
width is the grammar's own — one more than the largest closed `j` — and a
context no follower needs the run in keeps the plain whole-run stop-set.

Two refusals keep a loop on its route:

- **A context is unknown.** An island interior's end is not the document's;
  anything may follow it, `t` at once included.
- **Contexts keep multiplying.** A recursion that consumes `C` after itself
  needs one more of the run per level; past `CONTEXT_CAP` contexts for one
  rule the class is refused with a note — a refusal, not a depth.

What the loop's own arm still needs after it (`[a-z]* x`, `x ::= [a-z]`) is
part of each context's lead, read first, as what follows the rule is: it is
no reason to keep the route. A text-only rule's adjacent items of one class
are one item on the predictive side (`compiler/descent/fusion.py`), so `[a-z]* [a-z]`,
`[a-z] [a-z]*` and `[a-z]+` compile to one program: the value is the matched
text, and where one run ends inside it is read by nothing. The canonical
grammar keeps the authored items, as does Earley; fusing there would change
the grammar's normal form for speed.

A loop whose route was an island or a fail-island (a deferred stop-set, an
escape into soft FOLLOW) is decided only where no context is unknown and no
ending character is MIXED; one that ran longest is decided wherever some
closed `t` needs the run, and keeps the whole run for every other `t`.

## Earley keeps the decider's carving, and judges only that derivation

Earley once settled a tie between a repetition's arms (``X`` against
``X __rep`` from one predecessor) by chart order, and read an arm-choice key
through its first-recorded arm's own carving. Both are artefacts: the first
gave `a;a;a;` two secs where the stated rule gives one, the second refused
`aaa` over an arm that exists only where ``part+`` ends early.

The decider is leftmost-longest over authored slots, top-down
(`tables/decider.py`). In `tables/splits.py`:
- every family at a key competes, whatever arm its child names, so the
  boundary is decided before the arm;
- families from ONE predecessor whose children name one authored choice are
  ranked by `decide.rank` of each child's own carving (fewer steps winning a
  tie), read off the level DAG without resolving the child's own ties, so it
  never recurses. The carving is `decider.carving`, the one definition: steps
  measured from where the child starts, and a step that takes nothing dropped
  only where it is a repetition's iteration beyond the repetition's minimum
  (`DecodeTables.code_droppable`). Over an empty span `X X+` with an empty `X`
  is the reading `X+` again, and a decider that preferred it sent the tree build
  round the same node forever;
- `dominant` settles two families from one predecessor the same way, so the
  pairwise primitive answers what the chain reader answers.

In `forest/support/ambiguity.py` the question of meaning is asked of the
DECIDED derivation: for each of its handles, a family at a key on its chain
from the same predecessor, naming another arm. A family reaching another
predecessor is a carving the decider rejected. The old walk over every
reachable family is kept only where no decided build exists.

Whether any arm choice is reached at all, the gate that decides whether a
decided build is needed, walks the same rule: a key holding several families
is entered only through the families a reader of it is shown
(`splits.canonical_indices`), the kept carving at a split and each arm's at an
arm choice. An arm choice inside a carving the decider dropped is in no
derivation this engine produces. Walking every family instead visits the whole
forest, and a nullable unit under a repetition keeps a cubic one:
`doc ::= sec* tail?`, `sec ::= part* sepr?` took 95 s and 734 MB at 1,024
characters, 4.7 s and 604 MB with the decided walk.

Consequence, ruled with the design: a choice whose boundaries differ is
decided, not refused. ``e ::= e "+" e`` groups `n+n+n` leftmost-longest;
``item tail`` over `abc` with `item ::= "a" | "ab"` is `ab` + `c`. Only an arm
choice at the kept boundaries refuses, and a caller's resolver can resolve
it. Census on the built code: no roster or ground-truth document changes; on
the random stress family every changed answer equals the PDA's or is where
the PDA bails, no new refusal, and the texts that exhausted the recursion in
the emulation run to an answer.

## Records compare by class and fields, never as plain tuples

`IrTuple.__eq__` is `type(other) is type(self) and tuple.__eq__(self, other)`:
two records of different classes with equal fields were equal and hashed
equal, so `IrAnd(x, y) == IrEq(x, y)` was a live collision between different
operators. A record is never equal to a plain tuple either. The scalar tier's
plain-primitive interop is not extended to records, because with it
`IrAnd == (x, y) == IrEq` while `IrAnd != IrEq`: equality stops being
transitive, and a dict holding both kinds of key answers by insertion order.

A mismatch answers `False`, not `NotImplemented`, so `tuple` never answers for
the other operand by payload; a plain tuple on the left reaches the record's
reflected `__eq__` first anyway, as a `tuple` subclass that overrides it. The
hash stays the payload hash, as `tuple`'s C slot: equal records share it, and
the collision between two classes with one payload costs a probe. Hashing the
class too would change no answer; the payload hash is a performance choice.

The per-class copies of the rule (`IrBounds`, `Decider`, `GrammarModel`) are
gone. `IrRule` keeps its structural rule (`semantic` excluded, for the
self-hosting fixpoint) with the same kind test. Code that compared a record
with a tuple literal builds the record it means.

## A decider states one boundary's slot; its rank is final

**Decision:** a decider answers one question, `slot(end) -> int`: where one
boundary stands in its order, strictly (two ends never share a slot). Its rank
over a carving is those slots read left to right, and is `@final`; a subclass
that redefines `rank` is a `TypeError` when it is defined, and so is a
`LeftmostLongest` subclass that redefines `slot`. `carving()` is the one place
a chain's boundaries become a carving (a step ending where the previous one did
is dropped).

**Why:** Earley's chain reader decides a carving one level at a time, so it can
honour only an order that compares carvings on the first boundary that
differs. A `LeftmostLongest` subclass that overrode `rank` passed `splits.py`'s
class check while the chain levels were still read by raw maximum and the
children by the new order: `root ::= x+` / `x ::= [a]+` on `aaa` came out
`Root((X('aa'), X('a')))`, which neither order gives. With the slot final, every
`LeftmostLongest` instance IS that order, so `splits.py` reads it by raw
maximum (the default by identity first). Any other decider is read by its
slots: the chain chosen is the one whose carving its rank puts highest
(`_choose_slots` / `_slot_chain`), found by one pass down the level DAG. A key
whose step the carving drops — an iteration beyond its repetition's minimum
that takes nothing — is transparent: the next end up the chain stands in its
place. An authored slot, or an iteration the minimum needs, stays a step even
when it takes nothing: `root ::= x{2,} "b"` with `x ::= "a"*` reads `ab` as
`("", "a")` under a shortest decider. Greedy by each level's own slot was not
the rank once a droppable iteration exists: it picked the empty iteration as
the shortest, and `X+` stepped through an empty `X` into itself forever.

**One definition of a carving.** `decider.carving(ends, start, droppable)` is
read by every chooser — `_slot_chain`, `_step_rank` (`_child_rank`,
`dominant`) and the predictive engine's `_kept`. Which steps are droppable is
a table the builder derives from the quantifier helpers normalisation mints
(`records.code_droppables`): every step of a helper with an empty arm (`*`,
`?`, an opt-chain), every step of an arm `unit self` (`+`'s recursion, whose
tail meets the minimum), and a reference to a helper with an empty arm. A
mandatory copy — `m*`'s leading copies, `{n}`'s, `+`'s single-unit arm — never
is. The predictive engine's steps are a node's end and never droppable. The raw loop is kept apart from the
slot pass on purpose, so the default decider pays no call per level.

## A boundary's side settles the sub-runs it stands inside as their callers would

A both-viable boundary can stand inside attempt sub-runs — an attempted loop
iteration, an attempt entry, an audit — which the live parse leaves to the
Python call that started them. A side copied off the stack has no such call, so
it carries one floor per sub-run and drives to one floor at a time, settling
there as that call would: the iteration commits or closes its loop, the attempt
runs its next entry, the audit contests its winner. A failure above a floor
fails that sub-run, never the side.

The floors are read off the stack. A sub-run's root frame carries its start
(`Frame.start`), an audit's run is wrapped in a record of the audit on the
caches, and which caller started the sub-run is read off the frame below it by
`landing`, `entered`, `iterating` and `descending` — replays of what the live
parse decided, each a function of clone, text and position. Exactly one reading
must survive, or the side raises `ProbeFork`; so does a sub-run of a span check,
which no side settles.

**Marks are paid only where a fork can happen.** A fork is an attempted loop's
boundary, so a program with no item gated `GATE_ATTEMPT` flags no clone
`sub_root`: its sub-runs write no start and its audits push no record.

**Nothing in a reading guesses.** A boundary inside a side's drive splits the
reading rather than resolving greedily (*"A both-viable boundary is settled by a
live set of its readings"*), so every death and meeting in a set is certain.
Completed readings meet on their roots, which the rank compares.

**A terminal boundary splits a reading too, and a span check is a set
question** (`Verdicts._span_both`, `matchers.span_ends`; `Attempting._spanned`,
`floors.SPANNED`). A quantified literal or class whose attempt gate finds
taking and stopping both viable has no sub-run to consult, so outside a
reading it bails (`AttemptBoundary`); inside one it splits the reading as an
attempted iteration's boundary does, one side per end the item can take from
the boundary on, the ends where stopping is dead left out and the greedy end
forced where every stop is. An audit's span check — the truncated re-run that
asks whether an overshooting rival also derives the winner's span — is asked
inside readings too, and a boundary inside it splits it the same way: the
check is then a set question, every carving driven to the cut text's end, and
a side forked inside settles the check's root at a floor of its own that
records what completes exactly there and ends the side — it inherits no floor
below the check, and its children keep a ledger exactly when the reading does,
cut or not; the check's record on the caches (`_audit_at` reads it as it reads
an audit's) is what names that floor. **Why:** the deferral opens carvings the greedy path never drove — an
arm cut at a loopback, its rivals ranked again — and a reading that refused
on a terminal boundary, or a span check no side could fork inside, turned a
correct answer into a decline. Both are the question the iteration boundary
already answers by splitting, so they split; a split that cannot be ranked
still refuses, as every split does.

**Values compare by class and fields** (`same_value`), at a convergence and at
end of input alike. Sides converged mid-parse on one control state cannot build
values that differ only in class — arm selection is a function of clone,
position and text — so the class matters only where completed sides' root
outputs are compared.

**Why:** a side stands for one continuation of the live parse. One that runs
through a sub-run's root without settling it as the caller would is a different
parse, and a verdict asked on it answers a different question; the ranked
verdict compares sides' values, so they must be the values the parse builds.

## A sub-run nested past the in-place depth suspends, and is settled at its floor

**Decision:** an attempt sub-run is driven where its Python caller stands only
while fewer than the parse's in-place depth stand on the Python stack
(`in_place_depth`: an eighth of the recursion limit, over the frames one level
costs). The one at the depth drives by settling (`Floors._catch`): every
sub-run started inside it leaves its frames pushed and raises `Suspended`, a
`BaseException` no `PdaFail` handler catches. Each caller it passes names
itself on the floor's record (`Suspended.called_by`), and the catching drive
settles the floor as that caller would, through the same `_drive_floors` a side
settles its floors with (*"A boundary's side settles the sub-runs it stands
inside as their callers would"*). There is no second settle path.

The floor settle therefore does everything the live caller does: a miss asks
the rule's island where its root steals (`_stolen_at`) — at a live floor only:
a side's miss is that reading's death, and the sub-run misses only when every
reading does, so its live caller asks then; asked at a side, the island
would answer for the sub-run beside the reading that took the other way, and
the two would meet where the decider cannot separate them, sending a document
the parse answers to the gated engine. An island's ends raised
for the sub-run are claimed for it (`claim_ends`) and taken by the
iteration they are the whole outcome of, and an audit resumed at a floor keeps
the rivals found before it (the audit record carries them).

Ends a floor's own steal raises are claimed by `_stolen_back`; ends that reach
a floor from its drive are not claimed there, and are raised on. An island
asked straight into a sub-run's holder raises its ends as the sub-run is
entered, where the live call claims them before the sub-run can suspend: in
every grammar the parity searches reach, at an in-place depth of 0 and
unbounded, the floor's claim met none. **The condition:** a sub-run whose root
is a framed transparent clone with an island item straight in its arm would
raise its ends from the floor's drive, into the holder. If anyone builds that
shape, the claim comes back in `Floors._missed_at`, for live floors only, with
that document as its pin. A context that
restores state in a `finally` — a side's `_advance`, `_spans_exactly`'s
truncated text, `prefix_run` — clears `RunScope.catching`, so what suspends
inside it is settled inside it.

`same_value` walks a stack of container pairs rather than recursing: a right
recursion builds a value as deep as its document, and the audit compares two.

**Only a program that can nest past the depth counts, and the kernel says so
once.** Lowering sets `PdaProgram.nests` (`can_nest`) where an attempt edge
lies on a cycle of the clone graph, or where one chain holds more than
`NESTING_CHAIN` (the default in-place depth). Such a program parses on
`NestingKernel`, whose `_sub_drive` counts; every other on `PdaKernel`, whose
`_sub_drive` is an alias of `_drive`, so its sub-runs run exactly the plain
drive and pay nothing per sub-run. No bench program's chain is longer than
ten, and none has such a cycle. A `Suspended` handler stands last in each
`except` chain, so a miss never tests for it. The catcher is
per drive: `RunScope.catching` holds the probing level it drives at, so a
side's drive (a level of its own) settles what suspends inside it without a
save on every advance.

**Why:** a right recursion through an attempt (`root ::= x root | x`) nests one
sub-run per unit, five Python frames or more each, so without a floor about two
hundred units would exceed the recursion limit on the predictive engine. Past
the depth a unit costs no frame. A count on every sub-run costs about 1% on
vyx's predictive seats, and even a per-sub-run test of a clone flag 0.18% of
vyx's instructions; chosen per program, vyx runs within 0.02% of the
instructions it runs without the floors.

## A text extent has one answerer, and a declined proof checks every match

**Decision:** a text-only rule's extent is answered in one order. Where
`prove_regular` proves it against the clone's continuation, the possessive
consult answers. Otherwise the rule is matched item by item, and a match is
checked by its `LongestTake` before it stands. A take whose rule is proved
with nothing after it (`eligibility.greedy_extent`) carries that greedy match
as one pattern (`LongestTake.extent`): its clone is compiled against the end of
input, so the pattern ends where the item-wise match does, and `taken_end`
runs it instead — the check after it is the same. A rule whose own proof declines
with nothing after it (`eligibility.extent_declined`), and which
`greedy_exact` does not cover (`GrammarAnalysis.may_steal`), carries a take
with `steals` set. Its misses ask the island too, and so does a choice between
two of its admitted attempt arms (`_settle`): no sub-run settles that choice,
and the rule's island does. Its sole admitted arm, if two items or more of
terminals, is a leaf carrying the take, so the frame-less matcher checks it;
any other arm runs framed, and a sub-run it roots that misses asks the island
(`Attempting._attempt_run`), so an inline group is covered too.
Every attempted rule's entries carry its take, stealing or not, so an
entry's match is checked as the rule's own would be. An entry run without
it matched its loop over the follower a rival arm needed, unchecked, and the
rival died before the audit saw it: `root ::= "a" z | z* "b"+` with
`z ::= ";" [ab]* | "a" "b"?` on `a;b`. Only the miss-asks-the-island
path stays the stealing rule's.
Two followable ends of the island are ranked by the decider ("A boundary's
two parses are ranked as Earley ranks them", below).

**Why:** a loop matched item by item takes what the rest of its arm needs.
`item ::= [a;] | "a"+ "a"` never matched its second arm, so `aa` came back as
two one-character items where whole-document Earley has one. A miss read as
the end of an enclosing loop was a wrong model too (`x ::= t* rest` with
`t ::= "ab" | "a"+ "a"` on `aa`). The mark is static, and a clone without it
pays nothing on the paths it shares: the check sits on the multi-item path
of `vstr_once` and on the attempt path of `_settle`, one attribute read per
call.

Answers the old item-wise guess gave right by luck now decline, where either
the two followable ends wait on the decider's ranking, or the loop before them
takes greedily because the audit set never names the same-arm rest:
`sec ::= stmt+ end` with `stmt ::= "!" | ";"? [a;]` on `a;`, where `stmt` now
derives `;` and the loop takes it from `end`.

## An attempt loop at its arm's end audits what follows the rule, repetitions included

**Decision:** where the rest of the arm can vanish, the attempt licence's audit
set (`beyond_at`) is the loop's soft continuation: what follows the rule at its
sites, a repetition's next iteration included. The structural tail, which leaves
a repeated follower out, stays the set for the rest of the arm.

**Why:** a character outside the audit set is taken without asking whether
stopping there goes on, so a repeated follower left out of the set is taken
from the repetition that needs it. vyx's `nl-head ::= nl-first nl-inner*` ends
a body line, and `inline-content ::= body-line ("\\" "n" body-line)*`
separates lines with `\n`; `\` is in `nl-inner`, and with it outside the set
`x\nD:{}` read as one line that could not end at `:`. Inside the fork of the
optional budget in `!X:A L1< x\nD:{} >`, that failure killed the reading that
takes the budget, and the predictive engine answered the body without it where
Earley keeps the budget. On the @lexical views the same loop is a stop-set that
runs longest, a site of its own.

The set is the rule's **audit FOLLOW** (`Follows.audit`). That is the soft
fixpoint, minus one kind of loopback: a repeated reference, at most once
required, to a *unit run* (`predicates.unit_runs`). A unit run is a rule with
one arm, every item over one reference-free atom `B`, and minimums that sum to
one, so it derives `B{1,M}`. Each reading of its next occurrence is `B`
followed by complete occurrences, so taking `B` covers whatever the stop side
goes on with, and the split rule's take stands unasked. Under
`y ::= "a" "a"?` in `y+` and `x ::= [a]+` in `x+`, auditing that `a` made the
terminal loop bail where the split rule answers. Any other loopback stays
audited. `x ::= [ab] | "ab"+` in `x*` can begin its next occurrence with `a`
alone, and another `ab` does not cover that. Forced, the take read `;aaba` as
`a, a, b, a` where Earley reads `a, ab, a`. Requiring two occurrences (`w{2,}`)
keeps the loopback too: the take can leave too few.

At run time the boundary's class (`Verdicts._beyond_class`) reads what
follows up the live chain: each enclosing frame's rest from the item it
stands in, and, where that item repeats, its next iteration, as
`stop_side_dead` already read it. Without it, a later line's `nl-head` stands
inside `inline-content`'s repeated `("\\" "n" body-line)`, its stop read as
dead at `\`, and the run took the separator: `!R -:\na\nk= >` declined, and
under a budget the reading without it survived as a wrong model.

## A semantic stop-set that escapes into soft FOLLOW is attempted, not failed

**Decision:** where a semantic rule's stop-set escapes into its soft FOLLOW, and
neither the noise-greedy licence nor its run's end settles it, the conflict note
is covered by the attempt licence (`conflicts.file_attempt_loop`), as an
ungatable loop's note is. The rule becomes a fail-island only where the decider
withholds `ATTEMPT`.

**Why:** a fail-island makes every reference decline to the gated engine. The
attempt licence takes with rollback and audits each character the stop side can
also go on with. That set holds the escape gap, so the over-eat a fail-island
guarded against (`x ::= [a-c]*` before `"ab"?`) is never taken unasked. Against
the soft-tail audit tree, 1,258 fuzz parses that declined build Earley's model,
and none builds a wrong one.

The escape check still reads the structural tail. With the rule's audit FOLLOW
there instead, vyx's `nl-head` escapes on the @lexical views. That repairs the
budget witness, but it costs answers everywhere:
- as a fail-island: 4 new wrong fuzz models, and 344, 344 and 244 of 450 vyx
  packets declining on @lex, @lex-ns and plain;
- attempted: 6 new wrong fuzz models, an arm choice Earley refuses, and 99, 99
  and 94 vyx packets declining.

So the @lexical views of `test_vyx_budget_body.py` stay pinned with a strict
xfail.

## A reading that splits on an attempted iteration's ends keeps the loop's stop

**Decision:** inside a live set's reading, an attempted iteration whose whole
sub-run is an island with several followable ends (`Verdicts._iteration_ends`)
splits into one child per end *and* the loop's stop side at the iteration's
start, unless stopping is dead there. That is the same test
`_attempt_choice` asks of a single completion (`_stop_dead`).

**Why:** outside a reading, the kept end goes back to `_attempt_settle`, and
`_attempt_choice` then asks take or stop. Inside one, every child was already a
take, so the stop was never a reading. Under `root ::= x? ";" "a"* | ";"? z+`
with `x ::= [a;]+ z | z+`, root's attempted first arm reaches `z+`'s iteration
at `;` with the ends `;` and `;a`. Without the stop, the arm cannot read its own
`;`, so it rolls back, and the second arm is built for `b;a`, where Earley
refuses. `_attempt_choice` keeps its own inline read of the test (its
hottest path); `_stop_dead` serves the cold split.

## A greedy split whose iteration can fail where a follower starts is attempted

**Decision:** a loop that would be granted GREEDY_SPLIT keeps it, except
where its iteration can fail after its gate admitted it and an optional
follower of another atom, before the first required item, shares the loop's
FIRST (`conflicts._iteration_meets_a_follower`). Such a loop gets the attempt
licence for its own iterations: each one is a sub-run that closes the loop
when it fails, audited where stopping goes on too. The rule is not made an
attempt rule. A one-character class atom keeps the split, because its iteration
cannot fail once admitted.

**Why:** GREEDY_SPLIT compiles to a plain stop-set, which commits an iteration
on its first character and fails the arm on a later mismatch inside it. Under
`root ::= "ab"* [ab]* | y* "ab"+`, `"ab"*` took the first `a` of `aab`, met
`a`, and the attempt over root's arms read that failure as the arm's miss. The
second arm was then built where Earley refuses. Denying the split instead sends
the loop down the demotion cascade. That reaches a structured-noise gate that
skips a nullable optional that derives, which is a wrong model. An empty audit
set, a greedy take with rollback, brings the wrong models back. The audited
attempt costs answers the take policy gave: those parses decline, and the public
parse returns Earley's model.

## A gate that reads a run whole is a leftmost-longest licence

**Decision:** a structured gate that skips a run of rules before it peeks
(`SG_SCAN`, `SG_PROBE`, and the empty-arm gate built on them) is issued only
where the parse's decider grants `SCAN_SKIP`, which `LEFTMOST_LONGEST` does.
Elsewhere the analysis tries the remaining tiers, and a decision none of them
separates is a conflict, as any withheld licence leaves it: the rule islands,
and the gated engine answers. A program compiled for leftmost-longest is
unchanged.

Every gate kind, and whether its answer assumes the decider:

| gate | decides by | assumes leftmost-longest |
|---|---|---|
| `GATE_STOP`, plain | FIRST against the continuation, disjoint | no — one side is viable |
| `GATE_STOP`, applied over an overlap | the loop's first exit | yes — `STOP_SET`, `NOISE_GREEDY`, `GREEDY_SPLIT` |
| `GATE_KWIN`, k-window and FOLLOW-window, loops and arms | exact windows, disjoint | no — one side is viable |
| `GATE_PEEK`, loops and arms | the first character past a run of the noise alphabet | no — the run is nullable noise either side may hold, and only one side's content can follow it |
| `GATE_SCAN` `SG_MATCH` | a whole instance of a non-semantic rule here | no — an over-take re-splits noise only, so every carving builds one model |
| `GATE_SCAN` `SG_SCAN` / `SG_PROBE`, and the empty-arm gate | the first character past a run skipped whole | yes — `SCAN_SKIP` |
| `GATE_ATTEMPT` | an attempted iteration audited | yes — `ATTEMPT` |
| `GATE_GREEDY` | where the split rule lets the loop stop | yes — `SPLIT_GREEDY` |

**Why:** the run a scan gate skips is made of rules that may be semantic and
whose characters may begin what follows the run, and the skip gives nothing
back. `doc ::= sec+ tail?` with `sec ::= part* sepr` and `part ::= [a;]` gates
`sec+` by skipping a whole `part*` run and peeking for the separator; under a
decider that keeps the shortest first slot, `;;` is two sections, and the
skip eats the second section's separator. Leftmost-longest carves the run as
the skip does only where the run it skips whole is the run its first slot
takes: the gate is refused where the take set overlaps the FIRST of the run's
roots (`structured._scan_from`, `_run_first`), because a take can then begin
at the cursor, or inside the run after a shorter noise prefix, and the peek
past the whole run misses it (`root ::= x? z? "b"`, `x ::= "a" | z "c"`,
`z ::= "a"` on `ab` built `Z('a')` where the first slot takes `x`). SECTIONS
itself gives up its gate under that condition — its take `;` is a character
`part` starts with — and keeps every answer: its loop falls to the attempt
tier, EQUAL 120 and DECLINED_REFUSED 6 over the words of `a`/`;` up to six.

## A boundary's two parses are ranked as Earley ranks them

**Decision:** a boundary whose two sides build different values asks the
decider, in one place (`Verdicts._kept`, `decide.rank` of each side's
carving), about the first step the sides carve apart, read the way the gated
engine reads a carving:

- **The shallowest node that differs.** Each copied frame's completion is
  recorded in a ledger; the first depth whose entries differ names the node,
  and its parent's step into it is compared. A loop is a node in Earley, so
  the parent's own recorded end of the item comes first, then the child's own
  end. A child the ledger cannot read is ranked by the step its parent
  recorded instead.
- **Steps are compared raw.** A node's step that ends where the one before it
  did is still a step, as Earley's chain boundaries are. The one exception is
  an iteration at a boundary whose loop had taken nothing: it may be
  zero-width, which the loop's carving drops, so it forks. It cannot be where
  a frame from the iteration up passed a mandatory item that reads text — a
  literal, a class, or a reference to a rule that never matches nothing, which
  is a clone without a `default` — so there the step is ranked: a later vyx
  line, whose iteration read the `\n` separator before its run forked, is
  ranked like the first.
- **An open child** at a convergence ends somewhere in the sides' common
  future; it is ranked only where every end it can reach ranks the same way
  (`_kept_open`), whatever the decider. Leftmost-longest's slot is the end
  itself, so the first reachable end answers for all of them; any other order
  is asked at every end the step can reach. A carving choice is the decider's
  and is answered on the predictive engine, however many ends there are.
- **An island with two followable ends** raises `IslandEnds` carrying each
  completion, and its holder (a frame's item, an attempted iteration whose
  whole sub-run is the island, a steal) builds one side per end and ranks them.

**Iterations are ranked under leftmost-longest only.** Earley desugars `X+`
to `X | X X+`, and for any other decider its order over a repetition is not
the order of where the first differing iteration ends, so under any other
decider those sides fork and the gated engine answers. An island's two ends are
ranked under every decider: the gates that read a run as leftmost-longest
carves it are that decider's licence alone (the entry above), so no side is
killed by a reading the decider does not share.

> **Superseded in part** by the live set: every reading keeps its ledger from
> the split that made it, and a rank reads the readings at hand — the
> re-drive and the retry described below are gone.

Completed sides the rank cannot read, or reached through a guess inside a
side, fork under every decider; no take is kept for them. The guess is settled
by a verdict of its own when the forked verdict is asked again (`_retried`),
and a rank keyed on the decider's type stays only where it is the order's own
semantics: a repetition ranked by where its first differing iteration ends.

**Why:** two parses that both complete differ in where some node ends, and
Earley keeps the decider's carving of the first such node top-down. Ranking by
anything else — the side that took, the longer side overall — answers a
different question, and the PDA's model would differ from the gated engine's
under the same decider.


## An attempt's arms that end apart are ranked by the decider

**Decision:** the attempt audit no longer refuses an admitted arm that ends
somewhere else than the winner and could compose. Each such arm is a side, as
an island's completion is: the live stack forked with the arm's values in the
reference's item and the cursor past it (`Sides._extent_side`), and the sides
meet in pairs through the boundary verdict (`Verdicts._kept_pick`, shared with
an island's ends), so the decider keeps one. Two arms over the same span are a
question of value: one value lets the winner stand, two refuse.

The site where a non-nullable arm's FIRST meets the continuation beside an
empty arm (`o ::= "a" | "x"?` before a `tl` that may start with `a`) is no
longer a greedy pick: it is an arm conflict, tried in order like any overlap,
and the ordered-attempt licence covers it. `GREEDY_ARM`, the licence such a
pick never earned, is deleted.

The audit refuses still where no side can be built: no item of the top frame
owns the attempt's sink, the run is not over the whole document
(`RunScope.whole` — a delegate's sub-run, whose root may end anywhere in the
island's window, or a truncated text), a side's nesting allows no verdict, or
the verdict forks. The gated engine answers those.

**Why:** which arm takes the text is where some node ends, the decider's
question, and Earley answers it by the decider. The greedy pick took `a` for
`o` on `abc`, where the first slot longest gives `w` all three characters
with `o` empty, so the PDA built a model Earley does not. An audit that
refused every cross-span success was correct but sent each such choice to the
gated engine; ranked, they stay on the predictive engine.

**The trace** keeps no scan for a candidate's text — an attempt entry's or a
boundary side's (`WatchedKernel._aside`) — so a derived run's scans still tile
the document now that ranked candidates run before the commit.

## The split keys on the decider's order; islands and delegates on the parse's

**Decision:** the parallel split is asked only under a `LeftmostLongest`
decider, whatever it grants; any other order parses the document whole
(`orchestrate.split_model`). Its plans, and the determinism speculation reads
off the leftmost-longest analysis, are facts about that order's answer, and a
leftmost-longest decider granting fewer licences has the same answer: its
chunks parse through the program compiled for its grants, and the stitched
model is the sequential one. An island's sub-parse builds its trees under the
parse's decider and ranks its followable ends by it. Its delegates are
compiled under the program's grants (`DelegateSource.grants`), and a delegate
is conflict-free with no extent picked by policy (`is_delegable`), so no
delegate holds a shortcut its decider does not grant.

**Why:** a cut is sound when the stitched model is the one the whole-document
parse would build, and which model that is depends on the order alone; the
grants decide only which shortcuts reach it. Keying the split by grants would
refuse a split that is sound, and keying it by nothing would cut a shortest
parse on leftmost-longest boundaries.

## A chain with one family at every key is read without the level DAG

**Decision:** `splits.leftmost_chain` first walks the chain as `sole_chain`:
one bucket read per key, each holding exactly one family. Only the first key
holding several families sends the read to the level DAG (`_descend`, `_prune`,
`_floor`, `_choose`). A build with no choices pinned (`FastTree` with
`choices=None`, the island's tree build) calls `sole_chain` itself, with the
arm base and tier rather than a `ChainSpec`, so a handle allocates no spec;
and a sole chain spends the pins at the keys it passes, as `_descend` does.

**Why:** on such a chain every level of the DAG is one key with one edge, so
every decider's answer is that path; nothing is chosen. The tree build always
resolves through `leftmost_chain` (it passes a choice map), so before this
change every handle of every parse paid for a DAG of dicts, a prune, a floor
and a generator `max` per level. That cost 14-20% of an Earley parse's CPU on
every roster grammar, and the Earley models are byte-identical.

## A worker's replica is a private copy, made by one walk of its own

**Decision:** a replica's compiled artefacts are made by a structural copy of
the original's, `executable.private_copy` (over `PrivateCopy`), never by a
second compile. `ModelExecutable.copied` is its entry for an artefact built
against a binding, and passes the binding's remap. An island's Earley tables
never reach a binding and pass none. Each artefact is compiled once, on the
original, under its own key's lock (`caches.once`), which is taken only on a
miss.

**Why a walk of its own:** no existing mechanism copies a compiled program.
The duplication check found four candidates, and each fails:

- `ModelExecutable.replica()` is shallow by design: a fresh executor over
  shared, read-only projections.
- `admission.frames_copy` copies a runtime stack and nothing reachable from
  it.
- `copy.deepcopy` returns functions as atoms before it reads its memo on 3.14,
  so a program's baked closures would stay the original's.
- `ir/identity.py` walks a value's graph under one stated child definition to
  census it; it reads, and builds nothing.

**What the walk keeps, and why it rebuilds IR values.** The walk keeps only
what is the process's: what a lexic module or class names (constants compared
by identity), atoms, the C types it names (`re.Pattern`, through its own deep
copy), and singletons. It refuses any other C type. It rebuilds IR records
through their own `rebuild()` and makes scalar IR leaves anew, because the
tables a parse reads hold them. Shared, they cost a copy 5% of an Earley-heavy
split's wall against a recompile.

## A k-window selection is filed by first character where that cuts a window

**Decision:** `gating.window_select` builds an alternation's k-window selection.
Where some character a first window position names would test fewer windows
than all of them, it returns a `FiledWindowSelect`: the entries cut, in order,
to the windows each such character can begin, plus one cut for every character
no first position names. Selection then asks only those windows; at end of
input it asks them all. Where filing cuts nothing, the plain `KWindowSelect` is
kept. The filed selection spells the two passes over its cut entries rather
than calling the plain one's.

**Why:** most windows a selection tests fail on their first character (on
markdown's PDA parse, 1,698 of 2,584), so a character can rule out windows
before any is tried. Filing costs a length test and a dict lookup per
selection, which a selection that cuts nothing would pay for no saving; the
call into the plain selection cost about what a one-window cut saves, which
is why the loop is spelled twice.

## A pool's workers copy a reused pair together, before the next split's pieces

**Decision:** a split records the pairs its workers met for the first time, so
still read through the original, keyed by the pool and the document's own
executable view (`replicas.settle_first_meetings`). When that pool next splits
through the same view, every worker first takes its own copy of each recorded
pair: one `pool.map` task per worker, all waiting at a barrier so no thread
runs two, before any piece is dispatched (`replicas.warm_due`).

**Why:** a copy is earned by reuse, and WHERE it lands must not depend on
scheduling. A thread copying at its own second meeting copies in whichever later
split it next serves, inside that split's pieces, so on a short-lived process
(the benchmark worker's handful of splits) a copy could land in any pass, timed
ones included. Keyed by the document's view because the pairs ARE that view's —
every piece parses through it — so they are released with it, and a document
thread that has gone never has its pairs copied for the next one. That also
keeps a one-shot split (a long grammar source in `compile_text`) from having
its pairs copied for an unrelated parse, which is the retained-copy cost the
reuse rule exists to avoid. The pool is held weakly and its entry dropped when
it is collected. The settle reads a snapshot of the first-meetings memo, and
the warm a snapshot of the islands its origin holds: other threads file into
both at the same time. A warm never decides a parse: a copy that refuses ends
it and the split runs as without it, and a barrier that cannot fill breaks
after `WARM_WAIT`; both are counted (`replicas.warm_census`).

## An entry the selector walk cannot decide pushes its arm straight

**Decision:** a clone with one gated arm, no default and no other selection
(no dispatch, attempt, wide or struct gate) carries that arm as
`FlatClone.entry` when the arm's first item refuses every other lookahead by
itself at the same position: a mandatory terminal, or an exactly-once inline
value-string reference to a clone with no empty match and no longest take
(`specialize.passes.mark_entry`). `_enter` reads `entry` where the selector
walk would start — after the dispatch chase, the attempt, the gates and the
leaf run, none of which an entry clone takes — and pushes the arm without
slicing the lookahead or walking `selectors`; a leaf's frame-less run reads it
the same way. A dispatch chase never reads it: there it could only answer
`None`.

**Why:** the walk over one selector can only find that arm or refuse, and the
refusal is the first item's own, at the same position, so the walk was a
second asking of the item's question on every structural entry. A longest
take is excluded because its miss can ask an island the selector would never
have reached.

## The calling thread takes back the items no worker started

**Decision:** once a `WorkPool.map` caller's `beside` share returns, the
calling thread cancels submitted items no worker has started (`Future.cancel`
succeeds only on a queued item, so each runs exactly once) and runs them
itself, latest first, marked by `taking_back` so `worker_parse` reads the
submitting thread's own view rather than minting a worker copy for it. Only
maps given a `beside` do it, and only as many items as the phase leaves
workers without one: a phase with an item for every worker takes nothing back.

**Why:** the calling thread works through its share while the workers wake,
so on a pool as wide as the machine one woken worker can wait milliseconds for
a CPU before taking its item, and the split waits on that one piece. The
calling thread is the thread certain to be running then. It only ever fills a
place the phase left unused: on a pool with an item for every worker (four
pieces on four CPUs) a taken-back item would run on a CPU a busy worker needs.
A map without a `beside` leaves the calling thread idle, so its workers get the
CPUs.

## A run that cannot refuse is one pattern

**Decision:** a span-tabled run whose arm is one char class with no mandatory
iteration and a stop gate (`specialize.passes.run_pattern`) is installed as a
pattern arm of its own code, `OP_RUNPAT`: `[gate]{0,hi}` plus the run's stop gate.
`run_span_once` answers an empty run by its first character and matches any
longer one in one C-level call. A run with a mandatory
iteration, or any gate but a stop set, keeps its loop.

**Why:** such a loop takes characters while the gate admits them, up to its
bound, and can never refuse, which is exactly what the pattern matches — so
the span is the same on every input and no refusal's words change. The loop
was a Python iteration per character of every whitespace and text run.

## A stop-gated value loop reads its gate in place

**Decision:** the tabled loops (`match_chartable`, `match_runtable`) and the
value-string loop (`KernelExecutionMixin._match_vstr`) test a stop gate inline,
by the same membership `gate_take` applies to it, with its kind and set bound
once before the loop, and call `gate_take` only for the wider gate kinds.
`match_cc`, `match_lit` and `_quant_step` already read a stop gate this way.

**Why:** a stop gate is one set membership, and these loops asked it through a
call on every iteration, which was most of what a short iteration cost. The
expression is spelled at each loop rather than shared because sharing it is
the call being removed; `gate_take` stays the definition every wider gate and
every cold caller uses.

## A span-tabled loop goes straight to its loop

**Decision:** `_match_vstr` sends a span-tabled target (`runarm` set) to
`match_runtable` itself; `match_chartable` no longer forwards one.

**Why:** the forward was a call per occurrence that decided nothing — a second
dispatch on a fact the caller had already read.

## An entered span-tabled leaf goes straight to its run

**Decision:** `_leaf_run` sends a `value_str` leaf that carries a run arm to
`run_span_once` itself, instead of through `vstr_once`.

**Why:** such a clone's answer is its span table, so `vstr_once` read a
lookahead character it never used and forwarded the call. An entry through a
dispatch chase (`record ::= event | span` looped by its parent) paid that call
per occurrence. `vstr_once` keeps the same forward for the callers that reach
it with such a clone.

## A dispatch over span-tabled clones is matched inline

**Decision:** the `OP_VDISP` licence (`vdisp_landing`) admits a landing on a
span-tabled `value_str` clone (one carrying a run arm), beside the terminal-only
ones, and `vdisp_once` sends such a landing straight to `run_span_once`.
`_match_vdisp` reads its stop gate in place, bound once, as the other value
loops do.

**Why:** a span-tabled clone already runs frame-lessly — the leaf licence grants
it on the same terms — so a loop over a dispatch of them (`record ::= event |
span | note`, each `@lexical`) paid an `_enter`, a `_quant_step` and a leaf run
per occurrence for a match that cannot descend. Inline, an occurrence is the
chase and the run.

## A leaf whose walk decides nothing runs its one arm

**Decision:** a leaf's frame-less run (`_run_leaf`) reads `FlatClone.entry`
before walking its selectors, and `mark_entry` grants an entry to leaves on the
same licence as to framed clones.

**Why:** the licence is about the walk, not the frame: one selector, no
default, a first item that refuses alone. A leaf opening on a literal (json's
`string ::= quote chars quote ws`) walked its one selector on every occurrence
for an answer the first item gives anyway.

## A descent loop asks its wide gate straight

**Decision:** `PdaKernel._quant_step`, which settles a stop gate and an attempt
in place, asks every other gate kind through `gating.wide_gate_take` directly,
not through `gate_take`'s kind dispatch. `scan_gate_take` reads its post-noise
take-set inline.

**Why:** both were a call per loop decision that decided nothing — the dispatch
re-asked two kinds the caller had ruled out, and the take-set test is one
membership. On a noise-structured grammar the descent loops ask a scan gate
about once every four characters.

## The driver calls `_complete` for every completion

**Decision:** `PdaKernel._drive` completes every frame through
`KernelExecutionMixin._complete`, and reads every sink through `_sink_for`;
neither is inlined into the loop, and `_drive` carries no lint suppression.

**Why:** inlining was built and measured, and it does not pay on every grammar.
Completing the composed sequence case in place (`BUILD_SEQ`, a composed build,
the arm at full width, no inherited values), gated once per drive on
`_complete` being the mixin's own, ran arithmetic, json and nested 3–5% faster,
but island-earley 1.5–4.6% and backtrack 1.2–1.6% slower, above the harness's
own A/A spread on those rows. Those grammars complete no frame in place; what
they pay is the driver's size. The same body with its inline paths made
unreachable cost every measured cell 1.2–2.2% in process, with no executed
work, so a block in the loop must save more than it adds on every grammar, not
on average. Inlining the sink read beside it was a net loss on vyx and json's
PDA seat, and asking the gate per completion instead of per drive cost
arithmetic about 1.7%. A change that makes `_drive` smaller is measured as its
own cut; the inlined completion is not a reason to make one.

## An item's char-class run is matched by its count loop

**Decision:** `match_cc` takes a char-class item's run one character at a time
on its polarity loops, bounded by its count, and nothing else: no compiled tail,
no inline bound, no second stage. The one pattern-matched run is the run arm
that cannot refuse (`OP_RUNPAT`, above).

**Why:** a tail for an item's run — `[gate]*` matched in one call past an
inline bound — was built in four forms and measured against the count loop, and
none pays on every grammar. Runs are mostly short (arithmetic's one character
or empty, nested's empty, vyx's two to four, csv's and markdown's five to eight),
the long ones 17–32 characters (announced, split-nullable, wrapped-unit).
Anything the call sets up — a stop, a bound read, a first-character preamble —
costs the short-run grammars 0.5–2%; a tail at a small bound sends five-to-eight
runs through the call; a bound of 32 loses the long runs' gain. The best form,
a count-free loop to 8 characters with a stop computed only past it, read
0.95 on the long-run rows and about 1.00 elsewhere in process, but the lint caps
on `match_cc` put the second stage in its own function, and that call is paid
by exactly the runs that carried the gain: in subprocess, mixedends' PDA seat
ran 1.050, markdown 1.024, lexruns 1.013–1.023, and the long-run rows kept only
0.96–0.98. A run arm's tail without the item's is `OP_RUNPAT` under another name,
so neither ships alone.

## A one-root noise skip is its run pattern

**Decision:** `scan_gate_take` skips a scan gate's leading noise with
`scan_run` — the root's compiled possessive run, one match — when the gate races
one noise root, and with `scan_run_any`'s per-step loop only when it races
several.

**Why:** `scan_run_any` lets the LONGEST of several roots win at each step,
which one root cannot need; as a loop it paid a match per step and one more to
find the run's end, two for the commonest run of one instance. On gbnf-meta
every scan gate races one root, 0.25 gates per character, 96% of runs one
instance long. A pin holds the two forms to the same end for every regular rule
of the GBNF, ABNF and EBNF self-grammars over the corpus's own files.

## A pair stands only where every site of its characters delimits

**Decision:** both scans derive an opener/closer pair only when every site
spelling either character is a delimiter of a standing pair's arm, and a fallen
pair's delimiters are stray sites too, so the check repeats until no pair falls
(`roles.derive.standing_pairs`, one fixpoint for both). The window scan's `roles`
counts sites with `anchors.anchor_site_counts`, the same site walk that
certifies anchors. The region scan's `regions.pair_rules` asks
`interiors.stray_spellings`: it reads every site reachable from the start
outside the certified interiors it skips, so `[` inside a string's `[^"]`
is not stray, and a punctuation rule's literal (`begin-array ::= ws "[" ws`)
delimits while every read reference to the rule does. An opener two pairs
claim delimits neither.

A consequence: no character is both a closer and a separator, since a
separator's site never delimits an arm. The walk's branch for a closer that is
also a mark is unreachable from any grammar.

**Why:** the scan counts depth one character at a time over the whole text, so
a closer also spelled elsewhere — `>` as the tail of `"=>"`, or as a comparison
— moves the count where no bracket closes. The pair was derived from its arm
alone, so such grammars carried a depth count that was wrong on their own text.
No case tried changes its model or its engagement without it. Over the benches (three
compiles each) and the ground-truth corpus no pair changes; among the split
tests' grammars two lose theirs, both with a stray site (`ROUTED_GRAMMAR`'s
`\n`/`>`, `_CLASSY`'s `[` inside `"<["`). The region scan counted its pairs
the same way: `pair ::= "(" [a-z),]* ")" | …` read the `)` of `(a),b)` as the
pair's end and cut on the comma after it, returning a different model.

## A start rule's own bracket divides like any other

**Decision:** a region whose rule is the start rule is divided and stitched
like any other. Its node is the whole result, so the stitch lays the merged
items over the shell's own model instead of splicing them into an owner
(`merge._shell_routes`: the region that opens the document with the shell's
own class).

**Why:** `root ::= "[" value ("," value)* "]"` and `root ::= arr` over the
same bracket derive the same strings, and only the second divided — the region
filter dropped every start-rule region because the stitch had no owner to
splice it into. A language-preserving wrapper flipping the split is a
privileged formulation. A recursive start rule's nested regions open later in
the document, so they keep being spliced into the region that holds them.

## A delimited rule hides only what lies inside its delimiters

**Decision:** the ownership proof (`stitch.safety.owner_excludes`, and the
terminator proof beside it) hides a paired or interior rule from a mark only
when nothing it spells OUTSIDE its delimiters can spell that mark: whatever an
arm spells at depth 0 of a walk over the rule's own openers and closers (an arm
may close and reopen, `"(" a ")" "," "(" b ")"`), around an interior region,
or anywhere in an arm that delimits nothing (`safety._protected`, mark by
mark).

**Why:** a scan owns a delimited rule only between its delimiters. A rule that
closes and keeps going — `row ::= "{" … "}" ("," note)*` — spells the list's
own separator at the list's depth, and hiding it wholesale licensed a cut on
the comma before a note. The pieces then parsed, and the stitch rebuilt the
note as a list item: the split returned a different model with the same text.
The proof, not the stitch, is where this is decided; the stitch's boundary
reparse builds a node from a drawn witness and proves nothing about the real
text at the cut.

## A region's plan is the plan of the arm its bracket opens

**Decision:** a divided region's plan is derived for the rule that holds its
bracket ARM, resolved from the rule it was found under and its own opening
character (`stitch.plan.bracket_rule`).

**Why:** regions are found over the authored grammar, where one rule may
bracket several ways beside other arms (`val ::= "[" … "]" | "{" … "}" | num`);
the codegen grammar hoists each multi-item arm into a single-arm rule of its
own, and a plan binds to that rule's class and slots. Asked for the authored
rule, the plan found two arms of references and declined, so a bracket that
shares its rule never split while the same bracket in a rule of its own did.
The opening character picks the arm, so two bracket arms in one rule each
divide under their own plan.

## The speculation licence reads the PDA's EXTEND, built once per analysis

**Decision:** the exclusive-opening clause of `parallel/plan/speculation`
reads `analysis/extend/lengthen.rule_extensions` over the one `GrammarAnalysis` the
determinism clause builds, and runs last, after determinism, vanishing and
visibility, so only a unit every other clause passes asks for it.
`rule_extensions` builds EXTEND once per analysis, on the first ask, and keeps
it in `Follows.extended` beside the FOLLOW windows; the stop-set settle, the
island steal, the left-recursion fold and the licence all read that one copy.
The walk the clause read before (`continues`) is deleted.

**Why:** `continues` was not a sound EXTEND. It misses an extension that
re-reads the prefix: `r3 ::= [ab]* "ab"` lengthens `ab` to `abab`, and the
walk answered nothing, and on chess.gbnf it licensed `move` although `Nd2` and
`Nd2f3` are both complete moves. `rule_extensions` is the least fixpoint, sound
by induction, but coarser: on a repetition whose iteration's EXTEND meets its
own FIRST it falls back to the rule's ALPHABET. Over every bench compile and
the ground-truth corpus, the 24 units a planner asks are licensed identically
(one licence, `#` on announced's `section`), and 6 unplanned units (json
`member`/`object-item2` in three flavours) keep `"` through a shift confined
to a run (below). Chess `move` is the licence the swap revokes, and its pin
parses both moves.

## A sequence's EXTEND is bounded at its leftmost shifting item

**Decision:** `seq_extension` scans a sequence's items from the right, keeping
each item's EXTEND while everything after it can vanish, and noting every item
whose EXTEND meets the FIRST of what follows. Of those, the leftmost whose
boundary can really shift (`_may_shift`) bounds the rest: the sequence's
EXTEND is the kept part plus the ALPHABET of the items from that one on. With
no such item, the kept part is all of it.

`_may_shift` answers at once where a longer last occurrence of the item (its
atom's EXTEND, or the atom's whole ALPHABET where occurrences may split
another way: `_splits_alike`) meets what follows, or where what follows can
vanish. Otherwise `KWindowFirst.shifts` asks FIRST_2 windows (the solver
rides `Extensions`, and reads each item's windows once across the fixpoint's
passes, keyed by the items themselves: a caller may pass a transient list): some window of what follows must `collide` with a window of the
item's surplus followed by what follows (`extend_follow`). The surplus is up
to the count's upper bound of whole further occurrences, or a longer last
one. A window the solver cannot see past is compared on what it knows.

**Why:** take `u` and `uw` in the sequence's language, and the first item
where two readings of them differ in length; before it, they coincide. If the
longer reading there is `uw`'s, its item is `u`'s plus a surplus `x`, and `u`'s
rest is a prefix of `x` followed by `uw`'s rest. If it is `u`'s, swap the two.
Either way, unless `u`'s rest is empty, the surplus's first character is in
the item's EXTEND and in the FIRST of what follows, which is the overlap the
scan notes, and the rest is prefix-compatible with surplus-then-rest, which is
the window test. If the rest is empty, `w` extends the item itself with a
vanishing suffix, which the kept part counts. And `w[0]` stands at an offset at
or past where that item starts, so the ALPHABET from the leftmost shifting
item on bounds it. The alphabet of the whole sequence, the bound this replaces,
held every character before the first shift as well: chess `nonpawn`'s piece
letter, and so its licence. The window test frees an item whose surplus cannot
begin what follows: chess `pawn`'s `([a-h] "x")?` against a square `[a-h]
[1-8]`.

Two-occurrence and lengthening surpluses are each needed: `x ::= [a-c]* "b"
"a"+` shifts only through two further occurrences (`ba`), and `x ::= y* "b"`
with `y ::= "a" "ab"?` only through `"a" "a"` re-read as `"aab"`, whose `b` is
neither in `y`'s EXTEND nor its FIRST. Both are pinned against the enumerated
language in `extend/test_lengthen.py`, with a random-rule soak behind them.

## A shift confined to a run adds no ALPHABET (R3)

**Decision:** where two readings may part at an item whose surplus K meets
what follows, `seq_extension` keeps the ALPHABET fallback out when the shift is
confined to a run. A run is `C*` over one character set, directly or as a unit
rule's sole item (`extend/runs.is_run`). The conditions, read off the grammar
and the maps alone:
- the rest begins with runs of a class S covering K (`leading_run`);
- every string of the rest beginning in S is a droppable S-prefix, then a
  character outside S (`led`), and `heads` are those characters;
- every extension of the item beginning in S is all S, or leaves S on a
  character outside `heads`: the item's TAILS miss them.

The same reading frees a repetition whose iterations re-split
(`item_extension`, the rest being one more iteration), and two arms sharing a
first character (`arms_extension`, `runs.apart`: both led by the shared run,
heads disjoint). `led` and `heads` read an arm followed by the rest, never a
further occurrence: an arm reaches what follows it only through items that
vanish, so the item is nullable, and its remaining occurrences vanish exactly
when the rest does and read the same arms again. TAILS is a least fixpoint per
rule and run class
(`_tails_ruleref`): one ask's solve reads each key it meets depth-first, and
passes settle only a cycle among them. Verdicts carry across the EXTEND passes;
a False one is kept for good, since it falls back to the sound bound. Once the
maps stand, every True one is re-asked on them (`_still_confined`), and the
build ends when all hold.

**Why:** let `uw` be the longer reading at the item, so the item's text is
`u`'s plus an extension x, and `u`'s rest β is a prefix of x followed by `uw`'s
rest. If x is all S, β is an S-run then a non-S character (led), which cannot
fall inside x. So β is x then β with part of its leading run dropped, still a
string of the rest, and `w[0]` is in the rest's EXTEND. If x leaves S on c, β's
first non-S character would be c, which TAILS against `heads` rules out. The
mirror case is the same. Any fixpoint of sound rules is sound by induction on
derivation height, so carrying a verdict is safe once the final maps confirm
it. What R3 buys: the 6 json units keep their licence, and 26 rule EXTENDs
shrink over the ground-truth and bench grammars (json's 8 rules × 3 flavours,
commands' `entry` and `root`); none grows. What it costs is analysis time,
never a timed parse: ground-truth json.gbnf's EXTEND build goes from 2.78 to
6.71 ms, vyx's analysis gains 2.1 to 2.3 ms of 91, and a grammar without a run
pays only the gate (one in-process A/B against the base, every bench row and
seat). Pinned in `extend/test_lengthen.py`: three tightenings and seven
near misses, each against the enumerated language. One near miss holds on an
early pass's maps and fails on the final ones, so only the closing re-ask turns
it. A TAILS cycle there settles to its least fixpoint. Further pins are in
`extend/test_runs.py` and `test_speculation_licences.py`'s run witnesses.

## A bound field's document order is read, never assumed

**Decision:** a rule's bound fields have two orders and each has one reader.
`RuleMap.fields` (and the `__binds__` table synthesis builds from it) is the
constructor's DECLARATION order — required first, optional after — and
`RuleMap.in_slot_order()` on the binding view, `GrammarModel.child_order()`
(`.names`, `.slots`) on a class, are the DOCUMENT order, by item slot.
Whatever means "as the source spells it" reads one of the two; nothing sorts
the table again or reads `fields` as if it were the source.

**Why:** templating read `fields` as document order in two places. With an
optional key (`pair ::= key? "=" val`) the key is declared after the value, so
`MapShape.for_entry` swapped them and a template kept nothing; with an
optional field before a required one (`sect ::= "{" extra? pairs "}"`) the span
collect read the later entries first, and the first value of a repeated key
was the second in the document. Both answered differently from a language-equal
formulation holding the optionality in a rule of its own.

## Earley's FIRST is one set of term ids; a run's unit is an exact class

**Decision:** `tables/builder.first_ids` computes, per rule, the term ids it can
begin with: one exact fixpoint, stored nowhere. The seed gates read it as
characters (the union of each terminal's listed first chars, poisoned when one
is unlistable), the same gates their old char-set fixpoint built. The run
proofs (`earley/lexruns.py`) build FOLLOW over the same ids, and a run's unit is
an exact `IrCharClass` of any width and either polarity (`atoms.atom_unit`: a
negated class is its complement). The character question is asked once per
FOLLOW terminal and unit, through `atoms.may_begin_within`, on the class's own
interval cover (`IrCharClass.holds` / `meets` / `within`): a token always may.
A `RunTerm` lists whichever side of its unit is small (`IrCharClass.listed`,
the same choice `CharSet.from_charclass` makes) and scans by membership or, for
`[^"]*`, by exclusion (`Excluding`, a frozenset answering by what it does not
list), so the scan loop and every positive listed run run main's code. A unit
too large on both sides — japanese.gbnf's 21,244-member `jp-char` — tests
membership by its ranges (`Spans`, one bisect) rather than holding a listed set
per replica. A negated or ranged run's seed is ungated, as its per-char form
was. A grammar with no
candidate run does no FOLLOW work at all.

**Why:** both analyses ran their own FIRST over character sets, and any
terminal they could not list — a negated class, one wider than 4,096 code
points, a token — poisoned every set it reached, so a narrow run (vyx's
`indent ::= " "*`) stayed per-char because of an unrelated wide class, and a
string body `[^"]*` or vyx's `key ::= [A-Za-z\x80-\U0010FFFF]+` could never be a
run at all. Term ids are exact, intervals are exact at any width, and
characters are listed only where the scanner needs them. The interval questions
are `IrCharClass` methods because a unit IS a class: the dispatch carries the
node itself, and nothing beside the IR keeps a second interval vocabulary. A
newly proved run also leaves the MT anchor set (`parallel/discovery/anchors.py`,
which drops every anchor a run's unit holds).

## The rule-reference graph is asked in one place

**Decision:** `lexic.ir.grammar.graph` owns every question about the graph a
grammar's references draw: `references` (every occurrence, pre-order — the one
walk), `has_reference`, `refs_in_order`, `reach` (each rule's closure),
`reachable` (from roots, roots included) and `reaching` (to an entry); a rule
is on a cycle exactly when its `reach` holds itself, read where it is asked. Every walker and closure that answered one of
these on its own reads it: the codegen's ref test, the PDA analysis' text-only
and reference-count tests, the scanner's recognizer closure, the region
scan's reachability, the reduction's closures, the generator's recursion set,
templating's reverse closure, the variant's elision and the class closure
digest.

**Why:** eleven walkers and seven closures answered the same handful of
questions, and the reduction's closure was cut short inside a cycle — it
memoised a rule's closure while an ancestor sat on the walk's stack (`b` in
`a ::= "x" b | c`, `b ::= "y" a` reached only `a`); no reduce value was found
to move with it, because the text-equivalence walk refuses cycles itself. Kept
apart on purpose: the PDA's left-recursion detection (a left corner through
nullable prefixes, not cycle membership — `r ::= "a" r | "b"` is on a cycle and
not left-recursive), the region scan's visible-site walk (it reads `references`
for its edges and keeps its own visibility), the scanner's grey/black
topological order, and the codegen rule map's parent-alternation closures (a
different graph).

## Nullability is the grammar's one exact fact

**Decision:** whether a rule derives the empty string is `IrAst.nullable()`.
That is the least fixpoint `IrRule.nullable_among` grows from nothing, with
each atom answering for itself through `vanishes(nullable)`. Every reader
reads it:

- the PDA analysis (`GrammarAnalysis.nullable`);
- the optional-nullable lift;
- the `@non-semantic` relax;
- the Earley tables (`TableBuilder.nullable_rules`);
- the split-greedy gate (`greedy_loop_gate` takes the analysis);
- the parallel layer's `derives_empty` and `arm_empty`. These read the set
  off the grammar's one read-only `shapes.rule_table`, memoised per grammar
  and released with it, which every split analysis now reads instead of
  building a table of its own.

**Why:** five computations answered the one question, and two of them
answered wrongly.

- The analysis' `nullable_names` and the tables' int-arm fixpoint were exact
  and agreed on every rule.
- The parallel layer's walk answered a cycle "yes". On `r ::= "a" | s` /
  `s ::= r | "x"` it said both rules derive ε, though every derivation ends
  on a letter.
- The split-greedy gate's depth-bounded walk answered "unknown" on 99 roster
  rules where the answer is no.

The regular-language proof keeps its own reading (END with an empty window).
It is a property of the k-window FIRST set that proof already holds, not a
nullability fixpoint.

**What moved:** over 2,565 rules of 196 grammars (every ground-truth file,
every bench row at three seats, every grammar the split tests define), only
the walk's answer on the witness's two rules changes. Every reader agrees on
every rule, and the PDA's split-greedy licences, conflicts, attempts and
demotions are identical on every grammar. The gate's switch cannot move a
licence: wherever the old walk answered "unknown" (a cycle, a negation, a
token, depth, an undefined name), the gate's own alphabet reader had already
declined. A name no rule defines stays "unknown" there.

## The IR façade's lookup is the groups' own data

**Decision:** each IR group marker (`spine`, `action`, `grammar`, `text`)
holds a public `SURFACE`, mapping every name the group puts on `lexic.ir` to the
module that defines it. The façade keeps one of the same shape, `_SURFACE`, for
its own direct modules (`flavour`, `identity`, `reduction`). Its `_HOMES` lookup
is the union of those five and is never written by hand. The markers hold data
only: Python runs a package marker before any of its submodules, so
`import lexic` already loads all four, and a marker that imported anything
would charge every consumer for it.

A surface is keyed by name, not by module. Keyed by module, its runs of names
repeat `__all__`'s line for line, and pylint's duplicate-code check reads that
as copied code.

**Why the other two statements stay per name in the façade:** the
`TYPE_CHECKING` imports and the literal `__all__` are read by tools that see
only a literal in the module itself.

- ruff 0.15 reads no other module's `__all__`. With
  `__all__ += group.__all__`, every `TYPE_CHECKING` import is F401.
- A star re-export would satisfy the type checker. A star re-export is F403,
  in a `.py` and in a `.pyi` stub alike.
- A group `__all__` that names what the group does not bind is pylint E0603,
  and pyright reports `reportUnsupportedDunderAll`.

PEP 810's lazy imports would replace all of it, but they are not on 3.14. The
drift pins in `test_init_ir` hold the three statements to one another: module
by module and in both directions for the `TYPE_CHECKING` block, by set equality
for `__all__`, and by resolution for every name.

## A span's first derivation is read in one place

**Decision:** the char, token and island routes read a span's first
derivation through the fast build's own module, `forest/fasttree.py`:

- `first_tree(kernel, handles, decide)` returns the first accepting handle
  whose resolving fast build succeeds, in the order the caller gives, as a
  `FirstTree` (handle, tree, and that build's memo).
- `streamed_first(node, chart, handle)` is its fallback. It reads the decoded
  chart in chart order when no handle builds, and leaves the memo empty.
- `different_meaning` takes the `FirstTree`, and `remembered` folds it seeded
  from its memo instead of building the same tree a second time. A streamed
  tree folds fresh.
- The sibling comparison reads a sibling production the fast build declines
  off the chart too. Skipping it let chart order settle a tie the values
  never did.

**Where things live:** `readout` stays the read-only decode seam.
`accept_handles` and `handle_node` are readouts and live there. The two
readers BUILD derivations, so they live beside the fast build. The stream
fallback lives in `fasttree` rather than `forest.py` because it returns a
`FirstTree`, and `fasttree` already imports `forest`.

**Why:** three readers each built "the fast tree, else the chart" their own
way, and the token route refused outright on a miss.

The char route keeps its plain re-parse between the two readers: run
terminals shape the chart, a fact about the tables. The island's bail-mode
build is handed on with its memo. It reaches `remembered` only through an arm
choice, and a bail build declines on every key that packs two families, so
that memo is never replayed.

## A span's flips share one parent index

**Decision:** `ambiguity.parent_edges(kernel, root)` walks a span's link table
forward once, and `dirty_cone(parents, root, flipped)` reads each flip's cone
backwards off that index.

**Why:** the cone used to be recomputed by a whole forward walk on every flip.
That is linear in the span's link table each time, so a span that flips many
points without its value changing paid the walk once per point. The index
depends only on the root, so one walk serves every flip.

## One Earley fill; the island's span is a readout

**Decision:** `Kernel.run` is the only fill loop. It skips an empty column,
which a multi-char literal, a run terminal or a token steps over. A skipped
column is never a stop. The island sub-parse runs its window and reads the
longest origin-0 start completion off the chart with
`readout.longest_start_completion`, which is `start_completions`' latest end
and the last accepting item there.

**Why:** `longest_start_completion` was a second copy of `run`'s seeding and
column loop, differing in two ways. It skipped empty columns, and it read the
start completions as it went. The read belongs to the readout seam. The skip
belongs in `run` too. Every item a column will ever hold arrives from an
earlier column's scan, so a column that is empty at its turn stays empty. On
run-collapsed tables most columns of a long run are such columns.

## The fast build stops at a cycle and builds only complete derivations

**Decision:** the tables know whether their grammar is cyclic.
`DecodeTables.cyclic` is computed once per compile from the same-span steps
between rules: a rule steps to another when that rule sits in one of its arms
whose every other position predicts a nullable rule. A node can hold itself
only where those steps close a loop (`A ⇒+ A`).

- **An acyclic grammar** builds exactly as before: one plain loop, nothing
  tracked, nothing watched.
- **A cyclic grammar's resolving build** tracks each handle whose kids are
  still being built, together with the pins left before its own key took one.
  - **(i) A pin's unroll proceeds.** A re-entry after a pin was consumed
    since the handle opened is that pin's one-lap unroll. The inner
    occurrence is a fresh visit under the default choices, and the outer
    occurrence keeps the pinned family.
  - **(ii) The default choices take only families that complete.** The
    chain reader (`splits._edges_at`, through a `Steering` pins map that
    carries a `fasttree.Stalled`) drops a family that cannot complete beneath
    the handles still being built, wherever another family remains: its
    child cannot, or its predecessor no longer reaches dot 0 through families
    that can. A split can leave a family sound in its own child and stalled in
    its predecessor's (`a ::= y z` / `y ::= a | ""` / `z ::= "" | "x"` over
    "x", where the longest split hands `y` the whole span). Only a child over
    the same span as the handle being read is asked, so only a predecessor
    ending where the handle ends is walked: it
    completes when some family of its chain leads only to children that
    complete in turn, without meeting that handle or an open one over the
    span (an open one a pin was spent beneath since it opened is exempt: (i)
    re-enters it). The answer reads the chart alone and is memoised by the
    handles avoided.
  - **(iii) A pin no complete derivation honours refuses.** Any other
    re-entry raises the "cannot be compared" refusal, resolver or not. An
    unpinned build never reaches it.
- **Bail mode** never tracks. A cycle's keys cannot all hold one family,
  because a completed item has a finite derivation, so some key on its cycle
  offers another, and bail mode declines at the first key that holds two.

**Why every tree is complete:**

- The build emits a node only from that node's full predecessor chain, so its
  children tile its span.
- (ii) drops only families that cannot complete there: every derivation
  through one closes a cycle on the handle or an ancestor over the same span,
  and a build that memoises by handle cannot finish one. A child over a
  shorter span always completes, so no other family is ever dropped, and on
  an acyclic grammar nothing is asked. The decider ranks the remaining
  families exactly as it ranks any bucket, so the choice is the decider's own
  among the families that can complete. The meaning check reads the chains
  the build took (`FirstTree.steered`), so the family steered away from is
  one of the alternatives it compares.
- (i)'s two occurrences each come from a whole chain.
- Nothing is put in a refused key's place. The build never reads the
  derivation stream.

**The two readers draw "cycle-free" over different sets.** The build forbids a
completed handle inside itself over its span; the derivation stream forbids
any key inside itself, prefix keys included. So the value route can answer a
tree `derivations()` does not list: for `a ::= y z` / `y ::= a | ""` /
`z ::= "" | "x"` over "x", the prefix key `(a ::= y • z, 0, 0)` sits inside
itself in `A(Y(A(Y(), Z(''))), Z('x'))`, the resolver's answer, and the stream
lists only `a(y(), z('x'))`. Both are complete derivations, and the stream's
cut keeps `is_ambiguous` at 1.

**Why the grammar decides:** detecting a re-entry while building costs every
step something. A per-step check, a round counter on the hot loop and a
stack-growth test each measured 0.1–4% of the build in-process. Asking the
tables costs a cyclic grammar its tracking and every other grammar nothing.
None of the bench rows is cyclic.

**Why the test looks below the key:** a family that re-enters only further
down cannot be dropped by looking at its own child. Completed handles are per
arm, so `f ::= e | ""` gives `e`'s one key two children, `f`'s `e` arm and
`f`'s empty arm, and `f`'s `e`-arm key has one family to avoid: the choice
that leaves the cycle is made at `e`. Avoiding only a child that was itself
still being built refused `root ::= "<" e ">"` / `e ::= f` / `f ::= e | ""`
over "<>", and 793 of the 2,888 small cyclic grammar/text cases that parse
(`e`, `f` and `g` each with one or two arms from `e`, `f`, `g`, `""`, `"n"`,
over "<>" and "<n>"), every one of which has a complete derivation. With the
test below the key, 649 of those refuse as ambiguous without a resolver,
since a pumped derivation builds another value, and build with one. The other
144 build either way, since their cycle runs through an arm that builds no
node (`e ::= e | f` / `f ::= ""` answers `Root(F(''))`). Every case that did
not refuse a cycle before answers exactly as it did.

## The derivation stream ends a cycle's branch, and tracks only ancestors

**Decision:** `ForestCtx.open` holds exactly the handles whose prefixes are
being produced, which are the ancestors of whatever is being expanded. A
`PrefixSource` opens its handle while it waits on a predecessor or a child. It
closes the handle while it is suspended after emitting a prefix, and reopens it
on resume. A request on an open handle is a node inside itself over its own
span, and that branch ends: the stream yields nothing for it.

**Why:** two defects came from one set.

- **Truncated trees at a cycle.** The cut emitted the empty prefix to stay
  finite. Over a non-empty span that is a truncated node, not a derivation:
  `a(b(a()))` for `a ::= b | "x"` / `b ::= a | "y"` over "x", and
  `root(s(s()))` for `s ::= s | "a"`.
- **Cuts on grammars with no cycle.** A suspended prefix kept its handle open,
  so the cut also fired where nothing cycles, dropping an empty child.
  `a ::= p b | "a"` / `p ::= ""` / `b ::= a "b"` over "abb" streamed
  `a(p(), b(a(b(a('a'), 'b')), 'b'))`: the inner `a` lost its `p()`, because
  its prefix after `p` is the same handle as the outer one's, which was left
  waiting while `b` was built. That prefix is a sibling of the inner `a`, not
  its ancestor.

**Why it is right:**

- A derivation in which some handle recurs on its own ancestor path contains
  a shorter derivation of the same span: replace the outer occurrence by the
  inner one. So ending such a branch loses no derivation that is not an
  unrolled cycle.
- An accepting handle has a finite derivation, and its smallest one repeats
  no handle on any path, so the stream for a parse is never empty. Inside it, a
  handle whose only derivations pass back through an ancestor yields nothing
  there, and that ancestor's other families carry the parse.

So the stream is finite and every tree it emits is complete. Each emitted
tree's children are one of its rule's arms, empty children included.

**The cut is recorded, not dropped.** The stream holds the cycle-free
derivations, and a cyclic text has infinitely many more: pump the cycle. A
branch that ends at an open handle proves one. Every node on its path is in
the chart, so each has a finite derivation, and putting one of the handle's
in the inner occurrence's place completes the branch. That tree repeats the
handle on a path, so no cycle-free tree equals it. So the cursor records the
cut (`ForestCtx.cut`), and the readers that count read it: `is_ambiguous`
answers 1, and the strict `parse` (`BuildTree`) refuses as ambiguous, when the
stream ends with one tree and a cut. `a ::= b` / `b ::= a | ""` over "" and
`a ::= b | "x"` / `b ::= a | "y"` over "y" each stream one tree and stay
ambiguous, as they were when the cut emitted a truncated node.

**The check:** spelling the input is too weak to test this, because a dropped
empty child spells the same text. The pins check structure (`assert_complete`):
each node's children match one of its rule's arms, in order.

**Measured:** no bench row reads the stream. Over the parsing, parity, token
and adversarial suites, 83 reader returns are unchanged but one,
`test_nullable_cycle_terminates`, whose truncated `a(b(a()))` is gone.

## The fast build builds a zero-width root

**Decision:** `FastTree.build` hands back the tree it built, its holder,
rather than reading the root out of its memo.

**Why:** a zero-width handle takes its rule's shared empty tree without a
memo entry, so a zero-width root (an empty island or empty input) was built
and then reported as a miss. The parse then read the chart in its own order
instead of the decider's carving. A search of the bench roster and the unit,
integration and adversarial suites found 54 natural fast-build misses, and
every one was this zero-width root. After the fix, nothing reads the chart
unless a fast build is forced to miss.

**What a chart-read span meets:** with no decided derivation to flip, the
meaning check compares one family per arm at each arm choice
(`_canonical_flips`, chart-ordered under the decider's carving). A supplied
resolver settles the result, and without one the span is refused.

## A head that declines a wrong base split is untimed, not failed (2026-10-29)

**Decision:** when a head stops splitting where its base
split, the gate refuses the pair only if the base's split was right. If the
base's own split departs from the base's own sequential model at any worker
count from 2 to the row's, the row is recorded untimed as "base split unsound:
head declines a wrong split" with the count and the text offset. It is not
failed, not timed, and not hidden.

**Witness:** the `reopening` row (`arr ::= "[" pair ("," pair)* "]"`, a pair
being `(n),(n)` or `(n)`) on main `800fc6d9`. Its region split carved
`(2578),(2579)` as two short pairs where the sequential parse reads one long
one: wrong at 2, 3, 6, 8 and 16 workers, right at 4 and 5. `4e9d4cea` made the
head decline it for want of an ownership proof, and the runner's 4-core A/B then
refused the head for "no longer splits".

**Why every count:** a check at the row's own count passed the witness at 4. A
model equal at one count can be right by where that count's cuts land, so only
a departure at no count from 2 to N lets the refusal stand. **Why a fresh
process per count:** the base's sequential route on such a shape can be a
whole-document chart, about 10 GB on the witness, and attempts sharing a
process stack their high-water marks.

**Why not a weaker rule:** a ratio against a wrong model measures nothing, and
failing the head for correcting it blocks the correction. Anything that proves
nothing keeps the refusal: a base whose sequential parse refuses, or a probe
that dies. The rule reads models, never row names. The gate's page is
`tools/benchmark/README.md`; the pins are listed there.

## A key facing a nullable rule promotes once it holds many families (2026-11-05)

**Decision:** the Earley family store promotes a key facing a nullable rule
only once its bucket holds `LAZY_PROMOTION` families (3). It keeps those, in
order, and reads the rest from its `(rule, end)` completion group from the
place where it promoted. Empty families `_nullable_advance` files after that
are stored explicitly at the group's length at that moment. A key facing a rule
with no empty arm still promotes at its second family; one facing a rule its
kernel delegates never promotes.

**Why:** a key facing a nullable rule used to keep every family, deduped by a
linear scan, because its empty families interleave with the completions'. On
the vyx `!R` body, whose prose words admit the two-character separator and so
span any run of separators, that cost n³ families and an n⁴ scan: 15.9 s and
668 MB at 128 lines, now 2.7 s and 273 MB. Promoting every such key at its second family undid the
recovery that deciding a completion's tier once had made on rows whose keys
each hold two families. Promoting past a threshold keeps those rows explicit.

**Why 3:** the ski-rental crossover `(P + R) / a`. An explicit family costs
`a` ≈ 117 ns; a promotion costs `P` ≈ 136 ns at the kernel plus `R` ≈ 181 ns
of group reads over the key's life (126 of 63,251 promoted keys read at 3) (a group entry is tested against its
column's `seen`, one lookup). Times from 2 to 8 lie within 4%, and 16 is
slower; a key holding two families still stays explicit.

**No dedup at filing:** a column closes once whenever links are recorded
(`extend` refuses under `record_links`, and a window grows without re-closing).
So each completion files once, its waiters' keys are distinct, and
`_nullable_advance` runs once per key. No filing site can meet its own family
twice, and the scans that checked are gone. Leo expansion, after recognition,
keeps its own.

**What it does not change:** the recognizer's own cost. Every completion still
advances every waiter, about n^2.3 on that body; the family store now stays
under that floor rather than above it.

**Pins:** `test_families.py` compares every key's complete ordered bucket
against the pre-factoring recorder at thresholds 1, 2 and the default. Its
witnesses include a key whose empty families stand between group entries
filed before and after them, and groups opened before a later key promotes.

## A Leo climb passes one same-column step through a unit arm (2026-11-05)

**Decision:** `leo_resolve` passes one empty-span step, the one whose waiter
opens a single-item arm `A → • B` (`CodeTables.unit_start`), and only where
`A`'s own sole waiter in that column crosses columns. A second same-column
step is refused, and the level reached by the pass keeps no memo, so a unit
cycle cannot loop and a memo filled without the pass is never read with it.
`_try_leo`'s precheck counts the two steps a jump must
climb past that unit step, so a chain one real step long still completes
normally.

**Why:** the arm hoist turns `root ::= x root | x` into a unit arm over the
recursive one, so each level's climb met `root → • root-arm1` in the column
that level began in and stopped there. Every level re-climbed from its own
completion: n(n−1)/2 climbs, 1.3 s and 269 MB at 800 units, against 52 ms and
8 MB now. Every alternation's arms are unit references after the hoist, so
the step is passed by shape, not by name.

**Why the precheck counts past it:** counting the free unit step as one made
chains of one real step jump, and a jump costs its bookkeeping and an
expansion on readback. Arithmetic's jumps rose by a third, and it read 1.7%
slower, until the precheck stopped counting the unit step.

**Safe:** the passed step's column is closed (a climb starts below the
current column and descends; `EngineInvariantError` otherwise), so its
waiters are final, and leo_sole's single waiter means the two skipped
completions have no other consumer. Expansion files their families back.

**The limit:** two unit arms stacked in one column (`root ::= u | x`,
`u ::= w`) refuse the second step and stay quadratic, correctly.

## Two benchmark cases parse lists of messages, chosen by the base alone (2026-12-31)

**Decision:** a benchmark case may carry `Messages`, and its rows then parse
every message of a list in turn through `CompiledGrammar.parse`. `vyx-mixed`
holds unlike packets of 1 to 12 lines, `vyx-long` one line kind over 8 and 32.
The lists are what the comparison base's predictive engine answers as Earley
does, one list for the plain grammar and one under `@lexical`.

**Why:** the `vyx` row repeats four line kinds in one packet and hardly ever
meets an ambiguity. It read 1.4% slower on a branch whose mixed packets took
half as long again, and nothing in the gate said so.

**Why the base chooses:** a list both revisions must answer leaves out every
answer the head lost, which is the loss worth seeing. A packet the head declines
stays in and pays for its Earley run.

**Why two cases:** a declined packet of 32 lines costs hundreds of times what a
short one does. In one sum it would hide any change to the rest.

**What they do not say:** a gain shows in neither, and half of the packets use
escaped line ends by choice, so neither is an average over vyx. The how is in
`tools/benchmark/cases/README.md`.
