# trip_data.json Schema v1.1（P3 数据层定稿）

> 定稿：2026-10-17（M1）｜ 正本：本文件 ｜ 校验器：`tools/validate_trip_data.py`（与本文件同步改，改一处必改另一处）
> 上游设计：`..\P3_生成器立项设计.md` v2 §3.1 ｜ 本文件是「表格规范」，校验脚本是「规范的可执行形态」
> 三条总纪律：①金额唯一出现处=`expenses` 费用明细账（业务记录禁存金额，防双写打架）②机械字段（价格/时刻/日期）模型禁手写、引用 ref；文案写在 `text` 字段 ③每条事实带 `checked_at`+`evidence`（字段级挂接，一个链接≠整条已核验）

## 输出语言、机位与交通衔接

- `meta.lang` 默认 `"zh"`。设为 `"en"` 切换导航、目录、预算固定标签和图注标识。正文、表格列名及说明文字须自行用英文填写，分类等枚举仍用下文规定的值。保存数据后重新生成，已有网页不会自行变化。
- 每日 `cam` 中的机位按 `slot_ref` 从行程取时间，优先于旧 `time`。改班次时改时间来源，不要再在文案里复制时刻。
- 顶层 `connections` 为数组。下面是一段接驳的示例，时段编号和分钟数应按行程替换。到站余量从抵达算至下一班发车，另有停检时刻时也须按顺序登记。

```json
{"connections":[{"tr_ref":"tr001","ready_slot":"d1s1","depart_slot":"d1s2","via_slots":["d1s3"],"arrive_slot":"d1s4","gate_slot":"d1s5","onward_slot":"d1s6","min_travel_minutes":35,"min_buffer_minutes":60}]}
```

每项必填 `depart_slot`、`arrive_slot`。若填 `tr_ref`，两端时刻与对应交通记录核对。可选行前就绪、途经时段和最短路程。登记下班发车 `onward_slot` 时必填 `min_buffer_minutes`，有依据才填 `gate_slot`。分钟数为非负整数，示例不代表车站规定。只校验同一时区段，多时区行程须对符合条件的段注明 `same_zone: true`，跨时区需人工按当地日期和时间查证。未登记的换乘和文字描述不能据此判为可行。

## 字段速查（正常制作看这节就够；完整规范见下方各节）

| 字段 | 必填 | 说明 |
|---|---|---|
| `meta.title/destination/home_city` | ✓ | 标题/目的地/出发城市 |
| `meta.date_window.start/end` | ✓ | 日期窗（YYYY-MM-DD） |
| `meta.pax.adults/children` | ✓ | 人数结构 |
| `tickets[]` | 按需 | `id/name/text/price_display/applicability{reservation,date}` |
| `stays[]` | 住宿必填 | `id/name/text/applicability{checkin,checkout,nights}` |
| `meals[]` | ✓ | `id/name/text`（人均写 text） |
| `transports[]` | ✓ | `id/name/applicability{mode,dep_time,arr_time}/text`；mode∈高铁/地铁/巴士等中文口径 |
| `expenses[]` | ✓ | `id/ref/category/label` + **金额二选一：`amount`（定值）或 `amount_min`+`amount_max`（区间）**；`unit∈每人/每间夜/每晚/每次/每天/每单`（**校验器全 6 值，v1.20 补全——此前文档只列 3 值**）；`qty`；`verify_status∈verified/estimated/pending`（**校验器真枚举，v1.20 对齐——此前文档误写 unverified，M8/M9 两册照文档填均被 FAIL**）；`category∈机票/签证/住宿/城际交通/市内交通/门票/餐饮/杂项`；`tier∈主选/备选/可选`（预算合计只取主选）；自选项加 `billing:{optional:true,reason}` |
| `days[].slots[]` | ✓ | `id/t/type∈meal,transport,spot,checkin,note/ref/text`；`t` 可为 `"HH:MM"` 或引用 `{"tr_ref":"tr001","field":"dep_time"}` |
| `days[].meals/stay/cam/knowhow/planb` | ✓ | 三餐落点/住宿引用/机位（2-4 处/天）/冷知识/雨天方案 |
| `days[].svg_html/photos_html` | ✓ | 每日配图 HTML（base64 内嵌）；空=成品闸 FAIL |
| `routes[].nodes[]` | 有 routes 必填 | `label/time/arrive_mode∈rail,bus,taxi,cable,walk`；`slot_ref` 可选——绑定到**抵达事件**的 slot（语义=该节点实际抵达时刻） |
| `overview_structured` 等八块 | ✓ | 总览/出发前/应急/可选/手信/路程/住宿/门票/提示/美食的结构化区块（形态见 TEMPLATE.md） |

> 金额规则：`unit=每人` 自动 ×人数；`每间夜` ×rooms；`每单` 不乘。自选项不计入主线合计。**qty 一律填次数/晚数/套数，禁填人数**（每人单价已自动乘人数，人数填进 qty=双计，V29 拦截）。
> 最小可执行示例：`template_trip_data.json`（标准 JSON，可直接 `pipeline new` 实例化）。


## 0. 顶层结构

```json
{
  "schema_version": "1.0",
  "meta":       { …行程头（§1） },
  "tickets":    [ …门票/预约（§2.1） ],
  "stays":      [ …住宿（§2.2） ],
  "meals":      [ …餐饮（§2.3） ],
  "flights":    [ …国际航班（§2.4） ],
  "transports": [ …地面/水上交通含高铁（§2.5） ],
  "misc":       [ …签证/保险等杂项（§2.6） ],
  "expenses":   [ …费用明细账=预算唯一计算源（§3） ],
  "days":       [ …逐日行程（§4） ],
  "assets":     [ …配图（§5） ]
}
```

> 对 v2 设计 §3.1 的一处泛化：`flights` 拆为 `flights`（国际航班）+`transports`（高铁/机场线/市内/船票），避免地面交通挤进航班表；`misc` 承载签证/保险等无业务记录的费用载体。已在 ChatGPT 复核确认的「业务记录提供费用依据」框架内，不改变计算源=明细账的原则。

