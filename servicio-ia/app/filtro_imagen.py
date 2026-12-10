"""Filtro de entrada: antes de medir, ¿la imagen es del tipo correcto y se lee?

Una red EfficientNet-B0 (entrenamiento/filtro_imagen/entrenar.py) clasifica
cada imagen en ecografía obstétrica fetal, intraparto, de ovario, de útero, no
es ecografía o ilegible (borrosa, pixelada, oscura o con ruido). Cada pantalla
dice qué tipo acepta (su «ámbito»: obstétrica o ginecológica) y, si se sabe,
qué análisis se pidió (fetal, intraparto, ovario, mioma, ovario-pco). La imagen
que no corresponde se rechaza con el motivo y dónde analizarla.

Además hay una regla fija: una imagen con menos de 100 píxeles en su lado
menor no se analiza (no hay red que lea eso).
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Any

import numpy as np
from PIL import Image

from .config import MODELS_DIR, huella_sha256

logger = logging.getLogger(__name__)

ARCHIVO_FILTRO = "filtro_imagen"
AMBITOS = ("obstetrica", "ginecologica")
RESOLUCION_MINIMA_PX = 100
RESOLUCION_RECOMENDADA_PX = 256

#: Dónde se analiza cada tipo de ecografía (lo que lee el usuario).
DONDE = {
    "obstetrica": "Análisis CNN (IA) → pestaña «Ecografía»",
    "intraparto": "Partos → abra el parto → «Trabajo de parto» → Partograma → «Subir imagen y medir»",
    "ovario": "la pestaña «Ecografía ginecológica» → «Masa ovárica» u «Ovario poliquístico»",
    "utero": "la pestaña «Ecografía ginecológica» → «Mioma uterino»",
    "ginecologica": "la pestaña «Ecografía ginecológica»",
}
#: análisis pedido → clase de imagen que necesita su red.
CLASE_DEL_ANALISIS = {"fetal": "obstetrica", "intraparto": "intraparto", "ovario": "ovario",
                      "ovario-pco": "ovario", "mioma": "utero"}
ANALISIS = tuple(CLASE_DEL_ANALISIS)
NOMBRE_CLASE = {"obstetrica": "ecografía fetal", "intraparto": "ecografía intraparto",
                "ovario": "ecografía de ovario", "utero": "ecografía de útero",
                "ginecologica": "ecografía ginecológica", "no_ecografia": "no es una ecografía",
                "ilegible": "imagen ilegible"}

#: código → (título, recomendación por defecto). El mensaje concreto se arma con los datos.
RECHAZOS: dict[str, tuple[str, str]] = {
    "resolucion_insuficiente": (
        "Resolución demasiado baja",
        "Exporte la imagen desde el ecógrafo (PNG o DICOM) en su tamaño original, sin recortarla ni reducirla.",
    ),
    "imagen_ilegible": (
        "Imagen borrosa o pixelada",
        "Vuelva a capturar la ecografía con buen enfoque, o súbala en su resolución original "
        "(no una foto de la pantalla ni una captura reducida).",
    ),
    "no_es_ecografia": ("No es una ecografía", "Suba la imagen exportada del ecógrafo (PNG, JPG o DICOM)."),
    "es_ginecologica": ("Es una ecografía ginecológica", f"Analícela en {DONDE['ginecologica']}."),
    "es_obstetrica": ("Es una ecografía obstétrica", f"Analícela en {DONDE['obstetrica']}."),
    "es_fetal": ("Es una ecografía fetal", f"Analícela en {DONDE['obstetrica']}."),
    "es_intraparto": ("Es una ecografía intraparto", f"Analícela en {DONDE['intraparto']}."),
    "es_ovario": ("Es una ecografía de ovario", f"Analícela en {DONDE['ovario']}."),
    "es_utero": ("Es una ecografía de útero", f"Analícela en {DONDE['utero']}."),
    "ecografia_desconocida": ("Ecografía no reconocida",
                              "Use una imagen con el corte completo, sin recortes ni texto encima."),
}
#: clase detectada → código cuando es del mismo ámbito pero de otro análisis.
CODIGO_DE_CLASE = {"obstetrica": "es_fetal", "intraparto": "es_intraparto", "ovario": "es_ovario",
                   "utero": "es_utero"}


class ImagenRechazada(Exception):
    """La imagen no corresponde al análisis pedido; `detalle` va al usuario."""

    def __init__(self, detalle: dict):
        super().__init__(detalle["mensaje"])
        self.detalle = detalle


def _rgb(imagen) -> Image.Image:
    img = imagen if isinstance(imagen, Image.Image) else Image.fromarray(np.asarray(imagen))
    return img.convert("RGB")


def a_entrada(img: Image.Image, lado: int) -> Image.Image:
    """Rellenar a cuadrado sin deformar y reducir (igual que en el entrenamiento)."""
    w, h = img.size
    mayor = max(w, h)
    lienzo = Image.new("RGB", (mayor, mayor), (0, 0, 0))
    lienzo.paste(img, ((mayor - w) // 2, (mayor - h) // 2))
    return lienzo.resize((lado, lado), Image.BILINEAR)


#: Umbrales por defecto; los medidos viajan en la ficha del modelo.
UMBRALES = {"rechazo_otro_ambito": 0.8, "rechazo_otro_analisis": 0.5, "rechazo_no_ecografia": 0.9,
            "desconocida": 0.2}
OTRO = {"obstetrica": "ginecologica", "ginecologica": "obstetrica"}
NOMBRE = {"obstetrica": "obstétrica", "ginecologica": "ginecológica"}
#: Modelo v2 (4 clases): cada clase ya es su ámbito.
AMBITO_DE_V2 = {"obstetrica": "obstetrica", "ginecologica": "ginecologica"}


def por_ambito(p: dict[str, float], ambito_de: dict[str, str]) -> dict[str, float]:
    """Suma las probabilidades de las clases de cada ámbito (obstétrica = fetal + intraparto…)."""
    s = {a: 0.0 for a in AMBITOS}
    for clase, v in p.items():
        if clase in ambito_de:
            s[ambito_de[clase]] += v
    return s


def _mas_probable(p: dict[str, float], ambito: str, ambito_de: dict[str, str]) -> str:
    """La clase más probable dentro de un ámbito (para decir a qué análisis va)."""
    clases = [c for c, a in ambito_de.items() if a == ambito and c in p]
    return max(clases, key=p.get) if clases else ambito


def decidir(p: dict[str, float], ambito: str, meta: dict, analisis: str | None = None) -> dict:
    """Qué hacer con las probabilidades del filtro. Devuelve el código de
    rechazo (o None), el mensaje, a qué tipo de análisis va («destino») y los
    avisos si se acepta.

    1. Ilegible o no ecografía: se rechaza.
    2. Del otro ámbito (ginecológica en la pantalla obstétrica, o al revés): se
       rechaza si su probabilidad llega a `rechazo_otro_ambito`, y se dice a qué
       pantalla y análisis va.
    3. Del mismo ámbito pero de otro análisis (una intraparto en la pantalla
       fetal, un ovario en «Mioma uterino»…): igual, con `rechazo_otro_analisis`
       (proporción dentro del ámbito).
    4. Si la red duda sin llegar a esos umbrales, se analiza y se avisa.
    """
    u = UMBRALES | meta.get("umbrales", {})
    ambito_de = meta.get("ambito_de") or AMBITO_DE_V2
    otro = OTRO[ambito]
    clase = max(p, key=p.get)
    s = por_ambito(p, ambito_de)
    if clase == "ilegible":
        return {"codigo": "imagen_ilegible", "mensaje": "No se distinguen las estructuras de la imagen."}
    if p.get("no_ecografia", 0.0) >= u["rechazo_no_ecografia"]:
        return {"codigo": "no_es_ecografia",
                "mensaje": "La imagen parece una fotografía, un documento o una captura de pantalla."}
    if s[otro] >= u["rechazo_otro_ambito"]:
        return {"codigo": "es_ginecologica" if otro == "ginecologica" else "es_obstetrica",
                "mensaje": "Este análisis es para otro tipo de ecografía.",
                "destino": _mas_probable(p, otro, ambito_de)}
    # «Desconocida»: no se parece ni a esta pantalla ni a la otra (la duda está
    # entre «no es ecografía» e «ilegible», sin llegar a ninguno de los dos).
    if s[ambito] < u["desconocida"] and s[otro] < 0.5:
        if clase == "no_ecografia":  # lo más probable es que no sea ecografía: se dice así
            return {"codigo": "no_es_ecografia",
                    "mensaje": "La imagen parece una fotografía, un documento o una captura de pantalla."}
        return {"codigo": "ecografia_desconocida", "mensaje": "No se reconoce con seguridad qué muestra la imagen."}
    esperada = CLASE_DEL_ANALISIS.get(analisis or "")
    if esperada and esperada in p and s[ambito] > 0:
        # Dentro del ámbito: ¿es la imagen que necesita la red del análisis pedido?
        hermanas = {c: v for c, v in p.items() if ambito_de.get(c) == ambito and c != esperada}
        if hermanas:
            mejor = max(hermanas, key=hermanas.get)
            if hermanas[mejor] / s[ambito] >= u["rechazo_otro_analisis"]:
                return {"codigo": CODIGO_DE_CLASE[mejor],
                        "mensaje": f"Este análisis necesita una {NOMBRE_CLASE[esperada]}.", "destino": mejor}
    avisos = []
    if s[otro] > s[ambito]:
        avisos.append(f"Podría ser una ecografía {NOMBRE[otro]} ({s[otro]:.0%}): compruebe que corresponde a "
                      "esta pantalla.")
    elif clase == "no_ecografia":
        avisos.append(f"Podría no ser una ecografía ({p['no_ecografia']:.0%}): compruebe la imagen.")
    return {"codigo": None, "avisos": avisos}


class FiltroImagen:
    def __init__(self, carpeta=MODELS_DIR):
        self.carpeta = carpeta
        self._red: tuple[Any, dict] | None = None
        self._cerrojo = threading.Lock()
        self._dispositivo = "cpu"

    def disponible(self) -> bool:
        return (self.carpeta / f"{ARCHIVO_FILTRO}.pth").exists()

    def ficha(self) -> dict | None:
        ruta = self.carpeta / f"{ARCHIVO_FILTRO}.json"
        return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None

    def estado(self) -> dict:
        f = self.ficha() or {}
        m = f.get("metricas", {})
        claves = ("imagenes_prueba", "exactitud", "exactitud_ic95", "exactitud_ambito", "exactitud_ambito_ic95",
                  "f1_macro", "por_clase")
        return {ARCHIVO_FILTRO: {
            "disponible": self.disponible(),
            "metricas_prueba": ({k: m.get(k) for k in claves} | {"politica": f.get("politica")}) if m else None,
            "sha256": huella_sha256(self.carpeta / f"{ARCHIVO_FILTRO}.pth"),
        }}

    def _cargar(self):
        with self._cerrojo:
            if self._red is not None:
                return self._red
            import timm
            import torch

            ruta = self.carpeta / f"{ARCHIVO_FILTRO}.pth"
            if not ruta.exists():
                raise FileNotFoundError(f"Falta el filtro de imágenes ({ruta.name}).")
            self._dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
            paquete = torch.load(ruta, map_location=self._dispositivo, weights_only=True)
            meta = paquete["meta"]
            red = timm.create_model(meta["arquitectura"], pretrained=False, num_classes=len(meta["clases"]))
            red.load_state_dict(paquete["estado"])
            red.eval().to(self._dispositivo)
            self._red = (red, meta)
            logger.info("Filtro de imágenes cargado en %s (%d clases)", self._dispositivo, len(meta["clases"]))
            return self._red

    def probabilidades(self, imagen) -> dict[str, float]:
        import torch

        red, meta = self._cargar()
        img = a_entrada(_rgb(imagen), meta["lado"])
        x = torch.from_numpy(np.asarray(img, dtype=np.float32) / 255.0).permute(2, 0, 1)
        x = (x - torch.tensor(meta["media"])[:, None, None]) / torch.tensor(meta["desv"])[:, None, None]
        with torch.inference_mode():
            p = torch.softmax(red(x.unsqueeze(0).to(self._dispositivo)).float(), 1).cpu().numpy()[0]
        return {c: round(float(v), 4) for c, v in zip(meta["clases"], p)}

    def revisar(self, imagen, ambito: str, analisis: str | None = None) -> dict:
        """Revisión de la imagen para un ámbito (y, si se da, un análisis). No lanza: devuelve `aceptada`."""
        if ambito not in AMBITOS:
            raise ValueError(f"Ámbito desconocido: {ambito}")
        if analisis is not None and analisis not in ANALISIS:
            raise ValueError(f"Análisis desconocido: {analisis}")
        img = _rgb(imagen)
        w, h = img.size
        base = {"ambito": ambito, "analisis": analisis, "ancho_px": w, "alto_px": h, "avisos": []}
        if min(w, h) < RESOLUCION_MINIMA_PX:
            return base | self._rechazo(
                "resolucion_insuficiente",
                f"La imagen mide {w}×{h} píxeles; se necesitan al menos {RESOLUCION_MINIMA_PX} por lado "
                f"(recomendado {RESOLUCION_RECOMENDADA_PX} o más).")
        if not self.disponible():
            return base | {"aceptada": True, "revisada": False,
                           "avisos": ["El filtro de imágenes no está instalado: no se comprobó el tipo de imagen."]}
        p = self.probabilidades(img)
        meta = self._red[1] if self._red else {}
        ambito_de = meta.get("ambito_de") or AMBITO_DE_V2
        clase = max(p, key=p.get)
        base |= {"revisada": True, "tipo_detectado": clase, "confianza": p[clase], "probabilidades": p,
                 "probabilidad_por_ambito": {a: round(v, 4) for a, v in por_ambito(p, ambito_de).items()},
                 "descripcion_tipo": NOMBRE_CLASE.get(clase, clase)}
        if clase in DONDE:
            base["donde_analizar"] = DONDE[clase]
        if min(w, h) < RESOLUCION_RECOMENDADA_PX:
            base["avisos"].append(f"Resolución baja ({w}×{h} px): las medidas pueden ser menos precisas.")
        decision = decidir(p, ambito, meta, analisis)
        if decision["codigo"]:
            destino = decision.get("destino")
            r = base | self._rechazo(decision["codigo"], decision["mensaje"],
                                     f"Analícela en {DONDE[destino]}." if destino in DONDE else None)
            if destino in DONDE:
                r["donde_analizar"] = DONDE[destino]
            return r
        return base | {"aceptada": True, "avisos": base["avisos"] + decision["avisos"]}

    @staticmethod
    def _rechazo(codigo: str, mensaje: str, recomendacion: str | None = None) -> dict:
        titulo, por_defecto = RECHAZOS[codigo]
        return {"aceptada": False, "codigo": codigo, "titulo": titulo, "mensaje": mensaje,
                "recomendacion": recomendacion or por_defecto}

    def exigir(self, imagen, ambito: str, analisis: str | None = None) -> dict:
        """Como `revisar`, pero lanza ImagenRechazada si no corresponde."""
        r = self.revisar(imagen, ambito, analisis)
        if not r["aceptada"]:
            raise ImagenRechazada(r)
        return r


filtro = FiltroImagen()
