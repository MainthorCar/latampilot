#!/usr/bin/env python3
"""
capa 4 (extras): VIGIA del KA2.

Anota en texto simple todo lo raro desde que el Kommu prende, para revisarlo despues
(el usuario no puede ver una pantalla). No controla nada: solo escucha mensajes.

Archivo: /data/vigia/<fecha-hora del arranque>.txt  (se guardan los ultimos 60)

Anota:
- procesos que se caen, no arrancan o se reinician
- errores del registro (errorLogMessage)
- alertas de openpilot (cambios de alertType), activar/desactivar
- placa panda: fallas, controles permitidos, encendido, seguridad, mensajes bloqueados
- temperatura, memoria y espacio
- modelo de manejo y monitoreo: tiempo por cuadro y cuadros perdidos
- servicios que dejan de llegar o llegan invalidos (solo con el auto encendido)
- version, huella del codigo e interruptores (tambien quedan en el registro de cada viaje)
- resumen cada 5 minutos
"""
import json
import os
import time
import datetime

from openpilot.cereal import messaging
from openpilot.common.realtime import Ratekeeper
from openpilot.common.swaglog import cloudlog
from openpilot.system.huella import huella, interruptores, version

VIGIA_DIR = "/data/vigia"
MAX_ARCHIVOS = 60
RESUMEN_CADA_S = 300.
MODELO_LENTO_S = 0.050      # el KA2 mide ~33 ms por cuadro
DM_LENTO_S = 0.050
CUADROS_PERDIDOS_PCT = 5.
VERSION_A_LOS_S = 20.       # s despues de encender: para entonces ya esta grabando
TEMP_ALTA_C = 80.

# servicios que deben llegar con el auto encendido
SERVICIOS_ONROAD = ['carState', 'carControl', 'controlsState', 'selfdriveState', 'modelV2', 'driverStateV2',
                    'driverMonitoringState', 'narrowRoadCameraState', 'cabinCameraState', 'deviceMotion',
                    'longitudinalPlan', 'radarState', 'extrinsicsCalibration', 'vehicleParameters']
SERVICIOS_SIEMPRE = ['deviceState', 'pandaStates', 'peripheralState', 'managerState', 'errorLogMessage']


def _ahora():
  return datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]


