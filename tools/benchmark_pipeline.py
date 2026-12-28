# -*- coding: utf-8 -*-
"""Four-way benchmark of the real full pipeline, not AI research/photo acquisition."""
import argparse
import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import shutil
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
COMBOS = [(False, False), (True, False), (False, True), (True, True)]
STEPS = ("validate", "map", "render", "routes", "consistency", "budget", "change", "slow_walk", "checklist")


def combo_name(map_on, photo_on):
    return "M%dP%d" % (map_on, photo_on)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_source(data):
    """Require a prepared double-on fixture; never silently benchmark map fallback."""
    opts = data.get("image_options") or {}
    if opts.get("map", True) is not True or opts.get("photo", True) is not True:
        raise ValueError("source must be prepared with map=true and photo=true")
    days = data.get("days") or []
    if not days:
        raise ValueError("no days")
    maps = (data.get("map_spec") or {}).get("maps") or {}
    targets = [m.get("target") or {} for m in maps.values()]
    if sum(bool(t.get("figure")) for t in targets) != 1 or sorted(
            t["day"] for t in targets if "day" in t) != list(range(1, len(days)+1)):
        raise ValueError("map_spec must cover exactly one overview and each day")
    for day in days:
        photos = day.get("photos_html") or ""
        n = len(re.findall(r"<figure\b", photos, re.I))
        if n not in (2, 4) or len(re.findall(r"""<img\b[^>]*\bsrc\s*=\s*['"]data:image/""", photos, re.I)) != n:
            raise ValueError("each day must have 2 or 4 embedded photos: day %s" % day.get("day"))


def make_variant(data, map_on, photo_on):
    """Only remove switch-controlled image fields; preserve business facts/slots/budget."""
    variant = copy.deepcopy(data)
    variant["image_options"] = {"map": map_on, "photo": photo_on}
    # Both map-on runs regenerate; stale generated images cannot mask a failed map.
    variant.get("overview_structured", {}).pop("figure_html", None)
    for day in variant["days"]:
        day.pop("svg_html", None)
        if not photo_on:
            day.pop("photos_html", None)
    if not map_on:
        variant.pop("map_spec", None)
        variant.pop("routes", None)
        variant["meta"]["route_credit"] = "地图按配置关闭；文字路线保留"
    if not photo_on:
        variant["assets"] = []
        variant["meta"]["photo_credit"] = "照片按配置关闭"
        variant["meta"]["photo_credit_source"] = "不适用（配置声明）"
    return variant


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_one(args, original, folder, repeat, map_on, photo_on):
    folder.mkdir()
    # No source rewrite, no global timer log effects; each run gets a fresh code snapshot.
    engine = folder / "engine"
    shutil.copytree(ROOT / "tools", engine / "tools",
                    ignore=shutil.ignore_patterns("__pycache__", ".timer_state.json", "timer_records.jsonl"))
    shutil.copytree(ROOT / "assets", engine / "assets",
                    ignore=shutil.ignore_patterns("__pycache__"))
    cache = folder / "tile-cache"
    if args.cache_seed:
        shutil.copytree(args.cache_seed, cache)
    else:
        cache.mkdir()
    # route_map also writes ../_maps_audit.txt, so nest input to isolate that artifact.
    inputs = folder / "input"
    inputs.mkdir()
    inp = inputs / "trip.json"
    html, timing, log = (folder / name for name in ("book.html", "timings.json", "pipeline.log"))
    write_json(inp, make_variant(original, map_on, photo_on))
    cmd = [sys.executable, str(engine / "tools" / "pipeline.py"), "full", str(inp),
           str(html), "--timings-json", str(timing)]
    if not args.no_visual:
        cmd.append("--visual")
    if args.require_change:
        cmd.append("--require-change")
    if args.require_slow_walk:
        cmd.append("--require-slow-walk")
    env = dict(os.environ, BASEMAP_TILE_CACHE=str(cache), PYTHONIOENCODING="utf-8")
    start = time.perf_counter()
    timed_out = False
    with log.open("wb") as fh:
        try:
            r = subprocess.run(cmd, cwd=folder, env=env, stdout=fh, stderr=subprocess.STDOUT,
                               timeout=args.timeout)
            rc = r.returncode
        except subprocess.TimeoutExpired:
            timed_out, rc = True, None
    wall = time.perf_counter() - start
    rec = json.loads(timing.read_text(encoding="utf-8")) if timing.is_file() else {}
    steps = {s["step"]: s for s in rec.get("steps", [])}
    checks = steps.get("checklist", {}).get("checklist") or {}
    summary = Path(str(html) + ".交付摘要.md")
    marker = "image-options: map=%s photo=%s" % ("on" if map_on else "off", "on" if photo_on else "off")
    ok = (rc == 0 and rec.get("outcome") == "OK" and set(steps) == set(STEPS)
          and checks.get("fail") == 0 and html.is_file() and summary.is_file()
          and marker in html.read_text(encoding="utf-8"))
    if map_on:
        ok = ok and steps.get("map", {}).get("status") == "ok"
    else:
        ok = ok and steps.get("map", {}).get("status") == "config_skipped"
    # Existing checklist can exit 0 after SKIP. Do not treat that as full acceptance.
    status = "timeout" if timed_out else ("failed" if not ok else
             ("diagnostic_skip" if checks.get("unverified_skip", checks.get("skip")) else "mechanical_ok"))
    map_step = steps.get("map", {})
    return {"combo": combo_name(map_on, photo_on), "repeat": repeat,
            "map": map_on, "photo": photo_on, "status": status,
            "wall_seconds": wall, "returncode": rc,
            "gates_wall_seconds": rec.get("gates_wall_seconds"),
            "checklist": checks, "steps": steps, "html_bytes": html.stat().st_size if html.is_file() else None,
            "cache_hits": map_step.get("cache_hits"),
            "cache_tiles": map_step.get("cache_tiles"),
            "run_dir": folder.name, "timeout": timed_out}


