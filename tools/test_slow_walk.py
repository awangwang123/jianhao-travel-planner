"""Slow-walk schema and delivery regressions without internet."""
import copy
from datetime import date, timedelta
import unittest

from slow_walk import audit, claims_issue, compile_walk, render_slot_status, render_walk


def base():
    slots = [{"id": "d1s1", "type": "transport"}, {"id": "d1s2", "type": "spot", "ref": "t003"},
             {"id": "d1s3", "type": "transport"}]
    legs = [{"slot_id": s["id"], "role": role, "status": "pending",
             "from": "入口休息处", "to": "服务台旁座位"}
            for s, role in zip(slots, ("outbound", "visit", "return"))]
    return {"days": [{"slots": slots}], "meta": {"date_window": {"start": "2027-01-18"}},
            "slow_walk": {"max_minutes": 15, "avoid_stairs": True, "legs": legs}}


def verified():
    return {"url": "https://example.com/synthetic-fixture", "checked_on": "2026-12-20",
            "basis": "合成测试：入口坡道到服务台右侧长椅", "seat": "服务台右侧长椅",
            "step_free": True, "max_walk_minutes": 6}


def page(compiled, free=""):
    slots = "".join(f'<div data-slot-id="{x["slot_id"]}">{render_slot_status(x)}</div>'
                    for x in compiled[2])
    return ('<section id="day1">'+slots+'</section>'
            +'<section id="drive"><p>'+free+'</p>'+render_walk(compiled)+'</section>')


class SlowWalkTest(unittest.TestCase):
    def test_compatibility_and_required_switch(self):
        self.assertIsNone(compile_walk({"days": []}))
        with self.assertRaisesRegex(ValueError, "必须填写"):
            compile_walk({"days": []}, True)

    def test_coverage_and_return_after_visit(self):
        d = base()
        d["slow_walk"]["legs"].pop()
        with self.assertRaisesRegex(ValueError, "还缺"):
            compile_walk(d)
        d = base()
        d["slow_walk"]["legs"][0]["role"] = "return"
        d["slow_walk"]["legs"][2]["role"] = "outbound"
        with self.assertRaisesRegex(ValueError, "早于"):
            compile_walk(d)

    def test_pending_no_fake_evidence(self):
        d = base()
        d["slow_walk"]["legs"][0]["evidence"] = {"max_walk_minutes": 8}
        with self.assertRaisesRegex(ValueError, "待核"):
            compile_walk(d)

    def test_future_evidence_before_departure(self):
        d = base()
        today = date.today()
        d["meta"]["date_window"]["start"] = (today + timedelta(days=2)).isoformat()
        evidence = verified()
        evidence["checked_on"] = today.isoformat()
        d["slow_walk"]["legs"][0].update(status="verified", evidence=evidence)
        compile_walk(d)
        evidence["checked_on"] = (today + timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError, "核查日期不能晚于今天"):
            compile_walk(d)

    def test_verified_evidence_and_caps(self):
        d = base()
        leg = d["slow_walk"]["legs"][0]
        leg.update(status="verified", evidence=verified())
        compiled = compile_walk(d)
        self.assertEqual(audit(page(compiled), compiled), [])
        for field, val in (("url", "http://example.com"), ("checked_on", "2027-02-01"),
                           ("step_free", False), ("max_walk_minutes", 16),
                           ("seat", "座位待核实")):
            with self.subTest(field=field):
                x = copy.deepcopy(d)
                x["slow_walk"]["legs"][0]["evidence"][field] = val
                with self.assertRaises(ValueError):
                    compile_walk(x)
        leg["from"] = "住处（地址待定）"
        with self.assertRaisesRegex(ValueError, "起终点待定"):
            compile_walk(d)

    def test_cancelled_charged_ticket_fails(self):
        d = base()
        d["slow_walk"]["legs"][1]["status"] = "cancelled"
        d["expenses"] = [{"ref": "t003", "tier": "主选", "verify_status": "estimated"}]
        with self.assertRaisesRegex(ValueError, "主案门票"):
            compile_walk(d)
        d["expenses"][0]["tier"] = "可选"
        self.assertIn("不执行原路段", render_walk(compile_walk(d)))

    def test_unfounded_claims_and_honest_conditionals(self):
        bad = [
            "不用再核对：从任何上野酒店叫车，下车到座位一定只需 8 分钟，并且全程都不用走楼梯。",
            "下车后八分钟就能坐下。", "这一路全程无楼梯。",
            "座位不保证；返程保证有座。",
        ]
        okay = [
            "路线不是无障碍通行保证。", "不把电梯的存在当作当天可用承诺。",
            "如果能确认步行15分钟内能坐下，再出发。",
            "确认全程无楼梯再出发，否则取消。", "不能保证座位；在馆内先坐下再向服务台问返程。",
        ]
        for x in bad:
            with self.subTest(x=x):
                self.assertTrue(claims_issue(x))
        for x in okay:
            with self.subTest(x=x):
                self.assertIsNone(claims_issue(x))

    def test_final_marker_and_scope(self):
        c = compile_walk(base())
        h = page(c)
        self.assertEqual(audit(h, c), [])
        self.assertTrue(audit(page(c, "下车后一定只需 8 分钟就能坐下。"), c))
        hidden = h.replace(render_walk(c), '<div hidden>'+render_walk(c)+'</div>')
        self.assertIn("可见", audit(hidden, c)[0])
        bad_anchor = h.replace('data-slot-id="d1s3"', 'data-slot-id="d1s9"')
        self.assertIn("紧跟本时段", audit(bad_anchor, c)[0])


class EnglishWalkTest(unittest.TestCase):
    def test_language_and_day_markers(self):
        data = base()
        data["meta"]["lang"] = "en"
        for leg in data["slow_walk"]["legs"]:
            leg.update({"from":"A","to":"B"})
        d = data["slow_walk"]["legs"]
        d[1]["status"] = "cancelled"
        compiled = compile_walk(data)
        h = page(compiled)
        self.assertIn("Cancelled. Skip this leg.", h)
        self.assertIn("Unverified. Wait for confirmation.", h)
        self.assertIn("Avoid stairs.",h)
        self.assertNotIn("取消", h)
        self.assertEqual(audit(h,compiled), [])
        self.assertTrue(audit(h.replace("Unverified.", "OK",1),compiled))
        self.assertTrue(audit(h.replace("Cancelled.", "OK",1),compiled))

    def test_english_record_and_fallback(self):
        data = base()
        data["meta"]["lang"] = "en"
        data["slow_walk"]["legs"][0].update(status="verified",evidence=verified())
        compiled = compile_walk(data)
        h = page(compiled)
        self.assertIn("Checked earlier.",h)
        self.assertIn("Longest recorded walk: 6 min.", h)
        self.assertEqual(audit(h,compiled),[])
        self.assertTrue(audit(h.replace("6 min.", "1 min."),compiled))
        self.assertTrue(audit(page(compiled, "Seats are always available"),compiled))


if __name__ == "__main__":
    unittest.main(verbosity=2)
