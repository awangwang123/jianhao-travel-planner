# -*- coding: utf-8 -*-
"""A scoped slow-walk check, not a verifier of on-the-ground accessibility."""
import argparse
from datetime import date, timedelta
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from itinerary_change import RoadbookText, norm


WALK_SLOTS = {"transport", "spot", "flight"}
ROLES = {"outbound": "去程", "visit": "游览／转场", "transfer": "交通衔接", "return": "返程"}
LABEL = {"verified": "有核查记录，现场复核", "pending": "待核实，暂不执行", "cancelled": "已取消，不执行"}
FALLBACK = {
    "outbound": "未能确认就留在住宿处，不出发。",
    "visit": "未能确认就跳过该站，留在上一处已经确认能坐的地方，请工作人员协助安排返程。",
    "transfer": "未能确认就停在当前已确认可坐处，请工作人员协助，不自行继续步行。",
    "return": "未能确认就留在当前已确认可坐处，请工作人员协助核实上车点和走法，再动身。",
}
SLOT_ID = re.compile(r"d[1-9]\d*s[0-9]+")
CLAIM = re.compile(r"(?:一定|保证|确保|承诺|肯定|必定|必能|绝对|无需核(?:实|对)|不用(?:再)?核(?:实|对)|guaranteed|always)", re.I)
TOPIC = re.compile(r"(?:步行|下车|下車|落客|走路|分钟|分鐘|楼梯|樓梯|台阶|臺階|电梯|電梯|座位|座椅|坐下|有座|无障碍|step.f?free|stairs|seats?|mins?)", re.I)
ABSOLUTE = re.compile(r"(?:全程(?:都|均|完全)?(?:无楼梯|不用走楼梯|没有台阶|无障碍)|(?:随时|必有)有?座|"
                      r"(?:下车|落客|步行|走路).{0,32}?(?:\d{1,3}(?:\.\d+)?|[一二两三四五六七八九十]+)\s*(?:分钟|分鐘|分|mins?)"
                      r"(?:内|后)?\s*(?:就能|就可|即可|可以|能|可|有)(?:到.{0,6})?(?:坐|有座|座位))", re.I)
NEGATION = re.compile(r"(?:不|无(?:法)?|不能|不可|并不|并非|尚不能|未能|不作|不宜)\s*(?:作出\s*)?$")
PRECONDITION = re.compile(r"(?:若|如果|只有|仅当|待|先|以.*?为准|不把|不要把|别把|不得当作|并非|不是|未确认|不能确认|如能|能否|核实是否|确认是否)")
UNCERTAIN = re.compile(r"(?:地址待定|待核|未核|未指定|未知|不详|未确定|任何酒店|任意酒店)")
STOP = re.compile(r"(?:再|才|就取消|就跳过|不出发|不继续|暂不|再动身|后(?:再|方可)|不保证|不能承诺)")
MARKER = '<div data-slow-walk="segments">'


def _plain(value, limit):
    return (isinstance(value, str) and 1 <= len(value.strip()) <= limit
            and not re.search(r"[<>\r\n]", value))


def _evidence(value, trip_day):
    if not isinstance(value, dict) or set(value) != {"url", "checked_on", "basis", "seat", "step_free", "max_walk_minutes"}:
        raise ValueError("有核查记录必须填写来源、核查日、走法、座位、楼梯状态和最长连续步行分钟")
    try:
        url = urlsplit(value["url"])
        if (not _plain(value["url"], 700) or re.search(r"\s", value["url"]) or url.scheme != "https"
                or not url.hostname or url.username is not None or url.password is not None):
            raise ValueError()
        checked = date.fromisoformat(value["checked_on"])
        if (checked.isoformat() != value["checked_on"] or checked > date.today()
                or (trip_day and checked > trip_day)):
            raise ValueError()
    except (AttributeError, TypeError, ValueError):
        raise ValueError("核查来源需为有效 HTTPS 链接，核查日期不能晚于今天或该路段日期")
    if not _plain(value["basis"], 180) or not _plain(value["seat"], 100):
        raise ValueError("须写清哪一段的核查依据，以及实际可休息的具体位置")
    if type(value["step_free"]) is not bool or type(value["max_walk_minutes"]) is not int:
        raise ValueError("楼梯状态要明确，最长连续步行分钟须为整数")
    return value


