# -*- coding: utf-8 -*-
"""
gen_roadbook.py —— P3 M2 渲染引擎 v0.1
输入: pilot_italy/trip_data.json + 基准骨架（style 指纹不动）
输出: pilot_italy/render_v01.html
范围: overview/day1-3/cost/sos 全渲染（带 data-ref 溯源）；day4-5/intel 删除；
      drive/boost/ticket/tips/stay/eat/gift = v0.1 占位（后续里程碑补）
验收: 骨架指纹断言 + checklist v1.9 + 人工对比
"""
import io, json, re, sys, os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pricing import expense_mult, format_budget_range  # 计费口径唯一正本（Codex 五轮复核）
from slow_walk import compile_walk, render_slot_status, render_walk
from fact import fact_display, resolve_slot_t, fill_slot_text  # 事实展示派生唯一正本（R6 fact 接通；R8 引用派生；R9 文案占位符）
from consistency import (  # 骨架 pin / CSS 资产 / 版式闸，与 pipeline 用的是同一套
    verify_skeleton_assets, collect_problems, css_of, fingerprint_text)

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "pilot_italy", "trip_data.json")
OUT = os.path.join(ROOT, "pilot_italy", "render_v02.html")
# ---------- v1.20-en：成品语言配置（english-edition）----------
# meta.lang = "en" 时成品结构文案走英文；地点名等数据内容由制作者填写（中英并列）。
# 骨架资产不改（CSS 指纹不受影响），骨架 body 的固定中文由渲染尾部 _skeleton_en 替换。
LT_ZH = {
    "today_badge": "· 今天",
    "cam_line": "📷 位置：%s｜时段：%s｜拍法：%s</div>",
    "brief_head": ["段", "时间窗", "方式与时长", "边界与余量"],
    "unit_person": "/人",
    "unit_night": "/晚",
    "chain_one": "%s%s ×%.0f = %.0f",
    "chain_range": "%s~%s%s ×%.0f = %.0f~%.0f",
    "brief_head": ["段", "时间窗", "方式与时长", "边界与余量"],
    "unit_person": "/人",
    "unit_night": "/晚",
    "chain_one": "%s%s ×%.0f = %.0f",
    "chain_range": "%s~%s%s ×%.0f = %.0f~%.0f",
    "brief_head": ["段", "时间窗", "方式与时长", "边界与余量"],
    "unit_person": "/人",
    "unit_night": "/晚",
    "chain_one": "%s%s ×%.0f = %.0f",
    "chain_range": "%s~%s%s ×%.0f = %.0f~%.0f",
    "pending": "【待核实】",
    "brief": "今日速览",
    "knowhow": "你知道吗",
    "planb": "当日 Plan B：",
    "pax_adults": "%d 成人",
    "pax_adult_child": "%d 大 %d 小",
    "tz_line": "时差 %s（%s）｜%s",
    "fx_line": "汇率 %s→%s %.3f（%s 查）",
    "budget_th": "<tr><th>项</th><th>估算（%s）</th><th>说明/来源</th></tr>",
    "misc_cat": "杂项",
    "per_same": "（人均同额）",
    "per_share": "（%d 人分摊）",
    "cost_note": "估算项逐条标注；自选项单列不进合计；1 人出行合计即人均%s。",
    "pending_not_in_total": "⚠ 待核未计入合计：",
    "yuan_line": "%s %s 元",
    "cost_eyebrow": "心里有数",
    "cost_h2": "预算（主案口径）",
    "cost_lead": "口径=主案全链花销（不含购物与替代差额，替代见尾注）；金额为实查/估算，",
    "stat_total": "合计 %s%s",
    "stat_per": "人均 %s",
    "stat_big": "大头项",
    "optional_lead": "<b>自选另计</b>：%s——不进主线合计。%s",
    "yuan": "%.0f 元",
    "days_nights": "%d 天 %d 晚",
    "days_nights_en_fmt": "%d days %d nights",
    "guide_title": "%s路书 · %s",
    "depart": "%s出发 · %s · %d 人",
    "depart_short": "%s出发 · %s",
    "depart_word": "出发",
    "info_verified": "信息 <b>%s</b> 实查",
    "fx_note_flat": "；全程 CNY 按 1:1 计（无外币支出，fx 表省略）",
    "optional_none": "无",
    "day_nav": "第 %d 天 · %s",
    "people": "%d 人",
    "no_content": "本板块（%s）还没有可渲染的内容。生成器按三步取值：先看 %s_structured，再看 blocks.%s 里的现成 HTML，两处都空才落到这段占位。",
}
LT_EN = {
    "today_badge": "· Today",
    "cam_line": "📷 Spot: %s | Time: %s | Shot: %s</div>",
    "brief_head": ["Leg", "Time window", "How & duration", "Edge notes"],
    "unit_person": "/person",
    "unit_night": "/night",
    "chain_one": "%s%s ×%.0f = %.0f",
    "chain_range": "%s~%s%s ×%.0f = %.0f~%.0f",
    "brief_head": ["Leg", "Time window", "How & duration", "Edge notes"],
    "unit_person": "/person",
    "unit_night": "/night",
    "chain_one": "%s%s ×%.0f = %.0f",
    "chain_range": "%s~%s%s ×%.0f = %.0f~%.0f",
    "brief_head": ["Leg", "Time window", "How & duration", "Edge notes"],
    "unit_person": "/person",
    "unit_night": "/night",
    "chain_one": "%s%s ×%.0f = %.0f",
    "chain_range": "%s~%s%s ×%.0f = %.0f~%.0f",
    "pending": "[TBC]",
    "brief": "Today at a glance",
    "knowhow": "Did you know",
    "planb": "Plan B for today: ",
    "pax_adults": "%d adults",
    "pax_adult_child": "%d adults %d children",
    "tz_line": "Time difference %s (%s) | %s",
    "fx_line": "Exchange rate %s→%s %.3f (checked %s)",
    "budget_th": "<tr><th>Item</th><th>Estimate (%s)</th><th>Notes/Source</th></tr>",
    "misc_cat": "Misc",
    "per_same": "(same per person)",
    "per_share": "(split by %d)",
    "cost_note": "Estimates flagged per line; optional items listed separately; solo travelers: total = per-person%s.",
    "pending_not_in_total": "⚠ Pending (not in total): ",
    "yuan_line": "%s %s CNY",
    "cost_eyebrow": "Know your numbers",
    "cost_h2": "Budget (main-plan scope)",
    "cost_lead": "Scope = everything in the main plan (excludes shopping and alternative-route deltas, see tail note); amounts are surveyed/estimated, ",
    "stat_total": "Total %s%s",
    "stat_per": "Per person %s",
    "stat_big": "Biggest item",
    "optional_lead": "<b>Optional extras</b>: %s — not in the main total. %s",
    "yuan": "%.0f CNY",
    "days_nights": "%d days %d nights",
    "guide_title": "%s Guide · %s",
    "depart": "From %s · %s · %d people",
    "depart_short": "From %s · %s",
    "depart_word": "departing",
    "info_verified": "Info verified <b>%s</b>",
    "fx_note_flat": "; whole budget in CNY at 1:1 (no foreign-currency spending, no fx table)",
    "optional_none": "none listed",
    "day_nav": "Day %d · %s",
    "people": "%d people",
    "no_content": "Nothing to render in this section (%s) yet. The generator checks %s_structured first, then ready-made HTML in blocks.%s.",
}
_LT = dict(LT_ZH)
_LANG = "zh"
SKELETON_EN = [  # (zh, en) 骨架 body 固定文案替换表（渲染尾部应用；不改骨架资产与 CSS 指纹）
    ("跳到主要内容", "Skip to main content"),
    ("行程 ▾", "Itinerary ▾"),
    ("目录 ☰", "Contents ☰"),
    ('aria-label="按天跳转"', 'aria-label="Jump to day"'),
    ('aria-label="全册目录"', 'aria-label="Full contents"'),
    ('aria-label="阅读工具"', 'aria-label="Reading tools"'),
    ('aria-label="字号调小"', 'aria-label="Smaller text"'),
    ('aria-label="字号调大"', 'aria-label="Larger text"'),
    ('aria-label="打印这份路书"', 'aria-label="Print this guide"'),
    ("🖨 打印", "🖨 Print"),
    ('aria-label="页面导航"', 'aria-label="Page navigation"'),
    (">行程<", ">Itinerary<"),
    ("按天跳转", "Jump to a day"),
    ("全册目录", "Full contents"),
    (">总览<", ">Overview<"),
    (">路程<", ">Route<"),
    (">备选<", ">Alternatives<"),
    (">备忘<", ">Notes<"),
    (">门票<", ">Tickets<"),
    (">提示<", ">Tips<"),
    (">住宿<", ">Stay<"),
    (">预算<", ">Budget<"),
    (">应急<", ">Emergency<"),
    (">美食<", ">Food<"),
    (">特产<", ">Souvenirs<"),
    ("真实场景+应对", "Real scenarios + what to do"),
    ("本地单文件 · 无外部依赖 · 断网可打开", "Single-file · no external dependencies · works offline"),
    ("动线为示意图，非等比例", "Routes are schematic, not to scale"),
    ("配图来源与授权由制作者逐张核对申报（实拍图在图注标来源；非实拍图须标「（示意）」）",
     "Photo credits and permissions are declared per image by the author (real photos are credited in captions; non-real photos are marked as illustrative)"),
    ("以各图注标注为准", "See captions for image sources"),
    ("配图：", ""),
    ("；图源 ", "; "),
    ("方案仅供参考——安全和开心，才是最重要的。", "This plan is a reference — stay safe and enjoy the trip. "),
]
def checked_iso(label):
    """接受常见英文月份、年月日、ISO 日期。模糊日期不得自动写成已核实。"""
    from datetime import date
    stamp = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})|(\d{4})/(\d{1,2})/(\d{1,2})|(\d{4})年(\d{1,2})月(\d{1,2})日", label)
    if stamp:
        return date(*[int(n) for n in stamp.groups() if n]).isoformat()
    months = "january february march april may june july august september october november december".split()
    names = {alias: n for n, m in enumerate(months, 1) for alias in (m, m[:3])}
    names["sept"] = 9
    stamp = re.fullmatch(r"(?:(\d{1,2})\s+([a-z]+)\.?|([a-z]+)\.?\s+(\d{1,2}),?)\s+(\d{4})", label.lower())
    if stamp:
        m = names.get(stamp[2] or stamp[3])
        if m:
            return date(int(stamp[5]), m, int(stamp[1] or stamp[4])).isoformat()
    raise ValueError("meta.checked_at_label 请填真实核查日 YYYY-MM-DD，未核查时留空")


