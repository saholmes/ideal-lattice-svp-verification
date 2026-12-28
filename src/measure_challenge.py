"""
Parse an authentic Darmstadt Ideal Lattice Challenge instance and measure a classical
LLL -> progressive-BKZ reduction against it, for baseline comparison with G6K sieving.

Parses the official format (bracket HNF matrix; then 'n index seed'; then the cyclotomic
generating polynomial), computes the Gaussian-heuristic target
      GH = det^(1/n) * sqrt(n/(2*pi*e)),  det = q = B[0][0],
reduces with LLL then time-budgeted progressive pruned BKZ, and reports the shortest
vector norm found and the approximation factor norm/GH after each stage.

Big-int safe throughout (q can be ~1500 bits): basis in Python ints, norms via exact
integer sum-of-squares (no float overflow).

Also exposes parse_instance(path) -> (n, index, mat), used by the other tools.

Usage: python measure_challenge.py /path/to/ideallatticedim...txt
"""
from __future__ import annotations
import sys, os, time, math

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
if os.environ.get("G6K_PATH"):
    sys.path.insert(0, os.environ["G6K_PATH"])

from fpylll import IntegerMatrix, LLL, BKZ

# Optional: load fplll's bundled pruning strategies if we can find them.
_STRATS = None
try:
    from fpylll import load_strategies_json
    import glob
    _cands = []
    if os.environ.get("FPLLL_STRATEGIES"):
        _cands.append(os.environ["FPLLL_STRATEGIES"])
    _cands += glob.glob("/opt/homebrew/Cellar/fplll/*/share/fplll/strategies/default.json")
    _cands += glob.glob("/usr/local/Cellar/fplll/*/share/fplll/strategies/default.json")
    _cands += ["/usr/share/fplll/strategies/default.json",
               "/usr/local/share/fplll/strategies/default.json"]
    for _c in _cands:
        if os.path.exists(_c):
            _STRATS = load_strategies_json(_c.encode())
            break
except Exception:
    _STRATS = None


def parse_instance(path):
    rows = []
    n_decl = idx = None
    with open(path) as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            if s.startswith("["):
                toks = s.lstrip("[").rstrip("]").split()
                if not toks or not all(t.lstrip("-").isdigit() for t in toks):
                    continue
                vals = [int(t) for t in toks]
                rows.append(vals)            # matrix row OR poly; dedup by length later
            else:
                toks = s.split()
                if len(toks) >= 2 and all(t.lstrip("-").isdigit() for t in toks):
                    n_decl, idx = int(toks[0]), int(toks[1])
    n = n_decl
    # matrix rows have exactly n entries; the poly line has n+1 -> drop it
    mat = [r for r in rows if len(r) == n]
    assert len(mat) == n, f"expected {n} rows, got {len(mat)}"
    return n, idx, mat


def to_fpylll_big(mat, n):
    A = IntegerMatrix(n, n)
    for i in range(n):
        for j in range(n):
            A[i, j] = int(mat[i][j])
    return A


def min_sumsq(A):
    """smallest row sum-of-squares as an exact Python int (no overflow)."""
    best = None
    for i in range(A.nrows):
        ss = 0
        for j in range(A.ncols):
            v = int(A[i, j]); ss += v*v
        if best is None or ss < best:
            best = ss
    return best


if __name__ == "__main__":
    path = sys.argv[1]
    n, idx, mat = parse_instance(path)
    A = to_fpylll_big(mat, n)
    q = int(mat[0][0])                       # det of the HNF q-ary ideal lattice
    logq = math.log2(q)
    GH = math.exp(math.log(q)/n) * math.sqrt(n/(2*math.pi*math.e))
    print(f"instance: dim n={n}, cyclotomic index={idx}, log2(q)={logq:.1f}")
    print(f"target GH = q^(1/n)*sqrt(n/2pie) = {GH:.1f}  (norm < GH => SVP hall)")
    print(f"{'stage':>10} | {'||v_short||':>12} {'norm/GH':>8} {'cum_s':>8}")
    print("-"*46)

    BUDGET = 1500.0
    t0 = time.perf_counter()
    LLL.reduction(A)
    nv = math.sqrt(min_sumsq(A))
    print(f"{'LLL':>10} | {nv:>12.1f} {nv/GH:>8.3f} {time.perf_counter()-t0:>8.1f}")
    sys.stdout.flush()

    for beta in (10, 20, 30, 40, 50, 60):
        kw = dict(block_size=beta, flags=BKZ.AUTO_ABORT | BKZ.GH_BND, max_loops=8)
        if _STRATS is not None: kw["strategies"] = _STRATS
        BKZ.reduction(A, BKZ.Param(**kw))
        nv = math.sqrt(min_sumsq(A))
        cum = time.perf_counter() - t0
        print(f"{'BKZ-'+str(beta):>10} | {nv:>12.1f} {nv/GH:>8.3f} {cum:>8.1f}")
        sys.stdout.flush()
        if nv < GH:
            print(f"\n*** norm {nv:.1f} < GH {GH:.1f} : SVP-hall quality reached at BKZ-{beta} ***")
            break
        if cum > BUDGET:
            print(f"\n(stopped: exceeded {BUDGET:.0f}s budget at BKZ-{beta})")
            break
    print("\ndone.")
