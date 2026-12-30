"""Check a revised roadbook against the declared removed and replacement venues."""
import argparse
import json
import re
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

BLOCK = set("section header article div p h1 h2 h3 h4 li tr caption figcaption text title nav main footer body".split())
DROP = set("script style template noscript".split())
VOID = set("area base br col embed hr img input link meta param source track wbr".split())


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


class RoadbookText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []
        self.records = []
        self.slots_seen = []

    def blocked(self):
        return any(f[3] for f in self.stack)

    def flush(self):
        if not self.parts:
            return
        section = next((f[1] for f in reversed(self.stack) if f[1]), None)
        slot = next((f[2] for f in reversed(self.stack) if f[2]), None)
        s = " ".join("".join(self.parts).split())
        if section and s and not self.blocked():
            self.records.append((section, slot, s, "planb" if any(f[4] for f in self.stack) else "text"))
        self.parts.clear()

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        hide = tag in DROP or "hidden" in attr or re.search(
            r"(?:^|;)\s*display\s*:\s*none\b", attr.get("style") or "", re.I)
        if tag in BLOCK or (hide and not self.blocked()):
            self.flush()
        if tag in ("td", "th", "br") and not self.blocked():
            self.parts.append(" ")
        inherited_section = next((f[1] for f in reversed(self.stack) if f[1]), None)
        if inherited_section and not (hide or self.blocked()):
            if attr.get("data-slot-id"):
                self.slots_seen.append(attr["data-slot-id"])
            inherited_slot = next((f[2] for f in reversed(self.stack) if f[2]), None)
            # Check labels as separate records, not as authorized prose exceptions.
            for key in ("alt", "title", "aria-label"):
                if attr.get(key):
                    self.records.append((inherited_section, inherited_slot, attr[key], key))
        if tag not in VOID:
            if tag == "section":
                section = attr.get("id")
            elif tag in {"body", "title", "nav", "footer"} and not inherited_section:
                section = tag
            else:
                section = None
            self.stack.append((tag, section, attr.get("data-slot-id"), bool(hide),
                               attr.get("data-itinerary-role") == "planb"))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self.flush()
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if not self.blocked() and any(f[1] for f in self.stack):
            self.parts.append(data)

    def result(self):
        self.flush()
        return self.records


def pattern(s):
    q = norm(s)
    if not q:
        raise ValueError("不得使用空景点名")
    # Latin identifiers should not match a substring of an unrelated name.
    return re.compile((r"(?<![a-z0-9])" if q[0].isascii() and q[0].isalnum() else "")
                      + re.escape(q)
                      + (r"(?![a-z0-9])" if q[-1].isascii() and q[-1].isalnum() else ""))


def allowed_prefix(section):
    if section == "boost":
        return ("备选：", "Alternative: ")
    if section == "tips":
        return ("取消说明：", "Cancelled: ")
    if re.fullmatch(r"day[1-9]\d*", section):
        return ("🛟当日 Plan B：备选：", "🛟Plan B for today: Alternative: ")
    return None


def alias_input(items, key):
    if (not isinstance(items, list) or not 1 <= len(items) <= 20
            or any(not isinstance(x, str) or not 2 <= len(norm(x)) <= 100 for x in items)):
        raise ValueError(f"{key} 必须为 1–20 个非空景点全名/别名，每个 2–100 字")
    aliases = [norm(x) for x in items]
    if len(set(aliases)) != len(aliases):
        raise ValueError(f"{key} 存在重复景点名")
    return aliases


