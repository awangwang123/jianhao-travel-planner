# 第一次做旅行路书

[返回首页](README.md) · [直接用生成工具](QUICKSTART.md) · [提交问题](https://github.com/awangwang123/jianhao-travel-planner/issues)

**只想看看成品？** 在 GitHub 上点[云溪镇三日互动路书](preview/yunxi-3days.html)，从文件页下载 `yunxi-3days.html`，用浏览器打开下载的文件。已有完整仓库可直接打开 `preview` 里的同名文件，无需安装。

手机点右上角「目录」，电脑用左侧导航。先选「第 2 天」看漂流遇雨怎么办，再回「总览」勾选出发清单，最后到「预算」看看哪些花费另计。

## 从下载包生成第一本路书

用一份虚构行程试装。生成后，用下方的天数、图片和预算核对结果。准备好 Python 3 和安装文件后，生成示范无需联网、AI 账号或地图服务。已有完整仓库时，跳过下载和安装，在仓库根目录只运行对应代码块的最后一条。

1. 打开[正式发布页](https://github.com/awangwang123/jianhao-travel-planner/releases/latest)。把同一版本的技能压缩包、安装脚本 <code>setup_pack.py</code> 和校验文件 <code>SHA256SUMS.txt</code> 下载到一个新建的空文件夹。请选发布者提供的附件，跳过自动生成的源码包。
2. 准备 Python 3，在这个文件夹打开终端。下面以 v1.23 为例，把压缩包文件名换成下载的实际名称，再从校验文件中找到该压缩包同一行的 64 位校验值，替换命令中引号里的提示文字。
3. 选择系统，逐条执行。若遇到错误，请立即停下。校验不符就重新核对附件，目标目录已存在就换空目录，保留旧文件和旧路书。

<details>
<summary>展开安装和生成步骤（Windows）</summary>

```powershell
py -3 setup_pack.py "jianhao-travel-planner_v1.23.zip" --sha256 "替换为压缩包校验值" --work "jianhao-travel-planner"
Set-Location -LiteralPath "jianhao-travel-planner"
py -3 tools/pipeline.py full fixtures/demo/demo_full.json my-demo.html
```

</details>

<details>
<summary>展开安装和生成步骤（macOS / Linux）</summary>

```bash
python3 setup_pack.py "jianhao-travel-planner_v1.23.zip" --sha256 "替换为压缩包校验值" --work "jianhao-travel-planner"
cd "jianhao-travel-planner"
python3 tools/pipeline.py full fixtures/demo/demo_full.json my-demo.html
```

以上写法供参考，首装实测环境为 Windows。

</details>

**怎样算试装成功？** 在运行生成命令的文件夹里用浏览器打开 <code>my-demo.html</code>。应有三天行程、六张示意插画、两位成人主方案合计 2,050 元、人均 1,025 元。市内接驳、码头寄存和自选消费另计。示范关闭地图，相关检查跳过。车次、地名和费用均为演示数据。旧册要用新版手机导航，需重新生成。

## 把完整文件夹交给助手

在 `jianhao-travel-planner` 目录里能看到 `SKILL.md`、`assets` 和 `tools`。请保留这三者的相对位置。

- **使用 Claude Code**　可把整个文件夹放入 `~/.claude/skills/`。如果已有同名目录，先备份或另选空项目，在项目的 `.claude/skills/` 下使用。
- **使用其他助手**　把整个文件夹放进助手可读的工作目录，确认能读写文件、运行 Python。查真实车次和票务还需要联网能力。
- **只有聊天功能**　可以先请它帮你比较路线、列出待查事项。最终文件需在能运行工具的电脑或助手环境中生成。

技能按 [MIT 许可](LICENSE)开放。AI 服务、网络和所选图源可能有各自的使用条件。

## 第一次怎么说

> 请读取文件夹里的 SKILL.md，按其中的步骤做旅行路书。先确认我给出的出发城市、日期、同行人和预算，有影响安排的缺项再集中问我。地图和每日照片分别确认。请告诉我还要查哪些票、预算包含什么，最后生成能离线打开的 HTML 文件并附上检查结果。

再写上出发地、目的地、日期、人数、预算和偏好。目的地未定时，可先请助手比较两三个选择。已提供的项目无需重问。

## 调整图片选项

- **两项都关**　仍有文字行程、拍照位置建议、目录和预算。
- **只开导览图**　方便看景点之间的位置。**只开每日照片**　适合先看景色。也可以两项都开。
- 请在制作前确定。要切换已生成的路书，先另存数据副本，按[数据填写说明](schema.md)调整选项、清理已关闭的素材字段或补齐新素材，再重新生成。

下载真实底图和在线照片需要网络及可用图源，图像处理可能用到 Pillow。自动浏览器检查需要 Playwright 和浏览器，详见[工具说明](QUICKSTART.md)。

## 怎么判断路书能不能用

1. **走一遍时间线。** 从出门到回家，算上去车站、安检、行李寄取、景点预约、吃饭和返程接驳。
2. **看懂钱算给谁。** 核对人数、单价、次数和合计。询问哪些已计入，哪些待确认，哪些只在选备选方案时发生。
3. **查关键事实。** 标出车票、门票、营业时间和价格的来源。出发前用自己的订单、场馆通知和天气预报复核。
4. **试一次断网。** 把 HTML 文件存到手机本地，用浏览器打开，检查目录、行程、预算和需要的图片。外部链接仍需网络。

## 卡住时

| 看到的情况 | 先做什么 |
| --- | --- |
| 提示缺少基准骨架 | 核对完整文件夹和中文文件名，回到[安装步骤](#从下载包生成第一本路书)重新检查 |
| 文件只能预览，点目录没反应 | 先保存到本机，再用浏览器打开，避开聊天软件的文件预览 |
| 出现 `FAIL` | 查看失败项的字段和原因，修正后重新生成，不要手改 HTML 藏掉提示 |
| 出现 `WARN` 或 `SKIP` | 逐条看原因，区分需人工确认、已关闭的可选项和缺少工具的未检查项 |
| 只有聊天文字，没有网页文件 | 确认助手能写入本地文件并运行 Python，或改走[工具说明](QUICKSTART.md) |

分享前先移除身份信息、联系方式、订单号和私人地址。需要帮助时，请在[问题区](https://github.com/awangwang123/jianhao-travel-planner/issues)说明版本、系统、做到哪一步以及脱敏后的报错，避免上传整套私人行程。
