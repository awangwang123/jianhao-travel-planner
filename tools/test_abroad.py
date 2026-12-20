# -*- coding: utf-8 -*-
"""test_abroad.py —— v1.2 出境合成测试（任务书④：跨日/时区/多币种确定性测试）
样本: fixtures/synth_abroad_sample.json（曼谷 2 天：红眼跨日航班/时区 +07:00/THB 双币）
断言:
  1. 合法出境样本 → validate 全 PASS（格式层兼容出境实证）
  2. fx 毒化（rate=0） → V07 拦截（既有能力回归）
  3. fx 缺 THB 通路 → V10 拦截（既有能力回归）
  4. 汇率预抓 → 离线模拟主备切换、报价校验及预算来源展示
盲区声明（如实，非工具缺陷登记）: 时差直减时长/门票绑日期错位的**语义级**校验
  属出境规则配置工程（后续），本测试只证明格式层与既有闸门行为。"""
import copy
import datetime
import io
import json
import os
import subprocess
import sys
from unittest.mock import patch

import prep_fetch
from gen_roadbook import r_cost

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "..", "fixtures", "synth_abroad_sample.json")
RESULT = os.path.join(HERE, "test_abroad_result.txt")
OUT = io.open(RESULT, "w", encoding="utf-8")
fails = []


def ok(name, cond, detail=""):
    OUT.write(("PASS " if cond else "FAIL ") + name + ((" | " + detail) if detail else "") + "\n")
    if not cond:
        fails.append(name)


