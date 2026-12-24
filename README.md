<div align="center">

# 见好 · 旅行路书

**让 AI 把每天去哪、怎么走、要预约什么、花多少钱，整理成一份手机能离线查看的路书。**

[看成品](#先看成品) · [下载稳定版](https://github.com/awangwang123/jianhao-travel-planner/releases/latest) · [第一次使用](TUTORIAL.md) · [给 AI 的需求示例](#让-ai-做自己的路书) · [English](README.en.md)

</div>

## 先看成品

<p align="center">
  <a href="preview/demo-desktop.png"><img src="preview/demo-desktop.png" width="73%" alt="云溪镇三日示范，电脑左侧按天查看行程"></a>
  <a href="preview/demo-mobile.png"><img src="preview/demo-mobile.png" width="22%" alt="手机首页有按天直达按钮，右上角目录可查预算"></a>
</p>

[放大手机画面](preview/demo-mobile.png) · [放大电脑画面](preview/demo-desktop.png) · [离线生成这份示范](#从下载包生成第一本路书)

试试点「第 2 天」，再打开右上角「目录」找「预算」。云溪镇是虚构的三日行程，价格和插画仅供演示。已有路书需要重新生成，才能使用新版手机导航。

## 让 AI 做自己的路书

把技能文件夹交给能联网、读写文件并运行 Python 的 AI 助手。装好后，可以把下面这段话里的日期、人数和预算换成自己的。

> 我和朋友两人从武汉出发，去南昌玩三天两晚。每人预算 1,500 元，含往返高铁和住宿。日期是【填出发和返回日期】。想逛老街、吃赣菜、看江景，上午九点半以后开始逛。需要导览图，不用风景照片。请标出哪些需要预约、哪段最赶、下雨怎么换，查不到的票价写明是估算。最后给我一份手机能打开的 HTML 文件。

如果还没想好目的地，也可以先说出发城市、日期和同行人，请助手比较两三个选择，再决定做哪一份路书。

| 出行时想知道什么 | 翻到哪里 |
| --- | --- |
| 今天先去哪，怎么坐车，来不来得及 | 每日行程、交通衔接和备选安排 |
| 哪些票要提前订，住哪里少折返 | 门票预约和住宿建议 |
| 到了点什么，有哪些顺路的店 | 按天整理的美食清单和人均参考 |
| 预算含不含大交通，哪些费用另付 | 总预算、逐项明细和待核费用 |

**导览图和每日风景照片分开选。** 出门查时间可以两项都关，景点分散时可以只开地图，想分享照片也可以只开照片或两项都开。关闭图片仍保留文字行程、预算与导航。选项在制作前确定，已有路书要切换时，请另存数据副本、清理对应素材字段后重新生成。

## 从下载包生成第一本路书

用虚构的云溪镇行程试一下本机能不能生成路书。下载好材料后，这一步无需联网、AI 账号或地图服务。要做真实出行计划，仍需按日期查证。

1. 在[同一版本的发布页](https://github.com/awangwang123/jianhao-travel-planner/releases)下载技能压缩包、安装脚本 `setup_pack.py` 和校验文件 `SHA256SUMS.txt`，放进新建的空文件夹。请选择发布附件，避开 GitHub 自动生成的源码包。
2. 准备 Python 3，在这个文件夹运行下列步骤。把命令中的压缩包名称换成实际文件名，把引号里的校验值替换为校验文件中该压缩包对应的 64 位值。
3. 用浏览器打开生成的 `my-demo.html`。能看到三天行程、六张示意插画和两人合计 2,050 元的示例预算，说明示范生成成功。示范关闭地图，未启用的检查会显示跳过。

<details>
<summary>展开安装和生成步骤（Windows）</summary>

```powershell
py -3 setup_pack.py "jianhao-travel-planner_v1.21.zip" --sha256 "替换为压缩包校验值" --work "jianhao-travel-planner"
Set-Location -LiteralPath "jianhao-travel-planner"
py -3 tools/pipeline.py full fixtures/demo/demo_full.json my-demo.html
```

逐条执行。校验失败或目标目录已存在时请停下，核对附件或换个空目录，不要继续在旧目录运行。

</details>

<details>
<summary>展开安装和生成步骤（macOS / Linux）</summary>

```bash
python3 setup_pack.py "jianhao-travel-planner_v1.21.zip" --sha256 "替换为压缩包校验值" --work "jianhao-travel-planner"
cd "jianhao-travel-planner"
python3 tools/pipeline.py full fixtures/demo/demo_full.json my-demo.html
```

逐条执行，出错时先停下。如果已经有完整的仓库目录，进入该目录后只需最后一条。以上写法供参考，首装实测环境为 Windows。

</details>

想看不同类型的行程，可以对照[武汉五天长图](preview/roadbook.jpg)、[海岛交通](preview/form.jpg)和[出境样张](preview/egypt_outbound.jpg)。这些历史样张仅供看版式，请勿沿用其中的时刻和价格。

## 需要什么环境

- **阅读成品**　用手机或电脑浏览器打开保存好的 HTML 文件。外部导航、购票和实时查询仍需要网络。
- **制作路书**　可把完整文件夹交给具备相应工具权限的 AI 助手，也可以自己准备数据并在电脑上运行 Python。只能聊天的助手可以协助规划，文件生成和检查要在能运行工具的环境中完成。
- **地图、图片和页面检查**　下载真实底图和在线照片需要可用图源，相关图像处理用到 Pillow。自动浏览器检查需要 Playwright 和浏览器。可按需配置。

自动检查能发现部分费用、数据和版式问题。出发前，请以自己的订单、场馆公告和当日预报核对车次、票务、天气。对外分享前，请检查姓名、联系方式、订单号和详细地址。

## 版本

- **v1.21**　新增手机按天直达、离线试做与安装目录保护。按人计价会检查重复计数。换景点后可检查旧票和旧名称，慢行路段可记录台阶和休息点。
- **v1.20**　导览图和每日照片可独立选择，加入图片阅读优化和汇率抓取时间记录。

请以[发布页](https://github.com/awangwang123/jianhao-travel-planner/releases)为准。仓库主分支可能包含尚未随安装包发布的改动。

[工具说明](QUICKSTART.md) · [数据填写](schema.md) · [版本记录](CHANGELOG.md) · [报告问题](https://github.com/awangwang123/jianhao-travel-planner/issues) · [讨论与建议](https://github.com/awangwang123/jianhao-travel-planner/discussions) · [参与贡献](CONTRIBUTING.md) · [MIT 许可](LICENSE)
