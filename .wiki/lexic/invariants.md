# Invariants

**When to load:** checking whether a proposed change is safe; understanding what dispatch tables must do; verifying round-trip or property test obligations.

Every change must preserve these.

## Non-negotiable

**Grammar is canonical.** Every class has a lossless `to_grammar(flavour)` path to the grammar text it represents. The class is Python's view of the grammar, not the source of truth.

**Round-trip fidelity.** `parse(text, grammar).to_text() == text` on every grammar-valid input. Property tests on all ground-truth grammars stay green.

**Ambiguity is refused, by both engines.** Both engines apply the configured split decider top-down to select the preferred carvings, then refuse surviving arm alternatives that produce different model values unless a caller-supplied resolver resolves them, rather than one engine quietly picking — the PDA's "first" and Earley's "first" are not the same first, and a parser that answers an ambiguous question is not answering the question asked. Ties keep their alternatives for the ambiguity check; chart order never breaks a semantic tie. The test is about VALUES, not derivation counts: a grammar routinely derives one text several ways without meaning anything by it. Which carving a span keeps is the split DECIDER's, a value in the parse configuration both engines consult: leftmost-longest over the authored slots, top-down, the boundaries first. A choice between derivations whose boundaries differ is decided by it — a repetition's iteration count, an operator's grouping, an arm that exists only where an earlier slot ends early — and is never refused. Only an *arm* choice at the boundaries the decider keeps, two different productions over one span that each derivation shares, is a question the grammar left open. The opt-out is a caller-supplied deterministic resolver, not a flag; it reaches whichever engine ends up choosing, so the answer never depends on the route.

**No regression.** The full suite stays green after every change, and `tools/run_checks.sh` exits 0 — it prints a pylint score even while failing, so the exit code is the gate, not the output.

**One way per task.** One parse function, one emit method, one round-trip method. No alternate APIs, no legacy shims, no "simpler subset" wrappers.

**`ir/` is vendor-neutral.** No third-party format, product or model name
appears in `lexic.ir` — not in code, not in a docstring, not in an example.
The spine models the *concept*; a format's own vocabulary is declared beside
the reader that knows it (`lexic.api`), and `IrPretoken` is open-set so a
vendor's families need no dispatch-table edit in the engine. A named
*algorithm* (Earley, the ranked-merge rewrite) is not a vendor, and neither
is ordinary terminology that predates a product — "byte-level" describes a
vocabulary spelled over bytes; `ByteLevel` is one library's class.

A grep in `test_layering_invariants.py` catches NAMES. **It is a floor, not
a proof**, and reading it as one is the actual hazard: two escapes so far
were introduced by the very commits claiming to close this class, and both
used neutral characters — a byte-token spelling (`<0xNN>`) and a docstring
generalised past what the code did. Neither names a vendor.

So the question to ask when adding to `ir/` is not "does the grep pass" but
**"is this value the CONCEPT, or one producer's answer to it?"** A grep
cannot ask that. Evidence that nothing cheaper will: a targeted adversarial
review also failed to separate provenance from defect on this exact question
— it filed the finding, chased it, and withdrew it.

**An emitted module and its `.pyc` agree, always.** Lexic writes the
byte-compiled form itself, under `UNCHECKED_HASH`, which makes it outrank its
source unconditionally. So every path that lands a module must leave the pair
consistent at every point — including a crash between two steps. Whoever writes
the `.py` writes the `.pyc`.

**A compiled artefact refuses rather than reads wrong.** Its tables carry a
digest; its symbols carry the rules they were built against, or — for a class
carrying no rule — the module they came from. Each catches a different way the
value can be right-looking and wrong: an altered table, a recompiled grammar, a
name rebound to another module's class. None of them is optional, because all
three failures are silent without it.

**A memo key is valid only while something holds the object.** Any cache keyed
on `id()` must keep the object alive for the cache's lifetime. An id is reused
the moment its object is freed, and a lookup then answers confidently about a
different object — which no test of the cache's own behaviour will show.

**Arrows go one way.** Runtime depends on IR; codegen depends on IR; runtime does not depend on codegen. The two deliberate exceptions in `compile.py` and `base.py` are fixed and documented. See [[architecture]].

## The windowed find answers exactly what the serial walk answers

`par_find` is a different algorithm from `find` — windows, an underflowing
stack, a replay — reaching the same answer. The invariant is region-for-region
equality: same count, same offsets, same rule, same separators, same ORDER.
It is proved by differential over every bench grammar and both ground-truth
json formulations, at several window counts and both floors, plus fuzzed
ragged documents, since `find` is a SCAN and must agree on malformed input too.

