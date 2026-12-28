"""
Single-instance G6K-CPU sieve worker, memory-conscious, JSON out. Designed to be run
as an ISOLATED SUBPROCESS by frontier_sweep.py so that an OOM/timeout kills only this
child (its RAM is reclaimed immediately) and the sweep continues.

Memory levers (the answer to "reduce memory to reach higher dims"):
  - default_sieve: bgj1 (fast, exact, more RAM); hk3 = triple/3-sieve (saturates at a
    SMALLER database => less RAM, more time). NOTE: hk3 requires the macOS/arm64 G6K
    stack fix in patches/ (otherwise it SIGBUS-crashes at any dimension).
  - dim4free (d4f_min): more dimensions-for-free => smaller effective sieve dimension
    n_eff => DB size ~ (4/3)^(n_eff/2) shrinks. Costs some lambda_1 accuracy.
  - saturation_ratio: lower => smaller DB (passed for large n).

Environment:
  G6K_PATH   path to the G6K checkout (so `import g6k` works). Required unless g6k is
             already importable. fpylll must also be importable.
  ILC_CACHE  directory for cached generator.php instances (default: ../cache).

Usage: sieve_one.py <index> <seed> <threads> [sieve=bgj1] [d4f_min=0] [sat_ratio]
Prints one JSON line with n, norm, ratio (norm/exact-GH), secs, and the vector.
"""
from __future__ import annotations
import sys, os, json, math, time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
if os.environ.get("G6K_PATH"):
    sys.path.insert(0, os.environ["G6K_PATH"])

from seed_scan import fetch
from measure_challenge import parse_instance
from fpylll import IntegerMatrix, LLL
from g6k import Siever
from g6k.siever_params import SieverParams
from g6k.algorithms.workout import workout
from g6k.utils.stats import SieveTreeTracer


def main():
    index = int(sys.argv[1]); seed = int(sys.argv[2]); threads = int(sys.argv[3])
    sieve = sys.argv[4] if len(sys.argv) > 4 else "bgj1"
    d4f_min = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    sat = float(sys.argv[6]) if len(sys.argv) > 6 else None

    p = fetch(index, seed)
    if p is None:
        print(json.dumps({"error": "fetch_failed", "index": index, "seed": seed})); return
    n, idx, mat = parse_instance(p)
    q = int(mat[0][0]); det_root = math.exp(math.log(q) / n)
    exact_gh = math.exp(math.lgamma(n / 2 + 1) / n) / math.sqrt(math.pi) * det_root

    A = IntegerMatrix(n, n)
    for i in range(n):
        for j in range(n):
            A[i, j] = int(mat[i][j])
    LLL.reduction(A)

    kw = dict(threads=threads, default_sieve=sieve)
    if sat is not None:
        kw["saturation_ratio"] = sat
    params = SieverParams(**kw)
    g6k = Siever(A, params)
    tracer = SieveTreeTracer(g6k, root_label=("svp", n), start_clocks=True)
    t0 = time.perf_counter()
    workout(g6k, tracer, 0, n, dim4free_min=d4f_min, dim4free_dec=15, verbose=False)
    tracer.exit()
    dt = time.perf_counter() - t0

    g6k.M.update_gso()
    nv = math.sqrt(g6k.M.get_r(0, 0))
    v = [int(g6k.M.B[0][j]) for j in range(n)]
    print(json.dumps({"n": n, "index": index, "seed": seed, "norm": nv,
                      "ratio": nv / exact_gh, "secs": dt, "sieve": sieve,
                      "d4f_min": d4f_min, "sat": sat, "vector": v}))


if __name__ == "__main__":
    main()
