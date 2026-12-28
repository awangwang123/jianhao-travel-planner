# -*- coding: utf-8 -*-
"""Offline synthetic map fixture for benchmarking ONLY; never use for real travel."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "assets"))
from basemap_tool import lonlat_to_tile_px
from PIL import Image, ImageDraw


def build(out):
    out.mkdir(parents=True, exist_ok=False)
    data = json.loads((ROOT / "fixtures/demo/demo_full.json").read_text(encoding="utf-8"))
    assert data["meta"]["demo"] is True
    data["image_options"] = {"map": True, "photo": True}
    data["meta"]["route_credit"] = "离线性能测试：虚构坐标与程序化测试瓦片，非真实地图，不供出游"
    # A deliberately fictional geometry. No external geographic assertions.
    bbox, z = [110.00, 30.00, 110.10, 30.10], 13
    lonlat = [110.05, 30.05]
    maps = {}
    for i, target in enumerate([{"figure": True}] + [{"day": d["day"]} for d in data["days"]]):
        maps["m%d" % i] = {"bbox": bbox, "z": z, "base": "test_%d.png" % i, "target": target,
                           "note1": "虚构性能测试图", "note2": "程序化瓦片，非真实地图",
                           "points": [{"key": "fixture", "lonlat": lonlat, "label": "测试点",
                                       "solid": False}], "lines": [], "list": []}
    data["map_spec"] = {"clear_routes": True, "maps": maps}
    (out / "prepared.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    x0, y1 = lonlat_to_tile_px(bbox[0], bbox[1], z)
    x1, y0 = lonlat_to_tile_px(bbox[2], bbox[3], z)
    cache = out / "tile-cache" / "style8" / ("z%d" % z)
    cache.mkdir(parents=True)
    for x in range(int((x0-60)//256), int((x1+60)//256)+1):
        for y in range(int((y0-60)//256), int((y1+60)//256)+1):
            im = Image.new("RGB", (256, 256), "#eae6d8")
            d = ImageDraw.Draw(im)
            for k in range(-256, 512, 48):
                d.line((k, 0, k+256, 256), fill="#7c9eae", width=4)
            d.rectangle((20, 35, 75, 120), fill="#8ab18c")
            d.text((10, 10), "TEST ONLY", fill="#222222")
            im.save(cache / ("%d_%d.png" % (x, y)))
    print("Synthetic fixture written:", out, "(not for delivery)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    build(ap.parse_args().out)
