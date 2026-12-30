# 路书生产实测（P0 性能采证）

本指南适用于公用版 v1.24。**不修改 SKILL.md 的质量门闸和实时核验纪律，不改变用户确认的地图/照片选项。** 以下计时仅测观察到的墙钟时间，不能替代事实来源或交付证据。需 Python 3.10+；地图 Pillow，视觉仍按原版 Playwright + Edge 配置。

## 1. 一册一个目录：从首次需求开始

在独立本地工作区，首次接任务时（提出需求澄清之前）执行。用不存在的新目录；同一册跨会话继续用同一个目录。Windows 用 `py`，macOS/Linux 替换为 `python3`。

```powershell
py tools/workflow_perf.py begin perf-runs/R001 --label "实际目的地+日期+版本"
# requirements 阶段：原阶段 0 需求确认；若需等待答复：
py tools/workflow_perf.py stage perf-runs/R001 wait --note "需求确认待回复"
# 回复到达后立即切回 requirements（不要把等待归入计算）
py tools/workflow_perf.py stage perf-runs/R001 requirements
# 仅使用用户实际确认的两项开关；以下 on/on 是示例
py tools/workflow_perf.py options perf-runs/R001 --map on --photo on
py tools/workflow_perf.py stage perf-runs/R001 research
# 联网实查、记录事实来源/时点。一次事实多处使用，但当次实时核验不省。
py tools/workflow_perf.py stage perf-runs/R001 fill_outline
# fill schema 数据 -> 原 pipeline outline -> 修复必要问题 -> 确认结构
py tools/pipeline.py outline pkg_work/trip_data.json
# outline 过后才准备图像（只进已开启的阶段）
py tools/workflow_perf.py stage perf-runs/R001 map_prepare
# 实查坐标/bbox/map_spec，预检缓存文件和瓦片数量（只读，无联网）
py tools/map_preflight.py pkg_work/trip_data.json
py tools/workflow_perf.py stage perf-runs/R001 photo_prepare
# 实际搜图/下载/授权/主体亲验/嵌入，保留原 manifest
py tools/workflow_perf.py stage perf-runs/R001 mechanical
py tools/workflow_perf.py pipeline perf-runs/R001 pkg_work/trip_data.json
# 原 full --visual，复制输入到独立尝试目录；返回 3 = 有未执行检查，非验收
py tools/workflow_perf.py stage perf-runs/R001 human_qa
# 按 SKILL.md 完成原人工证据卡，使用 attempt 下实际产物
# 若有问题：
py tools/workflow_perf.py stage perf-runs/R001 rework --note "记录规则号及应该修哪"
# 只改失败项涉及的事实/数据，并复核所有落位
py tools/workflow_perf.py stage perf-runs/R001 mechanical
py tools/workflow_perf.py pipeline perf-runs/R001 pkg_work/trip_data.json
py tools/workflow_perf.py stage perf-runs/R001 human_qa
# 复核真正完成才闭合记录；completed 只表示计时完结，非验收结论
py tools/workflow_perf.py finish perf-runs/R001 --outcome completed --note "引用人工证据卡路径"
```

若地图关，不进入 map_prepare；照片关，不进入 photo_prepare。工具明确标 N/A，**不空跑打点假装 0 秒**。图像选项变更另开新的测量会话，不混合口径。输入应使用正式 trip_data.json（内嵌图像，map_spec 合规）；`pipeline` 不会修改这个源文件，复制到 `attempts/001/input/trip.json` 后才让 route_map 回写。生成成品位于 `attempts/001/book.html`，原始素材/manifest 与实查文档仍应按原工作流保管，销售交付前照常复核。需要换点/慢行强制检查时，wrapper 增加 `--require-change` / `--require-slow-walk`。

