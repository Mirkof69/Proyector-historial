"""La pantalla del ecógrafo no debe decidir el tipo de ecografía.

Primera versión del filtro (09/12/2026): 99,9 % en prueba, pero solo 66 % de
acierto en 221 ecografías obstétricas de la web; a un tercio las llamaba
«ginecológicas». Causa: las bases ginecológicas (MMOTU, miomas) son capturas
de pantalla completas, con letras de colores, escalas y calibradores; las
obstétricas vienen casi todas recortadas y limpias. La red aprendió «letras de
colores = ginecológica», y un ecógrafo de hospital exporta justamente así.

Corrección: a las obstétricas se les dibuja a veces una pantalla de ecógrafo
(abanico, textos, escalas, calibradores, Doppler) y a las ginecológicas se les
quita a veces recortando el centro. Así el marco deja de distinguir las clases
y solo queda la anatomía.
"""
from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw, ImageFont

COLORES_TEXTO = [(255, 235, 59), (255, 255, 255), (0, 230, 118), (64, 196, 255), (120, 140, 255), (255, 170, 0)]
ROTULOS = ["Gn -1", "C6 / M8", "FF3 / E2", "MI 0.5", "TIs 0.9", "TIb 3.0", "PL", "UB", "CX", "BPD", "HC", "AC",
           "FL", "4.2 cm", "3.36 cm", "Voluson E10", "31Hz", "2D", "53%", "HGen", "RS", "16cm", "AO 100%",
           "Frq low", "SRI II 3", "PRF 3.3kHz", "WMF 120 Hz", "Depth 62.8mm", "C5-1", "4C-RS", "01/01/2020",
           "10:37:06", "GA 32w1d", "EFW 1850g", "OB", "Abd", "Pelvis", "TV", "LOV", "ROV", "CY", "UT"]


def _fuente(tam: int):
    try:
        return ImageFont.load_default(size=tam)
    except TypeError:
        return ImageFont.load_default()


def abanico(img: Image.Image, rng: random.Random) -> Image.Image:
    """Recorta la imagen con forma de sector, como la sonda convexa."""
    w, h = img.size
    mascara = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mascara)
    radio = h * rng.uniform(1.05, 1.3)
    centro = (w / 2, -radio * rng.uniform(0.05, 0.2))
    apertura = rng.uniform(28, 40)
    d.pieslice((centro[0] - radio, centro[1] - radio, centro[0] + radio, centro[1] + radio),
               90 - apertura, 90 + apertura, fill=255)
    fondo = Image.new("RGB", (w, h), (0, 0, 0))
    return Image.composite(img, fondo, mascara)