def compile_records(data, required=False):
    if not isinstance(data, dict):
        raise ValueError("路书数据应为 JSON 对象")
    if "itinerary_changes" not in data:
        if required:
            raise ValueError("换点重制必须填写 itinerary_changes，不能跳过旧景点复核")
        return []
    changes = data["itinerary_changes"]
    if not isinstance(changes, list) or not 1 <= len(changes) <= 20:
        raise ValueError("itinerary_changes 必须是 1–20 条换点记录；首次出稿无需此字段")
    slots = {}
    for day in data.get("days") or []:
        if isinstance(day, dict):
            for slot in day.get("slots") or []:
                if isinstance(slot, dict) and isinstance(slot.get("id"), str):
                    slots.setdefault(slot["id"], []).append(slot.get("type"))
    records, seen = [], set()
    for i, row in enumerate(changes, 1):
        if not isinstance(row, dict) or set(row) - {"removed_aliases", "replacement_aliases",
                                                     "replacement_slot", "removed_slot", "allowed_notes"}:
            raise ValueError(f"第 {i} 条换点记录的字段不正确")
        removed = alias_input(row.get("removed_aliases"), "removed_aliases")
        slot = row.get("replacement_slot")
        if "removed_slot" in row:
            sid = row["removed_slot"]
            if (not isinstance(sid, str) or not sid.strip() or sid in slots or sid in seen
                    or "replacement_slot" in row or "replacement_aliases" in row):
                raise ValueError(f"第 {i} 条取消须填已删除的唯一 removed_slot，不同时登记替代景点")
            seen.add(sid)
            replacement = []
        else:
            if not isinstance(slot, str) or slots.get(slot) != ["spot"] or slot in seen:
                raise ValueError(f"第 {i} 条 replacement_slot 必须是本册唯一的景点时段且不可重复")
            seen.add(slot)
            replacement = alias_input(row.get("replacement_aliases"), "replacement_aliases")
        old_rx, new_rx = [pattern(x) for x in removed], [pattern(x) for x in replacement]
        if any(p.search(n) for p in old_rx for n in replacement):
            raise ValueError(f"{slot}：新地点名称包含旧别名；用能区分的景点全名，勿用城市简称")
        notes = row.get("allowed_notes", [])
        if not isinstance(notes, list) or len(notes) > 20:
            raise ValueError(f"{slot}：allowed_notes 必须是至多 20 条的清单")
        allow = set()
        for note in notes:
            if (not isinstance(note, dict) or set(note) != {"section", "text"}
                    or not isinstance(note["section"], str) or not isinstance(note["text"], str)):
                raise ValueError(f"{slot}：例外应明确 section 与整条 text")
            section, txt = note["section"], norm(note["text"])
            prefix = allowed_prefix(section)
            if (not prefix or len(txt) > 1000 or not txt.startswith(tuple(norm(p) for p in prefix))
                    or not any(p.search(txt) for p in old_rx)):
                raise ValueError(f"{slot}：仅明确标记的备选/取消说明可豁免，且须逐条写出旧景点名")
            if (section, txt) in allow:
                raise ValueError(f"{slot}：例外说明不可重复")
            allow.add((section, txt))
        records.append((slot, old_rx, new_rx, allow))
    return records


def audit(html, changes):
    doc = RoadbookText()
    doc.feed(html)
    doc.close()
    text_rows = doc.result()
    if not text_rows:
        return ["未识别到路书章节，不能把未检查当作通过"]
    issues = []
    for replacement_slot, removed, new, allow in changes:
        found_new = False
        consumed = set()
        for section, slot, txt, kind in text_rows:
            t = norm(txt)
            found_new |= (kind == "text" and slot == replacement_slot and any(p.search(t) for p in new))
            if not any(p.search(t) for p in removed):
                continue
            k = section, t
            expected_kind = "planb" if section.startswith("day") else "text"
            if kind == expected_kind and slot is None and k in allow and k not in consumed:
                consumed.add(k)
            else:
                issues.append(f"#{section} {slot or kind}：仍含已移除景点「{txt[:180]}」")
        if replacement_slot is not None and (not found_new or doc.slots_seen.count(replacement_slot) != 1):
            issues.append(f"{replacement_slot}：未在唯一的目标时段中找到新景点")
        for section, txt in sorted(allow - consumed):
            issues.append(f"#{section}：登记的例外与成品不符，请核对「{txt[:100]}」")
    return issues



def previous_path(args, *reserved):
    """显式选择对照数据，防止路径错误导致用本次输出覆盖原件。"""
    hits = [i for i, a in enumerate(args) if a == "--previous" or a.startswith("--previous=")]
    if not hits:
        return None
    if len(hits) != 1:
        raise ValueError("--previous 只能填写一次")
    i = hits[0]
    token = args[i]
    value = (args[i+1] if i+1 < len(args) else "") if token == "--previous" else token.partition("=")[2]
    if not value or value.startswith("--") or not Path(value).is_file():
        raise ValueError("--previous 须指定上一版数据文件")
    if any(p and Path(p).exists() and Path(value).samefile(p) for p in reserved):
        raise ValueError("--previous 须与当前输入、输出文件分开保存")
    return value


