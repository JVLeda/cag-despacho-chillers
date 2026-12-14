# -*- coding: utf-8 -*-
"""Gera app/icone.ico (quadrado azul arredondado com um floco de neve)."""

from pathlib import Path

from PIL import Image, ImageDraw
import math

TAM = 256
img = Image.new("RGBA", (TAM, TAM), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([8, 8, TAM - 8, TAM - 8], radius=56, fill=(31, 111, 235, 255))
c = TAM / 2
for k in range(6):                       # 6 braços do floco
    a = math.pi / 3 * k
    x2, y2 = c + 80 * math.cos(a), c + 80 * math.sin(a)
    d.line([c, c, x2, y2], fill="white", width=14)
    for r, l in ((48, 26), (66, 20)):    # ramificações
        bx, by = c + r * math.cos(a), c + r * math.sin(a)
        for s in (-1, 1):
            b = a + s * math.pi / 4
            d.line([bx, by, bx + l * math.cos(b), by + l * math.sin(b)], fill="white", width=10)
d.ellipse([c - 14, c - 14, c + 14, c + 14], fill="white")
destino = Path(__file__).resolve().parents[1] / "app" / "icone.ico"
img.save(destino, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("ícone:", destino)
