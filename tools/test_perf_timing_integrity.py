"""回归实际命令行输出、旧日志、串册问题及失败状态。无需网络。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Integrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.job = Path(tmp.name) / "工作区 带空格"
        self.job.mkdir()
        self.log = self.job / ".roadbook-timer" / "timer_records.jsonl"
        self.data = self.job / "data.json"
        shutil.copy2(ROOT / "fixtures/demo/demo_full.json", self.data)

    def call(self, tool, *args, cwd=None, ok=True):
        rc = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / (tool + ".py")), *map(str, args)],
                            cwd=cwd or self.job, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", timeout=90)
        self.assertEqual(rc.returncode == 0, ok, rc.stdout)
        return rc.stdout

    def test_two_directories_one_installation(self):
        b = self.job / "第二册"
        b.mkdir()
        self.call("timer", "start", "相同名称")
        self.call("timer", "start", "相同名称", cwd=b)
        self.call("timer", "end", "相同名称")
        self.call("timer", "end", "相同名称", cwd=b)
        for path in (self.log, b / ".roadbook-timer" / self.log.name):
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["tag"], "相同名称")
        self.call("timer", "end", "未开始", ok=False)

    def test_summary_only_current_book(self):
        for stage in ("首册实查", "首册生成"):
            self.call("timer", "stage", stage)
        for out in ("a", "b"):
            self.call("pipeline", "full", self.data, out + ".html", "--timings-json", out + ".json")
            text = (self.job / (out + ".html.交付摘要.md")).read_text(encoding="utf-8")
            self.assertEqual("stage 首册实查" in text, out == "a")
            self.assertEqual("full:a" in text, out == "a")
            self.assertEqual(text.count("full:"), 1)
            self.assertRegex(text, r"版式闸 consistency \| \d+\.\d{3}s")
            info = json.loads((self.job / (out + ".json")).read_text(encoding="utf-8"))
            self.assertIn("%.3fs" % info["gates_wall_seconds"], text)
        self.call("timer", "finish")
        self.call("timer", "finish", ok=False)

    def test_corrupt_and_legacy_records(self):
        self.log.parent.mkdir()
        self.log.write_bytes(b'{"type":"stage","stage":"legacy","end":"today","human":"1s"}\n'
                             b'{bad}\n123\n\xff\xfe\n{"tag":"ok","human":"2s","end":"today"}\n')
        txt = self.call("timer", "list")
        self.assertIn("legacy", txt)
        self.assertIn("ok", txt)
        self.assertEqual(txt.count("损坏"), 3)
        self.assertIn("损坏", self.call("timer", "report"))

    def test_append_preserves_previous_bytes_and_separates_records(self):
        previous = b'{"tag":"previous","end":"today","human":"1s"}'
        self.log.parent.mkdir()
        for tail in (b"", previous + b"\n", previous + b"\r\n", previous,
                     previous + b"\r", b'{"unfinished":', b'\xe4\xb8'):
            with self.subTest(tail=tail):
                self.log.write_bytes(tail)
                for label in ("new-one", "new-two"):
                    self.call("timer", "start", label)
                    self.call("timer", "end", label)
                sep = b"\n" if tail and not tail.endswith(b"\n") else b""
                saved = self.log.read_bytes()
                self.assertTrue(saved.startswith(tail + sep))
                added = saved[len(tail + sep):].splitlines()
                self.assertEqual([json.loads(line)["tag"] for line in added], ["new-one", "new-two"])
                output = self.call("timer", "list")
                self.assertEqual(output.count("previous"), int(tail.startswith(previous)))
                self.assertEqual(output.count("损坏"), int(bool(tail) and not tail.startswith(previous)))
                self.assertEqual(output.count("new-one"), 1)
                self.assertEqual(output.count("new-two"), 1)

    def test_full_run_after_unterminated_tail(self):
        previous = b'{"tag":"previous","end":"today","human":"1s"}'
        self.log.parent.mkdir()
        for i, tail in enumerate((previous, previous + b'\n{"unfinished":')):
            with self.subTest(tail=tail):
                self.log.write_bytes(tail)
                target = f"fresh{i}"
                self.call("pipeline", "full", self.data, target + ".html",
                          "--timings-json", target + ".json")
                self.assertTrue(self.log.read_bytes().startswith(tail + b"\n"))
                self.assertTrue((self.job / (target + ".html")).is_file())
                times = json.loads((self.job / (target + ".json")).read_text(encoding="utf-8"))
                self.assertEqual(times["steps"][-1]["checklist"]["fail"], 0)
                output = self.call("timer", "list")
                self.assertEqual(output.count("损坏"), i)
                self.assertEqual(output.count("previous"), 1)
                self.assertEqual(output.count("full:" + target), 1)
                self.call("timer", "report")
                report = (self.job / "计时汇总.md").read_text(encoding="utf-8")
                self.assertEqual(report.count("full:" + target), 1)
                self.assertEqual(report.count("previous"), 1)

    def test_log_failure_preserves_quality_result(self):
        self.log.parent.write_bytes(b"occupied")
        good = self.call("pipeline", "full", self.data, "good.html")
        self.assertIn("日志未能完整保存", good)
        self.assertIn("FAIL 0", (self.job / "good.html.交付摘要.md").read_text(encoding="utf-8"))
        (self.job / "bad.json").write_text("{}", encoding="utf-8")
        bad = self.call("pipeline", "full", "bad.json", "bad.html", ok=False)
        self.assertIn("数据闸", bad)
        self.assertIn("日志未能完整保存", bad)
        self.assertFalse((self.job / "bad.html").exists())

    def test_no_clobber(self):
        raw = self.data.read_bytes()
        self.call("pipeline", "full", self.data, "out.html", "--timings-json", self.data, ok=False)
        self.assertEqual(self.data.read_bytes(), raw)
        self.assertFalse((self.job / "out.html").exists())

    def test_duplicate_start_and_unfinished_stage(self):
        self.call("timer", "start", "餐费")
        self.call("timer", "start", "餐费", ok=False)
        self.call("timer", "end", "餐费")
        self.call("timer", "stage", "最后一段")
        self.call("timer", "finish")
        self.assertIn("最后一段", self.call("timer", "list"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