def _minute(value):
    # 不能把待确认候选、自由文案或跨区时差当作确定时刻。
    if isinstance(value, dict) and value.get("status") == "confirmed":
        choices = value.get("candidates")
        if isinstance(choices, list) and len(choices) == 1:
            value = choices[0]
    if isinstance(value, str) and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", value):
        h, m = value.split(":")
        return int(h) * 60 + int(m)
    return None


def _maps(data, slots, fail):
    maps = (data.get("map_spec") or {}).get("maps") or {}
    for name, spec in maps.items():
        target = (spec.get("target") or {}).get("day")
        where = "map_spec.maps." + name

        def slot_ok(sid, field):
            if not isinstance(sid, str) or sid not in slots:
                fail(field, "引用不存在的时段 %r" % sid)
            elif target is not None and str(target) != str(slots[sid][0]):
                fail(field, "%s 属于第 %s 天，不可挂到第 %s 天的地图" % (sid, slots[sid][0], target))
            else:
                return True
            return False

        keys, numbered = {}, {}
        for i, p in enumerate(spec.get("points") or []):
            key = p.get("key")
            loc = "%s.points[%d]" % (where, i)
            if key in keys:
                fail(loc, "地图点位编号重复 %s" % key)
            refs = p.get("slot_refs", [])
            if not isinstance(refs, list):
                fail(loc, "slot_refs 必须是数组")
                continue
            keys[key] = {sid for sid in refs if slot_ok(sid, loc)}
            num = re.match(r"^(\d{1,2})\s+", str(p.get("label", "")).strip())
            if num:
                numbered.setdefault(num[1], []).append(key)
        for line in spec.get("lines") or []:
            for k in line.get("via") or []:
                if k not in keys:
                    fail(where, "地图连线仍经过不存在的点 %s" % k)
        for i, row in enumerate(spec.get("list") or []):
            loc = "%s.list[%d]" % (where, i)
            point = row.get("point_key")
            if point is not None and point not in keys:
                fail(loc, "图例 point_key 未对应有效点位")
                continue
            if point is None:
                num = re.match(r"^(\d{1,2})\s+", str(row.get("place", "")).strip())
                matches = numbered.get(num[1], []) if num else []
                if len(matches) == 1:
                    point = matches[0]
            direct = []
            for event in row.get("ev") or []:
                if "t" in event:
                    ref = event["t"]
                    if isinstance(ref, str) and "." in ref:
                        continue  # 班次字段由 route_map.TT 解析
                    if slot_ok(ref, loc):
                        direct.append(ref)
                elif "est" in event:
                    slot_ok(event["est"]["ref"], loc)
                elif "diff" in event:
                    slot_ok(event["diff"]["est_ref"], loc)
            if direct and keys.get(point) and (keys[point].isdisjoint(direct)
                                               or (row.get("point_key") and set(direct) - keys[point])):
                fail(loc, "图例取时 %s 与地图点 %s 的时段 %s 不符" %
                     (direct, point, sorted(keys[point])))


def _meal_links(day, fail):
    if not isinstance(day.get("meals"), dict):
        return
    refs = {}
    for meal, obj in (day.get("meals") or {}).items():
        ref = obj.get("ref") if isinstance(obj, dict) else obj
        if isinstance(ref, str) and ref:
            refs[meal] = ref
    if not refs:
        return
    words = {"早餐": r"早餐|\bbreakfast\b", "午餐": r"午餐|\blunch\b", "晚餐": r"晚餐|\b(?:dinner|supper)\b"}
    actual = set()
    for slot in day.get("slots") or []:
        if slot.get("type") != "meal":
            continue
        ref = slot.get("ref")
        actual.add(ref)
        start = re.sub(r"<[^>]+>", "", slot.get("text") or "")[:18]
        labels = [k for k in refs if k in words and re.search(words[k], start, re.I)]
        if len(labels) == 1 and not ref:
            # 旧册可能只在餐表填写编号，行程只有餐段名。
            actual.add(refs[labels[0]])
        elif len(labels) == 1 and ref != refs[labels[0]]:
            fail(slot.get("id"), "%s绑定 %s，和当日餐表 %s 不一致" % (labels[0], ref, refs[labels[0]]))
    for label, ref in refs.items():
        if ref not in actual:
            fail("day%s.meals" % day.get("day"), "%s %s 未出现在当日用餐时段" % (label, ref))



