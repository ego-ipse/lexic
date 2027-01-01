"""Is the vyx document's slowdown inside the boundary verdicts or outside them? main (800fc6d9) against 7f3afb8b and 05a3fc3c, on a GitHub runner.

RULE, written before the run. A job per row (lexic-pda, lexic-lex), 80 rounds, each one fresh process per tree, the six orders of the three trees in turn, 6 s of CPU each. No round dropped and none added.
Per round and tree, each as tree minus main in % of main's whole ms of that round: WHOLE, INSIDE (outermost verdicts, clock included), OUTSIDE = WHOLE - INSIDE. 95% interval, Student t over the rounds.
Each row and tree is read alone, in this order:
- WIDE: WHOLE's interval is wider than +-1.4%: not decided, nothing else is read.
- NO LOSS: WHOLE's low end is not above 0: nothing is placed.
- IN THE VERDICTS: INSIDE lies above 0 and OUTSIDE does not.
- OUTSIDE THEM: OUTSIDE lies above 0 and INSIDE does not.
- BOTH: both lie above 0; each one's share is named.
- NOT SPLIT: neither does.
An interval wholly below 0 is named as a gain. The wrapper's own cost per call is reported per tree; it is not taken off.
"""
import itertools, json, math, os, statistics as st, subprocess, sys
P = sys.executable; H = os.path.dirname(os.path.abspath(__file__)); T = ("800fc6d9", "7f3afb8b", "05a3fc3c"); N = int(os.environ.get("ROUNDS", 80)); CPU = os.environ.get("CPU", "6")
ORD = list(itertools.permutations(T)); SEATS = sys.argv[2:]
Q = {80: 1.9905}.get(N, 2.2)
def run():
    for seat in SEATS:
        for k in range(N):
            for t in ORD[k % 6]:
                subprocess.run([P, H + "/vs.py", seat, f"{H}/ds/{seat}-{t}-{k}.json", CPU], cwd=f"{H}/bt/{t}", env={**os.environ, "PYTHONPATH": "src:.", "PYTHONHASHSEED": "0"}, check=True)
def ci(x):
    m = st.mean(x); h = Q * st.stdev(x) / math.sqrt(len(x)); return m, m - h, m + h
def read():
    for seat in SEATS:
        D = {t: [json.load(open(f"{H}/ds/{seat}-{t}-{k}.json")) for k in range(N)] for t in T}; M = D[T[0]]
        assert len({d["doc"] for v in D.values() for d in v}) == 1
        print("\n==", seat)
        for t in T: print(t, "ms %.3f inside us %.1f calls %s wrapper ns %.0f" % (st.mean(d["ms"] for d in D[t]), 1e3 * st.mean(d["inside"] for d in D[t]), D[t][0]["calls"], st.mean(d["wrap_ns"] for d in D[t])))
        for t in T[1:]:
            w = ci([(d["ms"] - m["ms"]) / m["ms"] * 100 for d, m in zip(D[t], M)]); i = ci([(d["inside"] - m["inside"]) / m["ms"] * 100 for d, m in zip(D[t], M)])
            o = ci([(d["ms"] - d["inside"] - m["ms"] + m["inside"]) / m["ms"] * 100 for d, m in zip(D[t], M)])
            v = "WIDE" if w[2] - w[1] > 2.8 else "NO LOSS" if w[1] <= 0 else "IN THE VERDICTS" if i[1] > 0 >= o[1] else "OUTSIDE THEM" if o[1] > 0 >= i[1] else "BOTH" if min(i[1], o[1]) > 0 else "NOT SPLIT"
            for n, x in (("WHOLE", w), ("INSIDE", i), ("OUTSIDE", o)): print(f"{t} {n:8} {x[0]:+.2f}% [{x[1]:+.2f}, {x[2]:+.2f}]")
            print(t, v)
if sys.argv[1] == "run": run()
read()
