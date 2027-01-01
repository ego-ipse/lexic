# CLAUDE.md — Lexic

Lexic is the grammar engine layer of Vyx (an agent-to-agent protocol). It
compiles grammar files (GBNF, ABNF, EBNF) into model classes synthesized at
runtime on the `IrNamedTuple` record spine; instances parse text and round-trip
back to grammar.

**Grammar is the ground truth — classes are its Python representation, not the
other way around.** Almost every design question resolves by asking which
direction that arrow points.

## Where the knowledge lives

**[.wiki/index.md](.wiki/index.md)** is the knowledge base. Each page opens with
a *"When to load"* line — read the one that matches your task rather than
loading everything:

| Page | Load when |
|---|---|
| `architecture.md` | checking import legality, adding a module, pipeline flow |
| `ir-shapes.md` | working with IR nodes, action bodies, `kind` semantics |
| `public-api.md` | choosing an entry point, `CompiledGrammar`/`GrammarModel` surface |
| `decisions.md` | asking *why* something is shaped this way — read before reversing one |
| `flavour-system.md` | adding or extending a flavour |
| `field-naming.md` | `bind_fields`, field-name collisions |
| `error-vocabulary.md` | choosing which exception to raise |
| `generated-modules.md` | twin modules, `export_module`, the notation half |
| `invariants.md` / `testing.md` | safety of a change; test placement |

**Update the wiki whenever you add knowledge that would otherwise need
re-deriving from code** — new API surfaces, design decisions, invariants. Add a
`log.md` entry for every significant wiki change.

Code standards are **[docs/STYLE.md](docs/STYLE.md)**. Read it before editing;
it applies to every change.

Active work plans live at `zzz_current_work/<yymmdd>-<name>/`, one directory
per effort, each carrying its own spec, checklist and progress ledger (file
names vary by effort). Check the newest when orienting. `zzz_current_work/` is
gitignored — never cite it from committed docs.

## Commands

Always prefix with `uv run`. Never run `pytest` or `ruff` bare.

```bash
uv run pytest tests/ -q                  # full suite
uv run pytest tests/ -q -n auto          # ... in parallel (~3x); same result, xdist is a dev dep
tools/guarded.sh 8G 600 -- uv run pytest tests/ -q   # memory-capped (use for property tests)
tools/auto_fix.sh                        # ruff format + isort + ruff --fix — run before hand-fixing lint
tools/quick_checks.sh [ref]              # the gate for ONE diff: lint/type the changed files, run the tests that can see them
tools/diff_runs.sh <before> <after>      # two remote matrix runs paired row by row: ratio-of-ratios, intervals, what moved
tools/run_checks.sh                      # THE done-gate; work is done when this exits 0
tools/run_examples.sh                    # every getting_started/ex*.py must exit 0
uv run python tools/check_generated.py   # generated-twin tool-clean gate
```

`guarded.sh <mem> <timeout_s> -- <cmd>` runs under a hard `MemoryMax` so a
runaway allocation is OOM-killed (exit 137) instead of taking the host down. The
property suite drives hypothesis, whose harness retains memory proportional to
examples explored — run it, and any raised-`max_examples` exploration, through
`guarded.sh`. Never raise a committed test's `max_examples`.

## Layering — arrows go one way

Violating this is review-blocking, and
`tests/integration/test_layering_invariants.py` enforces it by static grep.

```
lexic.ir        ← lexic.grammars, lexic.parsing, lexic.compile, lexic (runtime)
lexic.parsing   ✗ lexic.grammars, lexic.compile      (the engine is a leaf w.r.t. both)
lexic (runtime) ↗ lexic.compile, lexic.parsing       (runtime never imports the engine directly)
```

Two deliberate exceptions, both explicit and eager:

1. `model.py` imports `get_flavour` from `lexic.grammars` to drive `to_grammar()`.
2. The `lexic.compile` package is the single runtime seam onto the engine. Only
   `compile/__init__.py` is importable from outside the package.

