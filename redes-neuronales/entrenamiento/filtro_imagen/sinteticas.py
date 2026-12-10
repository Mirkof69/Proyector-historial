"""Imágenes que NO son ecografías y que un usuario podría subir por error:
documentos escaneados, capturas de pantalla, tablas y gráficos.

Las fotografías de la clase «no es ecografía» son reales (Imagenette). Estas
se dibujan porque no hay un conjunto público de «capturas de un sistema
clínico»; son un sustituto y así se declara en la ficha del modelo.
"""
from __future__ import annotations

import random
import string
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PALABRAS = ("paciente historia clinica control prenatal presion arterial semana gestacion fecha "
            "resultado laboratorio hemoglobina glucosa receta dosis frecuencia medico firma "
            "informe ecografia cita consultorio hospital la paz bolivia total observaciones").split()


def _fuente(rng: random.Random, tam: int):
    try:
        return ImageFont.load_default(size=tam)
    except TypeError:  # Pillow antiguo
        return ImageFont.load_default()


def _texto(rng: random.Random, n: int) -> str:
    return " ".join(rng.choice(PALABRAS) for _ in range(n)).capitalize()


def documento(rng: random.Random, w: int, h: int) -> Image.Image:
    fondo = rng.choice([(255, 255, 255), (250, 248, 240), (235, 235, 235)])
    img = Image.new("RGB", (w, h), fondo)
    d = ImageDraw.Draw(img)
    tinta = rng.choice([(20, 20, 20), (30, 30, 90), (60, 60, 60)])
    y = rng.randint(10, 40)
    tam = rng.randint(11, 22)
    f = _fuente(rng, tam)
    while y < h - 20:
        if rng.random() < 0.15:
            d.line((20, y, w - 20, y), fill=tinta, width=1)
        else:
            d.text((rng.randint(15, 40), y), _texto(rng, rng.randint(3, 12)), fill=tinta, font=f)
        y += tam + rng.randint(4, 14)
    return img


def tabla(rng: random.Random, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    filas, cols = rng.randint(5, 18), rng.randint(3, 7)
    f = _fuente(rng, rng.randint(10, 16))
    cabecera = rng.choice([(200, 30, 30), (30, 60, 140), (40, 40, 40), (0, 120, 110)])
    alto, ancho = h / filas, w / cols
    for i in range(filas):
        for j in range(cols):
            caja = (j * ancho, i * alto, (j + 1) * ancho, (i + 1) * alto)
            d.rectangle(caja, outline=(120, 120, 120), fill=cabecera if i == 0 else None)
            t = rng.choice(PALABRAS) if i == 0 or rng.random() < 0.4 else str(rng.randint(1, 999))
            d.text((caja[0] + 4, caja[1] + 3), t, fill=(255, 255, 255) if i == 0 else (20, 20, 20), font=f)
    return img


def grafico(rng: random.Random, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), rng.choice([(255, 255, 255), (20, 24, 30)]))
    d = ImageDraw.Draw(img)
    ejes = (120, 120, 120)
    d.line((40, h - 40, w - 20, h - 40), fill=ejes, width=2)
    d.line((40, 20, 40, h - 40), fill=ejes, width=2)
    n = rng.randint(4, 14)
    paso = (w - 80) / n
    color = tuple(rng.randint(30, 230) for _ in range(3))
    if rng.random() < 0.5:
        for i in range(n):
            alto = rng.randint(20, h - 80)
            d.rectangle((50 + i * paso, h - 40 - alto, 50 + i * paso + paso * 0.6, h - 40), fill=color)
    else:
        puntos = [(50 + i * paso, rng.randint(30, h - 60)) for i in range(n)]
        d.line(puntos, fill=color, width=3)
    return img


def pantalla(rng: random.Random, w: int, h: int) -> Image.Image:
    oscuro = rng.random() < 0.5
    img = Image.new("RGB", (w, h), (18, 22, 28) if oscuro else (245, 246, 248))
    d = ImageDraw.Draw(img)
    panel = (28, 34, 42) if oscuro else (255, 255, 255)
    acento = rng.choice([(80, 170, 190), (60, 120, 220), (200, 60, 60), (90, 160, 90)])
    d.rectangle((0, 0, w // 6, h), fill=(24, 28, 36) if oscuro else (230, 232, 236))
    f = _fuente(rng, rng.randint(11, 16))
    for _ in range(rng.randint(3, 8)):
        x0, y0 = rng.randint(w // 6 + 10, w - 120), rng.randint(10, h - 80)
        x1, y1 = min(w - 10, x0 + rng.randint(80, 300)), min(h - 10, y0 + rng.randint(40, 160))
        d.rounded_rectangle((x0, y0, x1, y1), radius=6, fill=panel, outline=acento if rng.random() < 0.3 else None)
        d.text((x0 + 8, y0 + 6), _texto(rng, rng.randint(2, 5)), fill=(220, 220, 220) if oscuro else (30, 30, 30), font=f)
    for i in range(rng.randint(4, 10)):
        d.text((10, 20 + i * 28), rng.choice(PALABRAS).capitalize(), fill=acento, font=f)
    return img


def generar(carpeta: Path, n: int, semilla: int = 7) -> list[Path]:
    carpeta.mkdir(parents=True, exist_ok=True)
    rng = random.Random(semilla)
    rutas = []
    tipos = (documento, tabla, grafico, pantalla)
    for i in range(n):
        w, h = rng.randint(320, 1000), rng.randint(240, 800)
        img = tipos[i % len(tipos)](rng, w, h)
        if rng.random() < 0.3:
            img = img.convert("L").convert("RGB")  # escaneo en gris: sin color también es «no ecografía»
        nombre = f"{tipos[i % len(tipos)].__name__}_{i:05d}_{''.join(rng.choices(string.ascii_lowercase, k=4))}.png"
        ruta = carpeta / nombre
        img.save(ruta)
        rutas.append(ruta)
    return rutas
