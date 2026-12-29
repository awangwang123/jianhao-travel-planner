# 用工具制作旅行路书

[返回首页](README.md) · [第一次使用](TUTORIAL.md) · [字段说明](schema.md) · [查证方法](sources_playbook.md)

先按[首次生成](TUTORIAL.md#从下载包生成第一本路书)运行云溪镇示范，用浏览器打开生成的文件，核对目录、六张插画和两人主方案合计 2,050 元。

按人计费时，数量填每个人实际发生的次数。两人各坐一趟车，数量填 1。每人实际乘坐两次，数量填 2，名称注明「每人×2」。遇到 V29 先检查计费次数，V32 则核对换景点后的旧信息。

## 五步流程

以下为 Windows 示例。进入含 `SKILL.md` 的目录，按步骤执行，在第 2 步填完自己的数据再运行试算。请按实际行程替换目的地和出发日期。每次新建行程用独立目录，保留原件。macOS 或 Linux 可将 `py -3` 换成 `python3`。

地图和照片可分别关闭。需要真实底图或下载图像时，按需准备 Pillow 和可访问的图源。浏览器视觉检查需要 Playwright 与浏览器环境。检查跳过时，交付前请按原因补查。

英文版在第 1 步末尾加 `--lang en`，或将已有数据的 `meta.lang` 设为 `"en"` 再生成。正文、表头和费用说明需要自己填写英文。保留中文地名方便问路。检查时打开手机 Menu，确认预算标题 Budget 和人均、总计的单位。机位引用时段即可，跨段接驳按 [数据说明](schema.md) 填写。

只想先看英文效果，可直接运行 `py -3 tools/pipeline.py full fixtures/demo/demo_en.json willow.html`，再用浏览器打开 `willow.html`。虚构两日行程，两人合计 580 元，人均 290 元，地图和照片均关闭。

```powershell
# 1. 建数据骨架：生成可直接填写的 trip_data.json（以下日期仅为示例，请替换为实际出发日）
py -3 tools/pipeline.py new 我的目的地 --days 3 --start 2027-05-14

# 2. 填数据（按 schema.md「字段速查」；实查规则见 sources_playbook.md）
#    ★ 填完先跑简表，过了再配图扩写——路线/费用/节奏问题在这一步暴露最便宜
py -3 tools/pipeline.py outline pkg_work/trip_data.json
#
#    填写速记
#    · verify_status 三值 = verified / estimated / pending（没有 unverified）
#    · 全 CNY 册 meta.fx 整表可省略（按 1:1）；含外币才必填
#    · 四表(stay/ticket/drive/gift)行=数组的数组、只放 table.rows（顶层 rows 是死数据，V23 拦）
#    · 美食分组键=groups（不是 sections）；模板里没有的键不要自创，模板示例行整行替换即可
#    · weather 已带合法示例（{d,w,t} 三键对象数组）——逐条替换内容，禁改成字符串数组（V24 拦）
#    · map_spec.maps 为空=新册默认——要真底图导览图按 schema §5c 填 maps（坐标当次实查禁编造，
#      0/null 占位 V26 必拦）；不填则成品无真底图（V26 WARN 提醒），交付说明须声明示意稿口径
#    · 每天三餐=type=meal 的 slot 各绑 meals 表 ref（V25 缺哪餐报哪天）；早餐含房费用
#      billing.included_in 示范（模板 m001）
#    · 总览导语：overview_structured.leads 两条——lead[0]=这趟玩什么+逐日节奏
#      （画面感表述），lead[1]=驻点+地理逻辑（动线圆心/行李搬动次数）；参数行渲染器自动出
#    · 市内接驳 slot（type=transport 无 ref）渲染自动紧凑化，班次（有 ref）保持醒目——
#      填写时把接驳写短（几点/什么方式/多久），玩法细节放进对应游玩 slot
#    · map_spec 标签不用手工调 anchor/dx/dy——工具自动布标+避让；只有自动结果不理想才显式指定

# 2.5 图像选项（制作前先确定，填入数据顶层）
#    image_options: {"map": true, "photo": true}  ← 缺省=双开
#    · map:false：跳过 map_spec 填写与地图生成步；photo:false：跳过配图全程
#    · 关闭项相关检查记「不适用（配置声明）」；无图 HTML 仍是完整交付物
#    · 声明与成品矛盾（关了图却检出图）=FAIL

# 3. 配图（photo:true 时执行；无 API key 用 Commons）
py -3 tools/fetch_images.py search "洛阳 龙门石窟" --limit 5
py -3 tools/fetch_images.py fetch "File:替换为上一步选中的文件名.jpg" --note "图注文字"
#    下载→逐张亲验→回填只走 embed 入口（写 plan.json 后一条命令；只动 photos_html 字段，
#    写前自动留底+写后断言其余数据零变化）：
py -3 tools/fetch_images.py embed pkg_work/trip_data.json --plan plan.json
#    ⚠️ 禁手写脚本整份读写 trip_data 回填配图——避免旧内容覆盖已改好的行程。

# 4. 出成品（全链：数据闸→生成→导览图→成品检查含视觉）
py -3 tools/pipeline.py full pkg_work/trip_data.json 成品.html --visual

# 5. 交付：查看检查结果，说明待核项与跳过项。使用图片时核实来源与署名
#    full 成功后自动生成「成品.html.交付摘要.md」（环节耗时/成品闸结果/产物清单/本次计时）——
#    独立整册计时见 PERFORMANCE.md，请从需求确认开始。
#    报告口径：FAIL 条数、错误类型数、问题数是三种计数，分开列不混用（不作趋势结论的单一依据）。
```

## 并行查证

班次、票务、住宿、用餐和天气可以分别查。查不到可靠信息时，注明估算或待核和下一步怎么查。参见[信息查证指南](sources_playbook.md)。

## 计时

只生成成品时，查看 HTML 旁的交付摘要，里面列出本次各环节耗时。需要统计整册制作、实查、等待与返工时，从第一次需求确认起按[整册计时说明](PERFORMANCE.md)创建独立目录。通过计时工具调用完整流程即可，无需重复生成。

## 交付前再看一遍

按旅客的视角走一遍行程。检查出发和到站时间、行李寄取、排队与返程余量，核对来源、预算口径、图片主体和图注。最后在手机和电脑上各打开一次。

## 使用自己的照片或下载的图片

只在照片开启时操作。安装 Pillow，先看原图与资料页，逐张核对拍摄对象、署名、许可和修改说明。按天在 `plan.json` 填 2 或 4 张不同照片。下载项用工具保存的实际文件名，本地照片填真实作者和使用依据。

```json
{"1":[
  {"file":"替换为下载的文件名.jpg","cap":"核实画面后填写图注"},
  {"file":"自己的照片.jpg","cap":"图注","artist":"真实署名","license":"本人拍摄"}
]}
```

本地第三方图片如有要求请填来源 `source`、来源网址 `source_url`、许可网址 `license_url`、修改说明 `changes`，并核实能否使用。下载目录应保留 `manifest.json`。有记录的图片内容变更要重新核对，禁止沿用错误署名。照片关闭的示例不能直接回填。回填后核对页脚与实际来源，再运行生成和检查。
