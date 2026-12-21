# Latampilot 1.1

Sistema de asistencia al manejo para el KommuAssist 2 del Jetour T1 i-DM. Privado y experimental: se prueba en un solo auto.

- Basado en [openpilot](https://github.com/commaai/openpilot) v1.0 de comma.ai (licencia MIT, ver `LICENSE`) y en
  el código del KommuAssist 2 de [Kommu](https://github.com/kommuai/bukapilot).
- El soporte del Jetour T1 i-DM sale de las pruebas en el auto de gaston.
- La numeración de Latampilot es propia. La versión de openpilot se anota solo como base.

| Latampilot | Base | Fecha | Qué trae |
|---|---|---|---|
| 1.0 | openpilot v1.0 | 19-12-2026 | KommuAssist 2 completo, Jetour T1 i-DM, salida con semáforo en verde, apagado a los 30 minutos, cámara ancha con su lente real |
| 1.1 | openpilot v1.0 | 20-12-2026 | El Kommu decide parar, salir y acelerar; freno antes de las curvas; giro con guiño a baja velocidad; sigue la línea del modelo con la demora que aprende del volante; volante sin tabla propia de topes; cede cuando el conductor pone la mano; radares del auto; hora correcta al arrancar |

Piezas: `latampilot-opendbc` (autos y señales), `latampilot-panda` (placa), `latampilot-msgq` (mensajes y video).

Bajar todo: `git clone --recurse-submodules https://github.com/MainthorCar/latampilot.git` y después, adentro,
`git lfs pull --include="*" --exclude=""`.

## Estado de la 1.1

Es una copia exacta de lo instalado en el Kommu el 20-12-2026 a la noche. Los radares del auto todavía no se probaron en la
calle. El giro en las esquinas sigue en prueba: en el último viaje dobló antes de tiempo en varias.

## Interruptores

Son archivos vacíos en `/data` del Kommu. Si el archivo existe, la función está prendida; se lee al arrancar.
Todos estos estaban prendidos en la 1.1:

| Archivo | Función |
|---|---|
| `t1_mando_activo` | El Kommu decide parar, salir y acelerar |
| `t1_curvas_activo` | Freno antes de las curvas y cede a la mano |
| `t1_giro_activo` | Giro con guiño a baja velocidad |
| `t1_camino_activo` | Sigue la línea del modelo |
| `t1_radar_activo` | Radares del auto |
| `t1_pasamano_activo`, `t1_long_activo`, `t1_paso_c_activo`, `t1_salida_lead_activo` | Base del control de velocidad |