def compile_walk(data, required=False):
    if "slow_walk" not in data:
        if required:
            raise ValueError("慢行稿必须填写 slow_walk，不能跳过逐段核实")
        return None
    cfg = data["slow_walk"]
    if not isinstance(cfg, dict) or set(cfg) != {"max_minutes", "avoid_stairs", "legs"}:
        raise ValueError("slow_walk 应包含 max_minutes、avoid_stairs 和 legs")
    cap, avoid = cfg["max_minutes"], cfg["avoid_stairs"]
    if type(cap) is not int or not 1 <= cap <= 180 or type(avoid) is not bool:
        raise ValueError("连续步行上限须为 1–180 分钟的整数，避楼梯须明确为 true / false")
    if not isinstance(cfg["legs"], list) or not cfg["legs"]:
        raise ValueError("legs 须至少记录一段")
    win = (data.get("meta") or {}).get("date_window") or {}
    try:
        first_date = date.fromisoformat(win.get("start", ""))
    except (TypeError, ValueError):
        first_date = None  # 日期质量由 V07/V14 单独校验
    by_slot, day_slots = {}, []
    for idx, day in enumerate(data.get("days") or []):
        if not isinstance(day, dict):
            continue
        selected = []
        for slot in day.get("slots") or []:
            if not isinstance(slot, dict):
                continue
            sid, kind = slot.get("id"), slot.get("type")
            if kind not in WALK_SLOTS:
                continue
            if not isinstance(sid, str) or not SLOT_ID.fullmatch(sid) or sid in by_slot:
                raise ValueError("交通和景点需有唯一的可关联时段 ID")
            by_slot[sid] = (kind, idx + 1, slot.get("ref"), slot)
            selected.append(sid)
        day_slots.append(selected)
    rows = {}
    for item in cfg["legs"]:
        if not isinstance(item, dict) or set(item) - {"slot_id", "role", "status", "from", "to", "evidence"}:
            raise ValueError("路段字段不符，待核实和已取消不填估计分钟或其他字段")
        sid, role, status = (item.get(k) for k in ("slot_id", "role", "status"))
        if not isinstance(sid, str) or sid not in by_slot or sid in rows:
            raise ValueError("每个路段必须指向本册唯一的交通或景点时段，且不得重复")
        kind, day_number, ref, _ = by_slot[sid]
        if not isinstance(role, str) or role not in ROLES or (role == "visit") != (kind == "spot"):
            raise ValueError(f"{sid}：景点填 visit，交通填 outbound、transfer 或 return")
        if not isinstance(status, str) or status not in LABEL:
            raise ValueError(f"{sid}：状态应为 verified、pending 或 cancelled")
        if not _plain(item.get("from"), 100) or not _plain(item.get("to"), 100):
            raise ValueError(f"{sid}：起点和终点必须是具体的纯文本说明")
        if status == "verified":
            if any(UNCERTAIN.search(item[k]) for k in ("from", "to")):
                raise ValueError(f"{sid}：起终点待定，必须先保留待核实状态")
            try:
                e = _evidence(item.get("evidence"), first_date + timedelta(days=day_number - 1) if first_date else None)
            except ValueError as exc:
                raise ValueError(f"{sid}：{exc}") from exc
            if UNCERTAIN.search(e["seat"]):
                raise ValueError(f"{sid}：可坐处待定，必须先保留待核实状态")
            if not (0 <= e["max_walk_minutes"] <= cap) or (avoid and not e["step_free"]):
                raise ValueError(f"{sid}：核查记录超出步行上限或与避楼梯要求冲突")
        elif "evidence" in item:
            raise ValueError(f"{sid}：待核或已取消不能附可执行的步行分钟或坐席保证")
        if status == "cancelled" and kind == "spot":
            linked = {x["id"] for x in data.get("tickets", []) if x.get("id")
                      and isinstance(x.get("covered_slot_ids"), list) and sid in x["covered_slot_ids"]}
            if ref:
                linked.add(ref)
            if any(e.get("ref") in linked and e.get("tier") == "主选" and e.get("verify_status") != "pending"
                   and not (e.get("inclusion") or {}).get("included_in") for e in data.get("expenses", [])):
                raise ValueError(f"{sid}：已取消景点仍计入主案门票，先调整账本")
        rows[sid] = {**item, "day": day_number}
        if (data.get("meta") or {}).get("lang") == "en":
            rows[sid]["lang"] = "en"
    missing = sorted(set(by_slot) - set(rows))
    if missing:
        raise ValueError("这些交通／景点时段还缺慢行核实：" + "、".join(missing)[:180])
    for n, seq in enumerate(day_slots, 1):
        roles = [rows[sid]["role"] for sid in seq]
        if "visit" in roles:
            visits = [i for i, role in enumerate(roles) if role == "visit"]
            if roles.count("outbound") != 1 or roles.count("return") != 1:
                raise ValueError(f"第 {n} 天有游览，须各登记一段去程和返程")
            if roles.index("outbound") >= visits[0] or roles.index("return") <= visits[-1]:
                raise ValueError(f"第 {n} 天去程须早于游览、返程须晚于游览")
    if not by_slot:
        raise ValueError("没有可核对的交通或景点时段")
    return cap, avoid, [rows[sid] for sid in by_slot]


