# -*- coding: utf-8 -*-
"""确定性数据预抓聚合入口（公用版 v1.14 起收录：LLM 介入前一次抓完，输出单一 JSON）
用法: py prep_fetch.py "城市名" "lat,lon" "2026-11-16" [--days 8] [--out prep_data.json] [--allow-allratestoday]
  坐标=目的地中心（Nominatim 可查）；日期=出发日
抓取清单（全部为确定性 API，无需判断力）：①日照日出（sunrise-sunset.org 逐日）
②汇率（默认仅 Frankfurter，显式允许后才在失败时改查 AllRatesToday）③POI 坐标批量（Nominatim，从 stdin 传 POI 列表可选）
产出: JSON 落盘+控制台摘要。天气/门票/美食=判断性数据，仍走 LLM 实查通路（铁律 1 不适用本脚本）。
"""
import datetime, json, math, sys, time, urllib.request, urllib.parse
from http.client import HTTPException

def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "travel-planner-prep/1.0"})
    return urllib.request.urlopen(req, timeout=timeout).read()

def sun(lat, lon, dates):
    out = {}
    for d in dates:
        try:
            j = json.loads(_get("https://api.sunrise-sunset.org/json?lat=%s&lng=%s&date=%s&formatted=0" % (lat, lon, d)))
            r = j.get("results", {})
            out[d] = {"sunrise": r.get("sunrise"), "sunset": r.get("sunset"), "day_length_s": r.get("day_length")}
        except Exception as e:
            out[d] = {"error": repr(e)[:60]}
        time.sleep(1.0)
    return out

# 两个接口都转发欧洲央行参考价。备用服务只在明确允许时使用。
FX_TIMEOUT = 20  # 每个币种的网络超时预算（秒）
FX_MAX_AGE_DAYS = 7  # 预抓工具的防过期策略，给周末和休市日留余量
FX_SOURCES = (
    ("https://api.frankfurter.dev/v1/latest?base=%s&symbols=CNY", "ECB via frankfurter.dev"),
    ("https://allratestoday.com/api/compat/frankfurter/latest?base=%s&symbols=CNY", "ECB via allratestoday.com"),
)

def _checked_rate(data, base, today):
    if data["base"] != base:
        raise ValueError("返回的基准币种与请求不符")
    amount = data.get("amount", 1)
    if isinstance(amount, bool) or amount != 1:
        raise ValueError("需要每 1 单位外币的报价")
    rate = data["rates"]["CNY"]
    if type(rate) not in (int, float) or not math.isfinite(rate) or rate <= 0:
        raise ValueError("人民币汇率须为有限正数")
    day = datetime.date.fromisoformat(data["date"])
    if day.isoformat() != data["date"] or not 0 <= (today - day).days <= FX_MAX_AGE_DAYS:
        raise ValueError("报价日期格式异常、在未来或超过 %d 天" % FX_MAX_AGE_DAYS)
    return rate

def fx(base, *, allow_fallback=False):
    sources = FX_SOURCES if allow_fallback else FX_SOURCES[:1]
    deadline = time.monotonic() + FX_TIMEOUT
    errors = []
    for url, source in sources:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            errors.append("汇率查询超时")
            break
        try:
            timeout = min(remaining, FX_TIMEOUT / len(sources))
            j = json.loads(_get(url % base, timeout=timeout))
            fetched = datetime.datetime.now().astimezone()
            rate = _checked_rate(j, base, fetched.date())
            return {"rate": rate, "date": j["date"], "source": source,
                    "fetched_at": fetched.isoformat(timespec="seconds")}
        except (OSError, HTTPException, ValueError, TypeError, KeyError, OverflowError) as e:
            errors.append("%s: %s" % (source, repr(e)[:80]))
    return {"error": " | ".join(errors)}

def geocode(name):
    try:
        q = urllib.parse.urlencode({"q": name, "format": "json", "limit": 1})
        j = json.loads(_get("https://nominatim.openstreetmap.org/search?" + q))
        if j:
            return {"lat": float(j[0]["lat"]), "lon": float(j[0]["lon"]), "display": j[0]["display_name"][:70]}
        return {"error": "MISS"}
    except Exception as e:
        return {"error": repr(e)[:60]}

def main():
    city, latlon, start = sys.argv[1], sys.argv[2], sys.argv[3]
    days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 8
    outp = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "prep_data.json"
    lat, lon = [float(x) for x in latlon.split(",")]
    allow_fallback = "--allow-allratestoday" in sys.argv[4:]
    d0 = datetime.date.fromisoformat(start)
    dates = [(d0 + datetime.timedelta(days=i)).isoformat() for i in range(days)]
    data = {"city": city, "center": {"lat": lat, "lon": lon}, "dates": dates,
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "sun": sun(lat, lon, dates), "fx_note": "汇率按目的地币种在下方 fx 字段；本脚本默认输出 EUR/USD 参考",
            "fx_EUR": fx("EUR", allow_fallback=allow_fallback),
            "fx_USD": fx("USD", allow_fallback=allow_fallback)}
    for currency in ("EUR", "USD"):
        result = data["fx_" + currency]
        if "error" in result:
            print("未取得 %s 汇率，须另行核实：%s" % (currency, result["error"]), file=sys.stderr)
    json.dump(data, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = sum(1 for v in data["sun"].values() if "sunset" in v)
    print("DONE %s：日照 %d/%d 天 | EUR=%s | 落盘 %s" % (
        city, ok, len(dates), data["fx_EUR"].get("rate", "?"), outp))

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
