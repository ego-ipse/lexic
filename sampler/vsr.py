"""Where between main and 7f3afb8b does the vyx document's loss OUTSIDE the boundary verdicts come in? On a GitHub runner.

Trees: 800fc6d9 (main); larger (main with FlatArm and FlatClone as large as on the branch, larger.py); f863c367 (live set in, nothing later); ccc8f8a0 (everything before the deferral); 7f3afb8b.
RULE, written before the run. A job per row (lexic-pda, lexic-lex), 80 rounds, each one fresh process per tree, ten orders in turn (the five rotations and their reverses), 6 s of CPU each. No round dropped and none added.
OUTSIDE is a parse's ms less what its outermost verdicts took. Per round, in % of main's whole ms of that round, 95% interval by Student's t over the rounds.
- TOTAL = 7f3afb8b minus main. If its interval is not above 0, nothing is placed.
- FOUR STEPS: larger minus main; f863c367 minus main; ccc8f8a0 minus f863c367; 7f3afb8b minus ccc8f8a0. The last three add up to TOTAL.
- WIDE: a step's interval is wider than +-0.7%: that step is not decided.
- A STEP: its interval lies above 0. A GAIN: wholly below 0. Else NONE SEEN, with the interval named.
- ONE PLACE: exactly one of the last three is a step and holds at least two thirds of TOTAL. SPREAD: at least two are steps. Else NOT PLACED.
- The larger tables explain the part `larger minus main` shows, only if it is a step.
WHOLE is printed beside it and decides nothing. The wrapper's cost per call is reported per tree and not taken off.
"""
import json, math, os, statistics as st, subprocess, sys
P = sys.executable; H = os.path.dirname(os.path.abspath(__file__)); T = ("800fc6d9", "larger", "f863c367", "ccc8f8a0", "7f3afb8b"); N = int(os.environ.get("ROUNDS", 80)); CPU = os.environ.get("CPU", "6")
ROT = [T[k:] + T[:k] for k in range(5)]; ORD = [o for r in ROT for o in (r, r[::-1])]; SEATS = sys.argv[2:]
Q = {80: 1.9905}.get(N, 2.2)
def run():
    for seat in SEATS:
        for k in range(N):
            for t in ORD[k % 10]:
                subprocess.run([P, H + "/vs.py", seat, f"{H}/ds/{seat}-{t}-{k}.json", CPU], cwd=f"{H}/bt/{t}", env={**os.environ, "PYTHONPATH": "src:.", "PYTHONHASHSEED": "0"}, check=True)
def ci(x):
    m = st.mean(x); h = Q * st.stdev(x) / math.sqrt(len(x)); return m, m - h, m + h
def read():
    for seat in SEATS:
        D = {t: [json.load(open(f"{H}/ds/{seat}-{t}-{k}.json")) for k in range(N)] for t in T}; M = D[T[0]]
        assert len({d["doc"] for v in D.values() for d in v}) == 1
        print("\n==", seat)
        for t in T: print(t, "ms %.3f inside us %.1f calls %s wrapper ns %.0f" % (st.mean(d["ms"] for d in D[t]), 1e3 * st.mean(d["inside"] for d in D[t]), D[t][0]["calls"], st.mean(d["wrap_ns"] for d in D[t])))
        out = lambda d: d["ms"] - d["inside"]
        dif = lambda a, b, f: ci([(f(x) - f(y)) / m["ms"] * 100 for x, y, m in zip(D[a], D[b], M)])
        say = lambda c: "%+.2f%% [%+.2f, %+.2f]" % c
        total = dif(T[4], T[0], out); print("TOTAL outside", say(total), "| whole", say(dif(T[4], T[0], lambda d: d["ms"])))
        steps = {}
        for a, b in ((T[1], T[0]), (T[2], T[0]), (T[3], T[2]), (T[4], T[3])):
            c = dif(a, b, out); steps[a] = c
            v = "WIDE" if c[2] - c[1] > 1.4 else "A STEP" if c[1] > 0 else "A GAIN" if c[2] < 0 else "NONE SEEN"
            print(f"{a} - {b}: outside", say(c), v, "| whole", say(dif(a, b, lambda d: d["ms"])))
        up = [steps[t] for t in T[2:] if steps[t][1] > 0 and steps[t][2] - steps[t][1] <= 1.4]
        print("NOTHING TO PLACE" if total[1] <= 0 else "ONE PLACE" if len(up) == 1 and up[0][0] >= total[0] * 2 / 3 else "SPREAD" if len(up) >= 2 else "NOT PLACED")
if sys.argv[1] == "run": run()
read()
