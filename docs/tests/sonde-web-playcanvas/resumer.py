"""Tableau de synthèse des résultats JSON de web_check.py (sonde PlayCanvas).

Usage : resumer.py DOSSIER_RÉSULTATS [étiquette...]
"""
import json
import re
import statistics
import sys
from pathlib import Path

RES = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "resultats"


def kv(text):
    out = {}
    for k, v in re.findall(r"(\w+)=([^\s]+)", text):
        try:
            out[k] = float(v)
        except ValueError:
            out[k] = v
    return out


def fmt(x, nd=0):
    return "-" if x is None else f"{x:.{nd}f}"


rows = []
labels = sys.argv[2:] or sorted(p.stem for p in RES.glob("*.json"))
for label in labels:
    path = RES / f"{label}.json"
    if not path.exists():
        continue
    r = json.loads(path.read_text())
    cons = r.get("console", [])
    ev = r.get("events", {})
    start = ev.get("first_sorted", ev.get("first_perf", 0))
    win = [p for p in r.get("perf", []) if p["t"] > start + 2.5]
    fps = [p["fps"] for p in win if isinstance(p.get("fps"), float)]
    first = next((p for p in r.get("perf", []) if p["t"] > start), None)
    bytes_lines = [kv(c["text"]) for c in cons if c["text"].startswith("[perf] bytes")]
    mb_first = bytes_lines[0].get("transfer_mb") if bytes_lines else None
    mb_last = bytes_lines[-1].get("transfer_mb") if bytes_lines else None
    dev = next((kv(c["text"]) for c in cons if c["text"].startswith("[probe] device=")), {})
    bench = r.get("sort_bench") or {}
    inputs = sum(1 for c in cons if "user_input" in c["text"])
    sort_ms = [p.get("sort_ms") for p in win if isinstance(p.get("sort_ms"), float) and p.get("sort_ms") > 0]
    splats = [p.get("splats") for p in win if isinstance(p.get("splats"), float)]
    mem = (r.get("memory") or {}).get("last") or {}
    ctx = r.get("context") or {}
    gpu_ms = [p.get("gpu_ms") for p in win if isinstance(p.get("gpu_ms"), float)]
    rows.append([
        label,
        str(dev.get("gsplat", "-")),
        f"{dev.get('canvas', '-')}",
        fmt(mb_first, 1) + (f" → {mb_last:.1f}" if mb_last and mb_first and mb_last - mb_first > 0.05 else ""),
        fmt((r.get("load") or {}).get("load_ms")),
        fmt(ev.get("first_sorted"), 2),
        fmt(first.get("ms_max") if first else None),
        fmt(statistics.median(fps), 1) if fps else "-",
        fmt(min(fps), 1) if fps else "-",
        fmt(max((p.get("ms_max", 0.0) for p in win), default=None)),
        fmt(statistics.median([p.get("sorts_per_s", 0.0) for p in win]), 1) if win else "-",
        (fmt(bench.get("sort_bench_ms"), 1) + (" GPU" if bench.get("kind") == "gpu-passes" else "")) if bench else
        (fmt(statistics.median(sort_ms), 1) if sort_ms else "-"),
        fmt(statistics.median(gpu_ms), 2) if gpu_ms else "-",
        f"{statistics.median(splats) / 1e6:.2f}" if splats else "-",
        fmt((mem.get("jsHeapUsed") or 0) / 1e6) if mem.get("jsHeapUsed") else "-",
        fmt(win[-1].get("vmem_mb")) if win else "-",
        "oui" if ctx.get("crossOriginIsolated") else "non",
        f"{len(r.get('errors', []))}{' CRASH' if r.get('crashed') else ''}",
        str(inputs),
    ])

head = ["config", "rendu", "canevas", "Mo reçus", "décor ms", "1er rendu s", "1re fenêtre ms max",
        "fps méd", "fps min", "ms max", "tris/s", "tri ms", "GPU ms/img", "M splats", "JS Mo",
        "vmem Mo", "COI", "err", "entrées"]
print("| " + " | ".join(head) + " |")
print("|" + "---|" * len(head))
for row in rows:
    print("| " + " | ".join(row) + " |")
