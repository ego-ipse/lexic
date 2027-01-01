"""Where the benchmark document's slowdown sits: main (800fc6d9) against 7f3afb8b by code group,
on a GitHub runner.

RULE, written before the run, the local one with 80 pairs for 40. 80 pairs of fresh processes per
row (lexic-pda, lexic-lex), a job per row, the order swapped every pair, 6 s of sampled CPU each. Per pair and group: ms on the branch minus ms
on main, over main's whole ms of that pair; 95% interval, Student t over the pairs.
- TOTAL not above 0: this box doesn't show the slowdown and nothing is placed.
- ONE PLACE: a group whose interval lies above 0 and whose mean is at least half the total, while
  no other group's interval lies above 0.
- SPREAD: anything else. A group whose interval is wider than +-0.3% of the whole is marked WIDE.
No pair is dropped and none added.
"""
import collections, json, math, os, statistics as st, subprocess, sys
P = sys.executable; H = os.path.dirname(os.path.abspath(__file__)); T = ("800fc6d9", "7f3afb8b"); N = 80
SEATS = sys.argv[2:]
def group(n):
    f = n.split(":")[0]
    for k, v in (("verdicts", "verdicts, sides, sets"), ("kernel/sides", "verdicts, sides, sets"), ("floors", "verdicts, sides, sets"), ("deferral", "deferral"), ("kernel/decisions", "attempts (decisions)"), ("attempt_inline", "attempts (inline loops)"), ("kernel/execution", "execution"), ("runtime/kernel/", "driver"), ("admission", "admission"), ("matchers", "matchers"), ("runtime/build", "build"), ("bake/", "build"), ("gating", "gating"), ("islands", "islands, Earley"), ("earley", "islands, Earley")):
        if k in f: return v
    return "rest"
def run():
    for seat in SEATS:
        for k in range(N):
            for t in T[:: 1 if k % 2 else -1]:
                subprocess.run([P, H + "/ds.py", seat, f"{H}/ds/{seat}-{t}-{k}.json", "6"], cwd=f"{H}/bt/{t}", env={**os.environ, "PYTHONPATH": "src:.", "PYTHONHASHSEED": "0"}, check=True)
def ci(x):
    m = st.mean(x); h = 1.9905 * st.stdev(x) / math.sqrt(len(x)); return m, m - h, m + h
def read():
    for seat in SEATS:
        g = {t: [] for t in T}
        for t in T:
            for k in range(N):
                d = json.load(open(f"{H}/ds/{seat}-{t}-{k}.json")); c = collections.Counter()
                for n, v in d["fn"].items(): c[group(n)] += v / d["n"] * d["ms"]
                c["TOTAL"] = d["ms"]; g[t].append(c)
        print("\n==", seat); a, b = g[T[0]], g[T[1]]
        for n in sorted({k for c in a + b for k in c}, key=lambda n: -st.mean(c[n] for c in a)):
            m, lo, hi = ci([(y[n] - x[n]) / x["TOTAL"] * 100 for x, y in zip(a, b)]); p, q = st.mean(c[n] for c in a), st.mean(c[n] for c in b)
            print(f'{n:26} ms {p:6.3f} {q:6.3f}  change {m:+.2f}% [{lo:+.2f}, {hi:+.2f}] {"WIDE" if hi - lo > .6 else "    "}')
if sys.argv[1] == "run": run()
read()
