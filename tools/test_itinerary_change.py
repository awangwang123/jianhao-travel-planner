"""Regression tests for declared venue replacement, run by CI without network/Pillow."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from itinerary_change import audit, compile_records

HERE = Path(__file__).resolve().parent
OLD = "SHIBUYA SKY"
NEW = "浅草文化观光中心"
NOTE = f"备选：同行人同意且重新核实后才去 {OLD}，不计入主预算。"
FALLBACK = "🛟当日 Plan B：" + NOTE


def trip(notes=()):
    return {
        "days": [{"slots": [{"id": "d1s3", "type": "spot"}]}],
        "itinerary_changes": [{"removed_aliases": [OLD, "涩谷天空展望台"], "replacement_aliases": [NEW],
                               "replacement_slot": "d1s3", "allowed_notes": list(notes)}],
    }


def render(day_extra="", rest="", slot_text=NEW):
    return f'<section id="day1"><div data-slot-id="d1s3">{slot_text}</div>{day_extra}</section>{rest}'


class ChangeTest(unittest.TestCase):
    def test_accept_clean_but_not_name_only_in_attribute(self):
        m = compile_records(trip())
        self.assertEqual(audit(render(), m), [])
        self.assertTrue(audit(render(slot_text=f'<img alt="{NEW}">'), m))

    def test_name_with_wide_chars_inline_tags_and_svg_or_alt(self):
        m = compile_records(trip())
        for bad in ('<p>去 ＳＨＩＢＵＹＡ <b>ＳＫＹ</b></p>',
                    f'<svg><text>涩谷天空展望台</text></svg>',
                    f'<img alt="{OLD} 旧图片">', f'<a title="{OLD}">看图</a>'):
            with self.subTest(bad=bad):
                self.assertIn("#overview", audit(render(rest=f'<section id="overview">{bad}</section>'), m)[0])
        self.assertTrue(audit(f'<title>{OLD}</title>{render()}', m))
        self.assertEqual(audit(render(rest='<section id="drive"><p>涩谷站与涩谷区是地名。</p></section>'), m), [])

    def test_fallback_needs_exact_text_and_location(self):
        m = compile_records(trip([{"section": "day1", "text": FALLBACK}]))
        valid = f'<div data-itinerary-role="planb">{FALLBACK}</div>'
        self.assertEqual(audit(render(day_extra=valid), m), [])
        self.assertTrue(audit(render(day_extra=f'<p>{FALLBACK}</p>'), m))
        self.assertTrue(audit(render(day_extra=valid + f'<div data-slot-id="d1s4">{FALLBACK}</div>'), m))
        self.assertTrue(audit(render(day_extra=valid * 2), m))

    def test_limits_and_invalid_manifests(self):
        self.assertEqual(compile_records({"days": []}), [])
        with self.assertRaisesRegex(ValueError, "必须填写"):
            compile_records({"days": []}, required=True)
        for key, value in (("replacement_slot", "missing"), ("removed_aliases", [OLD, OLD.lower()]),
                           ("replacement_aliases", [OLD]), ("allowed_notes", [{"section": "drive", "text": NOTE}])):
            with self.subTest(key=key):
                d = trip()
                d["itinerary_changes"][0][key] = value
                with self.assertRaises(ValueError):
                    compile_records(d)
        broken = trip()
        broken["itinerary_changes"] = None
        with self.assertRaises(ValueError):
            compile_records(broken)

    def test_full_pipeline_integration(self):
        base = json.loads((HERE.parent / "fixtures" / "revision_regression.json").read_text(encoding="utf-8"))
        base["image_options"] = {"map": False, "photo": False}
        for day in base["days"]:
            day.pop("svg_html", None)
            day.pop("photos_html", None)
        base.get("overview_structured", {}).pop("figure_html", None)
        case = trip()["itinerary_changes"][0]
        with tempfile.TemporaryDirectory() as d:
            inp = Path(d) / "input.json"
            for label, manifest, stale, expect, diagnostic in (
                ("normal", False, False, 0, "[SKIP] 未声明换点"),
                ("missing", False, False, 1, "[FAIL] V32"),
                ("correct", True, False, 0, "[PASS] 换点复核"),
                ("declared", True, False, 0, "[PASS] 换点复核"),
                ("stale", True, True, 1, "[FAIL] #overview"),
            ):
                with self.subTest(label=label):
                    out = Path(d) / (label + ".html")
                    data = copy.deepcopy(base)
                    if manifest:
                        data["itinerary_changes"] = [case]
                    if stale:
                        data["overview_structured"]["leads"].append(f"周一仍去 {OLD}。")
                    inp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    cmd = [sys.executable, str(HERE / "pipeline.py"), "full", str(inp), str(out)]
                    if label not in {"normal", "declared"}:
                        cmd += ["--require-change"]
                    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", timeout=30)
                    self.assertEqual(p.returncode, expect, p.stdout)
                    self.assertIn(diagnostic, p.stdout)
                    if label == "missing":
                        self.assertIn("换景点复核：", p.stdout)
                        self.assertNotIn("预算数量口径：", p.stdout)
                    self.assertEqual(out.exists(), expect == 0, p.stdout)



class LinkageTest(unittest.TestCase):
    @staticmethod
    def sample():
        return {
            "days": [
                {"day": 1, "slots": [
                    {"id": "d1s1", "type": "meal", "t": "12:00", "ref": "m001", "text": "Lunch"},
                    {"id": "d1s2", "type": "spot", "t": "13:10", "ref": "t001", "text": "Garden"}],
                 "meals": {"午餐": "m001"}, "cam": [{"spot": "Pond", "slot_ref": "d1s2"}]},
                {"day": 2, "slots": [{"id": "d2s1", "type": "spot", "t": "10:00"}]}],
            "tickets": [{"id": "t001", "name": "Garden", "applicability": {"entry_window": ["13:10", "13:30"]}}],
            "map_spec": {"maps": {"walk": {"target": {"day": 1},
                "points": [{"key": "p", "label": "1 Garden", "slot_refs": ["d1s2"]}],
                "list": [{"place": "1 Park", "ev": [{"t": "d1s2"}]}]}}}}

    def check(self, data, old=None):
        from validate_trip_data import V, check_revision
        with tempfile.TemporaryDirectory() as d:
            before = Path(d) / "old.json"
            if old:
                before.write_text(json.dumps(old), encoding="utf-8")
            v = V()
            check_revision(data, v, ["--previous", str(before)] if old else [], "current.json")
            return v.fails

    def test_appointment_and_legacy_meals(self):
        x = self.sample()
        self.assertFalse(self.check(x))
        slots = x["days"][0]["slots"]
        slots[0].pop("ref")
        slots[1]["t"] = "13:30"
        self.assertFalse(self.check(x))
        for bad in ("13:31", "13:09", "25:00"):
            slots[1]["t"] = bad
            self.assertIn("V34", self.check(x))
        x["tickets"][0]["applicability"].clear()
        slots[1]["t"] = "11:30"
        self.assertIn("V34", self.check(x))
        x["meta"] = {"timezones": ["A", "B"]}
        self.assertFalse(self.check(x))
        slots[0]["ref"] = "m002"
        self.assertIn("V34", self.check(x))

    def test_maps_and_camera(self):
        x = self.sample()
        m = x["map_spec"]["maps"]["walk"]
        m["list"][0]["ev"][0]["t"] = "d1s1"
        self.assertIn("V34", self.check(x))
        m["list"][0].update(place="Park", point_key="p")
        self.assertIn("V34", self.check(x))
        m["list"][0]["ev"][0]["t"] = "d1s2"
        self.assertFalse(self.check(x))
        m["points"][0]["slot_refs"] = ["d2s1"]
        self.assertIn("V34", self.check(x))
        x = self.sample()
        x["days"][0]["cam"][0]["slot_ref"] = "d1s1"
        self.assertIn("V34", self.check(x, self.sample()))

    def test_unlabelled_overview_time_change(self):
        x = self.sample()
        m = x["map_spec"]["maps"]["walk"]
        m["target"] = {"figure": True}
        m["list"][0]["place"] = "Park"
        before = copy.deepcopy(x)
        m["list"][0]["ev"][0]["t"] = "d1s1"
        self.assertIn("V34", self.check(x, before))
        m["list"][0]["point_key"] = "p"
        self.assertIn("V34", self.check(x, before))
        m["points"][0]["slot_refs"] = ["d1s1"]
        self.assertFalse(self.check(x, before))

    def test_previous_and_deleted_slot(self):
        x = self.sample()
        x["days"][0]["slots"][1]["text"] = "Free time"
        self.assertIn("V34", self.check(x, self.sample()))
        x["days"][0]["slots"].pop()
        x["days"][0]["cam"].clear()
        del x["map_spec"], x["tickets"]
        self.assertIn("V34", self.check(x, self.sample()))
        row = {"removed_slot": "d1s2", "removed_aliases": ["Garden"]}
        x["itinerary_changes"] = [row]
        self.assertFalse(self.check(x, self.sample()))
        records = compile_records(x, True)
        self.assertFalse(audit(render(), records))
        self.assertTrue(audit(render('<img alt="Garden">'), records))
        row["removed_aliases"] = ["Other"]
        self.assertIn("V34", self.check(x, self.sample()))
        row["replacement_aliases"] = ["Museum"]
        self.assertRaises(ValueError, compile_records, x)

    def test_baggage_buffer(self):
        from validate_trip_data import check_connections, V
        x = {"days": [{"slots": [{"id": "s"+str(i), "t": t}
                                 for i, t in enumerate(["10:00", "12:00", "12:10", "13:00"])]}],
             "connections": [{"drop_slot": "s0", "ready_slot": "s1", "depart_slot": "s2",
                              "arrive_slot": "s3", "min_ready_minutes": 10}]}
        v = V()
        check_connections(x, v)
        self.assertFalse(v.fails)
        for field, value in [("min_ready_minutes", 11), ("min_ready_minutes", True), ("drop_slot", "s3")]:
            y, v = copy.deepcopy(x), V()
            y["connections"][0][field] = value
            check_connections(y, v)
            self.assertIn("V33", v.fails)

    def test_visible_budget_after_removal(self):
        from validate_trip_data import budget_calc
        from itinerary_change import check_budget_references
        from gen_roadbook import r_cost
        x = json.loads((HERE.parent / "fixtures" / "demo" / "demo_en.json").read_text(encoding="utf-8"))
        values = {}
        r_cost(x, values)
        self.assertEqual(set(values), {"{budget_total}", "{budget_per_person}", "{budget_people}"})
        old = {"meta": {"pax": {"adults": 2}}, "expenses": [
            {"amount_min": 700, "amount_max": 1000, "currency": "CNY", "qty": 1, "unit": "每人",
             "tier": "主选", "verify_status": "estimated", "pay_status": "待付"}]}
        new = copy.deepcopy(old)
        new["expenses"] = []
        new["overview_structured"] = {"leads": ["<b>CNY 1,400–2,000</b>"]}
        new["tips_structured"] = {"tips": ["总计 1400~2000 元"]}
        issues = []
        check_budget_references(old, new, budget_calc, lambda path, message: issues.append(path))
        self.assertEqual(issues, ["overview_structured.leads[0]", "tips_structured.tips[0]"])

    def test_previous_all_entries_and_preserve_last_good_page(self):
        x = json.loads((HERE.parent / "fixtures" / "revision_regression.json").read_text(encoding="utf-8"))
        x["image_options"] = {"map": False, "photo": False}
        for day in x["days"]:
            day.pop("svg_html", None)
            day.pop("photos_html", None)
        x.get("overview_structured", {}).pop("figure_html", None)
        with tempfile.TemporaryDirectory() as d:
            def call(tool, *args):
                return subprocess.run([sys.executable, str(HERE / tool), *map(str, args)], cwd=d,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      encoding="utf-8", timeout=45)
            src = Path(d) / "current.json"
            old = Path(d) / "old file.json"
            out = Path(d) / "page.html"
            old.write_text(json.dumps(x), encoding="utf-8")
            src.write_bytes(old.read_bytes())
            for tool, args in (("pipeline.py", ["outline", src]), ("pipeline.py", ["validate", src]),
                               ("pipeline.py", ["full", src, out]), ("validate_trip_data.py", [src])):
                result = call(tool, *args, "--previous", src)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("V34", result.stdout)
            ok = call("pipeline.py", "full", src, out, "--previous", old)
            self.assertEqual(ok.returncode, 0, ok.stdout)
            summary = Path(str(out) + ".交付摘要.md")
            saved = (out.read_bytes(), summary.read_bytes())
            x["itinerary_changes"] = trip()["itinerary_changes"]
            x["overview_structured"]["leads"].append(OLD)
            src.write_text(json.dumps(x), encoding="utf-8")
            bad = call("pipeline.py", "full", src, out, "--previous", old, "--require-change")
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("[FAIL] #overview", bad.stdout)
            self.assertEqual(saved, (out.read_bytes(), summary.read_bytes()))
            self.assertFalse(list(Path(d).glob(".roadbook-????????")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