No `TYPE_CHECKING` dodges, no lazy intra-function imports of `lexic.parsing`
from runtime modules. If a runtime module needs something in the engine, move
the thing.

## The IR spine — the one thing to internalise

**A node IS its payload.** `IrStr` subclasses `str`; `IrTuple`/`IrSeq` subclass
`tuple`; `IrNamedTuple` records ARE their field tuple, read by name or by index.
There are no `.value` / `.items` / `.arms` accessors. So `leaf == "x"` works,
`seq[0]` works, and a reduced document is read with plain Python.

**Absence is `IrNone`**, the singleton value of `IrNoneType(IrSelf)` — never
Python `None`. It fits every dispatch slot, which is what keeps signatures
union-free. Compare `x is IrNone`.

**Consumers dispatch on open `IrDispatch`/`IrTypeMap` tables with a raising
`UnsupportedConstructError` default** — never a closed `isinstance` ladder,
never a silent fallback. A new atom type must not require editing a cascade.

Detail — the three tiers, the action algebra, `IrBottomUp`, `_bound` derivation
— is in `ir-shapes.md`.

## Package map

Orientation only; module docstrings carry the detail.

| Package | What it owns |
|---|---|
| `ir/` | the IR spine, action algebra, dispatch, layout, encodings, canonicalisation. **The strict tier** |
| `parsing/` | the native Earley engine + predictive PDA. A leaf: imports only `lexic.ir` |
| `compile/` | grammar → classes; the sole runtime seam onto the engine; notation, twin modules, templating |
| `grammars/` | GBNF / ABNF / EBNF flavours + the JSON grammar, each carrying its own grammar, reducer and emit actions |
| `model.py` | `GrammarModel` on `IrNamedTuple` — models ARE `IrSelf` |

Two conventions worth knowing before you go looking:

- A flavour is **data, not methods**: `IrFlavour` is an `IrEmitter` carrying its
  own self-grammar and reducer as ClassVars. It defines zero parsing methods.
- `parsing/` and `compile/` hot paths **deliberately** use plain `None`, bare
  tuple aliases and mutable cursors for their LANES. Strictness is `ir/`'s
  contract, not theirs — don't "clean up" the engine into records. The PDA
  frame is the stated exception: it is a typed slotted `Frame[M]`, read and
  written by name, because its eight lanes hold different types.

## Project layout

Exhaustive and drift-checked — `tests/integration/test_doc_drift.py` asserts
both directions (CLAUDE.md once described a deleted shape for a month before
anyone noticed). Annotations are one line; module docstrings carry the detail.