# 只为实际导览图启用。对话框临时借用原节点，关掉后恢复原位和样式。
MAP_VIEWER = r"""
(function(){
  const maps = Array.from(document.querySelectorAll('main svg.zoomable'));
  if (!maps.length || !window.HTMLDialogElement || !HTMLDialogElement.prototype.showModal) return;
  const en = document.documentElement.lang.startsWith('en');
  const name = en ? 'Enlarge map' : '放大导览图';
  const viewer = document.createElement('dialog');
  viewer.id = 'mapViewer';
  viewer.setAttribute('aria-label',name);
  viewer.style.cssText = 'margin:auto;padding:0;max-width:none;max-height:none;width:min(96vw,1250px);height:min(88vh,1020px);height:min(88dvh,1020px);background:var(--surface);color:var(--ink);border:1px solid var(--line);border-radius:16px;box-shadow:0 0 0 140vmax #10231c9c;overflow:hidden';
  const bar = document.createElement('div'), pan = document.createElement('div');
  bar.style.cssText = 'display:flex;align-items:center;gap:5px;padding:8px;justify-content:flex-end';
  const label = document.createElement('b');
  label.style.cssText = 'font:600 15px/1.25 system-ui;margin-right:auto;overflow-wrap:anywhere';
  bar.append(label);
  pan.tabIndex = 0;
  pan.setAttribute('aria-label',en ? 'Scroll to explore the map' : '可上下左右滑动地图');
  pan.style.cssText = 'overflow:auto;overscroll-behavior:contain;touch-action:pan-x pan-y pinch-zoom;outline-offset:-3px';
  viewer.append(bar,pan);
  document.body.append(viewer);
  function button(text,desc){
    const b=document.createElement('button');
    b.type='button';b.textContent=text;b.className='tbtn';b.setAttribute('aria-label',desc);
    b.style.cssText='min-height:44px;min-width:44px;font:600 15px/1.25 system-ui;padding:6px 10px;flex-shrink:0;cursor:pointer';
    return b;
  }
  const minus=button('−',en?'Zoom out':'缩小'), plus=button('+',en?'Zoom in':'放大');
  const close=button(en?'Close':'关闭',en?'Close map':'关闭导览图');
  close.autofocus=true;
  bar.append(minus,plus,close);
  let current=null, ratio=1;
  function size(initial=false){
    if(!current)return;
    const svg=current.svg;
    const x=initial ? 0.5 : (pan.scrollLeft+pan.clientWidth/2)/pan.scrollWidth;
    const y=initial ? 0.5 : (pan.scrollTop+pan.clientHeight/2)/pan.scrollHeight;
    pan.style.height=Math.max(80,viewer.clientHeight-bar.offsetHeight)+'px';
    const width=Math.max(pan.clientWidth,Math.max(svg.viewBox.baseVal.width,pan.clientWidth,900)*ratio);
    svg.style.cssText='display:block;max-width:none;max-height:none;margin:auto;height:auto;width:'+width+'px;cursor:default';
    pan.scrollLeft=x*pan.scrollWidth-pan.clientWidth/2;
    pan.scrollTop=y*pan.scrollHeight-pan.clientHeight/2;
    minus.disabled=ratio<=.5 || width<=pan.clientWidth;
    plus.disabled=ratio>=3;
  }
  minus.onclick=()=>{ratio=Math.max(.5,ratio/1.5);size();};
  plus.onclick=()=>{ratio=Math.min(3,ratio*1.5);size();};
  close.onclick=()=>viewer.close();
  window.addEventListener('resize',()=>size());
  viewer.addEventListener('close',()=>{
    if(!current)return;
    const {svg,style,spacer,trigger,scroll}=current;
    if(style===null)svg.removeAttribute('style');else svg.setAttribute('style',style);
    spacer.replaceWith(svg);
    document.documentElement.style.overflow=scroll;
    trigger.setAttribute('aria-expanded','false');
    trigger.focus({preventScroll:true});
    current=null;
  });
  maps.forEach((svg,i)=>{
    const id=svg.closest('section')?.id||'';
    const title=/^day\d+$/.test(id)?(en?'Day '+id.slice(3):'第 '+id.slice(3)+' 天'):(en?'Overview':'总览');
    const trigger=button(name+' ↗',name+' · '+title);
    trigger.dataset.enlarge=String(i);
    trigger.setAttribute('aria-haspopup','dialog');
    trigger.setAttribute('aria-controls',viewer.id);
    trigger.setAttribute('aria-expanded','false');
    trigger.style.cssText+=';display:block;margin:6px auto 12px;background:var(--accent);color:var(--on-accent);padding:8px 16px';
    svg.style.height="auto";
    svg.style.cursor='zoom-in';
    svg.after(trigger);
    function open(){
      if(current)return;
      const spacer=document.createElement('div'),rect=svg.getBoundingClientRect();
      spacer.style.cssText='width:'+rect.width+'px;height:'+rect.height+'px;margin:'+getComputedStyle(svg).margin;
      current={svg,trigger,spacer,style:svg.getAttribute('style'),scroll:document.documentElement.style.overflow};
      svg.replaceWith(spacer);
      pan.append(svg);
      label.textContent=title;
      ratio=1;
      viewer.showModal();
      document.documentElement.style.overflow='hidden';
      trigger.setAttribute('aria-expanded','true');
      size(true);
    }
    trigger.onclick=open;
    svg.addEventListener('click',open);
  });
})();
"""

SKELETON_EN_DAY = re.compile(r"第 (\d+) 天( ·)?")  # 第 N 天[·主题] → Day N

SKELETON = os.path.join(ROOT, "assets", "路书_基准骨架.html")  # 发布包版：骨架随包分发（包内 assets/），不依赖本机 skill 安装
# 指纹不再写死在本文件。唯一真值是 assets/skeleton_pin.json 的 css_fingerprint，
# 算法与 consistency.py 相同：路书_基准骨架.css 的 UTF-8 md5 前 10 位。
# 改版式：只改 css → 原样回填骨架 <style id="skeleton-css"> → 更新 pin 的 version 与 css_fingerprint。
# 三处任一不一致，这里直接非 0 退出，不会写出成品。


def load():
    pin, css_text, h = verify_skeleton_assets(SKELETON)
    d = json.load(io.open(DATA, encoding="utf-8"))
    return d, h, pin, css_text


# ---------- 组件（带 data-ref 溯源=3.2 责任层判定的基础设施） ----------
def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _skeleton_en_replace(h, data):
    """v1.20-en：骨架 body 固定中文 → 英文（渲染产物层替换；骨架资产/CSS/pin 不动）。
    动态部分（第 N 天/地名/日期）已由数据渲染替换或带中英文并列，此处只替换固定 chrome 文案。"""
    for zh, en in {'虚构示范 · 不供实际出游': 'Demo data — verify before use', '未提供查证日期 · 出行前请核实': 'No check date supplied — verify before use', '行程直达': 'Quick links', '关闭目录': 'Close menu', '全册目录': 'All sections', '阅读工具': 'Reading tools', '字号调小': 'Smaller type', '字号调大': 'Larger type', '打印这份路书': 'Print this guide', '页面导航': 'Navigation', '回到顶部': 'Back to top', '>目录<': '>Menu<', '"第 " + entry.day + " 天"': '"Day " + entry.day', '"查看全部 " + days.length + " 天"': '"All " + days.length + " days"', '"第 "+current.day+" 天 · "': '"Day "+current.day+" · "', '慢行：时刻仅作安排，出发前先看每段状态。待核不走，已取消地点不按地图补走。': 'Check the status of each leg first. Skip unverified walks and cancelled stops.'}.items():
        h = h.replace(zh, en)
    for zh, en in SKELETON_EN:
        h = h.replace(zh, en)
    h = SKELETON_EN_DAY.sub(lambda m: "Day %s%s" % (m.group(1), m.group(2) or ""), h)
    return h


def slot(t, body, ref=None, sid=None):
    dr = ' data-ref="%s"' % ref if ref else ""
    si = ' data-slot-id="%s"' % sid if sid else ""  # v1.1：稳定 id 上 DOM，归属可追溯（Codex 四轮复核）
    return ('<div class="slot"%s%s><div class="slot-time">%s</div>'
            '<div class="slot-body">%s</div></div>' % (dr, si, esc(t), body))


def day_head(no, date, city, theme):
    return ('<div class="day-head"><span class="day-idx">DAY %d · %s</span>'
            '<h3>%s · %s</h3><span class="today-badge">%s</span></div>'
            % (no, esc(date), esc(city), esc(theme), _LT["today_badge"]))


def cam_row(c, slot_time=None):
    # 有绑定的机位只显示行程时刻，不读冗余的旧钟点。保留自然光等不含钟点的提示。
    raw = str(c.get("time") or "").strip()
    if slot_time is None:
        display = raw or ("Any time" if _LANG == "en" else "全天")
    else:
        display = str(slot_time).strip()
        if not display:
            raise ValueError("机位缺少有效时刻：" + str(c.get("slot_ref")))
        hint = re.sub(r"^\d{1,2}[:：]\d{2}(?:\s*[-~–—至]\s*\d{1,2}[:：]\d{2})?\s*", "", raw)
        if hint and not re.search(r"\d{1,2}[:：]\d{2}", hint):
            display += " · " + hint
    return ('<div style="font-size:.78rem;color:var(--ink3);margin-top:6px">'
            + _LT["cam_line"] % (esc(c.get("spot")), esc(display), esc(c.get("how"))))


