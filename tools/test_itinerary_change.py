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


if __name__ == "__main__":
    unittest.main(verbosity=2)