class Vigia:
  def __init__(self):
    os.makedirs(VIGIA_DIR, exist_ok=True)
    archivos = sorted(f for f in os.listdir(VIGIA_DIR) if f.endswith(".txt"))
    for f in archivos[:-MAX_ARCHIVOS + 1] if len(archivos) >= MAX_ARCHIVOS else []:
      try:
        os.remove(os.path.join(VIGIA_DIR, f))
      except OSError:
        pass
    self.ruta = os.path.join(VIGIA_DIR, datetime.datetime.now().strftime("%Y-%m-%d--%H-%M-%S") + ".txt")
    self.f = open(self.ruta, "a", buffering=1)

    self.sm = messaging.SubMaster(SERVICIOS_SIEMPRE + SERVICIOS_ONROAD, poll='deviceState',
                                  ignore_alive=SERVICIOS_ONROAD, ignore_valid=SERVICIOS_ONROAD,
                                  ignore_avg_freq=SERVICIOS_ONROAD + SERVICIOS_SIEMPRE)
    self.procesos = {}          # nombre -> (running, pid)
    self.reinicios = {}
    self.alerta = None
    self.enabled = None
    self.panda = {}
    self.onroad = False
    self.onroad_desde = 0.
    self.servicio_mal = set()
    self.ultimo_resumen = time.monotonic()
    self.cuenta = {"errores": 0, "alertas": 0, "caidas": 0, "modelo_lento": 0, "dm_lento": 0, "perdidos": 0}
    self.peor_modelo = 0.
    self.peor_dm = 0.
    self.peor_temp = 0.
    self.modelo_lento_activo = False
    self.dm_lento_activo = False
    self.perdidos_activo = False
    self.temp_alta = False
    self.anotar("VIGIA arranco (openpilot 1.0 KA2). Solo escucha, no controla nada.")
    self.version = None
    self.version_en_viaje = False
    try:
      self.version = {"version": version(), "huella": huella(), "interruptores": interruptores()}
      self.anotar(f"VERSION: {self.version}")
    except Exception:
      cloudlog.exception("vigia: no pude leer la version")

  def anotar(self, texto):
    try:
      self.f.write(f"{_ahora()}  {texto}\n")
    except Exception:
      cloudlog.exception("vigia: no pude escribir")

  # ---------- revisiones ----------
  def revisar_procesos(self):
    ms = self.sm['managerState']
    for p in ms.processes:
      prev = self.procesos.get(p.name)
      actual = (p.running, p.pid)
      if prev is not None:
        if prev[0] and not p.running and p.shouldBeRunning:
          self.cuenta["caidas"] += 1
          self.anotar(f"PROCESO CAIDO: {p.name} (codigo de salida {p.exitCode})")
        elif prev[0] and p.running and prev[1] != p.pid:
          self.reinicios[p.name] = self.reinicios.get(p.name, 0) + 1
          self.cuenta["caidas"] += 1
          self.anotar(f"PROCESO REINICIADO: {p.name} (vez {self.reinicios[p.name]})")
        elif not prev[0] and p.running and self.onroad:
          self.anotar(f"proceso arranco: {p.name}")
      if p.shouldBeRunning and not p.running and (prev is None or prev[0]):
        if self.onroad and time.monotonic() - self.onroad_desde > 15:
          self.anotar(f"PROCESO QUE DEBERIA ANDAR Y NO ANDA: {p.name} (codigo {p.exitCode})")
      self.procesos[p.name] = actual

  def revisar_errores(self):
    if self.sm.updated['errorLogMessage']:
      self.cuenta["errores"] += 1
      txt = str(self.sm['errorLogMessage'])
      try:
        d = json.loads(txt)
        txt = f"{d.get('ctx', {}).get('daemon', '')} {d.get('msg', '')} {str(d.get('exc_info', ''))[-300:]}"
      except Exception:
        pass
      self.anotar(f"ERROR REGISTRO: {txt[:600]}")

  def revisar_alertas(self):
    if not self.sm.updated['selfdriveState']:
      return
    ss = self.sm['selfdriveState']
    if ss.alertType != self.alerta:
      if ss.alertType:
        self.cuenta["alertas"] += 1
        self.anotar(f"ALERTA: {ss.alertType}  | {ss.alertText1} {ss.alertText2}".strip())
      elif self.alerta:
        self.anotar("alerta terminada")
      self.alerta = ss.alertType
    if ss.enabled != self.enabled:
      if self.enabled is not None:
        self.anotar("ACTIVADO" if ss.enabled else "DESACTIVADO")
      self.enabled = ss.enabled

  def revisar_panda(self):
    if not self.sm.updated['pandaStates'] or len(self.sm['pandaStates']) == 0:
      return
    ps = self.sm['pandaStates'][0]
    estado = {
      "encendido": bool(ps.ignitionLine or ps.ignitionCan),
      "controles permitidos": bool(ps.controlsAllowed),
      "seguridad": str(ps.safetyModel),
      "fallas": ",".join(str(f) for f in ps.faults),
      "latido perdido": bool(ps.heartbeatLost),
      "chequeos de seguridad invalidos": bool(ps.safetyRxChecksInvalid),
    }
    for k, v in estado.items():
      if self.panda.get(k) != v:
        if k in self.panda or v not in (False, ""):
          self.anotar(f"PANDA {k}: {self.panda.get(k)} -> {v}")
        self.panda[k] = v
    for clave, valor in (("bloqueados", ps.safetyTxBlocked), ("rx invalidos", ps.safetyRxInvalid)):
      prev = self.panda.get("n_" + clave, valor)
      if valor > prev:
        self.anotar(f"PANDA mensajes {clave}: +{valor - prev} (total {valor})")
      self.panda["n_" + clave] = valor

  def revisar_equipo(self):
    if not self.sm.updated['deviceState']:
      return
    ds = self.sm['deviceState']
    onroad = bool(ds.started)
    if onroad != self.onroad:
      self.anotar("=== AUTO ENCENDIDO (onroad) ===" if onroad else "=== AUTO APAGADO (offroad) ===")
      self.onroad = onroad
      self.onroad_desde = time.monotonic()
      self.servicio_mal.clear()
      self.version_en_viaje = False
    t = max([ds.maxTempC] + list(ds.cpuTempC))
    self.peor_temp = max(self.peor_temp, t)
    if t > TEMP_ALTA_C and not self.temp_alta:
      self.anotar(f"TEMPERATURA ALTA: {t:.0f} C (estado {ds.thermalStatus}, ventilador {ds.fanSpeedPercentDesired}%)")
    self.temp_alta = t > TEMP_ALTA_C
    if ds.memoryUsagePercent > 85 and self.sm.frame % 600 == 0:
      self.anotar(f"MEMORIA ALTA: {ds.memoryUsagePercent}%")
    if 0 < ds.freeSpacePercent < 10 and self.sm.frame % 6000 == 0:
      self.anotar(f"POCO ESPACIO: {ds.freeSpacePercent:.0f}% libre")

  def revisar_modelos(self):
    if self.sm.updated['modelV2']:
      m = self.sm['modelV2']
      self.peor_modelo = max(self.peor_modelo, m.modelExecutionTime)
      lento = m.modelExecutionTime > MODELO_LENTO_S
      if lento and not self.modelo_lento_activo:
        self.cuenta["modelo_lento"] += 1
        self.anotar(f"MODELO LENTO: {m.modelExecutionTime*1000:.0f} ms por cuadro")
      self.modelo_lento_activo = lento
      perdidos = m.frameDropPerc > CUADROS_PERDIDOS_PCT
      if perdidos and not self.perdidos_activo:
        self.cuenta["perdidos"] += 1
        self.anotar(f"CUADROS PERDIDOS: {m.frameDropPerc:.1f}%")
      self.perdidos_activo = perdidos
    if self.sm.updated['driverStateV2']:
      d = self.sm['driverStateV2']
      self.peor_dm = max(self.peor_dm, d.modelExecutionTime)
      lento = d.modelExecutionTime > DM_LENTO_S
      if lento and not self.dm_lento_activo:
        self.cuenta["dm_lento"] += 1
        self.anotar(f"MONITOREO LENTO: {d.modelExecutionTime*1000:.0f} ms")
      self.dm_lento_activo = lento

  def revisar_servicios(self):
    if not self.onroad or time.monotonic() - self.onroad_desde < 20:
      return
    for s in SERVICIOS_ONROAD:
      mal = not (self.sm.alive[s] and self.sm.valid[s])
      if mal and s not in self.servicio_mal:
        motivo = "no llega" if not self.sm.alive[s] else "llega invalido"
        self.anotar(f"SERVICIO {s}: {motivo}")
        self.servicio_mal.add(s)
      elif not mal and s in self.servicio_mal:
        self.anotar(f"servicio {s}: volvio bien")
        self.servicio_mal.discard(s)

  def revisar_version(self):
    if self.version and self.onroad and not self.version_en_viaje and time.monotonic() - self.onroad_desde > VERSION_A_LOS_S:
      self.version_en_viaje = True
      cloudlog.event("latampilot_version", **self.version)

  def resumen(self):
    if time.monotonic() - self.ultimo_resumen < RESUMEN_CADA_S:
      return
    self.ultimo_resumen = time.monotonic()
    c = self.cuenta
    self.anotar(f"resumen: {'onroad' if self.onroad else 'offroad'} | errores {c['errores']} | alertas {c['alertas']} | "
                f"caidas {c['caidas']} | modelo peor {self.peor_modelo*1000:.0f} ms (lento {c['modelo_lento']} veces) | "
                f"monitoreo peor {self.peor_dm*1000:.0f} ms | cuadros perdidos {c['perdidos']} | temp max {self.peor_temp:.0f} C")

  def paso(self):
    self.sm.update(0)
    for revisar in (self.revisar_equipo, self.revisar_procesos, self.revisar_errores, self.revisar_alertas,
                    self.revisar_panda, self.revisar_modelos, self.revisar_servicios,
                    self.revisar_version, self.resumen):
      try:
        revisar()
      except Exception:
        cloudlog.exception(f"vigia: fallo {revisar.__name__}")


def main():
  v = Vigia()
  rk = Ratekeeper(20, print_delay_threshold=None)
  while True:
    v.paso()
    rk.keep_time()


if __name__ == "__main__":
  main()