Two properties the differential must keep or it proves nothing. A grammar whose
vocabulary carries an opaque interior is REFUSED the windows, so comparing one
only shows that the refusal returns the serial answer — the windowed path is
exercised through grammars asserted to be skip-free. No grammar derives a
character carrying two roles: no closer is a mark, and no character opens one
standing pair and closes another. So the walk sweeps its own spelling, and
the differential carries no two-role fixture.

## The parser's per-character loop is pinned by its bytecode

Split discovery may be rewritten freely. The loop that executes once per input
character may not change as a side effect of that work, and since both are
edited in the same efforts the question is answered by the compiled code rather
than by recollection: each named function is pinned by the SEQUENCE OF ITS
INSTRUCTION OPNAMES. Not the source, which reformats; not raw `co_code`, which
moves when a constant is renumbered.

A red row asks a question rather than reporting a defect — if the loop itself
was the work, the digests are regenerated by an explicit documented step and
that diff is the record. An interpreter upgrade moves every row at once, which
is the tell for regenerating rather than investigating.

## The artefact is the flat program, not what it was lowered from

A compiled artefact carries what the runtime executes and nothing it was built
through. `PdaTables` holds the flat `PdaProgram`; the authored
`CloneSpec`/`ArmSpec`/`CharSet` layer the clone compiler produced on the way
there is a compile-time intermediate and goes away with the compiler that made
it. Keeping it "for introspection" held a fifth to two fifths of the artefact's
GC-tracked population alive for the life of the process, walked by every full
collection, read by nothing on the parse path.

A caller that genuinely wants the specs compiles them itself
(`compile_clones`), where their lifetime is its own. That is the general shape:
an intermediate's owner is whoever is still using it, and "a test might want to
look" is not a reason for an artefact to retain one.

## Atom union is closed but versioned

No code constructs an atom whose type is not in the declared union. Adding a new type (e.g. `TokenAtom`) is a minor version bump and requires updating every dispatch table. Dispatch tables must have explicit `raise UnsupportedConstructError` defaults — a missing type is always caught at dispatch, not silently mishandled.

## Ground-truth grammars

These live in `resources/ground_truth/`. All integration and property tests run against all of them; a change that makes any one fail is a blocker regardless of unit-test status:

`arithmetic`, `c`, `chess`, `japanese`, `json`, `json_arr`, `json_ws`, `list` (`.gbnf`), plus `arithmetic`/`json` `.abnf` siblings used for cross-flavour compile parity.

## A reading splits at most NESTING_DEPTH times, and nothing in a set guesses

A fork's frames carry `inherited`, and `adopt_inherited` prepends the values of
the whole chain (`Frame.inherited_prefix`, oldest first), so a fork of a fork
builds with every origin's values and writes to none of them. A frame that is
built lets go of its origin, so a park keeps each frame's origin beside its sink
lengths (`Snapshot.origins`): the lengths count the frame's own values, which
stand behind the inherited ones once it is built.

A both-viable boundary inside a live set's reading never resolves greedily: the
reading splits (`readings.Split`), its children built where it stood, and an
island's extent or an attempt's ends inside a reading split it the same way.
So a reading that dies is dead on every path, and two that meet share their
future. A set holds at most `SET_MAX` readings over `SET_STEPS` steps, and a
reading splits at most `NESTING_DEPTH` times (`forks_deep`, read before the
split); past any of them the set settles on its last way if a witness of it
outlasts the others (`verdicts/witness/witness.py`), else raises a `ProbeFork` that names
the bound, and the gated engine answers. A witness is asked for only where
nothing is missing from the set: no loop's stops without an owner, no untried
stop, no second empty match. Pinned by `parity/test_witness.py`, each condition
by a text that is wrong or accepted without it. `frames_copy` raises past `NESTING_DEPTH` forks, so
the bound is checked rather than carried. A split's child settles the sub-runs
its reading still has to (`_inherited_floors`); an entry its own drive started
at the bottom owns its root.

A meeting ranks the readings at the split where they parted, on ledgers kept
from that split through every split since (`Level.done` freezes each frame as
it completes); a split whose frames both rolled back is passed over for the
next one both took. They parted at the first split they took different ways, or
one way to different ends.

## Sub-run depth costs no Python frame past the in-place depth, and changes no answer

