"""Cómo se estropea una ecografía hasta volverse ilegible, y cómo se estropea poco.

La clase «ilegible» no existe en ningún conjunto público: se fabrica a partir de
ecografías reales aplicándoles daños FUERTES (pixelado, desenfoque, compresión
extrema, casi negra, ruido). Las ecografías legibles reciben, en cambio, daños
LEVES (lo que hace un celular al fotografiar la pantalla o un WhatsApp al
comprimir), para que la red no confunda «un poco peor» con «ilegible».

Entre los dos rangos queda una franja que no se entrena a propósito: ahí la red
decide sola, y la prueba mide dónde corta (ver la curva en la ficha del modelo).
"""
from __future__ import annotations

import io
import random

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

#: Tipos de daño fuerte (el nombre se guarda en el catálogo de prueba).
DANOS_FUERTES = ("pixelado", "desenfoque", "compresion", "oscura", "ruido")


def _jpeg(img: Image.Image, calidad: int) -> Image.Image:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=int(calidad))
    buf.seek(0)
    return Image.open(buf).convert(img.mode)


def _ruido(img: Image.Image, sigma: float, rng: random.Random) -> Image.Image:
    a = np.asarray(img, dtype=np.float32)
    gen = np.random.default_rng(rng.randrange(2**31))
    a = a + gen.normal(0, sigma, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), img.mode)


def pixelar(img: Image.Image, lado_mayor: int, vecino: bool = True) -> Image.Image:
    """Reduce la imagen a `lado_mayor` píxeles y la vuelve a ampliar."""
    w, h = img.size
    escala = lado_mayor / max(w, h)
    chica = img.resize((max(1, round(w * escala)), max(1, round(h * escala))), Image.BILINEAR)
    return chica.resize((w, h), Image.NEAREST if vecino else Image.BILINEAR)


def dano_fuerte(img: Image.Image, rng: random.Random, tipo: str | None = None) -> tuple[Image.Image, str]:
    """Una ecografía que un especialista no podría leer."""
    tipo = tipo or rng.choice(DANOS_FUERTES)
    w, h = img.size
    lado = max(w, h)
    if tipo == "pixelado":
        out = pixelar(img, rng.randint(20, 56), vecino=rng.random() < 0.6)
    elif tipo == "desenfoque":
        out = img.filter(ImageFilter.GaussianBlur(radius=lado * rng.uniform(0.025, 0.06)))
    elif tipo == "compresion":
        out = _jpeg(pixelar(img, rng.randint(48, 80), vecino=False), rng.randint(1, 4))
    elif tipo == "oscura":
        factor = rng.uniform(0.03, 0.08)
        out = ImageEnhance.Brightness(ImageEnhance.Contrast(img).enhance(factor)).enhance(rng.uniform(0.15, 0.5))
        out = _ruido(out, rng.uniform(1, 4), rng)
    else:  # ruido
        base = img.filter(ImageFilter.GaussianBlur(radius=lado * 0.004))
        out = _ruido(base, rng.uniform(85, 130), rng)
    return out, tipo


def dano_leve(img: Image.Image, rng: random.Random) -> Image.Image:
    """Lo que le pasa a una ecografía real que se sigue leyendo bien."""
    out = img
    w, h = out.size
    if rng.random() < 0.5:  # resolución modesta (foto de pantalla, captura reducida)
        out = pixelar(out, rng.randint(200, 420), vecino=False)
    if rng.random() < 0.35:
        out = out.filter(ImageFilter.GaussianBlur(radius=max(w, h) * rng.uniform(0.0, 0.007)))
    if rng.random() < 0.5:
        out = _jpeg(out, rng.randint(25, 92))
    if rng.random() < 0.5:
        out = ImageEnhance.Brightness(out).enhance(rng.uniform(0.75, 1.25))
        out = ImageEnhance.Contrast(out).enhance(rng.uniform(0.75, 1.3))
    if rng.random() < 0.25:
        out = _ruido(out, rng.uniform(2, 12), rng)
    return out
