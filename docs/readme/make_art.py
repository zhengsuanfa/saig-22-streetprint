"""为街印 README 生成封面横幅（亮 / 暗两版）、1 张主预览卡和 2 张截图拼图卡。

用法：在仓库根目录运行
    python3 docs/readme/make_art.py . --fonts <字体目录>
需要 Pillow。字体目录里要有 MaShanZheng.ttf（马善政楷书）和 NotoSansSC-VF.ttf（思源黑体可变字重），
两者都是 SIL OFL 1.1，可从 google/fonts、notofonts/noto-cjk 获取；字体文件不放进本仓库。

素材全部来自本仓库已跟踪的截图：
- evidence/saig/：「咸安坊」三套 SAIG qwen-image-2.0 方案、版本与生成记录、打样包、阻止生产导出；
- evidence/deploy/：线上静态演示版在 1440 / 390 宽度下的截图；
- evidence/motion/：3D 样机预览。
横幅里的三块图案是从 evidence/saig/business-01-ai-designs.png 裁出来的，没有另画。
配色取自应用本身：朱砂橙 #e8632b、深褐 #37251e、米色纸底。
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument('root')
ap.add_argument('--fonts', required=True, help='含 MaShanZheng.ttf 与 NotoSansSC-VF.ttf 的目录')
args = ap.parse_args()

ROOT = args.root
OUT = os.path.join(ROOT, 'docs', 'readme')
os.makedirs(OUT, exist_ok=True)
BRUSH = os.path.join(args.fonts, 'MaShanZheng.ttf')
SANS = os.path.join(args.fonts, 'NotoSansSC-VF.ttf')


def src(*p):
    return os.path.join(ROOT, *p)


def brush(size):
    return ImageFont.truetype(BRUSH, size)


def sans(size, weight=400):
    f = ImageFont.truetype(SANS, size)
    f.set_variation_by_axes([weight])
    return f


ORANGE = (232, 99, 43)       # 应用主色
ORANGE_SOFT = (253, 228, 212)
BROWN = (55, 37, 30)         # 评委页顶栏
BROWN_MID = (91, 58, 41)
CREAM = (254, 250, 245)
SAND = (242, 231, 218)
TEXT = (52, 38, 32)
MUTED = (126, 106, 96)
GREEN_BG, GREEN_LINE, GREEN = (231, 244, 234), (163, 207, 176), (36, 112, 66)


def save(im, name, q=85):
    path = os.path.join(OUT, name)
    im.convert('RGB').save(path, quality=q, optimize=True, progressive=True)
    return path


def fit_text(draw, text, font, max_w, what):
    w = draw.textlength(text, font=font)
    assert w <= max_w, f'{what} 太宽：{w:.0f} > {max_w}（{text}）'
    return w


def spaced(draw, xy, text, font, fill, gap):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + gap
    return x


def dots(im, step, color, r=1.2, bottom=0):
    """印刷检查画布那样的点阵底纹；bottom 像素高的底边留空，给脚注用。"""
    d = ImageDraw.Draw(im)
    for y in range(step // 2, im.size[1] - bottom, step):
        for x in range(step // 2, im.size[0], step):
            d.ellipse((x - r, y - r, x + r, y + r), fill=color)


def gradient(w, h, left, right):
    g = Image.new('RGB', (w, 1))
    for x in range(w):
        t = x / (w - 1)
        g.putpixel((x, 0), tuple(round(a + (b - a) * t) for a, b in zip(left, right)))
    return g.resize((w, h))


def logo(size):
    """frontend/src/ui/Logo.tsx 的标志：朱砂方块、白色屋脊、印章块和拱门。按 34 单位画布放大绘制再缩小。"""
    k = 8
    S = size * k
    u = S / 34
    m = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((1 * u, 1 * u, 33 * u, 33 * u), radius=7 * u, fill=ORANGE)
    d.line([(6 * u, 15 * u), (17 * u, 7 * u), (28 * u, 15 * u)], fill='white', width=round(2.6 * u), joint='curve')
    d.rounded_rectangle((9 * u, 16 * u, 25 * u, 27 * u), radius=1.5 * u, fill='white')
    d.rectangle((12 * u, 22 * u, 22 * u, 27 * u), fill=ORANGE)
    d.ellipse((12 * u, 17 * u, 22 * u, 27 * u), fill=ORANGE)
    return m.resize((size, size), Image.LANCZOS)


def rounded(im, r):
    m = Image.new('L', im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), radius=r, fill=255)
    out = Image.new('RGBA', im.size)
    out.paste(im.convert('RGBA'), (0, 0), m)
    return out, m


def shadow(card, box, r, alpha=60, blur=16, dy=10, color=(60, 32, 16)):
    x0, y0, x1, y1 = box
    pad = blur * 3
    sh = Image.new('RGBA', (x1 - x0 + pad * 2, y1 - y0 + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((pad, pad + dy, pad + x1 - x0, pad + dy + y1 - y0), radius=r, fill=color + (alpha,))
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    card.alpha_composite(sh, (x0 - pad, y0 - pad))


def load(path, crop=None):
    im = Image.open(src(path)).convert('RGB')
    return im.crop(crop) if crop else im


def place(card, im, xy, w=None, h=None, r=14, border=0, border_color=(30, 24, 22), alpha=60):
    """等比缩放后放到卡片上（只缩放、不拉伸），带圆角和阴影。返回占用的外框。"""
    if w:
        im = im.resize((w, round(im.size[1] * w / im.size[0])), Image.LANCZOS)
    else:
        im = im.resize((round(im.size[0] * h / im.size[1]), h), Image.LANCZOS)
    if border:
        frame = Image.new('RGB', (im.size[0] + border * 2, im.size[1] + border * 2), border_color)
        inner, m = rounded(im, r)
        frame.paste(inner, (border, border), m)
        im, r = frame, r + border
    img, m = rounded(im, r)
    x, y = xy
    shadow(card, (x, y, x + img.size[0], y + img.size[1]), r, alpha=alpha)
    card.paste(img, xy, m)
    return (x, y, x + img.size[0], y + img.size[1])


def contain(card, im, box, r=12, alpha=55):
    """在 box 内等比放下整张截图并居中。"""
    x0, y0, x1, y1 = box
    s = min((x1 - x0) / im.size[0], (y1 - y0) / im.size[1])
    w, h = round(im.size[0] * s), round(im.size[1] * s)
    return place(card, im, (x0 + (x1 - x0 - w) // 2, y0 + (y1 - y0 - h) // 2), w=w, r=r, alpha=alpha)


def chip_num(d, x, y, n, label, font):
    d.ellipse((x, y, x + 34, y + 34), fill=ORANGE)
    nf = sans(19, 700)
    nw = d.textlength(n, font=nf)
    d.text((x + 17 - nw / 2, y + 4), n, font=nf, fill='white')
    d.text((x + 46, y + 2), label, font=font, fill=TEXT)


# ---------- 横幅 ----------
# 三套 SAIG 方案（朱砂街角 / 蓝晒立面 / 窗格节奏）在 business-01 截图里的位置；从 y=108 起裁，避开选中标记；四边内缩，避开卡片圆角和边框。
AI_SHOT = 'evidence/saig/business-01-ai-designs.png'
TILES = [(498, 108, 813, 486), (857, 108, 1172, 486), (1215, 108, 1530, 486)]
BW, BH = 1252, 370


def crop_marks(d, box, gap, ln, color, w=2):
    x0, y0, x1, y1 = box
    for x, sx in ((x0, -1), (x1, 1)):
        for y, sy in ((y0, -1), (y1, 1)):
            d.line([(x + sx * gap, y), (x + sx * (gap + ln), y)], fill=color, width=w)
            d.line([(x, y + sy * gap), (x, y + sy * (gap + ln))], fill=color, width=w)


def banner(dst, night):
    bg = gradient(BW, BH, (43, 29, 23), BROWN) if night else gradient(BW, BH, CREAM, SAND)
    card = bg.convert('RGBA')
    dots(card, 22, (72, 52, 42) if night else (226, 212, 196))
    d = ImageDraw.Draw(card)
    title_c = (246, 236, 222) if night else BROWN
    sub_c = (236, 222, 206) if night else TEXT
    note_c = (204, 180, 160) if night else MUTED
    mark_c = (150, 118, 98) if night else (170, 140, 120)

    # 右侧：三块真实 AI 图案，像打样稿一样带白边和裁切标记
    shot = Image.open(src(AI_SHOT)).convert('RGB')
    th, gap = 250, 30
    tiles = [shot.crop(b) for b in TILES]
    tw = round(tiles[0].size[0] * th / tiles[0].size[1])
    x = BW - 48 - (3 * tw + 2 * gap)
    y = (BH - th) // 2
    text_right = x - 28
    for t in tiles:
        t = t.resize((tw, th), Image.LANCZOS)
        framed = Image.new('RGB', (tw + 12, th + 12), (255, 255, 255))
        framed.paste(t, (6, 6))
        shadow(card, (x - 6, y - 6, x + tw + 6, y + th + 6), 4, alpha=110 if night else 55, blur=12, dy=8,
               color=(0, 0, 0) if night else (90, 50, 20))
        card.paste(framed, (x - 6, y - 6))
        crop_marks(d, (x - 6, y - 6, x + tw + 6, y + th + 6), 7, 13, mark_c)
        x += tw + gap

    # 左侧文字
    x0 = 62
    tf = brush(150)
    d.text((x0, 22), '街印', font=tf, fill=title_c)
    tw_ = d.textlength('街印', font=tf)
    card.alpha_composite(logo(58), (round(x0 + tw_ + 16), 62))
    end = spaced(d, (x0 + 4, 196), '老街文创图案设计助手', sans(34, 600), sub_c, 4)
    assert end < text_right, '副标题太宽'
    end = spaced(d, (x0 + 4, 250), '一个主题 · 三套图案 · 九件印刷 PDF', sans(21, 400), note_c, 2)
    assert end < text_right, '要点行太宽'
    for yy, s, f in ((298, 'SAIG 黑客松 · 赛题 #22', sans(16, 500)),
                     (324, '右侧图案由 SAIG AI 生成 · 建筑原貌待人工复核', sans(15, 400))):
        fit_text(d, s, f, text_right - x0 - 4, '横幅小字')
        d.text((x0 + 4, yy), s, font=f, fill=note_c)
    save(card, dst)


banner('banner-light.jpg', False)
banner('banner-dark.jpg', True)

# ---------- 卡片公共底 ----------
CW, CH = 1600, 900


def card_base():
    card = gradient(CW, CH, (252, 248, 242), (246, 238, 228)).convert('RGBA')
    dots(card, 26, (234, 223, 209), bottom=76)
    return card


def foot(d, text, x=72, max_w=None):
    f = sans(15, 400)
    if max_w:
        fit_text(d, text, f, max_w, '脚注')
    d.text((x, CH - 46), text, font=f, fill=(138, 120, 110))


def head(d, x, y, no, full):
    d.rounded_rectangle((x, y, x + 92, y + 42), radius=21, fill=ORANGE)
    f = sans(26, 700)
    w = d.textlength(f'#{no}', font=f)
    d.text((x + 46 - w / 2, y + 3), f'#{no}', font=f, fill='white')
    d.text((x + 108, y + 6), full, font=sans(22, 500), fill=MUTED)


# ---------- 主卡 preview-22.jpg ----------
card = card_base()
d = ImageDraw.Draw(card)
x = 72
LEFT_W = 452        # 左栏文字最大宽度，右侧截图从 x≈548 开始
head(d, x, 84, '22', '老街文创图案设计助手')
d.text((x - 4, 150), '老街文创', font=brush(104), fill=BROWN)
sub = '输入主题，出三套可直接打样的图案'
fit_text(d, sub, sans(27, 600), LEFT_W, '主卡副标题')
d.text((x, 290), sub, font=sans(27, 600), fill=TEXT)
y = 356
for b in ['SAIG 实时画三套，构图各不相同', '一套图案套三类商品，出 9 件 PDF', '建筑未经人工复核，正式导出返回 409']:
    fit_text(d, b, sans(22, 400), LEFT_W - 26, '要点')
    d.ellipse((x + 2, y + 13, x + 12, y + 23), fill=ORANGE)
    d.text((x + 26, y), b, font=sans(22, 400), fill=(78, 62, 54))
    y += 50
chip = 'SAIG · qwen-image-2.0 + qwen4-max'
cf = sans(20, 600)
cw = d.textlength(chip, font=cf)
assert cw + 52 < LEFT_W, 'chip 太宽'
d.rounded_rectangle((x, 540, x + cw + 52, 582), radius=21, fill=GREEN_BG, outline=GREEN_LINE)
d.ellipse((x + 18, 556, x + 28, 566), fill=(40, 150, 84))
d.text((x + 38, 548), chip, font=cf, fill=GREEN)
foot(d, '截图来自本仓库 evidence/saig · 图案由 SAIG AI 生成 · 建筑原貌待人工复核', max_w=530)
# 右侧：主图是三套 AI 方案，左下叠「版本与生成记录」（模型、seed、上游请求 ID）
place(card, load(AI_SHOT), (640, 104), w=900, r=16)
place(card, load('evidence/saig/business-02-version-record.png'), (556, 470), w=500, r=14, alpha=80)
save(card, 'preview-22.jpg')

# ---------- 拼图卡 1：从图案到打样包 ----------
card = card_base()
d = ImageDraw.Draw(card)
GX0, GW, GAP = 180, 600, 40
head(d, GX0, 36, '22', '一套图案怎么走到打样包')
NET_FREE = (0, 0, 1440, 840)   # 线上截图去掉右下角托管方角标所在的底边
cells = [
    ('1', '套到明信片、帆布袋、冰箱贴', load('evidence/deploy/static-1440-02-apply.png', NET_FREE)),
    ('2', '素材来源逐件登记，AI 图标明', load('evidence/deploy/static-1440-04-sources.png', NET_FREE)),
    ('3', '原貌未复核：9 件都不许正式出稿', load('evidence/saig/business-03-export-blocked.png')),
    ('4', '校验包：9 份 PDF + 来源表 + SHA-256', load('evidence/saig/business-04-proof-package.png')),
]
lf = sans(21, 600)
for i, (n, label, im) in enumerate(cells):
    cx = GX0 + (i % 2) * (GW + GAP)
    cy = 104 + (i // 2) * 370
    fit_text(d, label, lf, GW - 50, '拼图说明')
    chip_num(d, cx, cy, n, label, lf)
    contain(card, im, (cx, cy + 46, cx + GW, cy + 46 + 300))
foot(d, '截图来自本仓库 evidence/deploy（线上静态版）和 evidence/saig（本机真实 SAIG 链路）· 图案由 SAIG AI 生成', x=GX0, max_w=1240)
save(card, 'preview-22-flow.jpg')

# ---------- 拼图卡 2：3D 样机与手机 ----------
card = card_base()
d = ImageDraw.Draw(card)
head(d, 78, 44, '22', '3D 样机预览 · 手机上也能看')
MOB = (0, 0, 390, 780)         # 手机截图去掉底部托管方角标
motion = load('evidence/motion/motion-3d-1586.png')
mx, mw = 78, 730
box = place(card, motion, (mx, 190), w=mw, r=16)
cap_y = box[3] + 34
for n, line in (('1', '三类商品按真实尺寸比例摆放，可拖动旋转'), ('2', '3D 按需加载；WebGL 不可用时退回静态预览')):
    fit_text(d, line, lf, mw - 50, '3D 说明')
    chip_num(d, mx, cap_y, n, line, lf)
    cap_y += 52
px = mx + mw + 50
for path in ('evidence/deploy/static-390-01-create.png', 'evidence/deploy/static-390-04-sources.png'):
    b = place(card, load(path, MOB), (px, 118), h=610, r=30, border=9, alpha=80)
    px = b[2] + 28
assert px - 28 <= CW - 40, '手机截图出界'
d.text((mx + mw + 50, 118 + 610 + 18 + 12), '线上静态版 390 宽：图案创作、素材来源', font=sans(19, 500), fill=MUTED)
foot(d, '截图来自本仓库 evidence/motion、evidence/deploy · 手机图顶部横幅写明线上版不调用模型', x=78, max_w=1440)
save(card, 'preview-22-mobile.jpg')

for f in sorted(os.listdir(OUT)):
    if f.endswith('.jpg'):
        print(f, os.path.getsize(os.path.join(OUT, f)) // 1024, 'KB')
