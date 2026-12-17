"""Generates the app icon set (run: python3 scripts/make-icons.py)."""
from PIL import Image, ImageDraw, ImageFilter

BG = (11, 18, 32)
GREEN = (34, 197, 94)
BLUE = (79, 140, 255)
PTS = [(0.18, 0.70), (0.34, 0.56), (0.46, 0.63), (0.62, 0.42), (0.72, 0.48), (0.84, 0.26)]

def draw_mark(img, scale=1.0, color=GREEN, mono=False):
    W, H = img.size
    d = ImageDraw.Draw(img)
    off = (1 - scale) / 2
    pts = [((off + x * scale) * W, (off + y * scale) * H) for x, y in PTS]
    lw = int(W * 0.055 * scale)
    if not mono:
        # bars
        for i, (x, h) in enumerate([(0.24, 0.16), (0.40, 0.26), (0.56, 0.20), (0.72, 0.36)]):
            bx = (off + x * scale) * W
            top = (off + (0.82 - h) * scale) * H
            d.rounded_rectangle([bx - W * 0.04 * scale, top, bx + W * 0.04 * scale, (off + 0.82 * scale) * H], radius=int(W * 0.015 * scale), fill=(34, 48, 74))
    d.line(pts, fill=color, width=lw, joint='curve')
    for p in pts[:-1]:
        d.ellipse([p[0] - lw / 2, p[1] - lw / 2, p[0] + lw / 2, p[1] + lw / 2], fill=color)
    x, y = pts[-1]
    r = lw * 1.25
    d.ellipse([x - r, y - r, x + r, y + r], fill=color if mono else BLUE)

def icon(size=1024):
    img = Image.new('RGB', (size, size), BG)
    glow = Image.new('RGB', (size, size), BG)
    ImageDraw.Draw(glow).ellipse([size * 0.2, size * 0.1, size * 0.95, size * 0.85], fill=(20, 52, 60))
    img = Image.blend(img, glow.filter(ImageFilter.GaussianBlur(size * 0.12)), 0.9)
    draw_mark(img)
    return img

icon().save('assets/icon.png')
icon().save('assets/splash-icon.png')
icon(48).save('assets/favicon.png')
Image.new('RGB', (512, 512), BG).save('assets/android-icon-background.png')
fg = Image.new('RGBA', (512, 512), (0, 0, 0, 0)); draw_mark(fg, scale=0.62); fg.save('assets/android-icon-foreground.png')
mono = Image.new('RGBA', (432, 432), (0, 0, 0, 0)); draw_mark(mono, scale=0.62, color=(255, 255, 255), mono=True); mono.save('assets/android-icon-monochrome.png')
print('icons written')
