"""Dibuja el ícono (cuatro teclas de un switcher) en los tamaños que pide iconutil."""
import os
import sys

from PIL import Image, ImageDraw

d = sys.argv[1]
os.makedirs(d, exist_ok=True)
S = 2
im = Image.new("RGBA", (1024 * S, 1024 * S))
p = ImageDraw.Draw(im)
r = lambda c, rad, col: p.rounded_rectangle([v * S for v in c], rad * S, fill=col)
r((100, 100, 924, 924), 185, "#24282b")
r((124, 124, 900, 900), 165, "#33383b")
for x, y, c, luz in ((200, 210, "#e23b2e", "#f4776c"), (524, 210, "#4a5054", "#646b70"),
                     (200, 526, "#4a5054", "#646b70"), (524, 526, "#35b558", "#7fdd98")):
    r((x, y + 14, x + 300, y + 294), 46, "#17191b")
    r((x, y, x + 300, y + 280), 46, luz)
    r((x, y + 7, x + 300, y + 280), 46, c)
if sys.argv[2:] == ["colombia"]:
    E = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "poderoso", "ediciones", "colombia")
    im = Image.new("RGBA", (1024 * S, 1024 * S))
    p = ImageDraw.Draw(im)
    r((100, 100, 924, 924), 185, "#0d3330")
    r((130, 130, 894, 894), 158, "#e3b04b")
    r((138, 138, 886, 886), 150, "#fef8ee")
    ave = Image.open(os.path.join(E, "ave.png")).convert("RGBA")
    ave = ave.resize((620 * S, round(620 * S * ave.height / ave.width)), Image.LANCZOS)
    im.alpha_composite(ave, ((im.width - ave.width) // 2, (im.height - ave.height) // 2))
for n in (16, 32, 128, 256, 512):
    im.resize((n, n), Image.LANCZOS).save(f"{d}/icon_{n}x{n}.png")
    im.resize((n * 2, n * 2), Image.LANCZOS).save(f"{d}/icon_{n}x{n}@2x.png")
