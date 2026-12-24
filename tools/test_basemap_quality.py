# -*- coding: utf-8 -*-
"""Offline regression: decoded pixels, tile coverage and per-section map checks."""
import base64
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "assets"))
import basemap_tool
import imgcheck
from mapcheck import inspect_basemaps


def png(image):
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def uri(raw):
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def tile(mark=False):
    im = Image.new("RGB", (256, 256), "#fcf9f2")
    if mark:
        ImageDraw.Draw(im).line((130, 0, 130, 255), fill="#334455", width=12)
    return png(im)


def map_svg(raw=None, extra=""):
    image = '<image xlink:href="%s" width="256" height="256"/>' % uri(raw) if raw is not None else ""
    return '<svg class="zoomable" viewBox="0 0 256 256">%s%s</svg>' % (image, extra)


class BasemapTest(unittest.TestCase):
    def test_pixels(self):
        good, solid = tile(True), tile()
        self.assertIsNone(imgcheck.basemap_data_uri_issue(uri(good)))
        self.assertIn("纯色", imgcheck.basemap_data_uri_issue(uri(solid)))
        transparent = Image.new("RGBA", (64, 64), (255, 10, 10, 0))
        transparent.putpixel((10, 10), (0, 50, 150, 0))
        self.assertIn("纯色", imgcheck.basemap_data_uri_issue(uri(png(transparent))))
        self.assertIn("损坏", imgcheck.basemap_data_uri_issue(uri(good[:-6])))
        self.assertIn("损坏", imgcheck.basemap_data_uri_issue("data:image/png;base64,???"))
        self.assertIn("尺寸", imgcheck.basemap_data_uri_issue(uri(png(Image.new("RGB", (2, 2))))))
        with patch.object(imgcheck, "HAS_PIL", False):
            self.assertIn("Pillow", imgcheck.basemap_data_uri_issue(uri(good)))

    def test_missing_corrupt_or_solid_tiles_do_not_save(self):
        cases = [(None, "缺底图瓦片"), (b"<html>", "瓦片损坏"),
                 (png(Image.new("RGB", (64, 64))), "瓦片尺寸异常"), (tile(), "纯色")]
        with tempfile.TemporaryDirectory() as tmp:
            for blob, message in cases:
                with self.subTest(message=message), patch.object(basemap_tool, "fetch_tile", return_value=(blob, True)):
                    out = Path(tmp) / "map.png"
                    with self.assertRaisesRegex(basemap_tool.BasemapError, message):
                        basemap_tool.stitch((139.78, 35.71, 139.79, 35.72), 15, out)
                    self.assertFalse(out.exists())

    def test_one_solid_tile_in_a_nonblank_map_is_ok(self):
        samples = []
        def fetch(*args):
            samples.append(args)
            return (tile(mark=len(samples) > 1), True)
        with tempfile.TemporaryDirectory() as tmp, patch.object(basemap_tool, "fetch_tile", side_effect=fetch):
            out = Path(tmp) / "map.png"
            basemap_tool.stitch((139.77, 35.70, 139.80, 35.73), 15, out)
            self.assertGreater(len(samples), 1)
            self.assertTrue(out.exists())

    def test_rasters_belong_to_their_svg(self):
        h = '<section id="overview">%s%s</section><section id="day1">%s</section>' % (
            '<svg><image href="%s"/></svg>' % uri(tile(True)), map_svg(), map_svg(tile()))
        m = inspect_basemaps(h)
        self.assertEqual(m.baseimg_count, 2)
        self.assertEqual(m.maps, [("overview", []), ("day1", [uri(tile())])])

    def test_checklist_reports_damaged_missing_and_disabled_maps(self):
        def run(content, enabled, word, expected):
            with tempfile.TemporaryDirectory() as temp:
                f = Path(temp) / "map-test.html"
                f.write_text('<!-- image-options: map=%s photo=off -->' % enabled + content, encoding="utf-8")
                out = subprocess.run([sys.executable, str(HERE / "checklist.py"), str(f)],
                                     capture_output=True, encoding="utf-8")
                # This minimal HTML is intentionally incomplete outside the map check.
                lines = [l for l in out.stdout.splitlines() if "导览图真底图 |" in l]
                self.assertEqual(len(lines), 1, out.stdout + out.stderr)
                self.assertIn(expected, lines[0])
                self.assertIn(word, lines[0])

        good = '<section id="overview">' + map_svg(tile(True)) + "</section>"
        day = '<section id="day1">' + map_svg(tile(True)) + "</section>"
        run(good + day, "on", "2 张底图", "[PASS]")
        run(good + '<section id="day1"></section>', "on", "缺导览图区块：day1", "[FAIL]")
        run(good + '<section id="day1">' + map_svg(tile()) + '</section>', "on", "纯色", "[FAIL]")
        run(good + '<section id="day1">' + map_svg() + '</section>', "on", "实际 0 张", "[FAIL]")
        run(good + day, "off", "配置声明地图关闭", "[FAIL]")
        run('<section id="day1"></section>', "off", "不适用", "[SKIP]")


if __name__ == "__main__":
    unittest.main(verbosity=2)