def pantalla(img: Image.Image, rng: random.Random) -> Image.Image:
    """La imagen dentro de una pantalla de ecógrafo con sus rótulos."""
    if rng.random() < 0.4:
        img = abanico(img, rng)
    w, h = img.size
    escala = rng.uniform(1.1, 1.6)
    W, H = int(w * escala), int(h * rng.uniform(1.05, 1.35))
    espectro = rng.random() < 0.15
    if espectro:
        H = int(H * 1.5)
    lienzo = Image.new("RGB", (W, H), (0, 0, 0))
    x0, y0 = (W - w) // 2 + rng.randint(-(W - w) // 4, (W - w) // 4), rng.randint(0, max(1, (H - h) // 6))
    lienzo.paste(img, (x0, y0))
    d = ImageDraw.Draw(lienzo)
    tam = max(10, int(min(W, H) * rng.uniform(0.022, 0.04)))
    f = _fuente(tam)
    # rótulos en los márgenes y algunos sobre la imagen
    for _ in range(rng.randint(4, 14)):
        color = rng.choice(COLORES_TEXTO)
        if rng.random() < 0.7:
            x = rng.choice([rng.randint(2, max(3, x0 // 2 + 1)), rng.randint(min(W - 60, x0 + w), W - 40)])
            y = rng.randint(2, H - tam - 2)
        else:
            x, y = rng.randint(x0, x0 + max(1, w - 40)), rng.randint(y0, y0 + max(1, h - tam))
        d.text((x, y), rng.choice(ROTULOS), fill=color, font=f)
    # escala de profundidad con marcas
    if rng.random() < 0.7:
        xe = rng.choice([max(2, x0 - 15), min(W - 8, x0 + w + 8)])
        for k in range(rng.randint(8, 20)):
            yk = y0 + k * h / 20
            d.line((xe, yk, xe + (8 if k % 5 == 0 else 4), yk), fill=(230, 230, 230), width=2)
    # barra de grises
    if rng.random() < 0.5:
        xb = rng.choice([4, W - 14])
        for k in range(100):
            g = int(255 * k / 100)
            d.line((xb, 20 + k * 1.5, xb + 8, 20 + k * 1.5), fill=(g, g, g))
    # calibradores
    if rng.random() < 0.5:
        for _ in range(rng.randint(1, 3)):
            a = (rng.randint(x0, x0 + w), rng.randint(y0, y0 + h))
            b = (rng.randint(x0, x0 + w), rng.randint(y0, y0 + h))
            color = rng.choice(COLORES_TEXTO)
            for p in (a, b):
                d.line((p[0] - 6, p[1], p[0] + 6, p[1]), fill=color, width=2)
                d.line((p[0], p[1] - 6, p[0], p[1] + 6), fill=color, width=2)
            n = 20
            for k in range(0, n, 2):
                d.line((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n,
                        a[0] + (b[0] - a[0]) * (k + 1) / n, a[1] + (b[1] - a[1]) * (k + 1) / n), fill=color)
    # caja de Doppler color
    if rng.random() < 0.2:
        bw, bh = int(w * rng.uniform(0.2, 0.45)), int(h * rng.uniform(0.2, 0.4))
        bx, by = x0 + rng.randint(0, max(1, w - bw)), y0 + rng.randint(0, max(1, h - bh))
        d.rectangle((bx, by, bx + bw, by + bh), outline=(0, 200, 0), width=2)
        for _ in range(rng.randint(15, 60)):
            cx, cy = rng.randint(bx, bx + bw), rng.randint(by, by + bh)
            r = rng.randint(2, 7)
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=rng.choice([(220, 30, 30), (255, 140, 0), (30, 80, 230), (0, 200, 255)]))
    # espectro Doppler abajo
    if espectro:
        base = int(H * 0.82)
        d.line((0, base, W, base), fill=(200, 200, 200))
        periodo = rng.randint(35, 70)
        alto = int(H * rng.uniform(0.08, 0.14))
        for x in range(0, W, 2):
            fase = (x % periodo) / periodo
            v = alto * (math.sin(math.pi * fase / 0.35) if fase < 0.35 else 0.25 * (1 - fase))
            d.line((x, base, x, base - v), fill=(240, 190, 110))
    return lienzo


def recorte_central(img: Image.Image, rng: random.Random) -> Image.Image:
    """Quita la pantalla: queda la zona central de la ecografía."""
    w, h = img.size
    f = rng.uniform(0.55, 0.8)
    cw, ch = int(w * f), int(h * f)
    x, y = (w - cw) // 2 + rng.randint(-w // 20, w // 20), (h - ch) // 2 + rng.randint(-h // 20, h // 20)
    return img.crop((max(0, x), max(0, y), min(w, x + cw), min(h, y + ch)))


def neutralizar(img: Image.Image, clase: str, rng: random.Random) -> Image.Image:
    """Que el marco y el color no delaten la clase."""
    if clase == "obstetrica":
        if rng.random() < 0.55:
            img = pantalla(img, rng)
    elif clase == "ginecologica":
        if rng.random() < 0.4:
            img = recorte_central(img, rng)
        if rng.random() < 0.5:
            img = img.convert("L").convert("RGB")
        if rng.random() < 0.2:
            img = pantalla(img, rng)
    return img
