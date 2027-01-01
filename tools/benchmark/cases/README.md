# Benchmark cases

Canonical grammars, corpora, acceptance fixtures, and their authored directive
variants. Every engine derives its input from these cases.

`grammars.py` holds the roster (`Bench`, `BENCHES`) and the real languages'
sources. The grammars that exist to exercise one route live by family:
`engine_reach.py` the engine routes and the fold rows (island-earley,
dense-earley), `split_shapes.py` the split routes.

A case times one document, or, with a `Messages` record (`messages.py`), a list
of short ones parsed in turn. `vyx-mixed` and `vyx-long` are the two cases of the
second kind. Their lists (`vyx_messages.py`) are written by `select_vyx.py`, run
over the comparison base's `src`: a packet is kept when THAT revision's
predictive engine answers it as Earley does, separately without directives and
under `@lexical`. The tree under test is never asked, because a list both must
answer hides every answer the tree lost. For the same reason the two rows show
no gains and are no average over vyx.

They have two rows each, `lexic-pda` and `lexic-lex`. A pass goes through
`CompiledGrammar.parse`, so a packet the predictive engine declines pays for its
Earley run. Half of `vyx-mixed`'s packets spell their line ends as `\n`, on one
line, because that is where vyx is ambiguous.

`vyx-long` holds only what the base answers by itself. Under `@lexical` that
leaves out long packets of most key-value lines with escaped line ends (`k=v`,
`a: b=c`, `T:n=o:a`), so a green `vyx-long` / `lexic-lex` does not mean that long
lexical packets are fast.
