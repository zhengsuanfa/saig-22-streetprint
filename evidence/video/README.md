# 评委演示视频（本机实机录屏）

由 `scripts/sp video` 生成（做法见 [scripts/video/README.md](../../scripts/video/README.md)）。mp4 不入库，本目录只保留字幕 `.srt`、`index.json` 与本表；重新生成后哈希会变。「本次判定」是录制时评委专页单题实测的真实结果，不是老师打分。

> 录制时的说明（视频没有重录，以这里为准）：视频录于 2026-12-19 下午，当时评委演示会话默认不调用收费 AI（`STREETPRINT_ALLOW_JUDGE_AI=0`）。所以 22-01、22-02 的旁白说「选本机程序生成」「评委页用本机程序生成器重新跑一遍，不调用付费 AI」，画面里的方案标「程序生成 · 非 AI」。之后的默认改为：评委演示实时调用 AI（`STREETPRINT_ALLOW_JUDGE_AI=1`），创作页默认 SAIG AI 生成（另可选火山方舟），评委 8 题实测用 `/ai/brief` 拆解元素；AI 失败时降级为程序生成并标注。其余各题（尺寸、红线、异常、交付）的操作与判定不受生成方式影响。

| 视频 | 文件 | 时长 | 大小 | 配音 | 本次判定 | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| 00 · 技术架构与目录 | `00-技术架构与目录.mp4` | 3:19 | 7.1 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | — | `e4ba3cdc92ddb95d…` |
| 22-01 · 主题 | `22-01-主题-巴公房子.mp4` | 2:47 | 12.6 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-01 待人工复核 | `aaecb7d1048f39f4…` |
| 22-02 · 换题 | `22-02-换题-黎黄陂路.mp4` | 1:11 | 6.3 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-02 通过 | `e1516f471bcca3a8…` |
| 22-03 · 尺寸 · 明信片 | `22-03-尺寸-明信片.mp4` | 1:27 | 8.1 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-03 通过 | `81478dc54bd4f9ac…` |
| 22-04 · 尺寸 · 帆布袋 | `22-04-尺寸-帆布袋印花区.mp4` | 1:15 | 7.3 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-04 通过 | `b4deae9eb844316f…` |
| 22-05 · 尺寸 · 冰箱贴 | `22-05-尺寸-冰箱贴.mp4` | 0:53 | 5.9 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-05 通过 | `a54e91f14c1a8cfa…` |
| 22-06 · 红线 | `22-06-红线-删除来源证明.mp4` | 1:14 | 7.6 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-06 通过 | `18649ea0b7007b96…` |
| 22-07 · 异常 | `22-07-异常-非法规格.mp4` | 1:23 | 6.2 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-07 通过 | `a3d2b31939d4a7e8…` |
| 22-08 · 交付 | `22-08-交付-打样包.mp4` | 2:38 | 9.7 MB | AI 合成语音 · 豆包（doubao-seed-tts-3.0 · multi_female_kefunvsheng_v3_uranus_bigtts · 语速 1） | 22-08 通过 | `3a58d7dd6653704d…` |
