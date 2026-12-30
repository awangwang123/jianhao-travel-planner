# -*- coding: utf-8 -*-
"""pipeline.py —— v1.2 统一制作入口（任务书④：整合制作入口+自动计时，替代每册临时写脚本）
用法:
  py tools/pipeline.py full <trip_data.json> <输出.html> [--visual] [--previous <旧数据.json>] [--require-change] [--require-slow-walk] [--timings-json <新文件.json>]
      全链: validate → route_map(有 map_spec 且 map:true 时出图回写数据) → gen → apply_routes(有 routes 时)
            → consistency 版式闸 → checklist（全部通过才替换目标网页）
      自动计时（本次记录落 timer_records.jsonl），各环节失败即停并报环节名
      v1.20 三批（11-05 复核）：地图工具接入正式入口——改行程后同一入口重跑，地图随数据同步，
      不再允许「手动跑 route_map 把结果算作入口完成」；审计失败(孤儿时刻/出界)即停链。
  py tools/pipeline.py check <成品.html>            # 只跑 checklist
  py tools/pipeline.py validate <trip_data.json> [--previous <旧数据.json>]    # 只跑数据闸
  py tools/pipeline.py outline <trip_data.json> [--previous <旧数据.json>]     # 先查联动再试算
各环节输出原文直通（失败原文可直接贴给用户）。"""
import io
import json
import os
import re
import subprocess
import sys
import time
import tempfile

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(step, cmd, must_fail_keywords=(), delete_on_fail=None, timing=None, step_id=None):
    t0 = time.perf_counter()
    # 子进程的管道编码与下方解码一致，不受 Windows 默认代码页影响。
    r = subprocess.run(cmd, capture_output=True, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    dur = time.perf_counter() - t0
    out = (r.stdout or b"").decode("utf-8", errors="replace") + (r.stderr or b"").decode("utf-8", errors="replace")
    if timing is not None:
        status = "failed" if r.returncode else "ok"
        if status == "ok" and step_id in ("change", "slow_walk") and "[SKIP]" in out:
            status = "not_applicable"
        rec = {"step": step_id, "label": step, "seconds": dur,
               "status": status, "returncode": r.returncode}
        if step_id == "map":
            hits = [(int(h), int(n)) for h, n in re.findall(r"缓存命中 (\d+)/(\d+)", out)]
            if hits:
                rec["cache_hits"] = sum(h for h, _ in hits)
                rec["cache_tiles"] = sum(n for _, n in hits)
                rec["map_count"] = len(hits)
            calls = re.findall(r"本图联网尝试 (\d+) 次（含重试 (\d+) 次），读完响应 (\d+) 次", out)
            if calls:
                for key, values in zip(("network_calls", "retries", "responses_read"), zip(*calls)):
                    rec[key] = sum(map(int, values))
        if step_id == "checklist":
            m = re.search(r"结果: (\d+) 项 \| FAIL (\d+) \| WARN (\d+) \| SKIP (\d+)", out)
            if m:
                rec["checklist"] = dict(zip(("items", "fail", "warn", "skip"), map(int, m.groups())))
                skips = re.findall(r"\[SKIP\] ([^|\n]+) \| ([^\n]+)", out)
                # 图渲染只有在浏览器确认主动关闭且无残留时才标为不适用。缺浏览器或未跑视觉仍算漏检。
                config = ("图像选项", "动线图出界", "导览图真底图", "配图对称律")
                rec["checklist"]["config_skips"] = [
                    name.strip() for name, detail in skips
                    if ("配置声明" in detail and name.strip() in config)
                    or (name.strip() == "图渲染" and detail.strip() == "不适用（本册关闭照片且无照片残留）")
                ]
                rec["checklist"]["unverified_skip"] = max(
                    0, rec["checklist"]["skip"] - len(rec["checklist"]["config_skips"]))
                rec["checklist"]["skip_details"] = [name.strip() + " | " + detail for name, detail in skips]
        timing.append(rec)
    lines = out.strip().splitlines()
    tail_lines = lines[-12:]
    # 长预算摘要可能把前面的错误挤掉。保留前八条诊断及其紧随的修正提示。
    earlier = lines[:-12]
    diagnostics = []
    for i, line in enumerate(earlier):
        if (r.returncode and "[FAIL]" in line) or re.search(r"\[WARN\] V(?:29|33|34) ", line):
            block = line
            if i + 1 < len(earlier) and "修哪:" in earlier[i + 1]:
                block += "\n" + earlier[i + 1]
            diagnostics.append(block)
    tail = "\n".join(diagnostics[:8] + tail_lines) or "(无输出)"
    print("── [%s] %s （%.3fs）" % ("OK" if r.returncode == 0 else "FAIL", step, dur))
    print(tail)
    if r.returncode != 0:
        if delete_on_fail and os.path.exists(delete_on_fail):
            os.remove(delete_on_fail)
            print("已删除未过闸的输出: %s（避免漂掉的 HTML 留在盘上）" % delete_on_fail)
        print("⛔ 环节失败: %s（exit %d）——全链停止" % (step, r.returncode))
        sys.exit(1)
    return out, dur


def gate_check():
    """v128（M9C R5 实证）：入口自检——基准骨架可读是渲染/成品闸的共同依赖。
    解包没走正门（Windows 自带解压/unzip）会损坏 assets 中文文件名 → 到渲染环节才 FileNotFoundError
    白烧一轮。开跑即拦并指回 setup_pack.py 正门。"""
    base = os.path.join(HERE, "..", "assets", "路书_基准骨架.html")
    if not os.path.exists(base):
        print("⛔ 基准骨架缺失: assets/路书_基准骨架.html")
        print("   常见原因 = 解包没用正门（Windows 自带解压/unzip 损坏中文文件名）。")
        print("   修法: py tools/setup_pack.py <包.zip> --sha256 <发布页值>（勿用其他解压方式）")
        sys.exit(1)


def write_summary(out_html, data, steps, checklist_out, wall, rows):
    """v128（交付文档自动汇总）：full 成功后自动写交付摘要——环节耗时/成品闸结果/产物清单/本次计时。
    制作侧 TESTLOG 引用它+只补解释，不再手写长篇战果报告。"""
    lines = ["# 交付摘要（pipeline 自动生成 %s）" % time.strftime("%Y-%m-%d %H:%M:%S"), ""]
    lines.append("## 一、全链环节耗时（自动计时）")
    lines.append("| 环节 | 耗时 |")
    lines.append("|---|---|")
    total = 0.0
    for name, dur in steps:
        if isinstance(dur, str):
            # v1.20 图像选项跳过步（配置声明）——无耗时，不计入合计
            lines.append("| %s | %s |" % (name, dur))
            continue
        lines.append("| %s | %.3fs |" % (name, dur))
        total += dur
    lines.append("| 各环节用时之和 | %.3fs |" % total)
    lines.append("| **本次生成实际经过** | **%.3fs** |" % wall)
    lines.append("\n实际经过含环节间开销。两行不可相加，均不含生成前的资料核查和生成后的人工验收。")
    lines.append("")
    lines.append("## 二、成品闸结果（checklist 尾部原文）")
    for ln in checklist_out.strip().splitlines():
        if "结果" in ln or "[SKIP]" in ln or "[WARN]" in ln or ("FAIL" in ln and "WARN" in ln):
            lines.append("    " + ln.strip())
    lines.append("")
    lines.append("## 三、产物清单")
    lines.append("| 文件 | 字节 |")
    lines.append("|---|---|")
    for p in [data, out_html]:
        if os.path.exists(p):
            lines.append("| %s | %d |" % (os.path.basename(p), os.path.getsize(p)))
    ddir = os.path.dirname(os.path.abspath(data))
    for sub in ("maps", "images"):
        sd = os.path.join(ddir, sub)
        if os.path.isdir(sd):
            for f in sorted(os.listdir(sd)):
                fp = os.path.join(sd, f)
                if os.path.isfile(fp) and not f.endswith(".json"):
                    lines.append("| %s/%s | %d |" % (sub, f, os.path.getsize(fp)))
    lines.append("")
    lines.append("## 四、本次计时记录")
    if not rows:
        lines.append("计时日志未能完整保存。请查看本次警告，不能作为整册耗时依据。")
    for r in rows:
        if r.get("type") == "stage":
            lines.append("- stage %s　%s（止于 %s）" % (r["stage"], r["human"], r["end"]))
        else:
            lines.append("- %s　%s（%s → %s，%s）" % (
                r["tag"], r["human"], r["start"], r["end"], r["outcome"]))
    lines.append("")
    lines.append("> 本摘要由 pipeline.py 自动汇总（交付文档自动汇总口径：机器数据机器出，"
                 "人只补解释）——TESTLOG 引用本文件+补人工解释（人工复核四项结论/绕行记录/口径声明），不重复上表数据。")
    sp = out_html + ".交付摘要.md"
    io.open(sp, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("📄 交付摘要已写: %s" % sp)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    mode = sys.argv[1]
    gate_check()  # v128：入口自检——解包损坏开跑即拦
    if mode == "validate":
        run("数据校验", [PY, os.path.join(HERE, "validate_trip_data.py")] + sys.argv[2:])
        return
    if mode == "check":
        args = [PY, os.path.join(HERE, "checklist.py"), sys.argv[2]] + (["--visual"] if "--visual" in sys.argv else [])
        run("成品闸 checklist", args)
        return
    if mode != "full" or len(sys.argv) < 4:
        print(__doc__)
        sys.exit(2)
    data, out_html = sys.argv[2], sys.argv[3]
    from itinerary_change import previous_path
    try:
        previous = previous_path(sys.argv[4:], data, out_html, out_html + ".交付摘要.md")
        if os.path.realpath(data) in (os.path.realpath(out_html), os.path.realpath(out_html + ".交付摘要.md")):
            raise ValueError("数据文件与输出文件须分开")
    except (ValueError, OSError) as exc:
        print("[FAIL] V34", exc)
        sys.exit(2)
    previous_args = ["--previous", previous] if previous else []
    import timer as timer_mod
    timing_path = None
    if "--timings-json" in sys.argv[4:]:
        ix = sys.argv.index("--timings-json", 4)
        if ix + 1 >= len(sys.argv) or sys.argv[ix + 1].startswith("--"):
            print("--timings-json requires a path")
            sys.exit(2)
        timing_path = sys.argv[ix + 1]
        # Never let instrumentation overwrite the source or product.
        reserved = [data, out_html, out_html + ".交付摘要.md",
                    timer_mod.LOG_FILE, timer_mod.TS_FILE, os.path.join(HERE, "timer_records.jsonl"),
                    os.path.join(HERE, ".timer_state.json")]
        if os.path.exists(timing_path) or any(os.path.normcase(os.path.realpath(timing_path)) == os.path.normcase(os.path.realpath(p))
                                              for p in reserved):
            print("--timings-json requires a fresh output path")
            sys.exit(2)
    timings = []
    start_epoch = time.time()
    gates_start = time.perf_counter()

    def full_run(step_id, label, args, **kwargs):
        return run(label, args, timing=timings, step_id=step_id, **kwargs)

    revision_args = ["--require-change"] if "--require-change" in sys.argv[4:] else []
    slow_args = ["--require-slow-walk"] if "--require-slow-walk" in sys.argv[4:] else []
    tag = os.path.basename(out_html).rsplit(".", 1)[0]
    rec_tag = "full:" + tag
    print("▶ 全链开工: %s → %s" % (os.path.basename(data), out_html))
    outcome = "OK"
    steps = []
    budget_tmp = tempfile.TemporaryDirectory(prefix="roadbook-budget-")
    budget_file = os.path.join(budget_tmp.name, "ledger.json")
    try:
        _, d1 = full_run("validate", "① 数据闸", [PY, os.path.join(HERE, "validate_trip_data.py"), data,
                                  "--strict-budget", "--budget-out", budget_file] + revision_args + slow_args + previous_args)
        steps.append(("数据闸", d1))
        # v1.20 图像选项（schema §5d）：map:false 跳过地图生成步（配置声明，非偷跑——
        # 数据闸 V27 已拦「声明关图却带 map_spec」矛盾），渲染出的成品无导览图，
        # 成品闸按 gen 注入的 image-options 标记记「不适用」。
        import json as _j
        _io = _j.load(open(data, encoding="utf-8")).get("image_options") or {}
        if _io.get("map", True):
            _, d2 = full_run("map", "② 地图生成 route_map", [PY, os.path.join(HERE, "route_map.py"), data])
            steps.append(("地图 route_map", d2))
        else:
            steps.append(("地图 route_map", "跳过（配置声明 map:false）"))
            timings.append({"step": "map", "label": "② 地图生成 route_map",
                            "seconds": None, "status": "config_skipped", "returncode": None})
            print("⏭ ② 地图生成跳过——image_options.map=false（配置声明）")
        # 在成品同一磁盘隔离渲染。所有检查通过后才替换，失败时保留既有路书和摘要。
        with tempfile.TemporaryDirectory(prefix=".roadbook-", dir=os.path.dirname(os.path.abspath(out_html))) as work:
            staged = os.path.join(work, os.path.basename(out_html))
            _, d3 = full_run("render", "③ 渲染 gen", [PY, os.path.join(HERE, "gen_roadbook.py"), data, staged])
            steps.append(("渲染 gen", d3))
            routes_info, d4 = full_run("routes", "④ 旧路线注入(兼容)", [PY, os.path.join(HERE, "apply_routes.py"), data, staged])
            steps.append(("路线注入", d4))
            applied = "applied" in routes_info
            base = os.path.join(HERE, "..", "assets", "路书_基准骨架.html")
            _io2 = _j.load(open(data, encoding="utf-8")).get("image_options") or {}
            _cargs = [PY, os.path.join(HERE, "consistency.py"), staged, "--base", base]
            if not _io2.get("photo", True):
                _cargs.append("--photo-off")
            _, d_consistency = full_run("consistency", "④ 版式闸 consistency", _cargs, delete_on_fail=staged)
            steps.append(("版式闸 consistency", d_consistency))
            _, d_budget = full_run("budget", "⑤ 预算对账", [PY, os.path.join(HERE, "budget_integrity.py"),
                                             budget_file, staged, data], delete_on_fail=staged)
            steps.append(("预算对账", d_budget))
            change_out, d_change = full_run("change", "⑤ 换点复核", [PY, os.path.join(HERE, "itinerary_change.py"),
                                                       data, staged] + revision_args, delete_on_fail=staged)
            steps.append(("换点复核（未声明换点）" if "[SKIP]" in change_out else "换点复核", d_change))
            slow_out, d_slow = full_run("slow_walk", "⑤ 慢行核实", [PY, os.path.join(HERE, "slow_walk.py"),
                                                     data, staged] + slow_args, delete_on_fail=staged)
            steps.append(("慢行核实（未声明慢行）" if "[SKIP]" in slow_out else "慢行核实", d_slow))
            vis = ["--visual"] if "--visual" in sys.argv else []
            if vis and "--review" in sys.argv[4:]:
                vis.append("--review")
            ck_out, d6 = full_run("checklist", "⑥ 成品闸", [PY, os.path.join(HERE, "checklist.py"), staged] + vis)
            steps.append(("成品闸", d6))
            os.replace(staged, out_html)
    except (SystemExit, Exception, KeyboardInterrupt):
        outcome = "FAILED"
        raise
    finally:
        wall = time.perf_counter() - gates_start
        budget_tmp.cleanup()
        try:
            rows = timer_mod.record_run(rec_tag, start_epoch, wall, outcome, data, out_html)
        except Exception as exc:
            rows = []
            print("[WARN] 计时日志未能完整保存，质量检查结果保留。%s" % exc, file=sys.stderr)
        if timing_path:
            try:
                with io.open(timing_path, "x", encoding="utf-8") as fh:
                    json.dump({"schema": 1, "outcome": outcome, "steps": timings,
                               "gates_wall_seconds": wall}, fh, ensure_ascii=False, indent=2)
                    fh.write("\n")
            except (OSError, ValueError) as exc:
                print("[WARN] 未能保存指定计时报告，当前测量不完整。%s" % exc, file=sys.stderr)
                if outcome == "OK":
                    sys.exit(2)
    write_summary(out_html, data, steps, ck_out, wall, rows)
    path_report = "地图步骤已执行" if _io.get("map", True) else "地图按配置关闭"
    path_report += "，已注入旧路线" if applied else "，未注入旧路线"
    print("⏱ 本链耗时 %.3fs ｜ %s" % (wall, path_report))


def cmd_new(args):
    """v1.19: 从 template_trip_data.json 实例化骨架——普通制作只填值，不读源码"""
    import json as _json
    import datetime
    gate_check()  # v128：骨架/渲染依赖基准骨架，解包损坏第一入口即拦
    tpl = os.path.join(HERE, "..", "template_trip_data.json")
    data = _json.load(io.open(tpl, encoding="utf-8"))
    start = datetime.date.fromisoformat(args.start)
    days = data["days"][:args.days]
    need = args.days - len(days)
    for i in range(max(0, need)):
        last = data["days"][-1]
        days.append(dict(last, day=len(days) + 1))
    data["days"] = days
    english = getattr(args, "lang", "zh") == "en"
    data["meta"]["lang"] = "en" if english else "zh"
    wd = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun") if english else "一二三四五六日"
    for i, day in enumerate(data["days"]):
        dt = start + datetime.timedelta(days=i)
        day["date"] = dt.strftime("%m-%d")
        day["weekday"] = wd[dt.weekday()]
    data["meta"]["title"] = "%s %d 天 · 朋友版" % (args.dest, args.days)
    if english:
        data["meta"]["title"] = "%s · %d %s" % (args.dest, args.days, "day" if args.days == 1 else "days")
        print("English controls and budget selected. Replace the sample itinerary, labels and notes in English.")
    data["meta"]["destination"] = args.dest
    data["meta"]["date_window"] = {"start": start.isoformat(),
                                   "end": (start + datetime.timedelta(days=args.days - 1)).isoformat()}
    # v128（洁净室验收抓的 new 缺口）：窗口平移后示例票的绑定日同步——否则新骨架开跑即 V22 FAIL
    # （模板示例票默认 D2 使用：applicability.date=窗口第 2 天；单日窗口兜底=D1）
    last_day = start + datetime.timedelta(days=args.days - 1)
    use_day = start + datetime.timedelta(days=1)
    if use_day > last_day:
        use_day = start
    for tk in data.get("tickets", []):
        ap = tk.get("applicability")
        if isinstance(ap, dict) and ap.get("date"):
            ap["date"] = use_day.strftime("%m-%d")
    out = os.path.join(args.dir, "trip_data.json")
    os.makedirs(args.dir, exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(_json.dumps(data, ensure_ascii=False, indent=1))
    print("skeleton written:", out)
    print("next: edit it (fields -> schema.md speed table), then: pipeline.py outline %s" % out)


def cmd_outline(args):
    """v1.19: 简表前置检查点——30 秒出时刻轴+费用速算+预警，过了再配图扩写"""
    import re
    import json as _json
    data = _json.load(io.open(args.data, encoding="utf-8"))
    from pricing import format_budget_range
    from validate_trip_data import V, budget_calc, check_budget_qty_semantics, check_connections, check_revision
    from fact import resolve_slot_t, fact_display
    v = V()
    check_connections(data, v)
    check_revision(data, v, getattr(args, "flags", []), args.data)
    if data.get("tickets") and (data.get("meta") or {}).get("date_window"):
        from validate_trip_data import ticket_date_binding_check
        ticket_date_binding_check(data, v)
    if data.get("tickets") and "expenses" in data:
        from validate_trip_data import biz_cost_check
        biz_cost_check(data, v)
        from budget_integrity import ticket_budget_issues
        for where, issue in ticket_budget_issues(data):
            v.fail("V28", where, issue)
    if v.fails:
        sys.exit(1)
    notices = v.warns
    index = {r["id"]: r for table in ("transports", "flights") for r in data.get(table) or [] if r.get("id")}
    warns = []
    print("========== 行程简表 ==========")
    for day in data["days"]:
        print("D%s %s %s · %s" % (day["day"], day.get("date", ""), day.get("weekday", ""), day.get("theme", "")))
        prev = None
        for s in day["slots"]:
            try:
                t = resolve_slot_t(s.get("t"), index, s.get("id") or "slot")
                if isinstance(t, dict):
                    t = fact_display(t)
                t = t or "?"
            except ValueError as exc:
                print("[FAIL] V20", exc)
                sys.exit(1)
            if prev and t < prev:
                warns.append("D%s 时刻倒退: %s 在 %s 之后" % (day["day"], t, prev))
            prev = t
            txt = re.sub(r"<[^>]+>", "", s.get("text", ""))[:38]
            print("  %s %-9s %s" % (t, s.get("type", ""), txt))
    print("========== 费用速算（主选，不含自选） ==========")
    if check_budget_qty_semantics(data, v):
        print("无法给出费用合计，请先修正上方 V29 提示的每人计费次数。")
        sys.exit(1)
    if v.warns > notices:
        warns.append("每人计费次数有待确认项，请核对上方 V29 提示。")
    budget = budget_calc(data, v)
    pax = data.get("meta", {}).get("pax") or {}
    n = (pax.get("adults") or 0) + (pax.get("children") or 0)
    if v.fails or n < 1:
        print("无法给出费用合计：请确认人数与费用明细/汇率。")
        sys.exit(1)
    lo, hi = budget["total"]
    print("合计: %s %s（%d 人）｜人均 %s"
          % (format_budget_range(lo, hi), budget["quote"], n, format_budget_range(lo / n, hi / n)))
    if budget["pending_items"]:
        warns.append("%d 项费用待核，未计入合计" % len(budget["pending_items"]))
    print("========== 预警 ==========")
    if not warns:
        print("（无）")
    else:
        for w in warns:
            print("⚠ " + w)
    print("提醒: 过了这关再配图扩写；配图后跑 full --visual")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "new":
        ap = __import__("argparse")
        p = ap.ArgumentParser()
        p.add_argument("dest")
        p.add_argument("--days", type=int, default=3)
        p.add_argument("--start", required=True, help="首日日期 YYYY-MM-DD")
        p.add_argument("--lang", choices=("zh", "en"), default="zh", help="路书界面与预算语言，正文由作者填写")
        p.add_argument("--dir", default="pkg_work")
        a = p.parse_args(sys.argv[2:])
        cmd_new(a)
    elif len(sys.argv) >= 2 and sys.argv[1] == "outline":
        cmd_outline(type("A", (), {"data": sys.argv[2], "flags": sys.argv[3:]})())
    else:
        main()