def summarize(rows, repeats):
    result = {}
    for map_on, photo_on in COMBOS:
        c = combo_name(map_on, photo_on)
        rr = [r for r in rows if r["combo"] == c]
        usable = [r for r in rr if r["status"] in ("mechanical_ok", "diagnostic_skip")]
        entry = {"attempted": len(rr), "usable": len(usable),
                 "status_counts": {s: sum(r["status"] == s for r in rr)
                                   for s in sorted({r["status"] for r in rr})}}
        # Suppress comparison if any run failed or any combination is incomplete.
        if len(usable) == repeats:
            w = [r["wall_seconds"] for r in usable]
            entry.update(median_wall_seconds=statistics.median(w), min_wall_seconds=min(w),
                         max_wall_seconds=max(w), median_steps={})
            for step in STEPS:
                vals = [r["steps"][step]["seconds"] for r in usable]
                entry["median_steps"][step] = statistics.median(vals) if all(v is not None for v in vals) else None
        result[c] = entry
    med = {c: e.get("median_wall_seconds") for c, e in result.items()}
    deltas = None
    # Do not compare mixtures of visually checked and unchecked runs.
    statuses = {r["status"] for r in rows}
    if all(v is not None for v in med.values()) and len(statuses) == 1:
        deltas = {"map_without_photo": med["M1P0"]-med["M0P0"],
                  "map_with_photo": med["M1P1"]-med["M0P1"],
                  "photo_without_map": med["M0P1"]-med["M0P0"],
                  "photo_with_map": med["M1P1"]-med["M1P0"],
                  "both_vs_neither": med["M1P1"]-med["M0P0"]}
    return {"combinations": result, "median_wall_deltas_seconds": deltas}


