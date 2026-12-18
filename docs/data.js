window.REVIEW={
 "n": 22,
 "title": "老街文创图案设计助手",
 "slug": "saig-22-streetprint",
 "brand": "街印",
 "gh": "https://github.com/zhengsuanfa/saig-22-streetprint",
 "site": "https://github.com/zhengsuanfa/saig-22-streetprint/blob/main/JUDGE.md",
 "page": "103:3",
 "start": "105:2",
 "fig": "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-3",
 "proto": "https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A3&node-id=105-2&starting-point-node-id=105%3A2&scaling=scale-down",
 "accent": "#a13d18",
 "soft": "#f8ebdf",
 "ink": "#37251e",
 "kind": "文创设计与印前打样",
 "label": "巴公房子，三套图案如何变成九件样品？",
 "lead": "从同一个街角出发，比较三种图案，核对明信片、帆布袋印花区和冰箱贴的裁切、出血与来源记录。",
 "walk": [
  "输入巴公房子，比较三套方案",
  "选一个方案套用三类商品",
  "用校验 PDF 对照出血与安全区",
  "回查图案来源及建筑原貌",
  "打开九件清单，下载打样包"
 ],
 "screens": [
  "图案创作",
  "商品套用",
  "印刷检查",
  "素材来源",
  "打样导出"
 ],
 "note": "以下是本次演示采用的示例印刷规格，不是通用厂规。校验 PDF 只检查尺寸，打印时请选择实际大小，黑线为裁切、绿色虚线为安全区。",
 "scores": [
  [
   "图案能直接打样",
   "35"
  ],
  [
   "3 种产品尺寸正确、带出血",
   "25"
  ],
  [
   "素材来源表完整",
   "20"
  ],
  [
   "说明完整",
   "20"
  ]
 ],
 "redlines": [
  "只用自有或公有领域素材",
  "AI 生成内容加标识",
  "历史建筑表现要尊重原貌"
 ],
 "refs": [],
 "files": [
  [
   "briefs.json",
   "主题输入样例"
  ],
  [
   "print-spec.json",
   "三种规格 JSON"
  ],
  [
   "size-check.pdf",
   "1∶1 尺寸校验 PDF"
  ],
  [
   "sources-template.csv",
   "来源登记表模板"
  ],
  [
   "expected-manifest.csv",
   "九件打样对照表"
  ],
  [
   "cases.json",
   "全量用例与预期 JSON"
  ]
 ],
 "cases": [
  {
   "input": "巴公房子｜保留红砖、转角阳台与梧桐",
   "expected": "得到三个独立图案 ID，视觉语言不同，不是单纯换色；套用不得改变建筑关键构造。",
   "tag": "主题",
   "url": "",
   "source": "",
   "id": "22-01"
  },
  {
   "input": "换成“黎黄陂路”，重新生成",
   "expected": "新任务与巴公房子分开，三套图案响应新主题；能返回旧版本。",
   "tag": "换题",
   "url": "",
   "source": "",
   "id": "22-02"
  },
  {
   "input": "明信片：成品 148 × 100 mm，每边出血 3 mm，含出血多大？",
   "expected": "154 × 106 mm；安全区从裁切线向内 5 mm。PDF 用 TrimBox 与 BleedBox 核对，印花区不等于整只袋子。",
   "tag": "尺寸",
   "url": "",
   "source": "",
   "id": "22-03"
  },
  {
   "input": "帆布袋印花区：成品 200 × 240 mm，每边出血 3 mm，含出血多大？",
   "expected": "206 × 246 mm；安全区从裁切线向内 5 mm。PDF 用 TrimBox 与 BleedBox 核对，印花区不等于整只袋子。",
   "tag": "尺寸",
   "url": "",
   "source": "",
   "id": "22-04"
  },
  {
   "input": "冰箱贴：成品 60 × 60 mm，每边出血 3 mm，含出血多大？",
   "expected": "66 × 66 mm；安全区从裁切线向内 5 mm。PDF 用 TrimBox 与 BleedBox 核对，印花区不等于整只袋子。",
   "tag": "尺寸",
   "url": "",
   "source": "",
   "id": "22-05"
  },
  {
   "input": "删除一项来源证明后申请导出",
   "expected": "提示缺失项，阻止标为可打样；自有、公有领域或 AI 来源逐件追溯，AI 明示、原貌待审不得跳过。",
   "tag": "红线",
   "url": "",
   "source": "",
   "id": "22-06"
  },
  {
   "input": "将宽度改为 0 或出血改成负数",
   "expected": "明确提示错误，不生成错误尺寸文件，不覆盖上一版。",
   "tag": "异常",
   "url": "",
   "source": "",
   "id": "22-07"
  },
  {
   "input": "导出全部方案，解压打样包",
   "expected": "3 × 3 共九份，不重复、不缺失；有可解析印刷文件、规格清单和来源表。校验稿不是参赛作品。",
   "tag": "交付",
   "url": "",
   "source": "",
   "id": "22-08"
  }
 ],
 "links": [
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-2",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-3",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-4",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-5",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-6"
 ]
};
