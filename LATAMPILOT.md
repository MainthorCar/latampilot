# Latampilot 1.0

Sistema de asistencia al manejo para el KommuAssist 2 del Jetour T1 i-DM. Privado y experimental: se prueba en un solo auto.

- Basado en [openpilot](https://github.com/commaai/openpilot) v1.0 de comma.ai (licencia MIT, ver `LICENSE`) y en
  el código del KommuAssist 2 de [Kommu](https://github.com/kommuai/bukapilot).
- El soporte del Jetour T1 i-DM sale de las pruebas en el auto de gaston.
- La numeración de Latampilot es propia. La versión de openpilot se anota solo como base.

| Latampilot | Base | Fecha | Qué trae |
|---|---|---|---|
| 1.0 | openpilot v1.0 | 19-12-2026 | KommuAssist 2 completo, Jetour T1 i-DM, salida con semáforo en verde, apagado a los 30 minutos, cámara ancha con su lente real |

Piezas: `latampilot-opendbc` (autos y señales), `latampilot-panda` (placa), `latampilot-msgq` (mensajes y video).

Bajar todo: `git clone --recurse-submodules https://github.com/MainthorCar/latampilot.git` y después, adentro,
`git lfs pull --include="*" --exclude=""`.
