"""中英文入口、预算、机位与接驳反例。需浏览器的项目由 ROADBOOK_VISUAL_TEST=1 显式开启。"""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from validate_trip_data import V, check_connections

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEMO = ROOT / "fixtures/demo/demo_full.json"


def command(tool, *args):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / (tool + ".py")), *map(str, args)],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8")


def connection():
    return {
        "days": [{"day": 1, "slots": [{"id": "d1s%d" % i, "t": time, "text": "", "type": "transport"}
                                      for i, time in enumerate(("13:00", "13:40", "14:20", "14:45", "15:00"))]}],
        "transports": [{"id": "tr001", "applicability": {"dep_time": "13:00", "arr_time": "14:20"}}],
        "connections": [{"tr_ref": "tr001", "depart_slot": "d1s0", "via_slots": ["d1s1"],
                         "arrive_slot": "d1s2", "gate_slot": "d1s3", "onward_slot": "d1s4",
                         "min_buffer_minutes": 40, "min_travel_minutes": 80}]}


class Travel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.source = self.path / "trip.json"
        self.book = self.path / "book.html"

    def save(self, d):
        self.source.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")


    def test_date_and_fixed_language(self):
        from gen_roadbook import checked_iso
        for label in ("30 Dec 2026","December 30, 2026","2026年12月30日","2026/12/30","2026-12-30"):
            self.assertEqual(checked_iso(label),"2026-12-30")
        for bad in ("2026-02-29", "30/12/26", "2026-13-10", "today"):
            with self.assertRaises(ValueError):
                checked_iso(bad)
        data = json.loads((ROOT / "fixtures/demo/demo_en.json").read_text(encoding="utf8"))
        data["meta"].update(demo=False, checked_at_label="30 Dec 2026")
        self.save(data)
        rc = command("pipeline", "full", self.source, self.book)
        self.assertEqual(rc.returncode,0,rc.stdout[-700:])
        original = self.book.read_text(encoding="utf8")
        self.assertIn("Info checked 2026-12-30",original)
        self.assertNotIn("trigger.dataset.enlarge",original)
        for problem in ("信息 2026年12月30日 实查", "Info checked 2026-12-29", "Info checked 2026-02-29"):
            self.book.write_text(original.replace("Info checked 2026-12-30",problem),encoding="utf8")
            rc = command("checklist",self.book)
            self.assertNotEqual(rc.returncode,0,rc.stdout[-320:])
            self.assertIn("侧栏",rc.stdout)

    def test_new_default_and_english(self):
        for lang in ["en", "zh"]:
            args = ["--lang", lang] if lang == "en" else []
            p = command("pipeline", "new", "Sample", "--days", 3, "--start", "2027-03-16",
                        "--dir", self.path, *args)
            self.assertEqual(p.returncode, 0, p.stdout[-500:])
            obj = json.loads((self.path / "trip_data.json").read_text(encoding="utf8"))
            self.assertEqual(obj["meta"]["lang"], lang)
            self.assertEqual(obj["days"][0]["weekday"], "Tue" if lang == "en" else "二")

    def test_english_example_round_trip(self):
        p = command("pipeline", "full", ROOT / "fixtures/demo/demo_en.json", self.book)
        self.assertEqual(p.returncode, 0, p.stdout[-1000:])
        page = self.book.read_text(encoding="utf8")
        for text in ("Itinerary", "Budget", "Willow Quay", "柳湾镇", ">580<", ">290<", "Lodging 260 CNY",
                     "image-options: map=off photo=off", "Demo data"):
            self.assertIn(text, page, text)
        self.book.write_text(page.replace("hospital emergency department", "information desk")
                             .replace("hospital details", "contact details"), encoding="utf8")
        p = command("checklist", self.book)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("应急无医疗落点", p.stdout)

    @unittest.skipUnless(os.getenv("ROADBOOK_VISUAL_TEST") == "1", "需浏览器")
    def test_visual_photo_off_and_on(self):
        p = command("pipeline", "full", ROOT / "fixtures/demo/demo_en.json", self.book)
        self.assertEqual(p.returncode, 0, p.stdout[-1200:])
        p = command("checklist", self.book, "--visual")
        self.assertEqual(p.returncode, 0, p.stdout[-1600:])
        self.assertIn("[SKIP] 图渲染", p.stdout)
        self.assertNotIn("页面 0 张", p.stdout)
        page = self.book.read_text(encoding="utf8")
        self.book.write_text(page.replace("map=off photo=off", "map=off photo=on"), encoding="utf8")
        p = command("checklist", self.book)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("[FAIL] 配图", p.stdout)

    def test_controls_and_camera(self):
        d = json.loads(DEMO.read_text(encoding="utf8"))
        d["meta"]["lang"] = "en"
        day = d["days"][0]
        cam = day["cam"][0]
        slot = next(s for s in day["slots"] if s["id"] == cam["slot_ref"])
        cam["time"] = "00:01"
        slot["t"] = "14:37"
        self.save(d)
        p = command("gen_roadbook", self.source, self.book)
        self.assertEqual(p.returncode, 0, p.stdout[-500:])
        page = self.book.read_text(encoding="utf8")
        for text in ('lang="en"', '>Overview<', '>Budget<', '>Menu<', 'Total CNY', 'Per person CNY',
                     'Largest cost', 'Time: 14:37 |', 'Reading tools'):
            self.assertTrue(text in page, text)
        self.assertFalse(any(w in page for w in ("Time: 00:01", ">预算<", "合计 CNY")))
        cam.pop("time")
        slot["t"] = "14:41"
        self.save(d)
        self.assertEqual(command("gen_roadbook", self.source, self.book).returncode, 0)
        self.assertTrue("Time: 14:41 |" in self.book.read_text(encoding="utf8"))
        ledger = self.path / "ledger.json"
        verified = command("validate_trip_data", self.source, "--strict-budget", "--budget-out", ledger)
        self.assertEqual(verified.returncode, 0, verified.stdout[-1200:])
        checked = command("budget_integrity", ledger, self.book, self.source)
        self.assertEqual(checked.returncode, 0, checked.stdout[-500:])
        text = self.book.read_text(encoding="utf8")
        self.book.write_text(text.replace("Total CNY", "Total EUR"), encoding="utf8")
        self.assertNotEqual(command("budget_integrity", ledger, self.book, self.source).returncode, 0)

    def test_legacy_chinese_menu_or_budget_in_english(self):
        d = json.loads(DEMO.read_text(encoding="utf8"))
        d["meta"]["lang"] = "en"
        self.save(d)
        self.assertEqual(command("gen_roadbook", self.source, self.book).returncode, 0)
        page = self.book.read_text(encoding="utf8")
        self.book.write_text(page.replace(">Budget<", ">预算<").replace("Per person CNY", "人均 CNY"), encoding="utf8")
        result = command("checklist", self.book)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("英文目录缺少 Budget", result.stdout)
        self.assertIn("英文预算标签缺失", result.stdout)

    def test_transfer_direction_and_buffer(self):
        for patch in ({}, {"via_slots": ["missing"]}, {"via_slots": ["d1s0"]},
                      {"min_buffer_minutes": 41}, {"min_buffer_minutes": True},
                      {"min_travel_minutes": 81}, {"gate_slot": "d1s4"}, {"arrive_slot": "d1s1"}):
            d = connection()
            d["connections"][0].update(patch)
            v = V()
            with redirect_stdout(io.StringIO()):
                check_connections(d, v)
            self.assertEqual(bool(v.fails), bool(patch), patch)

    def test_wrong_train_time_blocks_both_entries(self):
        d = json.loads(DEMO.read_text(encoding="utf8"))
        d["connections"] = connection()["connections"]
        d["connections"][0]["arrive_slot"] = "missing"
        self.save(d)
        for tool, args in (("pipeline", ("outline", self.source)), ("validate_trip_data", (self.source,))):
            p = command(tool, *args)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("[FAIL] V33", p.stdout)

    def test_changed_arrival_no_longer_matches(self):
        d = connection()
        d["transports"][0]["applicability"]["arr_time"] = "14:25"
        v = V()
        with redirect_stdout(io.StringIO()):
            check_connections(d, v)
        self.assertIn("V33", v.fails)

    def test_map_overlap_before_tiles(self):
        from route_map import plan_labels
        spec = {"bbox": [120.1,30.2,120.15,30.25],"z":14,
                "points":[dict(key=key,lonlat=[120.125,30.225],anchor="start",label=key)
                          for key in ["Alpha","Bravo"]]}
        item = {"meta":{"lang":"en"},"map_spec":{"maps":{"guide":spec}}}
        self.save(item)
        p = command("map_preflight", self.source)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("重叠", p.stdout)
        spec["points"].pop()
        self.assertIn("guide", plan_labels(item))
        spec["note1"] = "place " * 80
        with self.assertRaises(ValueError):
            plan_labels(item)

    @unittest.skipUnless(os.getenv("ROADBOOK_VISUAL_TEST") == "1", "需 Edge 和 Playwright")
    def test_phone_fields_and_controls(self):
        from playwright.sync_api import sync_playwright
        d = json.loads(DEMO.read_text(encoding="utf8"))
        d["meta"]["lang"] = "en"
        self.save(d)
        output = command("gen_roadbook", self.source, self.book)
        self.assertEqual(output.returncode, 0, output.stdout[-300:])
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge")
            page = browser.new_page(offline=True, viewport={"width": 320, "height": 740})
            page.set_default_timeout(4000)
            page.goto(self.book.as_uri())
            page.evaluate("scrollTo({top:2400,behavior:'instant'})")
            page.wait_for_timeout(350)
            self.assertEqual(page.locator(".toolbar:visible, #backtop:visible").count(), 0)
            page.locator("#mtnTocBtn").click()
            self.assertEqual(page.locator("#mtnTocMenu .toolbar button:visible").count(), 4)
            page.locator('#mtnTocMenu a[href="#cost"]').click()
            page.wait_for_timeout(1200)
            labels = page.locator("#cost .field-key:visible").all_inner_texts()
            self.assertEqual(labels[:3], ["Item", "Estimate (CNY)", "Notes / source"])
            self.assertTrue(page.evaluate("""[...document.querySelectorAll('#cost .field-key, #cost .field-value')]
                  .every(el=>el.scrollWidth<=el.clientWidth+1)"""))
            page.set_viewport_size({"width": 1280, "height": 900})
            page.locator("body > .toolbar").wait_for()
            self.assertEqual(page.locator(".field-key:visible").count(), 0)
            self.assertEqual(page.locator("#cost th:visible").count(), 3)
            browser.close()

    @unittest.skipUnless(os.getenv("ROADBOOK_VISUAL_TEST") == "1", "需 Edge 和 Playwright")
    def test_bad_headers_map_and_footer(self):
        page = (ROOT / "preview/yunxi-3days.html").read_text(encoding="utf8")
        inject = """<div style="width:70px;overflow:hidden"><table style="width:60px;table-layout:fixed">
        <tr><th style="white-space:nowrap;overflow:hidden">An impossibly wide mobile heading</th></tr>
        </table></div><svg class="zoomable" width="200" height="100" viewBox="0 0 200 100">
        <text x="10" y="50">Overlap</text><text x="10" y="50">Second</text></svg>
        <div class="toolbar" style="display:block;position:fixed;bottom:0">fixed</div>"""
        self.book.write_text(page.replace("</main>", inject + "</main>"), encoding="utf8")
        p = command("checklist", self.book, "--visual")
        self.assertNotEqual(p.returncode, 0)
        for label in ("表头", "文字重叠", "悬浮遮挡"):
            self.assertIn(label, p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
