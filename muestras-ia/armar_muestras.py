"""Arma muestras-ia/ con imágenes reales para probar cada red, y las pasa por el
servicio de IA en vivo (http://127.0.0.1:8001) para dejar escrito qué responde.

    python muestras-ia/armar_muestras.py

- Las muestras se toman de la partición de PRUEBA de cada red cuando existe.
  Anomalías cerebrales y ovario poliquístico se midieron con validación cruzada
  y su red final se entrenó con todas las imágenes: esas muestras SÍ las vio.
- De cada clase se guardan las primeras imágenes en que la red acierta (hasta
  N_POR_CLASE) y se anota cuántas se probaron hasta encontrarlas. La exactitud
  real de cada red está en README.md, no en estas muestras.
- Todo resultado sale de la respuesta del servicio: resultados.csv.
"""
from __future__ import annotations

import csv
import shutil
import sys
import unicodedata
from pathlib import Path

import pandas as pd
import requests

sys.stdout.reconfigure(encoding="utf-8")
AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
RN = RAIZ / "redes-neuronales"
ENT = RN / "entrenamiento"
DEMO = Path.home() / "Desktop" / "DEMO_Fetal_Medical"
API = "http://127.0.0.1:8001/api"
N_POR_CLASE = 2
MAX_PRUEBAS = 25
filas: list[dict] = []


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return t.replace("_", " ")


def post(ruta: str, archivo: Path, datos: dict | None = None) -> dict:
    with open(archivo, "rb") as f:
        r = requests.post(f"{API}/{ruta}", files={"file": (archivo.name, f)}, data=datos or {}, timeout=180)
    try:
        return r.json() | {"_status": r.status_code}
    except ValueError:
        return {"_status": r.status_code}


def copiar(origen: Path, carpeta: Path, nombre: str | None = None) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / (nombre or origen.name)
    shutil.copy2(origen, destino)
    return destino


def anotar(destino: Path, fuente: str, particion: str, real: str, red: str, ok: bool, nota: str = ""):
    filas.append({"archivo": destino.relative_to(AQUI).as_posix(), "fuente": fuente, "particion": particion,
                  "etiqueta_real": real, "respuesta_de_la_red": red, "coincide": "sí" if ok else "NO", "nota": nota})
    print(("OK " if ok else "NO ") + destino.relative_to(AQUI).as_posix(), "|", real, "->", red)


def elegir(candidatas: list[Path], probar, carpeta: Path, fuente: str, particion: str, real: str,
           prefijo: str = "", nota: str = ""):
    """Prueba candidatas hasta tener N_POR_CLASE aciertos."""
    hechas = 0
    for i, ruta in enumerate(candidatas[:MAX_PRUEBAS], 1):
        red, ok = probar(ruta)
        if ok:
            hechas += 1
            d = copiar(ruta, carpeta, f"{prefijo}{ruta.name}")
            anotar(d, fuente, particion, real, red, True, (nota + " " if nota else "") + f"acierto tras {i} probadas")
            if hechas == N_POR_CLASE:
                return
    if hechas == 0:
        print(f"!! sin acierto en {min(len(candidatas), MAX_PRUEBAS)} candidatas: {carpeta.name}")
        filas.append({"archivo": carpeta.relative_to(AQUI).as_posix() + "/", "fuente": fuente,
                      "particion": particion, "etiqueta_real": real, "respuesta_de_la_red": "—", "coincide": "NO",
                      "nota": f"la red no acertó en ninguna de {min(len(candidatas), MAX_PRUEBAS)} imágenes"})


# ----------------------------------------------------------------- obstetricia
def planos():
    cat = pd.read_excel(ENT / "redes_ecografia_real" / "catalogo_imagenes.xlsx", sheet_name="Planos")
    cat = cat[cat.particion == "prueba"]
    base = AQUI / "obstetricia" / "1_plano_anatomico"
    for plano, grupo in cat.groupby("plano"):
        rutas = [ENT / "redes_ecografia_real" / r for r in grupo.sample(frac=1, random_state=7).ruta]

        def probar(r, plano=plano):
            j = post("plano-anatomico", r)
            p = j.get("plano") or (j.get("resultado") or {}).get("plano")
            return str(p), norm(p) == norm(plano)
        elegir(rutas, probar, base / norm(plano).replace(" ", "_"), "FETAL_PLANES_DB (Zenodo 3904280)", "prueba",
               plano)