def check_budget_references(old, data, calculate, fail):
    """同一份旧稿改预算时，查总览、提示里带币种的旧合计，以及未更新的退减说明。"""
    from html import unescape
    from pricing import format_budget_range

    def visible(value):
        return unicodedata.normalize("NFKC", re.sub(r"<[^>]*>", "", unescape(value))).strip()

    def lines(obj, group, key):
        return (obj.get(group) or {}).get(key) or []

    old_ids, new_ids = ({t["id"] for t in doc.get("tickets", [])} for doc in (old, data))
    if old_ids - new_ids:
        previous = {visible(t) for t in lines(old, "ticket_structured", "tail_notes")}
        for t in lines(data, "ticket_structured", "tail_notes"):
            text = visible(t)
            if text in previous and re.search(r"(?:\b(?:remove|subtract|deduct)\b|扣除|减去|减掉).{0,16}\d", text, re.I):
                fail("ticket_structured.tail_notes", "已移除门票，票务页仍有原稿扣款说明，复核是否重复扣减")

    def ledger(doc):
        meta = doc.get("meta") or {}
        return doc.get("expenses"), meta.get("pax"), meta.get("fx")

    if ledger(old) == ledger(data) or not old.get("expenses"):
        return

    class Calc:
        def ok(self, *args):
            pass

        def fail(self, rule, where, msg):
            raise ValueError("%s %s %s" % (rule, where, msg))

    a, b = (calculate(doc, Calc()) for doc in (old, data))
    if (a["total"], a["quote"]) == (b["total"], b["quote"]):
        return
    amount = format_budget_range(*a["total"])
    unit = r"(?:CNY|¥|人民币|元)" if a["quote"] == "CNY" else re.escape(a["quote"])
    value = r"\s*[~～–—\-至]\s*".join(map(re.escape, amount.split("~")))
    rx = re.compile(rf"(?:{unit}\s*{value}(?![\d.]|\s*[~～–—\-至]\s*\d)|(?<![\d.]){value}\s*{unit})", re.I)
    for group, key in (("overview_structured", "leads"), ("tips_structured", "tips")):
        for i, line in enumerate(lines(data, group, key)):
            text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", visible(line))
            if rx.search(text):
                fail(f"{group}.{key}[{i}]", "仍有上版主预算 %s %s，请用 {budget_total}，并重核换算" % (a["quote"], amount))


