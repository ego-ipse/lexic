"""vs.py SEAT OUT CPU_SECONDS: ms per parse of the vyx benchmark document, and the part of it spent inside boundary verdicts, collection only between blocks."""
import gc, hashlib, json, sys, time
from tools.benchmark.bench import one_engine
from tools.benchmark.cases.grammars import BENCHES
try: from lexic.parsing.pda.runtime.kernel.verdicts.verdicts import Verdicts
except ImportError: from lexic.parsing.pda.runtime.kernel.verdicts import Verdicts
seat, out, want = sys.argv[1], sys.argv[2], float(sys.argv[3])
b = one_engine(next(x for x in BENCHES if x.name == "vyx"), seat, None, False); parse, doc = b.parse, b.document
clock = time.thread_time_ns; real = Verdicts._fork_verdict; deep = 0; acc = 0; calls = 0
def timed(self, *a):
    global deep, acc, calls
    if deep: return real(self, *a)
    deep = 1; calls += 1; t = clock()
    try: return real(self, *a)
    finally: acc += clock() - t; deep = 0
def nothing(self, *a): return 1
Verdicts._fork_verdict = timed
for _ in range(8): parse(doc)
gc.collect(); gc.disable(); acc = calls = 0; took = 0; k = 0
while took < want * 1e9:
    a = clock()
    for _ in range(20): parse(doc)
    took += clock() - a; k += 20; gc.collect()
inside, asked = acc, calls
real = nothing; a = clock()
for _ in range(20000): timed(None, 1, 2, 3, 4)
wrap = (clock() - a) / 20000
json.dump(dict(k=k, ms=took / k / 1e6, inside=inside / k / 1e6, calls=asked / k, wrap_ns=wrap, doc=hashlib.sha256(doc.encode()).hexdigest()[:16]), open(out, "w"))
