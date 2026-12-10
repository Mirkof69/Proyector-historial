# Muestras para probar las redes de IA

Ecografías **reales** de bases públicas, ordenadas por lo que cada red puede
detectar. Cada imagen se pasó por el servicio de IA en vivo y su respuesta
quedó anotada en [`resultados.csv`](resultados.csv): **93 de 93 dan la
respuesta esperada** (09/12/2026).

> **Importante para no decir nada falso:** de cada clase se guardaron las
> primeras imágenes en que la red **acierta**. En promedio hubo que probar
> 1,9 imágenes por cada acierto, y como máximo 6. Muestran **qué hace** cada
> red, **no qué tan bien lo hace**. La exactitud real está en la tabla de
> abajo, medida con cientos o miles de imágenes que la red no vio.
>
> Las muestras de **anomalías cerebrales** y de **ovario poliquístico** son
> imágenes que la red **sí vio** al entrenar. Esas dos redes se midieron con
> validación cruzada y su versión final se entrenó con todas las imágenes.
> Todas las demás muestras salen de la partición de **prueba**.

Para volver a armarlas y comprobarlas (con el servicio de IA encendido):

    python muestras-ia/armar_muestras.py

## Dónde se sube cada carpeta

| Carpeta | Pantalla del sistema |
|---|---|
| `obstetricia/1_plano_anatomico/` | Análisis CNN (IA) → **Ecografía** |
| `obstetricia/2_biometria/` | Análisis CNN (IA) → **Ecografía**; escriba el tamaño de píxel que va en el nombre del archivo (`pixel_0.1942mm__…` → 0.1942) |
| `obstetricia/3_anomalias_cerebrales/` | Análisis CNN (IA) → **Ecografía** |
| `obstetricia/4_intraparto_angulo_de_progresion/` | **Partos** → abra un parto → «Trabajo de parto» → **Partograma** → «Subir imagen y medir» |
| `ginecologia/1_masa_ovarica/` | Análisis CNN (IA) → **Ecografía ginecológica** → «Masa ovárica» |
| `ginecologia/2_ovario_poliquistico/` | Análisis CNN (IA) → **Ecografía ginecológica** → «Ovario poliquístico» |
| `ginecologia/3_mioma_uterino/` | Análisis CNN (IA) → **Ecografía ginecológica** → «Mioma uterino» |
| `otras/no_es_ecografia/` | cualquiera: se **rechaza** («No es una ecografía» / «Ecografía no reconocida») |
| `otras/pantalla_equivocada/` | se **rechaza** y dice dónde analizarla (ver tabla abajo) |
| `baja_calidad/` | se **rechaza** («Imagen borrosa o pixelada» / «Resolución demasiado baja») |

## Qué detecta cada red y cuánto acierta

Cifras de `GET /api/modelos`, las mismas que muestra la **Guía de IA** del
sistema.

### Obstetricia

| Red | Qué da | Carpeta | Cifra medida |
|---|---|---|---|
| Plano anatómico (EfficientNet-B0) | abdomen, cerebro, fémur, tórax, cuello uterino materno, otro | `1_plano_anatomico/<plano>` | Exactitud 92,7 % en 5.271 imágenes de 896 madres no vistas |
| Segmentación de cabeza (U-Net) | circunferencia cefálica y DBP | `2_biometria/cabeza_…` | En otro hospital (HC18, 999 imágenes): error medio 4,4 mm, 92 % dentro del 5 % |
| Circunferencia cefálica por regresión | segunda estimación de la CC | `2_biometria/cabeza_…` | R² 0,978; error medio 7,0 mm en 146 imágenes |
| Circunferencia abdominal (U-Net de puntos) | CA | `2_biometria/abdomen_…` | Error relativo 2,9 %, 89 % dentro del 5 % en 134 imágenes |
| Longitud del fémur (U-Net de puntos) | LF | `2_biometria/femur_…` | Error medio 1,3 mm, 92 % dentro del 5 % en 353 imágenes |
| Tórax y corazón (U-Net) | índice cardiotorácico | `2_biometria/torax_…` | Dice 0,93; ICT ±0,02 en 50 imágenes. **Solo corazones normales: no valida cardiomegalia** |
| Anomalías cerebrales (EfficientNet-B0) | normal / 4 familias (abajo) | `3_anomalias_cerebrales/` | Falsas alarmas en cabezas normales de otro hospital: 1 de 1.866. **Sensibilidad real no medible con datos públicos** |
| Ángulo de progresión intraparto (U-Net) | AoP en grados | `4_intraparto_…` | Error medio 6,7° en 300 imágenes; AoP ≥ 120°: sensibilidad 65 %, especificidad 96 % |

Las **4 familias de anomalía cerebral** y las patologías de la base que
caen en cada una (una subcarpeta por patología):