def biometria():
    base = AQUI / "obstetricia" / "2_biometria"
    cab = pd.read_csv(ENT / "segmentacion" / "catalogos" / "cabeza.csv")
    cab = cab[cab.particion == "prueba"].sample(frac=1, random_state=7)
    carpeta = base / "cabeza_circunferencia_cefalica"
    hechas = 0
    for _, f in cab.iterrows():
        ruta = RN / f.imagen
        j = post("segmentacion/cabeza", ruta, {"tamano_pixel_mm": f.tamano_pixel_mm})
        hc = (j.get("medidas") or {}).get("circunferencia_cefalica_mm")
        if hc:
            d = copiar(ruta, carpeta, f"pixel_{f.tamano_pixel_mm:.6f}mm__{ruta.name}")
            anotar(d, "Large-Scale Fetal Head Biometry (Zenodo 8265464)", "prueba", "cabeza fetal",
                   f"HC {hc} mm", True, f"tamaño de píxel {f.tamano_pixel_mm:.6f} mm (va en el nombre)")
            hechas += 1
        if hechas == N_POR_CLASE:
            break
    for archivo, carpeta, ruta, pixel, clave in [
        ("01_cabeza_fetal_HC18.png", "cabeza_circunferencia_cefalica", "segmentacion/cabeza", 0.074836,
         "circunferencia_cefalica_mm"),
        ("03_abdomen_fetal.png", "abdomen_circunferencia_abdominal", "biometria/circunferencia-abdominal", 0.1942,
         None),
        ("04_femur_fetal.png", "femur_longitud", "biometria/longitud-femur", 0.1119, None),
        ("02_torax_fetal.png", "torax_indice_cardiotoracico", "segmentacion/torax", None, None),
    ]:
        j = post(ruta, DEMO / archivo, {"tamano_pixel_mm": pixel} if pixel else {})
        medidas = j.get("medidas") or {}
        red = ", ".join(f"{k}={v}" for k, v in medidas.items() if isinstance(v, (int, float)))[:160]
        nombre = f"pixel_{pixel}mm__{archivo}" if pixel else archivo
        d = copiar(DEMO / archivo, base / carpeta, nombre)
        anotar(d, "conjunto de prueba (ver LEEME_DEMO)", "prueba", carpeta.replace("_", " "), red or str(j)[:120],
               bool(medidas) and j["_status"] == 200, f"tamaño de píxel {pixel} mm" if pixel else "sin tamaño de píxel")
    tor = pd.read_csv(ENT / "segmentacion" / "catalogos" / "torax.csv")
    tor = tor[tor.particion == "prueba"].sample(frac=1, random_state=7)
    hechas = 0
    for _, f in tor.iterrows():
        ruta = RN / f.imagen
        j = post("segmentacion/torax", ruta)
        ict = (j.get("medidas") or {}).get("indice_cardiotoracico_areas")
        if ict:
            d = copiar(ruta, base / "torax_indice_cardiotoracico")
            anotar(d, "FOCUS (Zenodo 14597550)", "prueba", "tórax fetal", f"ICT {ict}", True)
            hechas += 1
        if hechas == N_POR_CLASE:
            break


def anomalias_cerebrales():
    man = pd.read_csv(ENT / "patologias_cerebrales" / "salidas" / "manifiesto.csv")
    base = AQUI / "obstetricia" / "3_anomalias_cerebrales"
    nota = "la red final se entrenó con todas las imágenes: esta la vio"
    for (familia, fina), g in man.groupby(["familia", "etiqueta_fina"]):
        g = g[~g.ruta.str.contains("_aug_")] if (~g.ruta.str.contains("_aug_")).any() else g
        rutas = [RN.parent / "redes-neuronales" / r for r in g.drop_duplicates("grupo").sample(frac=1, random_state=7).ruta]

        def probar(r, familia=familia):
            j = post("anomalias-cerebrales", r)
            a = j.get("anomalias_cerebrales") or j
            sosp = a.get("familia_sospechada") if a.get("alarma_anomalia") else "normal"
            return str(sosp), sosp == familia
        carpeta = base / familia if familia in ("normal", "encefalocele") else base / familia / fina
        elegir(rutas, probar, carpeta, "Fetal Brain Abnormalities (Roboflow) / FETAL_PLANES_DB", "todas",
               f"{familia} ({fina})", nota=nota)


