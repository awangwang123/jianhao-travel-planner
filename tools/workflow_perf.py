# -*- coding: utf-8 -*-
"""Record one real roadbook workflow. Measurement only, never a quality gate override."""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import re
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
        review = folder / a["directory"] / "review.md"
        if a.get("review_error"):
            table.append("| | | | 未生成清单，请逐章复核 |")
        elif a["status"] == "mechanical_ok" and review.is_file():
            table.append("| | | | [复核清单](%s/review.md) |" % a["directory"])
    table += ["", "未测指标在 JSON 中为 null。只统计至最近闭合的主阶段边界，并行任务按该边界截取。",
              "原模型/人工核验及所有质量门闸照常；本报告不替代成品闸、视觉检查或证据卡。"]
    (folder / "workflow-report.md").write_text("\n".join(table) + "\n", encoding="utf-8")
    return r


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()



def task_rows(trip):
    """以业务编号串起各处引用。只生成分工清单，不推断两条记录描述同一地点。"""
    items = {}
    for table in ("tickets", "stays", "meals", "flights", "transports", "misc"):
        for item in trip.get(table) or []:
            key = item.get("id")
            if not isinstance(key, str) or not key.strip() or key in items:
                raise ValueError("先补齐或去重业务编号：" + str(key))
            items[key] = {"id": key, "table": table, "name": item.get("name", ""),
                          "uses": [], "days": []}

    def include(ref, place, day=None):
        if isinstance(ref, dict):
            ref = ref.get("ref")
        if not ref:
            return
        if not isinstance(ref, str) or ref not in items:
            raise ValueError("清单中找不到业务编号：" + str(ref))
        row = items[ref]
        if place not in row["uses"]:
            row["uses"].append(place)
        if day and day not in row["days"]:
            row["days"].append(day)

    for d in trip.get("days") or []:
        label = "第%s天" % d.get("day", "?")
        for slot in d.get("slots") or []:
            place = slot.get("id") or label
            include(slot.get("ref"), place, label)
            if isinstance(slot.get("t"), dict):
                include(slot["t"].get("tr_ref"), place, label)
        if isinstance(d.get("meals"), dict):
            for meal, ref in d["meals"].items():
                include(ref, label + meal, label)
        include(d.get("stay"), label + "住宿", label)
    for section, label in (("ticket_structured", "门票表"), ("drive_structured", "交通表")):
        table = (trip.get(section) or {}).get("table") or {}
        for i, ref in enumerate(table.get("_row_refs") or [], 1):
            include(ref, "%s第%d行" % (label, i))
    for i, expense in enumerate(trip.get("expenses") or [], 1):
        include(expense.get("ref"), "预算 " + str(expense.get("id") or i))
    return list(items.values())


def group_queries(requests, departure, today):
    """合并同一批中完全相同的待查任务，不读旧答案。缺字段和动态信息一律单列。"""
    if not isinstance(requests, list):
        raise ValueError("查询清单须为数组")
    try:
        distant = (date.fromisoformat(departure) - today).days > 7
    except (ValueError, TypeError):
        distant = False
    groups = {}
    conflicts = [(x.get("ref"), x.get("kind")) for x in requests
                 if isinstance(x, dict) and x.get("conflict", False) is not False]
    for i, row in enumerate(requests, 1):
        if not isinstance(row, dict) or not isinstance(row.get("query"), str) or not row["query"].strip():
            raise ValueError("第 %d 条须有查询内容 query" % i)
        key = ("separate", i)
        fields = ("query", "source", "visit_date", "travellers", "product", "kind")
        try:
            visit = date.fromisoformat(row.get("visit_date", ""))
            date_ok = distant and visit >= date.fromisoformat(departure)
        except (ValueError, TypeError):
            date_ok = False
        # 新增的限制字段也参与比较，避免误合套餐、渠道、语言或出发时段。
        if (date_ok and (row.get("ref"), row.get("kind")) not in conflicts
                and row.get("kind") in ("address", "ticket_terms", "facility")
                and row.get("stable") is True
                and all(isinstance(row.get(k), str) and row[k].strip() for k in fields)):
            key = ("same", json.dumps(row, sort_keys=True))
        groups.setdefault(key, []).append(i)
    return list(groups.values())


def md_text(value):
    return re.sub(r"[\[\]<>|*^\x60\\]", " ", " ".join(str(value).split()))[:150]