## 1. meta（行程头）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| title | string | ✅ | 册名 |
| destination | string | ✅ | 目的地 |
| home_city | string | ✅ | 出发地 |
| date_window | {start,end} | ✅ | `YYYY-MM-DD` |
| pax | {adults,children,note} | ✅ | 人数 |
| tier | 枚举 | ✅ | `fast`/`standard`/`premium`（档位感知用） |
| timezones | [{area,utc_offset,vs_home_hours}] | ✅ | 时差；`utc_offset` 格式 `+HH:MM`；`vs_home_hours` 数字（意冬令时=-7） |
| fx | [{base,quote,rate,checked_at,source}] | ◆条件必填 | 汇率表；预算折算唯一依据。**全 CNY 册可整表省略（工具按 1:1 处理，v1.20 对齐——此前 ✅ 必填口径坑了国内册，M9 实测）**；含外币币种时必填，**目标币种缺汇率=校验 FAIL**（无法折算禁出预算）。**checked_at=实抓日期（YYYY-MM-DD，取自 prep_fetch 输出 fx 条目的 `fetched_at` 机器时戳的日期部分；时戳带本地时区后缀如 `+08:00`），禁手编日期**；`fetched_at`/`checked_at` 只证明"何时抓取"，**不改变核实状态**——是否已核准由 fact.status 等独立字段表达，机器时戳不得当核准依据（工具自动写入≠不可修改，防篡改不在本方案范围）；存量旧记录的手写日期保留原值，**禁回填伪造机器时戳**；**覆盖范围=汇率查询**，车次/门票/酒店等其他事实查询的时点记录尚未统一接入 |
| customize | {play_start} | — | 游玩开始锚点（V17，v1.2 R5 终版）：`play_start` 默认游玩开始线（`"09:30"`，09:30—10:00 开始游玩）。**起床不入册**：R4 的 `wake_earliest` 键作废（读到仅 WARN）；早餐/交通按需安排、可在此前，不校验 |
| schema_version | string | ✅ | `"1.0"` |

### 预抓汇率与来源

`tools/prep_fetch.py` 默认只向 Frankfurter 查询 EUR、USD 兑 CNY 的参考价。仅在用户同意后，才可在命令末尾加 `--allow-allratestoday`。开启后，某个币种请求失败或报价无效时，才会向 AllRatesToday 发送该币种和目标币种。两个接口均使用欧洲央行参考数据。每个币种原有的 20 秒网络超时预算由两次请求分配，不额外重试。

只采用币种匹配、数值为有限正数、报价日在抓取当日或此前 7 天内的报价。这是本工具为周末和休市日留余量的规则。返回 `error` 时另行核实，不填零。把成功结果的 `rate`、`source` 原样写入相应的 `meta.fx` 行，`checked_at` 取 `fetched_at` 的本地日期，`date` 是报价日。