def intraparto():
    cat = pd.read_csv(ENT / "intraparto" / "catalogo.csv")
    cat = cat[cat.particion == "prueba"].sample(frac=1, random_state=7)
    carpeta = AQUI / "obstetricia" / "4_intraparto_angulo_de_progresion"
    hechas = 0
    for _, f in cat.iterrows():
        ruta = RN / f.imagen
        j = post("segmentacion/intraparto", ruta)
        aop = (j.get("medidas") or {}).get("angulo_progresion_grados")
        if aop is not None:
            dif = abs(aop - f.aop)
            ok = dif <= 6.7
            d = copiar(ruta, carpeta)
            anotar(d, "IUGC MICCAI 2024", "prueba", f"AoP de referencia {f.aop:.1f}°", f"AoP {aop}°", ok,
                   f"diferencia {dif:.1f}° (margen medido de la red: 6,7°)")
            hechas += ok
        if hechas == N_POR_CLASE:
            break
    j = post("segmentacion/intraparto", DEMO / "06_intraparto_angulo_progresion.png")
    d = copiar(DEMO / "06_intraparto_angulo_progresion.png", carpeta)
    anotar(d, "IUGC MICCAI 2024", "prueba", "intraparto",
           f"AoP {(j.get('medidas') or {}).get('angulo_progresion_grados')}°", j["_status"] == 200)


# ----------------------------------------------------------------- ginecología
CLAVE_OVARIO = {"quiste_endometriosico": "endometri", "cistoadenoma_seroso": "cistoadenoma seroso",
                "teratoma": "teratoma", "tumor_celulas_teca": "teca", "quiste_simple": "quiste simple",
                "ovario_normal": "ovario normal", "cistoadenoma_mucinoso": "mucinoso",
                "carcinoma_seroso_alto_grado": "carcinoma"}
CLAVE_PCO = {"normal": "normal", "foliculo_dominante": "dominante", "poliquistico": "poliqu"}


def masa_ovarica():
    cat = pd.read_csv(ENT / "ginecologia" / "catalogos" / "ovario.csv")
    cat = cat[cat.particion == "prueba"]
    base = AQUI / "ginecologia" / "1_masa_ovarica"
    for clase, g in cat.groupby("clase_nombre"):
        rutas = [RN / r for r in g.sample(frac=1, random_state=7).imagen]

        def probar(r, clase=clase):
            j = post("ginecologia/ovario", r)
            tipo = j.get("tipo_probable") or "—"
            return f"{tipo} · alarma de malignidad: {'sí' if (j.get('malignidad') or {}).get('alarma') else 'no'}", \
                CLAVE_OVARIO[clase] in norm(tipo)
        elegir(rutas, probar, base / clase, "MMOTU OTU_2d (Figshare 25058690)", "prueba", clase)


def ovario_poliquistico():
    cat = pd.read_csv(ENT / "ginecologia" / "catalogos" / "ovario_pco.csv")
    base = AQUI / "ginecologia" / "2_ovario_poliquistico"
    for clase, g in cat.groupby("clase_nombre"):
        rutas = [RN / r for r in g.sample(frac=1, random_state=7).ruta]

        def probar(r, clase=clase):
            cat_ = post("ginecologia/ovario-pco", r).get("categoria_probable") or "—"
            return cat_, CLAVE_PCO[clase] in norm(cat_)
        elegir(rutas, probar, base / clase, "Borna et al. 2025 (Frontiers in Physiology)", "todas", clase,
               nota="la red final se entrenó con todas las imágenes: esta la vio")


def mioma():
    cat = pd.read_csv(ENT / "ginecologia" / "catalogos" / "mioma.csv")
    cat = cat[cat.particion == "prueba"].drop_duplicates("paciente").sample(frac=1, random_state=7)
    rutas = [RN / r for r in cat.imagen]

    def probar(r):
        j = post("ginecologia/mioma", r)
        return ("mioma ubicado" if j.get("mioma_ubicado") else "no marcó mioma"), bool(j.get("mioma_ubicado"))
    elegir(rutas, probar, AQUI / "ginecologia" / "3_mioma_uterino", "Uterine fibroid ultrasound (Mendeley n2zcmcypgb)",
           "prueba", "útero con mioma")


