"""Mide la decisión COMPLETA del filtro (red + umbrales), tal como la usa el
servicio de IA en cada pantalla y análisis, y la guarda en la ficha del modelo.

Pantallas y análisis medidos (los mismos que usa servicio-ia/app/routes.py):

    fetal       pestaña «Ecografía» (y cada red de medida fetal)
    intraparto  Partos → ángulo de progresión
    ovario      «Masa ovárica»        ovario-pco  «Ovario poliquístico»
    mioma       «Mioma uterino»

Por cada uno: qué parte de cada tipo de imagen se acepta, se acepta con aviso o
se rechaza, y con qué motivo. Además las ecografías obstétricas de la web
(otros equipos) de los casos que NO se usaron para entrenar.

Los umbrales se ELIGEN con la partición de validación (--barrido) y las cifras
que se guardan se MIDEN en la de prueba, que no se miró para elegirlos. La
mitad de prueba de la web sí se miró en los dos pasos: no es una prueba ciega.

    python evaluar_politica.py --barrido  # tabla de umbrales candidatos en VALIDACIÓN (no guarda)
    python evaluar_politica.py            # mide en PRUEBA con los umbrales del servicio y guarda
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import torch

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parents[2] / "servicio-ia"))
import entrenar as e  # noqa: E402
from app.filtro_imagen import UMBRALES, decidir  # noqa: E402

#: análisis → (ámbito de la pantalla, clase de imagen que le corresponde)
PANTALLAS = {"fetal": ("obstetrica", "obstetrica"), "intraparto": ("obstetrica", "intraparto"),
             "ovario": ("ginecologica", "ovario"), "ovario-pco": ("ginecologica", "ovario"),
             "mioma": ("ginecologica", "utero")}
ECOGRAFIAS = ("obstetrica", "intraparto", "ovario", "utero")
ACEPTADA = ("aceptada", "aceptada_con_aviso")


def resultado(p: np.ndarray, analisis: str, umbrales: dict) -> str:
    ambito = PANTALLAS[analisis][0]
    d = decidir(dict(zip(e.CLASES, map(float, p))), ambito, {"ambito_de": e.AMBITO_DE, "umbrales": umbrales},
                analisis)
    if d["codigo"]:
        return d["codigo"]
    return "aceptada_con_aviso" if d["avisos"] else "aceptada"


def resumen(probs: np.ndarray, analisis: str, umbrales: dict) -> dict:
    c = Counter(resultado(p, analisis, umbrales) for p in probs)
    n = len(probs)
    return {"n": n, **{k: round(v / n, 4) for k, v in sorted(c.items())}}


def tasa(probs, analisis, umbrales, aceptar: bool) -> float:
    r = [resultado(p, analisis, umbrales) for p in probs]
    return sum((x in ACEPTADA) == aceptar for x in r) / max(len(r), 1)


@torch.no_grad()
def grupos_de(red, particion: str) -> dict[str, np.ndarray]:
    df = e.clase_fina(pd.read_csv(e.SALIDAS / "catalogo.csv"))
    te = df[df.particion == particion]
    grupos = {c: e._clasificar_rutas(red, list(te[te.clase == c].ruta)) for c in ECOGRAFIAS}
    fotos = te[te.clase == "no_ecografia"].sample(800, random_state=e.SEMILLA)
    grupos["no_ecografia"] = e._clasificar_rutas(red, list(fotos.ruta))
    # ilegibles: ecografías de la partición con daño fuerte (semilla fija)
    eco = te[te.clase != "no_ecografia"].sample(600, random_state=e.SEMILLA)
    rng = random.Random(e.SEMILLA)
    xs = [e.a_tensor(e.a_entrada(e.dano_fuerte(e.cargar(r), rng)[0])) for r in eco.ruta]
    probs = []
    for i in range(0, len(xs), 64):
        with torch.autocast("cuda", dtype=torch.float16):
            probs.append(torch.softmax(red(torch.stack(xs[i:i + 64]).cuda()).float(), 1).cpu().numpy())
    grupos["ilegible"] = np.concatenate(probs)
    w = e.web_dividida()  # solo los casos de la web que NO se usaron para entrenar
    grupos["web_obstetrica"] = e._clasificar_rutas(red, list(w.loc[w.particion == "web_prueba", "ruta"]))
    return grupos


def indicadores(grupos: dict, u: dict) -> dict:
    """Las cifras que deben llegar al 90 %: la imagen correcta se acepta y la incorrecta se rechaza."""
    acepta, rechaza = {}, {}
    for analisis, (_, propia) in PANTALLAS.items():
        acepta[analisis] = round(tasa(grupos[propia], analisis, u, True), 4)
        for g in ECOGRAFIAS:
            if g != propia:
                rechaza[f"{g}_en_{analisis}"] = round(tasa(grupos[g], analisis, u, False), 4)
    return {"acepta_la_correcta": acepta, "rechaza_la_incorrecta": rechaza,
            "min_acepta_la_correcta": min(acepta.values()), "min_rechaza_la_incorrecta": min(rechaza.values()),
            "web_aceptada_en_fetal": round(tasa(grupos["web_obstetrica"], "fetal", u, True), 4),
            "ilegible_rechazada": round(tasa(grupos["ilegible"], "fetal", u, False), 4),
            "no_ecografia_rechazada": round(tasa(grupos["no_ecografia"], "fetal", u, False), 4)}


@torch.no_grad()
def main():
    paquete = torch.load(e.MODELOS / "filtro_imagen.pth", weights_only=True)
    assert paquete["meta"].get("version", 2) >= 3, "Este script mide el filtro de 6 clases (v3 o posterior)."
    red = e.crear_red(False)
    red.load_state_dict(paquete["estado"])
    red.eval().cuda()

    if "--barrido" in sys.argv:
        grupos = grupos_de(red, "validacion")
        for t_amb in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
            for t_sub in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
                u = UMBRALES | {"rechazo_otro_ambito": t_amb, "rechazo_otro_analisis": t_sub}
                i = indicadores(grupos, u)
                print(t_amb, t_sub, {k: v for k, v in i.items() if not isinstance(v, dict)}, flush=True)
        return

    grupos = grupos_de(red, "prueba")
    politica = {"umbrales": UMBRALES,
                "nota": "Umbrales elegidos con la partición de validación (y mirando la prueba de la web); "
                        "estas cifras son de la partición de PRUEBA, que no se miró para elegirlos.",
                "indicadores": indicadores(grupos, UMBRALES),
                "por_analisis": {a: {g: resumen(p, a, UMBRALES) for g, p in grupos.items()
                                     if g != "web_obstetrica" or a == "fetal"}
                                 for a in PANTALLAS}}
    print(json.dumps(politica, ensure_ascii=False, indent=1))
    meta = paquete["meta"]
    meta["umbrales"] = UMBRALES
    meta["politica"] = politica
    meta.pop("umbral_confianza", None)
    torch.save({"estado": paquete["estado"], "meta": meta}, e.MODELOS / "filtro_imagen.pth")
    texto = json.dumps(meta, ensure_ascii=False, indent=2)
    (e.MODELOS / "filtro_imagen.json").write_text(texto, encoding="utf-8")
    (e.SALIDAS / "ficha.json").write_text(texto, encoding="utf-8")


if __name__ == "__main__":
    main()
