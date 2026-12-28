"""
Push beyond n=100 with the hk3 triple sieve (FULL, dim4free_min=0) under an RSS watchdog,
after applying patches/g6k-macos-arm64-hk3-stack-fix.patch. hk3 saturates at a smaller
database than bgj1, so a full (uncapped, maximally accurate) sieve fits at dimensions where
bgj1 exhausts memory. For each target dim we re-sieve the record-holder seed and record the
exact norm, peak RSS, and time; the watchdog records a DNF_oom for the first dim that no
longer fits -- the honest full-sieve ceiling on a given machine. Durable JSONL; resumable.

Measured on a 16 GB Apple M4 (threads=8): full hk3 fits to n=102 under a 9 GB cap
(7.5 GB peak) and to n=104 under a 12 GB cap (10.1 GB peak); n=104 needs >9 GB. A full n=106
sieve (~10 GB working set) does NOT fit: it thrashes on swap and the process gets stuck.

WATCHDOG CAVEAT: the RSS guard below does NOT catch swap-thrashing -- when a job overruns
physical RAM the OS pages its working set OUT, so resident memory (what `ps -o rss=` reports)
collapses while the true footprint stays huge, and the cap never trips. The reliable guard is
to size the job to fit physical RAM with headroom (full hk3 => n<=104 on 16 GB); watching
`sysctl vm.swapusage` growth is a secondary signal.

Usage: hk3_climb.py [cap_seconds=3600] [rss_gb=12] [threads=8]
Environment: G6K_PATH / ILC_CACHE as in the other tools.
"""
from __future__ import annotations
import subprocess, time, json, sys, os, shlex

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable or "python3"
WORKER = os.path.join(HERE, "sieve_one.py")
OUT = os.path.join(os.environ.get("ILC_CACHE", os.path.join(HERE, os.pardir, "results")),
                   "hk3_climb_results.jsonl")

CAP = int(sys.argv[1]) if len(sys.argv) > 1 else 3600
RSS_LIMIT_KB = (int(sys.argv[2]) if len(sys.argv) > 2 else 12) * 1024 * 1024
THREADS = int(sys.argv[3]) if len(sys.argv) > 3 else 8

# (dim, index, record, holder_seed). 106 uses canonical seed 0 (holder seed not published),
# so treat 106 as a reach/memory probe rather than a tightness adjudication of its record.
TARGETS = [
    (102, 103, 2496, 325),
    (104, 318, 2489, 3010),
    (106, 107, 2530, 0),
    (108, 378, 2433, 103),
]


def run(index, seed, dim):
    args = f"{index} {seed} {THREADS} hk3 0"      # hk3, FULL sieve (dim4free_min=0)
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
            return {"status": "DNF_timeout", "secs": round(el), "peak_mb": peak // 1024}
        try:
            rss = int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(proc.pid)],
                                              stderr=subprocess.DEVNULL).strip() or "0")
        except Exception:
            rss = 0
        peak = max(peak, rss)
        if rss > RSS_LIMIT_KB:
            proc.kill(); proc.wait()
            return {"status": "DNF_oom", "peak_mb": rss // 1024, "secs": round(el)}
        time.sleep(3)
    out = proc.stdout.read(); err = proc.stderr.read()
    if rc != 0:
        return {"status": f"DNF_rc{rc}", "peak_mb": peak // 1024, "stderr": (err or "")[-200:]}
    try:
        line = [l for l in out.strip().splitlines() if l.startswith("{")][-1]
        r = json.loads(line); r["status"] = "ok"; r["peak_mb"] = peak // 1024
        return r
    except Exception as e:
        return {"status": f"parse_err:{e}", "stdout": (out or "")[-200:]}


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    t0 = time.time()
    with open(OUT, "a") as fh:
        fh.write(json.dumps({"_start": time.strftime("%F %T"), "cap": CAP,
                             "rss_limit_kb": RSS_LIMIT_KB}) + "\n"); fh.flush()
        for dim, index, record, seed in TARGETS:
            print(f"\n=== hk3 FULL n={dim} (index {index}, seed {seed}) | record {record} ===",
                  flush=True)
            r = run(index, seed, dim); r.update({"dim": dim, "record": record, "seed_used": seed})
            fh.write(json.dumps(r) + "\n"); fh.flush()
            if r.get("status") == "ok":
                nv = r["norm"]
                verdict = ("ON/under record (tight)" if nv <= record + 1
                           else f"above by {nv-record:.1f}")
                print(f"  ||v|| = {nv:.2f} ({r['ratio']:.4f}xGH)  peak {r['peak_mb']} MB  "
                      f"{r['secs']:.0f}s  -> {verdict}", flush=True)
            else:
                print(f"  {r['status']}  (peak {r.get('peak_mb','?')} MB, "
                      f"{r.get('secs','?')}s)", flush=True)
        fh.write(json.dumps({"_done": time.strftime("%F %T"),
                             "elapsed_s": round(time.time() - t0)}) + "\n")
    print(f"\n=== hk3 climb done in {time.time()-t0:.0f}s | data: {OUT} ===", flush=True)


if __name__ == "__main__":
    main()