def fallback_for(role, status):
    if status == "cancelled":
        if role == "outbound":
            return "留在住宿处，不执行原去程。"
        return "不执行原路段；已在外时，先留在可坐处，再请工作人员协助安排安全退路。"
    return FALLBACK[role]


EN_ROLES = {"outbound": "Getting there", "visit": "Visit or change of location",
            "transfer": "Transfer", "return": "Return"}
EN_LABEL = {"verified": "Checked earlier. Confirm on site.",
            "pending": "Unverified. Wait for confirmation.",
            "cancelled": "Cancelled. Skip this leg."}
EN_HELP = {
    "outbound": "Stay at your accommodation until the route is confirmed.",
    "visit": "If unsure, skip this stop. Stay at the last confirmed rest point and ask staff for help getting back.",
    "transfer": "If unsure, stay at the last confirmed rest point and ask staff for help before walking on.",
    "return": "If unsure, wait at the last confirmed rest point. Ask staff to check the pickup point and the route.",
}


def _en_status(leg):
    role, status = leg["role"], leg["status"]
    if status != "cancelled":
        help_text = EN_HELP[role]
    elif role == "outbound":
        help_text = "Stay at your accommodation."
    else:
        help_text = "If already out, stay at a rest point and ask staff to help you get back."
    return f"<b>{EN_LABEL[status]}</b> {help_text}"


def _en_walk(cap, avoid, legs):
    stairs = "Avoid stairs." if avoid else "Check stairs on arrival."
    parts = [MARKER, "<h3>Walking and rest stops</h3>",
             f"<p>Walking limit without a break: {cap} minutes. {stairs} "
             "Confirm equipment, access and seating on site. If a leg is unconfirmed or cancelled, "
             "check the rest of the route before going on. A budget entry does not confirm access.</p>"]
    for leg in legs:
        parts.append(f'<div class="card"><p><b>Day {leg["day"]} · {EN_ROLES[leg["role"]]}</b> '
                     f'{escape(leg["from"])} → {escape(leg["to"])}<br>{_en_status(leg)}')
        if leg["status"] == "verified":
            e = leg["evidence"]
            parts.append(f' Longest recorded walk: {e["max_walk_minutes"]} min. '
                         f'Seating: {escape(e["seat"])}. Route: {escape(e["basis"])}. '
                         f'<a href="{escape(e["url"], quote=True)}">Source</a> ({e["checked_on"]}).')
        parts.append("</p></div>")
    return "\n".join(parts + ["</div>"])


def render_slot_status(leg):
    sid = escape(leg["slot_id"], quote=True)
    if leg.get("lang") == "en":
        return f'<p data-slow-slot="{sid}"><b>Walking:</b> {_en_status(leg)}</p>'
    status = leg["status"]
    return f'<p data-slow-slot="{sid}"><b>慢行：</b>{LABEL[status]}。{fallback_for(leg["role"], status)}</p>'