def noterow(ic, label, text):
    if not text:
        return ""
    return ('<div class="note-row"><span class="ic">%s</span>'
            "<span><b>%s：</b>%s</span></div>" % (ic, esc(label), esc(text)))


def replace_section(html, sec_id, new_content):
    pat = re.compile(r'<section id="' + sec_id + r'">.*?</section>', re.S)
    assert pat.search(html), "section %s 不存在" % sec_id
    return pat.sub(lambda m: '<section id="' + sec_id + '">\n' + new_content + "\n</section>",
                   html, count=1)


def drop_section(html, sec_id):
    pat = re.compile(r'\s*<section id="' + sec_id + r'">.*?</section>', re.S)
    assert pat.search(html), "待删 section %s 不存在" % sec_id
    return pat.sub("", html, count=1)


# ---------- 渲染 ----------
def idx(data):
    m = {}
    for t in ("tickets", "stays", "meals", "flights", "transports", "misc"):
        for r in data.get(t) or []:
            m[r["id"]] = r
    return m


def _fill_tr(text, I, where):
    """day_brief 文本占位符 {tr:ID.路径.字段} → 业务正本值派生（同一时刻不手写第二处）。
    正本查不到 → 渲染「【待核实】」（fail-visible，不静默空串）。"""
    out = text or ""
    for key in set(re.findall(r"\{tr:([\w.]+)\}", out)):
        tid, _, fpath = key.partition(".")
        v = I.get(tid)
        for part in (fpath.split(".") if fpath else []):
            v = v.get(part) if isinstance(v, dict) else None
        if isinstance(v, dict) and "candidates" in v:
            v = fact_display(v, where, _LANG)
        out = out.replace("{tr:%s}" % key, str(v) if v not in (None, "") else _LT["pending"])
    return out


