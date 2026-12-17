# kommu-op: openpilot 1.0 por capas para el Kommu del Jetour T1

Carpeta de trabajo: en la notebook (Ubuntu de Windows) `~/op1/kommu-op`.
Copia de este texto: `C:\kommu new\op1\LEEME.md`.

## La idea, en simple

El programa se arma como una torta de 5 pisos. Cada piso es una "rama" de git
(una pila de cambios con nombre). Cuando comma saque una versión nueva, se
cambia **solo el piso de abajo** y los otros se vuelven a apoyar encima.
Si un piso choca con lo nuevo, el programa dice cuál y en qué archivo,
y solo se arregla eso.

| Piso | Rama | Qué tiene | De dónde sale |
|---|---|---|---|
| 0 | `base-comma` | openpilot original, tal cual | comma (hoy v1.0, 15-12-2026) |
| 1 | `capa-1-ka2` | todo lo que hace andar la placa del Kommu: cámaras, procesador de IA (RKNN), sensores, grabación, GPS, pantalla | Kommu (bukapilot), ~300 archivos |
| 2 | `capa-2-chery` | el auto: Chery/Jetour en opendbc y en el panda | Kommu (opendbc y panda de kommuai) |
| 3 | `capa-3-t1` | nuestros parches del T1 (stop & go, 0x394, manos, volante, lateral, salida...) | repo `MainthorCar/kommu-t1` |
| 4 | `capa-4-extras` | cosas nuevas nuestras: app en la pantalla del auto, señales nuevas, etc. | nosotros |

Regla de oro: **nunca se edita el piso 0**. Lo de comma no se toca; todo lo
nuestro va en los pisos 1 a 4. Así actualizar es reemplazar el piso 0.

## Cómo se actualiza cuando salga openpilot 1.1 (o la que sea)

```
cd ~/op1/kommu-op
./herramientas/actualizar.sh v1.1
```

El script:
1. baja la versión nueva de comma y mueve `base-comma` ahí;
2. vuelve a apoyar los pisos 1, 2, 3 y 4 en orden;
3. si un piso choca, para y muestra la lista de archivos en conflicto de ese piso;
4. si todo entra, compila y corre las pruebas de seguridad del panda.

Nada de esto toca el Kommu. Instalar en el Kommu es otro paso, con respaldo y con tu OK.

## Qué cambió Kommu sobre openpilot (para el piso 1)

Medido el 17-12 comparando bukapilot jetour (3af05761b) contra openpilot 0.10.3:
430 archivos. Sin sonidos, pruebas ni imágenes quedan 317. Por zona:
modeld 40 (correr el modelo en el NPU), camerad 39 (cámaras Rockchip),
hardware 28 (placa ka2), loggerd 20, sensord 14, appbridged 13 (el puente con la
app del celular de Kommu), controls 12, transformations 12, ubloxd 10, ui 10,
nav 9, etc. Lista completa: `~/op1/kommu_cambios_vs_0103.txt`.

## Lo que hay que rehacer (no se copia tal cual)

- **modeld**: en 1.0 el modelo es uno solo (`driving_supercombo.onnx`, 70 MB) y comma lo
  corre con tinygrad. Kommu corre dos modelos (visión + política) en el NPU. Hay que
  convertir el modelo único a RKNN y hacer el "runner" nuevo. Acá se mide el tiempo por cuadro.
- **Python**: 1.0 pide numpy 2; el Kommu tiene numpy 1.26 en su sistema. Se usa un
  entorno aparte dentro de /data, sin tocar el sistema.
- **Estructura**: en 1.0 el código está dentro de una carpeta `openpilot/`. Los parches
  viejos hay que moverlos de lugar.

## Volante a la derecha (revisado 17-12)

openpilot le avisa al modelo de qué lado se maneja (`modeld.py` línea 772,
`traffic_convention`, sale del detector de conductor). En los últimos 8 viajes el Kommu
siempre dijo "volante a la izquierda" (isRHD = False, probabilidad 0,00–0,02) y el
parámetro guardado `IsRhdDetected` = 0. En el código de Kommu no aparece otra cosa
atada a "volante a la derecha". Igual, en el piso 1 se revisa archivo por archivo.
