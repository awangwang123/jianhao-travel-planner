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
        return "备选："
    if section == "tips":
        return "取消说明："
    if re.fullmatch(r"day[1-9]\d*", section):
        return "🛟当日 Plan B：备选："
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
                                                     "replacement_slot", "allowed_notes"}:
            raise ValueError(f"第 {i} 条换点记录的字段不正确")
        slot = row.get("replacement_slot")
        if not isinstance(slot, str) or slots.get(slot) != ["spot"] or slot in seen:
            raise ValueError(f"第 {i} 条 replacement_slot 必须是本册唯一的景点时段且不可重复")
        seen.add(slot)
        removed = alias_input(row.get("removed_aliases"), "removed_aliases")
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
            if (not prefix or len(txt) > 1000 or not txt.startswith(norm(prefix))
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
        if not found_new or doc.slots_seen.count(replacement_slot) != 1:
            issues.append(f"{replacement_slot}：未在唯一的目标时段中找到新景点")
        for section, txt in sorted(allow - consumed):
            issues.append(f"#{section}：登记的例外与成品不符，请核对「{txt[:100]}」")
    return issues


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