```
src/lexic/
  __init__.py                      Lexic — Grammar engine
  exceptions.py                    LexicError hierarchy — UnsupportedConstructError, TargetRefusalError, FieldValidationError
  model.py                         GrammarModel on IrNamedTuple — models ARE IrSelf; to_text/to_grammar/dump
  model_emission.py                Stack records and extent reservation for addressed model emission
  model_fields.py                  Per-field construction checks a field's own grammar ITEM decides
  api/
    __init__.py                    Readers for third-party formats — applications of lexic, shipped with it
    json_tokenizer.py              tokenizer.json → IrTokenizer; the json formulation is a parameter
    pretokens.py                   that format's own split specs — vendor vocabulary, declared out of ir/
  compile/
    __init__.py                    parse_grammar / canonical_grammar / compile_text / compile_ast — grammar entry points
    artifact.py                    CompiledGrammar — the parse-ready artefact compile_* produces
    foldkit.py                     Shared authored-fold vocabulary — the build-path unification seed
    reduction.py                     Reduce as derived directives — reducer → @lexical variant + thin fold over the pruned model
    verdict.py                     Verdict — one attempt's outcome as a value, refusal and cost included
    output/
      __init__.py                  Compilation presentation and output package marker
      presentation.py              Presentation tables — rule-keyed ceilings and rows over spans
      templating.py                Generic templating — extract selected paths via spans
      transpile.py                 A document under grammar A re-expressed under grammar B
      writer.py                    Shared Python module writer
    reduce/
      __init__.py                  Reducer-derived implementation package marker
      fold.py                      Thin-fold executor over a directive-pruned model
      variant.py                   Recognition-only twins for dropped reduction subtrees
    module/
      __init__.py                  The twin-module surface — export (emit half) + selfgrammar (parse-back half)
      attach.py                    Runtime binding for generated twin-module classes
      export.py                    export_source / export_module — the importable .py twin
      rules.py                     The module self-grammar's rules — the statement skeleton it is built from
      selfgrammar.py               The generated-module self-grammar — lexic parses its own exports
      verify.py                    Cross-check generated module text against compiled binding
    notation/
      __init__.py                  The IR-constructor notation surface — parse + emit halves, manifest loader
      emit.py                      The IR-constructor notation's emit half — IR → formatted notation text
      loader.py                    Flavour manifests — one notation expression → a live `IrFlavour`
      parse.py                     The IR-constructor notation — text → real lexic.ir objects
    payload/
      __init__.py                  The compiled payload — a parsed value as three flat literals
      codec.py                     The codec table — one row per kind, carrying BOTH directions
      encode.py                    Value → the three flat tables — the projection's lexic side
      export.py                    export_value — a projected value as an importable, self-contained module
      reader.py                    The payload's reader — zero lexic imports, by design and by test
    product/
      __init__.py                  The compile half of the product ABI — binding an authored declaration
      registry.py                  Bound products and their lifetime — one registry per declaration kind
    pipeline/
      __init__.py                  The compile pipeline — grammar → classes (passes, binding, synthesis)
      rulemap.py                   Binding view — the codegen grammar's per-rule class/kind/parent/field map
      moments.py                    The compile moments — one retaining product the whole pipeline runs through
      naming.py                    What a generated class and its fields are CALLED — spelling, and nothing else
      passes.py                    Grammar→grammar codegen passes — hoist groups, hoist arms, relax noise
      synthesis.py                 Runtime class synthesis — codegen grammar + binding view → model classes
  generate/
    __init__.py                    random string generator — walks a canonical grammar's rules directly
    sizing.py                      size-targeted generation — steers the free walk toward about N characters
  grammars/
    __init__.py                    Grammar-flavour layer — public endpoint
    abnf/
      __init__.py                  ABNF flavour — actions, reducer, core-rules prelude
      grammar.py                   Native ABNF self-grammar
    ebnf.py                        EBNF flavour — ISO-family surface; refuses negation declaratively
    gbnf/
      __init__.py                  GBNF flavour — actions, reducer, token terminals
      grammar.py                   Native GBNF self-grammar root and early rules
      grammar_tail.py              Late canonical GBNF self-grammar rules
    json.py                        JSON grammar as native IR — the canonical, flavour-neutral representation
  ir/
    __init__.py                    Public IR surface — a LAZY façade; import everything from here
    flavour.py                     IrFlavour ABC — config bundle every grammar flavour subclasses
    identity.py                    The identity walk — a value's graph under ONE stated child definition
    reduction.py                   Reducer, semantic-signature and target-schema declarations — grammar-side IR data
    spine/                        The node substrate — everything else is downstream
      __init__.py                the group's package marker; the façade is the import surface
      bind.py                       IrBind — the field-binding marker generated model fields carry
      meta.py                       IrMeta (dataclass-transform + _bound derivation); Singleton metaclasses
      records.py                    Tuple tiers — a record IS its field tuple (IrTuple/IrSeq/IrNamedTuple)
      scalars.py                    Value leaves — a scalar node IS its payload (IrStr/IrInt/IrChr)
      spine.py                      IR spine — the abstract bases every node sits on (IrSelf/IrNode/IrLeaf)
    action/                       The action algebra + the dispatcher and tables it runs on
      __init__.py                the group's package marker; the façade is the import surface
      access.py                     Access — reaching into a node (child, field, index, length)
      build.py                      Build — producing a node (apply, rebuild, walk, emit, raise)
      mapping.py                    Fast map family — a common IrMapping ancestor owning all shared logic
      walk.py                       Action-driven IR dispatcher on the IrSelf substrate
      flow/
        __init__.py                Compute/control package marker
        compute.py                 Compute — radix, ordinals, joins
        control.py                 Control — pipe, cond, each, return
    grammar/                      The grammar AST and the language-preserving passes over it
      __init__.py                the group's package marker; the façade is the import surface
      charclass.py                  the character-set node and its interval algebra — IrCharClass, IrRange, MAX_CODEPOINT
      concretize.py                 concretize — resolve an `IrAlphabet`'s spelling to an id
      graph.py                      the rule-reference graph — references, reachability, cycles
      nodes.py                      concrete grammar-AST nodes on the spine bases (IrAlphabet lives here)
      operators.py                  Operator-algebra nodes — the operator family, between spine and nodes
      transform/
        __init__.py                Grammar transform package marker
        alignment.py               Equality up to renaming
        canonical.py               canonicalize — language-preserving normal form
        order.py                   Deterministic start-first rule ordering
    text/                         How characters and documents are spelled — and where
      __init__.py                the group's package marker; the façade is the import surface
      layout.py                     Layout algebra — width-aware document combinators on the record spine
      pipeline.py                   Token pipeline — normalizers, pretokens, and the order they run in
      spans.py                      Addresses and spans — WHERE an occurrence stands, and what it covers
      tokenizer.py                  Tokenizer — a vocabulary, and the segmenters that apply it
      codec/
        __init__.py                Text codec package marker
        encodings.py               Encoding family — ordinal meanings
        escapes.py                 EscapeCodec — flavour-side canonical spelling
  parsing/
    __init__.py                    public API: parse_model product + the Earley toolkit
    executable.py                  The bound model product — what a parse entry is handed
    caches.py                      Identity-memo registry — every id-keyed cache, bounded by its artefact
    lift.py                        The optional-nullable lift — one engine-ambiguity policy over a grammar
    products.py                    The model product entry — PDA-first with Earley completion
    trace.py                       The watched run — what the predictive kernel DID, as an ordered event stream
    trace_deferral.py              The watched deferring kernels — imported on the first watched parse that defers
    earley/
      __init__.py                  The Earley engine (SPPF, Scott 2008) over IrAst-shaped grammars
      engine.py                    Earley orchestration — the IR-native façade over the compiled kernel
      kernel/                      The paid loop — the kernel and the structures it fills
        __init__.py                the group's package marker
        loop/                      The paid loop itself — what fills the chart
          __init__.py              the group's package marker
          kernel.py                The flat Earley kernel — the compiled grammar's paid loop
          leo.py                   Leo right-recursion — the deterministic-chain climb and its deferred rebuild
          state.py                 KernelState — the per-parse index state one Earley parse fills
        forest/                    What the filled chart MEANS — the SPPF and its readers
          __init__.py              the group's package marker
          chart.py                 The IR-native SPPF link table — the decoded form of a kernel parse
          families.py              Completion families — ordinary ones DERIVED, the rest stored
          fasttree.py              The fast tree build — the unambiguous parse's short path
          forest.py                Parse forest — the shared packed parse forest (SPPF) and its reducible views
          support/
            __init__.py            Forest support package marker
            ambiguity.py           Does this span mean more than one thing?
            readout.py             Finished-kernel accepting items and decoded chart
            trampoline.py          Depth-safe forest tree walks
        tables/                    Compiled grammar tables — the parser's "codegen moment"
          __init__.py              the group's package marker
          atoms.py                 Packing tiers, the chart's family reader, what one terminal atom accepts
          builder.py               TableBuilder + compile_tables — the mutable half, and the entry point
          records.py               CodeTables / DecodeTables / TermTables / ParserTables — the artefact
          splits.py                Which slot owns the text — resolving a binarised chain from the left
          decider.py               Which carving a parse keeps — the split decider as a value, and its licences
      lexruns.py                   Run-terminal detection — where a grammar's lexical layer is *derived*
      normalize.py                 Desugar an IR grammar into classical Earley shape
      resume.py                    The resumable recognizer — mark / extend / rollback on one growing chart
      tokenscan.py                 The token-scanning kernel — Earley over a token-segmented input
    product/
      __init__.py                  The product ABI — the package's one import surface
      abi/                         The product ABI records — authored and flat layers, and the construction records both name
        __init__.py                the group's package marker
        construction.py            Construction records — what a completion builds its value with
        expressions.py             The reducer's own algebra in authored form — its own lowering table
        records.py                 Immutable authored operations and the flat int-coded tables they lower to
      lower.py                     Authored product operations → the flat int-coded tables
      routines.py                  The verified program read back — one executable completion per rule
      tree.py                      Product-driven ParseTree completion, explicit result presence, and source spans
      state.py                     Parse-local builders, deferred verdicts, constant-size transaction marks
      verify.py                    Physical-table verification — the cold gate before the paid loop
      regular.py                   The authoritative regular-language proof
    parallel/
      __init__.py                  The parallel layer — split analysis, roles, scan, policy (orchestrator home)
      orchestrate.py               Split orchestration — one document chunk-parsed and stitched to the exact model
      planner.py                   Which split plans a grammar admits, and which a safety proof licenses
      policy.py                    Worker-count policy — auto from build/cores/size; explicit override wins
      pool.py                      WorkPool/ParsePool — warm split phases and N documents in flight
      replicas.py                  Per-worker table replicas — equal grammar, own tables, no shared refcount traffic
      plan/
        __init__.py                Split-plan shape analysis package marker
        cuts.py                    Where the cuts go — one document's offsets under the policy floor
        envelope.py                Envelope container arms, noise-run leads, and the certified cut match
        folded.py                  A folded left recursion as a split source — locating the spine in the text
        routed.py                  Route-derived interiors — a region the character sweep cannot see
        speculation.py             When a cut may be PROPOSED — the precondition speculation runs under
        split.py                   SplitPlan — one grammar's cut shape, reused across documents
      roles/                       Role derivation — opener/closer pairs and repetition separators, per grammar
        __init__.py                the group's package marker
        derive.py                  Pairs, separator and terminator records, and the leads or terminators a bracket's run reads from them
        runs.py                    Where a bracket's own run stands — arm sites, repeated bodies, whether an arm holds a run
      discovery/
        __init__.py                Region-discovery package marker
        anchors.py                 Structural anchor analysis
        interiors.py               Opaque delimited interiors
        partition.py               The top-down partition — which spans to divide so each piece is a worker's share
        regions.py                 Bracketed runs, balanced pieces, and shell spans
        scan.py                    Self-locating window scan
        shapes.py                  Grammar arm shapes
      stitch/
        __init__.py                Structural model-stitch package marker
        interior.py                Routed-interior split — concatenate the pieces' runs, splice once
        merge.py                   Shallow boundary reconstruction and delegated-region shell attachment
        model.py                   Type-aware shell routes and immutable replacement
        plan.py                    One bracket rule's region plan — the recurrence, its classes and its slots
        safety.py                  Per-owner proof that a cut separator cannot belong to the repeated item
        tasks.py                   Region pieces flattened onto distinct worker model views
    pda/
      __init__.py                  The predictive PDA runtime — analysis, clone compiler, flattener, kernel
      analysis/
        __init__.py                The PDA analysis — decide every decision point, then store the gate specs
        analysis.py                Grammar analysis + decision taxonomy — the PDA compiler's oracle
        conflicts.py               Late conflict classifiers split from the oracle
        demote.py                  The demotion cascade — what a conflicted decision may be demoted TO
        cursors.py                 Analysis context cursors — the small data records that ride the nc channel
        extend/                    What can lengthen a match, or stand past its start — the charset fixpoints
          __init__.py              the group's package marker
          maps.py                  Extensions — the fixpoints' working maps, and the atom bodies they share
          lengthen.py              EXTEND — item, sequence and arm rules, the shifting bound, R3's confinement, rule_extensions
          runs.py                  Runs — what a run lets EXTEND drop, read off the grammar alone
          inner.py                 NON_INITIAL — every character a string can carry past its first
          prefix.py                Prefixes — whether a loop's complete units can spell into what follows the loop
        gates/                 The gate analyses — one per decision the PDA must settle
          __init__.py          the group's package marker
          ends/               Where a run ends — a one-class loop decided at its run's end, per context
            __init__.py       the group's package marker
            contexts.py       Run contexts — what the clone compiler threads for a decided loop
            leads.py          Leads — where a class's run can end, read off what follows it, and whether that is closed
            sites.py          Run sites — every context a run's end is read in, and the cascade step it decides
          greedy.py           The split-greedy licence — a loop the split rule settles, not lookahead
          kwindow.py          FIRST_k over CharSet tuples — the k-window (bounded-lookahead) analysis
          leftrec.py          Left-recursion detection — the predictive-descent impossibility check
          noise.py            Noise/semantic attribution — the P6 licence + P3 noise-skip substrate
          structured.py       P3-structured / P5-probe — folding-aware loop gates
          windows.py          FIRST_k windows — what a decision point can see ahead
        predicates.py          Per-node predicates + the dispatch tables that read them
        taxonomy.py                Taxonomy — the analysis' classified-notes + gate-spec result record
      compiler/
        __init__.py                The PDA clone compiler — an IrAst into flat int-coded tables
        clones.py                  Clone compiler — the predictive-parser artifact beside `ParserTables`
        continuation.py            What may follow an island REFERENCE, and whether that bounds the island
        delegate_compile.py        Island-interior delegate compile — the per-island clone selector
        eligibility.py             What the clone compiler ASKS about a rule — match-only, and its extent proof
        specs.py                   Clone-compiler intermediate specs — the NamedTuple vocabulary tests pin
        tables.py                  PdaTables — what a compiled grammar's predictive half IS
        descent/
          __init__.py              The grammar the predictive descent runs — the PDA's own rewrites of the lifted grammar
          fusion.py                Adjacent same-class items of a text-only rule as one — the PDA's own view
          leftrec/
            __init__.py            The left-recursion fold — parse `A ::= A β | γ` as `(γ)(β)*`, build it back
            build.py               Folding the iterations back into the model the grammar's arms build
            rewrite.py             `A ::= A β | γ` as `A ::= γ (β)*` — the grammar the predictive descent runs
            shape.py               Which rules the fold can take, and what their pieces are
        program/
          __init__.py              Flat-program package marker
          flatten.py               The flat int-coded records a compiled PDA IS
          gating.py                What admits the next character — the gates and the selection over them
          lower.py                 Clone-set lowering
          opcodes.py               Runtime program vocabulary
          deferral.py              Which items OWN a deferred loop's stops — the flattener's park points, and the parse-entry test
          bake/
            __init__.py            The build bake package marker
            lowering.py            The per-shape build tail — one callable composed once, at bake
            product.py             The product-side build bake — a clone's build state from its rule product
          specialize/
            __init__.py            Post-flatten specialisation package marker
            frameless.py           Frame-less entry — what qualifies, and the licences that read it
            passes.py              Post-flatten specialization passes
      core/
        __init__.py                Shared PDA leaves — CharSet, the ScanGate scanner, PdaFail
        charsets.py                CharSet — polarity-aware co-finite character sets
        errors.py                  PdaFail — the predictive-parse failure signal, shared across the PDA
        loopback.py                Loopback — what a deferred loop's next iteration takes, and the windows a stop heads
        scanner.py                 Structured-noise recognizer — the folding-aware P3/P5 scanner substrate
      runtime/
        __init__.py                The fused predictive runtime — execute the compiled tables
        admission.py               Admission leaves — arm admission tests, kernel scratch, the aliasing-true stack copy
        build.py                   Frame vocabulary + the fused model-build tail (PDA runtime leaf)
        islands.py                 Island sub-parse + splice — the cold-path Earley escape for a PDA clone
        matchers.py                Terminal matching — the PDA runtime's cursor-free recognition leaf
        kernel/                   The kernel — the fused driver and its shed halves
          __init__.py              the group's package marker
          attempt_inline.py        Frame-less attempt-aware value-string loops
          decisions.py             The attempt/probe method group — the kernel's decision half
          driver.py                The fused predictive driver — PdaKernel and its counted NestingKernel variant
          deferral/                The deferral — the parks a deferred take leaves, and the stops they resume
            __init__.py            the group's package marker
            parks.py               Park records — the snapshot by reference, its copies, keys and the deferral's state
            resume.py              Resuming — a death takes the parks its scope owns, re-runs each stop and drives on
            deferring.py           Deferring — the park points, death sites and live-set lanes on the kernel's attempt and span paths
          verdicts/                Boundary decisions — the verdict, the sides it is asked on, and what settles them
            __init__.py            the group's package marker
            floors.py              Floors — attempt sub-runs settled where their frames drain back to, as their caller would
            liveset.py             The live set — the readings a boundary carries forward, pruned, merged and ranked
            readings.py            Readings — one way of a boundary as far as driven, and how two of them compare
            sides.py               Boundary sides — the stack copies a verdict is asked on, and the sub-runs they settle
            verdicts.py            The boundary verdict — take, stop or fork, ranked by the decider
            witness/               The witness — a boundary's last way driven to the text's end, and what it proves
              __init__.py          the group's package marker
              endings.py           Endings — where a stack's frames end, and which way of a boundary ends them later
              reach.py             Reach — whether what a stack has left to read can come past a place in the text
              witness.py           The witness — the one drive a live set settles on, and the choices it hands on
          execution.py             Leaf execution, island delegation, and completion
          kernel.py                The parse entry — the kernel family, picked per program and per text; `pda_model`
tests/
  unit/lexic/           structural mirror of src/lexic/
  integration/lexic/    cross-module, grouped by what a test DEFENDS:
    parity/               the two engines agreeing — differentials, fallback, islands
    roundtrip/            grammar ↔ IR ↔ text fidelity, cross-flavour, fixpoint
    tokens/               the token layer — binding, additivity, real tokenizers
    codegen/              generated modules, self-grammar, manifests, templating
    invariants/           the repo's own rules — layering, doc drift, public-api seam, benchmark faithfulness
    corpora/              big-corpus soak
  property/lexic/       hypothesis round-trip + reduce differentials
  adversarial/lexic/    inputs chosen to break a specific assumption
  performance/lexic/    guarded timing gates
  paths.py              GROUND_TRUTH / GENERATED / tokenizer-fixture paths
ext/API/                NOT shipped — clients that FETCH third-party artefacts
  cache.py              where fetched artefacts live locally; imports only pathlib
  hf.py                 the Hugging Face hub: download into that cache
resources/ground_truth/ .gbnf + .abnf + .ebnf corpus used as fixtures
generated/              git-ignored; importable twin modules (export_module output)
```

