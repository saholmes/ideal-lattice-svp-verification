"""
Time-boxed, OOM-resilient full-frontier sweep. For a set of challenge dimensions, re-sieve
the record-holder seed (proves the record is tight / catches a loose one) and seed 0
(canonical), via an ISOLATED SUBPROCESS per sieve with:
  - a wall-clock CAP (default 1800 s), and
  - an RSS watchdog (default 9 GB) polled with ps  -- macOS-safe memory protection.
A child that overruns time or RAM is killed; the sweep records a DNF and moves on, so the
run is safe to leave unattended and the machine never swaps to death. (9 GB, not more, so a
runaway sieve is killed BEFORE a 16 GB host goes critical and the OS/session is reaped.)

Results are appended to a DURABLE JSONL file, one line per (dim,index,seed), so an
interruption loses nothing and the sweep is resumable. A beat is flagged only if
margin > 1.0 (sub-unit "beats" are rounding noise against the leaderboard's integer).

Memory policy for n > 96 (sieve_params): bgj1 with aggressive dims-for-free (raises the
dim4free floor => caps peak n_eff = n - d4f => DB ~ (4/3)^(n_eff/2) shrinks) + a saturation
cap. This is the path that produced results/frontier_sweep_results.jsonl. After applying
patches/g6k-macos-arm64-hk3-stack-fix.patch, the hk3 triple sieve (smaller DB, more time)
is an alternative for the top dimensions -- set USE_HK3=1 to try it.

Usage: frontier_sweep.py [cap_seconds] [rss_limit_gb] [threads]
Environment: G6K_PATH / ILC_CACHE as in the other tools; USE_HK3=1 to prefer hk3 for n>96.
"""
from __future__ import annotations
import subprocess, time, json, sys, shlex, os

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable or "python3"
WORKER = os.path.join(HERE, "sieve_one.py")
RESULTS = os.path.join(os.environ.get("ILC_CACHE", os.path.join(HERE, os.pardir, "results")),
                       "frontier_sweep_results.jsonl")

CAP = int(sys.argv[1]) if len(sys.argv) > 1 else 1800            # seconds per sieve
RSS_LIMIT_KB = (int(sys.argv[2]) if len(sys.argv) > 2 else 9) * 1024 * 1024
THREADS = int(sys.argv[3]) if len(sys.argv) > 3 else 8
MARGIN = 1.0                                                     # ignore sub-unit noise
USE_HK3 = os.environ.get("USE_HK3") == "1"

# (dim, index, record, [seeds])  -- record-holder seed first, then canonical seed 0.
# Edit this list to the dimensions / seeds you want to verify. The seeds below are the
# record-holder provenance for the dims this project swept.
SWEEP = [
    (64, 160, 1950, [208, 0]),
    (66,  67, 1953, [1019, 0]),
    (72,  73, 2042, [552, 0]),
    (82,  83, 2274, [3076, 0]),
    (88,  89, 2367, [3012, 0]),
    (92, 188, 2367, [3057, 0]),
    (100, 202, 2483, [3029, 0]),
    (102, 103, 2496, [325, 0]),
    (104, 318, 2489, [3010, 0]),
    (108, 378, 2433, [103, 0]),
    (110, 121, 2635, [3000, 0]),
    (112, 113, 2657, [3, 0]),
    (116, 177, 2784, [500, 0]),
    (120, 155, 2781, [0]),
]


def sieve_params(n):
    """Memory-reduction policy for large n."""
    if n <= 96:
        return "bgj1", 0, None
    d4f = round(0.14 * n)   # n=100->14 (n_eff 86), n=104->15, n=120->17
    sat = 0.40              # cap DB growth
    # hk3 (triple sieve) saturates at a smaller DB; available after the arm64 stack patch.
    return ("hk3" if USE_HK3 else "bgj1"), d4f, sat