当主案费用实际使用 `ECB via allratestoday.com` 报价折算时，自动生成的预算栏会附上可点击的来源链接。自行排版或另行公开展示该服务的免密钥汇率时也须保留可见链接，详见[服务条款第 3.4 节](https://allratestoday.com/terms/#attribution)。[兼容接口说明](https://allratestoday.com/open-api/)列出的上限为每个 IP 每分钟 30 次，遇到限流请暂停查询。

## 2. 业务记录（六表）

**通用字段**（六表全部适用）：

| 字段 | 必填 | 说明 |
|---|---|---|
| id | ✅ | 全局唯一，前缀按表：`t`=tickets `s`=stays `m`=meals `f`=flights `tr`=transports `x`=misc；**禁数组下标做长期引用** |
| name | ✅ | 显示名 |
| text | — | 文案字段（LLM 写：描述/话术/冷知识），渲染引擎只管版式不管措辞 |
| evidence | — | **字段级证据挂接**：`{"<事实键>": {"source":"…","checked_at":"YYYY-MM-DD","note":"…"}}`；事实键如 `price`/`hours`/`rule`——价格和营业时间可各挂各的证据 |

**各表适用条件字段 `applicability`**（价格之外的限制条件，渲染与核验都用）：

| 表 | applicability 内容 |
|---|---|
| tickets | `date`/`date_range`（适用日）、`ticket_kind`（票种）、`pax_scope`（人群）、`reservation`（`必须`/`建议`/`免预约`）、`combo`（联票结构说明） |
| stays | `city`、`area`、`checkin`/`checkout`、`nights`、`room_type`（房型）、`pax`（入住人数）、`breakfast`（含早 bool） |
| meals | `day_no`（哪天）、`meal_type`（`早餐`/`午餐`/`晚餐`）、`price_basis`（**参考点单范围**——人均口径说明）、`area` |
| flights | `flight_no`、`dep`/`arr`（机场+航站楼）、`dep_time`/`arr_time`、`dep_date`/`arr_date`（YYYY-MM-DD，**V21 必填**——完整当地日期时间核对防「时长多填一天」）、`duration_min`（官方飞行时长分钟，实查项——V21 必填）、`dep_tz_area`/`arr_tz_area`（航段时区，关联 meta.timezones[].area；或 `dep_utc_offset`/`arr_utc_offset` 直给——V21 必填）、`crosses_days`（+1 落地 bool——声明则 V19 强制到达日排 slot）。**V21 输入完备强制（R9）**：flights 表非空时上述任一缺失=「未检」FAIL 阻断验收；不适用仅限无航班 |
| transports | `mode`（`高铁`/`机场快线`/`地铁`/`巴士`/`渡轮`…）、`from`/`to`、`dep_time`/`arr_time`（**班次时刻正本**；字符串或 fact 结构——R6）、`dep_window`（发车时段）、`duration_note` |
| misc | `category`（`签证`/`保险`/`装备`…）、`note` |

### 改稿时的行程联动检查（V33、V34）

先留一份未改的数据 `previous.json`，将改稿另存为 `trip_data.json`，保留相同活动的编号。地图生成会更新工作副本。首次制作没有原稿就不传 `--previous`。

```text
python tools/pipeline.py outline trip_data.json --previous previous.json
python tools/pipeline.py full trip_data.json 新稿.html --previous previous.json --visual
```

- 只验数据也可用 `pipeline.py validate` 或 `validate_trip_data.py` 加同一参数。前后对照要求两份文件可读且有共同的时段编号。原有接驳、住宿节点、表格关联或已声明入场窗口消失时，需要核对原安排。整条路线重排、编号无法对应时，按新行程复核，说明未做前后对照。
- 首次制作也检查同一时区当天已知的时刻先后、餐表与餐段、机位及地图点所属日期。多时区不直接比较当地钟点。可选的 `tickets[].applicability.entry_window` 例如 `["13:00","13:30"]`，只在有依据且对应游览时段表示入场时填写。同日区间含两端，不用开馆时间冒充预约。
- 寄存、取回、出发可在同一条 `connections` 依次写 `drop_slot`、`ready_slot`、`depart_slot`。取回到出发的最低余量用 `min_ready_minutes`（非负整数分钟）。未填时报告间隔供人核对，不推断是否够用。检票仍以对应车站和订单为准。
- 地图图例 `list[].point_key` 对应 `points[].key`，有直接取时的 `ev[].t` 时应取该点 `slot_refs` 列出的时段。旧图例可按唯一的同号前缀关联，例如“3 湖畔”。无法辨认关联的图例、底图像素及照片主体仍须目视复核。
- 总览 `overview_structured.leads` 与提示 `tips_structured.tips` 中可写 `{budget_total}`、`{budget_per_person}`、`{budget_people}`，依次生成主案总额、人均（均含币种）与总人数。不要重复写币种。改价对照会查上述两处带币种的旧合计和未改的票务扣款提醒。其他手写换算、条件折扣与另付项目仍需人工核对。
- 完整流程只在所有成品检查通过后替换目标网页。失败时保留旧网页和旧摘要，核对运行结果后再交付。

### 换点或取消景点（可选顶层 `itinerary_changes` / V32）

只取消、不换新地点时，删除对应时段，填 `{"removed_slot":"d1s3","removed_aliases":["旧景点全名","Old Park"]}`。不要同时填替代字段。对照时至少一个别名须见于原时段正文。纯改时间保留原编号，不登记取消。取消或换点时，在上述两条命令末尾加 `--require-change`。


首次生成不用此字段。把旧景点从全册主线移除、在同一时段换新景点时，每个时段一条（从确认的旧版本取真实名称与别名）：

```json
{
  "itinerary_changes": [
    {
      "replacement_slot": "d1s3",
      "removed_aliases": ["SHIBUYA SKY", "涩谷天空展望台"],
      "replacement_aliases": ["浅草文化观光中心"],
      "allowed_notes": [
        {"section": "tips", "text": "取消说明：SHIBUYA SKY 已从主线移除，已购票请查原订单的退改规则。"}
      ]
    }
  ]
}
```

- `replacement_slot` 是已存在且唯一的 `spot` 时段；同一时段只登记一次。名称用能区分景点的全称和实际别名，不填“涩谷”之类行政区、车站等泛称。不同批次不要保留已失效的中间换点记录；更新为最终版仍需防残留的旧名。
- 英文备选及取消说明的开头依次用 `Alternative: ` 和 `Cancelled: `，当日备选登记完整的 `🛟Plan B for today: Alternative: …`。
- `allowed_notes` 可省略。例外必须是确实保留的整条可见文案：`boost` 以“备选：”开头，`tips` 以“取消说明：”开头，或 `dayN` 的当日 Plan B。最后一种在 `days[].planb` 写“备选：…”；登记的成品文本写“🛟当日 Plan B：备选：…”。段落在主时间轴、门票、交通、预算中出现，或未登记/重复，都不放行。允许的内容不能把已删景点重新当作必去或计入主预算。
- 用 `tools/pipeline.py full trip_data.json 新稿.html --require-change --visual`。有换点记录时即使未传此开关也会检查；开关的作用是让声明了“换点重制”的任务缺记录时失败。首次无记录的旧输入仍能生成，但不算做过换点复核。
- 成品检查覆盖章节内文本、SVG 文本标签和图片 alt、标题等属性；不会从像素或 URL 猜测景点，不推断没有登记的别名，也不判断同一景点换时段或旧名称用于上下文的语义。仍应人工看图、核链接、核时刻和实际路线。

### 慢行逐段核实（可选顶层 `slow_walk` / V31）

当旅客明确有连续步行上限、避楼梯与中途落座要求时，确认个人条件后填写此字段。没有确认的步行上限不要从年龄推断。下例只示例一段字段，实际慢行稿须覆盖每个交通、航班和景点时段，且有游览的每天各有一段去程和返程。

```json
{
  "slow_walk": {
    "max_minutes": 15,
    "avoid_stairs": true,
    "legs": [
      {"slot_id": "d1s2", "role": "outbound", "status": "pending",
       "from": "住宿处（地址待定）", "to": "观光中心首处核实可坐点"}
    ]
  }
}
```

- `role` 为 `outbound`（去程）、`visit`（景点）、`transfer`（衔接）、`return`（返程）。每个 `slot_id` 关联本册唯一时段。吃饭、排队、候车的实际安排仍须按个人条件人工复核。
- `status` 为 `pending`、`verified`、`cancelled`。暂未核实或取消，不填写预计步行分钟；模板在每日时段与路线区同时显示状态和不继续的行动。已取消的场馆票不得计入主预算。
- `verified` 需要精确起终点，还须在 `evidence` 提供 `url`（HTTPS 来源）、`checked_on`（YYYY-MM-DD）、`basis`（如何核查具体段）、`seat`（核查过的休息处）、`step_free`（bool）、`max_walk_minutes`（记录中的最长连续步行整数分钟）。有电梯的网页不等于有连续无楼梯通路，也不证明能在上限内坐下；信息不足继续标 `pending`。结构记录通过不是系统验证外部来源或承诺当天通行。
- 用 `tools/pipeline.py full trip_data.json 新稿.html --require-slow-walk --visual`；换点可叠加 `--require-change`。终验对照可见的状态卡与每条时段，筛常见无依据的步行时长、座位或全程避楼梯断言。它不能识别所有自然语言表达或核验设备、落客点和空座；人工按确切路线复核。普通未启用慢行的稿件仍可生成，但不算过本闸。

## 3. expenses 费用明细账（预算唯一计算源）

**V28（全链开启）**：主预算中实际计入的门票须关联 `tickets`；票种不能声明 `billing.optional: true`，并须由主线 `spot.ref` 引用。联票可在 `tickets[].covered_slot_ids` 列出真实覆盖的主线景点时段 ID，并在 `applicability.combo` 说明用途；绑定日仍过 V22 校验。备选/可选、已包含、待核项不计入主预算，不因此被拦。已支出但取消的票不当作主线预算（另列历史支出和退改）。

**V30（全链开启）**：`meta.budget_tail_note` 和 `meta.optional_note` 只写纯文本的预算口径，不写数字、金额、单价或折扣；可引用资料卡编号（如 `[S4]`）。金额、金额范围、计费数量、币种和币种转换参数以费用明细和汇率字段为准。已确认/估算的备选或可选费用录入 `expenses`，按原币单价另列，不进入主案；未核实则标 `verify_status: pending`，不展示一个看似已核准的金额。常见中文金额也会被拦；说明可写「只计国博成人常设票，不含住宿」。

**成品对账**：全链不接收 `blocks.cost` 手写预算块；由 `expenses` 生成。既复查主案合计卡金额与币种，也用同一份验收数据重建整个预算区，比对实际 HTML，拒绝渲染后插入另一套价格。隐藏成本说明由模板固定生成，不依赖模型复述。这个闸只覆盖预算区和相关结构化账本，不替正文其他区块核价，不验证来源的实际票价。旧分步模式不等于交付验证。


```json
{
  "id": "e001",
  "ref": "f001",              // → 业务记录 id；纯杂项可省略
  "category": "机票",          // 枚举：机票|签证|住宿|城际交通|市内交通|门票|餐饮|杂项
  "label": "国际机票往返",      // 预算表显示名
  "amount": 3307,              // 单价（数字）。区间价用 amount_min/amount_max 二选一替代
  "currency": "CNY",           // ISO 三字母
  "unit": "每次",              // 枚举：每人|每间夜|每晚|每次|每天|每单
  "qty": 1,                    // 数量=次数/晚数/套数，禁填人数（unit=每人 时人数已自动乘，填进=双计，V29 拦截）——高铁单程 1、酒店=晚数、打车=趟数、套餐=套数
  "scope": {"pax": 1, "rooms": 0},  // 适用人数/房间数；缺省 pax=meta 全员
  "price_mode": "含税",        // 枚举：含税|净价+税（默认含税）；净价时必填 tax_rate
  "tax_rate": 0.0,             // 净价模式下的税率（小数），小计=amount×(1+tax_rate)×qty
  "tier": "主选",              // 枚举：主选|备选|可选 —— 基础预算只计主选；备选/可选披露不计入
  "inclusion": {"included_in": "e003", "note": "联票含古罗马广场入场"},  // 可选；被包含方求和时剔除并披露
  "pay_status": "待付",        // 枚举：已付|待付
  "verify_status": "verified", // 枚举：verified|estimated|pending
  "checked_at": "2026-10-16",
  "source": "携程列表页（22:56 时戳缓存价）",
  "note": "出签后（11 月上旬）再实查锁定"
}
```

**verify_status 三态语义（未核实金额≠0）**：
- `verified` → 计入合计
- `estimated` → 计入合计，预算输出标注「估算」
- `pending` → **不计入合计**，在「预算完整度」中逐项列名披露（防「未核实默默变 0」

**预算三规则（校验器 §3 用例的判定依据）**：
1. **计算范围**：合计=Σ(expenses 全量中 tier=主选 且 verify_status∈{verified,estimated} 且未被 inclusion 剔除者)——禁「门票×天数」式窄化
2. **数量口径**：小计=amount(或 min~max)×qty×scope，**禁一律乘天数**（每间夜×晚数、每人×人数、每次×次数各按各的）
3. **包含关系与币种**：`inclusion.included_in` 指向的明细被视为已含（剔除+披露，禁循环）；所有币种按 `meta.fx` 折算到 `quote` 币种后求和，**禁跨币种直接相加**
4. **计费口径按 unit 分派**（v1.1 细化，Codex 五/六轮复核）：每人→×pax；**每间夜/每晚→×rooms（房间价禁按人头乘）**；每次/每天/每单→仅×qty（scope.pax 是"适用人数"=适用条件，不是计费因子；按人头计价显式写"每人"）——正本 `tools/pricing.py expense_mult`，r_cost 与校验器预算试算共用
5. **数量填法速查**（v1.21 新增，V29 拦双计）：qty 只填「需要模型判断的次数」，人数/房间数交给 unit×scope 自动乘——高铁票 `unit=每人,qty=乘坐次数`（单程 1，人数走 meta.pax）；门票 `unit=每人,qty=参观次数`（通常 1）；酒店 `unit=每间夜,qty=晚数`（与 stays.nights 同源）；出租车 `unit=每次,qty=趟数`；两人套餐 `unit=每单,qty=套数`。每人费用的 qty 填正整数，省略时按 1 次计算。确属每人重复多次（如往返同线两段），在 label 中注明「每人×N」，N 与次数相同。次数与人数相同且没有匹配说明时停止试算，其他未说明的多次或标注不符的情况会提示核对

## 4. days 逐日

```json
{
  "day": 1,
  "date": "11-16",
  "weekday": "一",
  "city": "罗马",
  "theme": "上海→罗马",
  "slots": [
    {"id": "d1s1", "t": "12:40", "type": "flight", "ref": "f001",
     "text": "MU787 浦东T1→罗马T3（东航直飞 13h00m）"}
  ],
  "meals": {"早餐": null, "午餐": {"ref": "m001"}, "晚餐": {"ref": "m002"}},
  "stay": {"ref": "s001"},
  "cam": [{"spot": "圣天使堡台伯河畔", "time": "日落前", "how": "0.5x 广角贴栏杆低角度…", "scope": "slot", "slot_ref": "d1s3"}],
  "knowhow": "冷知识/背景一句话",
  "planb": "当日 Plan B"
}
```

- `slots[].type` 枚举：`flight`/`transport`/`spot`/`meal`/`checkin`/`note`；`ref` 必须指向与 type 匹配的表（V-V4 类型正确检查）
- `slots[].t`（v1.2 R8）：三种形态——①字符串 `"HH:MM"`（无正本可引的自由 slot）；②fact 结构 `{candidates, sources, checked_at, status}`（fact 时展示由 `fact_display` 派生，冲突标待确认、未核实带标注）；③**引用形态** `{"tr_ref": "<本 slot.ref>", "field": "dep_time"|"arr_time"}`（R8，作者复核指定：slot 引用「哪条业务记录的哪个字段」，由正本派生——**改正本一处，正文/表格/导览图自动同步**，核实状态由正本唯一承载）。带 `ref` 指向 transports 且被引记录有 dep/arr 时刻时**必须用引用形态**，复制值（字符串/fact 直填）=FAIL（**V20 引用闸**，杜绝值复制带来的状态丢失与 dep/arr 误配）；结构化板块表格行挂 `table._row_refs` 引用业务记录即单源联动（同门票价格单源先例）。**形态示例（v1.20 补——此前无示例，M9B 制作侧只能靠直觉写）**：

```json
"table": {
  "widths": ["24%", "18%", "30%", "28%"],
  "cols": ["项目", "价格", "预约方式", "关键时间"],
  "rows": [["陶阳里御窑景区通票", "53 元/人", "御窑博物馆需预约", "08:30-22:00"]],
  "_row_refs": ["t001", "t002", "t003"]
```

`_row_refs` 消费规则（v1.20 候选十批对齐——此前示例误写 dict 形态致 TypeError，M9D 实证）：①**元素=业务表 id 字符串**（非 dict/对象）；②**下标=行号**——`refs[i]` 对应 `rows[i]`，两者长度必须一致；③`refs[i]` 指向的业务记录已不存在=该行删除+WARN（失效引用禁继续渲染旧行）；④**refs 短于 rows 时尾部多余行不渲染**（工具按 refs 枚举）——免费/无业务记录的行挂不了 ref 时，整表退回自写形态（不挂 `_row_refs`，价格列直接写字符串），禁写半截 refs。
}
```

`row`=行下标（0 起），`ref`=业务表记录 id（tickets/stays/meals/transports 等）——改业务记录价格，表格行渲染自动同步（单源联动）。

## §7 检查器判定口径速查（v1.20 补——这三条此前任何文档都未写，制作侧只能照 FAIL 字面反推，M9B 实测卡点）

| 检查项 | 判定口径（机器怎么判） |
|---|---|
| 配图对称律 | 每日 `<figure>` 数=**2 或 4，禁 3**（.photos 为 2 列网格，3 张=不对称）；返程日不足时如实少排并声明，不凑数 |
| 升级体验子表 | 美食板块必须出现「**升级体验**」或英文 Premium experience / Worth splurging（v3.55 必答：丰俭由人+细节，1-3 家，四项标准 ≥3 才收；**无合格项如实写「无」也必须带字样**） |
| 雨天方案 | 提示板块（tips）必须含「**雨天**」或英文 rain的正选方案（不能只在备选/应急板块提） |

完整判定词以 `tools/checklist.py` 源码为准（本表=制作侧速查，改检查器必同步本表）。
- `slots[].id`（v1.1 新增）：稳定标识，格式 `d{day}s{n}`（day 内序号从 1 起）；**机位等页面组件靠 id 关联，显示时刻 `t` 改动不影响关联**（Codex 变更实验 2026-10-21：按时间字符串关联，改时段机位静默消失）。**id 中的 day 数字必须等于所在天**（day1 出现 `d99s4`=FAIL，V11）；id 一次分配后**不随插入/排序重编号**（稳定性承诺——重编号=引用静默错位）
- `cam[].scope`（v1.1 细化，Codex 二轮复核 2026-10-21）：`slot`（默认）=绑定具体时段，**必须给 slot_ref**；`day`=全天型机位，**必须显式声明且不得带 slot_ref**，渲染排当日尾部。**禁用"漏填 slot_ref"隐式代表全天**——漏填=FAIL（V11）
- `cam[].slot_ref`（v1.1 新增）：指向**本 day** 的某 `slots[].id`，悬空/跨日=FAIL（V11）。v1.0 的 `slot_t` 时间匹配已**废弃**：迁移期残留仅 WARN，渲染不再读取
- `meals` 值为 `{ref}` 或 `null`（当日无该餐段）；`ref` 必须指向 meals 表
- `slots[].text`（v1.2 R9）：班次/航段时刻**禁止手写**——用占位符 `{dep}`/`{arr}`（渲染时由 `fill_slot_text` 从该 slot 绑定班次正本填充，fact 核实状态随文案保留）。V20 两类拦截：a) 手写正本当前值（脆弱副本，改正本必漂移，地图标题亦从正文派生）；b) 班次号邻近时刻与正本无一相符（改正本漏改文案的矛盾残留）。普通时段（无班次号邻近，如「17:30 停运」）不受影响
- `slots[].user_ok`（v1.2 R5 游玩开始闸，V17 唯一实质规则）：当日**首个 type=spot**（游玩开始）早于 `play_start`（默认 09:30）时须该 slot 带 `user_ok:{"reason": "…"}`——即用户明确选择的早间玩法（日出/晨雾等）；制作侧不得自行补例外放行，未选择的早起玩法列 planb 可选。**起床/洗漱不入册**（R4 的 `day.wake` 强制字段作废，读到仅 WARN）；**早餐、交通按实际行程需要列出，可安排在游玩线之前**，不校验（R4「吃饭/交通都算首项安排」的扩大化管制作废）；接驳合理、不赶场属制作判断。R3 的 bool `early_ok` 同样废弃——读到仅 WARN，不作为放行依据
- `day` 连续编号（跳号=FAIL，承接 checklist v1.9 天数前置校验精神）
- `day_brief`（v1.20 新增，节奏短表组件）：当日接驳/停留/截止/余量逐段一表，渲染在今日速览后、动线图前。形态 `{head?, widths?, rows, note?, lead?}`（head/widths 缺省=四列「段/时间窗/方式与时长/边界与余量」）；`rows[]`=`{seg, from, to?, how, edge?, grp?, mobile_t?, hard?}`——**时刻单源**：`from`/`to` 用 slot 引用 `{"ref":"d2s3"}`（直取该 slot 时刻）或 `{"ref":"d2s3","+add":45}`（估抵=引用+正文时长推算，渲染带「约」；裸字符串时刻允许但失去单源联动）；`how`/`edge` 支持 `{tr:ID.applicability.字段}` 占位符（查业务正本填充，正本缺失渲染「【待核实】」fail-visible）。引用必须挂**本日** slots（悬空/跨日=FAIL，V23）。
  - `lead`（v1.20 三批新增）：短表导语一句话（全天主线+守时项提示），桌面/手机共用，渲染在短表上方。
  - `rows[].grp`（v1.20 三批新增）：体验段分组名（如「上午 · 进山与南天门」）——连续同值归入一个分组行（手机两列形态显示为段头；桌面表格不显示分组行）。
  - `rows[].mobile_t`（v1.20 三批新增）：**手机端弹性时间表述模板**，如 `"自然醒后 {from}"`、`"午餐后 {from}"`、`"{from} 前后"`——`{from}`/`{to}` 为单源时刻占位符（与桌面表格同一 cell 派生，改 slots 自动同步）。缺省=直排时间窗。**普通游玩段建议用弹性表述；班次/预约/运营截止等守时行用直排+`hard`**。
  - `rows[].hard`（v1.20 三批新增）：`true`=守时项（手机端时间列加粗）。只标真正影响行程的截止/班次/预约，不为突出重点把建议时刻包装成硬约束（11-05 口径：建议时刻与运营截止分开）。

## 5. assets 配图

`[{"id":"a001","file":"…","credit":"…","license":"…","pool_ref":"…"}]`（M2 渲染接入，schema 先占位）

### eat_structured（v1.20 四批补契，M8 景德镇册试错 3 轮的教训正本）

允许键（白名单，白名单外=V23 FAIL）：`eyebrow, h2, lead, groups, tail_title, tail_body, tail_cards, tail_footer`。**分组键名是 `groups` 不是 sections；尾部两小节是 `tail_title/tail_body` 不是 casual**。

`groups[]` 每项：`{title:str(必填), widths:[str], cols:[str], rows:[[str]]}`——**rows 是数组的数组**（每行=字符串数组，列数=cols 数）；组内主选行用 `<b>…</b>` 包店名，备选行不加粗。`tail_cards[]`=原生 HTML `<div class="tip">…</div>` 字符串。可填示例见 `template_trip_data.json`（【示例】行整行替换即可）。

### 四表契约（stay/ticket/drive/gift_structured，v1.20 四批补契）

允许键（白名单）：`eyebrow, h2, lead, table, tail_notes`。**顶层禁放 rows**（M8 册制作侧第一轮修错层级的残留，渲染器静默忽略=死数据，V23 已会报）。

`table`：`{widths:[str], cols:[str], rows:[[str]]}`——**rows 是数组的数组**；每行列数=cols 数。各表推荐列：住宿 `[晚, 说明]`；门票 `[项目, 价格, 预约方式, 关键时间]`；交通 `[段, 怎么走·怎么选, 兜底]`；特产 `[手信, 说明]`。行内可嵌 `<b>` 加粗（受信数据放行内联 HTML）。



骨架初始态（空容器）合法；**有值即按下述形态填**，形态错误在数据闸被 V23 一次报出（字段路径+期望类型）——不再生成后 KeyError 再读源码猜结构（M7 实测 D2/D3/D4 三类崩溃的正本文档）。

### prep_structured（出发前板块）

```json
{
  "cards": [
    {"card_attr": "id=\"prep-countdown\"",
     "eyebrow": "出发前倒计时",
     "lead_p": "只收「出发前要做的事」，按时间先后排",
     "items": [
       {"id": "ck1", "html": "<b>买票（现在就买）</b>：12306 购 XXX", "hot": true},
       {"id": "ck2", "html": "关注官方公众号：盯运营公告（无 hot 键=普通项）"}
     ],
     "tail_p": "以上为 YYYY-MM-DD 实查口径；出行日以官方为准（可为空串）"}
  ]
}
```

- `card_attr`：卡片 div 原生属性串（如 `id="prep-countdown"`，锚点/计数用）
- `items[]`：`{id: str, html: str, hot?: bool}`——`hot:true` 渲染高亮；缺 id/html=FAIL（V23）
- **装备清单卡（v1.20 候选十批起为标配第二卡）**：`eyebrow:"装备清单"`，items 只列**本趟特有**（按行程特性——阴雨/爬山/长步行才列，不堆通用项），通用项并入 `tail_p` 一行；模板已带示范卡（整卡替换内容）

**总览 leads 写法要求（v1.20 候选十批，对照成品实证补）**：`overview_structured.leads` 每条渲染为总览 lead 段——**lead[0] 讲清「这趟玩的是什么+逐日节奏」（画面感表述，非参数罗列），lead[1] 讲清「驻点在哪+地理逻辑（动线圆心/覆盖方式/行李搬动次数）」**；参数行（目的地/日期/人数/档位）由渲染器自动生成在其上方，无需手写。判据：读者只读总览页能答出「这趟玩的是什么 / 累不累 / 怎么住」三问（验收标准 #1）。

### tips_structured（提示板块）

```json
{"eyebrow": "提示", "h2": "真实场景 · 提前知道", "lead": "一句话导语",
 "tips": ["❌ 坑描述一句话", "📷 参数速查卡一句话"],
 "tail_cards": ["<div class=\"tip\" style=\"border-left:4px solid #e6a23c\"><p>📲 卡片正文（原生 HTML 片段）</p></div>"]}
