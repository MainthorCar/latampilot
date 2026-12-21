"""T1 MANDO 19-12: el Kommu decide parar, salir y acelerar en el Jetour T1. Interruptor: /data/t1_mando_activo
1) Salida: parado, solo sale si el plan del modelo avanza de verdad (velocidad a 2,5 s), y sale con esa misma aceleracion.
2) Autospeed: con camino libre, empuja suave hasta la velocidad fijada (el modelo solo conserva la que trae)."""
import os

import numpy as np

from openpilot.cereal import log
from openpilot.common.realtime import DT_MDL

INTERRUPTOR = "/data/t1_mando_activo"

T_SALIDA = 2.5        # s: en todas las salidas reales del 18 y 19-12 el plan a 2,5 s paso 1,0 m/s; en las falsas no paso 0,8
V_SALIR = 1.0         # m/s
V_CANCELAR = 0.5      # m/s: si el plan se arrepiente, vuelve a quedar retenido
V_FIN_SALIDA = 4.0    # m/s: desde aca maneja solo el plan de siempre
T_MAX_SALIDA = 6.0    # s
A_MAX_SALIDA = 1.3    # m/s2

EMPUJE_GANANCIA = 0.2  # m/s2 por cada m/s que falta
P = log.LongitudinalPersonality
EMPUJE_TOPE = {P.relaxed: 0.40, P.standard: 0.55, P.aggressive: 0.70}  # m/s2


def mando_activo(CP) -> bool:
  return CP.brand == "chery" and CP.openpilotLongitudinalControl and os.path.exists(INTERRUPTOR)


class T1Mando:
  def __init__(self, dt=DT_MDL):
    self.dt = dt
    self.reset()

  def reset(self):
    self.saliendo = False
    self.cnt = 0
    self.cnt_no = 0
    self.t = 0.0
    self.a_salida = 0.0
    self.empuje = 0.0

  def salida(self, sm, parado, a_e2e, stop_e2e, stop_mpc):
    """Devuelve (aceleracion, parar) del modelo. Parado y sin salida decidida: siempre parar."""
    v = max(sm['carState'].vEgo, 0.0)
    vel = sm['modelV2'].velocity
    v25 = float(np.interp(T_SALIDA, vel.t, vel.x)) if len(vel.x) else 0.0
    if parado and not self.saliendo:
      self.cnt = self.cnt + 1 if v25 >= V_SALIR and not stop_mpc else 0
      if self.cnt >= 2:
        self.saliendo, self.t, self.cnt_no = True, 0.0, 0
        self.a_salida = v25 / T_SALIDA
    elif self.saliendo:
      self.t += self.dt
      self.cnt_no = self.cnt_no + 1 if v25 < V_CANCELAR or (parado and stop_mpc) else 0
      if self.cnt_no >= 2 or v > V_FIN_SALIDA or self.t > T_MAX_SALIDA:
        self.saliendo, self.cnt = False, 0
    if self.saliendo:
      self.a_salida += ((v25 - v) / T_SALIDA - self.a_salida) * self.dt / (0.3 + self.dt)  # sin saltos del plan
      return max(a_e2e, float(np.clip(self.a_salida, 0.0, A_MAX_SALIDA))), False
    return a_e2e, stop_e2e or parado

  def autospeed(self, sm, v_cruise, a_modelo, a_e2e, curve_offset):
    """Sube el pedido del modelo hasta el empuje hacia la velocidad fijada. Corta al instante si el plan se acorta."""
    CS = sm['carState']
    m = sm['modelV2']
    v = CS.vEgo
    objetivo = 0.0
    if len(m.position.x) and len(m.velocity.x) and curve_offset == 0.0 and not (CS.leftBlinker or CS.rightBlinker):
      # contra la velocidad que el modelo cree llevar: en ruta la calcula hasta 18% menor que la real
      adelanto = m.position.x[-1] / m.position.t[-1] - m.velocity.x[0]  # velocidad media del plan a 10 s
      final = m.velocity.x[-1] - m.velocity.x[0]
      libre = min(np.interp(adelanto, [-1.5, -0.5], [0.0, 1.0]), np.interp(final, [-2.5, -1.0], [0.0, 1.0]),
                  np.interp(a_modelo, [-0.3, -0.1], [0.0, 1.0]), np.interp(abs(CS.steeringAngleDeg), [10.0, 30.0], [1.0, 0.0]),
                  np.interp(v, [3.0, 6.0], [0.0, 1.0]))
      tope = next((t for p, t in EMPUJE_TOPE.items() if p == sm['selfdriveState'].personality), EMPUJE_TOPE[P.relaxed])
      # lo que le falta al modelo para pedir el empuje hacia la velocidad fijada
      objetivo = float(libre * max(np.clip(EMPUJE_GANANCIA * (v_cruise - v), 0.0, tope) - a_e2e, 0.0)) if v_cruise > v else 0.0
    self.empuje = min(self.empuje, objetivo)                      # baja al instante
    self.empuje += (objetivo - self.empuje) * self.dt / (1.0 + self.dt)  # sube en ~1 s
    return a_e2e + self.empuje
