# -*- coding: utf-8 -*-
"""Run the offline first-demo workflow from a virgin release-shaped ZIP."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def invoke(root, *args):
    return subprocess.run([sys.executable, *map(str, args)], cwd=root,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", timeout=50)


class FirstRunTest(unittest.TestCase):
    def test_zip_to_first_demo_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td) / "新用户 首次生成"
            sd.mkdir()
            pack = sd / "first.zip"
            loader = sd / "setup_pack.py"
            shutil.copy2(ROOT / "tools" / "setup_pack.py", loader)
            inputs = [p for folder, glob in [("tools", "*.py"), ("assets", "*")]
                      for p in (ROOT / folder).glob(glob) if p.is_file()]
            inputs += [ROOT / "fixtures" / "demo" / "demo_full.json"]
            with ZipFile(pack, "w") as z:
                for f in inputs:
                    z.write(f, "jianhao-travel-planner/" + f.relative_to(ROOT).as_posix())
            h = hashlib.sha256(pack.read_bytes()).hexdigest()
            work = sd / "jianhao-travel-planner"
            invalid = invoke(sd, loader, pack, "--sha256", "0" * 64, "--work", work)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn("SHA256 mismatch", invalid.stdout)
            self.assertFalse(work.exists())
            setup = invoke(sd, loader, pack, "--sha256", h, "--work", work)
            self.assertEqual(setup.returncode, 0, setup.stdout)
            self.assertIn("SHA256 match OK", setup.stdout)
            self.assertTrue((work / "assets" / "路书_基准骨架.html").is_file())
            result = invoke(work, "tools/pipeline.py", "full", "fixtures/demo/demo_full.json", "my-demo.html")
            self.assertEqual(result.returncode, 0, result.stdout)
            html = (work / "my-demo.html").read_text(encoding="utf-8")
            self.assertIn("image-options: map=off photo=on", html)
            self.assertEqual(len(re.findall(r"""<img src=['"]data:image/""", html)), 6)
            self.assertIn("升级体验", html)
            self.assertNotIn("\ufffd", result.stdout)
            self.assertIn("地图按配置关闭", result.stdout)
            self.assertEqual(html.count("虚构示范 · 不供实际出游"), 2)
            self.assertNotIn("联网实查", html)
            # 每人两段高铁、各一次门票，两晚一间房，另计餐费与保险。
            total = (156 * 2 + 128 + 60) * 2 + 280 * 2 + 490
            self.assertIn(f">{total}~{total}</div>", html)
            self.assertIn(f">{total // 2}~{total // 2}</div>", html)
            doc = json.loads((work / "fixtures/demo/demo_full.json").read_text(encoding="utf-8"))
            doc["meta"]["pax"]["children"] = 1
            doc["meta"].pop("demo", None)
            doc["meta"].pop("checked_at_label", None)
            (work / "family.json").write_text(json.dumps(doc), encoding="utf-8")
            family = invoke(work, "tools/gen_roadbook.py", "family.json", "family.html")
            self.assertEqual(family.returncode, 0, family.stdout)
            page = (work / "family.html").read_text(encoding="utf-8")
            self.assertIn("3 天 2 晚 · 3 人", page)
            self.assertIn("3 人分摊", page)
            self.assertIn("· 3 人<br>", page)
            self.assertEqual(page.count("未提供查证日期 · 出行前请核实"), 2)
            self.assertNotIn("联网实查", page)
            summary = (work / "my-demo.html.交付摘要.md").read_text(encoding="utf-8")
            self.assertIn("FAIL 0", summary)
            keep = work / "existing-work.txt"
            keep.write_text("keep", encoding="utf-8")
            again = invoke(sd, loader, pack, "--sha256", h, "--work", work)
            self.assertNotEqual(again.returncode, 0)
            self.assertIn("未覆盖", again.stdout)
            self.assertEqual(keep.read_text(encoding="utf-8"), "keep")
            self.assertEqual((work / "my-demo.html").read_text(encoding="utf-8"), html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