def run_one(index, seed, dim):
    sieve, d4f, sat = sieve_params(dim)
    args = f"{index} {seed} {THREADS} {sieve} {d4f}" + (f" {sat}" if sat is not None else "")
    cmd = f"exec {shlex.quote(PY)} {shlex.quote(WORKER)} {args}"
    proc = subprocess.Popen(["bash", "-lc", cmd], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    t0 = time.time()
    while True:
        rc = proc.poll()
        if rc is not None:
            break
        el = time.time() - t0
        if el > CAP:
            proc.kill()
            try: proc.wait(10)
            except Exception: pass
            return {"status": "DNF_timeout", "secs": round(el), "sieve": sieve, "d4f": d4f}
        try:
            rss = int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(proc.pid)],
                                              stderr=subprocess.DEVNULL).strip() or "0")
        except Exception:
            rss = 0
        if rss > RSS_LIMIT_KB:
            proc.kill()
            try: proc.wait(10)
            except Exception: pass
            return {"status": "DNF_oom", "rss_gb": round(rss / 1024 / 1024, 1),
                    "secs": round(el), "sieve": sieve, "d4f": d4f}
        time.sleep(3)
    out = proc.stdout.read(); err = proc.stderr.read()
    if rc != 0:
        return {"status": f"DNF_rc{rc}", "stderr": (err or "")[-300:], "sieve": sieve, "d4f": d4f}
    try:
        line = [l for l in out.strip().splitlines() if l.startswith("{")][-1]
        r = json.loads(line); r["status"] = "ok"
        return r
    except Exception as e:
        return {"status": f"parse_err:{e}", "stdout": (out or "")[-300:]}


def main():
    os.makedirs(os.path.dirname(RESULTS), exist_ok=True)
    t0 = time.time()
    beats = []
    with open(RESULTS, "a") as fh:
        fh.write(json.dumps({"_sweep_start": time.strftime("%Y-%m-%d %H:%M:%S"),
                             "cap": CAP, "rss_limit_kb": RSS_LIMIT_KB}) + "\n"); fh.flush()
        for dim, index, record, seeds in SWEEP:
            print(f"\n=== dim {dim} (index {index}) | record {record} ===", flush=True)
            for seed in seeds:
                r = run_one(index, seed, dim)
                r.update({"dim": dim, "record": record})
                fh.write(json.dumps(r) + "\n"); fh.flush()
                if r.get("status") == "ok":
                    nv = r["norm"]; beat = nv < record - MARGIN
                    flag = "  <<< BEATS (real)" if beat else ("  (noise)" if nv < record else "")
                    print(f"  idx{index} seed {seed:6d}: lambda1={nv:8.2f} "
                          f"({r['ratio']:.4f}xGH) [{r['secs']:.0f}s, {r['sieve']}]{flag}", flush=True)
                    if beat:
                        beats.append(r)
                else:
                    print(f"  idx{index} seed {seed:6d}: {r['status']} "
                          f"[{r.get('secs','?')}s, {r.get('sieve','?')}]", flush=True)
        summary = {"_sweep_done": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "elapsed_s": round(time.time() - t0), "beats": len(beats)}
        fh.write(json.dumps(summary) + "\n"); fh.flush()
    print(f"\n=== sweep done in {time.time()-t0:.0f}s ===", flush=True)
    if beats:
        print(f"\n*** {len(beats)} REAL BEAT(S) (margin > {MARGIN}) ***")
        for r in sorted(beats, key=lambda b: b["dim"]):
            print(f"\n  dim {r['dim']} index {r['index']} seed {r['seed']}: "
                  f"||v||={r['norm']:.2f} < record {r['record']} (margin {r['record']-r['norm']:.1f})")
            print("  [" + " ".join(str(x) for x in r["vector"]) + "]")
    else:
        print("\nno real beats; all swept records are tight (within noise) "
              f"or beyond the memory-capped sieve's reach. Full data: {RESULTS}")
    print("done.", flush=True)


if __name__ == "__main__":
    main()
