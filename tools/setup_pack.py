# -*- coding: utf-8 -*-
"""setup_pack.py —— 首次开工一条命令：校验 SHA256 → 中文名安全解压 → 清点 → 复制工作副本
用法:
  py setup_pack.py <下载的zip路径> --sha256 <发布页标注值> [--work pkg_work]
说明:
  - Windows 自带解压会损坏 assets 下中文文件名（洛阳实测缺陷①）——本工具用 Python zipfile
    按 UTF-8 标志解压，杜绝该坑
  - 把同版本的安装脚本和 ZIP 放在一起；保留原 ZIP，安装不覆盖已有目录
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile

TOP = "jianhao-travel-planner"


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("zip_path")
    ap.add_argument("--sha256", default="", help="发布页标注的 SHA256（建议必填，防下载损坏）")
    ap.add_argument("--work", default="pkg_work", help="工作副本目录（默认 pkg_work）")
    args = ap.parse_args()

    zp = os.path.abspath(args.zip_path)
    if not os.path.exists(zp):
        print("FAIL: zip not found:", zp)
        sys.exit(1)
    got = sha256_file(zp)
    print("sha256:", got)
    if args.sha256:
        want = args.sha256.strip().lower()
        if got != want:
            print("FAIL: SHA256 mismatch (want %s) — 重新下载后再试" % want)
            sys.exit(1)
        print("SHA256 match OK")

    work = os.path.abspath(args.work)
    if os.path.lexists(work):
        print("FAIL: 工作目录已存在，未覆盖:", work)
        print("请用 --work 指定一个新的目录。")
        sys.exit(1)

    with tempfile.TemporaryDirectory(prefix="jianhao-unpack-") as unz:
        with zipfile.ZipFile(zp) as z:
            z.extractall(unz)
        src = os.path.join(unz, TOP)
        if not os.path.isdir(src):
            print("FAIL: 解压后找不到", TOP)
            sys.exit(1)
        if not os.path.isfile(os.path.join(src, "assets", "路书_基准骨架.html")):
            print("FAIL: 包中缺少中文文件名的路书基准骨架，未创建工作目录")
            sys.exit(1)
        n = sum(len(fs) for _, _, fs in os.walk(src))
        print("unzipped: %d files" % n)
        os.makedirs(os.path.dirname(work), exist_ok=True)
        try:
            shutil.copytree(src, work)
        except FileExistsError:
            print("FAIL: 工作目录已存在，未覆盖:", work)
            sys.exit(1)
    print("work copy:", work, "(%d files)" % n)
    print("SETUP_OK — 进入工作目录后生成首册：")
    print("  python tools/pipeline.py full fixtures/demo/demo_full.json my-demo.html")


if __name__ == "__main__":
    main()
