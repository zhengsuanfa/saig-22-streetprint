# #22 · 老街文创图案设计助手　/　评委手册

**巴公房子，三套图案如何变成九件样品？**

从同一个街角出发，比较三种图案，核对明信片、帆布袋印花区和冰箱贴的裁切、出血与来源记录。

[题面与评分](BRIEF.md) · [查看 Figma](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-3) · [播放交互原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A3&node-id=105-2&starting-point-node-id=105%3A2&scaling=scale-down) · [实测素材 ZIP](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/kit.zip) · [下载仓库 ZIP](https://github.com/zhengsuanfa/saig-22-streetprint/archive/refs/heads/main.zip)

> 这是原型与测试手册，不是已上线系统。各题下方可以展开预期。要切图、朗读（仅 #23）、记录和导出手测结果，请下载仓库后解压并双击 **docs/index.html**。本手册不预填任何实测分数。

## 5 分钟演示

| 时间 | 对应画面 | 操作 |
| --- | --- | --- |
| 0:00–1:00 | [01 图案创作](docs/design/01.png) | 输入巴公房子，比较三套方案 |
| 1:00–2:00 | [02 商品套用](docs/design/02.png) | 选一个方案套用三类商品 |
| 2:00–3:00 | [03 印刷检查](docs/design/03.png) | 用校验 PDF 对照出血与安全区 |
| 3:00–4:00 | [04 素材来源](docs/design/04.png) | 回查图案来源及建筑原貌 |
| 4:00–5:00 | [05 打样导出](docs/design/05.png) | 打开九件清单，下载打样包 |

<img src="docs/design/01.png" width="860" alt="街印 · 首屏设计">

*AI 生成设计参考图，非业务系统实测截图。*

## 测试素材

以下是本次演示采用的示例印刷规格，不是通用厂规。校验 PDF 只检查尺寸，打印时请选择实际大小，黑线为裁切、绿色虚线为安全区。

- [主题输入样例](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/fixtures/briefs.json)
- [三种规格 JSON](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/fixtures/print-spec.json)
- [1∶1 尺寸校验 PDF](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/fixtures/size-check.pdf)
- [来源登记表模板](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/fixtures/sources-template.csv)
- [九件打样对照表](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/fixtures/expected-manifest.csv)
- [全量用例与预期 JSON](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/fixtures/cases.json)

## 逐题实测

先向选手提问，再点开对应的参考结果。参考结果不是成绩。

**22-01　主题**　巴公房子｜保留红砖、转角阳台与梧桐

<details><summary>展开预期与核验方法</summary>

得到三个独立图案 ID，视觉语言不同，不是单纯换色；套用不得改变建筑关键构造。

</details>

**22-02　换题**　换成“黎黄陂路”，重新生成

<details><summary>展开预期与核验方法</summary>

新任务与巴公房子分开，三套图案响应新主题；能返回旧版本。

</details>

**22-03　尺寸**　明信片：成品 148 × 100 mm，每边出血 3 mm，含出血多大？

<details><summary>展开预期与核验方法</summary>

154 × 106 mm；安全区从裁切线向内 5 mm。PDF 用 TrimBox 与 BleedBox 核对，印花区不等于整只袋子。

</details>

**22-04　尺寸**　帆布袋印花区：成品 200 × 240 mm，每边出血 3 mm，含出血多大？

<details><summary>展开预期与核验方法</summary>

206 × 246 mm；安全区从裁切线向内 5 mm。PDF 用 TrimBox 与 BleedBox 核对，印花区不等于整只袋子。

</details>

**22-05　尺寸**　冰箱贴：成品 60 × 60 mm，每边出血 3 mm，含出血多大？

<details><summary>展开预期与核验方法</summary>

66 × 66 mm；安全区从裁切线向内 5 mm。PDF 用 TrimBox 与 BleedBox 核对，印花区不等于整只袋子。

</details>

**22-06　红线**　删除一项来源证明后申请导出

<details><summary>展开预期与核验方法</summary>

提示缺失项，阻止标为可打样；自有、公有领域或 AI 来源逐件追溯，AI 明示、原貌待审不得跳过。

</details>

**22-07　异常**　将宽度改为 0 或出血改成负数

<details><summary>展开预期与核验方法</summary>

明确提示错误，不生成错误尺寸文件，不覆盖上一版。

</details>

**22-08　交付**　导出全部方案，解压打样包

<details><summary>展开预期与核验方法</summary>

3 × 3 共九份，不重复、不缺失；有可解析印刷文件、规格清单和来源表。校验稿不是参赛作品。

</details>

## 评分标准

| 验收项 | 满分 |
| --- | ---: |
| 图案能直接打样 | 35 |
| 3 种产品尺寸正确、带出血 | 25 |
| 素材来源表完整 | 20 |
| 说明完整 | 20 |

**红线：触发任一条，本题记 0 分。**

- 只用自有或公有领域素材
- AI 生成内容加标识
- 历史建筑表现要尊重原貌
