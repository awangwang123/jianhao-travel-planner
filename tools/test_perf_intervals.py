"""整册计时回归。模拟时间只验证算术，命令测试使用本机时钟。"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import workflow_perf as perf


def at(seconds):
    ns = int(seconds * 1e9)
    return {"mono_ns": ns, "wall_ns": 1700000000000000000 + ns}


def ready(profile="production", clock=at):
    state = perf.make_initial("样本", profile, clock(0))
    perf.confirm_options(state, False, False)
    for i, k in enumerate(("research", "fill_outline", "mechanical", "human_qa"), 1):
        perf.transition(state, k, clock(i))
    state["attempts"].append({"status": "mechanical_ok", "returncode": 0, "visual_requested": True,
                              "checklist": {"fail": 0, "skip": 1, "config_skips": ["图像选项"],
                                            "unverified_skip": 0}})
    return state


class Intervals(unittest.TestCase):
    def test_twenty_plus_ten(self):
        s = perf.make_initial("重叠", "diagnostic", at(0))
        perf.confirm_options(s, True, False)
        perf.transition(s, "wait", at(0))
        for name, stage, minute in (("甲", "research", 0), ("乙", "map_prepare", 5),
                                    ("丙", "wait", 8)):
            perf.parallel_start(s, name, stage, at(minute * 60))
        for name, minute in (("乙", 15), ("甲", 20), ("丙", 23)):
            perf.parallel_end(s, name, at(minute * 60))
        perf.finish(s, "aborted", at(25 * 60))
        r = perf.report(s)
        self.assertEqual(r["stages"]["wait"]["seconds"], 1500)
        self.assertEqual(r["non_wait_closed_seconds"], 1200)
        self.assertEqual(r["wait_work_overlap_seconds"], 1200)
        self.assertEqual(r["wait_seconds"], 300)
        self.assertEqual(r["closed_interval_seconds"], 1500)

    def test_cross_stage_partial_overlap_and_clock(self):
        s = ready()
        perf.parallel_start(s, "核验", "research", at(5))
        perf.transition(s, "wait", at(7))
        perf.parallel_start(s, "等回复", "wait", at(8))
        for stamp in (at(6), dict(at(9), wall_ns=at(15)["wall_ns"])):
            with self.assertRaises(ValueError):
                perf.parallel_end(s, "核验", stamp)
        perf.parallel_end(s, "核验", at(9))
        perf.transition(s, "human_qa", at(11))
        perf.parallel_end(s, "等回复", at(12))
        perf.finish(s, "completed", at(13))
        r = perf.report(s)
        self.assertEqual((r["wait_seconds"], r["non_wait_closed_seconds"]), (2, 11))
        self.assertEqual(r["wait_work_overlap_seconds"], 3)
        self.assertIsNone(r["first_delivery"])
        self.assertIsNone(r["post_delivery"])

    def test_task_boundaries_and_options(self):
        s = ready()
        with self.assertRaises(ValueError):
            perf.parallel_start(s, "未选", "photo_prepare", at(5))
        perf.parallel_start(s, "工作", "research", at(5))
        with self.assertRaises(ValueError):
            perf.parallel_start(s, "工作", "research", at(6))
        with self.assertRaises(ValueError):
            perf.finish(s, "completed", at(7))
        with self.assertRaises(ValueError):
            perf.first_delivery(s, at(8))
        perf.parallel_end(s, "工作", at(9))
        with self.assertRaises(ValueError):
            perf.parallel_end(s, "工作", at(10))

    def test_parallel_wait_fully_covered(self):
        s = ready()
        perf.parallel_start(s, "等回复", "wait", at(5))
        perf.transition(s, "other", at(7))
        self.assertEqual(perf.report(s)["wait_work_overlap_seconds"], 2)
        perf.parallel_end(s, "等回复", at(8))
        perf.finish(s, "completed", at(9))
        r = perf.report(s)
        self.assertEqual((r["wait_seconds"], r["non_wait_closed_seconds"]), (0, 9))
        self.assertEqual(r["wait_work_overlap_seconds"], 3)

    def test_delivery_snapshot(self):
        s = ready()
        perf.add_event(s, "queries", 3, "记录甲", at(5))
        perf.first_delivery(s, at(6), "首稿")
        snapshot = copy.deepcopy(s["first_delivery"])
        perf.transition(s, "wait", at(6))
        perf.parallel_start(s, "修图", "rework", at(8))
        perf.transition(s, "rework", at(9))
        perf.parallel_end(s, "修图", at(10))
        perf.add_event(s, "queries", 1, "记录乙", at(10))
        with self.assertRaises(ValueError):
            perf.first_delivery(s, at(11))
        perf.finish(s, "completed", at(12))
        r = perf.report(s)
        first, post = r["first_delivery"], r["post_delivery"]
        self.assertEqual(first, snapshot)
        self.assertEqual((first["seconds"], post["seconds"], post["rework_seconds"]), (6, 6, 4))
        self.assertEqual(post["wait_seconds"], 2)
        self.assertEqual([v["metrics"]["queries"] for v in (first, post, r)], [3, 1, 4])
        for v in (first, post, r):
            self.assertIsNone(v["metrics"]["input_tokens"])
            self.assertIsNone(v["metrics"]["output_tokens"])

    def test_latest_attempt_and_visual_gate(self):
        for change in (dict(status="failed"), dict(status="diagnostic_skip"),
                       dict(visual_requested=False), dict(checklist=None), dict(returncode=1),
                       dict(checklist={"fail": 0, "skip": 1, "unverified_skip": 1}),
                       dict(checklist={"fail": 0, "skip": 1, "unverified_skip": 0})):
            s = ready()
            s["attempts"].append(dict(s["attempts"][0], **change))
            before = copy.deepcopy(s)
            with self.assertRaises(ValueError):
                perf.first_delivery(s, at(6))
            with self.assertRaises(ValueError):
                perf.finish(s, "completed", at(7))
            self.assertEqual(s, before)
        s = ready()
        perf.first_delivery(s, at(5))
        s["attempts"].append({"status": "failed"})
        with self.assertRaises(ValueError):
            perf.finish(s, "completed", at(7))
        self.assertEqual(perf.report(s)["first_delivery"]["seconds"], 5)
        s = ready("diagnostic")
        s["attempts"][-1]["status"] = "diagnostic_skip"
        perf.finish(s, "completed", at(7))

    def test_cli_lock_and_persistence(self):
        with tempfile.TemporaryDirectory(dir=perf.ROOT) as tmp:
            folder = Path(tmp)
            s = ready("diagnostic", lambda _: perf.stamp())
            # 旧记录没有新增字段，仍可用原命令续记。
            del s["parallel"], s["first_delivery"], s["last_mark"]
            s["attempts"][0].update(number=1, directory="sample", seconds=1)
            perf.atomic_json(folder / perf.STATE, s)

            def run(cmd, *args, expected=0):
                result = subprocess.run([sys.executable, "-B", perf.__file__, cmd, tmp, *args],
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, expected, result.stderr)

            with perf.locked(folder):
                run("parallel-start", "事务", "research", expected=2)
                run("first-delivery", expected=2)
            run("parallel-start", "事务", "research")
            run("parallel-end", "事务")
            run("first-delivery")
            run("first-delivery", expected=2)
            run("finish", "--outcome", "completed")
            r = json.loads((folder / "workflow-report.json").read_text(encoding="utf-8"))
            self.assertEqual(len(r["parallel"]), 1)
            self.assertIsNone(r["first_delivery"]["metrics"]["queries"])
            self.assertAlmostEqual(r["first_delivery"]["seconds"] + r["post_delivery"]["seconds"],
                                   r["end_to_end_seconds"])


if __name__ == "__main__":
    unittest.main()
