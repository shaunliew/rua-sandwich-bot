"""crop.py TAG X0 Y0 X1 Y1 [SCALE]: enlarge a region of TAG_overhead.jpg with a pixel grid in original coords."""
import sys
from PIL import Image, ImageDraw
tag, x0, y0, x1, y1 = sys.argv[1], *map(int, sys.argv[2:6])
k = float(sys.argv[6]) if len(sys.argv) > 6 else 2.5
im = Image.open(f"{tag}_overhead.jpg").crop((x0, y0, x1, y1))
im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
d = ImageDraw.Draw(im)
for gx in range((x0 // 50 + 1) * 50, x1, 50):
    d.line([((gx - x0) * k, 0), ((gx - x0) * k, im.height)], fill=(0, 120, 255), width=1); d.text(((gx - x0) * k + 2, 2), str(gx), fill=(0, 0, 255))
for gy in range((y0 // 50 + 1) * 50, y1, 50):
    d.line([(0, (gy - y0) * k), (im.width, (gy - y0) * k)], fill=(0, 120, 255), width=1); d.text((2, (gy - y0) * k + 2), str(gy), fill=(0, 0, 255))
im.save(f"{tag}_crop.jpg")