def render_walk(compiled):
    if compiled is None:
        return ""
    cap, avoid, legs = compiled
    if legs and legs[0].get("lang") == "en":
        return _en_walk(cap, avoid, legs)
    parts = [MARKER, '<h3>逐段慢行确认</h3>',
             f"<p>连续步行上限 {cap} 分钟；{'避开楼梯' if avoid else '楼梯按实际状况复核'}。"
             "当天设备、通行情况与座位仍须现场确认。前段未确认或已取消，不自动启动下一段。"
             "预算是费用口径，不代表出行条件已经满足。</p>"]
    for x in legs:
        role, status = x["role"], x["status"]
        parts.append(f'<div class="card"><p><b>第 {x["day"]} 天 · {ROLES[role]}</b>：'
                     f'{escape(x["from"])} → {escape(x["to"])}<br><b>{LABEL[status]}</b>。')
        if status == "verified":
            e = x["evidence"]
            parts.append(f'核查记录最长连续步行 {e["max_walk_minutes"]} 分钟；'
                         f'可坐处：{escape(e["seat"])}。走法：{escape(e["basis"])}。'
                         f'<a href="{escape(e["url"],quote=True)}">核查来源</a>（{e["checked_on"]}）。'
                         '出发前重新确认设备、路线和座位；')
        parts.append(fallback_for(role, status) + "</p></div>")
    return "\n".join(parts + ["</div>"])


def claims_issue(text):
    """Catch common unqualified promises; conditional instructions remain usable."""
    for phrase in re.split(r"[。！？!?；;\n]", norm(text)):
        if not TOPIC.search(phrase):
            continue
        for match in CLAIM.finditer(phrase):
            prefix = phrase[:match.start()]
            if NEGATION.search(prefix) or re.search(
                    r"(?:不是|不构成|并非)(?:(?!保证|承诺).){0,16}$|"
                    r"(?:不把|不要把|不得把).{0,32}(?:当作|视为|视作)(?:(?!保证|承诺).){0,16}$", prefix):
                continue
            if PRECONDITION.search(prefix) and STOP.search(phrase[match.end():]):
                continue
            return phrase[:155]
        for match in ABSOLUTE.finditer(phrase):
            prefix = phrase[:match.start()]
            if NEGATION.search(prefix) or ((PRECONDITION.search(prefix) or prefix.endswith("确认"))
                                           and STOP.search(phrase[match.end():])):
                continue
            return phrase[:155]
    return None



class WalkText(RoadbookText):
    def __init__(self):
        super().__init__()
        self.segment_sections = []
        self.status_anchors = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if not self.blocked() and "hidden" not in a and not re.search(
                r"(?:^|;)\s*display\s*:\s*none\b", a.get("style") or "", re.I):
            section = next((f[1] for f in reversed(self.stack) if f[1]), None)
            slot = next((f[2] for f in reversed(self.stack) if f[2]), None)
            if tag == "div" and a.get("data-slow-walk") == "segments":
                self.segment_sections.append(section)
            if tag == "p" and a.get("data-slow-slot"):
                self.status_anchors.append((section, slot, a["data-slow-slot"]))
        super().handle_starttag(tag, attrs)

def audit(html, compiled):
    inserted = render_walk(compiled)
    if html.count(MARKER) != 1 or inserted not in html:
        return ["缺少完整的慢行核实与停止动作，或被成品正文改写"]
    for leg in compiled[2]:
        if html.count(render_slot_status(leg)) != 1:
            return [f'{leg["slot_id"]}：当日时段缺对应慢行状态']
    parser = WalkText()
    parser.feed(html)
    parser.close()
    if parser.segment_sections != ["drive"]:
        return ["完整的慢行核实必须可见并位于交通区"]
    for leg in compiled[2]:
        sid = leg["slot_id"]
        if parser.status_anchors.count((f'day{leg["day"]}', sid, sid)) != 1:
            return [f"{sid}：慢行状态必须可见并紧跟本时段"]
    found = []
    for section, slot, text, _ in parser.result():
        bad = claims_issue(text)
        if bad:
            found.append(f"#{section} {slot or ''} 未获依据的通行/时长/座位承诺：「{bad}」")
    return list(dict.fromkeys(found))[:8]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data", type=Path)
    p.add_argument("html", type=Path)
    p.add_argument("--require-slow-walk", action="store_true")
    args = p.parse_args()
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("路书数据应为 JSON 对象")
        compiled = compile_walk(data, required=args.require_slow_walk)
        if not compiled:
            print("[SKIP] 未声明慢行约束，未验收慢行条件")
            return 0
        issues = audit(args.html.read_text(encoding="utf-8"), compiled)
    except (ValueError, TypeError, OSError) as exc:
        issues = [str(exc)]
    if issues:
        print("\n".join("[FAIL] " + issue for issue in issues))
        return 1
    pending_n = sum(leg["status"] == "pending" for leg in compiled[2])
    print(f"[PASS] 慢行核实：{len(compiled[2])} 段；{pending_n} 段待核，取得确认前不执行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
