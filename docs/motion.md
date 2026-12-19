# 动效与 3D 样机预览（#22 街印）

动效的目的是帮人理解，不是展示。它只出现在设计台内部，首页、评委页没有变成宣传屏。3D 只是预览：不发请求，不进入生产 PDF、样机 PNG 或 ZIP（这些都由服务端 `exporter.py` 生成，不依赖前端任何渲染）。

## 1. 做了什么

| 位置 | 动效 | 帮助理解什么 |
| --- | --- | --- |
| 商品套用 ·「3D」预览方式（新） | 三件商品按**真实尺寸比例**立在暖砂墙面前，有柔和投影。打开时依次升起（650 ms，错开 110 ms），之后极慢地左右摆动（±5°，9 s 一周）。可拖动或用「左转 / 右转 / 复位」按钮旋转。点选商品即切换左侧编辑对象，当前编辑的商品前移并加柿橙描边 | 同一图案在三种载体上的大小差异；帆布袋只印印花区；冰箱贴是圆角、带光泽的小件 |
| 五个主画面切换 | 工作区 240 ms 淡入并上移 6 px | 告诉用户换了画面，不打断操作 |
| 图案创作 · 三套方案 | 卡片错开 70 ms 依次出现；新版本图像 450 ms 淡入 | 单套重试后，哪一张变了一眼可见 |
| 商品套用 · 居中 / 撤销 / 重置 | 图案在平面稿中 260 ms 平滑移到新位置；拖动和滑杆仍即时跟手，无延迟 | 看清按钮把图案挪到了哪里 |
| 实景 ↔ 3D ↔ 平面 | 220 ms 交叉淡入；实景样机悬停微抬 | 切换不突兀 |

## 2. 和生产稿用同一几何

- 3D 每个商品正面的贴图，都是用 `artRectMm(spec, geometry, trimOnly)`（`frontend/src/product/geometry.ts`）把**同一图像文件**画到成品尺寸画布上。实景样机 `PrintBox` 也调用这个函数，而几何本身就是服务端返回的 `placement.geometry`，与生产 PDF 用的是同一变换。
- 帆布袋袋身尺寸、印花区位置、冰箱贴圆角都取自 `Mockups.tsx` 的常量 `TOTE_MM`、`MAGNET_RADIUS_FRAC`，与 2D 实景样机一致。
- E2E-M1 实测：3D 明信片的贴图矩形与实景样机的图像矩形逐项相差 ≤ 0.05 mm。

## 3. three.js：版本、许可、包体

| 项 | 值 |
| --- | --- |
| 依赖 | `three` 0.187.0（运行时），`@types/three` 0.187.0（开发） |
| 许可 | MIT（`node_modules/three/LICENSE`：Copyright © 2010-2026 three.js authors） |
| 来源 | npm registry，写入 `frontend/package.json` 与 `package-lock.json` |
| 安装体积 | `node_modules/three` 23 MB，`@types/three` 4.7 MB |
| 加载方式 | `React.lazy(() => import('./Mockup3D'))`，只有用户点「3D」才请求该分块。E2E-M1 断言打开前没有请求它；无 WebGL 时永远不请求（E2E-M3） |

构建包体对比（`vite build`，接入前 → 接入后）：

| 分块 | 接入前 | 接入后 | 变化 |
| --- | --- | --- | --- |
| `index`（首屏入口） | 166.68 kB（gzip 54.70） | 166.73 kB（gzip 54.74） | +0.05 kB |
| `ProductApp`（设计台） | 100.59 kB（gzip 31.42） | 103.14 kB（gzip 32.55） | +2.55 kB |
| `index.css` | 18.41 kB（gzip 4.76） | 20.30 kB（gzip 5.26） | +1.89 kB |
| `Mockup3D`（新，懒加载，含 three.js） | — | 571.32 kB（gzip 146.43） | 仅打开 3D 时下载 |

因此 `vite.config.ts` 把分块告警阈值调到 600 kB，并注明原因。

## 4. 降级、暂停与释放

| 情况 | 行为 | 测试 |
| --- | --- | --- |
| 浏览器无 WebGL | 不加载 3D 分块，显示 2D 实景样机和「此浏览器无法使用 WebGL，已显示静态样机」；样机仍可点选 | E2E-M3 |
| 3D 分块载入失败 | 由 ErrorBoundary 显示静态样机和「3D 预览载入失败」 | 代码路径，未单独做断网测试 |
| `prefers-reduced-motion: reduce` | 3D 无升起、无摆动、无补间，只在需要时绘制一帧（状态 `still`）；旋转按钮一步到位；页面与卡片过渡全部关闭 | E2E-M2 |
| 页面隐藏 | 取消 `requestAnimationFrame`，不再绘制；回到前台继续 | E2E-M1 |
| 滚出视口 | 同上（IntersectionObserver）；手机上 3D 区在编辑区下方，滚到才渲染 | E2E-M4 |
| 离开 3D（切到实景或平面、换画面、卸载） | 释放几何体、材质、贴图，调用 `renderer.dispose()` 与 `forceContextLoss()`，并移除 canvas | E2E-M1：往返 18 次无 “Too many active WebGL contexts” 告警，离开后页面无 canvas |
| 不阻塞操作 | 画布 `touch-action: pan-y`（手机竖向滑动照常滚动页面）；画布不抢焦点（`aria-hidden`，外层 `role="img"` 带文字说明）；旋转用真实按钮，键盘可达 | E2E-M1（Tab 聚焦、左侧编辑对象可点）、E2E-M4 |

## 5. 宽度与截图

E2E-M4 在 1440 / 1280 / 390 / 375 / 320 宽度逐一检查：
- 无横向溢出；
- 预览区说明不被裁切；
- 三个旋转按钮都在视口内，高度 ≥ 36 px；
- 画布有真实像素内容；
- 控制台 0 报错。

窄屏（宽高比 < 0.95）改为帆布袋在上、明信片和冰箱贴在下，相机取景会避开顶部工具条和底部说明。

截图（真实应用，Chrome）在 `evidence/motion/`：
- `motion-3d-1586.png`、`motion-3d-1440.png`、`motion-3d-1280.png`、`motion-3d-390.png`、`motion-3d-375.png`、`motion-3d-320.png`
- `motion-3d-reduced.png`（减少动态）
- `motion-fallback-nowebgl.png`（无 WebGL）

## 6. 涉及文件

- `frontend/src/product/Mockup3D.tsx`（新）
- `frontend/src/product/motion.ts`（新，WebGL 探测、减少动态 hook）
- `frontend/src/ui/ErrorBoundary.tsx`（新）
- `frontend/src/product/ApplyTab.tsx`、`PrintBox.tsx`、`Mockups.tsx`、`geometry.ts`、`CreateTab.tsx`
- `frontend/src/styles.css`、`frontend/vite.config.ts`、`frontend/package.json`、`package-lock.json`
- `frontend/e2e/motion.spec.ts`（新，E2E-M1 至 M4）
