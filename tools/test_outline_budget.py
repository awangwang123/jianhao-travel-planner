"""Offline regression for one/three travelers, exchange, taxes and excluded items."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from gen_roadbook import r_cost, r_overview_body

HERE = Path(__file__).resolve().parent


def test():
    price = dict(tier="主选", verify_status="verified", category="门票",
                 label="门票", currency="JPY", amount=1000, unit="每人",
                 qty=2, price_mode="含税")
    data = dict(meta={"pax": {"adults": 2, "children": 1},
                      "fx": [{"base": "USD", "quote": "JPY", "rate": 150}]},
                days=[], expenses=[price,
                                   dict(price, label="另费", amount=2, qty=1,
                                        unit="每单", currency="USD",
                                        price_mode="净价+税", tax_rate=0.1),
                                   dict(price, tier="备选"),
                                   dict(price, inclusion={"included_in": "x"}),
                                   dict(price, verify_status="pending")])

    def run(d):
        with tempfile.TemporaryDirectory() as tmp:
            fn = Path(tmp) / "trip.json"
            fn.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            return subprocess.run([sys.executable, str(HERE / "pipeline.py"), "outline", str(fn)],
                                  capture_output=True, encoding="utf-8")

    one = copy.deepcopy(data)
    one["meta"]["pax"] = {"adults": 1}
    for d, total, n in [(data, 6330, 3), (one, 2330, 1)]:
        out = run(d)
        assert out.returncode == 0, out.stderr
        assert f"合计: {total} ~ {total} JPY（{n} 人）｜人均 {total//n} ~ {total//n}" in out.stdout
        assert "1 项费用待核" in out.stdout
        assert f"门票 {total} JPY" in r_cost(d)
    no_rate = copy.deepcopy(data)
    no_rate["meta"]["fx"][0]["base"] = "EUR"
    out = run(no_rate)
    assert out.returncode == 1 and "无法给出费用合计" in out.stdout and "合计:" not in out.stdout

    with contextlib.redirect_stdout(io.StringIO()):
        demo = json.loads((HERE.parent / "fixtures" / "demo" / "demo_full.json").read_text(encoding="utf-8"))
        demo["overview_structured"].pop("figure_html", None)
        assert '<div class="pp"' not in r_overview_body(demo)

    # V29（v1.21 候选）：unit=每人 的 qty 语义闸——人数填进 qty=双计必拦（南昌实测案）
    def v29(qty, label="门票", adults=2):
        d = copy.deepcopy(data)
        d["meta"]["pax"] = {"adults": adults, "children": 0}
        d["meta"]["fx"] = []  # 清汇率表：currency=CNY 免折算，排除 V10 干扰
        d["expenses"] = [dict(price, label=label, currency="CNY", qty=qty)]
        return d

    out = run(v29(2))  # qty==pax：双计形态必拦
    assert out.returncode == 1 and "V29" in out.stdout and "疑似人数误填进 qty" in out.stdout, out.stdout
    assert "合计:" not in out.stdout  # 不输出可能虚高的试算
    out = run(v29(1))  # 正确填法：每人 1 次
    assert out.returncode == 0 and "[PASS] V29" in out.stdout, out.stdout
    out = run(v29(2, label="门票 每人×2"))  # 书明出口：label 注明每人×N 放行
    assert out.returncode == 0 and "疑似人数误填" not in out.stdout, out.stdout
    out = run(v29(3))  # qty>1 且 ≠pax：WARN 提示确认但不拦
    assert out.returncode == 0 and "[WARN] V29" in out.stdout, out.stdout
    assert "[PASS] V29" not in out.stdout and "有待确认项" in out.stdout
    out = run(v29(3, label="门票 每人×2"))
    assert out.returncode == 0 and "[WARN] V29" in out.stdout and "标注与次数不符" in out.stdout
    for n in (-1, 0, 2.5, "2", True, None):
        out = run(v29(n, label="门票 每人×2"))
        assert out.returncode == 1 and "[FAIL] V29" in out.stdout and "正整数" in out.stdout
        assert "合计:" not in out.stdout and "Traceback" not in out.stderr
    for label in ("门票 每人×3", "门票 每人×2.5", "门票 每人×2 每人×3"):
        out = run(v29(2, label=label))
        assert out.returncode == 1 and "[FAIL] V29" in out.stdout
    out = run(v29(2.0, label="门票 每人×2"))
    assert out.returncode == 0 and "[PASS] V29" in out.stdout


if __name__ == "__main__":
    test()
    print("PASS: outline currencies, party size, prices and overview without figure_html")