def r_day_brief(brief, slots, I):
    """v3.58 day_brief 节奏短表（任务书二-3：活动起止/接驳时长/午餐窗口/运营截止/余量逐段一表）。
    时刻单源：from/to 用 slot 引用 {"ref":"d2s3"}（直取该 slot 时刻）或 {"ref":"d2s3","+add":45}
    （估抵=引用时刻+正文时长推算，渲染带「约」）——改 slots 短表自动同步，不产生第二处手写时刻。
    how/edge 文本支持 {tr:ID.applicability.字段} 占位符（经 _fill_tr 查正本填充）。
    行字段：seg 段名 / from / to(可省) / how 方式与时长 / edge 边界·余量(可省)；head/widths 可选。
    手机双形态（11-05 定稿 v7，替代 11-04 卡片）：≤900px 切两列表格 .brief-m——
    行可带 grp（连续同值归入分组行）/ mobile_t（弹性表述模板，{from}/{to}=单源时刻占位）/ hard（守时项加粗）；
    brief.lead=导语（桌面手机共用）。旧数据无新字段时行为向后兼容（无分组/直排时刻）。"""
    by_id = {s.get("id"): s for s in slots if s.get("id")}

    def cell_t(cell, where):
        if cell is None:
            return ""
        if isinstance(cell, str):
            return esc(cell)
        s = by_id.get(cell.get("ref"))
        if not s:
            raise ValueError("day_brief %s: slot %r 不存在（引用必须挂在本日 slots）" % (where, cell.get("ref")))
        t = resolve_slot_t(s.get("t", ""), I, "day_brief %s" % where)
        if isinstance(t, dict) and "candidates" in t:
            rendered = fact_display(t, where, _LANG)
            if t.get("status") != "confirmed" or len(t["candidates"]) != 1:
                return esc(rendered)
            t = rendered
        m = re.match(r"\s*(\d{1,2}):(\d{2})", str(t))
        if not m:
            return esc(str(t))
        if cell.get("add"):
            mm = int(m.group(1)) * 60 + int(m.group(2)) + int(cell["add"])
            return ("Approx. %02d:%02d" if _LANG == "en" else "约 %02d:%02d") % (mm // 60, mm % 60)
        return "%02d:%02d" % (int(m.group(1)), int(m.group(2)))

    head = brief.get("head") or _LT["brief_head"]
    widths = brief.get("widths") or ["16%", "21%", "29%", "34%"]
    trs, mrows, prev_grp = [], [], None
    for i, r in enumerate(brief.get("rows") or []):
        t1 = cell_t(r.get("from"), "row%d.from" % i)
        t2 = cell_t(r.get("to"), "row%d.to" % i)
        win = t1 + ("—%s" % t2 if t2 else "")
        how = _fill_tr(r.get("how", ""), I, "row%d.how" % i)
        edge = _fill_tr(r.get("edge", ""), I, "row%d.edge" % i)
        trs.append("    <tr><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td></tr>"
                   % (esc(r.get("seg", "")), win, esc(how), esc(edge)))
        # 手机两列表格（11-05 定稿 v7 形态，替代 11-04 卡片）：grp 分组行 / mobile_t 弹性表述模板 /
        # hard 守时加粗。时刻仍走 slots 单源（cell_t），mobile_t 只是表述模板（{from}/{to} 占位）。
        grp = (r.get("grp") or "").strip()
        if grp and grp != prev_grp:
            mrows.append('<tr class="mgrp"><td colspan="2">%s</td></tr>' % esc(grp))
        prev_grp = grp or prev_grp
        mt = (r.get("mobile_t") or "").strip()
        mt_disp = mt.replace("{from}", t1).replace("{to}", t2 or "") if mt else (win if t2 else t1)
        tcls = "mt hard" if r.get("hard") else "mt"
        name = esc(r.get("seg", ""))
        how_html = ('<div class="mhow">%s</div>' % esc(how)) if how else ""
        edge_html = ('<div class="medge">%s</div>' % esc(edge)) if edge else ""
        mrows.append('<tr><td class="%s">%s</td><td class="ma"><b>%s</b>%s%s</td></tr>'
                     % (tcls, mt_disp, name, how_html, edge_html))
    cg = "".join('<col style="width:%s">' % w for w in widths)
    th = "".join("<th>%s</th>" % esc(c) for c in head)
    lead_html = ('<p class="mlead">%s</p>' % esc(brief["lead"])) if brief.get("lead") else ""
    out = [lead_html,
           '<div style="overflow-x:auto"><table class="tb day_brief_tb">',
           "  <colgroup>%s</colgroup>" % cg,
           "  <thead><tr>%s</tr></thead>" % th,
           "  <tbody>", "\n".join(trs), "  </tbody>", "</table></div>",
           '<table class="brief-m">', "  <tbody>", "\n".join(mrows), "  </tbody>", "</table>"]
    if brief.get("note"):
        note_html = '<p style="font-size:13px;color:#5a5246;margin:.3em 0 0">%s</p>' % esc(brief["note"])
        out.append(note_html)
    return "\n".join(out)


def r_day(d, I, walk_by_slot=None):
    """v0.4 数据驱动渲染：day 块=骨架注释官方结构（作者 17:xx 打回修正版）
    顺序：day-head → 🧭今日速览 → 动线图 → photos → .slot×N（机位灰字小字紧随对应 slot=v3.56③）
    → Plan B → 你知道吗。作者拍板：删「今日交通/住」卡片（内容少时显空）；引用名不进正文"""
    parts = []
    label = d.get("label") or d.get("date", "")
    h3 = d.get("h3") or ("%s · %s" % (d.get("city", ""), d.get("theme", "")))
    parts.append('<div class="day-head"><span class="day-idx">DAY %d · %s</span>'
                 '<h3>%s</h3><span class="today-badge">%s</span></div>'
                 % (d["day"], esc(label), esc(h3), _LT["today_badge"]))
    if any(s.get("id") in (walk_by_slot or {}) for s in d.get("slots") or []):
        notice = ("Walking times are provisional. Check each leg first. "
                  "Wait for confirmation and skip cancelled stops even if they remain on the map."
                  if any(x.get("lang") == "en" for x in walk_by_slot.values())
                  else "慢行：时刻仅作安排，出发前先看每段状态。待核不走，已取消地点不按地图补走。")
        parts.append('<p class="warn-line">' + notice + '</p>')
    if d.get("brief"):
        parts.append(noterow("🧭", _LT["brief"], d["brief"]))
    if d.get("day_brief"):
        parts.append(r_day_brief(d["day_brief"], d.get("slots") or [], I))
    if d.get("svg_html"):
        parts.append(d["svg_html"])  # 每日动线图（真底图 SVG，家族基准件）
    if d.get("photos_html"):
        # B17（Codex 十/十一轮）：列布局全部交给 CSS 类（行内 flex 会压过媒体查询——手机单列失效根因）。
        # 数据只供 figure；单图 :only-child 全宽、双图各半、≤768px 单列，全部在统一 style 块定义
        ph = '<div class="pp">' + d["photos_html"] + "</div>"
        parts.append(ph)
    slot_text = " ".join((s.get("text") or "")[:40] for s in (d.get("slots") or []))
    slot_refs = {s.get("ref") for s in (d.get("slots") or []) if s.get("ref")}
    for s in d.get("slots") or []:
        # v1.20 四批（M8 盲测）：slot text 加 {tr:ID.路径.字段} 跨记录引用兜底——此前只有本 slot ref
        # 指向的记录能填 {dep}/{arr}，餐型 slot 引班次时刻（如返程晚餐 {arr}）填不出来（fail-visible）
        body = _fill_tr(s.get("text", ""), I, "days[%s] slot %s" % (d.get("day"), s.get("id")))
        ref = s.get("ref")
        if ref:  # R9：班次时刻文案占位符 {dep}/{arr} 由正本填充（同一班次时刻不手写两处）
            body = fill_slot_text(body, I.get(ref), "days[%s] slot %s" % (d.get("day"), s.get("id")), _LANG)
        leg = (walk_by_slot or {}).get(s.get("id"))
        if leg:
            status = render_slot_status(leg)
            if leg["status"] == "cancelled":
                label = "Original stop: " if leg.get("lang") == "en" else "原计划："
                end = "." if leg.get("lang") == "en" else "。"
                body = status + "<p>" + label + esc(leg["to"]) + end + "</p>"
            else:
                body = status + body
        # v3.56③ 机位=slot-body 内部子 div（宏村 DOM 真身：<div class="slot-body">…<div style="灰字">📷…</div></div>）
        # 独立平级 div 会视觉"顶出来"——作者 10-21 点破的排版问题
        # v1.1 机位挂 slot_ref（稳定 id）——slot_t 时间字符串匹配已废弃
        #（Codex 变更实验 2026-10-21：改时段文字即静默丢机位）
        # R6 正文 fact 接通 + R8 引用派生：slot.t 支持 fact 结构与 {tr_ref, field} 引用形态——
        # 引用形态查业务记录正本派生（改正本一处，正文/表格/导览图自动同步，核实状态不丢）
        t_disp = s.get("t", "")
        if isinstance(t_disp, dict):
            t_disp = resolve_slot_t(t_disp, I, "days[%s] slot %s" % (d.get("day"), s.get("id")))
        if isinstance(t_disp, dict):
            t_disp = fact_display(t_disp, "days[%s] slot %s" % (d.get("day"), s.get("id")), _LANG)
        cam_html = ""
        if not leg or leg["status"] != "cancelled":
            cam_html = "".join(cam_row(c, t_disp) for c in (d.get("cam") or [])
                               if c.get("slot_ref") and c["slot_ref"] == s.get("id"))
        # v1.20 候选十批（M9D 对照实证，验收标准②）：普通接驳（无班次 ref 的市内交通）渲染为
        # 紧凑依附行——视觉上不与体验段并列抢主线；守时项（有 ref 的高铁/航班/预约接驳）保持
        # 独立醒目（正常 slot 形态）。DOM 结构不变（slot 容器/data-slot-id 保留），机械检查不受影响。
        if (s.get("type") == "transport") and not ref:
            parts.append('<div class="slot" data-slot-id="%s">'
                         '<div class="slot-time" style="font-size:.82rem;color:var(--ink3)">%s</div>'
                         '<div class="slot-body" style="font-size:.88rem;color:var(--ink2)">%s</div></div>'
                         % (esc(s.get("id") or ""), esc(t_disp), body + cam_html))
        else:
            parts.append(slot(t_disp, body + cam_html, ref, s.get("id")))
    # 餐段=融进 slots 文本（家族形态：「早餐·XX：<b>」时段块）；尾部不再补餐行
    # （旧版 meals 尾部补渲=早餐错排到当天末尾；数据 meals 仅作关联备查）
    for c in (d.get("cam") or []):  # 无 slot_ref 的机位兜底（不绑时段的全天型机位，排当日尾部）
        if not c.get("slot_ref"):
            parts.append(cam_row(c))
    if d.get("planb"):
        parts.append('<div class="note-row" data-itinerary-role="planb" style="background:var(--warn-soft)">'
                     '<span class="ic">🛟</span><span><b>%s</b>%s</span></div>' % (_LT["planb"],
                     esc(d["planb"])))
    if d.get("knowhow"):
        parts.append(noterow("💡", _LT["knowhow"], d["knowhow"]))
    return "\n".join(p for p in parts if p)


def r_overview(data):
    m = data["meta"]
    # v1.20 七批（Codex 复核 11-06）：全 CNY 册 fx 整表可省略——此处此前 m["fx"][0] 直接 IndexError
    fx = m.get("fx") or []
    lead1 = ("%s｜%s → %s｜%s｜%s" % (
        m["destination"], m["home_city"],
        m["date_window"]["start"] + "~" + m["date_window"]["end"],
        (_LT["pax_adults"] % m["pax"]["adults"]) if not m["pax"].get("children") else (
            _LT["pax_adult_child"] % (m["pax"]["adults"], m["pax"]["children"])),
        {"fast": "快速档", "standard": "标准档", "premium": "精装档"}.get(m.get("tier"), m.get("tier"))))
    lead2 = (_LT["tz_line"] % (
        m["timezones"][0]["utc_offset"], m["timezones"][0]["area"],
        (_LT["fx_line"] % (fx[0]["base"], fx[0]["quote"], fx[0]["rate"], fx[0]["checked_at"]))
        if fx else "全程 CNY 按 1:1 计（无外币支出）"))
    return "\n".join([
        '<p class="eyebrow">总览</p>',
        '<h1 style="font-size:2rem;margin:.2em 0 .3em">%s</h1>' % esc(m["title"]),
        '<p class="lead">%s</p>' % esc(lead1),
        '<p class="lead">%s</p>' % esc(lead2),
        # v1.20 七批：脱敏加固（死路径亦不得留工程字样——未来激活即泄露；M9 评审口径）
        '<div class="warn-line">⚠️ 本页由包内渲染工具从 trip_data.json 生成——'
        '「改一处数据、全页更新」。</div>',
    ])


def r_cost(data, inline=None):
    """v0.4/M4 新册预算=程序按费用明细账细算（回填册走基线原版直渲，本函数不接）
    形态对齐家族基准（宏村/意册）：人话标题+口径 lead+三卡+明细表+尾注（含隐藏成本行）"""
    m = data["meta"]
    # v1.20 七批（Codex 复核 11-06）：fx 缺省=CNY 1:1（与 validate budget_calc 同一口径），
    # 外币缺汇率仍 FAIL——校验/预算/页面三处统一
    fx = m.get("fx") or []
    target = fx[0].get("quote") if fx else "CNY"
    quotes = {(f.get("base"), f.get("quote")): f for f in fx}
    used_allratestoday = False
    total_lo = total_hi = 0.0
    paid_lo = paid_hi = 0.0
    est = 0
    lines = []
    english = data["meta"].get("lang") == "en"
    def word(zh, en):
        return en if english else zh
    terms = {'机票': 'Flights', '签证': 'Visas', '住宿': 'Lodging', '城际交通': 'Intercity travel', '市内交通': 'Local transport', '门票': 'Admission', '餐饮': 'Food', '杂项': 'Other', '每人': 'per person', '每间夜': 'per room/night', '每晚': 'per night', '每次': 'per use', '每天': 'per day', '每单': 'per order'} if english else {}
    cat_high = {}
    cat_sum = {}  # 大头项统计（B13：三数字卡=总计/人均/大头项）
    pend_items, optional_items = [], []  # 待核、自选与主案分开
    pax_all = m["pax"]["adults"] + m["pax"].get("children", 0)
    for e in data.get("expenses") or []:
        if (e.get("inclusion") or {}).get("included_in"):
            continue
        if e.get("tier") in {"备选", "可选"}:
            optional_items.append(e)
            continue
        if e.get("tier") != "主选":
            continue
        vs = e.get("verify_status")
        if vs == "pending":
            pend_items.append(e)
            continue
        if vs == "estimated":
            est += 1
        cur = e["currency"]
        quote = quotes.get((cur, target), {}) if cur != target else {}
        rate = 1.0 if cur == target else quote.get("rate")
        lo = e.get("amount", e.get("amount_min"))
        hi = e.get("amount", e.get("amount_max"))
        if lo is None or rate is None:
            continue
        if quote.get("source") == "ECB via allratestoday.com":
            used_allratestoday = True
        mult = e.get("qty", 1) * expense_mult(e, pax_all)  # 口径按 unit 分派（每间夜禁乘人头）
        if e.get("price_mode") == "净价+税":
            mult *= 1 + (e.get("tax_rate") or 0)
        lo_c, hi_c = lo * mult * rate, hi * mult * rate
        total_lo += lo_c
        total_hi += hi_c
        cat = e.get("category", "杂项")
        cat_high[cat] = cat_high.get(cat, 0) + hi_c
        cat_sum[cat] = cat_sum.get(cat, 0) + lo_c
        if e.get("pay_status") == "已付":
            paid_lo += lo_c
            paid_hi += hi_c
        # 金额列显示折算后小计；需要时附原币种、数量及税率，避免把原单价放在目标币种列。
        qty = e.get("qty", 1)
        scope_mult = expense_mult(e, pax_all)
        base_amt = format_budget_range(lo, hi)
        amt_s = format_budget_range(lo_c, hi_c)
        if qty != 1 or scope_mult != 1 or rate != 1 or e.get("price_mode") == "净价+税":
            factors = [base_amt + " " + cur]
            if qty != 1:
                factors.append(word('数量 %s', '%s nights' if e.get("unit") in ("每间夜", "每晚") else '%s units') % qty)
            if scope_mult != 1:
                factors.append(word('人数/房间 %s', '%s people' if e.get("unit")=="每人" else '%s rooms') % scope_mult)
            if e.get("price_mode") == "净价+税":
                factors.append(word('税系数 %g', 'tax factor %g') % (1 + (e.get("tax_rate") or 0)))
            if rate != 1:
                factors.append(word('汇率 %g', 'exchange rate %g') % rate)
            amt_s += word('（%s）', ' (%s)') % " × ".join(factors)
        lines.append((e.get("category", "杂项"), e.get("label", "?"), amt_s,
                      e.get("source", "")))
    th = word('<tr><th>项</th><th style="white-space:normal">估算（%s）</th><th style="white-space:normal">说明/来源</th></tr>', '<tr><th>Item</th><th style="white-space:normal">Estimate (%s)</th><th style="white-space:normal">Notes / source</th></tr>') % target
    trs = "".join("<tr><td>%s</td><td>%s</td><td style='font-size:.85rem'>%s</td></tr>" % (esc(r[1]), esc(r[2]), esc(r[3])) for r in lines)
    big_cat = max(cat_sum, key=cat_sum.get) if cat_sum else "—"
    big_item = "—"
    if cat_sum:
        shown = terms.get(big_cat, big_cat) if english else big_cat
        if english and re.search(r"[\u4e00-\u9fff]", shown):
            shown = "Other"
        unit = word("元", "CNY") if target == "CNY" else target
        big_item = "%s %s %s" % (shown, format_budget_range(cat_sum[big_cat], cat_high[big_cat]), unit)
    pend_lines = ""
    if pend_items:
        rows = "".join(word('<li>%s（金额待核）</li>', '<li>%s (price pending)</li>') % esc(e.get("label", "?"))
                       for e in pend_items)
        pend_lines = (word('<div class="warn-line" style="margin-top:10px">⚠ 待核未计入合计：<ul style="margin:6px 0 0 18px">%s</ul></div>', '<div class="warn-line" style="margin-top:10px">⚠ Pending, excluded from total<ul style="margin:6px 0 0 18px">%s</ul></div>') % rows)
    opt_lines = []
    for e in optional_items:
        lo = e.get("amount", e.get("amount_min"))
        hi = e.get("amount", e.get("amount_max"))
        status = e.get("verify_status")
        if status == "pending" or lo is None or hi is None:
            amount = word('金额待核', 'Price pending')
        else:
            amount = format_budget_range(lo, hi)
            amount += " " + e.get("currency", "") + word('（计费口径：', ' (') + terms.get(e.get("unit"), e.get("unit", "")) + word('）', ')')
            if status == "estimated":
                amount += word(' · 估算', ' · estimate')
            if e.get("price_mode") == "净价+税":
                amount += word(' · 未含税', ' · before tax')
        opt_lines.append(word('<li>%s：%s</li>', '<li>%s: %s</li>') % (esc(e.get("label", "?")), esc(amount)))
    optional_html = (word('<p><b>备选／可选费用</b>（原币单价，不计入主案）</p><ul>%s</ul>', '<p><b>Optional extras</b> (unit price in original currency, excluded from total)</p><ul>%s</ul>') % "".join(opt_lines)
                     if opt_lines else "")
    per_person = format_budget_range(total_lo / max(pax_all, 1), total_hi / max(pax_all, 1))
    if inline is not None:
        def prose(value):
            if _LANG == "en":
                return esc(target) + " " + "–".join(re.sub(r"(?<=\d)(?=(?:\d{3})+(?:\.|$))", ",", n)
                                                   for n in value.split("~"))
            return value + " 元" if target == "CNY" else esc(target) + " " + value

        inline["{budget_total}"] = prose(format_budget_range(total_lo, total_hi))
        inline["{budget_per_person}"] = prose(per_person)
        inline["{budget_people}"] = str(pax_all)
    per = word('（人均同额）', ' (solo)') if pax_all == 1 else word('（%d 人分摊）', ' (%d travellers)') % pax_all
    fx_note = "" if fx else word('；全程 CNY 按 1:1 计（无外币支出，fx 表省略）', ' (all prices in CNY)')
    # 仅在主案实际折算用了备用报价时署名。链接固定，不插入接口返回的 HTML。
    if used_allratestoday:
        fx_note += word('，参考汇率来源 <a href="https://allratestoday.com/">AllRatesToday</a>', ' · Reference exchange rate from <a href="https://allratestoday.com/">AllRatesToday</a>')
    return "\n".join([
        word('<div class="eyebrow">心里有数</div>', '<div class="eyebrow">Trip costs</div>'),
        word('<h2>预算（主案口径）</h2>', '<h2>Budget</h2>'),
        word('<p class="lead">仅合计明细账中已核实或已估算的主选费用，不等于整趟开销。待核与备选费用另列，不进主案；独自出行时合计即人均%s。</p>', '<p class="lead">The main total covers verified and estimated items only. Pending and optional costs are separate%s.</p>') % fx_note,
        '<div class="stats" style="display:flex;flex-wrap:wrap;gap:8px">',
        word('  <div class="stat"><div class="n">%s</div><div class="l">合计 %s%s</div></div>', '  <div class="stat"><div class="n">%s</div><div class="l">Total %s%s</div></div>') % (format_budget_range(total_lo, total_hi), target, per),
        word('  <div class="stat"><div class="n">%s</div><div class="l">人均 %s</div></div>', '  <div class="stat"><div class="n">%s</div><div class="l">Per person %s</div></div>') % (per_person, target),
        word('  <div class="stat"><div class="n">%s</div><div class="l">大头项</div></div>', '  <div class="stat"><div class="n">%s</div><div class="l">Largest cost</div></div>') % big_item,
        "</div>",
        (pend_lines if pend_lines else ""),
        '<div style="overflow-x:auto"><table class="tb">'
        '<colgroup><col style="width:24%%"><col style="width:42%%"><col style="width:34%%"></colgroup>'
        '%s%s</table></div>' % (th, trs),
        optional_html,
        word('<p style="font-size:.86rem;color:var(--ink2);margin-top:12px"><b>自选另计</b>：%s。%s</p>', '<p style="font-size:.86rem;color:var(--ink2);margin-top:12px"><b>Excluded</b>: %s %s</p>')
        % (esc(m.get("optional_note", word('未列选项不计入主案', 'Items outside the main plan'))),
           esc(m.get("budget_tail_note", ""))),
        word('<p><b>隐藏成本</b>：明细账未列的停车、寄存、交通附加费、服务费等需另行核对；未计入不代表免费。</p>', '<p><b>Hidden costs</b>: Check parking, storage, transfer fees and service charges separately. Unlisted costs may still apply.</p>'),
    ])


def r_eat(data):
    """v0.4 结构化渲染：eat=数据驱动（eyebrow/h2/lead 整段+按天分组表）
    行格式与基线逐字节对齐：tr 每行一个、表间空行、tail 段空行"""
    E = data.get("eat_structured")
    if not E:
        return None
    parts = ['<div class="eyebrow">%s</div>' % E["eyebrow"],
             "<h2>%s</h2>" % E["h2"],
             '<p class="lead">%s</p>' % E["lead"],
             '']
    for g in E["groups"]:
        parts.append('<p style="font-weight:700;margin:12px 0 4px">%s</p>' % g["title"])
        cg = "".join('<col style="width:%s">' % w for w in g["widths"])
        th = "".join("<th>%s</th>" % c for c in g["cols"])
        trs = "\n".join("<tr>" + "".join("<td>%s</td>" % c for c in row) + "</tr>"
                        for row in g["rows"])
        parts.append('<table class="tb"><colgroup>%s</colgroup>\n<tr>%s</tr>\n%s\n</table>'
                     % (cg, th, trs))
        parts.append('')
    if E.get("tail_title"):
        parts.append('<p style="font-weight:700;margin:12px 0 4px">%s</p>' % E["tail_title"])
        parts.append('<p style="font-size:.9rem;line-height:1.75">%s</p>' % E["tail_body"])
        parts.append('')
    for card in (E.get("tail_cards") or []):
        parts.append(card)
    if E.get("tail_footer"):
        parts.append(E["tail_footer"])
    return "\n".join(parts)


def _overflow_table(tb):
    """overflow-x 包裹表格（thead/tbody 结构，colgroup/thead/tbody 2 空格、tr 4 空格）
    ticket/stay 同族版式共用"""
    cg = "".join('<col style="width:%s">' % w for w in tb["widths"])
    th = "".join("<th>%s</th>" % c for c in tb["cols"])
    trs = "\n".join("    <tr>" + "".join("<td>%s</td>" % c for c in row) + "</tr>"
                    for row in tb["rows"])
    return ('<div style="overflow-x:auto"><table class="tb">\n'
            '  <colgroup>%s</colgroup>\n'
            '  <thead><tr>%s</tr></thead>\n'
            '  <tbody>\n%s\n  </tbody>\n'
            '</table></div>' % (cg, th, trs))


def _r_head_table_tail(S):
    """通用：eyebrow/h2/[lead 可选] + overflow-x 表格 + 尾部块列表
    ticket/stay/drive/gift 同构（gift 无 lead 由 lead=None 跳过）"""
    parts = ['<div class="eyebrow">%s</div>' % S["eyebrow"],
             "<h2>%s</h2>" % S["h2"]]
    if S.get("lead"):
        parts.append('<p class="lead">%s</p>' % S["lead"])
    parts.append(_overflow_table(S["table"]))
    parts.extend(S.get("tail_notes") or [])
    return "\n".join(parts)


def r_ticket(data):
    """v0.4 结构化渲染：ticket=数据驱动（头部三件套+overflow-x 表格+尾注）
    门票价格单源：行挂 _row_refs→tickets 业务表 price_display 覆盖价格列（改一处全联动）"""
    T = data.get("ticket_structured")
    if not T:
        return None
    parts = ['<div class="eyebrow">%s</div>' % T["eyebrow"],
             "<h2>%s</h2>" % T["h2"]]
    if T.get("lead"):
        parts.append('<p class="lead">%s</p>' % T["lead"])
    tb = T["table"]
    rows = [list(r) for r in tb["rows"]]
    refs = tb.get("_row_refs") or []
    idx = {t["id"]: t for t in data.get("tickets") or []}
    # 门票价格单源=expenses 费用明细账（schema 总纪律：金额唯一出现处=明细账）
    # 改一处（expenses.amount）→ 门票表+预算同时更新（Codex 五轮复核：拆两个测试绕开单源=假通过）
    exp_by_ref = {}
    for e in data.get("expenses") or []:
        if e.get("ref") and e.get("tier") == "主选":
            exp_by_ref.setdefault(e["ref"], e)
    legacy = 0
    dropped = []
    kept_rows, kept_refs = [], []
    # R10 修复（demo 样本暴露）：无 _row_refs 时必须原样渲染 rows——
    # 旧逻辑 refs 空时 kept 循环不执行、rows 被空列表顶替=整表被清空
    if refs:
        for i, ref in enumerate(refs):
            if ref not in idx:  # 失效引用：删行+WARN，禁继续显示旧行（Codex 六轮复核）
                dropped.append(ref)
                continue
            if i >= len(rows):
                continue
            kept_rows.append(rows[i])
            kept_refs.append(ref)
        rows, refs = kept_rows, kept_refs
    # refs 为空：保留原 rows 原样渲染（存量无引用数据兼容路径）
    if dropped:
        print("⚠ ticket 表删除 %d 行失效引用（业务记录已不存在）: %s" % (len(dropped), dropped))
    for i, ref in enumerate(refs):
        # 价格轨：优先费用明细（单源）；缺失才走 price_display 兼容回退
        # （Codex 九轮：上一版把说明列的 if 插进本 if/elif 链中间，回退被劫持——价格与说明必须独立双轨）
        e = exp_by_ref.get(ref)
        if e is not None and e.get("amount") is not None:
            cur = e.get("currency", "CNY")
            rows[i][1] = (_LT["yuan"] % e["amount"]) if cur == "CNY" else ("%.0f %s" % (e["amount"], cur))
        elif idx[ref].get("price_display"):
            rows[i][1] = idx[ref]["price_display"]  # 兼容回退：expenses 无对应明细时用旧字段
            # 免费开放行（price_display 无数字）不属「金额绕过明细账」——免费本无明细可挂，
            # 只对带数字的回退计 legacy（v1.21 候选：示范册免费票误报 WARN 的修正）
            if re.search(r"\d", idx[ref]["price_display"]):
                legacy += 1
        # 说明轨（B07 八/九轮）：优先业务正文；缺失显式未核实兜底，禁保留静态确定句
        if idx[ref].get("text"):
            rows[i][2] = idx[ref]["text"]
        else:
            rows[i][2] = ("Unconfirmed. Check booking and entry rules with the venue." if _LANG == "en" else "【未核实】跨日/预约规则以官方小程序为准")
    if legacy:
        print("⚠ ticket 表 %d 行价格来自 price_display 旧字段（expenses 无对应明细）——"
              "应补明细账实现单源" % legacy)
    cg = "".join('<col style="width:%s">' % w for w in tb["widths"])
    th = "".join("<th>%s</th>" % c for c in tb["cols"])
    trs = "\n".join("    <tr>" + "".join("<td>%s</td>" % c for c in row) + "</tr>"
                    for row in rows)
    parts.append('<div style="overflow-x:auto"><table class="tb">\n'
                 '  <colgroup>%s</colgroup>\n'
                 '  <thead><tr>%s</tr></thead>\n'
                 '  <tbody>\n%s\n  </tbody>\n'
                 '</table></div>' % (cg, th, trs))
    parts.extend(T.get("tail_notes") or [])
    return "\n".join(parts)


def r_stay(data):
    """v0.4 结构化渲染：stay=数据驱动（同 ticket 版式，尾部=订房问三样 <p>）"""
    S = data.get("stay_structured")
    return _r_head_table_tail(S) if S else None


def _hhmm_min(s):
    """从展示文字开头解析 HH:MM → 分钟数；解析失败返回 None（「08:30（未核实）」可解析；
    fact 多值长文案「来源 X 为…，待确认」不可解析→自然降级不派生时长）"""
    m = re.match(r"\s*(\d{1,2}):(\d{2})", str(s or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def r_drive(data):
    """v0.4 结构化渲染：drive=数据驱动（同 ticket 版式，尾部=时差 <p>+机场 note-row 两块）
    R6 时刻单源：行挂 _row_refs→transports 业务表 dep/arr 覆盖时刻列（改一处全联动，
    模式同门票价格单源先例）；dep/arr 支持 fact 结构（fact_display 派生，核实状态不丢）。
    时长自动派生仅限两端可解析 HH:MM（同日同时区；跨日加 24h 口径；时差直减属出境规则后续工程，
    候选冲突长文案不派生时长自然降级）。无 _row_refs 的行保持自由文本原样（存量兼容）。"""
    D = data.get("drive_structured")
    if not D:
        return None
    tb = D.get("table") or {}
    refs = tb.get("_row_refs") or []
    if refs:
        import copy as _copy
        D = _copy.deepcopy(D)  # 不改调用方数据
        tb = D["table"]
        rows = [list(r) for r in tb["rows"]]
        tr_idx = {t.get("id"): t for t in data.get("transports") or [] if t.get("id")}

        def _disp(x, where):
            if isinstance(x, dict) and "candidates" in x:
                return fact_display(x, where, _LANG)
            return str(x) if x is not None else ""

        dropped, kept = [], []
        for i, ref in enumerate(refs):
            if i >= len(rows):
                continue
            tr = tr_idx.get(ref)
            if tr is None:  # 失效引用：删行+WARN，禁继续显示旧行（同门票单源纪律）
                dropped.append(ref)
                continue
            kept.append((rows[i], tr))
        if dropped:
            print("⚠ drive 表删除 %d 行失效引用（transports 记录已不存在）: %s" % (len(dropped), dropped))
        for row, tr in kept:
            ap = tr.get("applicability") or {}
            dep = _disp(ap.get("dep_time"), "drive ref %s dep_time" % tr.get("id"))
            arr = _disp(ap.get("arr_time"), "drive ref %s arr_time" % tr.get("id"))
            # 全列 {dep}/{arr} 占位符填充（v1.20）：任意列手写正本当前值=改班次必漂移
            # （M7 实测「怎么走」列手写 18:26 残留案）——占位符才是单源；无占位符的行不受影响
            if dep and arr:
                for ci, cellv in enumerate(row):
                    if isinstance(cellv, str) and ("{dep}" in cellv or "{arr}" in cellv):
                        row[ci] = cellv.replace("{dep}", dep).replace("{arr}", arr)
                cell = "%s→%s" % (dep, arr)
                m1, m2 = _hhmm_min(dep), _hhmm_min(arr)
                if m1 is not None and m2 is not None:
                    dur = (m2 - m1) if m2 >= m1 else (m2 - m1 + 24 * 60)
                    unit = ("%dh %02dm" if _LANG == "en" else "%d小时%02d分") % (dur // 60, dur % 60)
                    cell = ('<span class="time-pair"><span>%s</span><span>→%s</span></span>'
                            '<span class="time-duration"> (%s)</span>' % (esc(dep), esc(arr), unit))
                row[2] = cell
        tb["rows"] = [row for row, _ in kept]
    return _r_head_table_tail(D)


def r_overview_body(data):
    """v0.4 结构化渲染：overview 主体=数据驱动（eyebrow/h1/lead×2/warn-line/weather 3 格/
    气温口径 p/figure 图行/note-row）。figure_html 暂整行存数据（图独立存=后续优化）。
    leads 支持 {date_range} 占位符=从 meta.date_window 派生（改窗口总览自动同步，Codex 六轮复核）。"""
    O = data.get("overview_structured")
    if not O:
        return None
    m = data["meta"]
    dw_s, dw_e = m["date_window"]["start"][5:], m["date_window"]["end"][5:]
    parts = ['<p class="eyebrow">%s</p>' % O["eyebrow"],
             '<h1 style="font-size:2rem;margin:.2em 0 .3em">%s</h1>' % O["h1"]]
    parts.extend('<p class="lead">%s</p>' % ld.replace("{date_range}", "%s~%s" % (dw_s, dw_e))
                 for ld in O["leads"])
    parts.append('<div class="warn-line">%s</div>' % O["warn_line"])
    wdays = "\n".join(
        '  <div class="wday"><div class="d">%s</div><div class="w">%s</div><div class="t">%s</div></div>'
        % (w["d"], w["w"], w["t"]) for w in O["weather"])
    parts.append('<div class="weather">\n%s\n</div>' % wdays)
    parts.append(O["weather_note"])
    # B17（Codex 十轮）：总览图同入 .pp 容器（img max-width 约束全局生效，裸 1280px 图=四视口溢出真凶）
    if O.get("figure_html"):
        parts.append('<div class="pp" style="display:flex;flex-wrap:wrap;gap:8px">' + O["figure_html"] + "</div>")
    # B16（Codex 六轮）：总览动线图=家族基准件（无则缺件，由数据提供 route_svg_html）
    if O.get("route_svg_html"):
        parts.append(O["route_svg_html"])
    # v1.20 四批（M8 盲测 T7）：tail_note 只渲染一次——此前 545/549 两次无条件 append（71ddfa6 只修了
    # 457/461 的 B16 路径，此处为另一处重复，景德镇册返程说明渲染 2 次实锤）
    parts.append(O["tail_note"])
    return "\n".join(parts)


def r_prep_gear(data):
    """v0.4 结构化渲染：prep_gear=数据驱动（勾选卡循环：倒计时卡+装备卡）
    li 版式：hot 标记+checkbox id+ct span；引导/尾部 <p> 可选。拼在 overview 主体后。"""
    P = data.get("prep_structured")
    if not P:
        return None
    out = []
    for c in P["cards"]:
        lines = ['<div class="card" %s>' % c["card_attr"],
                 '  <div class="eyebrow" style="margin-bottom:6px">%s</div>' % c["eyebrow"]]
        if c.get("lead_p"):
            lines.append('  <p style="font-size:.9rem">%s</p>' % c["lead_p"])
        lines.append('  <ul class="check">')
        for it in c["items"]:
            hot = ' class="hot"' if it.get("hot") else ""
            lines.append('    <li%s><input type="checkbox" id="%s"><span class="ct">%s</span></li>'
                         % (hot, it["id"], it["html"]))
        lines.append('  </ul>')
        if c.get("tail_p"):
            lines.append('  <p style="font-size:.9rem;margin-top:14px">%s</p>' % c["tail_p"])
        lines.append('</div>')
        out.append("\n".join(lines))
    return "\n".join(out)


def r_sos(data):
    """v0.4 结构化渲染：sos=数据驱动（eyebrow/h2/lead+sos-grid 卡片循环）
    卡片单行版式：2 空格缩进 <div class="sos"><h4>..</h4><p>..</p></div>"""
    S = data.get("sos_structured")
    if not S:
        return None
    parts = ['<div class="eyebrow">%s</div>' % S["eyebrow"],
             "<h2>%s</h2>" % S["h2"],
             '<p class="lead">%s</p>' % S["lead"]]
    cards = "\n".join('  <div class="sos"><h4>%s</h4><p>%s</p></div>' % (c["h4"], c["p"])
                      for c in S["cards"])
    parts.append('<div class="sos-grid">\n%s\n</div>' % cards)
    return "\n".join(parts)


def r_boost(data):
    """v0.4 结构化渲染：boost=数据驱动（头部三件套+单卡 p 列表
    首条裸 style、余 margin-top:10px 由 mt10 标记）"""
    S = data.get("boost_structured")
    if not S:
        return None
    parts = ['<div class="eyebrow">%s</div>' % S["eyebrow"],
             "<h2>%s</h2>" % S["h2"],
             '<p class="lead">%s</p>' % S["lead"]]
    ps = "\n".join('  <p style="font-size:.92rem%s">%s</p>'
                   % ((";margin-top:10px" if p.get("mt10") else ""), p["html"])
                   for p in S["items"])
    parts.append('<div class="card">\n%s\n</div>' % ps)
    return "\n".join(parts)


def r_gift(data):
    """v0.4 结构化渲染：gift=数据驱动（同 ticket 版式，头部无 lead）"""
    S = data.get("gift_structured")
    return _r_head_table_tail(S) if S else None


def r_tips(data):
    """v0.4 结构化渲染：tips=数据驱动（eyebrow/h2/lead+tip 卡片列表+尾部速查卡）"""
    T = data.get("tips_structured")
    if not T:
        return None
    parts = ['<div class="eyebrow">%s</div>' % T["eyebrow"],
             "<h2>%s</h2>" % T["h2"],
             '<p class="lead">%s</p>' % T["lead"]]
    tips = "\n".join('  <div class="tip"><p>%s</p></div>' % t for t in T["tips"])
    parts.append('<div class="tips">\n%s\n</div>' % tips)
    for card in (T.get("tail_cards") or []):
        parts.append(card)
    return "\n".join(parts)


SOS_BODY = """
<div class="eyebrow">应急</div>
<h2>应急 · 出状况有兜底</h2>
<div class="sos-grid">
  <div class="sos"><h4>🆘 紧急号码</h4><p>意大利报警 112｜救护 118｜外交部全球领保 +86-10-12308｜驻意使馆领保（出发前官网复核）。</p></div>
  <div class="sos"><h4>🚨 证件丢了</h4><p>辖区警察局开证明 → 使领馆补办旅行证；护照/签证页拍照存相册能加速。</p></div>
  <div class="sos"><h4>🤢 突发不适</h4><p>常用药先顶；旅行险开案例去私立医院（意私立英文服务好）。</p></div>
  <div class="sos"><h4>🚆 错过车/机</h4><p>意铁改签规则分档（D8 衔接日买 Economy 档即为此）；航班延误险+航司柜台改签。</p></div>
</div>"""

def section_placeholder(label, key):
    """结构化字段和 blocks 都没有时的显式占位。空注释不算写过这一板块。"""
    if _LANG == "en":
        label = key.capitalize()
    text = _LT["no_content"] % (label, key, key)
    return '<p class="eyebrow">%s</p>\n<p class="lead">%s</p>' % (label, text)


def main():
    global DATA, OUT
    # M4：参数化数据/输出路径（回填册默认 pilot_italy；新册 gen_roadbook.py <data.json> <out.html>）
    if len(sys.argv) > 2:
        DATA, OUT = sys.argv[1], sys.argv[2]
    data, h, pin, css_text = load()
    base_html = h  # 字符串不可变；后面 h = h.replace 不会改到这份基准
    # v1.20-en：语言装填必须在渲染前（T 决定全部注入文案）；写文件前只做骨架 chrome 替换
    global _LANG
    _LANG = (data.get("meta") or {}).get("lang", "zh")
    _LT.clear()
    _LT.update(LT_ZH)
    if _LANG not in ("en", "zh", "zh-CN"):
        raise ValueError("meta.lang 请使用 en 或 zh")
    if _LANG == "en":
        _LT.clear()
        _LT.update(LT_EN)
        pax = data["meta"]["pax"]
        adults, children = pax["adults"], pax.get("children", 0)
        count = len(data["days"])
        _LT["days_nights"] = ("%d day" if count == 1 else "%d days") + (" · %d night" if count == 2 else " · %d nights")
        _LT["pax_adults"] = "%d adult" if adults == 1 else "%d adults"
        _LT["pax_adult_child"] = _LT["pax_adults"] + (" · %d child" if children == 1 else " · %d children")
        if adults + children == 1:
            _LT["people"] = "%d person"
            _LT["depart"] = "From %s · %s · %d person"
    I = idx(data)
    # v1.20 图像选项（schema §5d）：map:false 时渲染前清空历史导览图字段——
    # route_map 曾注入的 days[].svg_html / overview_structured.figure_html 属「数据里的旧图」，
    # 不清则关图配置不生效（残留图随渲染进成品，成品闸矛盾闸兜底=事后拦，这里是源头清）。
    if not (data.get("image_options") or {}).get("map", True):
        _cleared = 0
        for _dy in data.get("days", []):
            if _dy.get("svg_html"):
                _dy["svg_html"] = ""
                _cleared += 1
        _ov = data.get("overview_structured") or {}
        if _ov.get("figure_html"):
            _ov["figure_html"] = ""
            _cleared += 1
        if _cleared:
            print("⏭ image_options.map=false —— 已清 %d 处历史导览图字段（svg_html/figure_html）" % _cleared)
    m = data["meta"]
    need_days = len(data["days"])
    # 骨架扩天：克隆 day5 壳为 day6-N（插在 day5 后）
    if need_days > 5:
        m5 = re.search(r'<section id="day5">.*?</section>', h, re.S)
        assert m5, "骨架无 day5 区块可克隆"
        shell = re.sub(r'(?<=<section id="day5">).*?(?=</section>)', "", m5.group(0), flags=re.S)
        extra = "\n".join(shell.replace('id="day5"', 'id="day%d"' % i) for i in range(6, need_days + 1))
        h = h.replace(m5.group(0), m5.group(0) + "\n" + extra, 1)
    # M4：新册天数<骨架天数时删多余 section+nav 链接（day(N+1)~day5）
    if need_days < 5:
        for i in range(need_days + 1, 6):
            h = drop_section(h, "day%d" % i)
            h = re.sub(r'\s*<a href="#day%d">[^<]*</a>' % i, "", h, count=1)
    # 导航：补 day6-N 链接+全部天链接文案按数据主题重写
    nav5 = re.search(r'<a href="#day5">[^<]*</a>', h)
    if nav5 and need_days > 5:
        adds = "\n".join(
            '      <a href="#day%d">%s</a>' % (i, _LT["day_nav"] % (i, (esc(data["days"][i - 1].get("nav_label") or data["days"][i - 1]["theme"]) if _LANG == "en" else esc(data["days"][i - 1].get("nav_label") or data["days"][i - 1]["theme"])[:12])))
            for i in range(6, need_days + 1))
        h = h.replace(nav5.group(0), nav5.group(0) + "\n" + adds, 1)
    for i in range(1, min(need_days, 5) + 1):
        pat = re.compile(r'(<a href="#day%d">第 %d 天 · )[^<]*(</a>)' % (i, i))
        h = pat.sub(lambda mm: mm.group(1) + (esc(data["days"][i - 1].get("nav_label") or data["days"][i - 1]["theme"]) if _LANG == "en" else esc(data["days"][i - 1].get("nav_label") or data["days"][i - 1]["theme"])[:12]) + mm.group(2), h, count=1)
    # logo / logo-sub / title / 占位符与填稿指引清理
    h = h.replace('<div class="logo">【目的地】<span>.</span></div>',
                  '<div class="logo">%s<span>.</span></div>' % esc(m["destination"].split("（")[0]), 1)
    party_size = m["pax"]["adults"] + m["pax"].get("children", 0)
    days_cn = _LT["days_nights"] % (need_days, max(0, need_days - 1))
    h = h.replace('<div class="logo-sub">【N 天 N 晚】 · 【人数结构】</div>',
                  '<div class="logo-sub">%s · %s</div>' % (days_cn, _LT["people"] % party_size), 1)
    h = h.replace("<title>【目的地】路书 · 基准骨架</title>",
                  "<title>%s</title>" % esc(m["title"]), 1)
    h = h.replace("<h2>【目的地】路书 · 【行程主题】</h2>",
                  ("<h2>" + _LT["guide_title"] + "</h2>") % (esc(m["destination"].split("（")[0]), esc(m["title"])), 1)
    h = h.replace("__CITY__", "it")
    # v1.18: 页尾图源/动线行支持 meta 覆盖（photo_credit / photo_credit_source / route_credit）。
    # 缺省一律中性说明——生成器不得替用户声明来源/授权/路径服务（v1.18 复核修正：
    # 旧缺省无条件写「Pexels/Commons 授权实拍 + OSRM 真实路径」=未用该来源的成品自动谎报）；
    # 确实使用了图库实拍/真实路径服务的成品，在数据里填字段如实声明
    h = h.replace("【逐张写明哪些是当地实景照、哪些是同题材示意（示意项须在 caption 标「（示意）」）】",
                  m.get("photo_credit", "配图来源与授权由制作者逐张核对申报（实拍图在图注标来源；非实拍图须标「（示意）」）"))
    h = h.replace("【自绘示意图说明：非等比例、仅供参考】",
                  m.get("route_credit", "动线为示意图，非等比例"))
    h = h.replace("【图源】", m.get("photo_credit_source", "以各图注标注为准"))
    # 打印页眉+页脚占位符（先长后短，防子串先被吃；回填册靠基线切块覆盖，新册须自填）
    dw = m["date_window"]["start"].replace("2026-", "") + "~" + m["date_window"]["end"].replace("2026-", "")
    h = h.replace("【出发地】出发 · 【日期区间】 · 【人数结构】",
                  _LT["depart"] % (esc(m["home_city"]), esc(dw), party_size))
    h = h.replace("【出发地】出发 · 【日期区间】",
                  _LT["depart_short"] % (esc(m["home_city"]), esc(dw)))
    checked_label = str(m.get("checked_at_label") or "").strip()
    if m.get("demo") is True or not checked_label:
        notice = "虚构示范 · 不供实际出游" if m.get("demo") is True else "未提供查证日期 · 出行前请核实"
        h = h.replace("信息 【实查日期】联网实查 · 未核实项已标注", notice)
        h = h.replace("信息 【实查日期】实查", notice)
    elif _LANG == "en":
        try:
            iso = checked_iso(checked_label)
        except ValueError as exc:
            raise ValueError("meta.checked_at_label 请填有效核查日期 YYYY-MM-DD，未核查时留空") from exc
        h = h.replace("信息 【实查日期】联网实查 · 未核实项已标注",
                      "Info verified online %s; unverified items flagged" % iso)
        h = h.replace("信息 【实查日期】实查", "Info checked " + iso)
    else:
        h = h.replace("【实查日期】", esc(checked_label))
    h = h.replace("【人数结构】", _LT["people"] % party_size)
    # Codex 评审抓的两个漏网（review_v381）：①当日高亮 TRIP 日期映射（骨架写死示例日期）
    trip_js = ", ".join('"%s-%s":"day%d"' % (m["date_window"]["start"][:4], d["date"], d["day"])
                        for d in data["days"])
    h = re.sub(r'var TRIP = \{[^}]*\}', 'var TRIP = { %s }' % trip_js, h, count=1)
    h = h.replace('todayStr() < "2026-10-01"',
                  'todayStr() < "%s"' % m["date_window"]["start"])
    # ②存储键前缀（骨架默认 it=意大利残留；换本册城市码+册缩写）
    city_code = m.get("city_code", "wy")
    h = h.replace('"it_font"', '"%s_font"' % city_code)
    h = h.replace("'it_font'", "'%s_font'" % city_code)
    # 骨架先把 __CITY___chk_ 换成 it_chk_。旧目标 itv_chk_ 对不上，勾选键留在 it、字号键换成城市码，版式闸第⑧项必炸。
    h = h.replace('"it_chk_"', '"%s_chk_"' % city_code)
    h = h.replace("'it_chk_'", "'%s_chk_'" % city_code)
    # 渲染（v0.3=基线整块直渲，字节级对齐 作者 8 条反馈一次全消；v0.4=M4 新册数据驱动回退路径）
    # 仅翻译框架。地名、问路卡和其他用户内容保持原文。
    if _LANG == "en":
        h = h.replace('lang="zh-CN"', 'lang="en"', 1)
        h = _skeleton_en_replace(h, data)
        # 只缩短手机直达按钮，保留英文目录全名与读屏名称。
        h = h.replace('} else a.textContent = entry.label;', '''} else {
      var shortLabel = {overview:"Start", boost:"Plan B", sos:"SOS", gift:"Gifts"};
      a.textContent = shortLabel[entry.id] || entry.label;
      a.setAttribute("aria-label", entry.label);
    }''')
        h = h.replace('Number(date[1])+"月"+Number(date[2])+"日" : "查看行程"', 'date[1]+"/"+date[2] : "Itinerary"')
    B = data.get("blocks") or {}
    if B.get("extra_styles"):
        print("FATAL blocks.extra_styles 已废止：版式只来自 assets/路书_基准骨架.css，禁止按册追加 <style>。")
        sys.exit(1)
    assert B.get("overview_body") or data.get("overview_structured"), \
        "缺 overview 数据源（回填册先跑 retarget_v03.py；新册填 overview_structured）"

    def take(structured, key, label):
        # 结构化 → blocks 现成 HTML → 显式占位。缺键不再 KeyError，也不留空注释。
        if structured:
            return structured
        blob = B.get(key)
        if blob:
            return blob
        return section_placeholder(label, key)
    # v0.4 结构化渲染：overview 主体+prep_gear 拼接（无结构化时回退 blocks 直渲）
    ov_body = r_overview_body(data) or B.get("overview_body", "")
    prep = r_prep_gear(data) or B.get("prep_gear", "")
    h = replace_section(h, "overview", ov_body + "\n" + prep)
    slow = compile_walk(data)
    walk_by_slot = {x["slot_id"]: x for x in slow[2]} if slow else None
    for i in range(1, need_days + 1):
        day_html = B.get("day%d" % i) or r_day(data["days"][i - 1], I, walk_by_slot)
        h = replace_section(h, "day%d" % i, day_html)
    # cost=基线原版直渲（回填册 作者拍板）；新册无 blocks=程序细算 r_cost（明细账→预算=schema 设计）
    # 英文模式始终从明细重建预算，避免沿用旧册的中文预算块。
    inline = {}
    cost_html = r_cost(data, inline) if _LANG == "en" else (B.get("cost") or r_cost(data, inline))
    h = replace_section(h, "cost", cost_html)
    # 结构化 → blocks.get → 显式占位。eat 以前缺数据就留空注释；sos 等缺键会 KeyError。
    h = replace_section(h, "sos", take(r_sos(data), "sos", "应急"))
    h = replace_section(h, "boost", take(r_boost(data), "boost", "备选"))
    h = replace_section(h, "gift", take(r_gift(data), "gift", "特产"))
    h = replace_section(h, "drive", take(r_drive(data), "drive", "路程") + render_walk(slow))
    h = replace_section(h, "stay", take(r_stay(data), "stay", "住宿"))
    h = replace_section(h, "ticket", take(r_ticket(data), "ticket", "门票"))
    h = replace_section(h, "tips", take(r_tips(data), "tips", "提示"))
    h = replace_section(h, "eat", take(r_eat(data), "eat", "美食"))
    # 总览和提示从同一次主预算计算取值，禁止在多处各自手填合计。
    if "{budget_" in h:
        for key, value in inline.items():
            h = h.replace(key, value)
    if re.search(r"\{budget_[a-z_]+\}", h):
        raise ValueError("预算引用无法解析，请核对主预算和占位符")
    # 底部尾部 + 附加样式（背景色等 build 阶段覆盖）
    if B.get("page_tail"):
        tail_pat = re.compile(r'</section>\s*(<footer.*?</body>)', re.S)
        gm = re.search(r'<section id="gift">.*?</section>', h, re.S)
        if gm:
            h = h[:gm.end()] + "\n" + B["page_tail"] + "\n</body></html>"
    else:
        # 新册：回填册 tailpad 在基线 page_tail 切块里；新册无 page_tail 须自补（checklist ⑧ 移动端工具条占位）
        # v1.20 四批（M8 盲测 T8）：id="tailpad" 对齐 TEMPLATE 字面（此前 class= 与模板要求不一致，
        # 制作侧人工核对 TEMPLATE 时判「渲染器不输出」即由此起；checklist 子串判定两种都过，属口径分裂）
        if "tailpad" not in h:
            h = h.replace("</body>", '<div id="tailpad" style="height:96px"></div>\n</body>', 1)
    # 侧边栏+title=基线原文直渲（nav 短主题/底部署注对齐）
    if B.get("aside"):
        h = re.sub(r'<aside class="side">.*?</aside>', lambda m: B["aside"], h, count=1, flags=re.S)
    if B.get("base_title"):
        h = re.sub(r'<title>.*?</title>', lambda m: B["base_title"], h, count=1, flags=re.S)
    # 内容只替换 section 正文。.pp 已收进骨架 CSS，这里不再追加 style，也不改那一块。
    if (data.get("image_options") or {}).get("map", True) and re.search(
            r"""<svg[^>]+class=['"]zoomable['"]""", h):
        # 放入既有主脚本，不增加第四段脚本，不改变 CSS 和无地图版输出。
        marker = h.find("var TRIP = ")
        end = h.find("</script>", marker)
        if min(marker, end) < 0:
            raise ValueError("导览图缺少主脚本，请使用当前骨架重新生成")
        h = h[:end] + MAP_VIEWER + h[end:]
    got_css = css_of(h)
    got_fp = fingerprint_text(got_css)
    if got_css != css_text or got_fp != pin["css_fingerprint"]:
        print("FATAL 渲染后骨架 CSS 被改动，拒绝写出（未落盘）")
        print("  版本 %s" % pin["version"])
        print("  期望指纹 %s" % pin["css_fingerprint"])
        print("  实得指纹 %s" % (got_fp if got_css else "(无 style)"))
        print("内容渲染只替换 section 正文，禁止改 <style id=\"skeleton-css\">。")
        sys.exit(1)
    bad = collect_problems(h, base_html, css_text, pin, need_days,
                           photo_on=bool((data.get("image_options") or {}).get("photo", True)))
    if bad:
        print("FATAL 版式一致性未过，拒绝写出（未落盘）")
        print("  版本 %s ｜ 期望指纹 %s" % (pin["version"], pin["css_fingerprint"]))
        for item in bad:
            print("  - " + item)
        sys.exit(1)
    import os as _os
    _d = _os.path.dirname(_os.path.abspath(OUT))
    if _d and not _os.path.isdir(_d):
        _os.makedirs(_d, exist_ok=True)
    # v1.20 图像选项标记（schema §5d）：成品闸按此分流——关闭项记「不适用（配置声明）」，
    # 开启项照常拦截；配置与成品矛盾（标记关图却检出图）由 checklist 拦截。
    _io = data.get("image_options") or {}
    _map_on = _io.get("map", True)
    _photo_on = _io.get("photo", True)
    _mark = "<!-- image-options: map=%s photo=%s -->\n" % ("on" if _map_on else "off",
                                                           "on" if _photo_on else "off")
    h = h.replace("</head>", _mark + "</head>", 1)
    if _LANG == "en":
        h = h.replace("</head>", "<!-- lang: en -->\n</head>", 1)
    io.open(OUT, "w", encoding="utf-8").write(h)
    print("✅ 写出 %s（%d 字符）" % (OUT, len(h)))
    print("指纹在位：%s（骨架 %s）✓" % (pin["css_fingerprint"], pin["version"]))


if __name__ == "__main__":
    main()