def evidence_tasks(work, groups, trip, session, started, now, evidence):
    """按本册、本轮、具体对象和精确条件找证据，不用相似名称命中。"""
    from urllib.parse import urlsplit
    if not isinstance(evidence, list) or any(not isinstance(e, dict) for e in evidence):
        raise ValueError("核查证据须为对象数组")
    if evidence and (not session.strip() or not started):
        raise ValueError("复用须指定同一次核查的 --session 及计时目录")
    items = {item["id"]: item for t in ("tickets","stays","meals","flights","transports","misc")
             for item in trip.get(t) or []}
    meta = trip.get("meta") or {}
    window = meta.get("date_window") or {}
    for i, req in enumerate(work, 1):
        if "ref" in req and req["ref"] not in items:
            raise ValueError("第 %d 条查询的业务编号不存在" % i)
    blocked = {(x.get("ref"), x.get("kind")) for x in work if x.get("conflict", False) is not False}
    queue = []
    for group in groups:
        req = work[group[0]-1]
        ref = req.get("ref")
        job = {"numbers": group, "ref": ref, "query": req["query"], "status": "pending"}
        queue.append(job)
        if not (ref and started and session.strip() and meta.get("destination") and window.get("end")
                and (ref,req.get("kind")) not in blocked and
                group_queries([req, req], window.get("start"), now.date()) == [[1,2]]):
            continue
        try:
            if date.fromisoformat(req["visit_date"]) > date.fromisoformat(window["end"]):
                continue
        except (ValueError,TypeError):
            continue
        # 只有指定原文网址才自动匹配，来源简称可以分组但须人工复查。
        url = req["source"]
        parts = urlsplit(url)
        if parts.scheme not in ("http","https") or not parts.hostname or parts.username or parts.password:
            continue
        scope = dict(session=session, opened=started, city=meta["destination"], period=window,
                     pax=meta.get("pax"), subject=items[ref], request=req)
        k = hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
        job["key"] = k
        job["url"] = url
        candidates = [e for e in evidence if e.get("key") == k]
        if len(candidates) != 1:
            continue
        e = candidates[0]
        if (e.get("url") != url or e.get("conflict") is not False or e.get("confirmed") is not True
                or not isinstance(e.get("finding"),str) or not e["finding"].strip()):
            continue
        try:
            seen = datetime.fromisoformat(e["checked_at"].replace("Z","+00:00"))
            age = (now - seen).total_seconds()
            if not (0 <= age < 86400 and seen.timestamp() >= started["wall_ns"]/1e9):
                continue
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError, OSError):
            continue
        job.update(status="reuse", finding=e["finding"], checked_at=e["checked_at"])
    return queue