```

- `tail_cards[]` 每项=**完整原生 HTML 字符串**（含 `<div`）；`{h4,p}` 对象形态渲染崩溃（join TypeError，M7 实测 D3）=FAIL（V23）

### boost_structured（可选板块）

```json
{"eyebrow": "可选 · 更从容", "h2": "可选 · 更从容", "lead": "自愿项目不进主线合计",
 "items": [
   {"html": "观日出（可选建议）：……"},
   {"html": "索道（80 元/人往返）：……", "mt10": true}
 ]}
```

- `items[]` 每项=`{html: str, mt10?: bool}`（`mt10:true`=与上一项留间距）；裸字符串数组渲染崩溃（M7 实测 D4）=FAIL（V23）

## 5c. map_spec 真底图导览图（v1.20 新增，tools/route_map.py 数据驱动）

导览图=通用渲染器（`route_map.py`）+`trip_data.json` 顶层 `map_spec` 数据——**换目的地填数据，不改工具**（替代每册手写地图脚本）。空缺=无图（合法），但**不静默**：maps 空时数据闸 WARN+route_map 显式声明「本册无真底图」，渲染走竖向示意兜底时交付说明必须声明示意稿口径（禁静默退回已否定样式）；坐标/占位值由 V26 把关（禁编造）。模板已带 `map_spec` 骨架（maps 空）——正常交付填 maps，坐标当次实查。

```json
"map_spec": {
  "clear_routes": true,
  "maps": {
    "d2": {"bbox": [112.66,27.21,112.76,27.31], "z": 13, "base": "d2_base.png",
            "target": {"day": 2}, "note1": "虚线=车行段…", "note2": "高德瓦片底图…",
            "points": [
              {"key": "zf", "lonlat": [112.6897,27.29722], "label": "祝融峰", "solid": true,
               "slot_refs": ["d2s7","d2s8"]},
              {"key": "ntm", "lonlat": [112.695,27.283], "label": "南天门", "solid": false, "slot_refs": ["d2s3"]}],
            "lines": [{"via": ["gk","ntm"], "dash": true, "width": 8}],
            "list": [{"place": "环保车进山", "ev": [
              {"t": "d2s3"}, {"lit": " 乘车（约 40—50 分钟盘山）→ 约 "},
              {"est": {"ref": "d2s3", "add": 45, "label": "车程中值"}}, {"lit": " 抵南天门片区"}]}]}}}
