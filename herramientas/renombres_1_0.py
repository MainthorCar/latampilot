#!/usr/bin/env python3
"""Nombres de mensajes que openpilot 1.0 cambio respecto de 0.10.x (mismo numero en el esquema, otro nombre).

Uso: python3 herramientas/renombres_1_0.py archivo [archivo ...]
Cambia en el lugar los nombres viejos por los de 1.0 en codigo Python y C++ traido de Kommu/bukapilot.
Imprime cuantos cambios hizo en cada archivo. No toca nada mas.
"""
import re
import sys

# viejo (0.10.x) -> nuevo (1.0), en camelCase como en log.capnp
SERVICIOS = {
  "roadCameraState": "narrowRoadCameraState",
  "driverCameraState": "cabinCameraState",
  "roadEncodeIdx": "narrowRoadEncodeIdx",
  "driverEncodeIdx": "cabinEncodeIdx",
  "roadEncodeData": "narrowRoadEncodeData",
  "driverEncodeData": "cabinEncodeData",
  "qRoadEncodeIdx": "qNarrowRoadEncodeIdx",
  "qRoadEncodeData": "qNarrowRoadEncodeData",
  "livestreamRoadEncodeIdx": "livestreamNarrowRoadEncodeIdx",
  "livestreamRoadEncodeData": "livestreamNarrowRoadEncodeData",
  "livestreamDriverEncodeIdx": "livestreamCabinEncodeIdx",
  "livestreamDriverEncodeData": "livestreamCabinEncodeData",
  "liveCalibration": "extrinsicsCalibration",
  "liveParameters": "vehicleParameters",
  "liveTorqueParameters": "lateralTorqueParameters",
  "livePose": "deviceMotion",
  "liveDelay": "lateralDelay",
  "liveTracks": "radarTracks",
  "androidLog": "operatingSystemLog",
}


def variantes(viejo, nuevo):
  up = lambda s: s[0].upper() + s[1:]
  yield viejo, nuevo
  # C++ capnp: initRoadCameraState, getRoadCameraState, hasRoadCameraState, ROAD_CAMERA_STATE
  for pre in ("init", "get", "has", "set", "adopt", "disown"):
    yield pre + up(viejo), pre + up(nuevo)
  snake = lambda s: re.sub(r"(?<!^)([A-Z])", r"_\1", s).upper()
  yield snake(viejo), snake(nuevo)


def cambiar(texto):
  total = 0
  for viejo, nuevo in SERVICIOS.items():
    for a, b in variantes(viejo, nuevo):
      texto, n = re.subn(r"(?<![A-Za-z0-9_])" + re.escape(a) + r"(?![A-Za-z0-9_])", b, texto)
      total += n
  return texto, total


if __name__ == "__main__":
  for ruta in sys.argv[1:]:
    with open(ruta, encoding="utf-8") as f:
      t = f.read()
    t2, n = cambiar(t)
    if n:
      with open(ruta, "w", encoding="utf-8") as f:
        f.write(t2)
    print(f"{n:4d}  {ruta}")
