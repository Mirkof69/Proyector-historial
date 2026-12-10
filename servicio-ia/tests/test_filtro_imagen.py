"""Filtro de entrada: cada pantalla y cada análisis solo usa las imágenes que le corresponden.

Lo que se protege:
  · imagen diminuta → «resolución demasiado baja» (regla fija, sin red);
  · imagen lisa, pixelada o desenfocada → «imagen borrosa o pixelada»;
  · fotografía → «no es una ecografía»;
  · ginecológica en la pantalla obstétrica (y al revés) → se rechaza y dice adónde ir;
  · intraparto en la pantalla fetal (y al revés), ovario en «Mioma uterino» (y al revés)
    → se rechaza y dice qué análisis usar;
  · una ecografía real del tipo correcto pasa;
  · el rechazo NUNCA trae medidas, y siempre trae qué hacer;
  · un tamaño de píxel que da medidas imposibles se avisa.

Las tasas que se exigen aquí (≥ 90 %) se miden con imágenes de la partición de
PRUEBA del filtro, que no vio al entrenar.
"""
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter

from app import medidas_plausibles
from app.filtro_imagen import FiltroImagen, decidir, filtro
from app.main import app

RAIZ = Path(__file__).resolve().parents[2]
CATALOGO = RAIZ / "redes-neuronales" / "entrenamiento" / "filtro_imagen" / "salidas" / "catalogo.csv"
#: fuente → clase fina del filtro v3 (el catálogo guarda el ámbito)
CLASE_DE_FUENTE = {"Intraparto PSFH": "intraparto", "MMOTU": "ovario", "Ovario poliquístico": "ovario",
                   "Miomas": "utero"}
AMBITO_DE = {"obstetrica": "obstetrica", "intraparto": "obstetrica", "ovario": "ginecologica",
             "utero": "ginecologica"}

hay_filtro = pytest.mark.skipif(not filtro.disponible(), reason="falta modelos-ia/redes/filtro_imagen.pth")
hay_catalogo = pytest.mark.skipif(not CATALOGO.exists(), reason="no está el catálogo del entrenamiento del filtro")

cliente = TestClient(app)


def _png(imagen: Image.Image) -> dict:
    buf = BytesIO()
    imagen.save(buf, "PNG")
    return {"file": ("a.png", buf.getvalue(), "image/png")}


def _de_prueba(clase: str, n: int = 1, fuente: str | None = None) -> list[Path]:
    """Imágenes de la partición de PRUEBA del filtro (no las vio al entrenar), por clase fina."""
    df = pd.read_csv(CATALOGO)
    df["fina"] = [CLASE_DE_FUENTE.get(f, c) for f, c in zip(df["fuente"], df["clase"])]
    df = df[(df["particion"] == "prueba") & (df["fina"] == clase)]
    if fuente:
        df = df[df["fuente"] == fuente]
    return [Path(r) for r in df["ruta"].sample(min(n, len(df)), random_state=7)]


def _archivo(ruta: Path) -> dict:
    return {"file": (ruta.name, ruta.read_bytes(), "image/png")}


def _tasa_rechazo(clase: str, ambito: str, analisis: str, codigo: str, n: int = 40) -> float:
    rutas = _de_prueba(clase, n)
    malos = [filtro.revisar(Image.open(r), ambito, analisis) for r in rutas]
    return sum((not r["aceptada"]) and r["codigo"] == codigo for r in malos) / len(malos)


# ----------------------------------------------------------- reglas (sin red)
META = {"ambito_de": AMBITO_DE}


def _p(**v) -> dict:
    base = {"obstetrica": 0.0, "intraparto": 0.0, "ovario": 0.0, "utero": 0.0, "no_ecografia": 0.0, "ilegible": 0.0}
    return base | v


def test_regla_otro_ambito_dice_el_analisis_exacto():
    d = decidir(_p(utero=0.85, obstetrica=0.15), "obstetrica", META, "fetal")
    assert d["codigo"] == "es_ginecologica" and d["destino"] == "utero"
    d = decidir(_p(intraparto=0.85, ovario=0.15), "ginecologica", META, "mioma")
    assert d["codigo"] == "es_obstetrica" and d["destino"] == "intraparto"


def test_regla_mismo_ambito_otro_analisis():
    assert decidir(_p(intraparto=0.9, obstetrica=0.1), "obstetrica", META, "fetal")["codigo"] == "es_intraparto"
    assert decidir(_p(obstetrica=0.9, intraparto=0.1), "obstetrica", META, "intraparto")["codigo"] == "es_fetal"
    assert decidir(_p(ovario=0.9, utero=0.1), "ginecologica", META, "mioma")["codigo"] == "es_ovario"
    assert decidir(_p(utero=0.9, ovario=0.1), "ginecologica", META, "ovario-pco")["codigo"] == "es_utero"
    # sin análisis pedido (revisión general de la pantalla) no se exige el subtipo
    assert decidir(_p(intraparto=0.9, obstetrica=0.1), "obstetrica", META)["codigo"] is None


