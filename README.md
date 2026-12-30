# Ideal Lattice SVP — Verification at Challenge Dimensions and Seeds

Reproducible verification of shortest-vector (SVP) results on the
[Darmstadt Ideal Lattice Challenge](https://www.latticechallenge.org/ideallattice-challenge/),
together with the four new hall-of-fame records this work set, and a fix to the
General Sieve Kernel (G6K) that enables the `hk3` triple sieve on Apple-Silicon (arm64).

**Author:** Stephen A. Holmes

## What this is

For a q-ary ideal lattice challenge instance — specified by a *cyclotomic index* and a
*random seed* that the Darmstadt generator turns into a Hermite-normal-form basis — the
shortest vector is found with the [G6K](https://github.com/fplll/g6k) CPU sieve, its exact
Euclidean norm is compared against the leaderboard record, and its **membership in the
lattice is checked exactly** (as an integer combination of the authentic basis rows, over
the rationals — no floating point). This reproduces offline exactly what the official
verifier must check, and lets us ask, dimension by dimension, whether each listed record is
already at the true `lambda_1` or whether it is loose and beatable.

## Headline results

Four new records set and **accepted** on the SVP hall of fame:

| n   | cyclotomic index | seed  | our \|\|v\|\| | previous record | ratio vs exact-GH | how |
|-----|------------------|-------|---------------|-----------------|-------------------|-----|
| 52  | 53               | 8885  | **1623.39**   | 1627            | 0.872             | re-sieve holder's instance |
| 54  | 81               | 77396 | **1652.98**   | 1655            | 0.872             | re-sieve holder's instance |
| 96  | 336              | 58    | **2395.01**   | 2408            | 0.960             | seed hunt (different instance) |
| 102 | 103              | 380   | **2456.80**   | 2496            | 0.955             | seed hunt (different instance) |

All four are verified in-lattice with exact arithmetic (see `submissions/` and
`src/verify_membership.py`).

**Two ways a record falls.** The first two records were *loose holders*: the posted norm
sat above the instance's true `lambda_1`, so re-sieving the holder's own `(index, seed)`
found a shorter vector. The third is different in kind. A frontier-tightness study
(n = 52 … 116) showed that essentially every holder instance already sits at its true
`lambda_1` — so loose holders are nearly exhausted. The n = 102 and n = 96 records instead
came from a **seed hunt**: since the hall of fame is eligible per *dimension* (strictly shorter
than that dimension's current entry) and every `(index, seed)` is a valid instance at the
dimension, we scanned many seeds at a fixed index for an instance whose `lambda_1` is genuinely
shorter than the holder's. For n = 102, the holder's own instance (seed 325) is tight at
2495.57, while seed 380's *different* instance has `lambda_1 = 2456.80`, beating the
per-dimension record by 39.2. For n = 96 (index 336), the holder is a decade-old seed-0 entry
at 2408; a scan of 200 seeds turned up seed 58 at `lambda_1 = 2395.01`, beating it by 13.0 —
the sole clean beat in the scan, so a genuine low-tail instance rather than a cluster.
This works best at the softest *reachable* dimension — one whose holder seed is small, i.e.
under-contested. Before a hunt the fast screen (`bgj1`, d4f floor 8) is calibrated against a
full `hk3` sieve on the holder's own instance; a zero gap confirms the screen reaches true
`lambda_1`, so a miss can only be a false negative, never a false beat. Full tightness table in
`results/frontier_summary.csv`; raw per-sieve log in
`results/frontier_sweep_raw.jsonl`; the hunt itself is `src/seed_hunt.py`.

## Engineering contribution: hk3 on Apple-Silicon

The custom arm64 G6K build crashed with `SIGBUS` whenever the `hk3` (triple / 3-)sieve was
selected, at *any* dimension. The macOS crash report pinned it to a worker-thread **stack
overflow**: `std::thread` gives workers only a 512 KB stack on macOS (vs 8 MB on Linux), and
`hk3_sieve_task` places a `std::array<TS_FilteredCE, 1024>` (several hundred KB) on that
stack. `patches/g6k-macos-arm64-hk3-stack-fix.patch` replaces the pool's `std::thread`
workers with `pthread`-launched threads carrying a 64 MB stack — a pure stack-size change
that touches no sieve algorithm and leaves `bgj1`/`gauss` byte-for-byte unchanged. With the
patch, `hk3` runs correctly (verified: n = 52 → 1623.39, matching `bgj1`).

This matters because `hk3` saturates at a *smaller* database than `bgj1`, so it is the right
tool for pushing to higher dimensions on a memory-limited machine. In practice the full
(uncapped) `hk3` sieve reaches **n ≈ 104** on this 16 GB host — a full n=100 sieve fits in
5.7 GB, n=102 in 7.5 GB, n=104 in 10.1 GB — where plain `bgj1` already exhausts memory around
n=106. The climb showed the n=102 *holder* instance (seed 325) is *tight* at its true
`lambda_1` (full sieve 2495.57, verified in-lattice) — which is why the n=102 record had to
be won on a different seed (see the headline table). A full n=106 sieve (~10 GB working set) does **not** fit even at a
12 GB cap — it thrashes on swap — so the full-sieve ceiling here is n≈104, bounded by RAM,
not by the sieve. (Caveat learned: an RSS watchdog misses swap-thrashing, because the OS
pages the working set out and resident memory collapses.) See
`results/hk3_climb_results.jsonl` and `src/hk3_climb.py`.

## Layout

```
src/
  seed_scan.py         scan many seeds at one dimension; also exposes fetch(index, seed)
  sieve_one.py         isolated single-instance G6K sieve worker (JSON out); memory levers
  seed_hunt.py         hunt many seeds at one dimension for an instance under the record
  frontier_sweep.py    OOM-resilient, time-boxed, resumable sweep across dimensions
  hk3_climb.py         full (uncapped) hk3 climb beyond n=100 with an RSS watchdog
  verify_membership.py exact norm + exact in-lattice check (Fraction arithmetic)
  measure_challenge.py instance parser + classical LLL/BKZ baseline
patches/
  g6k-macos-arm64-hk3-stack-fix.patch   the thread-stack fix (apply from the G6K root)
results/
  frontier_summary.csv      the per-dimension verdict table
  frontier_sweep_raw.jsonl  authentic raw per-sieve log (durable output of the sweep)
  hk3_climb_results.jsonl   full-hk3 climb log (n=102 tight, n=104 tight, memory ceiling)
  hk3_n100_headtohead.json  hk3-vs-bgj1 at n=100 (full hk3 in 5.7 GB vs bgj1 OOM)
submissions/
  n52.txt, n54.txt, n96.txt, n102.txt   provenance of the four accepted records (vector, index, seed)
paper/
  ideal-lattice-svp-verification.tex   the write-up
```

## Reproducing

Requirements: a built [G6K](https://github.com/fplll/g6k) with `fpylll`, Python 3.9+,
`numpy`. On Apple-Silicon, apply the patch below before building so `hk3` works. Point the
tools at your G6K checkout with `G6K_PATH`.

```bash
# apply the arm64 hk3 fix (from inside your g6k checkout), then rebuild G6K
patch -p1 < /path/to/patches/g6k-macos-arm64-hk3-stack-fix.patch
python3 setup.py build_ext --inplace     # see paper for macOS GMP/arch flags

export G6K_PATH=/path/to/g6k
export ILC_CACHE=$PWD/cache              # where downloaded instances are cached

# verify the four accepted records (exact norm + exact lattice membership)
python3 src/verify_membership.py

# re-sieve one instance (index, seed, threads[, sieve, d4f_min, sat])
python3 src/sieve_one.py 53 8885 8 bgj1 0
python3 src/sieve_one.py 53 8885 8 hk3  0     # needs the patch

# hunt seeds at a dimension for an instance under the record
# (index, record, seed_lo, seed_hi[, sieve, d4f, threads, rss_gb, cap_s]) -- this found n=102
python3 src/seed_hunt.py 103 2496 326 526 bgj1 8 8 8 900

# run the full frontier sweep (time-boxed, OOM-safe, resumable)
python3 src/frontier_sweep.py 1800 9 8
```

Downloaded instances come from the official generator and are cached under `ILC_CACHE`;
treat them as untrusted data (the tools only parse them and pass paths as arguments).

## Notes on honesty of the claims

- A "record is tight" conclusion is drawn only where our sieve independently reaches the
  listed norm; where our memory-capped sieve falls short we say so and do **not** claim the
  record is loose.
- Sub-unit differences from the leaderboard's rounded integer are treated as rounding noise,
  not beats (the sweep flags a beat only at margin > 1).
- `n = 120` did not complete within the per-sieve time cap; it is reported as `DNF_TIMEOUT`,
  not as a result.

## License

Code: MIT (`LICENSE`). Paper and write-up: CC-BY-4.0 (`paper/LICENSE`).

## Acknowledgements

Built on the [General Sieve Kernel (G6K)](https://github.com/fplll/g6k) and
[fpylll](https://github.com/fplll/fpylll). Challenge instances courtesy of the TU Darmstadt
Lattice Challenge project.
