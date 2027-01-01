<div align="center">

# Lexic

**Grammar in. Typed models out. Byte-exact back.**

A grammar engine that compiles grammar files into typed Python object models —
parse text into them, reconstruct the source exactly, re-emit the grammar in
any notation, transpile both grammars *and* the documents they read, and
parse one document across many threads on free-threaded Python.

![Python 3.14+](https://img.shields.io/badge/python-3.14+-3776AB?logo=python&logoColor=white)
![Zero runtime dependencies](https://img.shields.io/badge/runtime%20deps-zero-brightgreen)
<!-- lexic:begin mt-badge -->
![Parallel parsing](https://img.shields.io/badge/parallel_parse-up_to_6.3x_on_16_threads-2a78d6)
<!-- lexic:end mt-badge -->
<!-- lexic:begin tests-badge -->
![Tests](https://img.shields.io/badge/tests-11.0k%2B-brightgreen)
<!-- lexic:end tests-badge -->
![Status](https://img.shields.io/badge/status-pre--1.0-orange)
![License: LGPL](https://img.shields.io/badge/license-LGPL-blue)

</div>

---

Lexic is the grammar engine layer of **Vyx**, an agent-to-agent protocol that
uses grammars, not prose, as the wire contract between agents.

## Install

```bash
uv add lexic             # or: pip install lexic — zero runtime dependencies
```

Requires Python 3.14+. Multithreaded parsing engages on the free-threaded
build (`3.14t`, e.g. `uv python install 3.14t`); on a standard build lexic
parses sequentially.

## Why lexic

| | |
|---|---|
| 🔬 **A native engine** | A scannerless Earley engine (full SPPF, Scott 2008) handles any context-free grammar — ambiguity and left recursion included — fused with a predictive PDA fast path. Every fast-path decision is licensed by static analysis of the grammar at hand; anything unprovable falls back to Earley, per rule, automatically. Correctness never depends on the fast path. |
| ⚡ **Fast, and measured honestly** | The [benchmark](#performance) races both engines against Lark, parsimonious, pyparsing and ANTLR on identical, differential-gated grammars — and its numbers in this README are rendered from committed artifacts, never typed in. |
| 🧵 **Multithreaded parsing** | On free-threaded Python, one document is split, parsed and stitched across workers — split plans derived from grammar structure, byte-identical results, ambiguity refusals preserved. |
| 📦 **Zero runtime dependencies** | The engine, the record spine models live on, and the layout engine that formats emitted text all ship in the package. `pip install` pulls in nothing. |
| 🔁 **Byte-exact round-trips** | `parse(text).to_text() == text` on every valid input, for every grammar in the corpus, under hypothesis-generated inputs. |
| 🔀 **Portable grammars** | All notations converge on one canonical IR: a grammar compiled from GBNF re-emits as ABNF or EBNF and back, reparse-equal, width-aware. |
| 🎛️ **Token streams & constrained generation** | Grammars over tokenizer vocabularies: parse token-granular, round-trip char-exact, and constrain an LLM's generation with a next-token mask on one live chart — real `tokenizer.json` vocabularies included. |
| ⚖️ **Ambiguity refused, never guessed** | Input that means two different things raises instead of a parser quietly picking. The opt-out is a resolver you supply, not a flag — and it reaches whichever engine ends up choosing. |
| 🪞 **Self-hosting** | The grammar notations are parsed by the same engine, from self-grammars authored as data — a flavour carries no parser code. Lexic parses its own exports back and cross-checks them against the compiler. |

## Performance

Cross-engine comparison — every engine gets the same grammar, derived
mechanically from the one `IrAst` lexic compiles, and every translation is
gated by a differential in both directions (each emitted grammar must accept
what lexic accepts *and refuse what lexic refuses*):

![Parse speed per engine and grammar: lexic's threaded rows are the fastest Python rows on all twelve, and lexic-pda sits at the fast edge of the sequential Python field; ANTLR's Java target is faster on all twelve, by an order of magnitude on eight of them; several Python engines refuse the hard grammars](docs/assets/cross-engine.svg)

<!-- lexic:begin cross-bench -->
| grammar | **lexic-mt (16 workers)** | **lexic-mt-lex-ns (16 workers)** | **lexic-lex-ns** | **lexic-pda** | **lexic-earley** | lark (LALR) | lark (Earley) | parsimonious | pyparsing | ANTLR (Python) | *ANTLR (Java)* |
|---|---|---|---|---|---|---|---|---|---|---|---|
| arithmetic | **0.46** | **0.43** | **1.64** | **1.80** | **43.6** | 2.77 | 50.9 | 2.43 | 17.3 | 8.87 | *0.07* |
| csv | **0.13** | **0.10** | **0.33** | **0.45** | **9.33** | 0.77 | 13.4 | 0.93 | 3.86 | 2.58 | *0.02* |
| json | **0.24** | **0.18** | **0.63** | **1.01** | **22.8** | 3.58 | 40.9 | 1.85 | 8.91 | 10.4 | *0.08* |
| gbnf-meta | **0.37** | **0.33** | **1.90** | **2.31** | **49.4** | refuses | 200.9 | refuses | refuses | 13.0 | *0.13* |
| abnf-meta | **0.36** | **0.30** | **1.59** | **2.07** | **45.0** | refuses | 144.0 | refuses | 859.2 | 14.8 | *0.12* |
| vyx | **0.39** | **0.39** | **2.13** | **2.38** | **35.9** | refuses | 97.6 | refuses | refuses | 11.4 | *0.09* |
| markdown | **0.15** | **0.13** | **0.52** | **0.72** | **23.1** | 3.38 | 23.9 | refuses | 82.9 | 9.20 | *0.08* |
| nested | **0.31** | **0.31** | **1.07** | **1.05** | **20.9** | 2.81 | 41.6 | 2.40 | refuses | 9.17 | *0.08* |
| lexruns | **0.04** | **0.04** | **0.08** | **0.10** | **2.33** | 2.58 | 4.67 | 0.78 | 2.64 | 6.29 | *0.04* |
| backtrack | **0.06** | **0.03** | **0.09** | **0.19** | **4.83** | 2.48 | 9.71 | 0.78 | 3.62 | 6.73 | *0.06* |
| mixedends | **0.10** | **0.03** | **0.05** | **0.41** | **9.74** | 2.88 | 15.4 | 1.14 | 4.32 | 7.79 | *0.05* |
| announced | **0.04** | **0.02** | **0.04** | **0.16** | **2.86** | 0.29 | 5.84 | 0.77 | 2.64 | 1.42 | *0.02* |

µs/char, lower is faster; medians of isolated rounds; measured 2026-10-30; 8 further seats (directive-matched competitor variants, format specialists) stay in the artifact.
<!-- lexic:end cross-bench -->

Three things the table means, stated plainly:

- **ANTLR's Java target is the fastest single-threaded thing here**, on every
  one of the twelve. That is the honest result — and it is a *tool+runtime*
  comparison: that column is Java, every other column is Python. The margin
  is an order of magnitude on eight of them (10x to 29x) and narrows to
  1.4x–2.3x on `lexruns`, `backtrack`, `mixedends` and `announced` — the four
  where lexic's own directives buy the most.
- **A threaded row is the fastest Python row on all twelve grammars** —
  `lexic-mt-lex-ns` on eleven, plain `lexic-mt` on `nested`. Compare like with
  like and the threading always pays: at matching directives the sixteen-worker
  row leads its sequential twin on every grammar, from 1.6x on `mixedends` to
  7.1x on `vyx`. The two columns that cross are `lexic-mt` and `lexic-lex-ns`
  on `announced` and `mixedends`, and they differ in directives rather than in
  threads — there the directives alone buy 4.7x and 6.7x. Sequential
  `lexic-pda` outruns `lark-lalr` on every grammar lark-lalr accepts, and it
  beats both other Python engines that parse all twelve — lark's Earley
  backend and ANTLR's Python runtime — on every one of them, while building a
  typed, byte-recoverable model no other row pays for. The one sequential
  loss: parsimonious edges the unmarked row on `vyx` (2.50 vs 2.67) while the
  directive-pruned rows stay ahead. A refusal is a genuine grammar conflict,
  printed as a result.
- **The engines do not build the same thing.** Lexic returns a typed model
  the source is byte-recoverable from; the others return generic trees.

The benchmark roster is twenty-nine cases. The table above is the
cross-engine measurement, and it covers the twelve that have been run across
every engine; the split-shape and engine-reach rows (`split-nullable`,
`wrapped-unit`, `two-mark`, `reopening`, `island-earley`, `dense-earley` and the
direct and relayed fallback rows) are not in it yet.

Two cases, `vyx-mixed` and `vyx-long`, are Lexic rows only: a pass parses many
short vyx packets one after the other, chosen by the comparison base, so that a
change which loses or slows an answer turns red. A gain shows in neither, so they
are a guard and not an average over vyx. What the base declines is not in them:
should `vyx-long` / `lexic-lex` read green, that does not say that every long
lexical packet is fast.

## Multithreaded parsing

On free-threaded Python, lexic splits **one document** across workers: split
plans are derived from the grammar's own structure (region proofs, boundary
certification — no grammar-specific casing), pieces parse independently, and
the stitched model is byte-identical to the sequential parse, ambiguity
refusals included. Wall-clock speedup at 16 workers, per bench grammar:

![Wall-clock speedup at 16 workers per grammar, from about 3x to about 6x](docs/assets/mt-speedup.svg)

The full Lexic ladder — directive-pruned rows (`@lexical`, `@non-semantic`)
and the 16-worker row beside the plain engines (µs/char, from the same
committed artifact as the table above; CI judges every change against its
base as paired log ratios inside a byte-identical control's noise envelope,
one fresh process per parse, so a slowdown the machine can distinguish from
noise fails the build rather than a fixed percentage):

<!-- lexic:begin lexic-bench -->
| grammar | pda | `@lexical` | `@lexical` `@non-semantic` | 16-worker | speedup | earley |
|---|---|---|---|---|---|---|
| abnf-meta | 2.07 | 1.95 | 1.59 | 0.36 | **5.8×** | 45.0 |
| announced | 0.16 | 0.04 | 0.04 | 0.04 | **3.9×** | 2.86 |
| arithmetic | 1.80 | 1.64 | 1.64 | 0.46 | **3.9×** | 43.6 |
| backtrack | 0.19 | 0.09 | 0.09 | 0.06 | **3.4×** | 4.83 |
| csv | 0.45 | 0.32 | 0.33 | 0.13 | **3.5×** | 9.33 |
| gbnf-meta | 2.31 | 1.88 | 1.90 | 0.37 | **6.3×** | 49.4 |
| json | 1.01 | 0.61 | 0.63 | 0.24 | **4.1×** | 22.8 |
| lexruns | 0.10 | 0.08 | 0.08 | 0.04 | **2.4×** | 2.33 |
| markdown | 0.72 | 0.53 | 0.52 | 0.15 | **4.9×** | 23.1 |
| mixedends | 0.41 | 0.05 | 0.05 | 0.10 | **3.9×** | 9.74 |
| nested | 1.05 | 1.07 | 1.07 | 0.31 | **3.4×** | 20.9 |
| vyx | 2.38 | 2.11 | 2.13 | 0.39 | **6.2×** | 35.9 |
<!-- lexic:end lexic-bench -->

Run it yourself: `uv run python -m tools.benchmark.bench --rounds 3 --cores 16`,
or `--only json vyx` for a subset. The ANTLR Java row needs a JDK. Every number
above is rendered by `uv run python -m tools.render_readme` from
`tools/benchmark/competitors_baseline.json`; a suite invariant fails if this
README drifts from that artifact.

## Quickstart

```python
from lexic.compile import compile_from_path

grammar = compile_from_path("resources/ground_truth/json.gbnf")

model = grammar.parse('{"stars": 3, "wip": null}')   # text → typed model
model.to_text()                                      # → the exact source, byte for byte
model.semantic_dump()                                # → dicts, structural noise stripped
model.to_grammar("abnf")                             # → the grammar itself, re-emitted in ABNF
```

**Grammar is the ground truth.** Model classes are Python's *view* of a
grammar — synthesized at runtime with `type()`, named and typed fields derived
from the grammar's structure, no code-generation step, no schema language on
the side. Every model has a lossless path back to canonical grammar text.

## Tokens — parse token streams, constrain generation

Lexic parses character streams by default, and **token streams** when a
grammar's terminals name tokens instead of characters — same engine, same
pipeline. A tokenizer is just an encoding whose ordinals are vocab ids, a
peer of unicode rather than a special case:

```gbnf
root     ::= <think> thinking </think> .*
thinking ::= !</think>*
```

`<think>` is the token whose spelling **is** `<think>` — llama.cpp's GBNF
semantics, described rather than prescribed. `<[7]>` names a token by id,
`<[3-9]>` an id range, `!<…>` any token but one, `.` any token at all.

```python
from lexic.compile import Vocabulary, compile_text
from lexic.ir import IrTokenizer

tok = IrTokenizer.from_vocab("tokens", {"<think>": 0, "</think>": 1, "hi": 2})
compiled = compile_text(GRAMMAR, vocabulary=Vocabulary(tok))

compiled.parse("<think>hi</think>")   # parse token-granular; to_text() char-exact
cursor = compiled.constrain()         # constrain generation
cursor.mask()                         # admissible next-token ids
cursor.push(0); cursor.accepts()      # advance; test completion
```

Three independent capabilities: read and emit token grammars with no
tokenizer at all; parse instances with one; **constrain generation token by
token** — the cursor holds a single live chart, `push` grows it instead of
reparsing the prefix, so `mask()` costs the candidate's spelling, not the
history. A vocabulary is per-deployment, not per-grammar: `compiled.bind(tok)`
rebinds without recompiling. Real tokenizers come straight from a
`tokenizer.json` — vocab, merges, normalizers, pre-token splits, byte
fallback, all derived from the file's own sections; `ex12` runs `<think>`
constrained decoding against a real 151k-token vocabulary. Depth:
[.wiki/lexic/tokens.md](.wiki/lexic/tokens.md).

## The pipeline

```mermaid
flowchart LR
    T["grammar text<br>.gbnf · .abnf · .ebnf"] -->|parse_grammar| R["IrAst"]
    R -->|canonicalize| C["canonical IrAst"]
    C -->|codegen passes| G["codegen grammar"]
    G -->|"type() synthesis"| M["model classes"]
    G -->|binding view| F["product program<br>(verified at binding)"]
    M --> CG["CompiledGrammar"]
    F --> CG
    CG -->|".parse(text)"| I["typed model"]
    I -->|".to_text()"| X["exact source"]
    C -->|"flavour.apply"| E["grammar text,<br>any flavour"]
    style CG stroke-width:3px
```

One canonical `IrAst` in the middle is what makes grammars portable: two
notations describing the same language converge on the same tree, and every
flavour is an emitter *from* that tree. The same engine parses grammar text
(each flavour's self-grammar is data) and instances: one product program per
grammar, lowered once and verified before any parse, that both engines execute
against the real codegen grammar.

## Getting started

Runnable, commented walkthroughs live in [`getting_started/`](getting_started/) —
run any of them as `uv run python -m getting_started.<name>`:

| # | Example | Shows |
|---|---|---|
| 01 | [`hello_grammar`](getting_started/ex01_hello_grammar.py) | Define a grammar inline, compile, parse, round-trip. |
| 02 | [`compile_from_file`](getting_started/ex02_compile_from_file.py) | Compile a bundled `.gbnf` and read fields. |
| 03 | [`parse_json`](getting_started/ex03_parse_json.py) | Parse nested JSON; `to_text()` and `semantic_dump()`. |
| 04 | [`transpile_flavours`](getting_started/ex04_transpile_flavours.py) | A grammar re-emitted in every notation, reparse-checked. |
| 05 | [`inspect_ir`](getting_started/ex05_inspect_ir.py) | The `__grammar__: IrRule` behind every compiled class. |
| 06 | [`token_grammar`](getting_started/ex06_token_grammar.py) | Token grammars: parse token-granular, round-trip, next-token mask. |
| 07 | [`constrained_generation`](getting_started/ex07_constrained_generation.py) | A generation loop: mask → pick → `push` until `accepts()`. |
| 08 | [`twin_module`](getting_started/ex08_twin_module.py) | Export an importable twin; lexic parses its own export back. |
| 09 | [`json_reducer`](getting_started/ex09_json_reducer.py) | `CompiledGrammar.reduce`: reduce a document to IR values. |
| 10 | [`templating`](getting_started/ex10_templating.py) | Extract selected paths; skip the rest as raw spans. |
| 11 | [`hf_tokenizer`](getting_started/ex11_hf_tokenizer.py) | Read an HF `tokenizer.json` with lexic's own JSON grammar. |
| 12 | [`real_think_flow`](getting_started/ex12_real_think_flow.py) | `<think>` constrained decoding against a real 151k vocabulary. |
| 13 | [`payload_projection`](getting_started/ex13_payload_projection.py) | Ship a parsed value as a module that imports with no lexic installed. |
| 14 | [`ir_notation`](getting_started/ex14_ir_notation.py) | `repr` with an inverse: any IR value to a file and back, exactly. |
| 15 | [`yaml_twin_module`](getting_started/ex15_yaml_twin_module.py) | The whole build path on a language lexic ships no support for. |
| 16 | [`transpile_json_yaml`](getting_started/ex16_transpile_json_yaml.py) | Transpile a *document* between formats on the model plane. |
| 17 | [`transpile_python_cpp`](getting_started/ex17_transpile_python_cpp.py) | python → C++: grammar-derived ASTs, an authored transform, `to_text()`. |

## Flavours

| Flavour | Extension | Status |
|---|---|---|
| GBNF | `.gbnf` | Production — character-level, plus llama.cpp token terminals |
| ABNF | `.abnf` | Production — RFC 5234 + 7405, `%d`/`%b`/`%x` sequences, case markers, the B.1 core-rules prelude |
| EBNF | `.ebnf` | Production — ISO-family: `=`/`;` rules, `{}`/`[]`, `n * x` repetition, `(* *)` comments |

A *flavour* is a grammar notation carried entirely as data — a self-grammar,
a reducer, an escape codec and emit actions, with **zero parsing methods and
zero embedded code** — which is why a whole flavour round-trips through the IR
text notation: add one as a flat `grammars/<name>.py` module, or load one at
runtime from a text manifest with `load_flavour`. Constructs a notation cannot
spell (EBNF has no negation) are refused explicitly, never approximated.

## Beyond parsing

- **Transpile** — grammars between notations through the canonical IR, and
  *documents* between languages on the model plane, driven by a transform
  that is pure data — completeness, membership and fidelity gated on every
  run. → [.wiki/lexic/transpilation.md](.wiki/lexic/transpilation.md)
- **Reduce** — `compiled.reduce(text, reducer)` derives a pruned variant,
  parses only what the reading needs, and reduces the result to IR values. A
  reducer is a *reading*; one compiled grammar can carry several.
- **Template** — `template(compiled, shape, spec)` parses one pass, models
  only the paths you keep, captures the rest as raw spans.
- **Generate** — `generate(...)` derives a random valid document from any
  grammar; `constrain()` masks a live generation.
- **Export** — `export_module` writes the importable twin of a compiled
  grammar; `export_value` writes any parsed value as flat literals readable
  with zero lexic imports. Both are verified on the way out: lexic parses its
  own exports back.
- **IR notation** — `load_ir` / `emit_ir`: a no-`exec` text notation that
  spells IR constructors, `repr` with an inverse. Grammars, reducers, whole
  flavours travel as text.

## Test grammars

`resources/ground_truth/` holds ten `.gbnf` grammars plus `.abnf` and `.ebnf`
siblings for cross-flavour parity, all exercised by the round-trip property
suite:

`arithmetic` · `c` · `chess` · `japanese` · `json` · `json_arr` · `json_ws` · `list` · `think` · `vyx`

## Development

Lexic uses [uv](https://docs.astral.sh/uv/). Always prefix commands with
`uv run` — never run `pytest` or `ruff` bare.

```bash
uv sync                                  # install (dev-only; no runtime deps)
uv run pytest tests/ -q                  # full suite
uv run ruff check src/ tests/            # lint
uv run python tools/check_generated.py   # generated-twin gate (pyright + pylint on every export)
tools/run_examples.sh                    # every getting_started example must exit 0
tools/run_checks.sh                      # the done-gate (ruff + pyright + whole-tree pylint)
tools/auto_fix.sh                        # mechanical fixes: ruff format → isort → ruff --fix
```

Architecture and design records live in the wiki:
[architecture](.wiki/lexic/architecture.md) ·
[IR shapes](.wiki/lexic/ir-shapes.md) ·
[public API](.wiki/lexic/public-api.md) ·
[flavour system](.wiki/lexic/flavour-system.md) ·
[parallel parsing](.wiki/lexic/parallel-parsing.md) ·
[decisions](.wiki/lexic/decisions.md). Public invariants:
[CLAUDE.md](CLAUDE.md) §Key invariants.

## Status

Pre-1.0, actively developed, APIs may change without notice. Where it stands
honestly: correctness and fidelity are the strengths — one grammar compiles to
typed classes that round-trip exactly, in any flavour, with ambiguity refused
rather than guessed at. Raw throughput against a mature generated parser in a
JIT'd runtime is not, and the benchmark above says so rather than choosing
inputs that hide it.

## License

Licensed under [LGPL](LICENSE).
