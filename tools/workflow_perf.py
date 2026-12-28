# -*- coding: utf-8 -*-
"""Record one real roadbook workflow. Measurement only, never a quality gate override."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
STAGES = ("requirements", "research", "fill_outline", "map_prepare",
          "photo_prepare", "mechanical", "human_qa", "rework", "wait", "other")
BASE_REQUIRED = ("requirements", "research", "fill_outline", "mechanical", "human_qa")
METRICS = ("queries", "duplicate_queries", "download_retries", "input_tokens",
           "output_tokens", "rework_rounds")
STATE = "workflow-state.json"


def stamp():
    return {"wall_ns": time.time_ns(), "mono_ns": time.monotonic_ns()}


def iso(s):
    return datetime.fromtimestamp(s["wall_ns"] / 1e9, timezone.utc).isoformat()


def elapsed(a, b):
    """Monotonic delta; fail closed if clocks imply reboot/clock jump/suspension."""
    mono = (b["mono_ns"] - a["mono_ns"]) / 1e9
    wall = (b["wall_ns"] - a["wall_ns"]) / 1e9
    if mono < 0 or wall < 0 or abs(mono - wall) > 5:
        raise ValueError("clock discontinuity: cannot measure this interval; keep the run incomplete")
    return mono


def atomic_json(path, value):
    # The temporary file lives next to the destination (same filesystem).
    fd, tmp = tempfile.mkstemp(prefix=".measure-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(value, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


@contextmanager
def locked(folder):
    lock = folder / ".workflow.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise ValueError("run locked; another command may be active. Do not remove a live lock.")
    try:
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(str(os.getpid()))
        state = json.loads((folder / STATE).read_text(encoding="utf-8"))
        yield state
    finally:
        lock.unlink()


def active(state):
    if state["status"] != "running":
        raise ValueError("run is closed; use a new directory for further measurements")
    return state["active"]


def make_initial(label, profile, now):
    return {"schema": 1, "label": label, "profile": profile, "status": "running",
            "opened": now, "closed": None, "options": None,
            "active": {"stage": "requirements", "start": now},
        "segments": [], "events": [], "attempts": [], "parallel": [], "first_delivery": None,
            "environment": {"python": sys.version, "platform": platform.platform()}}


def required(state):
    opts = state["options"] or {}
    return list(BASE_REQUIRED) + [stage for key, stage in (
        ("map", "map_prepare"), ("photo", "photo_prepare")) if opts.get(key) is True]


def confirm_options(state, map_on, photo_on):
    active(state)
    if state["options"] is not None:
        raise ValueError("options already confirmed; create a new run if the user's choices change")
    state["options"] = {"map": map_on, "photo": photo_on}


def validate_stage(state, stage):
    if stage not in STAGES:
        raise ValueError("unknown stage")
    opts = state["options"]
    if stage not in ("requirements", "wait", "other") and opts is None:
        raise ValueError("confirm map/photo options before production stages")
    if (stage == "map_prepare" and opts["map"] is False
            or stage == "photo_prepare" and opts["photo"] is False):
        raise ValueError("stage not applicable by confirmed image options")


def validate_next(state, stage):
    if stage == active(state)["stage"]:
        raise ValueError("already in this stage; no duplicate boundary")
    validate_stage(state, stage)


def check_clock(state, now):
    """同时检查全程及最近一次打点，防止跨任务回拨或分段掩盖时钟漂移。"""
    cur = active(state)
    elapsed(state["opened"], now)
    elapsed(state.get("last_mark", cur["start"]), now)


def parallel_start(state, name, stage, now):
    check_clock(state, now)
    validate_stage(state, stage)
    if not name.strip() or any(p["name"] == name for p in state.get("parallel", [])):
        raise ValueError("parallel task needs a unique nonblank name")
    state.setdefault("parallel", []).append({"name": name, "stage": stage, "start": now, "end": None})
    state["last_mark"] = now


def parallel_end(state, name, now):
    check_clock(state, now)
    for task in state.get("parallel", []):
        if task["name"] == name and task["end"] is None:
            task.update(seconds=elapsed(task["start"], now), end=now)
            state["last_mark"] = now
            return
    raise ValueError("unknown or closed parallel task")


def close_segment(state, now, note):
    check_clock(state, now)
    cur = active(state)
    seconds = elapsed(cur["start"], now)
    state["last_mark"] = now
    # Each interval belongs to exactly one top-level stage.
    state["segments"].append({"stage": cur["stage"], "start": cur["start"], "end": now,
                              "seconds": seconds, "note": note})


def transition(state, stage, now, note=""):
    validate_next(state, stage)
    close_segment(state, now, note)
    state["active"] = {"stage": stage, "start": now}


def validate_completion(state):
    covered = {s["stage"] for s in state["segments"]} | {active(state)["stage"]}
    missing = set(required(state)) - covered
    if state["options"] is None or missing or not state["attempts"]:
        raise ValueError("incomplete measurement: missing options/stages/pipeline attempt: "
                         + ", ".join(sorted(missing)))
    if any(p["end"] is None for p in state.get("parallel", [])):
        raise ValueError("请先结束并行任务")
    last = state["attempts"][-1]
    if any(a["status"] in ("running", "clock_invalid") for a in state["attempts"]):
        raise ValueError("流水线未闭合或时钟异常")
    if state["profile"] != "diagnostic":
        checks = last.get("checklist") or {}
        if (last["status"] != "mechanical_ok" or last.get("returncode") != 0
                or last.get("visual_requested") is not True or checks.get("fail") != 0
                or checks.get("unverified_skip", checks.get("skip")) != 0
                or checks.get("skip") != len(checks.get("config_skips", []))):
            raise ValueError("生产计时要求最后一次流水线成功且视觉等检查均已核验")


def first_delivery(state, now, note=""):
    """在主阶段内切一刀，冻结首交之前的计时、计数和尝试边界。"""
    if state.get("first_delivery") is not None:
        raise ValueError("首交已记录，不能覆盖")
    validate_completion(state)
    close_segment(state, now, note)
    state["active"] = {"stage": state["active"]["stage"], "start": now}
    tasks = state.get("parallel", [])
    state["first_delivery"] = {"at": now, "utc": iso(now), "note": note,
        **interval_totals(state["segments"], tasks), "metrics": metric_totals(state["events"]),
        "attempt_count": len(state["attempts"]), "event_count": len(state["events"]),
        "segment_count": len(state["segments"]), "parallel_count": len(tasks)}


def finish(state, outcome, now, note=""):
    if outcome == "completed":
        validate_completion(state)
    close_segment(state, now, note)
    state["closed"] = now
    state["active"] = None
    state["status"] = outcome


def add_event(state, metric, count, evidence, now):
    check_clock(state, now)
    stage = active(state)["stage"]
    if metric not in METRICS or type(count) is not int or count < 0 or not evidence.strip():
        raise ValueError("provide a nonnegative observed count and its evidence; unknown is not zero")
    state["last_mark"] = now
    state["events"].append({"stage": stage, "metric": metric, "count": count,
                            "evidence": evidence, "at": now})


def union_ns(rows, boundary, include):
    """只取主阶段已闭合的时间范围，重叠区间按单调时钟合并。"""
    end = boundary["mono_ns"]
    spans = sorted((p["start"]["mono_ns"], min(end, (p["end"] or boundary)["mono_ns"]))
                   for p in rows if include(p["stage"]) and p["start"]["mono_ns"] < end)
    total = 0
    right = spans[0][0] if spans else 0
    for start, stop in spans:
        total += max(0, stop - max(start, right))
        right = max(right, stop)
    return total


def interval_totals(segments, tasks):
    if not segments:
        return {"seconds": 0.0, "non_wait_seconds": 0.0, "wait_seconds": None,
                "overlap_seconds": None, "rework_seconds": None}
    rows = segments + tasks
    end = segments[-1]["end"]
    total = end["mono_ns"] - segments[0]["start"]["mono_ns"]
    work = union_ns(rows, end, lambda k: k != "wait")
    wait = union_ns(rows, end, lambda k: k == "wait")
    pure = total - work
    measured = any(p["stage"] == "wait" and p["start"]["mono_ns"] <= end["mono_ns"] for p in rows)
    return {"seconds": total / 1e9, "non_wait_seconds": work / 1e9,
            "wait_seconds": pure / 1e9 if measured else None,
            "overlap_seconds": (wait - pure) / 1e9 if measured else None,
            "rework_seconds": union_ns(rows, end, lambda k: k == "rework") / 1e9}


def metric_totals(events):
    counts = dict.fromkeys(METRICS)
    for event in events:
        key = event["metric"]
        counts[key] = (counts[key] or 0) + event["count"]
    return counts


def report(state):
    totals = {}
    for seg in state["segments"]:
        totals[seg["stage"]] = totals.get(seg["stage"], 0.0) + seg["seconds"]
    tasks = state.get("parallel", [])
    times = interval_totals(state["segments"], tasks)
    work = times["non_wait_seconds"]
    first = state.get("first_delivery")
    post = None
    if first:
        post = interval_totals(state["segments"][first["segment_count"]:],
                               tasks[first["parallel_count"]:])
        post["metrics"] = metric_totals(state["events"][first["event_count"]:])
    by_stage_metric = {}
    for e in state["events"]:
        key = e["metric"]
        sm = by_stage_metric.setdefault(e["stage"], {})
        sm[key] = sm.get(key, 0) + e["count"]
    opts = state["options"] or {}
    na = [stage for key, stage in (("map", "map_prepare"), ("photo", "photo_prepare"))
          if opts.get(key) is False]
    ranked = sorted(({"stage": k, "seconds": v,
                      "share_of_non_wait": v / work if work else None}
                     for k, v in totals.items() if k != "wait"),
                    key=lambda r: (-r["seconds"], r["stage"]))
    # Pipeline attempts are nested in mechanical. Do not add them again.
    attempts = state["attempts"]
    attempt_seconds = [a.get("seconds") for a in attempts]
    return {"schema": 1, "label": state["label"], "profile": state["profile"],
            "status": state["status"], "started_utc": iso(state["opened"]),
            "ended_utc": iso(state["closed"]) if state["closed"] else None,
        "options": state["options"], "closed_interval_seconds": times["seconds"],
            "end_to_end_seconds": elapsed(state["opened"], state["closed"]) if state["closed"] else None,
        "wait_seconds": times["wait_seconds"], "non_wait_closed_seconds": work,
        "wait_work_overlap_seconds": times["overlap_seconds"], "parallel": tasks,
        "first_delivery": first, "post_delivery": post,
            "stages": {k: {"seconds": totals.get(k), "status": "measured" if k in totals else
                            ("not_applicable" if k in na else "not_measured")} for k in STAGES},
            "top_three_non_wait": ranked[:3],
        "metrics": metric_totals(state["events"]),
            "metrics_by_stage": by_stage_metric,
            "events": state["events"], "segments": state["segments"],
            "missing_required": sorted(set(required(state)) - set(totals)),
            "active_stage": state["active"]["stage"] if state["active"] else None,
            "attempts": attempts,
            "pipeline_attempt_seconds": sum(attempt_seconds) if attempts and all(
                x is not None for x in attempt_seconds) else None,
            "latest_pipeline_status": attempts[-1]["status"] if attempts else "not_run",
            "environment": state["environment"],
            "quality_notice": "Timing completion is not approval. Resolve WARN/SKIP and keep all human evidence gates."}


def generate_reports(folder, state):
    r = report(state)
    atomic_json(folder / "workflow-report.json", r)
    table = ["# 路书生产性能记录（非交付验收）", "", "记录状态: " + r["status"],
             "用户图像选项: " + json.dumps(r["options"], ensure_ascii=False),
             "真实闭合区间: %.3fs" % r["closed_interval_seconds"],
             "端到端: " + ("%.3fs" % r["end_to_end_seconds"] if r["end_to_end_seconds"] is not None else "未结束"),
             "纯等待时间: " + ("%.3fs" % r["wait_seconds"] if r["wait_seconds"] is not None else "未测"),
             "工作去重后 %.3fs" % r["non_wait_closed_seconds"],
             "等待中有工作 %.3fs" % r["wait_work_overlap_seconds"] if r["wait_work_overlap_seconds"] is not None else "等待重叠未测",
             "", "## 首交与返工"]
    first, post = r["first_delivery"], r["post_delivery"]
    if first:
        table += ["首交 %s，距开工 %.3fs" % (first["utc"], first["seconds"]),
                  "首交后已闭合 %.3fs，其中工作 %.3fs" % (post["seconds"], post["non_wait_seconds"]),
                  "其中标为返工 %.3fs" % post["rework_seconds"] if post["rework_seconds"] is not None else "返工区间未闭合"]
    else:
        table.append("首交时间未知，无法区分交付前后耗时。")
    table += ["", "## 独占主阶段（原始时长，等待可与并行工作重叠）",
             "", "| 阶段 | 秒 | 状态 |", "|---|---:|---|"]
    for k, v in r["stages"].items():
        table.append("| %s | %s | %s |" % (k, "%.3f" % v["seconds"] if v["seconds"] is not None else "—", v["status"]))
    table += ["", "## 非等待累计最长三阶段（只按已记录区间）"]
    for v in r["top_three_non_wait"]:
        table.append("- %s: %.3fs" % (v["stage"], v["seconds"]))
    table += ["", "## Pipeline 尝试（已嵌套，不能与上表重复相加）",
              "| 尝试 | 秒 | 状态 | 路径 |", "|---|---:|---|---|"]
    for a in r["attempts"]:
        table.append("| %d | %s | %s | %s |" % (a["number"], "%.3f" % a["seconds"] if a["seconds"] is not None else "—",
                     a["status"], a["directory"]))
    table += ["", "未测指标在 JSON 中为 null。只统计至最近闭合的主阶段边界，并行任务按该边界截取。",
              "原模型/人工核验及所有质量门闸照常；本报告不替代成品闸、视觉检查或证据卡。"]
    (folder / "workflow-report.md").write_text("\n".join(table) + "\n", encoding="utf-8")
    return r


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pipeline_attempt(folder, state, data, revision, slow):
    if active(state)["stage"] != "mechanical":
        raise ValueError("switch to mechanical before launching pipeline")
    data = data.resolve()
    raw = data.read_bytes()
    parsed = json.loads(raw)
    opts = parsed.get("image_options") or {}
    if not isinstance(opts, dict) or state["options"] != {
            k: opts.get(k, True) for k in ("map", "photo")} or any(
            type(opts.get(k, True)) is not bool for k in ("map", "photo")):
        raise ValueError("trip_data image options do not match confirmed options")
    if state["profile"] == "production" and (parsed.get("meta") or {}).get("demo"):
        raise ValueError("demo fixture cannot be labeled production")
    existing = state["attempts"]
    if existing and existing[-1]["status"] == "running":
        raise ValueError("previous pipeline attempt remained open; keep incomplete evidence")
    number = len(existing) + 1
    attempt = folder / "attempts" / ("%03d" % number)
    attempt.mkdir(parents=True, exist_ok=False)
    inp_dir = attempt / "input"
    inp_dir.mkdir()
    inp = inp_dir / "trip.json"
    inp.write_bytes(raw)
    # Isolate source mutations, audit and timer files while retaining the normal tile-cache policy.
    engine = attempt / "engine"
    shutil.copytree(ROOT / "tools", engine / "tools", ignore=shutil.ignore_patterns(
        "__pycache__", ".timer_state.json", "timer_records.jsonl", "test_*_result.txt"))
    shutil.copytree(ROOT / "assets", engine / "assets", ignore=shutil.ignore_patterns("__pycache__"))
    html, timing, log = (attempt / n for n in ("book.html", "timings.json", "pipeline.log"))
    cmd = [sys.executable, str(engine / "tools" / "pipeline.py"), "full", str(inp),
           str(html), "--visual", "--timings-json", str(timing)]
    if revision:
        cmd.append("--require-change")
    if slow:
        cmd.append("--require-slow-walk")
    start = stamp()
    check_clock(state, start)
    row = {"number": number, "directory": attempt.relative_to(folder).as_posix(),
           "input_sha256": hashlib.sha256(raw).hexdigest(),
           "pipeline_sha256": sha(engine / "tools" / "pipeline.py"),
           "start": start, "end": None, "seconds": None, "status": "running",
           "returncode": None, "checklist": None, "visual_requested": True,
           "require_change": revision, "require_slow_walk": slow}
    existing.append(row)
    atomic_json(folder / STATE, state)
    try:
        with log.open("wb") as f:
            rc = subprocess.run(cmd, cwd=attempt, stdout=f, stderr=subprocess.STDOUT,
                                env=dict(os.environ, PYTHONIOENCODING="utf-8")).returncode
        row["returncode"] = rc
        t = json.loads(timing.read_text(encoding="utf-8")) if timing.is_file() else {}
        stages = {s["step"]: s for s in t.get("steps", [])}
        checks = stages.get("checklist", {}).get("checklist", {})
        row["checklist"] = checks
        row["gate_timings"] = t
        valid = (rc == 0 and t.get("outcome") == "OK" and checks.get("fail") == 0
                 and html.is_file() and Path(str(html) + ".交付摘要.md").is_file())
        row["status"] = ("failed" if not valid else "diagnostic_skip" if checks.get(
            "unverified_skip", checks.get("skip", 1)) else "mechanical_ok")
    except (Exception, KeyboardInterrupt):
        row["status"] = "interrupted"
        raise
    finally:
        end = stamp()
        row["end"] = end
        try:
            row["seconds"] = elapsed(start, end)
            elapsed(state["opened"], end)
            state["last_mark"] = end
        except ValueError:
            row["seconds"] = None
            row["status"] = "clock_invalid"
        atomic_json(folder / STATE, state)
        generate_reports(folder, state)
    print("pipeline:", row["status"], "log:", log)
    return 0 if row["status"] == "mechanical_ok" else 3 if row["status"] == "diagnostic_skip" else 1


def main(argv=None):
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ required for cross-process monotonic clock")
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="cmd", required=True)
    def sub(name):
        x = s.add_parser(name)
        x.add_argument("run", type=Path, help="unique run directory (outside tools/assets)")
        return x
    x = sub("begin")
    x.add_argument("--label", required=True)
    x.add_argument("--profile", default="production", choices=("production", "diagnostic"))
    x = sub("options")
    x.add_argument("--map", choices=("on", "off"), required=True)
    x.add_argument("--photo", choices=("on", "off"), required=True)
    x = sub("stage")
    x.add_argument("name", choices=STAGES)
    x.add_argument("--note", default="", help="evidence or reason for the interval just closed")
    x = sub("parallel-start")
    x.add_argument("name", help="本次记录内唯一的任务名")
    x.add_argument("stage", choices=STAGES)
    sub("parallel-end").add_argument("name")
    sub("first-delivery").add_argument("--note", default="")
    x = sub("count")
    x.add_argument("metric", choices=METRICS)
    x.add_argument("value", type=int)
    x.add_argument("--evidence", required=True, help="observed delta and trace reference; do not recount")
    x = sub("pipeline")
    x.add_argument("data", type=Path)
    x.add_argument("--require-change", action="store_true")
    x.add_argument("--require-slow-walk", action="store_true")
    x = sub("finish")
    x.add_argument("--outcome", choices=("completed", "failed", "aborted"), required=True)
    x.add_argument("--note", default="")
    sub("report")
    a = p.parse_args(argv)
    folder = a.run.resolve()
    try:
        for copied in (ROOT / "tools", ROOT / "assets"):
            if folder == copied or copied in folder.parents:
                raise ValueError("run directory must not be inside tools/assets")
        if a.cmd == "begin":
            if not a.label.strip():
                raise ValueError("label must not be blank")
            folder.mkdir(parents=True, exist_ok=False)
            state = make_initial(a.label, a.profile, stamp())
            atomic_json(folder / STATE, state)
            generate_reports(folder, state)
            print("requirements started:", folder)
            return 0
        with locked(folder) as state:
            if a.cmd == "options":
                confirm_options(state, a.map == "on", a.photo == "on")
            elif a.cmd == "stage":
                transition(state, a.name, stamp(), a.note)
            elif a.cmd == "parallel-start":
                parallel_start(state, a.name, a.stage, stamp())
            elif a.cmd == "parallel-end":
                parallel_end(state, a.name, stamp())
            elif a.cmd == "first-delivery":
                first_delivery(state, stamp(), a.note)
            elif a.cmd == "count":
                add_event(state, a.metric, a.value, a.evidence, stamp())
            elif a.cmd == "finish":
                finish(state, a.outcome, stamp(), a.note)
            elif a.cmd == "pipeline":
                return pipeline_attempt(folder, state, a.data, a.require_change, a.require_slow_walk)
            if a.cmd != "report":
                atomic_json(folder / STATE, state)
            result = generate_reports(folder, state)
            print("measurement:", result["status"], "active:", result["active_stage"],
                  "report:", folder / "workflow-report.json")
            return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("PERF ERROR:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
