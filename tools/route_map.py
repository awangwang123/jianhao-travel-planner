# -*- coding: utf-8 -*-
"""route_map.py —— v1.20 真底图导览图通用生成器（数据驱动，替代每册手写地图脚本）
任务书二-1/二-2 + 2026-11-04 复核：地图由「册级专用脚本+硬编码时刻」改为
「通用渲染器 + trip_data.map_spec 数据」。换目的地=填 map_spec，不改工具。

用法: 从包根（或任意目录）跑: py tools/route_map.py <trip_data.json>
行为: 读顶层 map_spec → 逐图渲染（底图瓦片拼接+点位/连线/底注+图下列表）→
      写 maps/<base>.png 与 svg 文本 → 注入 trip_data（overview_structured.figure_html /
      days[].svg_html）→ 审计通过后回写 trip_data.json；审计失败不回写、exit 1。

硬闸（二轮复核四项的机制化）:
  A1 单源审计：产物文本中一切 HH:MM 必须经 slot/transport 引用或 EST 推算登记，
     孤儿时刻=FAIL（「读了数据≠渲染了该数据」——M7 假单源案）；
  A2 挂点校验：points[].slot_refs 与 ev 引用必须解析到本册真实 slot/transport（悬空=FAIL）
     ——「时刻挂在正确地点」的机检层；事件语义是否准确仍须人工逐节点复核（边界如实声明）；
  A3 出界断言：标注超 viewBox=WARN>0=FAIL；
  A4 未核实口径：points[].solid=false 渲染空心虚线点+「（示意）」——示意位与实现同规则。

底图: 包内 assets/basemap_tool.py（相对路径，无本机绝对依赖）；瓦片缓存 ~/.amap_tile_cache。
map_spec 形态见 schema.md §5c。print 只 ASCII。
"""
import sys, os, json, io, re, base64

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PKG, "assets"))   # 包内 basemap_tool（相对路径）
sys.path.insert(0, HERE)                          # fact.resolve_slot_t（正文同一闸门）
from basemap_tool import BasemapError, lonlat_to_tile_px, stitch, tile_window   # noqa: E402
from fact import resolve_slot_t                      # noqa: E402

PAD = 60
FS, FS_S, FS_NOTE = 26, 20, 15
C_MAIN = "#b03a2e"
DASH_BUS = "10 9"
WARN = []
_SRC, _EST, _TXT = [], [], []
W0 = [0, 0]
_LANG = "zh"  # Beta1：地图文案语言（单源=数据 meta.lang，main() 装填）

def _sketch_suffix():
    # Beta1 修正：布标预排/避让/连线/绘制必须共用同一个最终标签字符串——
    # 此前预计算按中文「（示意）」（4 全角）而英文绘制「 (sketch)」，宽度差约 25px 导致布局失真。
    return " (sketch)" if _LANG == "en" else "（示意）"

# ── 登记/解析 ────────────────────────────────────────────────
def T(sid, where=""):
    s = _SLOTS.get(sid)
    if s is None:
        raise ValueError("map_spec%s: slot %r 不存在（A2 悬空引用）" % (where, sid))
    t = str(resolve_slot_t(s["t"], _TR, "map_spec%s" % where))
    assert re.match(r"^\d{1,2}:\d{2}$", t), "slot %s 时刻形态异常: %r" % (sid, t)
    _SRC.append((t, "slot:%s" % sid))
    return t

def TT(ref, where=""):
    tr_id, _, field = ref.partition(".")
    tr = _TR.get(tr_id)
    v = tr
    for part in (field.split(".") if field else []):
        v = v.get(part) if isinstance(v, dict) else None
    if v in (None, ""):
        raise ValueError("map_spec%s: 正本 %r 解析为空（A2）" % (where, ref))
    _SRC.append((str(v), "transport:%s" % ref))
    return str(v)

