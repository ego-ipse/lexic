"""ds.py SEAT OUT CPU_SECONDS: ms per parse of the vyx benchmark document by function, sampled every ms of CPU, no collection inside a sampled parse."""
import collections, gc, json, signal, sys, time
from tools.benchmark.bench import one_engine
from tools.benchmark.cases.grammars import BENCHES
seat, out, want = sys.argv[1], sys.argv[2], float(sys.argv[3])
b = one_engine(next(x for x in BENCHES if x.name == "vyx"), seat, None, False); parse, doc = b.parse, b.document
for _ in range(8): parse(doc)
fn = collections.Counter(); on = False; n = 0
def hit(_s, f):
    global n
    if on and f is not None: n += 1; fn[f.f_code] += 1
signal.signal(signal.SIGPROF, hit); gc.collect(); gc.disable(); took = 0.0; k = 0
signal.setitimer(signal.ITIMER_PROF, .001, .001)
while took < want:
    on = True; a = time.process_time()
    for _ in range(20): parse(doc)
    took += time.process_time() - a; on = False; k += 20; gc.collect()
signal.setitimer(signal.ITIMER_PROF, 0); r = collections.Counter()
for c, v in fn.items(): r[c.co_filename.split("/src/lexic/")[-1].split("/pda/")[-1] + ":" + c.co_qualname] += v
json.dump(dict(n=n, k=k, ms=took / k * 1000, fn=r), open(out, "w"))
