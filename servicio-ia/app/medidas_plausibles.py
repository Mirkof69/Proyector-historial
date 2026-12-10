"""¿El tamaño de píxel tiene sentido? Se comprueba con las medidas que produce.

El tamaño de píxel solo convierte píxeles en milímetros: no mejora la imagen ni
cambia lo que ve la red. Si se escribe mal, la red dibuja bien la estructura
pero la medida sale imposible (una cabeza de 2 metros). Aquí se detecta eso.
"""
from __future__ import annotations

import io

#: medida → (nombre, mínimo mm, máximo mm) posibles en una ecografía real.
RANGOS: dict[str, tuple[str, float, float]] = {
    "circunferencia_cefalica_mm": ("circunferencia cefálica", 40, 400),
    "diametro_biparietal_mm": ("diámetro biparietal", 10, 110),
    "circunferencia_abdominal_mm": ("circunferencia abdominal", 40, 420),
    "longitud_femur_mm": ("longitud del fémur", 4, 85),
    "lesion_ancho_mm": ("lesión", 1, 300),
    "lesion_alto_mm": ("lesión", 1, 300),
    "ancho_mm": ("mioma", 2, 300),
    "alto_mm": ("mioma", 2, 300),
}
PIXEL_HABITUAL_MM = (0.05, 0.3)


def avisos(medidas: dict, tamano_pixel_mm: float | None) -> list[str]:
    """Un aviso si alguna medida en mm es imposible con el tamaño de píxel dado."""
    if not tamano_pixel_mm:
        return []
    for clave, (nombre, minimo, maximo) in RANGOS.items():
        valor = medidas.get(clave)
        if isinstance(valor, (int, float)) and not (minimo <= valor <= maximo):
            return [f"Con {tamano_pixel_mm:g} mm por píxel la {nombre} da {valor:g} mm, un valor imposible: "
                    f"revise el tamaño de píxel (suele estar entre {PIXEL_HABITUAL_MM[0]:g} y "
                    f"{PIXEL_HABITUAL_MM[1]:g} mm)."]
    return []


def pixel_de_dicom(contenido: bytes) -> float | None:
    """Milímetros por píxel de la cabecera DICOM, si los trae."""
    try:
        import pydicom

        ds = pydicom.dcmread(io.BytesIO(contenido), stop_before_pixels=True, force=True)
        regiones = getattr(ds, "SequenceOfUltrasoundRegions", None)
        if regiones:
            r = regiones[0]
            # Unidad 3 = centímetros (PS3.3 C.8.5.5.1.1)
            if int(getattr(r, "PhysicalUnitsXDirection", 0)) == 3 and getattr(r, "PhysicalDeltaX", None):
                return round(float(r.PhysicalDeltaX) * 10, 5)
        espaciado = getattr(ds, "PixelSpacing", None)
        if espaciado:
            return round(float(espaciado[0]), 5)
    except Exception:
        return None
    return None
