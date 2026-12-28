"""
Seed hunt at a fixed dimension: sieve many seeds (each an isolated subprocess under an RSS
watchdog) looking for an in-lattice vector strictly shorter than the leaderboard record.

This is the method that set the n=102 record. The frontier-tightness study (frontier_sweep.py)
showed a holder's own instance at the true lambda_1; a seed hunt instead asks whether a
*different* instance at the same dimension has a genuinely shorter lambda_1. Because the hall
of fame is per-dimension (eligible if strictly shorter than the dimension's current entry) and
each (index, seed) is a valid instance at that dimension, any in-lattice vector a hunt finds
below the record is a real, submittable beat. A capped sieve can only MISS a marginal beat
(false negative), never report a false positive: the sieve emits an actual lattice vector, and
verify_membership.py re-checks membership and norm exactly before anything is claimed.

Memory-safe by design (capped sieve + RSS watchdog + subprocess isolation) so it can run
unattended without the swap-thrash failure mode. Durable JSONL; resumable (skips seeds
already recorded). Each worker uses sieve_one.py, so the macOS/arm64 hk3 stack fix in
patches/ applies here too if you select the hk3 sieve.

Environment:
  G6K_PATH      path to the G6K checkout (passed through to the worker).
  ILC_CACHE     cached-instance directory (passed through to the worker).
  ILC_RESULTS   directory for the durable JSONL (default: current directory).

Usage: seed_hunt.py <index> <record> <seed_lo> <seed_hi> [sieve=bgj1] [d4f=8] [threads=8] [rss_gb=8] [cap_s=900]
  (seeds scanned are [seed_lo, seed_hi); d4f=8 bgj1 is the calibrated fast screen that
   reaches the true lambda_1 at these dimensions.)
"""
from __future__ import annotations
import subprocess, time, json, sys, os, shlex

_HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable or "python3"
WORKER = os.path.join(_HERE, "sieve_one.py")
RESULTS_DIR = os.environ.get("ILC_RESULTS", os.getcwd())

index   = int(sys.argv[1]); record = float(sys.argv[2])
lo, hi  = int(sys.argv[3]), int(sys.argv[4])
sieve   = sys.argv[5] if len(sys.argv) > 5 else "bgj1"
d4f     = int(sys.argv[6]) if len(sys.argv) > 6 else 8
THREADS = int(sys.argv[7]) if len(sys.argv) > 7 else 8
RSS_KB  = (int(sys.argv[8]) if len(sys.argv) > 8 else 8) * 1024 * 1024
CAP     = int(sys.argv[9]) if len(sys.argv) > 9 else 900
OUT = os.path.join(RESULTS_DIR, f"seed_hunt_idx{index}_results.jsonl")


def done_seeds():
    s = set()
    if os.path.exists(OUT):
        for l in open(OUT):
            l = l.strip()
            if l.startswith("{"):
                try:
                    r = json.loads(l)
                    if "seed" in r and "status" in r: s.add(r["seed"])
                except Exception:
                    pass
    return s


def run(seed):
    args = f"{index} {seed} {THREADS} {sieve} {d4f}"
    cmd = f"exec {shlex.quote(PY)} {shlex.quote(WORKER)} {args}"
    proc = subprocess.Popen(["bash", "-lc", cmd], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    t0 = time.time(); peak = 0
    while True:
        rc = proc.poll()
        if rc is not None:
            break
        el = time.time() - t0
        if el > CAP:
            proc.kill(); proc.wait()
            return {"seed": seed, "status": "DNF_timeout", "secs": round(el), "peak_mb": peak // 1024}
        try:
            rss = int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(proc.pid)],
                                              stderr=subprocess.DEVNULL).strip() or "0")
        except Exception:
            rss = 0
        peak = max(peak, rss)
        if rss > RSS_KB:
            proc.kill(); proc.wait()
            return {"seed": seed, "status": "DNF_oom", "peak_mb": rss // 1024, "secs": round(el)}
        time.sleep(2)
    out = proc.stdout.read()
    try:
        line = [l for l in out.strip().splitlines() if l.startswith("{")][-1]
        r = json.loads(line); r["status"] = "ok"; r["peak_mb"] = peak // 1024
        return r
    except Exception as e:
        return {"seed": seed, "status": f"parse_err:{e}"}


def main():
    skip = done_seeds()
    print(f"seed-hunt idx={index} record={record} seeds {lo}..{hi-1} sieve={sieve} d4f={d4f} "
          f"(skipping {len(skip)} already done)", flush=True)
    beats = []
    with open(OUT, "a") as fh:
        for seed in range(lo, hi):
            if seed in skip:
                continue
            r = run(seed); r.update({"index": index, "record": record})
            fh.write(json.dumps(r) + "\n"); fh.flush()
            if r.get("status") == "ok":
                nv = r["norm"]; beat = nv < record
                tag = "  <<< BEATS RECORD" if beat else ""
                print(f"  seed {seed:6d}: {nv:8.2f} ({r['ratio']:.4f}xGH) "
                      f"[{r['secs']:.0f}s {r['peak_mb']}MB]{tag}", flush=True)
                if beat:
                    beats.append(r)
            else:
                print(f"  seed {seed:6d}: {r['status']}", flush=True)
    print(f"\n=== hunt done. {len(beats)} beat(s) < {record}. data: {OUT} ===", flush=True)
    for b in beats:
        print(f"  seed {b['seed']}: {b['norm']:.2f}\n  [" + " ".join(map(str, b["vector"])) + "]")


if __name__ == "__main__":
    main()