def run_val(doc, tag):
    p = os.path.join(HERE, f"_abroad_{tag}.json")
    io.open(p, "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False))
    r = subprocess.run([sys.executable, os.path.join(HERE, "validate_trip_data.py"), p],
                       capture_output=True)
    txt = (r.stdout or b"").decode("utf-8", errors="replace") + (r.stderr or b"").decode("utf-8", errors="replace")
    os.remove(p)
    return r.returncode, txt


base = json.load(io.open(SAMPLE, encoding="utf-8"))

# 1. 合法出境样本
rc, txt = run_val(base, "legal")
ok("合法出境样本全 PASS（含跨日红眼/时区/THB）", rc == 0 and "RESULT: PASS" in txt)

# 2. fx rate=0 毒化 → V07 拦
poison = copy.deepcopy(base)
poison["meta"]["fx"][0]["rate"] = 0
rc, txt = run_val(poison, "fx0")
ok("fx rate=0 被 V07 拦", rc == 1 and "[FAIL] V07" in txt and "汇率必须>0" in txt)

# 3. fx 缺 THB 通路毒化 → V10 拦
poison = copy.deepcopy(base)
poison["meta"]["fx"] = []
rc, txt = run_val(poison, "nofx")
ok("fx 缺 THB 通路被 V10 拦", rc == 1 and "V10" in txt and ("无法折算" in txt or "fx 缺通路" in txt))

# 4. utc_offset 格式毒化 → V07 拦
poison = copy.deepcopy(base)
poison["meta"]["timezones"][0]["utc_offset"] = "7"
rc, txt = run_val(poison, "tz")
ok("utc_offset 非 ±HH:MM 被 V07 拦", rc == 1 and "不是 ±HH:MM" in txt)

# 5. 不访问网络。使用相对日期，允许跨周末沿用最近交易日的报价。
today = datetime.date.today()
recent = (today - datetime.timedelta(days=3)).isoformat()


def quote(currency="USD", rate=6.7, day=recent, amount=1):
    return json.dumps({"base": currency, "rates": {"CNY": rate}, "date": day, "amount": amount})


with patch.object(prep_fetch, "_get", side_effect=TimeoutError()) as get:
    res = prep_fetch.fx("USD")
    ok("默认只请求主接口", "error" in res and get.call_count == 1
       and get.call_args.args[0].startswith("https://api.frankfurter.dev/"))
with patch.object(prep_fetch, "_get", return_value=quote()) as get:
    res = prep_fetch.fx("USD", allow_fallback=True)
    ok("主接口成功不访问备用", get.call_count == 1 and res["source"] == "ECB via frankfurter.dev")
    ok("交易日与带时区的抓取时间分开", res["date"] == recent
       and datetime.datetime.fromisoformat(res["fetched_at"]).utcoffset() is not None)
with patch.object(prep_fetch, "_get", side_effect=[TimeoutError(), quote()]) as get:
    fallback = prep_fetch.fx("USD", allow_fallback=True)
    ok("明确开启且主接口超时后切换", fallback.get("rate") == 6.7 and get.call_count == 2
       and get.call_args.args[0].startswith("https://allratestoday.com/"))
    ok("两个接口共用单币种超时预算", sum(c.kwargs["timeout"] for c in get.call_args_list) <= 20)
with patch.object(prep_fetch, "_get", side_effect=TimeoutError()) as get:
    res = prep_fetch.fx("USD", allow_fallback=True)
    ok("双超时不再重试", get.call_count == 2 and "error" in res and "rate" not in res)
with patch.object(prep_fetch, "_get", side_effect=TimeoutError()) as get:
    with patch.object(prep_fetch.time, "monotonic", side_effect=[0, 0, 21]):
        res = prep_fetch.fx("USD", allow_fallback=True)
    ok("已耗尽时间则不发起第二次请求", get.call_count == 1 and "error" in res)

for label, bad in [
    ("币种错误", quote(currency="EUR")), ("不是单位报价", quote(amount=10)),
    ("零", quote(rate=0)), ("负数", quote(rate=-1)), ("空值", quote(rate=None)),
    ("布尔值", quote(rate=True)), ("无穷大", quote(rate=float("inf"))),
    ("非数值", quote(rate=float("nan"))), ("数字字符串", quote(rate="6.7")),
    ("日期错误", quote(day="2026-02-30")), ("过期", quote(day="2000-01-01")),
    ("未来", quote(day=(today + datetime.timedelta(days=2)).isoformat())),
    ("缺少币种", json.dumps({"date": recent, "rates": {"CNY": 7}})),
    ("响应损坏", b"{"),
]:
    with patch.object(prep_fetch, "_get", side_effect=[bad, quote()]):
        res = prep_fetch.fx("USD", allow_fallback=True)
        ok("主接口异常转备用：" + label, res.get("rate") == 6.7 and res.get("source") == "ECB via allratestoday.com")
    with patch.object(prep_fetch, "_get", side_effect=[TimeoutError(), bad]) as get:
        res = prep_fetch.fx("USD", allow_fallback=True)
        ok("备用异常不出汇率：" + label, get.call_count == 2 and "error" in res and "rate" not in res)

# 6. 仅实际参与主案折算的备用汇率需要署名。
credit = 'href="https://allratestoday.com/"'
sample = copy.deepcopy(base)
ok("其他来源不加链接", credit not in r_cost(sample))
sample["meta"]["fx"].append({"base": "USD", "quote": "CNY", "rate": fallback["rate"],
                            "checked_at": fallback["fetched_at"][:10], "source": fallback["source"]})
ok("未使用的备用报价不加链接", credit not in r_cost(sample))
sample["meta"]["fx"][0]["source"] = fallback["source"]
ok("主案多笔折算只署名一次", r_cost(sample).count(credit) == 1)

OUT.write("盲区声明: 时差直减时长/门票绑日期错位的语义级校验属出境规则配置工程（后续），本套只测格式层与既有闸门。\n")
OUT.write("RESULT: %s (%d fails)\n" % ("ALL PASS" if not fails else "HAS FAIL", len(fails)))
try:
    print("RESULT: %s (%d fails) -- %s" % ("ALL PASS" if not fails else "HAS FAIL", len(fails), RESULT))
except Exception:
    pass
sys.exit(0 if not fails else 1)