`ext/` and `src/lexic/api/` split one job in two: `ext/` **gets** a
third-party artefact (network, credentials, caching — no business in a
grammar engine's wheel), `lexic.api` **reads** one, and `lexic.ir` models it
without knowing either. A format that merely happens to be hosted somewhere
does not belong to that host.

## Directives

Scanned from source comments *before* the grammar is parsed, by
`compile.scan_directives`:

```
# @start my_rule          — override the start rule (default: first defined)
# @non-semantic ws sp     — mark rules structural; refs to NULLABLE ones get min=0
# @lexical string number  — inline a rule's refs until its body is ref-free
```

`@lexical` is the one directive that changes a rule's SHAPE rather than a flag
on it: its references are recursively replaced by what they name (each inside a
group carrying the reference's own quantifier), so the body classifies as
`value_str` and the rule keeps its matched TEXT instead of a subtree of interior
models. Language-preserving — a reference and its body derive the same strings —
and declared, never inferred. It refuses with words on a cycle in the marked
subtree or a token terminal inside one.

**The body it produces is canonical.** Those inserted groups are new shapes and
the canonical rewrites are stated over shapes, so `inline_refs` re-runs the
per-body driver: the redundant group splices or collapses, and the literals and
arms that only became mergeable through inlining merge. Skipping it left
`number ::= digit+` as `([0-9])+` rather than `[0-9]+` — a group the parser
paid a frame per character to re-enter. Name folding and rule order are the
AST-level passes and are deliberately not re-run.

A directive naming an undefined rule is silently ignored. The `min=0`
relaxation applies only where it is **language-preserving** — to refs whose
target rule already derives ε. A required ref to a non-nullable noise rule
keeps its bound: relaxing it would widen the accepted language, and a widening
can make an unambiguous formulation ambiguous. Write `ws?` if you mean
optional.

## Key invariants

- **Grammar is canonical.** Every class has a lossless `to_grammar(flavour)`.
- **Round-trip fidelity.** `parse(text).to_text() == text` on every valid input.
- **Ambiguity is refused, by both engines.** Both engines apply the configured
  split decider top-down to select the preferred carvings, then refuse surviving
  arm alternatives that produce different model values unless a caller-supplied
  resolver resolves them. Ties keep their alternatives for the ambiguity check;
  chart order never breaks a semantic tie. The question is about VALUES, not
  derivation counts, and the decider is parse configuration both engines
  consult. The opt-out is the resolver, not a flag, and it reaches whichever
  engine chooses.
- **One way per task.** One parse function, one emit method, one round-trip
  method. No alternate APIs, and no sugar channel beside a real one.
- **No regression.** The suite stays green.

## Hard constraints

- **Never commit or push** unless the active plan records an explicit,
  still-current user grant for that effort.
- **No `# type: ignore`, `# noqa`, or `# pylint: disable`** without explicit
  permission. Fix the root cause.
- **`pyproject.toml` is harness** — never touch it, even under a broad grant.
  Fix the code or ask.
- **No `exec` or `eval`.** No external model/validation library — the
  `IrNamedTuple` spine IS the model layer.
- **No grammar-specific hardcoding in generic code**, and no privileged
  formulation: every mechanism works over ANY formulation of a language through
  the standard pipeline.
- **Parallel parsing has no privileged benchmark grammar.** JSON is one witness,
  never a special parser or policy case; MT must derive from grammar structure
  and produce material wins across every supported split shape.
- **The document-split floor is 2 KiB per worker.** That crossover was measured
  against thread startup. Do not hide an MT regression by raising the floor or
  suppressing an eligible row; remove duplicated planning/parsing/stitch work.
- **Never create git worktrees.**
- Tokenizer fixtures are fetched (`uv run python -m ext.API.hf`), never committed
  — they are LGPL. Tests skip when absent.
- Commits carry no `Co-Authored-By`; they are entirely the user's.

## Imports

```python
from lexic.compile import compile_text, compile_from_path, parse_grammar
from lexic.grammars import get_flavour, GBNF_FLAVOUR, ABNF_FLAVOUR
from lexic.ir.nodes import IrItem, IrAst, IrRule, IrLiteral, IrCharClass, IrRuleRef
from lexic.model import GrammarModel
```

Never `from src.lexic...` — `pyproject.toml` sets `pythonpath = ["src"]`.

## Session-usage watch (agent-heavy sessions)

When coordinating subagents, run `tools/usage_watch.sh <threshold> <poll-s>
<duration-s>` as a background task (e.g. `90 60 540`) and relaunch on every
wake. It polls the five-hour session utilization and exits `ALERT <pct>` at the
threshold. At **90%**: tell every in-flight agent to stop and report; write
partial state and a ledger line to the active plan. At **95%**: force it, plus a
"NEXT SESSION — start here" block above the plan's ledger.

Agents are told to **hold** (idle, state preserved), not exit. Then launch
`tools/usage_resume.sh` as a background task — it sleeps until the window
resets, confirms utilization dropped, and exits `RESUME <pct>`. On resume:
re-arm the watcher and `SendMessage` every held agent to continue.
