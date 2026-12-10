# Filtro de entrada de imágenes

Red que mira la imagen **antes** de que la midan las demás redes y reconoce
seis tipos: ecografía fetal, intraparto, de ovario, de útero, no es una
ecografía, o ecografía ilegible (borrosa o pixelada). Si la imagen no sirve
para el análisis elegido, el sistema no la analiza, dice por qué y en qué
pantalla u opción analizarla.

- Red: EfficientNet-B0 (timm, preentrenada en ImageNet), entrada RGB 224×224.
- Archivo en servicio: `modelos-ia/redes/filtro_imagen.pth` + `filtro_imagen.json` (ficha).
- Código del servicio: `servicio-ia/app/filtro_imagen.py`; ruta `POST /api/revisar-imagen`.

## Archivos

| Archivo | Qué hace |
|---|---|
| `entrenar.py` | Arma el catálogo (sin copias), entrena 8 épocas, prueba y exporta |
| `degradaciones.py` | Daño fuerte (→ «ilegible») y daño leve (la imagen sigue legible) |
| `aspecto.py` | Quita el atajo de «pantalla completa del ecógrafo = ginecológica» |
| `sinteticas.py` | Dibuja 3.000 documentos, tablas, gráficos y pantallas de programa |
| `evaluar_politica.py` | Mide la decisión final (aceptar / avisar / rechazar) por pantalla y la guarda en la ficha |
| `salidas/` | Catálogo, registros de consola, `ficha.json` y fichas de versiones anteriores (no van a git) |

Ejecutar (Python del sistema, con GPU):

    python entrenar.py
    python evaluar_politica.py

## Resultados v4 (09/12/2026, prueba interna: 6.335 imágenes no vistas)

- Exactitud 99,94 % (IC 95 % 99,84–99,98), F1 macro 0,999.
- Sensibilidad por clase:
  - fetal 99,95 %;
  - intraparto 100 %;
  - ovario 100 %;
  - útero 100 %;
  - no ecografía 99,96 %;
  - ilegible 99,79 %.
- Pixelado: con 96 px de lado mayor se marca ilegible el 99 %; con 128 px, el 0,7 %.
- Desenfoque: radio del 1,5 % del lado → 100 % ilegible; 1 % → 47 %; 0,5 % → 0 %.

Decisión en el servicio (`decidir` en `servicio-ia/app/filtro_imagen.py`):
- Umbrales: otro ámbito 0,8; otro análisis del mismo ámbito 0,5; no ecografía 0,9.
- Se eligieron con la partición de validación (`evaluar_politica.py --barrido`).
- Cifras de la partición de **prueba** (`salidas/ficha.json` → `politica`):

| Análisis pedido | Imagen correcta aceptada | Imagen de otro análisis rechazada |
|---|---|---|
| Fetal | 100 % | intraparto 100 %, útero 100 %, ovario 98,8 % (1,2 % pasa con aviso) |
| Intraparto | 100 % | fetal 100 %, ovario 100 %, útero 100 % |
| Masa ovárica | 100 % | fetal 99,8 %, intraparto 100 %, útero 100 % |
| Ovario poliquístico | 100 % | fetal 99,8 %, intraparto 100 %, útero 100 % |
| Mioma | 100 % | fetal 99,7 %, intraparto 100 %, ovario 100 % |
| Cualquiera | — | ilegible ≥ 99,8 %; no ecografía 100 % (99 % como «no es ecografía», 1 % como «ecografía no reconocida») |

Además, por regla fija: lado menor < 100 px → «resolución insuficiente»; < 256 px → aviso.

### Ecografías de otros ecógrafos (web)

- 221 imágenes de páginas web: placenta previa, oligohidramnios y caras fetales.
- Se partieron **por caso clínico**: 148 imágenes para entrenar y 73 para probar.
  Una partición alternada había dejado series del mismo caso en los dos lados.
- En la pantalla fetal, de las 73 de prueba:
  - 54,8 % se aceptan;
  - 32,9 % se aceptan con aviso;
  - 12,3 % se rechazan como ginecológicas.
- La red sola las reconoce como obstétricas en el 57,5 % (IC 95 % 46–68 %).

## Límites (dichos tal cual)

- La versión 3 aprendió el **estilo de pantalla del ecógrafo**: las ecografías
  fetales de otros equipos salían como «útero». La v4 lo reduce añadiendo
  imágenes de la web, pero con otro ecógrafo hay que validarla antes de usarla.
- Útero (miomas), intraparto y ovario poliquístico vienen cada uno de **una
  sola base**: la red puede estar reconociendo el equipo y no la anatomía.
- Las 73 imágenes web de prueba son pocas, sin verificación clínica, y se
  miraron al elegir los umbrales: esa prueba no es ciega.
- «Ilegible» se fabricó dañando ecografías reales: no existe una base pública
  de ecografías ilegibles anotadas por especialistas.
- No vio radiografías, tomografías ni resonancias.
- Partición interna por imagen, no por paciente.

## Tamaño de píxel

El filtro no usa el tamaño de píxel. Ese dato solo convierte píxeles a
milímetros; no mejora la imagen. Si las medidas salen imposibles para un
feto o una lesión (`servicio-ia/app/medidas_plausibles.py`), el informe avisa
que el tamaño de píxel probablemente está mal. En DICOM se lee solo.