- `ventriculomegalia_hidrocefalia`: ventriculomegalia leve, moderada y severa, colpocefalia, hidranencefalia.
- `fosa_posterior`: malformación de Arnold-Chiari, hipoplasia cerebelosa, megacisterna magna.
- `encefalocele`.
- `lesion_quistica_vascular`: quiste aracnoideo, holoprosencefalia, hemorragia intracraneal, tumor intracraneal, porencefalia, malformación de la vena de Galeno.

La red dice **la familia**, no la patología exacta. Los nombres de las
subcarpetas son los de la base original (en inglés).

### Ginecología

| Red | Qué da | Carpeta | Cifra medida |
|---|---|---|---|
| Lesión ovárica: contorno (U-Net) | dibuja la lesión | `1_masa_ovarica/` | Dice 0,85; lesión encontrada en el 88 % de 436 imágenes |
| Tipo de lesión ovárica (2 EfficientNet-B0) | 8 tipos + alarma de carcinoma | `1_masa_ovarica/<tipo>` | Exactitud 68,6 % (IC95 64–73 %) en 436 imágenes. Alarma de carcinoma: detecta 7 de 13, especificidad 97,6 %; **sin alarma no descarta** |
| Ovario poliquístico (EfficientNet-B0) | normal / folículo dominante / poliquístico | `2_ovario_poliquistico/<clase>` | Exactitud 80,0 % (IC95 75–84 %) en 295 imágenes. **El SOP se diagnostica con los criterios de Rotterdam, no con la imagen** |
| Mioma uterino (U-Net) | ubica el mioma | `3_mioma_uterino/` | Mioma ubicado en el 96,9 % de 128 imágenes. **Solo vio úteros con mioma: no sirve para descartarlo** |

Los **8 tipos de lesión ovárica** (una carpeta cada uno):
- quiste endometriósico (chocolate);
- cistoadenoma seroso;
- cistoadenoma mucinoso;
- teratoma;
- tumor de células de la teca;
- quiste simple;
- ovario normal;
- carcinoma seroso de alto grado, que además enciende la **alarma de malignidad**.

### Filtro de entrada (todas las pantallas)

Una EfficientNet-B0 revisa la imagen **antes** de analizarla. Reconoce el
tipo de imagen en el **99,9 %** de 6.335 imágenes de prueba (fetal,
intraparto, ovario, útero, no es ecografía, ilegible). En esa prueba:
- acepta el **100 %** de las imágenes correctas;
- rechaza entre el **98,8 % y el 100 %** de las de otro análisis;
- rechaza el **99,8 %** o más de las ilegibles y el **100 %** de las que no son ecografía.

**Límite:** con ecografías de otros ecógrafos bajadas de la web analizó el
87,7 %. Un 32,9 % pasó con aviso y un 12,3 % lo tomó por ginecológico. Hay
que validarlo con el ecógrafo del hospital.

`otras/pantalla_equivocada/`:

| Archivo | Dónde se sube | Qué responde |
|---|---|---|
| `E_ovario_en_pantalla_obstetrica.jpg` | Ecografía | Es una ecografía ginecológica → «Masa ovárica» u «Ovario poliquístico» |
| `G_mioma_en_pantalla_obstetrica.jpg` | Ecografía | Es una ecografía ginecológica → «Mioma uterino» |
| `H_intraparto_en_pantalla_obstetrica.png` | Ecografía | Es una ecografía intraparto → Partos → Partograma |
| `F_abdomen_en_pantalla_ginecologica.png` | Ecografía ginecológica → Mioma uterino | Es una ecografía obstétrica → pestaña «Ecografía» |
| `I_ovario_en_opcion_mioma.jpg` | Ecografía ginecológica → Mioma uterino | Es una ecografía de ovario → «Masa ovárica» |
| `J_mioma_en_opcion_masa_ovarica.jpg` | Ecografía ginecológica → Masa ovárica | Es una ecografía de útero → «Mioma uterino» |

`baja_calidad/` son ecografías de prueba dañadas a propósito: pixeladas,
borrosas o reducidas a 80 px. Las de `obstetricia/` se suben en «Ecografía»
(M_intraparto en el Partograma). Las de `ginecologia/` se suben en
«Ecografía ginecológica».

## Origen y licencias

- FETAL_PLANES_DB (Zenodo 3904280, CC BY 4.0).
- Large-Scale Fetal Head Biometry (Zenodo 8265464).
- HC18 (Zenodo).
- FOCUS (Zenodo 14597550).
- Fetal Abdominal Structures (Mendeley Data).
- Multicentre Fetal Biometry 2026.
- Fetal Brain Abnormalities (Roboflow, CC BY 4.0).
- IUGC MICCAI 2024.
- MMOTU OTU_2d (Figshare 25058690).
- Borna et al. 2025 (Frontiers in Physiology).
- Uterine fibroid ultrasound images (Mendeley Data n2zcmcypgb).
- Imagenette (Apache 2.0).

Se usan como muestra académica, según la licencia de cada base. Los
documentos de `otras/no_es_ecografia/documento_*.png` y `D_…` se dibujaron
por programa.

**Apoyo al diagnóstico:** todo hallazgo lo confirma un especialista.
