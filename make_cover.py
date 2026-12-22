"""Draw each feed's cover art (site/<court>/cover.png). Run again after adding a court."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from courts import COURTS

S = 1400
GOLD = "#d9b45a"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def cover(court):
    img = Image.new("RGB", (S, S), court.color)
    d = ImageDraw.Draw(img)
    d.rectangle([60, 60, S - 60, S - 60], outline=GOLD, width=10)
    # simple columns motif
    cx, top = S // 2, 250
    d.polygon([(cx - 260, top + 110), (cx, top), (cx + 260, top + 110)], fill=GOLD)
    for i in range(5):
        x = cx - 220 + i * 110
        d.rectangle([x - 22, top + 135, x + 22, top + 360], fill=GOLD)
    d.rectangle([cx - 280, top + 375, cx + 280, top + 405], fill=GOLD)

    def center(text, y, path, size, fill):
        font = ImageFont.truetype(path, size)
        while d.textlength(text, font=font) > S - 240:
            size -= 5
            font = ImageFont.truetype(path, size)
        d.text(((S - d.textlength(text, font=font)) / 2, y), text, font=font, fill=fill)

    first, second = court.name.upper().split()
    center(first, 760, SERIF, 170, "white")
    center(second, 950, SERIF, 170, "white")
    center("ORAL ARGUMENTS", 1170, SANS, 78, GOLD)
    out = Path(__file__).resolve().parent / "site" / court.folder / "cover.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)


for court in COURTS:
    cover(court)
