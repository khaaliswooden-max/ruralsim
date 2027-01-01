"""Takes the hospital's logo and place name off the wall in the entrance photograph, leaving the word HOSPITAL, so that the
film does not read as that hospital's endorsement. Brick from lower on the same wall covers them; nothing else is changed.
  python clear_sign.py front-original.jpg front.jpg"""
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

im = Image.open(sys.argv[1]).convert("RGB")
assert im.size == (3840, 2560), "expects the 3840-pixel version from Wikimedia Commons"
mask = Image.new("L", im.size)
d = ImageDraw.Draw(mask)
d.polygon([(1930, 981), (1960, 993), (1985, 996), (2040, 1005), (2040, 1052), (1972, 1049), (1938, 1053), (1931, 1047)], fill=255)
a = np.asarray(im, float)
ring = np.asarray(mask.filter(ImageFilter.MaxFilter(9))) > np.asarray(mask)
y, x = np.nonzero(ring)
score = {(dx, dy): np.abs(a[y, x] - a[y + dy, x + dx]).mean() for dx in range(-6, 7) for dy in range(100, 112)}
dx, dy = min(score, key=score.get)   # the shift at which the brick courses line up best around the edge
m = np.asarray(mask.filter(ImageFilter.GaussianBlur(1.2)), float)[..., None] / 255
out = a * (1 - m) + np.roll(a, (-dy, -dx), (0, 1)) * m
Image.fromarray(out.round().astype("uint8")).save(sys.argv[2], quality=97, subsampling=0)
