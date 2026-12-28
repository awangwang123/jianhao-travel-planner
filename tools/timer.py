# -*- coding: utf-8 -*-
"""简易计时。整册并行及多轮返工请用 workflow_perf.py，每册单独一个 run。
timer.py start 标签 | end 标签 | stage 阶段 | finish | list | report [--out 路径]
在安装根目录保留旧日志位置。在其他目录启动，日志留在当地 .roadbook-timer。
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
LOCAL = HERE if Path.cwd().resolve() == HERE.parent or Path.cwd().resolve() == HERE else Path.cwd() / ".roadbook-timer"
TS_FILE = LOCAL / ".timer_state.json"
LOG_FILE = LOCAL / "timer_records.jsonl"


def stamp(epoch):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(epoch))


def _load():
    if not TS_FILE.exists():
        return {}
    state = json.loads(TS_FILE.read_text(encoding="utf-8-sig"))
    if not isinstance(state, dict):
        raise ValueError("计时状态格式异常，已保留原文件")
    return state


def _save(state):
    LOCAL.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=LOCAL, encoding="utf-8", delete=False) as fh:
        tmp = Path(fh.name)
        json.dump(state, fh, ensure_ascii=False, indent=2)
    try:
        os.replace(tmp, TS_FILE)
    finally:
        tmp.unlink(missing_ok=True)


def _append(row):
    payload = json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    LOCAL.mkdir(exist_ok=True)
    with LOG_FILE.open("a+b") as out:
        # 旧日志可能恰好在换行前结束，也可能只剩半条。原字节留给读取器判断。
        if out.seek(0, os.SEEK_END):
            out.seek(-1, os.SEEK_END)
            if out.read(1) != b"\n":
                payload = b"\n" + payload
        out.write(payload)


def read_rows():
    if not LOG_FILE.is_file():
        return
    with LOG_FILE.open("rb") as src:
        for number, raw in enumerate(src, 1):
            try:
                item = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(item, dict):
                    raise ValueError()
                key = "stage" if item.get("type") == "stage" else "tag"
                if not all(isinstance(item.get(k), str) and item[k] for k in (key, "end", "human")):
                    raise ValueError()
                if "seconds" in item and (not math.isfinite(item["seconds"]) or item["seconds"] < 0):
                    raise ValueError()
            except (ValueError, TypeError, OverflowError):
                print("计时日志第 %d 行损坏，已隔离该条，汇总可能不完整" % number, file=sys.stderr)
                continue
            yield item


def _row(start, seconds, **extra):
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("计时区间不合法，请核对系统时间")
    return dict(start=stamp(start), end=stamp(start + seconds), seconds=round(seconds, 6),
                human="%.3fs" % seconds, **extra)


def start_timer(tag):
    state = _load()
    if not tag.strip() or tag == "_stage" or tag in state:
        raise ValueError("标签为空、保留或已经开始，请先结束上一项")
    epoch = time.time()
    state[tag] = {"start_str": stamp(epoch), "start_epoch": epoch}
    _save(state)
    return epoch


def end_timer(tag, outcome="OK"):
    state = _load()
    if tag not in state or tag == "_stage":
        raise ValueError("找不到该标签的开始时间，未写入估算值")
    start = state.pop(tag)["start_epoch"]
    row = _row(start, time.time() - start, tag=tag, outcome=outcome)
    _append(row)
    _save(state)
    return row["human"]


def switch_stage(name=None):
    state = _load()
    prev = state.pop("_stage", None)
    if not prev and name is None:
        raise ValueError("没有待结束阶段")
    now = time.time()
    scope = (prev or {}).get("scope") or uuid.uuid4().hex
    if prev:
        start = prev["epoch"]
        _append(_row(start, now - start, type="stage", stage=prev["name"], scope=scope))
    if name:
        state["_stage"] = dict(name=name, epoch=now, start_str=stamp(now), scope=scope,
                               book=(prev or {}).get("book"))
    _save(state)


def record_run(tag, start, seconds, outcome, data, output):
    """进程单独持有本次起点。同名并发不共享 start/end 状态。"""
    key = "\0".join(os.path.normcase(os.path.realpath(x)) for x in (data, output))
    book = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    row = _row(start, seconds, tag=tag, outcome=outcome, book=book, run=uuid.uuid4().hex)
    _append(row)
    state = _load()
    active = state.get("_stage") or {}
    stages = []
    if active.get("scope") and active.get("book") in (None, book):
        if not active.get("book"):
            active["book"] = book
            _save(state)
        stages = [x for x in read_rows() if x.get("type") == "stage" and x.get("scope") == active["scope"]]
    return stages + [row]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cmd", choices=["start", "end", "stage", "finish", "list", "listall", "report"])
    cli.add_argument("tag", nargs="?")
    cli.add_argument("--out", default="计时汇总.md")
    args = cli.parse_args()
    cmd, tag = args.cmd, args.tag
    if cmd in ("start", "end", "stage") and not (tag or "").strip():
        cli.error("请填写标签或阶段名称")
    if cmd == "start":
        print("开始", tag, stamp(start_timer(tag)))
    elif cmd == "end":
        print("结束", tag, end_timer(tag))
    elif cmd in ("stage", "finish"):
        switch_stage(tag if cmd == "stage" else None)
        print("当前阶段 " + tag if cmd == "stage" else "已结束最后阶段")
    else:
        rows = list(read_rows())
        if cmd == "report":
            lines = ["# 当前目录计时历史", "", "阶段和流水线可能重叠，不能相加。单册记录请看交付摘要。", "",
                     "| 标签或阶段 | 起 | 止 | 时长 | 结果 |", "|---|---|---|---|---|"]
        for r in rows:
            key = "stage:" + r["stage"] if r.get("type") == "stage" else r["tag"]
            fields = [key, r.get("start", "-"), r["end"], r["human"], r.get("outcome", "")]
            if cmd == "report":
                lines.append("| " + " | ".join(str(x).replace("|", r"\|") for x in fields) + " |")
            else:
                print(*fields)
        if cmd == "report":
            dest = Path(args.out)
            if dest.resolve() in (LOG_FILE.resolve(), TS_FILE.resolve()):
                cli.error("不能覆盖计时记录")
            dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print("计时汇总", dest, len(rows), "条")
        elif not rows:
            print("尚无记录")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError) as exc:
        sys.exit("计时未完成，请检查本地文件与时间。%s" % exc)
