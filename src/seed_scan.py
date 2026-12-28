"""
Seed-scan at a fixed dimension: fetch authentic instances for many seeds from the
Darmstadt generator, sieve each with G6K-CPU, record lambda_1. Goal: find a seed
whose shortest vector is clearly below the current hall record.

Also exposes fetch(index, seed) -- used by the other tools -- which downloads and
caches the authentic generator.php output for a given cyclotomic index and random seed.

Environment:
  G6K_PATH   path to the G6K checkout (so `import g6k` works), if not already on sys.path.
  ILC_CACHE  cache directory for downloaded instances (default: ../cache).

Usage: python seed_scan.py <index> <record_norm> <seed_lo> <seed_hi> [threads]
"""
from __future__ import annotations
import sys, os, math, time, subprocess

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
if os.environ.get("G6K_PATH"):
    sys.path.insert(0, os.environ["G6K_PATH"])

from measure_challenge import parse_instance
from fpylll import IntegerMatrix, LLL
from g6k import Siever
from g6k.siever_params import SieverParams
from g6k.algorithms.workout import workout
from g6k.utils.stats import SieveTreeTracer

DATA = os.path.join(os.environ.get("ILC_CACHE", os.path.join(_HERE, os.pardir, "cache")), "scan")
os.makedirs(DATA, exist_ok=True)
GEN = "https://www.latticechallenge.org/ideallattice-challenge/generator.php"


def fetch(index, seed):
    """Download + cache the authentic challenge instance for (cyclotomic index, seed).
    Returns the local path, or None on failure. The index/seed are the provenance that
    the Darmstadt verifier re-derives the instance from."""
    path = f"{DATA}/idx{index}_seed{seed}.txt"
    if not os.path.exists(path) or os.path.getsize(path) < 1000:
        r = subprocess.run(["curl", "-sS", "-A", "lattice-research-client",
                            "--form-string", f"dimension={index}",
                            "--form-string", f"seed={seed}",
                            "--form-string", "sent=true", GEN, "-o", path],
                           capture_output=True, timeout=60)
        if r.returncode != 0:
            return None
    return path if os.path.exists(path) and os.path.getsize(path) > 1000 else None


def lambda1(path, threads):
    n, idx, mat = parse_instance(path)
    q = int(mat[0][0])
    det_root = math.exp(math.log(q)/n)
    exact_gh = math.exp(math.lgamma(n/2+1)/n)/math.sqrt(math.pi)*det_root
    A = IntegerMatrix(n, n)
    for i in range(n):
        for j in range(n):
            A[i, j] = int(mat[i][j])
    LLL.reduction(A)
    params = SieverParams(threads=threads, default_sieve="bgj1")
    g6k = Siever(A, params)
    tracer = SieveTreeTracer(g6k, root_label=("svp", n), start_clocks=True)
    workout(g6k, tracer, 0, n, dim4free_min=0, dim4free_dec=15, verbose=False)
    tracer.exit()
    g6k.M.update_gso()
    nv = math.sqrt(g6k.M.get_r(0, 0))
    v = [int(g6k.M.B[0][j]) for j in range(n)]
    return n, nv, nv/exact_gh, v


if __name__ == "__main__":
    index = int(sys.argv[1]); record = float(sys.argv[2])
    lo, hi = int(sys.argv[3]), int(sys.argv[4])
    threads = int(sys.argv[5]) if len(sys.argv) > 5 else 8
    print(f"seed-scan | index={index} (n=phi) | record={record} | seeds {lo}..{hi-1}")
    results = []; best = None; t0 = time.perf_counter()
    for seed in range(lo, hi):
        p = fetch(index, seed)
        if p is None:
            print(f"  seed {seed}: fetch failed"); continue
        try:
            n, nv, ratio, v = lambda1(p, threads)
        except Exception as e:
            print(f"  seed {seed}: sieve error {type(e).__name__}: {e}"); continue
        results.append((nv, seed, v))
        flag = "  <<< BEATS RECORD" if nv < record else ""
        print(f"  seed {seed:5d}: lambda1={nv:8.2f} ({ratio:.4f}xGH){flag}")
        sys.stdout.flush()
        if best is None or nv < best[0]:
            best = (nv, seed, v)
    results.sort()
    print(f"\n=== scan done in {time.perf_counter()-t0:.1f}s | {len(results)} seeds ===")
    print("shortest 5:")
    for nv, seed, v in results[:5]:
        print(f"  seed {seed}: {nv:.2f}" + ("  BEATS RECORD" if nv < record else ""))
    if best and best[0] < record:
        print(f"\n*** BEST seed {best[1]}: lambda1={best[0]:.2f} < record {record} ***")
        print("vector [a b c ...]:")
        print("[" + " ".join(str(x) for x in best[2]) + "]")
    else:
        print(f"\nno seed beat the record {record}; best = {best[0]:.2f} (seed {best[1]})")
    print("done.")