- 未成功、提前终止：用 `finish --outcome failed` 或 `aborted`，不能假填完成。
- `workflow_perf.py report perf-runs/R001` 随时重建报告。未闭合活跃阶段不计；完成要求各适用阶段均记录且至少一次 pipeline 尝试。生产模式还要求最近一次机械检查成功且没有未经验证的跳过项。
- 工具对每册只允许一个顶层活动阶段；可以并行做独立查询，但不要为并行任务另开重叠顶层计时。选择主要工作阶段，无法归类时记录 other/备注并保持独立任务日志；总墙钟不得将并行子任务相加。
- 渲染尝试的内部子阶段时间是嵌套信息，不与顶层 `mechanical` 重复加总。记录墙钟包括实际工具/模型处理及间隙。
- 命令互斥；一个长流水线执行时不要在同一 run 切段。若进程异常中止、残存锁，先核实原 PID 已结束并保留原证据，不自动删除锁或补造时长，另建测量目录。若时钟明显跳变或跨重启导致不一致，工具拒绝估算，以未完成记录保留。
- `--profile diagnostic` 用于明确的虚构示范/烟测；production 拒绝带 demo 标记的输入。不可将 diagnostic 结果当成真实出游性能。

## 2. 真实调用计数（可选，不得估算）

在当前阶段根据可查日志，记录**新增量**而非累计数重复填：

```powershell
# 仅示例：下列数值必须用实际调用日志替换，未知不执行
py tools/workflow_perf.py count perf-runs/R001 queries 1 --evidence "实际工具日志/记录编号"
```

支持 queries、duplicate_queries、download_retries、input_tokens、output_tokens、rework_rounds；证据字段必填。没有可验证计数时留 null，不把未知当作 0。统计的是已记录增量，不保证穷尽所有模型调用；不能自动读取 Claude Code 专有 token 统计。实查和人工动作仍需要执行者在实际边界调用 stage。

## 3. 看数据选择优化对象

输出 `workflow-report.json` / `workflow-report.md` 包括：端到端墙钟、等待/非等待时间、各阶段累计、非等待前三、真实计数、闭合状态、每次 pipeline 耗时及 checklist FAIL/WARN/SKIP、输入和程序文件校验值（以实际报告字段为准） 与尝试日志。原 `pipeline full --visual` 质量标准不变；返回 0 仅机械检查没有未执行项，WARN 仍需人工复核，人工证据卡必须齐。返回 3 是诊断（有真实 SKIP），1 为失败，2 为工具输入/状态错误。

以同版本同一真实路书的四组合基准补足机械链对照：

```powershell
py tools/benchmark_pipeline.py --input pkg_work/trip_data.json --out perf-runs/matrix-real-cold --repeats 3 --label "真实已核查双开，冷缓存"
py tools/benchmark_pipeline.py --input pkg_work/trip_data.json --out perf-runs/matrix-real-warm --cache-seed path/to/verified-cache-snapshot --repeats 3 --label "真实已核查双开，暖缓存"
```

仅使用已实查双开且配图完整的输入。冷/暖两组分开、质量配置一致。矩阵仅测准备完毕后的机械链；前置耗时需上面的独立流程采集。同一真实路书的四种生产工作流（从需求到交付）应另外运行四个目录并确认各组选项，不能把照片预先嵌入的计时冒充搜图耗时。

## 4. 地图预检

```powershell
py tools/map_preflight.py pkg_work/trip_data.json
py tools/map_preflight.py pkg_work/trip_data.json --cache path/to/verified-cache
```

与 `assets/basemap_tool.py stitch` 共用精确 bbox/z/外扩 60px 算法；计算每图拼接尺寸、瓦片访问数、唯一瓦片数、重复访问数、已存在和缺失的文件数量。另列有效和损坏缓存。超过 25 万次访问时预检提前停止，防止异常范围耗尽资源。坏缓存保留供复核。实际尝试联网、重试及响应读完次数来自拼图程序输出，预检不能预测这些数值。不联网，不生成图、不修改现有缓存或输入。文件存在**不等于**合法来源/像素有效，不等于实际命中、网络请求次数或耗时，现有底图像素闸照常。在真实地图特别大时先检查 bbox/z 是否贴合实际行程，不能缩图去掉事实覆盖或降低图像验收。

## 5. 不做无证据的加速

