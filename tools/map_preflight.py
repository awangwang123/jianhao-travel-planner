# -*- coding: utf-8 -*-
"""只读预检地图几何与本地缓存，不联网、不拼图、不估算下载量或耗时。

py -3 tools/map_preflight.py trip_data.json [--cache 缓存目录] [--out 报告.json]
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "assets"))
import basemap_tool as base
from basemap_tool import TILE_CACHE, tile_window

# 只限制预检。先累计全部访问量，再允许枚举、查磁盘和解码。
MAX_INVENTORY = 250000


def _windows(maps):
    total = 0
    plans = []
    for name, m in maps.items():
        if not isinstance(m, dict):
            raise ValueError(f"地图 {name} 须为对象")
        bbox, z = m.get("bbox"), m.get("z")
        if (type(z) is not int or not 3 <= z <= 18 or not isinstance(bbox, (list, tuple))
                or len(bbox) != 4 or any(type(x) not in (float, int) for x in bbox)
                or not (-180 <= bbox[0] < bbox[2] <= 180 and -85.051129 <= bbox[1] < bbox[3] <= 85.051129)):
            raise ValueError("invalid bbox/z for map " + str(name))
        pixels, bounds = tile_window(bbox, z)
        tx0, ty0, tx1, ty1 = bounds
        n = (tx1 - tx0 + 1) * (ty1 - ty0 + 1)
        total += n
        if total > MAX_INVENTORY:
            raise ValueError(f"tile inventory exceeds safety limit: 截至地图 {name} 需访问 {total} 次，"
                             f"超过预检上限 {MAX_INVENTORY} 次。请核实 bbox 和 z，勿为过检缩减覆盖。")
        plans.append((name, z, pixels, bounds, n))
    return plans, total


def _cache_state(cache, tile, warnings):
    if not Path(base.tile_path(*tile, cache=cache)).is_file():
        return "missing"
    try:
        raw = base.read_cached_tile(*tile, cache=cache)
        if raw is None:  # 检查与打开之间文件已移走
            return "missing"
        base.decode_tile(raw, *tile)
    except base.BasemapError as exc:
        if len(warnings) < 3:
            warnings.append(str(exc))
        return "corrupt"
    return "valid"


def inventory(data, cache):
    """文件存在数含坏文件。解码按唯一瓦片执行，逐图统计均以生成前的缓存为准。"""
    if not isinstance(data, dict):
        raise ValueError("trip_data 顶层须为对象")
    opt = data.get("image_options") or {}
    if not isinstance(opt, dict) or type(opt.get("map", True)) is not bool:
        raise ValueError("image_options.map must be bool")
    map_on = opt.get("map", True)
    spec = data.get("map_spec") or {}
    if not isinstance(spec, dict):
        raise ValueError("map_spec 须为对象")
    maps = spec.get("maps") or {}
    result = {"status": "config_skipped" if not map_on else "planned",
              "cache_root": str(cache), "maps": [],
              "tile_visits": None, "unique_tiles": None,
              "unique_cache_files_present": None, "unique_cache_files_missing": None,
              "duplicate_tile_visits": None,
              "scope": "file presence only; not pixel validation, network, or elapsed-time estimation",
              "unique_cache_files_valid": None, "unique_cache_files_corrupt": None,
              "decode_scope": "存在数包含坏文件。有效仅指 256×256 瓦片可解码，整图仍须验收像素。",
              "warnings": []}
    if not map_on:
        if maps:
            raise ValueError("map=false conflicts with nonempty map_spec.maps")
        return result
    if not maps:
        raise ValueError("map enabled but missing map_spec.maps; cannot inventory real maps")
    if not isinstance(maps, dict):
        raise ValueError("map_spec.maps 须为按图名索引的对象")

    plans, total = _windows(maps)
    from route_map import plan_labels
    layouts = plan_labels(data)
    result["estimated_labels"] = {k: len(boxes) for k, (_, _, _, boxes) in layouts.items()}
    try:
        base.require_image()
    except base.BasemapError as exc:
        raise ValueError(str(exc)) from exc
    states = {}
    for name, z, pixels, bounds, n in plans:
        x0, y0, x1, y1 = pixels
        tx0, ty0, tx1, ty1 = bounds
        valid = corrupt = 0
        for tile in base.iter_tiles(bounds, z):
            if tile not in states:
                states[tile] = _cache_state(cache, tile, result["warnings"])
            valid += states[tile] == "valid"
            corrupt += states[tile] == "corrupt"
        existing = valid + corrupt
        result["maps"].append({"name": name, "z": z, "tile_visits": n,
                               "cache_files_present_at_start": existing,
                               "cache_files_missing_at_start": n-existing,
                               "cache_files_valid_at_start": valid,
                               "cache_files_corrupt_at_start": corrupt,
                               "mosaic_width": 256*(tx1-tx0+1),
                               "mosaic_height": 256*(ty1-ty0+1),
                               "crop_width": int(x1-x0), "crop_height": int(y1-y0)})
    valid = sum(s == "valid" for s in states.values())
    corrupt = sum(s == "corrupt" for s in states.values())
    result.update(tile_visits=total, unique_tiles=len(states),
                  unique_cache_files_present=valid+corrupt,
                  unique_cache_files_missing=len(states)-valid-corrupt,
                  unique_cache_files_valid=valid, unique_cache_files_corrupt=corrupt,
                  duplicate_tile_visits=total-len(states))
    if corrupt:
        result["warnings"].append("坏缓存含不可读、解码失败或尺寸异常，最多列出前三处。"
                                  "拼图遇到会停止，预检不改写或补下载。")
    return result


def inspect_trip(data: dict) -> dict:
    """简表接口。关闭时数量为零，完整清单 inventory 的停用计数仍为 None。"""
    r = inventory(data, base.TILE_CACHE)
    return dict(enabled=r["status"] == "planned", maps=len(r["maps"]),
                requests=r["tile_visits"] or 0, unique=r["unique_tiles"] or 0,
                cached=r["unique_cache_files_valid"] or 0, corrupt=r["unique_cache_files_corrupt"] or 0,
                missing=r["unique_cache_files_missing"] or 0, warnings=r["warnings"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("--cache", type=Path, default=Path(TILE_CACHE))
    p.add_argument("--out", type=Path, help="另存 UTF-8 格式的 JSON 报告")
    p.add_argument("--json", action="store_true", help=argparse.SUPPRESS)  # 默认即 JSON
    a = p.parse_args(argv)
    try:
        cache = a.cache.resolve()
        result = inventory(json.loads(a.data.read_text(encoding="utf-8")), cache)
        output = json.dumps(result, ensure_ascii=False, indent=2)
        if a.out is not None:
            dest = a.out.resolve()
            if dest == a.data.resolve() or (dest.exists() and dest.samefile(a.data)):
                raise ValueError("报告不能覆盖输入数据")
            if dest.is_relative_to(cache / "style8"):
                raise ValueError("报告不能写入瓦片目录")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(output + "\n", encoding="utf-8")
        print(output)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print("MAP PREFLIGHT ERROR:", exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
