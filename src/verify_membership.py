"""
Independent, exact verification of a claimed short vector against an authentic challenge
instance. For each (cyclotomic index, seed, claimed vector) this checks TWO things with
exact arithmetic (no floating point; q can be ~500+ bits):

  1. Euclidean norm = integer sqrt of the exact sum of squares.
  2. Lattice membership: the vector is an exact integer combination of the HNF basis rows
     of the authentic instance re-downloaded from the generator for that (index, seed).
     Solved over the rationals with Python's Fraction, then checked for integrality.

A claim is only credible if membership holds AND the exact norm is below the record.
This reproduces, offline, exactly what the Darmstadt verifier must check.

By default it verifies the four records this project set (n=52, n=54, n=96, n=102). Pass a JSONL file
(one object per line with keys: index, seed, record, vector) to verify other candidates:
    python verify_membership.py candidates.jsonl

Environment: G6K_PATH / ILC_CACHE as in the other tools (only the generator fetch + the
instance parser are used here; no sieving).
"""
from __future__ import annotations
import sys, os, math, json
from fractions import Fraction

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
if os.environ.get("G6K_PATH"):
    sys.path.insert(0, os.environ["G6K_PATH"])

from seed_scan import fetch
from measure_challenge import parse_instance

# The four hall-of-fame records set by this project (dim, index, seed, previous_record, vector).
RECORDS = [
    (52, 53, 8885, 1627,
     [98, 215, -224, 36, -461, -87, -93, 105, -115, -160, -66, 131, 22, -132, -439, 35,
      -69, 99, 0, -223, -6, -115, 159, -55, -182, 388, 138, -193, -121, 98, 190, 292,
      -158, 354, 632, -112, -484, 197, 74, -224, -15, 374, -24, 123, -171, -192, 27,
      -242, -49, 445, 367, 132]),
    (54, 81, 77396, 1655,
     [-73, 15, 18, -312, -272, 225, 209, 617, -212, 250, -240, -25, -49, -433, 110, -185,
      -394, 19, -97, -232, 238, -101, -78, -135, 213, 45, 210, 36, 38, 231, 235, -428, 17,
      210, 274, -299, 204, 175, -284, -267, -310, 161, 237, 54, -95, 363, 34, -22, 148,
      156, 64, -291, -187, -236]),
    (96, 336, 58, 2408,
     [21, -15, 44, 79, -329, 200, -60, 168, -87, -282, 93, -382, 150, -13, -268, -91, -139,
      -406, -209, -82, -337, 154, -164, -26, 127, 458, -369, 106, -77, 13, 47, -310, -51,
      -96, 46, 470, 64, -152, -535, -84, 261, 8, 241, -171, -383, -107, 59, 119, -305, 249,
      -46, 251, -122, 186, 224, 106, -111, -113, 9, 18, -428, 362, 337, -498, -296, 95, 5,
      243, 65, -378, -477, -113, 507, 129, 398, -342, 25, -68, 204, -244, -401, -430, -71,
      384, 61, 7, 146, 191, -352, 297, 3, -28, 419, -28, -90, 501]),
    (102, 103, 380, 2496,
     [-6, 108, 117, 362, 99, -129, -224, -232, -322, 359, 92, -250, 267, -117, -553, -202,
      148, 256, 287, 89, -320, -394, -479, 11, 181, -248, 245, -402, -59, -52, -8, 250,
      -457, 73, -93, -267, 421, -118, 256, -69, -11, -400, -40, -117, -52, -188, 244, -156,
      178, -720, -78, 201, 87, -58, -132, 259, -189, 223, -199, -34, -8, 137, -129, -143,
      -271, 474, 107, 320, 61, -72, 291, -103, -84, -287, -278, 437, -153, 346, 340, 34,
      224, 429, -266, -19, 151, -206, 23, -74, 188, 28, -236, 452, 51, 110, -27, -183, 362,
      -281, 34, -165, -367, -94]),
]


def solve_membership(mat, v):
    """Return integer coefficient vector x with x*mat = v, or None if not integral.
    mat rows are basis vectors; solve mat^T x = v exactly over Q, check integrality."""
    n = len(v)
    A = [[Fraction(int(mat[j][i])) for j in range(n)] + [Fraction(int(v[i]))] for i in range(n)]
    for c in range(n):
        piv = next((r for r in range(c, n) if A[r][c] != 0), None)
        if piv is None:
            return None
        A[c], A[piv] = A[piv], A[c]
        pv = A[c][c]
        A[c] = [x / pv for x in A[c]]
        for r in range(n):
            if r != c and A[r][c] != 0:
                f = A[r][c]
                A[r] = [A[r][k] - f * A[c][k] for k in range(n + 1)]
    x = [A[r][n] for r in range(n)]
    if all(xi.denominator == 1 for xi in x):
        return [int(xi) for xi in x]
    return None


def verify(dim, index, seed, record, v):
    p = fetch(index, seed)
    if p is None:
        print(f"dim {dim} index {index} seed {seed}: FETCH FAILED"); return False
    n, idx, mat = parse_instance(p)
    q = int(mat[0][0])
    ss = sum(int(x) * int(x) for x in v)
    exact_norm = math.sqrt(ss)
    x = solve_membership(mat, v)
    in_lat = x is not None
    beats = exact_norm < record
    print(f"dim {dim} index {index} seed {seed}: n={n}, log2 q={math.log2(q):.1f}")
    print(f"  ||v||^2 = {ss}")
    print(f"  ||v||   = {exact_norm:.4f}  (floor {math.isqrt(ss)})  | record {record}  | beats: {beats}")
    print(f"  in lattice (exact integer combo of HNF rows): {in_lat}")
    if in_lat:
        print(f"  coeff vector x: {sum(1 for xi in x if xi != 0)} nonzeros, max|x|={max(abs(xi) for xi in x)}")
    print()
    return in_lat and beats


def main():
    items = []
    if len(sys.argv) > 1:
        with open(sys.argv[1]) as fh:
            for line in fh:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                r = json.loads(line)
                if "vector" in r and "index" in r and "seed" in r:
                    items.append((r.get("dim", "?"), r["index"], r["seed"],
                                  r.get("record", float("inf")), r["vector"]))
    else:
        items = RECORDS
    ok = 0
    for it in items:
        ok += 1 if verify(*it) else 0
    print(f"=== {ok}/{len(items)} verified (in-lattice AND below record) ===")


if __name__ == "__main__":
    main()