def _prior_links(old, data, slots, fail):
    """只有明确关联才做硬性要求。自由描述与未声明的真实耗时留作人工确认。"""
    oldslots = {s["id"]: s for day in old["days"] for s in day["slots"] if s.get("id")}
    if not oldslots or not set(oldslots).intersection(slots):
        raise ValueError("上一版没有可对照的时段编号，请提供同一行程保留编号的原始数据")
    changes = data.get("itinerary_changes", [])
    removed = {c.get("removed_slot") for c in changes if c.get("removed_slot")}
    replaced = {c.get("replacement_slot") for c in changes if c.get("replacement_slot")}
    for c in changes:
        sid = c.get("removed_slot")
        if sid and oldslots.get(sid, {}).get("type") != "spot":
            fail(sid, "原版中找不到所声明的取消景点时段")
        elif sid and not any(pattern(a).search(norm(oldslots[sid].get("text", ""))) for a in c["removed_aliases"]):
            fail(sid, "取消名称未对应原版时段，请至少填写一个原文中使用的别名")
    for sid, before in oldslots.items():
        now = slots.get(sid, (None, {}))[1]
        if before.get("type") == "spot":
            if now.get("type") != "spot" and sid not in removed:
                fail(sid, "原景点已消失，须登记取消并核对旧票、地图、机位及预算")
            if (now.get("type") == "spot" and before.get("text") != now.get("text")
                    and sid not in replaced and before.get("ref") == now.get("ref")):
                ticket = next((t for t in old.get("tickets", []) if t.get("id") == before.get("ref")), {})
                aliases = [s.strip() for s in re.split(r"[()（）]", ticket.get("name", "")) if len(s.strip()) >= 2]
                if any(a in before.get("text", "") for a in aliases) and not any(a in now.get("text", "") for a in aliases):
                    fail(sid, "改写后旧门票仍绑定，正文已无原地点。核对票种，换点请登记新旧名称")
        if before.get("type") == "checkin" and now.get("type") != "checkin":
            fail(sid, "原住宿或行李节点消失。保留编号更新安排，核对寄存与取回")

    # 总览图可能没有编号。沿用同名图例却改绑时刻时，要求把新点位明示给检查器。
    maps = (data.get("map_spec") or {}).get("maps") or {}
    for name, before in ((old.get("map_spec") or {}).get("maps") or {}).items():
        if name not in maps:
            continue
        old_refs = {}
        for row in before.get("list", []):
            if row.get("place"):
                old_refs.setdefault(row["place"], set()).update(e["t"] for e in row.get("ev", []) if "t" in e)
        for row in maps[name].get("list", []):
            if row.get("point_key"):
                continue
            prev = old_refs.get(row.get("place"), set())
            now = {e["t"] for e in row.get("ev", []) if "t" in e}
            if len(prev) == 1 and prev.issubset(slots) and now and prev.isdisjoint(now):
                fail(name, "同名图例 %s 改绑时段，请核对取时，确认改绑时填写 point_key" % row["place"])

    def legs(obj):
        return {(x.get("depart_slot"), x.get("arrive_slot")): x for x in obj.get("connections", [])}
    new_legs = legs(data)
    for key, leg in legs(old).items():
        if not all(s in slots for s in key):
            if leg.get("tr_ref") and any(t.get("id") == leg["tr_ref"] for t in data.get("transports", [])):
                fail(str(key), "交通记录仍在，但接驳的出发或到达时段被删除")
            continue
        if key not in new_legs:
            fail(str(key), "仍在使用的接驳丢失了 connections 检查")
            continue
        now = new_legs[key]
        for k in ("drop_slot", "ready_slot", "onward_slot", "gate_slot", "min_buffer_minutes", "via_slots",
                  "min_travel_minutes", "min_ready_minutes", "tr_ref"):
            if leg.get(k) is not None and (now.get(k) is None or (k == "via_slots" and leg[k] and not now[k])):
                fail(str(key), "接驳少了原有的 %s，请核对" % k)
    current_tickets = {t["id"]: t for t in data.get("tickets", [])}
    for ticket in old.get("tickets", []):
        ref = ticket["id"]
        if ref in current_tickets:
            prev, current = [(t.get("applicability") or {}) for t in (ticket, current_tickets[ref])]
            if prev.get("entry_window") and not current.get("entry_window"):
                fail(ref, "仍在使用的门票丢失了原有的预约时段")

    def refs(obj, key):
        return set(((obj.get(key) or {}).get("table") or {}).get("_row_refs") or [])
    for key, table in (("drive_structured", "transports"), ("ticket_structured", "tickets")):
        current = {r["id"] for r in data.get(table) or []}
        for ref in sorted((refs(old, key) - refs(data, key)) & current):
            fail(key, "仍在使用的 %s 从表格中消失" % ref)
    cameras = {}
    for day in data["days"]:
        for cam in day.get("cam", []):
            if cam.get("spot"):
                cameras.setdefault(cam["spot"], set()).add(cam.get("slot_ref"))
    for day in old["days"]:
        for cam in day.get("cam", []):
            sid = cam.get("slot_ref")
            if sid not in slots or oldslots.get(sid, {}).get("type") != "spot":
                continue
            refs = cameras.get(cam.get("spot"), set())
            if sid not in refs:
                for other in refs:
                    if other in slots and slots[other][1].get("type") == "meal":
                        fail(other, "景点机位 %s 从 %s 改绑到餐段，请确认实际拍摄地点" % (cam.get("spot"), sid))


