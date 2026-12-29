# -*- coding: utf-8 -*-
"""Strict delivery checks: schedule-to-ledger and ledger-to-visible summary."""
from html import unescape
from html.parser import HTMLParser
import json
import re
import sys
import unicodedata

from pricing import format_budget_range


def ticket_budget_issues(data):
    """Only expenses that can enter the main total need a main entry."""
    tickets = {t["id"]: t for t in data.get("tickets", []) if t.get("id")}
    visits = {s["id"]: s for day in data.get("days", [])
              for s in day.get("slots", []) if s.get("id") and s.get("type") == "spot"}
    direct = {s.get("ref") for s in visits.values()}
    issues = []
    for expense in data.get("expenses") or []:
        ref = expense.get("ref")
        if expense.get("category") != "门票" and ref not in tickets:
            continue
        if (expense.get("tier") != "主选" or expense.get("verify_status") == "pending"
                or (expense.get("inclusion") or {}).get("included_in")):
            continue
        where = "expenses/%s" % expense.get("id", "?")
        t = tickets.get(ref)
        if not t:
            issues.append((where, "计入主预算的门票必须关联 tickets 中的票种"))
            continue
        if (t.get("billing") or {}).get("optional"):
            issues.append((where, "票种 %s 声明为可选/排除，却计入主预算；请改费用档位或更新已确认的主行程" % ref))
            continue
        if ref in direct:
            continue
        covered = t.get("covered_slot_ids")
        if (isinstance(covered, list) and covered
                and all(isinstance(sid, str) and sid in visits for sid in covered)
                and (t.get("applicability") or {}).get("combo")):
            continue
        issues.append((where, "票种 %s 未挂接任何主线景点；请绑定实际时段（联票用 covered_slot_ids），或移出主预算" % ref))
    return issues


_NOTE_FIELDS = ("budget_tail_note", "optional_note")
_ZH_DIGITS = "零〇一二两兩三四五六七八九十百千万萬亿億壹贰貳叁參肆伍陆陸柒捌玖拾佰仟"
_ZH_MONEY = re.compile(rf"[{_ZH_DIGITS}]+(?:点[{_ZH_DIGITS}]+)?\s*(?:元|块钱|塊錢|日圆|日圓|円|圆|圓|美元|英镑|英鎊|欧元|歐元|JPY|CNY|USD|EUR|GBP|HKD|TWD)", re.I)
_ZH_AMOUNT = re.compile(rf"[{_ZH_DIGITS}][百千万萬亿億佰仟]|[百千万萬亿億佰仟][{_ZH_DIGITS}]")
_TAGS = re.compile(r"</?[a-zA-Z][^>]*>")


def notes_issues(data):
    """The two narrative footer fields can describe scope but cannot supply numbers."""
    meta = data.get("meta") or {}
    out = []
    for k in _NOTE_FIELDS:
        if k not in meta:
            continue
        value = meta[k]
        where = "meta." + k
        if not isinstance(value, str):
            out.append((where, "预算说明应为纯文本；金额请写入 expenses"))
            continue
        n = unicodedata.normalize("NFKC", unescape(value))
        if _TAGS.search(n):
            out.append((where, "预算说明不接收 HTML；改写为纯文本，金额写入 expenses"))
            continue
        n = re.sub(r"\[S[0-9]+\]", "", n)  # 只容许来源卡编号，不是金额。
        if re.search(r"\d", n) or _ZH_MONEY.search(n) or _ZH_AMOUNT.search(n):
            out.append((where, "预算说明不得自行填写数字或金额；金额、币种、单价和数量写入 expenses，备注只写口径"))
    return out


class BudgetTotals(HTMLParser):
    """Read the existing visible text of each statistic in the budget section."""
    def __init__(self):
        super().__init__()
        self.sections = []
        self.cost_count = 0
        self.frames = []
        self.cards = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "section":
            self.sections.append(a.get("id"))
            if a.get("id") == "cost":
                self.cost_count += 1
        if tag in ("script", "style"):
            self.skip += 1
        if tag != "div" or "cost" not in self.sections or self.skip:
            return
        classes = set((a.get("class") or "").split())
        outer = next((card for card, _, _ in reversed(self.frames) if card is not None), None)
        card = {"n": [], "l": []} if "stat" in classes else None
        field = next((k for k in ("n", "l") if k in classes), None)
        self.frames.append((card, outer if field else None, field))

    def handle_data(self, text):
        if self.frames and not self.skip:
            for _, owner, field in reversed(self.frames):
                if owner is not None and field:
                    owner[field].append(text)
                    break

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        if tag == "div" and self.frames and not self.skip:
            card, _, _ = self.frames.pop()
            if card is not None:
                self.cards.append((" ".join("".join(card["n"]).split()),
                                   " ".join("".join(card["l"]).split())))
        if tag == "section" and self.sections:
            self.sections.pop()


def visible_budget_issue(summary, html, expected_budget_html=None):
    v = BudgetTotals()
    v.feed(html)
    v.close()
    total = [(amount, label) for amount, label in v.cards if label.startswith(("合计", "Total "))]
    if v.cost_count != 1 or len(total) != 1:
        return "预算区必须有且仅有一张可对账的主案合计卡，实际 %s 张" % len(total)
    amount, label = total[0]
    expected = format_budget_range(*summary["total"])
    match = (re.fullmatch(r"合计\s+([A-Z]{3})(?:（[^）]+）)?", label)
             or re.fullmatch(r"Total\s+([A-Z]{3})(?: \((?:solo|\d+ travellers)\))?", label))
    if amount != expected or not match or match[1] != summary["quote"]:
        return ("明细账合计 %s %s，成品显示 %s（%s）；金额或币种不一致"
                % (expected, summary["quote"], amount, label))
    if expected_budget_html is not None:
        rendered = re.search(r'<section id="cost">(.*?)</section>', html, re.S)
        if not rendered or rendered[1].strip() != expected_budget_html.strip():
            return "预算区不是已验收明细账生成的完整内容；检查是否另加预算文案或改写明细"
    return None


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print("用法：budget_integrity.py <预算明细.json> <路书.html> [trip_data.json]")
        sys.exit(2)
    with open(sys.argv[1], encoding="utf-8") as f:
        summary = json.load(f)
    expected_html = None
    if len(sys.argv) == 4:
        from gen_roadbook import r_cost
        with open(sys.argv[3], encoding="utf-8") as f:
            data = json.load(f)
        problems = notes_issues(data)
        if problems:
            where, message = problems[0]
            print("FAIL: 成品预算对账：" + where + "：" + message)
            sys.exit(1)
        expected_html = r_cost(data)
    with open(sys.argv[2], encoding="utf-8") as f:
        err = visible_budget_issue(summary, f.read(), expected_html)
    if err:
        print("FAIL: 成品预算对账：" + err)
    else:
        print("PASS: 成品预算主案合计与明细账金额、币种一致" +
              ("；预算区无额外手写内容" if expected_html is not None else ""))
    sys.exit(1 if err else 0)
