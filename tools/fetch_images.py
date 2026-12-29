# -*- coding: utf-8 -*-
"""fetch_images.py —— 配图一条龙：Commons 检索 → 下载验图 → 署名清单（无 API key）
用法:
  py fetch_images.py search "洛阳 龙门石窟" [--limit 5]        # 检索并列出 标题/作者/许可
  py fetch_images.py fetch "File:XXX.jpg" --note "图注文字" [--out images]
                                                 # 下载 + PIL 完整性校验 + 记入 manifest
  py fetch_images.py manifest [--out images/署名清单.md]       # 生成署名清单 md
说明:
  - Commons API 免 key；下载后逐张 PIL load 校验（截断/损坏即 FAIL，不静默）
  - manifest.json 累积元数据（文件/作者/许可/图注/SHA256），署名清单 md 由它生成
"""
import argparse
import base64
import copy
import hashlib
import html
import io
from pathlib import Path
import tempfile
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "travel-roadbook-maker/1.0 (educational use)"}
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DIR = os.path.join(HERE, "..", "images")
MANIFEST = "manifest.json"


def _api(params):
    params = dict(params, format="json")
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    if data.get("error"):
        sys.exit("FAIL: Commons: " + str(data["error"].get("code", "query failed")))
    return data


def _strip_html(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _load_manifest(d):
    p = Path(d) / MANIFEST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def _save_manifest(d, items):
    _save_json(Path(d) / MANIFEST, items)


def _save_json(path, data):
    path = Path(path)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as fp:
        temp = Path(fp.name)
        json.dump(data, fp, ensure_ascii=False, indent=1)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _image(blob):
    """按文件内容核验，不信扩展名或网站标称格式。"""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(blob)) as im:
            im.verify()
        with Image.open(io.BytesIO(blob)) as im:
            im.load()
            typ = im.format
            size = im.size
    except ImportError:
        sys.exit("FAIL: install Pillow to verify image files.")
    except Exception as err:
        sys.exit("FAIL: invalid image: %s" % err)
    if typ not in ("JPEG", "PNG", "WEBP", "GIF"):
        sys.exit("FAIL: unsupported image format: " + str(typ))
    return typ.lower(), size


def _link(url):
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or any(ch.isspace() for ch in url)):
        sys.exit("FAIL: source and license links must be public web URLs.")
    return url


def _cc_url(lic):
    # 兼容旧清单。没有对应关系时不杜撰许可地址。
    if lic.upper() in ("CC0", "CC0 1.0"):
        return "https://creativecommons.org/publicdomain/zero/1.0/"
    match = re.fullmatch(r"CC (BY(?:-SA)?) ([1-4]\.[0-9])", lic, re.I)
    if match:
        return "https://creativecommons.org/licenses/%s/%s/" % (match[1].lower(), match[2])
    return ""


def _source(title):
    return "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe=":")


def _credit(record, item, en):
    """只有来自图库的下载记录可自动使用图库名，不按文件夹推定来源。"""
    def value(k):
        return str(record.get(k) or item.get(k) or "").strip()

    title = record.get("title") or ""
    old_commons = (title.startswith("File:") and record.get("sha256_16")
                   and not record.get("source") and not record.get("source_url"))
    commons = record.get("source") == "Wikimedia Commons" or old_commons
    label = "Wikimedia Commons" if commons else value("source")
    page = _link(value("source_url")) or (_source(title) if commons and title else "")
    author, lic = value("artist"), value("license")
    if not author or not lic or author == "?" or lic == "?":
        sys.exit("FAIL: verify artist and permission for " + item["file"])
    lic_url = _link(value("license_url")) or _cc_url(lic)
    if commons and (not page or (lic.upper().startswith("CC ") and not lic_url)):
        sys.exit("FAIL: check the file page and license link for " + item["file"])

    def anchor(s, url):
        s = html.escape(s)
        if not url:
            return s
        return '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (html.escape(url), s)

    result = ("Photo: " if en else "图：") + html.escape(author)
    if label or page:
        result += " / " + anchor(label or ("Source" if en else "来源"), page)
    result += " · " + anchor(lic, lic_url)
    if value("changes"):
        result += " · " + html.escape(value("changes"))
    return result


