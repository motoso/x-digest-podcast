#!/usr/bin/env python3
"""Generate cover.png (1400x1400) for the X Digest Podcast."""
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import math, random

S = 1400
JP_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
JP_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
INTER = "/usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf"

def jp(path, size):
    # TTC: index of Noto Sans CJK JP
    for i in range(0, 10):
        try:
            f = ImageFont.truetype(path, size, index=i)
            if "JP" in f.getname()[0] and "Mono" not in f.getname()[0]:
                return f
        except Exception:
            break
    return ImageFont.truetype(path, size)

def inter(size, weight="Bold"):
    f = ImageFont.truetype(INTER, size)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f

img = Image.new("RGB", (S, S), (10, 13, 26))
px = img.load()
# vertical gradient
top, bot = (14, 18, 40), (6, 8, 18)
for y in range(S):
    t = y / (S - 1)
    c = tuple(int(top[i] * (1 - t) + bot[i] * t) for i in range(3))
    for x in range(S):
        px[x, y] = c

# glow blobs
glow = Image.new("RGB", (S, S), (0, 0, 0))
gd = ImageDraw.Draw(glow)
gd.ellipse((-250, -300, 750, 650), fill=(40, 70, 190))
gd.ellipse((800, 850, 1750, 1750), fill=(120, 40, 170))
gd.ellipse((900, -200, 1600, 400), fill=(0, 110, 130))
glow = glow.filter(ImageFilter.GaussianBlur(180))
img = Image.blend(img, Image.composite(glow, img, glow.convert("L").point(lambda v: min(255, int(v * 1.4)))), 0.75)

d = ImageDraw.Draw(img, "RGBA")

# subtle grid
for i in range(0, S + 1, 70):
    d.line([(i, 0), (i, S)], fill=(255, 255, 255, 10), width=1)
    d.line([(0, i), (S, i)], fill=(255, 255, 255, 10), width=1)

# network dots
random.seed(7)
pts = [(random.uniform(80, S - 80), random.uniform(80, S - 80)) for _ in range(34)]
pts = [p for p in pts if not (330 < p[0] < 1070 and 380 < p[1] < 1120)]
for i, a in enumerate(pts):
    for b in pts[i + 1:]:
        dist = math.hypot(a[0] - b[0], a[1] - b[1])
        if dist < 230:
            d.line([a, b], fill=(120, 170, 255, int(70 * (1 - dist / 230))), width=2)
for p in pts:
    r = random.choice([3, 4, 5, 6])
    d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=(150, 200, 255, 150))

# border frame
d.rounded_rectangle((60, 60, S - 60, S - 60), radius=70, outline=(255, 255, 255, 40), width=3)

def center_text(y, text, font, fill, spacing=0):
    if spacing:
        widths = [d.textlength(ch, font=font) for ch in text]
        total = sum(widths) + spacing * (len(text) - 1)
        x = (S - total) / 2
        for ch, w in zip(text, widths):
            d.text((x, y), ch, font=font, fill=fill)
            x += w + spacing
        return
    w = d.textlength(text, font=font)
    d.text(((S - w) / 2, y), text, font=font, fill=fill)

# top label
center_text(150, "毎朝 7:00 配信", jp(JP_BOLD, 52), (160, 210, 255, 255), spacing=6)

# big X logo in a rounded square
bx0, by0, bx1, by1 = 540, 270, 860, 590
d.rounded_rectangle((bx0, by0, bx1, by1), radius=72, fill=(12, 14, 24, 255), outline=(255, 255, 255, 90), width=3)
fx = inter(230, "Bold")
bb = d.textbbox((0, 0), "X", font=fx)
d.text(((S - (bb[2] - bb[0])) / 2 - bb[0], (by0 + by1) / 2 - (bb[3] - bb[1]) / 2 - bb[1]), "X", font=fx, fill=(255, 255, 255, 255))

# title
center_text(650, "X Digest", inter(170, "ExtraBold"), (255, 255, 255, 255))
center_text(850, "Podcast", inter(150, "Light"), (190, 215, 255, 255))

# accent line
d.rounded_rectangle((S / 2 - 90, 1040, S / 2 + 90, 1050), radius=5, fill=(90, 170, 255, 255))

# tags
center_text(1090, "AI  •  Tech  •  Math", inter(64, "Medium"), (220, 230, 255, 255))
center_text(1200, "AI・テクノロジー・数学の重要トピック", jp(JP_REG, 46), (170, 185, 220, 255), spacing=3)

img.save("/workspace/x-digest-podcast/cover.png", optimize=True)
print("saved", img.size)