def check_linkage(data, v, previous, calculate):
    """V34 共用检查，供简表、完整校验与改稿对照调用。"""
    from fact import resolve_slot_t

    def fail(where, issue):
        v.fail("V34", str(where), issue)

    try:
        records = {t["id"]: t for k in ("transports", "flights") for t in (data.get(k) or [])}
        windows = {}
        for ticket in data.get("tickets") or []:
            app = ticket.get("applicability") or {}
            if "entry_window" not in app:
                continue
            bounds = app["entry_window"]
            if (not isinstance(bounds, list) or len(bounds) != 2 or any(_minute(t) is None for t in bounds)
                    or _minute(bounds[1]) < _minute(bounds[0])):
                fail(ticket["id"], "entry_window 需填同日最早与最晚可入场时刻 [HH:MM, HH:MM]")
            else:
                windows[ticket["id"]] = tuple(map(_minute, bounds))
        multi = len((data.get("meta") or {}).get("timezones") or []) > 1
        slots = {}
        for d in data.get("days", []):
            prior = None
            for s in d.get("slots") or []:
                sid = s.get("id")
                if sid:
                    if sid in slots:
                        fail(sid, "时段编号重复")
                    slots[sid] = (d.get("day"), s)
                t = _minute(resolve_slot_t(s.get("t"), records, str(sid)))
                if t is not None and not multi:
                    if prior and prior[0] > t:
                        fail(sid, "时刻早于前一项 %s，请核对活动和交通先后" % prior[1])
                    prior = (t, sid)
                ref = s.get("ref")
                if s.get("type") == "spot" and ref in windows:
                    lo, hi = windows[ref]
                    if t is None or not lo <= t <= hi:
                        fail(sid, "游览时刻不在 %s 已声明的入场窗口内或未确认" % ref)
            _meal_links(d, fail)
            for cam in d.get("cam") or []:
                sid = cam.get("slot_ref")
                if sid and (sid not in slots or slots[sid][0] != d.get("day")):
                    fail(sid, "摄影机位指向不存在或跨天的时段")
        _maps(data, slots, fail)
        for section, table in (("drive_structured", "transports"), ("ticket_structured", "tickets")):
            tab = (data.get(section) or {}).get("table") or {}
            refs = tab.get("_row_refs") or []
            ids = {r["id"] for r in data.get(table) or []}
            if refs and len(refs) != len(tab.get("rows") or []):
                fail(section, "表格行数与关联记录数不同")
            for ref in refs:
                if ref not in ids:
                    fail(section, "表格仍关联已移除记录 %s" % ref)
        if previous is not None:
            old = json.loads(Path(previous).read_text(encoding="utf-8-sig"))
            _prior_links(old, data, slots, fail)
            if not v.fails:
                check_budget_references(old, data, calculate, fail)
    except (ValueError, KeyError, OSError, TypeError, AttributeError, IndexError) as exc:
        fail("行程关联", "无法复核，检查时段、引用和原始文件：%s" % exc)
    if not v.fails:
        v.ok("V34", "日程、已声明的预约窗口、餐段和地图引用核对完成" +
             ("，已对照上一版" if previous else "，未提供上一版"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data", type=Path)
    p.add_argument("html", type=Path)
    p.add_argument("--require-change", action="store_true")
    a = p.parse_args()
    try:
        data = json.loads(a.data.read_text(encoding="utf-8"))
        changes = compile_records(data, required=a.require_change)
        if not changes:
            print("[SKIP] 未声明换点；首次出稿兼容，不作换点验收")
            return 0
        issues = audit(a.html.read_text(encoding="utf-8"), changes)
    except (TypeError, ValueError, OSError, RecursionError) as exc:
        print(f"[FAIL] 换点检查输入有误：{exc}")
        return 1
    if issues:
        for issue in issues[:8]:
            print("[FAIL] " + issue)
        if len(issues) > 8:
            print(f"另有 {len(issues) - 8} 处，先修以上问题后重跑")
        return 1
    print(f"[PASS] 换点复核：{len(changes)} 处；目标时段、旧名称及已声明例外一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
