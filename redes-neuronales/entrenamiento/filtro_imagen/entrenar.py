"""Filtro de entrada: ¿qué imagen es y se puede leer?

Antes de medir nada, cada imagen que llega al análisis pasa por esta red, que
la clasifica en una de seis clases (v3):

    obstetrica    ecografía fetal de embarazo (planos de biometría, cerebro,
                  tórax, abdomen, fémur, cuello uterino, translucencia nucal)
    intraparto    ecografía transperineal del trabajo de parto
    ovario        ecografía ginecológica de ovario (masa, ovario poliquístico)
    utero         ecografía ginecológica de útero (mioma)
    no_ecografia  fotografía, documento, captura de pantalla, gráfico
    ilegible      ecografía (u otra imagen) tan borrosa, pixelada, oscura o
                  ruidosa que no se puede leer

Las cuatro primeras se agrupan en dos «ámbitos» (obstétrica, ginecológica):
con eso cada pantalla rechaza las del otro ámbito, las fotos y las ilegibles,
y además dice a qué análisis va cada imagen (Partos para la intraparto,
«Mioma uterino» para el útero, «Masa ovárica» u «Ovario poliquístico» para el
ovario).

Datos (ninguno inventado):
  - obstétricas: FETAL_PLANES_DB, HC18, Fetal Abdominal, Fetal Brain
    Abnormalities, fetal-ultrasound-brain, intraparto (PSFH), multicéntrico de
    biometría, translucencia nucal — las mismas imágenes reales de las demás redes;
  - ginecológicas: MMOTU (ovario), miomas, ovario poliquístico;
  - no ecografía: Imagenette (13.394 fotografías reales, licencia Apache 2.0)
    + documentos, tablas, gráficos y pantallas dibujados (ver sinteticas.py);
  - ilegible: ecografías reales con daño fuerte (ver degradaciones.py).

Partición por imagen (75 / 10 / 15), sin duplicados entre conjuntos (se
quitan las imágenes repetidas entre bases por su miniatura). Prueba externa:
222 ecografías obstétricas de la web que no están en ningún conjunto.

    python entrenar.py            # catálogo + entrenamiento + prueba + exportar
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from PIL import Image, ImageOps
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from aspecto import neutralizar  # noqa: E402
from degradaciones import dano_fuerte, dano_leve, pixelar  # noqa: E402
from sinteticas import generar  # noqa: E402

RAIZ = AQUI.parents[1]                       # redes-neuronales/
EXT = RAIZ / "datos" / "extraidos"
CRUDOS = RAIZ / "datos" / "crudos"
SALIDAS = AQUI / "salidas"
MODELOS = RAIZ.parent / "modelos-ia" / "redes"

CLASES = ["obstetrica", "intraparto", "ovario", "utero", "no_ecografia", "ilegible"]
#: clase → ámbito (pantalla). no_ecografia e ilegible no tienen ámbito.
AMBITO_DE = {"obstetrica": "obstetrica", "intraparto": "obstetrica", "ovario": "ginecologica", "utero": "ginecologica"}
#: fuente → clase fina, cuando no es la del ámbito (el catálogo guarda el ámbito).
CLASE_DE_FUENTE = {"Intraparto PSFH": "intraparto", "MMOTU": "ovario", "Ovario poliquístico": "ovario",
                   "Miomas": "utero"}
LADO = 224
MEDIA = [0.485, 0.456, 0.406]
DESV = [0.229, 0.224, 0.225]
EXT_IMG = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
SEMILLA = 2026

#: carpeta → (clase, fuente). Solo imágenes, nunca máscaras ni anotaciones.
FUENTES = [
    ("fetal_planes_db/Images", "obstetrica", "FETAL_PLANES_DB"),
    ("hc18/training_set/training_set", "obstetrica", "HC18"),
    ("hc18/test_set/test_set", "obstetrica", "HC18"),
    ("fetal_abdominal/IMAGES", "obstetrica", "Fetal Abdominal"),
    ("fetal_brain_abnormalities", "obstetrica", "Fetal Brain Abnormalities"),
    ("fetal_ultrasound_brain/data/data", "obstetrica", "fetal-ultrasound-brain"),
    ("intraparto/imagenes", "obstetrica", "Intraparto PSFH"),
    ("segmentacion/torax/imagenes", "obstetrica", "Tórax fetal"),
    ("obstetricia/FetalBiometry-Multicentre-Landmarks-2026/images", "obstetrica", "Biometría multicéntrica"),
    ("obstetricia/nt", "obstetrica", "Translucencia nucal"),
    ("ginecologia/mmotu/MMOTU/images", "ginecologica", "MMOTU"),
    ("ginecologia/miomas/JPEGImages", "ginecologica", "Miomas"),
    ("ginecologia/ovario_pco", "ginecologica", "Ovario poliquístico"),
    ("no_ecografia/imagenette2-160", "no_ecografia", "Imagenette"),
    ("no_ecografia/sinteticas", "no_ecografia", "Documentos y pantallas dibujados"),
]


# ----------------------------------------------------------------- catálogo --
def _miniatura(ruta: Path) -> str | None:
    try:
        with Image.open(ruta) as im:
            g = im.convert("L").resize((16, 16), Image.BILINEAR)
            return hashlib.md5(g.tobytes()).hexdigest()
    except Exception:
        return None


def _listar(carpeta: Path) -> list[Path]:
    return [p for p in carpeta.rglob("*") if p.suffix.lower() in EXT_IMG
            and "annotation" not in p.name.lower() and "mascara" not in str(p).lower()
            and "label" not in p.parent.name.lower()]


def catalogo() -> pd.DataFrame:
    destino = SALIDAS / "catalogo.csv"
    if destino.exists():
        return pd.read_csv(destino)
    sinteticas = EXT / "no_ecografia" / "sinteticas"
    if not sinteticas.exists() or len(list(sinteticas.glob("*.png"))) < 3000:
        generar(sinteticas, 3000)
    filas = []
    for rel, clase, fuente in FUENTES:
        for p in _listar(EXT / rel):
            filas.append({"ruta": str(p), "clase": clase, "fuente": fuente})
    df = pd.DataFrame(filas)
    t = time.time()
    with ThreadPoolExecutor(16) as ex:
        df["clave"] = list(ex.map(_miniatura, map(Path, df["ruta"])))
    print(f"miniaturas de {len(df)} imágenes en {time.time() - t:.0f} s")
    df = df.dropna(subset=["clave"])
    # Una misma imagen en dos clases no debería existir; si aparece, se descarta.
    ambiguas = df.groupby("clave")["clase"].nunique()
    df = df[~df["clave"].isin(ambiguas[ambiguas > 1].index)]
    antes = len(df)
    df = df.drop_duplicates("clave")
    print(f"duplicados quitados: {antes - len(df)}")
    resto = df["clave"].map(lambda c: int(c[:8], 16) % 100)
    df["particion"] = np.where(resto < 75, "entrenamiento", np.where(resto < 85, "validacion", "prueba"))
    SALIDAS.mkdir(parents=True, exist_ok=True)
    df.to_csv(destino, index=False)
    return df


def clase_fina(df: pd.DataFrame) -> pd.DataFrame:
    """El catálogo guarda el ámbito (obstétrica / ginecológica); aquí, la clase de 6."""
    df = df.copy()
    df["ambito"] = df["clase"]
    df["clase"] = [CLASE_DE_FUENTE.get(f, c) for f, c in zip(df["fuente"], df["clase"])]
    return df


WEB = CRUDOS / "imagenes_web_sin_verificar"
FUENTE_WEB = "Web (otros ecógrafos)"
PESO_WEB = 20  # pocas imágenes, pero las únicas con pantallas de otros ecógrafos


def caso_web(ruta: Path) -> str:
    """Las imágenes de la web vienen en series de un mismo caso clínico
    («vasa-praevia-1 (3).png», «vasa-praevia-1 (4).png»…): el caso son las tres
    primeras palabras del nombre."""
    limpio = re.sub(r"[^a-z\-]", "", ruta.stem.lower().replace(" ", "-"))
    return "-".join([x for x in limpio.split("-") if x][:3])


def web_dividida() -> pd.DataFrame:
    """Las ecografías obstétricas de la web, divididas POR CASO (nunca un mismo
    caso a los dos lados): la mitad de los casos se usa para entrenar y la otra
    queda como prueba externa («web_prueba»), que la red no ve. Su etiqueta de
    ámbito (obstétrica: todas muestran un embarazo) es segura; el diagnóstico de
    cada una no se usa."""
    rutas = sorted(p for p in WEB.rglob("*") if p.suffix.lower() in EXT_IMG)
    casos = sorted({caso_web(r) for r in rutas})
    entrenar_casos = set(casos[0::2])
    return pd.DataFrame([{"ruta": str(r), "clase": "obstetrica", "ambito": "obstetrica", "fuente": FUENTE_WEB,
                          "carpeta_web": r.parent.name, "caso_web": caso_web(r),
                          "particion": "entrenamiento" if caso_web(r) in entrenar_casos else "web_prueba"}
                         for r in rutas])


# ------------------------------------------------------------------ dataset --
def cargar(ruta: str) -> Image.Image:
    with Image.open(ruta) as im:
        img = ImageOps.exif_transpose(im).convert("RGB")
    img.thumbnail((640, 640), Image.BILINEAR)
    return img


def a_entrada(img: Image.Image) -> Image.Image:
    """Igual que en el servicio: rellenar a cuadrado sin deformar y reducir."""
    w, h = img.size
    lado = max(w, h)
    lienzo = Image.new("RGB", (lado, lado), (0, 0, 0))
    lienzo.paste(img, ((lado - w) // 2, (lado - h) // 2))
    return lienzo.resize((LADO, LADO), Image.BILINEAR)


def a_tensor(img: Image.Image) -> torch.Tensor:
    a = torch.from_numpy(np.asarray(img, dtype=np.float32) / 255.0).permute(2, 0, 1)
    return (a - torch.tensor(MEDIA)[:, None, None]) / torch.tensor(DESV)[:, None, None]


class Conjunto(Dataset):
    """Cada elemento: (ruta, clase original, ¿dañar fuerte?). Las ilegibles se
    fabrican al vuelo; en validación y prueba con semilla fija por elemento."""

    def __init__(self, items: list[tuple[str, str, bool]], entrenar: bool, semilla: int = 0):
        self.items, self.entrenar, self.semilla = items, entrenar, semilla
        self.epoca = 0

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        ruta, clase, fuerte = self.items[i]
        rng = random.Random() if self.entrenar else random.Random(self.semilla * 1_000_003 + i)
        img = cargar(ruta)
        if self.entrenar:  # solo al entrenar: la prueba mide las imágenes tal como son
            img = neutralizar(img, AMBITO_DE.get(clase, clase), rng)
        if fuerte:
            img, _ = dano_fuerte(img, rng)
            etiqueta = CLASES.index("ilegible")
        else:
            if self.entrenar or rng.random() < 0.5:
                img = dano_leve(img, rng)
            etiqueta = CLASES.index(clase)
        if clase == "no_ecografia" and rng.random() < 0.35:
            img = img.convert("L").convert("RGB")  # una foto en gris sigue sin ser ecografía
        img = a_entrada(img)
        if self.entrenar:
            if rng.random() < 0.5:
                img = img.transpose(Image.FLIP_LEFT_RIGHT)
            if rng.random() < 0.3:
                img = img.rotate(rng.uniform(-15, 15), resample=Image.BILINEAR)
        return a_tensor(img), etiqueta


def items_de(df: pd.DataFrame, rng: random.Random, frac_ilegible_eco=0.3, frac_ilegible_otra=0.1):
    items = [(r, c, False) for r, c in zip(df["ruta"], df["clase"])]
    for r, c in zip(df["ruta"], df["clase"]):
        frac = frac_ilegible_otra if c == "no_ecografia" else frac_ilegible_eco
        if rng.random() < frac:
            items.append((r, c, True))
    return items


def etiqueta_de(item) -> int:
    return CLASES.index("ilegible") if item[2] else CLASES.index(item[1])


# ---------------------------------------------------------------- entrenar --
def crear_red(pre=True):
    import timm
    return timm.create_model("efficientnet_b0", pretrained=pre, num_classes=len(CLASES))


@torch.no_grad()
def predecir(red, cargador, dispositivo) -> tuple[np.ndarray, np.ndarray]:
    red.eval()
    ps, ys = [], []
    for x, y in cargador:
        with torch.autocast("cuda", dtype=torch.float16):
            p = torch.softmax(red(x.to(dispositivo, non_blocking=True)).float(), 1)
        ps.append(p.cpu().numpy())
        ys.append(y.numpy())
    return np.concatenate(ps), np.concatenate(ys)


def f1_macro(y, pred) -> float:
    f1s = []
    for k in range(len(CLASES)):
        tp = np.sum((pred == k) & (y == k))
        fp = np.sum((pred == k) & (y != k))
        fn = np.sum((pred != k) & (y == k))
        f1s.append(2 * tp / max(2 * tp + fp + fn, 1))
    return float(np.mean(f1s))


def entrenar(df: pd.DataFrame, epocas=8, muestras_epoca=24000, lote=64):
    dispositivo = "cuda"
    rng = random.Random(SEMILLA)
    tr = items_de(df[df.particion == "entrenamiento"], rng)
    web = set(df.loc[df.fuente == FUENTE_WEB, "ruta"])
    va = items_de(df[df.particion == "validacion"], random.Random(SEMILLA + 1), 0.25, 0.08)
    y_tr = np.array([etiqueta_de(it) for it in tr])
    conteo = np.bincount(y_tr, minlength=len(CLASES))
    print("entrenamiento por clase:", dict(zip(CLASES, conteo.tolist())))
    pesos = 1.0 / conteo[y_tr] * np.array([PESO_WEB if it[0] in web else 1 for it in tr])
    muestreo = WeightedRandomSampler(torch.tensor(pesos, dtype=torch.double), muestras_epoca, replacement=True)
    c_tr = DataLoader(Conjunto(tr, True), batch_size=lote, sampler=muestreo, num_workers=10,
                      pin_memory=True, persistent_workers=True)
    c_va = DataLoader(Conjunto(va, False, semilla=1), batch_size=128, num_workers=10, pin_memory=True,
                      persistent_workers=True)
    red = crear_red().to(dispositivo)
    opt = torch.optim.AdamW(red.parameters(), lr=4e-4, weight_decay=1e-4)
    pasos = epocas * math.ceil(muestras_epoca / lote)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=4e-4, total_steps=pasos, pct_start=0.15)
    escala = torch.amp.GradScaler()
    perdida = nn.CrossEntropyLoss(label_smoothing=0.05)
    mejor, historia = -1.0, []
    for ep in range(epocas):
        red.train()
        t, total, n = time.time(), 0.0, 0
        for x, y in c_tr:
            x, y = x.to(dispositivo, non_blocking=True), y.to(dispositivo, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.float16):
                loss = perdida(red(x), y)
            opt.zero_grad(set_to_none=True)
            escala.scale(loss).backward()
            escala.step(opt)
            escala.update()
            sched.step()
            total += loss.item() * len(y)
            n += len(y)
        p, y = predecir(red, c_va, dispositivo)
        f1 = f1_macro(y, p.argmax(1))
        exact = float((p.argmax(1) == y).mean())
        historia.append({"epoca": ep + 1, "perdida": round(total / n, 4), "f1_macro_val": round(f1, 4),
                         "exactitud_val": round(exact, 4), "segundos": round(time.time() - t)})
        print(historia[-1], flush=True)
        if f1 > mejor:
            mejor = f1
            torch.save(red.state_dict(), SALIDAS / "mejor.pt")
    red.load_state_dict(torch.load(SALIDAS / "mejor.pt", weights_only=True))
    return red, historia


# ------------------------------------------------------------------ prueba --
def wilson(k: int, n: int) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    z, p = 1.96, k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0, c - m), 4), round(min(1, c + m), 4)]


def probar(red, df: pd.DataFrame) -> dict:
    dispositivo = "cuda"
    te = items_de(df[df.particion == "prueba"], random.Random(SEMILLA + 2), 0.25, 0.08)
    c_te = DataLoader(Conjunto(te, False, semilla=2), batch_size=128, num_workers=10)
    p, y = predecir(red, c_te, dispositivo)
    pred = p.argmax(1)
    matriz = np.zeros((len(CLASES), len(CLASES)), dtype=int)
    for a, b in zip(y, pred):
        matriz[a, b] += 1
    por_clase = {}
    for k, c in enumerate(CLASES):
        n = int(matriz[k].sum())
        tp = int(matriz[k, k])
        por_clase[c] = {"n": n, "sensibilidad": round(tp / max(n, 1), 4), "ic95": wilson(tp, n),
                        "precision": round(tp / max(int(matriz[:, k].sum()), 1), 4)}
    aciertos = int((pred == y).sum())
    # ¿Acierta la pantalla (ámbito)? obstétrica+intraparto / ovario+útero / no ecografía / ilegible
    grupo = {k: AMBITO_DE.get(c, c) for k, c in enumerate(CLASES)}
    acierto_ambito = int(sum(grupo[a] == grupo[b] for a, b in zip(y, pred)))
    # Por fuente: ¿se reconoce cada base como su clase?
    por_fuente = {}
    fuentes = {r: f for r, f in zip(df["ruta"], df["fuente"])}
    for (ruta, clase, fuerte), pr in zip(te, pred):
        if fuerte:
            continue
        f = fuentes[ruta]
        d = por_fuente.setdefault(f, [0, 0])
        d[0] += int(pr == CLASES.index(clase))
        d[1] += 1
    por_fuente = {f: {"n": n, "acierto": round(k / n, 4)} for f, (k, n) in sorted(por_fuente.items())}
    return {"imagenes_prueba": len(y), "exactitud": round(aciertos / len(y), 4),
            "exactitud_ambito": round(acierto_ambito / len(y), 4),
            "exactitud_ambito_ic95": wilson(acierto_ambito, len(y)),
            "exactitud_ic95": wilson(aciertos, len(y)), "f1_macro": round(f1_macro(y, pred), 4),
            "por_clase": por_clase, "por_fuente": por_fuente,
            "matriz_confusion": {"clases": CLASES, "filas_real_columnas_predicha": matriz.tolist()}}


@torch.no_grad()
def curvas(red, df: pd.DataFrame, n=400) -> dict:
    """¿Desde cuántos píxeles una ecografía pasa a «ilegible»? Medido en prueba."""
    dispositivo = "cuda"
    red.eval()
    eco = df[(df.particion == "prueba") & (df.clase != "no_ecografia")].sample(n, random_state=SEMILLA)
    imgs = [cargar(r) for r in eco["ruta"]]

    def tasa(transformar) -> float:
        xs = torch.stack([a_tensor(a_entrada(transformar(im))) for im in imgs]).to(dispositivo)
        with torch.autocast("cuda", dtype=torch.float16):
            pred = torch.softmax(red(xs).float(), 1).argmax(1).cpu().numpy()
        return round(float((pred == CLASES.index("ilegible")).mean()), 3)

    pixelado = {str(lado): tasa(lambda im, lado=lado: pixelar(im, lado, vecino=True))
                for lado in (24, 32, 48, 64, 96, 128, 160, 224, 320)}
    from PIL import ImageFilter
    desenfoque = {f"{f:.3f}": tasa(lambda im, f=f: im.filter(ImageFilter.GaussianBlur(radius=max(im.size) * f)))
                  for f in (0.0, 0.005, 0.01, 0.015, 0.02, 0.03, 0.05)}
    return {"imagenes": n, "pixelado_lado_mayor_px_a_tasa_ilegible": pixelado,
            "desenfoque_radio_fraccion_a_tasa_ilegible": desenfoque}


@torch.no_grad()
def _clasificar_rutas(red, rutas) -> np.ndarray:
    red.eval()
    probs = []
    for i in range(0, len(rutas), 64):
        xs = torch.stack([a_tensor(a_entrada(cargar(str(r)))) for r in rutas[i:i + 64]]).to("cuda")
        with torch.autocast("cuda", dtype=torch.float16):
            probs.append(torch.softmax(red(xs).float(), 1).cpu().numpy())
    return np.concatenate(probs)


def prueba_externa(red) -> dict:
    """La mitad de las ecografías obstétricas de la web (capturas completas de
    ecógrafo, con rótulos y Doppler) que NO se usó para entrenar."""
    w = web_dividida()
    rutas = list(w.loc[w.particion == "web_prueba", "ruta"])
    if not rutas:
        return {}
    probs = _clasificar_rutas(red, rutas)
    pred = probs.argmax(1)
    cuenta = {c: int((pred == k).sum()) for k, c in enumerate(CLASES)}
    ok = cuenta["obstetrica"] + cuenta["intraparto"]
    p_gine = probs[:, CLASES.index("ovario")] + probs[:, CLASES.index("utero")]
    return {"imagenes": len(rutas), "reconocidas_como": cuenta,
            "acierto_obstetrica": round(ok / len(rutas), 4), "ic95": wilson(ok, len(rutas)),
            "p_ginecologica_maxima": round(float(p_gine.max()), 4),
            "por_carpeta": {c: round(float(((probs[(w.loc[w.particion == "web_prueba", "carpeta_web"] == c).values, 0]
                                              + probs[(w.loc[w.particion == "web_prueba", "carpeta_web"] == c).values, 1])
                                             >= 0.5).mean()), 4)
                            for c in sorted(w.carpeta_web.unique())},
            "nota": "Mitad de las imágenes de páginas web (la otra mitad se usó para entrenar); "
                    "no verificadas clínicamente."}


def exportar(red, metricas: dict, historia: list, conteos: dict):
    meta = {
        "arquitectura": "efficientnet_b0", "lado": LADO, "media": MEDIA, "desv": DESV, "canales": "rgb",
        "clases": CLASES, "umbral_confianza": 0.5, "resolucion_minima_px": 100,
        "nombres": {"obstetrica": "Ecografía obstétrica fetal", "intraparto": "Ecografía intraparto",
                    "ovario": "Ecografía ginecológica de ovario", "utero": "Ecografía ginecológica de útero",
                    "no_ecografia": "No es una ecografía", "ilegible": "Imagen ilegible (borrosa o pixelada)"},
        "ambito_de": AMBITO_DE, "version": 4,
        "dataset": "Ecografías reales de las demás redes (obstétricas y ginecológicas) + la mitad de las "
                   "ecografías obstétricas de la web (otros ecógrafos) + Imagenette (fotografías) + documentos y "
                   "pantallas dibujados; «ilegible» = ecografías reales con daño fuerte",
        "imagenes_por_clase_entrenamiento": conteos, "historia": historia, "metricas": metricas,
        "limites": [
            "La clase «ilegible» se fabricó dañando ecografías reales; no hay un conjunto público de "
            "ecografías ilegibles anotadas por especialistas.",
            "No vio radiografías, tomografías ni resonancias: no se midió con ellas.",
            "Partición por imagen, no por paciente (las bases no traen identificador en todos los casos).",
            "Intraparto, útero y ovario poliquístico vienen cada uno de una sola base (un hospital o equipo): "
            "la red puede reconocer en parte el equipo además del órgano. Con ecografías de otro equipo, "
            "la separación ovario / útero / intraparto puede ser peor que la medida aquí.",
        ],
    }
    MODELOS.mkdir(parents=True, exist_ok=True)
    torch.save({"estado": red.state_dict(), "meta": meta}, MODELOS / "filtro_imagen.pth")
    (MODELOS / "filtro_imagen.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (SALIDAS / "ficha.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    random.seed(SEMILLA)
    np.random.seed(SEMILLA)
    torch.manual_seed(SEMILLA)
    df = pd.concat([clase_fina(catalogo()), web_dividida()], ignore_index=True)
    print(df.groupby(["clase", "particion"]).size().unstack(), flush=True)
    red, historia = entrenar(df)
    metricas = probar(red, df)
    print(json.dumps(metricas, ensure_ascii=False, indent=1), flush=True)
    metricas["curvas"] = curvas(red, df)
    print(json.dumps(metricas["curvas"], ensure_ascii=False), flush=True)
    metricas["prueba_externa_web"] = prueba_externa(red)
    print(json.dumps(metricas["prueba_externa_web"], ensure_ascii=False), flush=True)
    conteos = df[df.particion == "entrenamiento"].groupby("clase").size().to_dict()
    exportar(red, metricas, historia, conteos)
    print("exportado", MODELOS / "filtro_imagen.pth")


if __name__ == "__main__":
    main()
