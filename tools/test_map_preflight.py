# -*- coding: utf-8 -*-
"""Read-only tile inventory uses the original stitch geometry."""
from pathlib import Path
import tempfile
import unittest
from map_preflight import inventory
from basemap_tool import lonlat_to_tile_px, tile_window


class PreflightTest(unittest.TestCase):
    def test_shared_geometry_matches_previous_formula(self):
        for bbox,z in [([110.00,30.00,110.10,30.10],13),
                       ([117.88,29.925,118.065,30.095],13),
                       ([114.2,29.78,118.12,30.78],8)]:
            x0,y1=lonlat_to_tile_px(bbox[0],bbox[1],z)
            x1,y0=lonlat_to_tile_px(bbox[2],bbox[3],z)
            pixels=(x0-60,y0-60,x1+60,y1+60)
            self.assertEqual(tile_window(bbox,z),(pixels,tuple(int(v//256) for v in pixels)))

    def test_duplicate_inventory_cache_presence_only(self):
        data={"image_options":{"map":True},"map_spec":{"maps":{
            str(i):{"bbox":[110.,30.,110.1,30.1],"z":13} for i in range(4)}}}
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/"cache"
            r=inventory(data,cache)
            self.assertFalse(cache.exists()) # no cache writes, no downloads
            self.assertEqual((r["tile_visits"],r["unique_tiles"],r["duplicate_tile_visits"]),(80,20,60))
            self.assertEqual(r["unique_cache_files_missing"],20)
            _,(tx0,ty0,tx1,ty1)=tile_window([110.,30.,110.1,30.1],13)
            d=cache/"style8"/"z13"; d.mkdir(parents=True)
            # Deliberate junk. Presence is NOT tile validity.
            (d/("%d_%d.png"%(tx0,ty0))).write_bytes(b"not a tile")
            r=inventory(data,cache)
            self.assertEqual(r["unique_cache_files_present"],1)
            self.assertEqual(r["unique_cache_files_missing"],19)
            self.assertTrue(all(m["cache_files_present_at_start"]==1 for m in r["maps"]))

    def test_disabled_and_invalid_sources(self):
        fake=Path("unused")
        r=inventory({"image_options":{"map":False}},fake)
        self.assertEqual(r["status"],"config_skipped")
        self.assertIsNone(r["unique_tiles"])
        for d in ({},{"image_options":{"map":False},"map_spec":{"maps":{"x":{}}}},
                  {"map_spec":{"maps":{"x":{"bbox":[0,0,91,91],"z":19}}}}):
            with self.assertRaises(ValueError):
                inventory(d,fake)

if __name__=="__main__":
    unittest.main(verbosity=2)