def EST(sid, add_min, label, where=""):
    base = T(sid, where)
    m = re.match(r"(\d{1,2}):(\d{2})", base)
    mm = int(m.group(1)) * 60 + int(m.group(2)) + add_min
    t = "%02d:%02d" % (mm // 60, mm % 60)
    _EST.append((t, "%s+%dmin(%s)" % (base, add_min, label)))
    return t

def DIFF(t1, t2):
    _SRC.append((t1, "diff")); _SRC.append((t2, "diff"))
    a = re.match(r"(\d{1,2}):(\d{2})", t1); b = re.match(r"(\d{1,2}):(\d{2})", t2)
    return int(b.group(1)) * 60 + int(b.group(2)) - (int(a.group(1)) * 60 + int(a.group(2)))

def TIMES_IN(rec, label):
    for m in re.findall(r"\d{1,2}:\d{2}", json.dumps(rec, ensure_ascii=False)):
        _TXT.append((m, label))

def ev_render(evs, where):
    """ev 数组：{"t":"d2s3"|"tr001.arr_time"} 引用 / {"est":{"ref","add","label"}} 推算 /
    {"diff":{"est_ref","est_add","to"}} 分钟差（余量句）/ {"lit":"..."} 字面"""
    out = []
    for i, e in enumerate(evs):
        w = "%s.ev[%d]" % (where, i)
        if "lit" in e:
            out.append(str(e["lit"]))
        elif "est" in e:
            e2 = e["est"]
            out.append(EST(e2["ref"], int(e2["add"]), e2.get("label", ""), " " + w))
        elif "diff" in e:
            e2 = e["diff"]
            out.append(str(DIFF(EST(e2["est_ref"], int(e2["est_add"]), e2.get("label", ""), " " + w),
                                TT(e2["to"], " " + w))))
        elif "t" in e:
            v = e["t"]
            out.append(TT(v, " " + w) if "." in v and not re.match(r"^d\d+s\d+$", v) else T(v, " " + w))
        else:
            raise ValueError("%s: 未知 ev 形态 %r" % (w, e))
    return "".join(out)

# ── 几何/绘制 ────────────────────────────────────────────────
def node_px(lon, lat, z, bbox):
    lon_min, lat_min, lon_max, lat_max = bbox
    gx, gy = lonlat_to_tile_px(lon, lat, z)
    x0, y1 = lonlat_to_tile_px(lon_min, lat_min, z)
    x1, y0 = lonlat_to_tile_px(lon_max, lat_max, z)
    return gx - (x0 - PAD), gy - (y0 - PAD)

def b64png(path):
    return base64.b64encode(open(path, "rb").read()).decode()

def svg_wrap(base_png, body, note1, note2):
    b64 = b64png(base_png)
    w, h = W0[0], W0[1]
    style = ("width:auto;max-width:100%;max-height:520px;margin:10px auto;"
             "display:block;border-radius:12px")
    # Beta1：note 行出界检查（此前 note 无检测——总览图英文说明右超 121px 的盲区）
    for tag, note in (("note1", note1), ("note2", note2)):
        est_w = 14 + int(FS_NOTE * sum(0.55 if ord(c) < 0x2E80 else 1.0 for c in (note or "")))
        if est_w > w + 2:
            WARN.append("map %s overflows viewBox: right=%d > w=%d :: %s" % (tag, est_w, w, (note or "")[:50]))
    return (
        "<svg class='zoomable' xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink' "
        "viewBox='0 0 %d %d' width='%d' height='%d' style=\"%s\" role='img'>"
        "<image xlink:href='data:image/png;base64,%s' x='0' y='0' width='%d' height='%d'/>"
        "%s"
        "<text x='14' y='%d' font-size='%d' fill='#5a5246' opacity='0.92'>%s</text>"
        "<text x='14' y='%d' font-size='%d' fill='#5a5246' opacity='0.92'>%s</text>"
        "</svg>" % (w, h, w, h, style, b64, w, h, body, h - 14, FS_NOTE, esc(note1 or ""), h - 42, FS_NOTE, esc(note2 or ""))
    )

def auto_layout(points, pos, W, H):
    """v1.20 候选十批（M9D 复盘实证：防出界 anchor/dy 人工推算占制作侧约 4 分钟——自动布标替代）。
    未显式指定 anchor/dx/dy 的点：按图内位置自动选边（右 40% 左展/左 40% 右展）+垂直默认位+
    碰撞避让（标签矩形与已放置标签相交则 dy 步进尝试）；spec 显式指定的点照用制作侧值并登记占位。
    返回 [(point, anchor, dx, dy)]；仍出界的极端情形由 A3 出界审计兜底报 WARN。"""
    placed = []

    def est_w(label):
        return int(FS * sum(0.55 if ord(c) < 0x2E80 else 1.0 for c in label))

    def rect(x, y, anchor, dx, dy, w):
        # 判定框对齐真实渲染字形 bbox（Chrome 实测 26px 汉字 getBBox 高 35、顶 -28/底 +7
        # 相对基线）——原 FS+4 判定框比真实框矮，垂直相邻档出现「判定分离、渲染重叠 3px」
        # （M10 overview 秋水×八一贴面案）。
        tx = x + dx - (w / 2 if anchor == "middle" else (w if anchor == "end" else 0))
        return (tx, y + dy - FS - 4, tx + w, y + dy + 7)

    def hits(r):
        return any(not (r[2] < q[0] or r[0] > q[2] or r[3] < q[1] or r[1] > q[3]) for q in placed)

    all_dots = [(pos[p["key"]][0], pos[p["key"]][1]) for p in points]

    def hit_dot(r):
        # 标签矩形 vs 全部点圈：矩形最近点到点心的圆形精确距离 < 12（圈 r11+1px 呼吸）判撞。
        # 白描边相触不算撞（白边本为可读性设计，黑字压红圈面才算）——原 ±14 方框判定在角部
        # 过保守，曾拒掉文字距圈 1px 合法间隙的近位解（M10 驻点 end 位被滕王阁点框贴面拒案）。
        def _d(px, py):
            nx = max(r[0], min(px, r[2])); ny = max(r[1], min(py, r[3]))
            return ((nx - px) ** 2 + (ny - py) ** 2) ** 0.5
        # 判撞线=12（圈面 r11 + 1px 呼吸）：黑字压红圈面才是缺陷（dist<11）；白描边相触白描边
        # 不可见（白边本为可读性设计）——12~13 之间的候选合法，与渲染层断言同口径（r+1）
        return any(_d(cx, cy) < 12 for cx, cy in all_dots)

    NOTE_BAND = 65   # 底部两行说明（FS_NOTE=15×2+边距）——标签禁入，M10 驻点压「当次拉取」案

    def out(r):
        return r[0] < 0 or r[2] > W or r[1] < 0 or r[3] > H or r[3] > H - NOTE_BAND

    def place_one(x, y, w):
        """为单个点选位：首选边→换边→middle 居中错位→fallback（只避点圈的次优）→None。
        在 placed（当前已放置标签矩形）约束下求解。"""
        a = "end" if x > W * 0.6 else "start"
        base = 16 if y < H * 0.15 else (-16 if y > H * 0.85 else -12)
        # 首选边放不下（全出界）时自动换另一边再试（M10 overview 秋水广场案：靠右点向右展必出界，
        # 向左展可放——换边能力缺失曾使「不设手工锚点」的自动布标在此类点必 FAIL）。
        other = "start" if a == "end" else "end"
        sides = [(a, -14 if a == "end" else 14), (other, -14 if other == "end" else 14)]
        chosen = None
        fallback = None
        for a_c, dx_c in sides:
            # 间距扩展（14→18→22）：M10 overview 八一广场案——点簇饱和带里 14px 间距
            # 与已放标签/点框连环贴面（差 0px 被保守判撞），扩距即得全分离解。
            for gap in (0, 4, 8):
                dx_v = dx_c + gap if dx_c >= 0 else dx_c - gap
                for dy in (base, base + 18, base - 18, base + 36, base - 36, base + 54, base - 54):
                    r = rect(x, y, a_c, dx_v, dy, w)
                    if out(r):
                        continue
                    if not hits(r) and not hit_dot(r):
                        return (a_c, dx_v, dy, r)
                    if fallback is None and not hit_dot(r):
                        fallback = (a_c, dx_v, dy, r)
        if chosen is None:
            # 两边水平都放不下（点居中+标签宽 > 半幅）：middle 居中锚点+垂直错位，
            # 文字置于点上方（dy≤-16）/下方（dy≥42）避点圈（r=11，FS=26）；
            # 仍撞时 dx 水平微调（±20/±40）——M10 overview 八一广场案：下方带被
            # 滕王阁标签占 7px 重叠，微调左移即分离，纯垂直序列无解。
            for dy in (-16, -34, -52, -70, -88, 42, 60, 78, 96):
                for ddx in (0, -20, 20, -40, 40):
                    r = rect(x, y, "middle", ddx, dy, w)
                    if out(r) or hits(r) or hit_dot(r):
                        continue
                    return ("middle", ddx, dy, r)
        return fallback or None

    layout = []
    # 宽标签先放（显式锚点最优先）：大障碍先占位、小标签灵活补缝——label placement
    # 标准启发式。M10 overview 实证：窄标签先放会占掉宽标签的唯一近距解，把它挤到
    # 距点 100px+ 的远位（归属歧义）。
    order = sorted(range(len(points)),
                   key=lambda i: (0 if (("anchor" in points[i]) or ("dx" in points[i])
                                        or ("dy" in points[i])) else 1,
                                  -est_w(points[i]["label"] + ("" if points[i].get("solid", True) else _sketch_suffix()))))
    for idx in order:
        p = points[idx]
        x, y = pos[p["key"]]
        label = p["label"] + ("" if p.get("solid", True) else _sketch_suffix())
        w = est_w(label)
        if ("anchor" in p) or ("dx" in p) or ("dy" in p):
            a = p.get("anchor", "start")
            dx = int(p.get("dx", 14))
            dy = int(p.get("dy", -12))
            box = rect(x, y, a, dx, dy, w)
            if a not in ("start", "end", "middle") or out(box) or hits(box):
                WARN.append("explicit label overlaps or exceeds map: %s" % label)
            placed.append(box)
            layout.append([p, a, dx, dy, box, True])
            continue
        pick = place_one(x, y, w)
        if pick is None:
            pick = ("start", 14, -12, rect(x, y, "start", 14, -12, w))
        placed.append(pick[3])
        layout.append([p, pick[0], pick[1], pick[2], pick[3], False])
    # 复检重放（M10 overview 实证：贪心顺序放置=先放者不知后来者，两个 middle 同 dy
    # 的同纬度点终局相交；fallback 只避点圈不避标签相交。全量约束已知后对相交的
    # 自动放置标签重选一轮，消除顺序依赖）：
    for i, ent in enumerate(layout):
        if ent[5]:          # 显式锚点不重放
            continue
        r_i = ent[4]
        overlaps_label = any(ent[4] is not q and not (r_i[2] < q[0] or r_i[0] > q[2]
                                             or r_i[3] < q[1] or r_i[1] > q[3])
                    for q in placed)
        if not overlaps_label:
            continue
        placed = [q for q in placed if q is not r_i]
        x, y = pos[ent[0]["key"]]
        label = ent[0]["label"] + ("" if ent[0].get("solid", True) else _sketch_suffix())
        pick = place_one(x, y, est_w(label))
        if pick is not None and not any(not (pick[3][2] < q[0] or pick[3][0] > q[2]
                                             or pick[3][3] < q[1] or pick[3][1] > q[3])
                                        for q in placed):
            ent[0], ent[1], ent[2], ent[3], ent[4] = ent[0], pick[0], pick[1], pick[2], pick[3]
        else:
            # Beta1：避让失败（无碰撞空位）=标签将互撞——原实现静默放行，现并入 A3 同级警告。
            # 触发即 A3 WARN>0=FAIL，制作侧须缩短标签或改用编号短名。
            WARN.append("label overlap unresolved (no collision-free spot): %s" % label)
        placed.append(ent[4])
    for j, entry in enumerate(layout):
        x0, y0, x1, y1 = entry[4]
        if out(entry[4]):
            WARN.append("label outside free area: %s" % entry[0]["label"])
        for other in layout[:j]:
            u, v, u1, v1 = other[4]
            if min(x1, u1) > max(x0, u) and min(y1, v1) > max(y0, v):
                WARN.append("label collision: %s / %s" % (entry[0]["label"], other[0]["label"]))
    return [(e[0], e[1], e[2], e[3]) for e in layout]


def dot(x, y, place, solid=True, anchor="start", dx=14, dy=-12):
    label = place if solid else (place + "（示意）" if _LANG != "en" else place + " (sketch)")
    est_w = int(FS * sum(0.55 if ord(c) < 0x2E80 else 1.0 for c in label))
    tx = x + dx - (est_w / 2 if anchor == "middle" else (est_w if anchor == "end" else 0))
    ty = y + dy
    if tx < 0 or tx + est_w > W0[0] or ty - FS < 0 or ty > W0[1]:
        WARN.append("label out of bounds: %s tx=%d ty=%d" % (label, round(tx), round(ty)))
    if not solid:
        return ("".join([
            "<circle cx='%d' cy='%d' r='11' fill='rgba(255,255,255,0.75)' stroke='%s' "
            "stroke-width='3' stroke-dasharray='5 4'/>" % (x, y, C_MAIN),
            "<text x='%d' y='%d' font-size='%d' font-weight='bold' fill='#2b2620' "
            "stroke='#ffffff' stroke-width='5' paint-order='stroke' text-anchor='%s'>%s</text>"
            % (x + dx, ty, FS, anchor, esc(label))]))
    return ("".join([
        "<circle cx='%d' cy='%d' r='11' fill='%s' stroke='#ffffff' stroke-width='3'/>" % (x, y, C_MAIN),
        "<text x='%d' y='%d' font-size='%d' font-weight='bold' fill='#2b2620' "
        "stroke='#ffffff' stroke-width='5' paint-order='stroke' text-anchor='%s'>%s</text>"
        % (x + dx, ty, FS, anchor, esc(label))]))

def leader_line(x, y, rx1, ry1, rx2, ry2):
    """远位标签引线（2026-11-13 设计口径：读者不猜就知道标签对应哪个点——
    自动布标在密集簇可能给出远位解，零碰撞≠归属清晰；文字没重叠不代表读者知道它指哪个点）。
    从点圈边缘到标签字形框最近点的细实线；实线细线与动线（粗）/车行段（虚）区分。"""
    nx = max(rx1, min(x, rx2)); ny = max(ry1, min(y, ry2))
    dist = ((nx - x) ** 2 + (ny - y) ** 2) ** 0.5 or 1
    ux, uy = (nx - x) / dist, (ny - y) / dist
    return ("<line x1='%d' y1='%d' x2='%d' y2='%d' stroke='%s' stroke-width='1.5' opacity='0.55'/>"
            % (round(x + ux * 14), round(y + uy * 14), round(nx), round(ny), C_MAIN))


def path(points, dash, width=6):
    pts = " ".join("%d,%d" % p for p in points)
    dashattr = "stroke-dasharray='%s'" % dash if dash else ""
    return ("<polyline points='%s' fill='none' stroke='#4a6a8a' stroke-width='%d' "
            "stroke-linecap='round' stroke-linejoin='round' %s opacity='0.85'/>"
            % (pts, width, dashattr))

def list_html(rows):
    h = ["<div style='font-size:14px;line-height:1.85;margin-top:8px;max-width:100%;overflow-wrap:anywhere'>"]
    for r in rows:
        h.append("<b>%s</b> — %s<br/>" % (esc(r.get("place", "")), esc(r.get("ev_text", ""))))
    if _LANG == "en":
        h.append("<span style='color:#5a5246'>(approx. = arrival derived from the day plan; hollow dot = area-level sketch, precise spot to confirm on site)</span></div>")
    else:
        h.append("<span style='color:#5a5246'>（「约」=按行程正文时长推算的估计抵达；"
                 "空心点=片区示意，精确位待确认）</span></div>")
    return "".join(h)

def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

# ── 主流程 ────────────────────────────────────────────────────
def _font_size(width):
    return 26 if width >= 450 else (20 if width >= 350 else 16)


def plan_labels(data):
    """在读取任一瓦片前检查全册，与成图共用坐标、标签、锚点及字号。"""
    global FS, _LANG, WARN
    saved = FS, _LANG, WARN
    layouts = {}
    try:
        _LANG = (data.get("meta") or {}).get("lang", "zh")
        for name, mp in (data.get("map_spec") or {}).get("maps", {}).items():
            WARN = []
            bbox, z = tuple(mp["bbox"]), int(mp["z"])
            (left, top, right, bottom), _ = tile_window(bbox, z)
            width, height = int(right-left), int(bottom-top)
            points = mp.get("points") or []
            pos = {p["key"]: node_px(*p["lonlat"], z, bbox) for p in points}
            if len(points) != len(pos):
                raise ValueError("%s 地图点位编号重复" % name)
            FS = _font_size(width)
            layout = auto_layout(points, pos, width, height)
            for field in ("note1", "note2"):
                note = mp.get(field) or ""
                if note and (height < 65 or 14 + int(FS_NOTE * sum(
                        .55 if ord(c) < 0x2E80 else 1 for c in note)) > width+2):
                    WARN.append("%s outside map: %s" % (field, note[:50]))
            if WARN:
                raise ValueError("%s 地图文字重叠或越界，请缩短名称或调整锚点：%s" %
                                 (name, " / ".join(dict.fromkeys(WARN))))
            layouts[name] = (width, height, pos, layout)
        return layouts
    finally:
        FS, _LANG, WARN = saved


def main():
    global _SLOTS, _TR, _LANG
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    data_path = os.path.abspath(sys.argv[1])
    d = json.load(io.open(data_path, encoding="utf-8"))
    # Beta1：地图文案语言单源=数据的 meta.lang（pipeline 只传数据路径，这里自取）
    _LANG = (d.get("meta") or {}).get("lang", "zh")
    # v1.20 图像选项（schema §5d）：map:false=配置声明关闭，显式跳过（非静默）；
    # 数据闸 V27 已拦「声明关图却带 map_spec.maps」矛盾——走到这里还带 maps 即入口兜底拦。
    if not (d.get("image_options") or {}).get("map", True):
        if (d.get("map_spec") or {}).get("maps"):
            print("FAIL: image_options.map=false 但 map_spec.maps 非空——配置与数据矛盾（先跑 validate_trip_data 看 V27）")
            sys.exit(1)
        print("⏭ image_options.map=false —— 配置声明本册无地图，跳过导览图生成。")
        return
    spec = d.get("map_spec")
    if not isinstance(spec, dict) or not spec.get("maps"):
        # v1.20 候选九批（v128，M9 实证）：禁静默跳过——无真底图必须显式声明，
        # 制作侧与 pipeline 输出都能看到，杜绝「渲染静默退回已否定样式」无感知通过。
        print("WARN: no map_spec / maps empty -> NO real-basemap guide map this book.")
        print("  Rendering falls back to schematic SVG; declare schematic wording in")
        print("  delivery notes, or fill map_spec per schema.md 5c (survey coords, no fabrication).")
        return
    _SLOTS = {}
    for dy in d["days"]:
        for s in dy["slots"]:
            _SLOTS[s["id"]] = {"t": s["t"], "text": s["text"], "day": dy["day"]}
    _TR = {r["id"]: r for r in list(d.get("transports", [])) + list(d.get("flights", [])) if r.get("id")}
    all_ids = set(_SLOTS.keys())
    # A2 挂点校验：spec 里声明的 slot_refs 必须全部可解析
    for name, mp in (spec.get("maps") or {}).items():
        for p in mp.get("points", []):
            for ref in p.get("slot_refs", []):
                if ref not in all_ids:
                    raise ValueError("map_spec.%s.points[%s].slot_refs: %r 悬空（A2）" % (name, p.get("key"), ref))
    for tr in d.get("transports", []):
        TIMES_IN(tr, "transport:%s" % tr.get("id"))
    for tk in d.get("tickets", []):
        TIMES_IN(tk, "ticket:%s" % tk.get("id"))
    for dy in d["days"]:
        for s in dy["slots"]:
            TIMES_IN(s, "slot:%s" % s.get("id"))

    try:
        layouts = plan_labels(d)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        print("MAP LABEL PREFLIGHT FAIL:", exc)
        sys.exit(1)
    print("MAP LABEL PREFLIGHT OK: %d maps (estimated boxes)" % len(layouts))
    maps_dir = os.path.join(os.path.dirname(data_path), "maps")
    os.makedirs(maps_dir, exist_ok=True)
    products = []
    for name, mp in (spec.get("maps") or {}).items():
        bbox, z = mp["bbox"], int(mp["z"])
        print("[%s] stitch..." % name)
        try:
            meta = stitch(tuple(bbox), z, os.path.join(maps_dir, mp["base"]))
        except BasemapError as exc:
            print("FAIL: 地图 %s：%s。请核查底图来源与缓存；本次不回写地图、不生成新成品。" % (name, exc))
            sys.exit(1)
        W0[0], W0[1] = meta["w"], meta["h"]
        # Beta1：字号随画布宽自适应——窄竖图（如 294px）配 26px 长英文标签必出界
        #（西安三图实测 8 处右缘裁切）；宽高比档位换算，est_w/出界检查自动跟随。
        global FS
        width, height, pos, _layout = layouts[name]
        if (width, height) != (meta["w"], meta["h"]):
            raise ValueError("底图实际尺寸与预检不符，请核对裁剪范围")
        FS = _font_size(width)
        body = []
        for ln in mp.get("lines", []):
            body.append(path([pos[k] for k in ln["via"]],
                             DASH_BUS if ln.get("dash") else "",
                             int(ln.get("width", 6))))
        # 预收集全部标签字形框（引线遮挡判定用）
        _frames = []
        for p, _a, _dx, _dy in _layout:
            label = p["label"] + ("" if p.get("solid", True) else _sketch_suffix())
            _w = int(FS * sum(0.55 if ord(c) < 0x2E80 else 1.0 for c in label))
            _tx = x0 = pos[p["key"]][0] + _dx - (_w / 2 if _a == "middle" else (_w if _a == "end" else 0))
            _ty = pos[p["key"]][1] + _dy
            _frames.append((p["key"], _tx, _ty - FS - 4, _tx + _w, _ty + 7))

        def _seg_in_rect(x1, y1, x2, y2, fr):
            # fr=(tx, ry1, rx2, ry2)：x 区间=[fr[0],fr[2]]，y 区间=[fr[1],fr[3]]
            for i in range(13):
                t = i / 12.0
                px, py = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
                if fr[0] <= px <= fr[2] and fr[1] <= py <= fr[3]:
                    return True
            return False

        _tag_no = 0
        for p, _a, _dx, _dy in _layout:
            x, y = pos[p["key"]]
            # 远位标签归属（设计口径：读者不猜就知道标签对应哪个点——文字没重叠不代表知道指哪个点）：
            # 间隙 >30px 为远位；直线引线不被其他标签遮挡时画引线；被遮挡时升编号模式
            #（点圈角标+标签编号前缀，对号不跟线——M10 overview 驻点引线穿秋水宽条带案）。
            label = p["label"] + ("" if p.get("solid", True) else _sketch_suffix())
            _w = int(FS * sum(0.55 if ord(c) < 0x2E80 else 1.0 for c in label))
            _tx = x + _dx - (_w / 2 if _a == "middle" else (_w if _a == "end" else 0))
            _ty = y + _dy
            _fr = (_tx, _ty - FS - 4, _tx + _w, _ty + 7)
            _nx = max(_tx, min(x, _tx + _w)); _ny = max(_ty - FS - 4, min(y, _ty + 7))
            _gap = ((_nx - x) ** 2 + (_ny - y) ** 2) ** 0.5 - 11
            _leader_label = p["label"]
            if _gap > 30:
                _blocked = any(ent[0] != p["key"] and _seg_in_rect(x, y, _nx, _ny, ent[1:])
                               for ent in _frames)
                if not _blocked:
                    body.append(leader_line(x, y, _tx, _ty - FS - 4, _tx + _w, _ty + 7))
                else:
                    _tag_no += 1
                    _leader_label = "%d %s" % (_tag_no, p["label"])
                    body.append("<text x='%d' y='%d' font-size='15' font-weight='bold' fill='#ffffff' "
                                "text-anchor='middle'>%d</text>" % (x, y + 5, _tag_no))
            body.append(dot(x, y, _leader_label, solid=p.get("solid", True),
                            anchor=_a, dx=_dx, dy=_dy))
        rows = []
        for i, r in enumerate(mp.get("list", [])):
            rows.append({"place": r["place"],
                         "ev_text": ev_render(r["ev"], ".%s.list[%d]" % (name, i))})
        svg = svg_wrap(os.path.join(maps_dir, mp["base"]), "".join(body),
                       mp.get("note1", ""), mp.get("note2", ""))
        html = svg + list_html(rows)
        products.append(html)
        io.open(os.path.join(maps_dir, "%s_map.svg.txt" % name), "w", encoding="utf-8").write(html)
        tgt = mp.get("target", {})
        if tgt.get("figure"):     # 总览：overview_structured.figure_html
            d.setdefault("overview_structured", {})["figure_html"] = html
        if tgt.get("day"):        # 逐日：days[n].svg_html（day 从 1 计）
            d["days"][tgt["day"] - 1]["svg_html"] = html
        print("[%s] ok %dx%d, list=%d" % (name, meta["w"], meta["h"], len(rows)))
    if spec.get("clear_routes"):
        d["routes"] = []   # 真底图接管导览图后，竖向流程图路线数据退役（V15 空列表=ok 声明）

    # A1/A3 审计：产物中一切 HH:MM 须登记在案；出界 WARN>0=FAIL。审计不过不回写。
    blob = "\n".join(products)
    found = re.findall(r"\d{1,2}:\d{2}", blob)
    legal = {t for t, _ in _SRC} | {t for t, _ in _EST} | {t for t, _ in _TXT}
    orphans = sorted({t for t in found if t not in legal})
    ok = True
    if orphans:
        print("AUDIT FAIL: orphan times: %r" % orphans)
        ok = False
    if WARN:
        for w in WARN:
            print("BOUNDS FAIL: %s" % w)
        ok = False
    if not ok:
        sys.exit(1)
    log = io.open(os.path.join(os.path.dirname(data_path), "..", "_maps_audit.txt"), "w", encoding="utf-8") \
        if os.path.isdir(os.path.join(os.path.dirname(data_path), "..")) else io.open("_maps_audit.txt", "w", encoding="utf-8")
    for t, s in _SRC:
        log.write("SRC  %s  <- %s\n" % (t, s))
    for t, s in _EST:
        log.write("EST  %s  <- %s\n" % (t, s))
    for t, s in _TXT:
        log.write("TXT  %s  <- %s\n" % (t, s))
    log.close()
    json.dump(d, io.open(data_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("AUDIT OK: %d times all registered (src=%d est=%d txt=%d); bounds WARN=0; injected+saved"
          % (len(set(found)), len(_SRC), len(_EST), len(_TXT)))


if __name__ == "__main__":
    if hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    main()