先拿真实 workflow-report.json，看最高累计耗时三个阶段；若研究占主导再减少重复事实查询/结构转换，若地图占主导再评估依法合规的缓存、请求复用和并发保守方案，若返工占主导再按规则局部修复。不要跳过实时事实核验、使用不实底图、减少照片主体/授权检查、跳过视觉或人工质量条款。以相同输入、相同配置和质量标准的 A/B 验证实际收益。

## 6. 并行和首交怎么记

保留原命令、独占主阶段和图像选项。地图与照片的四种组合仍分册计时。以下是 `workflow_perf.py` 的新增子命令，沿用同一测量目录。

| 操作 | 参数 | 用法 |
|---|---|---|
| 开始并行任务 | `parallel-start 目录 任务名 阶段` | 任务名在本册内唯一。阶段沿用原名称，例如 `research` 表示实查，`wait` 表示等待。 |
| 结束并行任务 | `parallel-end 目录 任务名` | 按实际结束顺序打点。主阶段切换不关闭并行任务。 |
| 记录首次交付 | `first-delivery 目录 [--note 备注]` | 首次实际交付时可记一次，只记录本机时间，不发送文件。主阶段在此切段后继续。 |

### 读数

- 主阶段表和前三名保留主线原始时长。并行任务见报告的 `parallel`，不替代必经主阶段。主线和并行中的非等待区间合并后计入 `non_wait_closed_seconds`。等待与工作重叠的秒数见 `wait_work_overlap_seconds`，剩余纯等待见 `wait_seconds`。从未记录等待时保留空值。流水线耗时已包含在机械阶段内。
- 运行中只统计至最近闭合的主阶段边界。在该边界仍进行的并行任务按边界截取。任务可重叠，写入同一测量目录的命令仍须逐条执行，流水线运行期间不接受其他打点。
- 首交前先结束所有并行任务。报告的 `first_delivery` 保存首次交付时刻、开工至首交的秒数、计数及尝试次数。后续需要修改时切入 `rework`。首交后的全部闭合时间见 `post_delivery.seconds`，其中明确标记的返工时间见 `post_delivery.rework_seconds`，复检、等待等仍按实际阶段记录。没有首交打点时两个分账对象都为 `null`，完结时间不能代填。查询和模型用量只记录有凭据的增量，未观测值为 `null`。
- 生产模式的首交打点和完成都要求必经主阶段齐全、并行任务结束、最后一次流水线成功、已请求视觉检查且无未核验跳过项。按配置明确不适用的图像项单列。诊断模式保留跳过记录，不能替代生产验收。时钟异常不补估，计时结束不代表人工证据卡通过。

### 算术复核

独立测试 `tools/test_perf_intervals.py` 使用模拟时钟。主线等待 25 分钟，甲在第 0 至 20 分钟工作，乙在第 5 至 15 分钟工作，另有一段并行等待。合并后工作 20 分钟，纯等待 5 分钟。该样例只验证记账方法，不能据此推算整册制作速度。

## 7. 旧计时命令

旧的 start、end、stage、list、report 仍可用。最后一次阶段切换用 timer.py finish 结束，下一册重新开始。在技能根目录或 tools 目录运行时继续使用 tools 下的记录，其他工作目录使用当地 .roadbook-timer。list 和 report 查看所在目录历史。续写时会保留历史内容。末条记录缺换行时，工具先补一个换行，再追加新记录。读到残缺行会提示并跳过该行，其余记录仍可查看。

交付摘要只列本次生成及已关联该源文件和成品路径的当前阶段。旧 stage 入口只适合单册串行。多册同时制作请使用独立目录和 workflow_perf.py。每次调用的输出文件应不同，避免成品互相覆盖。交付摘要的实际经过包括子进程间隙，各环节之和用于对比，两者不能重复相加。

## 8. 一批资料如何分工，改稿后先看哪里

实查阶段已有部分行程数据时，按业务编号列出每一笔会影响的每日卡、门票表、交通表和预算。可以只做索引，也可以同时传入本批待查问题。

