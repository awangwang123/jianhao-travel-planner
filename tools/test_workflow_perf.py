# -*- coding: utf-8 -*-
"""Regression for workflow measurement; fabricated clocks only test arithmetic."""
import copy
import hashlib
import json
import os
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
                r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT/"tools"/"workflow_perf.py"),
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


class WorkReviewTest(unittest.TestCase):
    def test_batch_exact_only_and_near_departure(self):
        from datetime import date
        from workflow_perf import group_queries
        rec = dict(query="售票处地址", source="场馆官网", product="成人票", travellers="成人",
                   visit_date="2031-06-02", kind="address", stable=True)
        def groups(entries, day=24, departure="2031-06-01"):
            return group_queries(entries, departure, date(2031, 5, day))
        self.assertEqual(groups([rec, dict(reversed(list(rec.items())))]), [[1, 2]])
        for change in (dict(visit_date="2031-06-03"), dict(product="联票"), dict(travellers="老人"),
                       dict(source="票务官网"), dict(query="东门"), dict(language="en")):
            self.assertEqual(groups([rec, dict(rec, **change), rec]), [[1, 3], [2]])
        for change in (dict(visit_date="2031-05-31"), dict(visit_date="无效"), dict(conflict=True),
                       dict(source=" "), dict(stable=False), dict(stable=1), dict(kind="weather"),
                       dict(kind="stock"), dict(kind="opening_status"), dict(kind="price")):
            self.assertEqual(groups([dict(rec, **change)] * 2), [[1], [2]])
        for k in ("product", "travellers", "source", "visit_date", "kind", "stable"):
            self.assertEqual(groups([{a: v for a, v in rec.items() if a != k}] * 2), [[1], [2]])
        self.assertEqual(groups([rec, rec], 25), [[1], [2]])
        self.assertEqual(groups([rec, rec], departure=None), [[1], [2]])
        with self.assertRaises(ValueError):
            groups([{}])

    def test_business_refs_do_not_merge_names(self):
        from workflow_perf import task_rows
        data = dict(meals=[dict(id="m001", name="同店"), dict(id="m002", name="同店")],
                    days=[dict(day=1, slots=[dict(id="d1s1", ref="m001")],
                               meals={"早餐": "m001", "午餐": "m002"})],
                    expenses=[dict(id="e001", ref="m001")])
        a, b = task_rows(data)
        self.assertEqual(a["uses"], ["d1s1", "第1天早餐", "预算 e001"])
        self.assertEqual(b["uses"], ["第1天午餐"])
        with self.assertRaises(ValueError):
            task_rows(dict(data, expenses=[dict(ref="m999")]))
        with self.assertRaises(ValueError):
            task_rows(dict(data, tickets=[dict(id="m001")]))


    def test_session_bound_evidence(self):
        from workflow_perf import group_queries, evidence_tasks
        from datetime import datetime, timezone, timedelta
        now = datetime(2030,1,1,tzinfo=timezone.utc)
        opened = {"wall_ns":int((now.timestamp()-3600)*1e9)}
        trip = {"meta":{"destination":"A","date_window":{"start":"2030-03-01","end":"2030-03-04"},
                        "pax":{"adults":2}},"tickets":[{"id":"t1","name":"park"}]}
        req = dict(query="location", ref="t1", kind="address", stable=True, product="main",
                   travellers="two",source="https://example.org/place",visit_date="2030-03-02")
        def check(proofs, work=None, ref=trip, session="one", start=opened):
            rows = work or [req,req]
            groups = group_queries(rows,trip["meta"]["date_window"]["start"],now.date())
            return evidence_tasks(rows,groups,ref,session,start,now,proofs)
        job, = check([])
        self.assertEqual(job["numbers"], [1,2])
        proof = dict(key=job["key"],confirmed=True,conflict=False,url=req["source"],
                     checked_at=now.isoformat(),finding="address")
        self.assertEqual(check([proof])[0]["status"],"reuse")
        for change in (dict(url="x"), dict(confirmed=False), dict(conflict=True),dict(finding=" "),
                       dict(checked_at=(now+timedelta(minutes=1)).isoformat()),
                       dict(checked_at=(now-timedelta(hours=2)).isoformat()),dict(checked_at="bad")):
            self.assertEqual(check([dict(proof,**change)])[0]["status"],"pending")
        for option in (dict(session="two"),dict(start={"wall_ns":opened["wall_ns"]-1}),
                       dict(ref=dict(trip,tickets=[dict(trip["tickets"][0],name="new park")])),
                       dict(ref=dict(trip,meta=dict(trip["meta"],destination="B"))),
                       dict(work=[dict(req,product="east")]),dict(work=[req,dict(req,conflict=True)])):
            self.assertTrue(all(j["status"]=="pending" for j in check([proof],**option)))
        self.assertEqual(check([proof,proof])[0]["status"],"pending")
        for kind in ("live_price","weather","availability","open_now"):
            row = dict(req,kind=kind)
            self.assertEqual(len(check([proof],[row,row])),2)
            self.assertNotIn("key",check([proof],[row])[0])
        with self.assertRaises(ValueError):
            check([proof],session="")

    def test_protect_plan_inputs(self):
        from workflow_perf import research_plan
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            src = dst / "research-plan.json"
            src.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                research_plan(dst, src)
            self.assertEqual(src.read_bytes(), b"{}")

    def test_page_delta_includes_figures_and_order(self):
        from workflow_perf import review_delta
        first = '<section id="day1"><img src="a"></section>'
        second = '<section id="day2">b</section>'
        page = first + second
        self.assertEqual(review_delta(page, page), [])
        self.assertEqual(review_delta(page, page.replace('src="a"', 'src="c"')), ["day1"])
        self.assertEqual(review_delta(page, second + first), ["_frame"])
        self.assertEqual(review_delta(page, first), ["day2", "_frame"])
        with self.assertRaises(ValueError):
            review_delta(page, first * 2)

    def test_review_uses_verified_last_good_only(self):
        from workflow_perf import review_page
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            page = ('<section id="day1"><div data-slot-id="d1s1"><div class="slot-time">10:00</div>'
                    '<div class="slot-body">Visit</div></div></section>')
            def create(n, text):
                path = folder / "attempts" / ("%03d" % n)
                path.mkdir(parents=True)
                (path / "book.html").write_text(text, encoding="utf-8")
                return path
            old, new = create(1, page), create(3, page.replace("10:00", "10:20"))
            a = dict(number=1, status="mechanical_ok")
            b = dict(number=3, status="mechanical_ok")
            review_page(folder, {"attempts": [a]}, old, a)
            self.assertIsNone(a["review_from"])
            state = {"attempts": [a, {"number": 2, "status": "failed"}, b]}
            review_page(folder, state, new, b)
            self.assertEqual((b["review_from"], b["changed_sections"]), (1, ["day1"]))
            self.assertIn("10:00 → 10:20", (new / "review.md").read_text(encoding="utf-8"))
            (old / "book.html").write_bytes(b"changed")
            review_page(folder, state, new, b)
            self.assertIsNone(b["review_from"])
            self.assertIsNone(b["changed_sections"])
            self.assertIn("逐章复核", (new / "review.md").read_text(encoding="utf-8"))

    def test_bad_draft_fails_before_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bad.html"
            out.write_text("<html><body>incomplete</body></html>", encoding="utf-8")
            proc = subprocess.run([sys.executable, str(ROOT / "tools" / "checklist.py"), str(out),
                                   "--visual", "--review"], cwd=tmp, capture_output=True,
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("前置成品检查失败", proc.stdout.decode("utf-8"))
            self.assertFalse((Path(tmp) / "review").exists())


if __name__=="__main__":
    unittest.main(verbosity=2)
