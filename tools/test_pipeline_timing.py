# -*- coding: utf-8 -*-
"""Subprocess regressions using the tagged offline fixture and isolated timer state."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class TimingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copytree(ROOT / "tools", self.root / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", ".timer_state.json", "timer_records.jsonl"))
        shutil.copytree(ROOT / "assets", self.root / "assets")

    def invoke(self, tool, *args):
        return subprocess.run([sys.executable, str(self.root / "tools" / tool), *map(str, args)],
                              cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", timeout=90,
                              env=dict(os.environ, PYTHONIOENCODING="utf-8"))

    def test_mixed_timer_list(self):
        for args in [("start", "ordinary"), ("end", "ordinary"),
                     ("stage", "research"), ("stage", "render")]:
            r = self.invoke("timer.py", *args)
            self.assertEqual(r.returncode, 0, r.stdout)
        # Legacy stage schema deliberately omits tag and start.
        log = self.root / "tools" / "timer_records.jsonl"
        rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["type"], "stage")
        for command in ("list", "listall"):
            with self.subTest(command=command):
                res = self.invoke("timer.py", command)
                self.assertEqual(res.returncode, 0, res.stdout)
                self.assertIn("ordinary", res.stdout)
                self.assertIn("research", res.stdout)
                self.assertIn(rows[-1]["end"], res.stdout)
        res = self.invoke("timer.py", "report")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("research", (self.root / "计时汇总.md").read_text(encoding="utf-8"))

    def test_summary_timer_and_consistency(self):
        data = self.root / "trip.json"
        shutil.copy2(ROOT / "fixtures" / "demo" / "demo_full.json", data)
        out = self.root / "book.html"
        for stage in ("research", "render"):
            self.assertEqual(self.invoke("timer.py", "stage", stage).returncode, 0)
        log = self.root / "tools" / "timer_records.jsonl"
        with log.open("a", encoding="utf-8") as fh:
            fh.write("not valid JSON\n")
        res = self.invoke("pipeline.py", "full", data, out)
        self.assertEqual(res.returncode, 0, res.stdout)
        summary = Path(str(out) + ".交付摘要.md").read_text(encoding="utf-8")
        with self.subTest("timer record"):
            self.assertIn("full:book", summary)
            self.assertIn("stage research", summary)
            self.assertRegex(summary, r"full:book[^\n]*OK")
        with self.subTest("consistency"):
            self.assertRegex(summary, r"\| 版式闸 consistency \| [0-9.]+s \|")
        self.assertIn("FAIL 0", summary)

    def test_only_explicit_no_photo_is_exempt(self):
        from unittest.mock import patch
        import pipeline
        for name, detail, missing in [
            ("图渲染", "不适用（本册关闭照片且无照片残留）", 0),
            ("图渲染", "未找到浏览器", 1),
            ("视觉项", "未加 --visual", 1),
        ]:
            output = f"[SKIP] {name} | {detail}\r\n结果: 1 项 | FAIL 0 | WARN 0 | SKIP 1\n"
            stub = subprocess.CompletedProcess([], 0, output.encode("utf-8"), b"")
            items = []
            with patch.object(pipeline.subprocess, "run", return_value=stub):
                pipeline.run("checklist", [], timing=items, step_id="checklist")
            self.assertEqual(items[0]["checklist"]["unverified_skip"], missing)

    def test_timing_json_and_failure(self):
        data = self.root / "trip.json"
        shutil.copy2(ROOT / "fixtures" / "demo" / "demo_full.json", data)
        out = self.root / "book.html"
        timing = self.root / "timings.json"
        res = self.invoke("pipeline.py", "full", data, out, "--timings-json", timing)
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertTrue(timing.is_file(), res.stdout)
        record = json.loads(timing.read_text(encoding="utf-8"))
        self.assertEqual(record["outcome"], "OK")
        steps = {s["step"]: s for s in record["steps"]}
        self.assertEqual(steps["map"]["status"], "config_skipped")
        self.assertIsNone(steps["map"]["seconds"])
        self.assertGreater(steps["consistency"]["seconds"], 0)
        self.assertGreater(steps["checklist"]["seconds"], 0)
        self.assertEqual(steps["checklist"]["status"], "ok")
        self.assertEqual(steps["checklist"]["checklist"]["unverified_skip"], 1)
        self.assertIn("导览图真底图", steps["checklist"]["checklist"]["config_skips"])
        self.assertGreaterEqual(record["gates_wall_seconds"], sum(s["seconds"] or 0 for s in steps.values()) - 0.00001)
        bad = self.root / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        bad_html = self.root / "bad.html"
        bad_timing = self.root / "bad-timing.json"
        fail = self.invoke("pipeline.py", "full", bad, bad_html, "--timings-json", bad_timing)
        self.assertNotEqual(fail.returncode, 0)
        self.assertFalse(bad_html.exists())
        failed = json.loads(bad_timing.read_text(encoding="utf-8"))
        self.assertEqual(failed["outcome"], "FAILED")
        self.assertEqual([s["step"] for s in failed["steps"]], ["validate"])
        self.assertEqual(failed["steps"][0]["status"], "failed")
        rows = [json.loads(line) for line in (self.root / "tools" / "timer_records.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[-1]["outcome"], "FAILED")

if __name__ == "__main__":
    unittest.main(verbosity=2)