# ----------------------------------------------------------------- otras y baja calidad
def filtro(ruta: Path, ambito: str, analisis: str) -> dict:
    return post("revisar-imagen", ruta, {"ambito": ambito, "analisis": analisis})


def otras_y_baja_calidad():
    no_eco = AQUI / "otras" / "no_es_ecografia"
    sint = sorted((RN / "datos" / "extraidos" / "no_ecografia" / "sinteticas").glob("*.png"))[:2]
    imgn = [next((RN / "datos" / "extraidos" / "no_ecografia" / "imagenette2-160" / "val" / c).iterdir())
            for c in ("n02102040", "n02979186")]
    for r in [DEMO / "10_pruebas_de_rechazo" / "D_documento_no_es_ecografia.png", *sint, *imgn]:
        j = filtro(r, "obstetrica", "fetal")
        d = copiar(r, no_eco)
        anotar(d, "dibujada por programa" if "documento" in r.name else "Imagenette (Apache 2.0)", "—",
               "no es ecografía", j.get("titulo") or "aceptada", not j.get("aceptada"))
    R = DEMO / "10_pruebas_de_rechazo"
    for archivo, carpeta, ambito, analisis, opcion in [
        ("E_ovario_en_pantalla_obstetrica.jpg", "otras/pantalla_equivocada", "obstetrica", "fetal", "Ecografía"),
        ("G_mioma_en_pantalla_obstetrica.jpg", "otras/pantalla_equivocada", "obstetrica", "fetal", "Ecografía"),
        ("H_intraparto_en_pantalla_obstetrica.png", "otras/pantalla_equivocada", "obstetrica", "fetal", "Ecografía"),
        ("F_abdomen_en_pantalla_ginecologica.png", "otras/pantalla_equivocada", "ginecologica", "mioma",
         "Ecografía ginecológica → Mioma uterino"),
        ("I_ovario_en_opcion_mioma.jpg", "otras/pantalla_equivocada", "ginecologica", "mioma",
         "Ecografía ginecológica → Mioma uterino"),
        ("J_mioma_en_opcion_masa_ovarica.jpg", "otras/pantalla_equivocada", "ginecologica", "ovario",
         "Ecografía ginecológica → Masa ovárica"),
        ("A_cabeza_pixelada.png", "baja_calidad/obstetricia", "obstetrica", "fetal", "Ecografía"),
        ("B_cabeza_borrosa.png", "baja_calidad/obstetricia", "obstetrica", "fetal", "Ecografía"),
        ("C_cabeza_diminuta_80px.png", "baja_calidad/obstetricia", "obstetrica", "fetal", "Ecografía"),
        ("M_intraparto_borroso.png", "baja_calidad/obstetricia", "obstetrica", "intraparto", "Partograma"),
        ("K_ovario_borroso.png", "baja_calidad/ginecologia", "ginecologica", "ovario",
         "Ecografía ginecológica → Masa ovárica"),
        ("L_mioma_pixelado.png", "baja_calidad/ginecologia", "ginecologica", "mioma",
         "Ecografía ginecológica → Mioma uterino"),
    ]:
        j = filtro(R / archivo, ambito, analisis)
        d = copiar(R / archivo, AQUI / carpeta)
        anotar(d, "imagen de prueba (ver README)", "prueba", f"subida en {opcion}",
               f"{j.get('titulo')}. {j.get('recomendacion') or ''}" if not j.get("aceptada") else "aceptada",
               not j.get("aceptada"))


def main():
    try:
        requests.get(f"{API}/modelos", timeout=30).raise_for_status()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"El servicio de IA no responde en {API}: {e}")
    for d in ("obstetricia", "ginecologia", "otras", "baja_calidad"):
        shutil.rmtree(AQUI / d, ignore_errors=True)
    for paso in (planos, biometria, anomalias_cerebrales, intraparto,
                 masa_ovarica, ovario_poliquistico, mioma, otras_y_baja_calidad):
        paso()
    with open(AQUI / "resultados.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    malas = [f for f in filas if f["coincide"] != "sí"]
    print(f"\n{len(filas)} filas, {len(malas)} sin coincidencia")
    for f in malas:
        print("  ", f["archivo"], f["etiqueta_real"], "->", f["respuesta_de_la_red"], f["nota"])


if __name__ == "__main__":
    main()