```text
py tools/workflow_perf.py research-plan perf-runs/R001 pkg_work/trip_data.json
py tools/workflow_perf.py research-plan perf-runs/R001 pkg_work/trip_data.json --requests pkg_work/requests.json
```

`requests.json` 示例（仅演示字段，日期与内容须按实际行程填写）。

```json
[
  {"query":"游客中心地址","source":"景区官网","visit_date":"2031-06-02","travellers":"两名成人","product":"常规门票","kind":"address","stable":true}
]
```

- 读取本次目录里的 `research-plan.md` 分工，原始请求序号和输入校验值保存在 `research-plan.json`。同店不同餐分别保留。正文里没有编号的内容还须人工查找。重跑会更新该目录的清单。
- 只对**同批次、全部字段相同**的稳定地址、票种规则或设施请求（`address`、`ticket_terms`、`facility`）合并分工。须明确填写 `stable: true` 和上例各字段。出发日不明、出发前七天内、来源冲突（填 `conflict: true`）、实时余票、实际营业状态、天气和价格都单独查。不同来源应各留一条。
- 清单不会访问网页或沿用历史答案。复用事实须在同一会话、同日期、同票种、同人群下有当次已核验的来源和时戳，跨会话、超过 24 小时或条件变化须重查。分组数不得填入实际查询计数。

**同一册内的证据复用**。计时开始后给本次核查起一个唯一代号。对有业务编号的稳定项，在上例中增加 `ref`（例如本册实际存在的 `t001`），把 `source` 写成实际查阅的原文完整网址。以下两步使用同一计时目录和代号。

```text
py tools/workflow_perf.py research-plan perf-runs/R001 pkg_work/trip_data.json --requests pkg_work/requests.json --session run01
py tools/workflow_perf.py research-plan perf-runs/R001 pkg_work/trip_data.json --requests pkg_work/requests.json --session run01 --verified pkg_work/verified.json
```

第一步从 `jobs` 取待查项。人工核实原文并保存单独的 JSON 数组，每条包含 `key`（第一步返回的值）、`url`（同一原文网址）、`finding`（原文支持的具体结论）、`checked_at`（带时区的实际核查时间）、`confirmed`（确认属实才填 true）和 `conflict`（存在冲突填 true）。没有凭据就不填。第二步只对 `pending` 中的原列表序号继续查（从 1 开始），`reuse` 项仍要复看来源和适用范围。有冲突的同一项须在请求中也标明。重复凭据、超时、核查条件改变或缺少有效编号都不复用。工具只整理证据，不会访问网页、判断原文真伪或修改行程。

**交互验收**。地图生成后使用现有 SVG 和内嵌底图，点击地图或放大按钮可查看，关闭会把同一张图放回。不要再写一套全屏图。`--visual` 用四种屏宽实测字号、导览图放大缩小、关闭还原和手机目录。静态检查单独核对英文界面、照片署名及侧栏和页脚的声明。`meta.checked_at_label` 建议用 `YYYY-MM-DD`，也接受真实英文月份日期。未核查留空，演示册标明 `meta.demo`。这些检查不能替代逐张验图和事实核查。

- 改动行程先保留上一份确认数据，在 `mechanical` 阶段运行下例。`--previous` 用于对照改稿前数据，仍按实际需求另加 `--require-change` 等原有检查参数。

```text
py tools/workflow_perf.py pipeline perf-runs/R001 pkg_work/revised.json --previous pkg_work/trip_data.json
```

每轮有独立目录 `attempts/序号/`。打开合格稿的 `review.md`，从变化的章节和时段、金额起查，再核实相关事实、导览图、每张照片、预算和交付证据。对照基准是同册最近一次通过机械检查且文件校验值仍一致的网页。基准无效时逐章复核。人工指定的改前数据和上述网页可能来自不同轮次，分别核对两者。网页对比只提示阅读顺序，不能替代数据联动检查或终审。

计时模式会对已有明确错误的草稿提前报错，修正后重跑。合格稿仍检查四种屏宽并滚动到底验图，`review/390.png` 和 `review/1280.png` 仅为首页截图。计时目录含输入副本和检查记录，只在制作端保留。
