# 街印 · 老街文创图案设计助手

**SAIG #22　/　T04 文化创意与内容**　·　江岸区墨以文化

[仓库内评委手册](https://github.com/zhengsuanfa/saig-22-streetprint/blob/main/JUDGE.md)　·　[题目及评分](BRIEF.md)　·　[下载实测材料](https://raw.githubusercontent.com/zhengsuanfa/saig-22-streetprint/main/docs/kit.zip)　·　[Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-3)　·　[播放原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A3&node-id=105-2&starting-point-node-id=105%3A2&scaling=scale-down)

从同一个街角出发，比较三种图案，核对明信片、帆布袋印花区和冰箱贴的裁切、出血与来源记录。

当前发布的是**设计与评审交接版**。评委页可切图、下载样例、展开参考答案、记录与导出手工实测结果；不连接业务后端，不提供虚构测试成绩。图片为 AI 生成的视觉参考，不是程序截图或史料。Figma 访问沿用原文件权限；没有权限也能查看这五张参考图及交互映射。

## 评委使用

1. 下载仓库、解压并打开 docs/index.html，或阅读上方评委手册，按 01–05 讲解，原型不可用时直接在页面切换图片。
2. 下载材料，用独立运行的待测产品现场操作。展开预期核对，记录通过、未通过或未测，导出本地 JSON。
3. 以下是本次演示采用的示例印刷规格，不是通用厂规。校验 PDF 只检查尺寸，打印时请选择实际大小，黑线为裁切、绿色虚线为安全区。

## 设计交接

[画框、尺寸与跳转关系 JSON](figma-map.json) 仅包含本题节点。每行链接为控件、动作、目标；返回或关闭动作可无目标 ID。仅映射设计意图，业务逻辑以题面为准。

| 主画面 | Figma | 操作 |
| --- | --- | --- |
| [01 图案创作](docs/design/01.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-2) | 输入巴公房子，比较三套方案 |
| [02 商品套用](docs/design/02.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-3) | 选一个方案套用三类商品 |
| [03 印刷检查](docs/design/03.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-4) | 用校验 PDF 对照出血与安全区 |
| [04 素材来源](docs/design/04.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-5) | 回查图案来源及建筑原貌 |
| [05 打样导出](docs/design/05.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-6) | 打开九件清单，下载打样包 |

## 本地预览和校验

用 Python 3 运行 `python3 tests/verify.py` 校验文件、用例、连线与测试材料；再运行 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`，打开 http://127.0.0.1:8080/ 。也可以直接打开 docs/index.html。页面不收集评审数据，记录存在本地浏览器中。

公开仓库请勿提交环境密钥、真实报名记录、私有文档或评委上传的样本。测试样例仅作演示。

## 开发入口

[本题 Claude 独立任务](CLAUDE.md) · [四项目总调度提示词](COORDINATOR.md)
