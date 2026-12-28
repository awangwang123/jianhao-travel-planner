"""地图预检离线回归。所有网络响应均在进程内模拟，缓存与成图写入临时目录。"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "assets"))
import basemap_tool as base
import map_preflight as check


BBOX = (139.77, 35.70, 139.796, 35.73)
Z = 15


def trip(n=4):
    maps = {str(i): dict(bbox=list(BBOX), z=Z, base=f"{i}.png") for i in range(n)}
    return {"map_spec": {"maps": maps}}


def png(color, size=256):
    out = io.BytesIO()
    Image.new("RGB", (size, size), color).save(out, "PNG")
    return out.getvalue()


def response(req, timeout):
    query = parse_qs(urlparse(req.full_url).query)
    x, y, z = (int(query[k][0]) for k in "xyz")
    return io.BytesIO(png((x % 256, y % 256, z)))


class MapPreflightTest(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.cache = self.tmp / "cache"
        stack.enter_context(patch.object(base, "TILE_CACHE", str(self.cache)))
        self.network = stack.enter_context(patch.object(base.urllib.request, "urlopen", side_effect=response))
        self.sleep = stack.enter_context(patch.object(base.time, "sleep"))
        self.log = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def counts(self, data, expected):
        calls = self.network.call_count
        result = check.inspect_trip(data)
        fields = ("maps", "requests", "unique", "cached", "corrupt", "missing")
        self.assertEqual(tuple(result[k] for k in fields), expected)
        self.assertTrue(all(type(result[k]) is int for k in fields))
        self.assertEqual(result["unique"], sum(result[k] for k in fields[3:]))
        self.assertEqual(self.network.call_count, calls)
        return result

    def test_cold_warm_and_corrupt(self):
        data = trip()
        self.assertTrue(self.counts(data, (4, 80, 20, 0, 0, 20))["enabled"])
        self.assertFalse(self.cache.exists())
        for expected_downloads in (20, 0):
            self.network.reset_mock()
            self.sleep.reset_mock()
            for mp in data["map_spec"]["maps"].values():
                base.stitch(mp["bbox"], mp["z"], self.tmp / mp["base"])
            self.assertEqual(self.network.call_count, expected_downloads)
            self.assertEqual(self.sleep.call_count, expected_downloads)
            with patch.object(base, "decode_tile", wraps=base.decode_tile) as decode:
                self.counts(data, (4, 80, 20, 20, 0, 0))
                self.assertEqual(decode.call_count, 20)
        self.assertEqual(len(list(self.cache.rglob("*.png"))), 20)
        first = self.cache / "style8/z15/29105_12897.png"
        for damaged in (b"", b"<html>", png("red", 64), png("red")[:100]):
            with self.subTest(length=len(damaged)):
                first.write_bytes(damaged)
                report = self.counts(data, (4, 80, 20, 19, 1, 0))
                self.assertIn("29105", report["warnings"][0])
                out = self.tmp / "bad.png"
                with self.assertRaisesRegex(base.BasemapError, "损坏|尺寸"):
                    base.stitch(BBOX, Z, out)
                self.assertEqual(first.read_bytes(), damaged)
                self.assertFalse(out.exists())
                self.network.assert_not_called()

    def test_disabled_never_plans_or_reads(self):
        for photo in (True, False):
            data = {}
            data["image_options"] = {"map": False, "photo": photo}
            with patch.object(check, "tile_window") as plan, patch.object(base, "read_cached_tile") as read:
                self.assertFalse(self.counts(data, (0,) * 6)["enabled"])
                plan.assert_not_called()
                read.assert_not_called()
            data.update(trip())
            data["image_options"]["map"] = True
            self.counts(data, (4, 80, 20, 0, 0, 20))
        with self.assertRaisesRegex(ValueError, "missing map_spec"):
            check.inspect_trip({})
        self.assertFalse(self.cache.exists())

    def test_original_bounds_crop_and_pixels(self):
        for pad, left, size in [(60, 29105, (725, 980)), (0, 29106, (605, 860)), (31, 29106, (667, 922))]:
            with self.subTest(pad=pad):
                _, bounds = base.tile_window(BBOX, Z, pad)
                self.assertEqual(list(base.iter_tiles(bounds, Z)), [(x, y, Z) for x in range(left, 29109)
                                                      for y in range(12897, 12902)])
                out = self.tmp / f"pad{pad}.png"
                meta = base.stitch(BBOX, Z, out, pad)
                self.assertEqual((meta["w"], meta["h"]), size)
                with Image.open(out) as image:
                    self.assertEqual(image.size, size)
                    self.assertEqual(image.getpixel((0, 0)), (left % 256, 12897 % 256, Z))
                    self.assertEqual(image.getpixel((-1, -1)), (29108 % 256, 12901 % 256, Z))
                if pad == 60:
                    self.assertAlmostEqual(meta["origin_lon"], 139.76742507934568)
                    self.assertAlmostEqual(meta["origin_lat"], 35.73209023618618)

    def test_solid_tiles_decode_but_solid_map_fails(self):
        self.network.side_effect = lambda *a, **kw: io.BytesIO(png("white"))
        out = self.tmp / "solid.png"
        with self.assertRaisesRegex(base.BasemapError, "纯色"):
            base.stitch(BBOX, Z, out)
        self.assertFalse(out.exists())
        self.counts(trip(1), (1, 20, 20, 20, 0, 0))

    def test_work_limits_before_cache_and_enumeration(self):
        data = trip(2)
        mp = data["map_spec"]["maps"]["1"]
        mp.update(bbox=[-179, -80, 179, 80], z=18)
        with patch.object(base, "iter_tiles") as tiles, patch.object(base, "read_cached_tile") as read:
            with self.assertRaisesRegex(ValueError, "safety limit"):
                check.inventory(data, self.cache)
            for z, bbox in [(10**9, BBOX), (Z, [0, 1, float("nan"), 3]), (Z, [1, 2, 1, 3])]:
                mp.update(z=z, bbox=bbox)
                with self.assertRaisesRegex(ValueError, "bbox/z"):
                    check.inventory(data, self.cache)
            with patch.object(check, "MAX_INVENTORY", 79):
                with self.assertRaisesRegex(ValueError, "safety limit"):
                    check.inventory(trip(), self.cache)
            read.assert_not_called()
            tiles.assert_not_called()
            self.network.assert_not_called()

    def test_exact_limit_and_mixed_zoom(self):
        with patch.object(check, "MAX_INVENTORY", 80):
            self.counts(trip(), (4, 80, 20, 0, 0, 20))
        data = trip(2)
        maps = data["map_spec"]["maps"]
        for mp in maps.values():
            mp.update(bbox=[-1.3, -1.3, 1.3, 1.3], z=11)
        maps["0"]["z"] = 10
        self.counts(data, (2, 320, 320, 0, 0, 320))

    def test_network_summary_retries_and_reset(self):
        self.network.side_effect = [OSError(), OSError(), OSError()]
        with self.assertRaisesRegex(base.BasemapError, "缺底图瓦片"):
            base.stitch(BBOX, Z, self.tmp / "fail.png")
        self.assertIn("联网尝试 3 次（含重试 2 次），读完响应 0 次", self.log.getvalue())
        self.network.side_effect = [OSError()] + [io.BytesIO(png((n, 0, 0))) for n in range(20)]
        base.stitch(BBOX, Z, self.tmp / "ok.png")
        self.assertIn("联网尝试 21 次（含重试 1 次），读完响应 20 次", self.log.getvalue())
        base.stitch(BBOX, Z, self.tmp / "again.png")
        self.assertIn("联网尝试 0 次（含重试 0 次），读完响应 0 次", self.log.getvalue())

    def test_cli_cache_and_out(self):
        src = self.tmp / "trip_data.json"
        src.write_text(json.dumps(trip()), encoding="utf-8")
        original = src.read_bytes()
        other = self.tmp / "other"
        bad = other / "style8/z15/29105_12897.png"
        bad.parent.mkdir(parents=True)
        bad.write_bytes(b"bad")
        out = self.tmp / "reports/summary.json"
        args = [str(src), "--cache", str(other), "--out"]
        self.assertEqual(check.main(args + [str(out)]), 0)
        result = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(self.log.getvalue()), result)
        self.assertEqual(result["cache_root"], str(other.resolve()))
        self.assertEqual(result["unique_cache_files_present"], 1)
        self.assertEqual(result["unique_cache_files_missing"], 19)
        self.assertEqual(result["unique_cache_files_valid"], 0)
        self.assertEqual(result["unique_cache_files_corrupt"], 1)
        for m in result["maps"]:
            self.assertEqual(m["cache_files_corrupt_at_start"], 1)
            self.assertEqual(m["cache_files_valid_at_start"], 0)
            self.assertEqual((m["crop_width"], m["crop_height"]), (725, 980))
            self.assertEqual((m["mosaic_width"], m["mosaic_height"]), (1024, 1280))
        with contextlib.redirect_stderr(io.StringIO()):
            for target in (src, bad):
                self.assertEqual(check.main(args + [str(target)]), 2)
        self.assertEqual(src.read_bytes(), original)
        self.assertEqual(bad.read_bytes(), b"bad")
        self.assertFalse(self.cache.exists())
        self.network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