Past `in_place_depth` an attempt sub-run of a program that can nest that deep
(`PdaProgram.nests`, parsed on `NestingKernel`) suspends and is settled at its
floor, so the predictive parse's Python stack stops growing at any document
depth:
`parity/test_deep_attempts.py` parses right recursions through an attempt at
ten times the recursion limit and one through an audit past it, and measures
the deepest drive equal at twice and five times the depth. The depth is not part of
any answer. An in-place depth of 0 (every sub-run past the first suspended)
builds what an unbounded one builds, on every spelling there, and a floor
settles each miss, island end and audit as its caller would: one pin each for
the steal, the claim of an island's ends and an audit's rivals, each failing
with its fix reverted. A side's floor never steals, pinned on two documents
that otherwise go to the gated engine. A program that cannot nest that deep drives every
sub-run plainly, and one that can drives every one counted: a pin each way.

## A reading's death after a policy grant is certain, for the grants it covers

A live set prunes a reading that dies, so every death inside one has to be
certain. Two grants commit by policy and are held to that. A stop set decided
two characters deep is gated by those two characters: at an exit it takes only
where the take goes on. A greedy noise run never eats the first character of a
follower that cannot give it back. Pinned by
`parity/test_stop_set.py::test_a_policy_grant_inside_a_reading_answers_as_earley`
(a two-deep exit before a reference, a word before its tail, and a noise run
before a required noise token, each behind an optional tag whose live set
weighs them) and the arithmetic blank-line pins in `parity/test_stop_set.py`
and `parity/test_pda_fallback.py`. A loop that runs through a character only a
repetition's loopback admits next is not covered yet: a reading can still
die of that take while its stop would have lived.

## One clone walk, and it is complete

`all_clones` is the one walk over a compiled program's clones: it follows every
clone-valued arm payload, whatever its op code, and every landing target
(dispatch targets, attempt entries). It used to follow `OP_GRP` only, and call
specialisation rewrites an exactly-once group to `OP_REF1`, so after
optimisation such a group went unwalked. No root was missed (every such group
held stop-gated loops), but `mark_sub_roots` reads this walk, so a group
carrying an attempt-gated item would have kept `sub_root` unset. A test pins
the walk equal to a reflective walk over every clone-valued slot, on every
bench row.

A clone also enters as at most one shape, checked by `check_entry_shape` after
`mark_entry`: an attempt, a gated selection (wide or a struct gate), or a leaf.
A dispatch clone is exempt, because the chase reads its own selection; the gbnf
self-grammar's `cc-neg` is a dispatch clone with a wide selection.

## No delegate program holds a verdict site

A delegate runs an island's interior as a document prefix (`prefix_run`), where
"did this side complete" would read a delegate's early completion as a death.
That never matters, because no delegate can fork: the delegated analysis files
every conflicted rule as an island, and delegation drops islands and whatever
reaches one. `test_delegate_compile.py::test_no_delegate_program_holds_a_verdict_site`
walks every roster grammar's delegates, and an attempting interior's, whole
through `all_clones` and finds no verdict site; `test_an_interior_that_attempts_is_never_delegated_beside_one_that_is`
pins the drop.

## A bench row priced for a route stays on that route

`two-mark` and `reopening` exist to price the live set.
`parity/test_live_set_rows.py::test_the_row_asks_the_live_set_on_the_predictive_route`
parses each row's corpus on `lexic-pda`, `lexic-lex` and `lexic-lex-ns`, and
fails unless a live set is asked and no parse reaches the gated engine whole. A
change that sent either shape back to whole-document Earley would leave the row
timing another route under the same name; this is what refuses it.

## What these invariants mean in practice

- You cannot add a new atom type without updating every open dispatch table it touches (`codegen/binding.py`, `codegen/model_emitter.py`, each flavour's emit `actions`, its `Reducer`).
- You cannot change `to_text()` without running property tests.
- You cannot add a new entry point that bypasses `compile.py` without a discussion.
- You cannot open a new runtime→codegen import edge.
- You cannot make an interior boundary resolve by forking without teaching
  `adopt_inherited` to walk the `inherited` chain first.

## No module reaches into another module's private names

A name two modules share is its defining module's public surface: it drops its
underscore there and joins that module's `__all__` when it has one, or it moves
to the module that owns the behaviour. Nothing under `src/`, `tests/`, `tools/`
or `ext/` imports `_name` from another module or reaches it there in any other
spelling: an attribute read, a `getattr`/`setattr`/`monkeypatch` string, a key
of the module's `vars()` or `__dict__`, or a dotted patch target. `__dunder__`
names are not private. A module's own private stand-in for a public name it
patches keeps its underscore.

The rule covers a module's names only. A test may reach into a class's or an
object's private attributes to see what a method did, and that does not make
them public. Outside tests, such a reach means a public interface may be missing
— a design question, not a renaming. Enforced by
`tests/integration/lexic/invariants/test_no_private_imports.py`, an AST walk
over every file.
