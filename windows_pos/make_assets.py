"""Generates assets/logo.png and assets/icon.ico (run once; the results are already included)."""
import os

from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
os.makedirs(OUT, exist_ok=True)


def font(size):
    for f in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


img = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((16, 16, 496, 496), radius=110, fill=(0, 103, 192, 255))
x = 96
for w in (14, 6, 22, 8, 14, 6, 28, 8, 12, 20, 6, 14):
    d.rectangle((x, 90, x + w, 270), fill=(255, 255, 255, 255))
    x += w + 10
d.text((256, 380), "TRD", font=font(150), fill=(255, 255, 255, 255), anchor="mm")
img.save(os.path.join(OUT, "logo.png"))
img.save(os.path.join(OUT, "icon.ico"), sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("assets created in", OUT)