def test_regla_la_correcta_pasa_sin_avisos():
    for analisis, clase, ambito in (("fetal", "obstetrica", "obstetrica"), ("intraparto", "intraparto", "obstetrica"),
                                    ("ovario", "ovario", "ginecologica"), ("mioma", "utero", "ginecologica")):
        d = decidir(_p(**{clase: 0.97, "ilegible": 0.03}), ambito, META, analisis)
        assert d["codigo"] is None and d["avisos"] == [], analisis


def test_regla_otro_ambito_dudoso_se_analiza_con_aviso():
    d = decidir(_p(utero=0.7, obstetrica=0.3), "obstetrica", META, "fetal")
    assert d["codigo"] is None and "Podría ser una ecografía ginecológica" in d["avisos"][0]


def test_regla_documento_poco_seguro_se_llama_no_es_ecografia():
    """83 % «no es ecografía» (bajo el 90 %) y nada de ecografía: el motivo es «no es ecografía»."""
    d = decidir(_p(no_ecografia=0.83, obstetrica=0.06, ilegible=0.03, utero=0.03, intraparto=0.025, ovario=0.025),
                "obstetrica", META, "fetal")
    assert d["codigo"] == "no_es_ecografia"
    # si duda entre ilegible y no ecografía sin que gane «no ecografía», sigue siendo «desconocida»
    assert decidir(_p(ilegible=0.45, no_ecografia=0.44, obstetrica=0.11), "obstetrica", META, "fetal")["codigo"] \
        == "imagen_ilegible"


def test_regla_ilegible_gana_aunque_parezca_ecografia():
    assert decidir(_p(ilegible=0.5, obstetrica=0.45, utero=0.05), "obstetrica", META, "fetal")["codigo"] == \
        "imagen_ilegible"


def test_regla_modelo_de_4_clases_sigue_funcionando():
    p = {"obstetrica": 0.02, "ginecologica": 0.96, "no_ecografia": 0.01, "ilegible": 0.01}
    assert decidir(p, "obstetrica", {}, "fetal")["codigo"] == "es_ginecologica"


# ----------------------------------------------------------- con la red
def test_imagen_diminuta_resolucion_insuficiente_sin_red(tmp_path):
    r = FiltroImagen(carpeta=tmp_path).revisar(Image.new("L", (90, 70), 100), "obstetrica")
    assert r["aceptada"] is False and r["codigo"] == "resolucion_insuficiente"
    assert "90×70" in r["mensaje"] and r["recomendacion"]


def test_sin_filtro_instalado_deja_pasar_y_lo_avisa(tmp_path):
    r = FiltroImagen(carpeta=tmp_path).revisar(Image.new("L", (300, 300), 100), "ginecologica")
    assert r["aceptada"] is True and r["revisada"] is False and r["avisos"]


def test_ambito_o_analisis_desconocido_400():
    r = cliente.post("/api/revisar-imagen", files=_png(Image.new("L", (300, 300))), data={"ambito": "renal"})
    assert r.status_code == 400
    r = cliente.post("/api/revisar-imagen", files=_png(Image.new("L", (300, 300))),
                     data={"ambito": "obstetrica", "analisis": "rinon"})
    assert r.status_code == 400


@hay_filtro
def test_imagen_lisa_se_rechaza_con_recomendacion_y_sin_medidas():
    r = cliente.post("/api/analyze", files=_png(Image.new("L", (500, 400), 60)))
    assert r.status_code == 422
    d = r.json()["detail"]
    assert d["aceptada"] is False and d["titulo"] and d["recomendacion"]
    assert "medidas" not in d


@hay_filtro
@hay_catalogo
def test_ecografia_obstetrica_real_pasa_y_su_version_pixelada_no():
    ruta = _de_prueba("obstetrica", fuente="HC18")[0]
    img = Image.open(ruta).convert("RGB")
    assert filtro.revisar(img, "obstetrica", "fetal")["aceptada"] is True
    chica = img.resize((32, 24), Image.BILINEAR).resize(img.size, Image.NEAREST)
    r = filtro.revisar(chica, "obstetrica", "fetal")
    assert r["aceptada"] is False and r["codigo"] == "imagen_ilegible"
    borrosa = img.filter(ImageFilter.GaussianBlur(radius=max(img.size) * 0.04))
    assert filtro.revisar(borrosa, "obstetrica", "fetal")["codigo"] == "imagen_ilegible"


