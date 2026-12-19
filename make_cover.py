"""One-off: draw the podcast cover art (site/cover.png)."""
from PIL import Image, ImageDraw, ImageFont
S = 1400
img = Image.new("RGB", (S, S), "#1f3b2d")
d = ImageDraw.Draw(img)
gold = "#d9b45a"
d.rectangle([60, 60, S - 60, S - 60], outline=gold, width=10)
serif = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
sans = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
# simple columns motif
cx, top = S // 2, 250
d.polygon([(cx - 260, top + 110), (cx, top), (cx + 260, top + 110)], fill=gold)
for i in range(5):
    x = cx - 220 + i * 110
    d.rectangle([x - 22, top + 135, x + 22, top + 360], fill=gold)
d.rectangle([cx - 280, top + 375, cx + 280, top + 405], fill=gold)
def center(text, y, font, fill):
    w = d.textlength(text, font=font)
    d.text(((S - w) / 2, y), text, font=font, fill=fill)
center("NINTH", 760, ImageFont.truetype(serif, 170), "white")
center("CIRCUIT", 950, ImageFont.truetype(serif, 170), "white")
center("ORAL ARGUMENTS", 1170, ImageFont.truetype(sans, 78), gold)
img.save("site/cover.png", optimize=True)