def cmd_search(args):
    data = _api({"action": "query", "generator": "search",
                 "gsrsearch": args.query, "gsrnamespace": 6, "gsrlimit": args.limit,
                 "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size",
                 "iiurlwidth": 1200})
    pages = data.get("query", {}).get("pages", {})
    rows = []
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        em = ii.get("extmetadata", {}) or {}
        rows.append({
            "title": p.get("title", ""),
            "artist": _strip_html((em.get("Artist") or {}).get("value", ""))[:60],
            "license": _strip_html((em.get("LicenseShortName") or {}).get("value", "")),
            "mime": ii.get("mime", ""),
            "size_kb": round(ii.get("size", 0) / 1024),
        })
    rows.sort(key=lambda r: r["title"])
    for i, r in enumerate(rows):
        print("%d. %s | %s | %s | %sKB" % (i + 1, r["title"], r["artist"] or "?", r["license"] or "?", r["size_kb"]))
    print("TOTAL %d — fetch 用完整 title" % len(rows))


def cmd_fetch(args):
    d = os.path.abspath(args.out)
    os.makedirs(d, exist_ok=True)
    title = args.title if args.title.startswith("File:") else "File:" + args.title
    data = _api({"action": "query", "titles": title,
                 "prop": "imageinfo", "iiprop": "url|extmetadata|mime",
                 "iiurlwidth": 1200})
    pages = data.get("query", {}).get("pages", {})
    ii = None
    for p in pages.values():
        if p.get("imageinfo"):
            ii = p["imageinfo"][0]
            title = p.get("title", title)
    if not ii:
        print("FAIL: no imageinfo for", title)
        sys.exit(1)
    em = ii.get("extmetadata", {}) or {}
    thumb = ii.get("thumburl") or ii.get("url")
    req = urllib.request.Request(thumb, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        blob = r.read()
    typ, (width, height) = _image(blob)
    ext = "jpg" if typ == "jpeg" else typ
    # 保留可读短名，并用完整标题摘要区分非拉丁文字和相同长前缀。
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(title[5:]).stem).strip("_")[:40] or "photo"
    key = hashlib.sha256(title.encode("utf8")).hexdigest()[:12]
    sha = hashlib.sha256(blob).hexdigest()
    fn = Path(d) / ("%s-%s-%s.%s" % (stem, key, sha[:12], ext))
    lic = _strip_html((em.get("LicenseShortName") or {}).get("value", ""))
    page = _link(ii.get("descriptionurl") or _source(title))
    lic_url = _link((em.get("LicenseUrl") or {}).get("value", "")) or _cc_url(lic)
    info = {"file": fn.name, "title": title, "note": args.note or "",
            "source": "Wikimedia Commons", "source_url": page, "license_url": lic_url,
            "artist": _strip_html((em.get("Artist") or {}).get("value", "")),
            "license": lic, "sha256": sha, "sha256_16": sha[:16], "bytes": len(blob)}
    items = [x for x in _load_manifest(d) if x.get("file") != fn.name]
    if fn.exists():
        if fn.read_bytes() != blob:
            sys.exit("FAIL: existing image differs. Choose another output folder.")
    else:
        with fn.open("xb") as fp:
            fp.write(blob)
    _save_manifest(d, items + [info])
    print("OK %dx%d %s %dKB | %s" % (width, height, fn.name, len(blob) // 1024, title))
    if not lic or not info["artist"]:
        print("WARN: verify missing credit information before embedding.")


def cmd_manifest(args):
    d = os.path.abspath(os.path.dirname(args.out)) if os.path.dirname(args.out) else DEFAULT_DIR
    items = _load_manifest(d)
    lines = ["# 配图署名清单（地点与许可须逐张复核）", "",
             "| 文件 | 图注 | 作者 | 许可 | 原始页面 | 许可页面 |",
             "|---|---|---|---|---|---|"]
    for x in items:
        fields = [x.get(k) or "" for k in ("file", "note", "artist", "license", "source_url", "license_url")]
        lines.append("| " + " | ".join(html.escape(t).replace("|", "&#124;").replace("\\n", " ") for t in fields) + " |")
    out = args.out if args.out.endswith(".md") else os.path.join(d, "署名清单.md")
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("manifest md written:", out, "(%d images)" % len(items))


def cmd_embed(args):
    """v1.20 候选九批（v128，M9C 实证）：配图回填正式入口——只写 days[n].photos_html 一个字段。
    禁制作侧手写脚本整份覆盖 trip_data（M9C inject_photos 用旧数据覆盖已修数据=restore_fixes 全量重放案）。
    plan.json 形态: {"1": [{"file": "xxx.jpg", "cap": "图注（非实拍须含「（示意）」）}, ...], "2": [...]}
    artist/license 从 images/manifest.json 或本地方案补齐（fetch 时已登记）；宽高 PIL 实读（禁手填）。
    保障: 写前留底 .bak-embed-时间戳；写后深比对断言——除目标 photos_html 外零变化。"""
    data_p = os.path.abspath(args.data)
    d = json.loads(Path(data_p).read_text(encoding="utf-8-sig"))
    # 署名前缀语言由数据 meta.lang 决定
    _data_lang = (d.get("meta") or {}).get("lang", "zh")
    # v1.20 图像选项（schema §5d）：photo:false=配置声明本册无每日风景照片——embed 入口拦，
    # 防止照片被回填进关照片的册子（成品闸矛盾闸兜底，这里是源头拦）。
    if not (d.get("image_options") or {}).get("photo", True):
        print("FAIL: image_options.photo=false —— 本册配置声明无照片，embed 拒绝执行；如需照片改回 photo:true")
        sys.exit(1)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8-sig"))
    imgdir = os.path.abspath(args.out)
    if not isinstance(plan, dict) or not plan:
        sys.exit("FAIL: empty or invalid photo plan")
    records = _load_manifest(imgdir)
    manifest = {x.get("file"): x for x in records}
    if len(manifest) != len(records):
        sys.exit("FAIL: duplicate photo manifest entries")
    per_day = {}
    for day_s, items in plan.items():
        if not re.fullmatch(r"[1-9][0-9]*", day_s) or not isinstance(items, list):
            sys.exit("FAIL: use one plan entry per day, numbered 1, 2, ...")
        n = int(day_s)
        if n > len(d.get("days", [])) or len(items) not in (2, 4):
            sys.exit("FAIL: choose a valid trip day with 2 or 4 photos.")
        figs = []
        for it in items:
            file = it.get("file", "")
            target = (Path(imgdir) / file).resolve()
            if not file or target.parent != Path(imgdir).resolve() or target.name != file or not target.is_file():
                sys.exit("FAIL: choose a file in the image folder: %s" % file)
            blob = target.read_bytes()
            meta = manifest.get(file, {})
            digest = hashlib.sha256(blob).hexdigest()
            if (meta.get("sha256") and meta["sha256"] != digest) or (
                    meta.get("sha256_16") and meta["sha256_16"] != digest[:16]):
                sys.exit("FAIL: source file has changed. Recheck the credit: %s" % file)
            ext, (w, h) = _image(blob)
            cap = html.escape(str(it.get("cap") or meta.get("note") or "").strip())
            if not cap:
                sys.exit("FAIL: add a checked caption for " + file)
            credit = _credit(meta, it, _data_lang == "en")
            b64 = base64.b64encode(blob).decode("ascii")
            figs.append('<figure><img src="data:image/%s;base64,%s" alt="%s" width="%d" height="%d">'
                        '<figcaption style="overflow-wrap:anywhere">%s · %s</figcaption></figure>'
                        % (ext, b64, cap, w, h, cap, credit))
        per_day[n] = "\n".join(figs)
    bak = data_p + ".bak-embed-" + time.strftime("%Y%m%d_%H%M%S") + "-" + str(time.time_ns())
    shutil.copy2(data_p, bak)
    before = json.loads(Path(data_p).read_text(encoding="utf-8-sig"))
    for n, fragment in per_day.items():
        d["days"][n - 1]["photos_html"] = fragment
    # 深比对断言：预期态=写前数据仅替换目标 photos_html——任何其他字段变化=内部错误，拒绝落盘
    expected = copy.deepcopy(before)
    for i, dy in enumerate(expected.get("days", [])):
        if (i + 1) in per_day:
            dy["photos_html"] = per_day[i + 1]
    if expected != d:
        print("FAIL: 检测到 photos_html 之外的字段变化（内部错误）——未落盘，数据未动")
        sys.exit(1)
    _save_json(data_p, d)
    print("EMBED_OK: %d 天已更新 | 只写 photos_html（深比对断言过）| 留底 %s"
          % (len(per_day), os.path.basename(bak)))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("search")
    sp.add_argument("query")
    sp.add_argument("--limit", type=int, default=5)
    sp.set_defaults(fn=cmd_search)
    fp = sub.add_parser("fetch")
    fp.add_argument("title")
    fp.add_argument("--note", default="")
    fp.add_argument("--out", default=str(DEFAULT_DIR))
    fp.set_defaults(fn=cmd_fetch)
    mp = sub.add_parser("manifest")
    mp.add_argument("--out", default="")
    mp.set_defaults(fn=cmd_manifest)
    ep = sub.add_parser("embed",
                        help="把已亲验图片回填 trip_data 的每日 photos_html（只动这一个字段）")
    ep.add_argument("data")
    ep.add_argument("--plan", required=True, help="plan.json: {day: [{file, cap}, ...]}")
    ep.add_argument("--out", default=str(DEFAULT_DIR))
    ep.set_defaults(fn=cmd_embed)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