def research_plan(folder, data, requests=None, evidence=None, session="", started=None):
    # 防止把当前输入或查询清单用生成结果覆盖。
    for path in (folder / "research-plan.json", folder / "research-plan.md"):
        if path.is_symlink() or (path.exists() and any(p and path.samefile(p) for p in (data, requests, evidence))):
            raise ValueError("核查清单须与原始输入分开存放")
    payload = data.read_bytes()
    trip = json.loads(payload)
    rows = task_rows(trip)
    raw = requests.read_bytes() if requests else None
    work = json.loads(raw) if requests else []
    departure = ((trip.get("meta") or {}).get("date_window") or {}).get("start")
    groups = group_queries(work, departure, date.today())
    proof = evidence.read_bytes() if evidence else None
    queue = evidence_tasks(work, groups, trip, session, started, datetime.now().astimezone(),
                           json.loads(proof) if evidence else [])
    pending = [job["numbers"][0] for job in queue if job["status"] == "pending"]
    plan = {"jobs": queue, "pending": pending, "reused": len(queue) - len(pending),
            "evidence_sha256": hashlib.sha256(proof).hexdigest() if evidence else None,
            "records": rows, "requests": len(work), "groups": groups, "input_sha256": hashlib.sha256(payload).hexdigest(),
            "requests_sha256": hashlib.sha256(raw).hexdigest() if requests else None}
    text = ["# 本批核查分工", "", "这里只列待查任务。每个编号指定一名核验者，各使用处共用查证记录。"
            "同一地点的不同日期、时段、人群、票种和渠道分别核实。交叉验证、实时核查及逐张验图照常。",
            "", "| 编号 | 对象 | 使用位置 |", "|---|---|---|"]
    for row in rows:
        text.append("| %s | %s | %s |" % (md_text(row["id"]), md_text(row["name"]),
                    "、".join(map(md_text, row["uses"])) or "未找到结构化引用，人工核对"))
    if work:
        text.extend(["", "## 查询顺序", "", "本批 %d 条待查请求，分为 %d 组。按原清单序号执行，不计为已发出的查询。" %
                     (len(work), len(groups))])
        text.append("可引用本轮证据 %d 组，待查 %d 组。不得据此推定事实无误或记录查询次数。" %
                    (plan["reused"],len(pending)))
        for job in queue:
            group = job["numbers"]
            first = work[group[0] - 1]
            if job["status"] == "reuse":
                text.append("- 第 %s 条　%s　沿用本轮已核证据　%s　%s　%s" % (
                    "、".join(map(str,group)),md_text(job["ref"]),md_text(job["finding"]),
                    md_text(job["url"]),md_text(job["checked_at"])))
                continue
            text.append("- 第 %s 条　%s　%s" % ("、".join(map(str, group)), md_text(first["query"]),
                                              md_text(first.get("source", ""))))
    atomic_json(folder / "research-plan.json", plan)
    (folder / "research-plan.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    print("核查对象", len(rows), "查询请求", len(work), "本批分组", len(groups))


def sections(html):
    """按本引擎的顶层 section 比对原文，图片、图注和 SVG 同时参与。"""
    markers = list(re.finditer(r'<section id="([a-z0-9]+)"', html))
    if not markers or len(set(m[1] for m in markers)) != len(markers):
        raise ValueError("章节缺失或不唯一，须整页核对")
    bounds = [m.start() for m in markers] + [html.rfind("</section>") + len("</section>")]
    if bounds[-1] <= markers[-1].start():
        raise ValueError("末章不完整")
    out = {m[1]: html[bounds[i]:bounds[i+1]] for i, m in enumerate(markers)}
    out["_frame"] = (html[:bounds[0]], html[bounds[-1]:], list(out))
    return out


def review_delta(old, new):
    left, right = sections(old), sections(new)
    return [k for k in dict.fromkeys([*left, *right]) if left.get(k) != right.get(k)]


def page_changes(before, after):
    """从最终网页提取具体时间和金额。整章比较独立执行，细目不能代替全章复核。"""
    from html import unescape
    from budget_integrity import BudgetTotals

    def slots(html):
        pattern = (r'data-slot-id="(d\d+s\d+)"[^>]*>\s*<div class="slot-time">([^<]*)</div>'
                   r'\s*<div class="slot-body">')
        found = {}
        for m in re.finditer(pattern, html):
            snippet = html[m.end():m.end()+250]
            snippet = md_text(unescape(re.sub(r"<[^>]*>", " ", snippet)))
            snippet = re.split(r"(?<=[。！？])|(?<=\.)\s", snippet, 1)[0]
            if len(snippet) > 60:
                snippet = (snippet[:60].rsplit(" ", 1)[0] or snippet[:60]) + "…"
            found[m[1]] = (md_text(unescape(m[2])), snippet)
        return found

    left, right = slots(before), slots(after)
    details = []
    for sid in dict.fromkeys([*left, *right]):
        a, b = left.get(sid), right.get(sid)
        if not a or not b or a[0] != b[0]:
            details.append("%s　%s → %s　%s" % (sid, a[0] if a else "新增", b[0] if b else "已移除",
                                                   (b or a)[1]))
    def budget(html):
        parser = BudgetTotals()
        parser.feed(html)
        parser.close()
        return [" ".join(card) for card in parser.cards[:2]]
    for label, old, new in zip(("合计", "人均"), budget(before), budget(after)):
        if old != new:
            details.append("%s　%s → %s" % (label, md_text(old), md_text(new)))
    return ["- " + item for item in details]


def review_page(folder, state, attempt, row):
    """与同册最近一次通过的实际网页对照。缺失或被改写的基线不得用于缩小复核范围。"""
    html = attempt / "book.html"
    row["html_sha256"] = sha(html)
    last = next((x for x in reversed(state["attempts"][:-1]) if x["status"] == "mechanical_ok"), None)
    labels = {"overview": "总览", "drive": "交通", "ticket": "门票", "cost": "预算",
              "stay": "住宿", "tips": "提示", "boost": "备选", "eat": "美食", "gift": "特产",
              "sos": "应急", "_frame": "页面结构、导航或页脚"}
    current = html.read_text(encoding="utf-8")
    previous = None
    if last and last.get("html_sha256"):
        candidate = folder / "attempts" / ("%03d" % last["number"]) / "book.html"
        if candidate.is_file() and not candidate.is_symlink() and candidate.resolve().is_relative_to(folder):
            raw = candidate.read_bytes()
            if hashlib.sha256(raw).hexdigest() == last["html_sha256"]:
                previous = raw.decode("utf-8").replace("\r\n", "\n")
    delta = review_delta(previous, current) if previous is not None else list(sections(current))
    row["review_from"] = last["number"] if previous is not None else None
    row["changed_sections"] = delta if previous is not None else None

    def name(k):
        if re.fullmatch(r"day[0-9]+", k):
            return "第 %s 天" % k[3:]
        return labels.get(k, k)

    def link(k):
        return "[%s](book.html#%s)" % (name(k), k) if k != "_frame" else name(k)

    live = sections(current)
    text = ["# 本次改稿复核", "", "[打开整册](book.html) · [检查摘要](book.html.交付摘要.md)", ""]
    if previous is None:
        text.append("无可验证的上版网页，逐章复核。")
    else:
        text.append("与[第 %d 次合格网页](../%03d/book.html)按章节内容对比。" %
                    (last["number"], last["number"]))
    text += ["", "优先查看　" + (" · ".join(link(k) if k in live else name(k) + "（已删除）"
                                     for k in delta) or "两次网页内容一致，无变化章节。")]
    if previous is not None:
        changes = page_changes(previous, current)
        if changes:
            text.extend(["", "### 时段和金额变化", "", *changes, ""])
    if any(k.startswith("day") or k == "drive" for k in delta):
        text.append("- 核对当天交通、用餐、机位、寄存取回、地图与乘车余量。")
    if "cost" in delta or "ticket" in delta:
        text.append("- 复算门票与人数，核对总览、提示、计入范围及换算。")
    text.extend(["", "数据对照　" + ("已传入改稿前数据" if row.get("previous_sha256") else
                                      "本次未传入原稿，网页比较不能替代数据联动检查。")])
    for width, label in ((390, "手机"), (1280, "桌面")):
        if (attempt / "review" / ("%d.png" % width)).is_file():
            text.append("- [%s首页截图](review/%d.png)" % (label, width))
    text += ["", "章节变化只用于排序，完整事实核验、交付证据和人工终审仍须执行。此页仅供制作方使用。"]
    (attempt / "review.md").write_text("\n".join(text) + "\n", encoding="utf-8")


def pipeline_attempt(folder, state, data, revision, slow, previous=None):
    if active(state)["stage"] != "mechanical":
        raise ValueError("switch to mechanical before launching pipeline")
    data = data.resolve()
    old_raw = None
    if previous is not None:
        if data.samefile(previous):
            raise ValueError("原稿与改稿必须为两份不同的文件")
        old_raw = previous.read_bytes()
        if not isinstance(json.loads(old_raw), dict):
            raise ValueError("原稿应为 JSON 对象")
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
           str(html), "--visual", "--review", "--timings-json", str(timing)]
    if old_raw is not None:
        old_input = inp_dir / "previous.json"
        old_input.write_bytes(old_raw)
        cmd.extend(["--previous", str(old_input)])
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
    if old_raw is not None:
        row["previous_sha256"] = hashlib.sha256(old_raw).hexdigest()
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
        if row["status"] == "mechanical_ok":
            try:
                review_page(folder, state, attempt, row)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                row["review_error"] = str(exc)
                print("改稿清单生成失败，须查看整册：", exc)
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
    x = sub("research-plan")
    x.add_argument("data", type=Path)
    x.add_argument("--requests", type=Path)
    x.add_argument("--session", default="", help="本次核查的会话代号。另一次会话须换新代号")
    x.add_argument("--verified", type=Path, help="本次人工核准证据文件，不传时不复用")
    x = sub("pipeline")
    x.add_argument("--previous", type=Path, action="append")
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
                if a.previous and len(a.previous) > 1:
                    raise ValueError("只允许一份 --previous 原稿")
                return pipeline_attempt(folder, state, a.data, a.require_change, a.require_slow_walk,
                                        a.previous[0] if a.previous else None)
            elif a.cmd == "research-plan":
                active(state)
                research_plan(folder, a.data, a.requests, a.verified, a.session, state["opened"])
                return 0
            if a.cmd != "report":
                atomic_json(folder / STATE, state)
            result = generate_reports(folder, state)
            print("measurement:", result["status"], "active:", result["active_stage"],
                  "report:", folder / "workflow-report.json")
            return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print("PERF ERROR:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
