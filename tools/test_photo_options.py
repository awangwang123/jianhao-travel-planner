"""从演示数据生成离线成品，核对关闭照片后各类嵌套和旧册兼容性。"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PhotoOptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.job = Path(tmp.name)
        data = json.loads((ROOT / "fixtures/demo/demo_full.json").read_text(encoding="utf-8"))
        cls.image = re.search(r"<img\b[^>]*>", data["days"][0]["photos_html"], re.I)[0]
        data["image_options"] = {"map": False, "photo": False}
        data["assets"] = []
        for day in data["days"]:
            day.pop("photos_html", None)
        data["meta"].update(photo_credit="照片按配置关闭", photo_credit_source="不适用（配置声明）")
        (cls.job / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        cls.run_tool("pipeline", "full", "data.json", "off.html", check=True)
        cls.off = (cls.job / "off.html").read_text(encoding="utf-8")
        cls.marker = "<!-- image-options: map=off photo=off -->"
        cls.anchor = '<section id="day2">'
        assert cls.off.count(cls.marker) == cls.off.count(cls.anchor) == 1

    @classmethod
    def run_tool(cls, name, *args, check=False):
        return subprocess.run([sys.executable, "-B", str(ROOT / "tools" / (name + ".py")), *args],
                              cwd=cls.job, check=check, capture_output=True, timeout=90,
                              env=dict(os.environ, PYTHONIOENCODING="utf-8"), text=True, encoding="utf-8")

    def check_page(self, html, expected):
        (self.job / "page.html").write_text(html, encoding="utf-8")
        result = self.run_tool("checklist", "page.html")
        self.assertIn("[" + expected + "] 配图对称律", result.stdout, result.stderr or result.stdout[-800:])
        self.assertEqual(result.returncode == 0, expected != "FAIL", result.stdout[-800:])

    def inject(self, fragment):
        return self.off.replace(self.anchor, self.anchor + fragment, 1)

    def test_no_photos_no_markup(self):
        self.check_page(self.off, "SKIP")

    def test_figure_wrappers(self):
        for content in (self.image, "<picture>" + self.image + "</picture>",
                        "<a><span>" + self.image + "</span></a>"):
            with self.subTest(wrapper=content[:8]):
                self.check_page(self.inject("<figure>" + content + "</figure>"), "FAIL")

    def test_other_image_shapes(self):
        for item in ('<FIGURE><IMG SRC="local.jpg"></FIGURE>',
                     '<picture><img srcset="local.jpg 1x"></picture>',
                     '<img src="local.jpg">'):
            with self.subTest(item=item):
                self.check_page(self.inject(item), "FAIL")

    def test_comment_script_and_svg_are_not_photos(self):
        fragment = ('<!-- <figure><img src="comment.jpg"></figure> -->'
                    '<svg width="10" height="10"><image href="sample.svg"/></svg>')
        # 保持原来的脚本数量，避免触发独立的脚本重复检查。
        page = self.inject(fragment).replace("</script>", '/* <figure><img src="script.jpg"></figure> */</script>', 1)
        self.check_page(page, "SKIP")

    def test_no_implicit_exemption(self):
        self.check_page(self.off.replace(self.marker, self.marker.replace("photo=off", "photo=on")), "FAIL")
        self.check_page(self.off.replace(self.marker, ""), "FAIL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
