# -*- coding: utf-8 -*-
"""Regression for workflow measurement; fabricated clocks only test arithmetic."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from workflow_perf import (make_initial, confirm_options, transition, finish,
                           elapsed, report, add_event)

ROOT = Path(__file__).resolve().parents[1]

def at(seconds):
    # Unit-test fixture, not benchmark evidence.
    return {"wall_ns": 1700000000000000000 + int(seconds*1e9),
            "mono_ns": 100000000000000 + int(seconds*1e9)}


class WorkflowTest(unittest.TestCase):
    def test_exclusive_segments_and_nested_attempt(self):
        s = make_initial("unit fixture", "diagnostic", at(0))
        confirm_options(s, False, True)
        transition(s, "research", at(1))
        add_event(s, "queries", 2, "unit test source", at(2))
        transition(s, "wait", at(4))
        transition(s, "research", at(7))
        transition(s, "fill_outline", at(9))
        transition(s, "photo_prepare", at(10))
        transition(s, "mechanical", at(13))
        s["attempts"].append({"number": 1, "status": "diagnostic_skip", "seconds": 2.0})
        transition(s, "human_qa", at(16))
        transition(s, "rework", at(18))
        finish(s, "completed", at(20))
        r = report(s)
        self.assertEqual(r["end_to_end_seconds"], 20)
        self.assertEqual(r["closed_interval_seconds"], 20)
        self.assertEqual(r["non_wait_closed_seconds"], 17)
        self.assertEqual(r["wait_seconds"], 3)
        self.assertEqual(r["stages"]["research"]["seconds"], 5)
        self.assertEqual(r["stages"]["map_prepare"], {"seconds": None, "status": "not_applicable"})
        self.assertEqual(r["pipeline_attempt_seconds"], 2)
        self.assertEqual(r["latest_pipeline_status"], "diagnostic_skip")
        self.assertIsNone(r["metrics"]["input_tokens"])
        self.assertEqual(r["metrics"]["queries"], 2)
        self.assertEqual(r["top_three_non_wait"][0]["stage"], "research")
        self.assertFalse(r["missing_required"])

    def test_invalid_transitions_and_incomplete_finish(self):
        s = make_initial("unit fixture", "diagnostic", at(0))
        with self.assertRaises(ValueError):
            transition(s,"research",at(1))
        confirm_options(s, False, False)
        old = copy.deepcopy(s)
        for k in ("map_prepare", "photo_prepare", "requirements"):
            with self.assertRaises(ValueError):
                transition(s,k,at(1))
        with self.assertRaises(ValueError):
            finish(s,"completed",at(1))
        self.assertEqual(s, old)
        r = report(s)
        self.assertIsNone(r["end_to_end_seconds"])
        self.assertEqual(r["stages"]["requirements"]["status"], "not_measured")
        with self.assertRaises(ValueError):
            confirm_options(s, True, True)
        with self.assertRaises(ValueError):
            add_event(s, "input_tokens", -1, "invalid", at(1))
        with self.assertRaises(ValueError):
            add_event(s, "queries", 5, "", at(1))
        finish(s,"aborted",at(2))
        with self.assertRaises(ValueError):
            transition(s,"research",at(3))

    def test_clock_discontinuity_not_estimated(self):
        a, b = at(1), at(2)
        b["wall_ns"] += 6000000000
        with self.assertRaises(ValueError):
            elapsed(a,b)
        with self.assertRaises(ValueError):
            elapsed(at(3),at(2))

    def test_real_cli_and_pipeline_preserve_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)/"measurement"
            data = Path(tmp)/"demo.json"
            original = (ROOT/"fixtures"/"demo"/"demo_full.json").read_bytes()
            data.write_bytes(original)
            def invoke(cmd,*args,expected=(0,)):
                r = subprocess.run([sys.executable, str(ROOT/"tools"/"workflow_perf.py"),
                                    cmd, str(run), *map(str,args)],
                                   capture_output=True, text=True, encoding="utf-8", timeout=90)
                self.assertIn(r.returncode, expected, r.stdout+r.stderr)
                return r
            invoke("begin","--label","CLI smoke fixture","--profile","diagnostic")
            invoke("begin","--label","do not overwrite",expected=(2,))
            invoke("options","--map","off","--photo","on")
            invoke("stage","research")
            invoke("stage","fill_outline")
            invoke("stage","photo_prepare")
            invoke("stage","mechanical")
            mismatch = Path(tmp)/"mismatch.json"
            mismatch.write_text(json.dumps({"image_options":{"map":True,"photo":True}}),encoding="utf-8")
            invoke("pipeline",mismatch,expected=(2,))
            bad = Path(tmp)/"bad.json"
            bad.write_text(json.dumps({"image_options":{"map":False,"photo":True}}),encoding="utf-8")
            invoke("pipeline",bad,expected=(1,))
            fail = json.loads((run/"workflow-report.json").read_text(encoding="utf-8"))
            self.assertEqual(fail["attempts"][0]["status"],"failed")
            self.assertFalse((run/"attempts"/"001"/"book.html").exists())
            # API outcome 0 only if actual visual checks finish; missing Edge -> diagnostic 3.
            run_result = invoke("pipeline",data,expected=(0,3))
            self.assertEqual(data.read_bytes(),original)
            r = json.loads((run/"workflow-report.json").read_text(encoding="utf-8"))
            row=r["attempts"][1]
            self.assertEqual(row["input_sha256"],hashlib.sha256(original).hexdigest())
            self.assertTrue(row["visual_requested"])
            self.assertEqual(row["checklist"]["fail"],0)
            self.assertEqual(row["status"],"mechanical_ok" if run_result.returncode==0 else "diagnostic_skip")
            self.assertIn("consistency",[x["step"] for x in row["gate_timings"]["steps"]])
            self.assertTrue((run/"attempts"/"002"/"book.html").is_file())
            invoke("stage","human_qa")
            invoke("finish","--outcome","completed")
            r=json.loads((run/"workflow-report.json").read_text())
            self.assertAlmostEqual(r["end_to_end_seconds"],r["closed_interval_seconds"], places=7)
            self.assertEqual(r["missing_required"],[])
            self.assertEqual(r["stages"]["map_prepare"]["status"],"not_applicable")
            invoke("stage","rework",expected=(2,))

if __name__=="__main__":
    unittest.main(verbosity=2)
