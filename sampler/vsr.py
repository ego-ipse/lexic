"""What of commit ac5ca352 costs the vyx document time OUTSIDE the boundary verdicts, on today's tree? On a GitHub runner.

Trees, all from one BASE: base; twin (base again, the A/A row); handlers, same, scope, floors (one part taken back each, parts.py); all (the four together).
`same` is not reached on this document (0 bytecodes differ), so it is a second control: only where the code lies changes.
RULE, written before the run. A job per row (lexic-pda, lexic-lex), 126 rounds, each one fresh process per tree, fourteen orders in turn (the seven rotations and their reverses), 6 s of CPU each. No round dropped and none added.
OUTSIDE is a parse's ms less what its outermost verdicts took. GAIN of a tree: base minus that tree per round, in % of base's whole ms of that round, 95% interval by Student's t over the rounds.
- CONTROL: twin's interval holds 0. If not, the job says METHOD UNSURE, and nothing is found on that row.
- WIDE: an interval wider than 0.8% from end to end is not decided.
- FOUND: a part's interval lies above 0 and its mean is above the largest distance from 0 that twin's and same's intervals reach. WORSE: wholly below 0. Else NOT SEEN, with the interval named.
- A part counts as found in the report only if it is FOUND on both rows; found on one, it is named as such.
- ALL: FOUND as for a part. If its interval ends below 0.4%, the cost is not in these lines but in layout or class shape: NOT THESE LINES.
WHOLE is printed beside it and decides nothing.
"""
import json, math, os, statistics as st, subprocess, sys
P = sys.executable; H = os.path.dirname(os.path.abspath(__file__)); T = ("base", "twin", "handlers", "same", "scope", "floors", "all"); N = int(os.environ.get("ROUNDS", 126)); CPU = os.environ.get("CPU", "6")
ROT = [T[k:] + T[:k] for k in range(7)]; ORD = [o for r in ROT for o in (r, r[::-1])]; SEATS = sys.argv[2:]
Q = {126: 1.9791}.get(N, 2.2)
def run():
    for seat in SEATS:
        for k in range(N):
            for t in ORD[k % 14]:
                subprocess.run([P, H + "/vs.py", seat, f"{H}/ds/{seat}-{t}-{k}.json", CPU], cwd=f"{H}/bt/{t}", env={**os.environ, "PYTHONPATH": "src:.", "PYTHONHASHSEED": "0"}, check=True)
def ci(x):
    m = st.mean(x); h = Q * st.stdev(x) / math.sqrt(len(x)); return m, m - h, m + h
def read():
    for seat in SEATS:
        D = {t: [json.load(open(f"{H}/ds/{seat}-{t}-{k}.json")) for k in range(N)] for t in T}; M = D["base"]
        assert len({d["doc"] for v in D.values() for d in v}) == 1
        print("\n==", seat)
        for t in T: print(t, "ms %.3f inside us %.1f calls %s wrapper ns %.0f" % (st.mean(d["ms"] for d in D[t]), 1e3 * st.mean(d["inside"] for d in D[t]), D[t][0]["calls"], st.mean(d["wrap_ns"] for d in D[t])))
        gain = lambda t, f: ci([(f(b) - f(x)) / b["ms"] * 100 for b, x in zip(M, D[t])])
        out = lambda d: d["ms"] - d["inside"]; say = lambda c: "%+.2f%% [%+.2f, %+.2f]" % c
        g = {t: gain(t, out) for t in T[1:]}; noise = max(abs(x) for t in ("twin", "same") for x in g[t][1:]); sure = g["twin"][1] <= 0 <= g["twin"][2]
        print("CONTROL", "holds" if sure else "METHOD UNSURE", "| controls reach %.2f%%" % noise)
        for t, c in g.items():
            v = "WIDE" if c[2] - c[1] > .8 else "control" if t in ("twin", "same") else "WORSE" if c[2] < 0 else "FOUND" if sure and c[1] > 0 and c[0] > noise else "NOT SEEN"
            if t == "all" and v != "WIDE" and c[2] < .4: v += ", NOT THESE LINES"
            print(f"gain of {t}: outside", say(c), v, "| whole", say(gain(t, lambda d: d["ms"])))
if sys.argv[1] == "run": run()
read()
