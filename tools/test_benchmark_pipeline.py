# -*- coding: utf-8 -*-
"""Test benchmark transformations and reporting without changing quality gates."""
import copy
import json
from pathlib import Path
import unittest
from benchmark_pipeline import COMBOS, STEPS, combo_name, make_variant, summarize, validate_source

ROOT = Path(__file__).resolve().parents[1]


class BenchmarkTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "fixtures/demo/demo_full.json").read_text(encoding="utf-8"))
        self.data["image_options"] = {"map": True, "photo": True}
        self.data["map_spec"] = {"maps": {
            "overview": {"target": {"figure": True}},
            **{"day%d" % d["day"]: {"target": {"day": d["day"]}} for d in self.data["days"]}}}

    def test_four_variants_preserve_business_data(self):
        validate_source(self.data)
        frozen = copy.deepcopy(self.data)
        for m, ph in COMBOS:
            with self.subTest(combo=combo_name(m, ph)):
                variant = make_variant(self.data, m, ph)
                self.assertEqual(variant["image_options"], {"map": m, "photo": ph})
                self.assertEqual("map_spec" in variant, m)
                for before, after in zip(self.data["days"], variant["days"]):
                    self.assertEqual(before["slots"], after["slots"])
                    self.assertEqual(bool(after.get("photos_html")), ph)
                for field in ("expenses", "tickets", "transports", "meals", "stays"):
                    self.assertEqual(variant[field], self.data[field])
                self.assertEqual(variant["meta"]["pax"], self.data["meta"]["pax"])
        self.assertEqual(self.data, frozen)

    def test_reject_unprepared_source(self):
        for kind in ("missing_map", "missing_photo", "disabled"):
            bad = copy.deepcopy(self.data)
            if kind == "missing_map":
                bad["map_spec"]["maps"].pop("overview")
            elif kind == "missing_photo":
                bad["days"][0].pop("photos_html")
            else:
                bad["image_options"]["map"] = False
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                validate_source(bad)

    def test_incomplete_or_failed_comparison_not_reported(self):
        rows = [{"combo": "M0P0", "status": "failed", "wall_seconds": 1.0}]
        self.assertIsNone(summarize(rows, 1)["median_wall_deltas_seconds"])

    def test_complete_matrix_preserves_null_for_skipped_map(self):
        # Artificial numbers test math only; never publish as benchmark observations.
        rows = []
        for m, ph in COMBOS:
            timing = {k: {"seconds": None if k == "map" and not m else 1.0} for k in STEPS}
            rows.append({"combo": combo_name(m, ph), "status": "diagnostic_skip",
                         "wall_seconds": 10.0 + 3*m + 2*ph, "steps": timing})
        result = summarize(rows, 1)
        self.assertIsNone(result["combinations"]["M0P0"]["median_steps"]["map"])
        self.assertEqual(result["median_wall_deltas_seconds"]["map_without_photo"], 3.0)
        self.assertEqual(result["median_wall_deltas_seconds"]["photo_with_map"], 2.0)
        rows[0]["status"] = "mechanical_ok"
        self.assertIsNone(summarize(rows, 1)["median_wall_deltas_seconds"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