```

- `points[]`：`key` 供 lines 引用；`solid:false`=空心虚线示意点（图内自动带「（示意）」，与「未核实不落精确点」口径同规则）；`slot_refs`=该点位关联的 slot id（**悬空=FAIL**）。**标签位置不用手工调 `anchor`/`dx`/`dy`**——未显式指定的点由工具自动布标（按图内位置自动选边+标签碰撞避让），自动结果不理想时才显式指定（显式值照用，示例与常规填写一律不带这三个参数）
- `list[].ev` 事件句：`{"t":"d2s3"}` slot 引用 ／ `{"t":"tr003.applicability.dep_time"}` 业务正本引用（完整路径）／ `{"est":{"ref","add","label"}}` 推算（+分钟，渲染带「约」）／ `{"diff":{"est_ref","est_add","to"}}` 分钟差（余量句）／ `{"lit":"..."}` 字面。**一切时刻禁字面写**，否则审计 FAIL
- `target`：`{"figure":true}`=总览 figure_html；`{"day":N}`=days[N-1].svg_html
- 运行：`py tools/route_map.py <trip_data.json>`（底图瓦片拼接用包内 assets/basemap_tool.py，无本机外部依赖）

**渲染器内建四道硬闸**（2026-11-04 复核四项的机制化）：
1. **A1 单源审计**：产物文本反扫一切 HH:MM，未经 slot/正本引用或推算登记=FAIL 退出（不回写）——「读了数据≠渲染了该数据」的防线
2. **A2 挂点校验**：`points[].slot_refs` 与 ev 引用必须解析到本册真实 slot/正本，悬空=FAIL
3. **A3 出界断言**：标注超 viewBox=FAIL
4. **A4 示意口径**：`solid:false` 空心虚线点=图内明示「示意」，与实现同规则

**额外的底图像素闸**：生成时缺片、坏片或裁剪后整张纯色即停，不以背景色补洞，不回写地图数据。交付检查逐张解码 zoomable SVG 内嵌的 PNG；显式打开地图时，还要有总览及每天的底图。单张地理瓦片可能是纯色（如海面），不凭它单独拦截；此闸只拦明显失效，不代替点位、坐标、路线或来源核对。需要 Pillow 才能验真底图，无图不受影响。

**检查归属声明（routes 退役后）**：启用 map_spec 时建议 `clear_routes:true`（竖向流程图与真底图二选一，V15 空列表=ok）。此时路线正确性检查=①A2 挂点/引用机检 ②A1 时刻审计 ③**事件语义（时刻挂的地点/事件是否正确）仍须制作侧逐节点人工对照行程正文复核**——机检不覆盖语义，此边界如实声明，不宣称全自动

## 5d. image_options 图像选项（v1.20：无图/仅地图/仅照片/全开四组合）

顶层字段（可与 `map_spec` 平级）：

```json
"image_options": {"map": true, "photo": true}
```

- **制作前与用户确认两项独立选择**，记录进 trip_data 作为查询、生成与验收的同一依据；缺省（字段缺失）=双开，兼容存量数据零改动
- `map:false`：不做总览与每日导览图，不为绘图额外查坐标/下载底图/调标签；路线合理性、接驳时长与地点准确性照常核对，文字路线保留
- `photo:false`：不搜索/下载/核验图库授权/嵌入风景照片；不以插画、占位图、空图框或装饰封面补数；确有决策需要的证件/票种说明图另按内容需求处理
- **配置与成品矛盾=FAIL**：声明关闭的图像若出现在成品中（或声明开启却缺失），配置失真，检查器拦截——防"关了配置图还在"或"标记被改"
- 检查分流：关闭项在 checklist 记「不适用（配置声明）」，非偷跑 SKIP——理由必须带配置；开启项全部照常拦截
- 完整文字内容、表格、预算、手机导航与字号功能不随图像关闭降级——无图 HTML 路书仍是完整交付物

## 6. 校验器规则清单（validate_trip_data.py 必须实现，FAIL 输出规则号）

| 规则号 | 内容 |
|---|---|
| V01 | JSON 可解析+顶层必备键齐全 |
| V02 | ID 全局唯一（跨表禁重号） |
| V03 | 引用存在（days/expenses 里出现的所有 ref 均可解析，悬空=FAIL） |
| V04 | 引用类型正确（meal 槽位→meals 表；flight slot→flights；stay→stays；expenses.ref→六业务表之一） |
| V05 | inclusion 无循环（A 含于 B 且 B 含于 A=FAIL）；included_in 指向存在的 expense |
| V06 | 枚举合法：tier/unit/price_mode/pay_status/verify_status/category/slots.type/meals 键/ticket.reservation |
| V07 | 日期/时区/计价单位格式合法（date_window=YYYY-MM-DD；utc_offset=±HH:MM；fx.rate>0） |
| V08 | 净价+税模式必须带 tax_rate；区间价 amount_min≤amount_max |
| V09 | days.day 从 1 连续编号不跳号 |
| V10 | 预算试算可执行：所有主选明细币种在 meta.fx 有通路，折算求和成功；pending 项不计入但列入完整度披露 |
| V11 | 组件关联稳定（v1.1 细化）：`slots[].id` 存在、day 内唯一、格式 `d{day}s{n}` 且 **day 数字=所在天**；`cam[].scope` 枚举 `slot`(默认)/`day`——scope=slot 必须给合法 slot_ref（缺=FAIL，禁漏填隐式全天），scope=day 不得带 slot_ref；slot_ref 悬空/跨日=FAIL；`slot_t` 旧字段残留=WARN 提示迁移 |
| V12 | 机位归属启发式（WARN 级）：spot 名应在所绑 slot 文案中出现（全名或前 3 字，`cam_affinity_ok` 同函数供测试硬断言）——合法引用≠业务绑对，绑错时段由此闸提示人工 |
| V13 | 门票价格两源一致性（WARN 级）：`tickets.price_display` 与对应 `expenses.amount` 数字不符=数据债务提示；**门票表渲染已单源取 expenses**（改一处门票显示+预算同更新） |
| V14 | 日期对齐（FAIL 级）：`days[].date` 必须 = `date_window.start` 推算（start+day-1 天），总天数与窗口闭合——改窗口不同步每日日期=页面日期互相冲突 |
| V15 | routes 结构+语义闸（v1.2，FAIL 级）：节点≥2/mode 在定义表/禁遗留 edge_from/day 重复；语义层（提供 days 时）：routes[].day 须存在、slot_ref 须解析到该天、相邻可解析时刻禁倒退。由 `gen_route_svg.validate_routes` 同一函数把关 |
| V16 | 事实候选结构闸（v1.2，FAIL 级）：全树扫描带 candidates+status 的 fact dict——候选≥2 却标 confirmed/sources 不等长/状态非法/缺 checked_at 必拒（`fact.py validate_fact` 同一闸门） |
| V17 | 游玩开始闸（v1.2 R5 终版，FAIL 级）：默认 09:30—10:00 开始游玩（play_start 可配）；**唯一实质闸**=当日首个 spot 早于 play_start 须该 slot.user_ok{reason}（用户明确选择的早间玩法）；起床不入册（day.wake 作废仅 WARN）、早餐/交通按需安排可在此前不校验、bool early_ok 废弃不放行 |
| V18 | 费用关联三态闸（v1.2 R3，FAIL 级）：业务记录（六表全类型）必须 a) 被 expenses 计费 b) `billing.included_in` 指向真实落点（expense 或已计费业务）c) `billing.optional+reason` 显式排除——无 ref 无 billing=漏账必拦；stays/meals 不豁免 |
| V20 | 时刻单源引用闸（v1.2 R9 扩展，FAIL 级）：①slot.t 引用形态强制（同 R8）②**班次时刻禁手写正文**（R9）——slot.text 手写正本当前值=FAIL（应改 {dep}/{arr} 占位符）；班次号邻近时刻与正本无一相符=FAIL（改正本漏改文案的矛盾残留）；配套 drive 表 `_row_refs` 渲染单源覆盖 |
| V19 | 跨日航班排天闸（v1.2 R7，FAIL 级，出境语义①）：同 flight ref 复现于到达日（写法约定）时——到达日=紧邻次日、到达 slot 为当日最早、起飞后无非 note 安排、出发当夜 stay 空；crosses_days=true 必须排到达 slot；≥22:00 起飞未复现未声明=WARN 红眼嫌疑 |
| V21 | 跨时区时长自洽闸（v1.2 R9 重写，FAIL 级，出境语义②）：**完整当地日期时间核对**——expected_arr = dep_date+dep_time+duration_min+时差，与 arr_date+arr_time 差 ≤10min（时长多填一天必拦，钟面取模旧法已废）；**输入完备强制**——flights 表非空时缺 dep/arr_time、duration_min、日期、航段时区任一=「未检」FAIL 阻断验收（有航班缺输入≠不适用，不适用仅限无航班） |
| V22 | 门票日期绑定闸（v1.2 R8 重写，FAIL 级，出境语义③）：绑定日经 `_resolve_date` 解析（YYYY-MM-DD 直用；MM-DD 结合窗口定年——**支持跨年窗口**，统一换年份的旧法已废）须落入窗口，且与实际使用日一致（绑错日=当天进不了园）；未绑定不拦 |
| V23 | 结构化字段形态预检（v1.20 新增，FAIL 级）：`prep.cards[]` 须含 card_attr/eyebrow/lead_p(str) 与非空 items[{id,html,hot?}]；`tips.tail_cards[]` 每项须含 `<div` 的原生 HTML 字符串（{h4,p} 形态拒）；`boost.items[]` 每项须 {html,mt10?} dict（裸字符串拒）；`day_brief` head/widths 等长、rows[].seg 必填、from/to 的 slot ref 必须挂本日。空容器合法；逐条聚合一次报出全部路径 |
| V24 | weather 形态闸（v1.20 候选九批，FAIL 级）：`overview_structured.weather` 每项须 {d,w,t} 三键非空字符串对象；字符串数组渲染 TypeError（实证案）在生成前一次报出；空数组=缺按天天气格（家族基准件） |
| V25 | 每日三餐覆盖闸（v1.20 候选九批，FAIL 级）：每天 slots（剥标签前 18 字窗口，与成品闸同口径）须覆盖早/午/晚餐段词（英文 Breakfast、Lunch、Dinner 或 Supper）——缺哪餐报哪天，修=补 type=meal 的 slot 绑 meals 表 ref（补数据，不是拿字面词凑闸） |
| V26 | 真底图导览数据闸（v1.20 候选九批）：map_spec.maps 非空时 bbox（4 数值 min<max）/z（3—18 整数）/points[].lonlat（两个实查数值，0/null 占位=未实查）逐项校验，占位坐标=FAIL（禁编造）；map_spec 缺失或 maps 空=合法但显式 WARN（渲染走竖向示意兜底，交付说明须声明示意稿口径——禁静默退回已否定样式） |
| V27 | 图像选项闸（v1.20）：image_options 存在时必须为 {map:bool,photo:bool}（缺键=bool 缺省按双开、非 bool 值=FAIL）；**map:false 与 map_spec.maps 非空矛盾=FAIL（声明关图却带图数据）**；photo:false 时 assets 表非空=FAIL（声明关照片却带配图资产）；缺省字段=双开（存量兼容） |
| V33 | 检查语言值和已登记的同一时区交通衔接。旧数据中同一交通记录有成对的同日出发和到达引用时，也核对先后。未登记的时间余量需另外核实。 |