@hay_filtro
@hay_catalogo
@pytest.mark.parametrize("clase,ambito,analisis,codigo,donde", [
    ("ovario", "obstetrica", "fetal", "es_ginecologica", "Masa ovárica"),
    ("utero", "obstetrica", "fetal", "es_ginecologica", "Mioma uterino"),
    ("obstetrica", "ginecologica", "ovario", "es_obstetrica", "pestaña «Ecografía»"),
    ("intraparto", "ginecologica", "mioma", "es_obstetrica", "Partos"),
    ("intraparto", "obstetrica", "fetal", "es_intraparto", "Partos"),
    ("obstetrica", "obstetrica", "intraparto", "es_fetal", "pestaña «Ecografía»"),
    ("ovario", "ginecologica", "mioma", "es_ovario", "Masa ovárica"),
    ("utero", "ginecologica", "ovario", "es_utero", "Mioma uterino"),
])
def test_la_imagen_de_otro_analisis_se_rechaza_en_al_menos_el_90_por_ciento(clase, ambito, analisis, codigo, donde):
    assert _tasa_rechazo(clase, ambito, analisis, codigo) >= 0.9
    r = filtro.revisar(Image.open(_de_prueba(clase)[0]), ambito, analisis)
    if not r["aceptada"]:
        assert donde in r["recomendacion"] and r["donde_analizar"]


@hay_filtro
@hay_catalogo
@pytest.mark.parametrize("clase,ambito,analisis", [
    ("obstetrica", "obstetrica", "fetal"), ("intraparto", "obstetrica", "intraparto"),
    ("ovario", "ginecologica", "ovario"), ("ovario", "ginecologica", "ovario-pco"),
    ("utero", "ginecologica", "mioma"),
])
def test_la_imagen_correcta_se_acepta_en_al_menos_el_90_por_ciento(clase, ambito, analisis):
    rutas = _de_prueba(clase, 40)
    aceptadas = sum(filtro.revisar(Image.open(r), ambito, analisis)["aceptada"] for r in rutas)
    assert aceptadas / len(rutas) >= 0.9


@hay_filtro
@hay_catalogo
def test_el_rechazo_viaja_por_la_api_con_su_motivo():
    ruta = next(r for r in _de_prueba("utero", 10)
                if not filtro.revisar(Image.open(r), "obstetrica", "fetal")["aceptada"])
    r = cliente.post("/api/analyze", files=_archivo(ruta))
    assert r.status_code == 422
    d = r.json()["detail"]
    assert d["codigo"] == "es_ginecologica" and "Mioma uterino" in d["recomendacion"]


@hay_filtro
@hay_catalogo
def test_ovario_en_mioma_por_la_api_dice_que_opcion_elegir():
    ruta = next(r for r in _de_prueba("ovario", 10, fuente="MMOTU")
                if not filtro.revisar(Image.open(r), "ginecologica", "mioma")["aceptada"])
    r = cliente.post("/api/ginecologia/mioma", files=_archivo(ruta))
    assert r.status_code == 422
    assert r.json()["detail"]["codigo"] == "es_ovario"


@hay_filtro
@hay_catalogo
def test_fotografia_no_es_ecografia():
    ruta = _de_prueba("no_ecografia", fuente="Imagenette")[0]
    r = cliente.post("/api/revisar-imagen", files={"file": (ruta.name, ruta.read_bytes(), "image/jpeg")},
                     data={"ambito": "ginecologica"})
    assert r.status_code == 200
    assert r.json()["codigo"] == "no_es_ecografia"


@hay_filtro
@hay_catalogo
def test_la_ginecologica_real_se_analiza_y_trae_la_revision():
    ruta = next(r for r in _de_prueba("ovario", 10, fuente="Ovario poliquístico")
                if filtro.revisar(Image.open(r), "ginecologica", "ovario-pco")["aceptada"])
    r = cliente.post("/api/ginecologia/ovario-pco", files=_archivo(ruta))
    assert r.status_code == 200, r.text
    assert r.json()["revision_imagen"]["tipo_detectado"] == "ovario"


def test_medida_imposible_por_el_tamano_de_pixel_se_avisa():
    avisos = medidas_plausibles.avisos({"circunferencia_cefalica_mm": 2150.0}, 1.5)
    assert avisos and "imposible" in avisos[0] and "1.5" in avisos[0]
    assert medidas_plausibles.avisos({"circunferencia_cefalica_mm": 280.0}, 0.15) == []
    assert medidas_plausibles.avisos({"circunferencia_cefalica_mm": 2150.0}, None) == []


def test_tamano_de_pixel_desde_la_cabecera_dicom():
    pydicom = pytest.importorskip("pydicom")
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian

    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    region = Dataset()
    region.PhysicalUnitsXDirection = 3   # centímetros
    region.PhysicalDeltaX = 0.0128
    ds.SequenceOfUltrasoundRegions = pydicom.Sequence([region])
    buf = BytesIO()
    ds.save_as(buf, enforce_file_format=False)
    assert medidas_plausibles.pixel_de_dicom(buf.getvalue()) == pytest.approx(0.128)