def write_results(out, meta, rows):
    summary = summarize(rows, meta["repeats"])
    write_json(out / "results.json", {"metadata": meta, "runs": rows, **summary})
    fields = ["combo", "repeat", "status", "wall_seconds", "gates_wall_seconds", "returncode",
              "html_bytes", "cache_hits", "cache_tiles", "fail", "warn", "skip", "unverified_skip"] + [
              k + s for k in STEPS for s in ("_seconds", "_status")]
    with (out / "runs.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fields)
        writer.writeheader()
        for r in rows:
            row = {k: r.get(k) for k in fields}
            row.update({k: r["checklist"].get(k) for k in ("fail", "warn", "skip", "unverified_skip")})
            for step in STEPS:
                d = r["steps"].get(step, {})
                row[step+"_seconds"], row[step+"_status"] = d.get("seconds"), d.get("status")
            writer.writerow(row)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, type=Path, help="fully prepared double-on trip_data.json")
    p.add_argument("--out", required=True, type=Path, help="new directory, must not exist")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--order-seed", type=int, default=21)
    p.add_argument("--cache-seed", type=Path, help="snapshot copied independently to each run; empty cache otherwise")
    p.add_argument("--timeout", type=float, default=3600)
    p.add_argument("--no-visual", action="store_true", help="diagnostic only; never a delivery pass")
    p.add_argument("--require-change", action="store_true")
    p.add_argument("--require-slow-walk", action="store_true")
    p.add_argument("--label", required=True, help="dataset provenance, e.g. real verified trip / synthetic fixture")
    a = p.parse_args()
    if a.repeats < 1 or a.timeout <= 0:
        p.error("positive repeats and timeout required")
    a.input, a.out = a.input.resolve(), a.out.resolve()
    for copied in (ROOT / "tools", ROOT / "assets"):
        if a.out == copied or copied in a.out.parents:
            p.error("output must not be inside tools/ or assets/ (these are copied per run)")
    if a.cache_seed:
        a.cache_seed = a.cache_seed.resolve()
        if not a.cache_seed.is_dir():
            p.error("cache seed must be a directory")
        if a.out == a.cache_seed or a.cache_seed in a.out.parents:
            p.error("output cannot be inside cache seed")
    data = json.loads(a.input.read_text(encoding="utf-8"))
    try:
        validate_source(data)
    except ValueError as exc:
        p.error(str(exc))
    a.out.mkdir(parents=True, exist_ok=False)
    meta = {"label": a.label, "input_sha256": sha256(a.input), "days": len(data["days"]),
            "python": sys.version, "platform": platform.platform(), "repeats": a.repeats,
            "order_seed": a.order_seed, "visual_requested": not a.no_visual,
            "require_change": a.require_change, "require_slow_walk": a.require_slow_walk,
            "cache": "per-run seeded snapshot" if a.cache_seed else "per-run empty cache",
            "scope": "prepared JSON to full pipeline exit; excludes AI research and photo collection",
            "pipeline_sha256": sha256(ROOT / "tools" / "pipeline.py")}
    if a.cache_seed:
        files = sorted(f for f in a.cache_seed.rglob("*") if f.is_file())
        meta["cache_seed_file_count"] = len(files)
        manifest = "\n".join(f.relative_to(a.cache_seed).as_posix() + " " + sha256(f) for f in files)
        meta["cache_seed_manifest_sha256"] = hashlib.sha256(manifest.encode()).hexdigest()
    rows = []
    rng = random.Random(a.order_seed)
    for rep in range(1, a.repeats+1):
        order = list(COMBOS)
        rng.shuffle(order)
        for m, ph in order:
            c = combo_name(m, ph)
            r = run_one(a, data, a.out / ("%02d-%s" % (rep, c)), rep, m, ph)
            rows.append(r)
            write_results(a.out, meta, rows)
            print("%02d %s %.3fs %s" % (rep, c, r["wall_seconds"], r["status"]), flush=True)
            if r["timeout"]:
                print("Matrix stopped after timeout; inspect child processes before retrying.", file=sys.stderr)
                return 2
    assert sha256(a.input) == meta["input_sha256"], "source changed during run"
    return 0 if all(r["status"] == "mechanical_ok" for r in rows) else (
        3 if all(r["status"] == "diagnostic_skip" for r in rows) else 1)


if __name__ == "__main__":
    sys.exit(main())
