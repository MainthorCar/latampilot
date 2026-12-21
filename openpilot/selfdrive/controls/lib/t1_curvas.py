"""T1 CURVAS 19-12: tomar firme las curvas y frenar antes de las cerradas en el Jetour T1. Interruptor: /data/t1_curvas_activo
1) GiroCurva (controlsd): en curva, si el auto va del lado de afuera segun las lineas, agrega giro. Nunca saca giro ni actua en recta.
2) FrenoCurva (planificador): frena antes segun lo cerrada que es la curva, con la velocidad REAL del auto."""
import os

import numpy as np

INTERRUPTOR = "/data/t1_curvas_activo"


def curvas_activo(CP) -> bool:
  return CP.brand == "chery" and os.path.exists(INTERRUPTOR)


class GiroCurva:
  V_MIN = 11.0                # m/s
  LIBRE = 0.10                # m: hasta aca no corrige
  K_POS = 1.5                 # m/s2 de giro extra por cada metro hacia afuera
  K_VEL = 0.9                 # m/s2 por cada m/s con que se sigue abriendo
  TOPE = 0.6                  # m/s2 de giro extra como maximo
  TOPE_REL = 0.25             # y nunca mas que este pedazo del giro que ya pide el modelo
  RAPIDEZ = 0.8               # m/s3

  def __init__(self, dt):
    self.dt = dt
    self.reset()

  def reset(self):
    self.extra = 0.0          # m/s2, con el signo de la curva
    self.afuera = None
    self.vel = 0.0
    self.t = None
    self.objetivo = 0.0

  def _medir(self, t, m, k, v):
    """Una vez por cuadro de camara: cuanto y con que rapidez va hacia afuera."""
    dt = 0.05 if self.t is None else t - self.t
    self.t = t
    self.objetivo = 0.0
    if len(m.laneLines) < 4 or not len(m.laneLines[1].y):
      self.afuera = None
      return
    izq, der = m.laneLines[1].y[0], m.laneLines[2].y[0]
    a_lat = abs(k) * v * v
    if min(m.laneLineProbs[1], m.laneLineProbs[2]) < 0.5 or not 2.6 < der - izq < 4.3 or a_lat < 0.4:
      self.afuera = None
      self.vel = 0.0
      return
    afuera = -np.sign(k) * (izq + der) / 2  # k < 0 = derecha; centro a la derecha del auto = auto afuera
    if self.afuera is not None and 0.0 < dt < 0.3:
      self.vel += (np.clip((afuera - self.afuera) / dt, -1.0, 1.0) - self.vel) * dt / (0.4 + dt)
    self.afuera = afuera
    if afuera > self.LIBRE:
      pedido = self.K_POS * (afuera - self.LIBRE) + self.K_VEL * self.vel
      self.objetivo = float(np.clip(pedido, 0.0, min(self.TOPE, self.TOPE_REL * a_lat)) * np.interp(a_lat, [0.4, 0.8], [0.0, 1.0]))

  def update(self, activo, t_modelo, m, k, v, mano):
    """Devuelve la curvatura pedida, con el refuerzo sumado."""
    if not activo or v < self.V_MIN or mano:
      self.reset()
      return k
    if t_modelo != self.t:
      self._medir(t_modelo, m, k, v)
    paso = self.RAPIDEZ * self.dt
    self.extra = float(np.clip(self.objetivo, max(self.extra - 2 * paso, 0.0), self.extra + paso))
    return k + float(np.sign(k)) * self.extra / (v * v)


# giro lateral admitido: 2,8 m/s2 es el valor de Comma (curve_speed.py) y el que usa gaston en ciudad; a 100 km/h una curva de 3 le resulta facil
_V = np.linspace(3.0, 45.0, 421)
_K_MAX = np.interp(_V * 3.6, [60.0, 100.0], [2.8, 3.5]) / _V ** 2  # curva mas cerrada que admite cada velocidad


def v_comoda(k):
  return np.interp(-np.abs(k), -_K_MAX, _V)


class FrenoCurva:
  T_MAX = 7.0                 # s de plan que mira
  A_EMPEZAR = -0.35            # m/s2: recien ahi empieza, antes alcanza con no acelerar
  A_MIN = -2.0
  MARGEN = 0.7                # s antes de la curva ya a la velocidad
  JERK = 1.5                  # m/s3

  def __init__(self, dt):
    self.dt = dt
    self.reset()

  def reset(self):
    self.frenando = False
    self.cnt = 0
    self.cnt_fin = 0
    self.a = 0.0
    self.v_obj = 0.0
    self.suelto = True

  def update(self, m, v, a_actual):
    """Devuelve la aceleracion maxima permitida por la curva (None = sin limite)."""
    if len(m.orientationRate.z) < 33 or len(m.position.x) < 33 or v < 4.0:
      self.reset()
      return None
    t = np.array(m.position.t)
    vm = np.maximum(np.array(m.velocity.x), 1.0)
    k = np.array(m.orientationRate.z) / vm
    k = np.convolve(np.r_[k[0], k, k[-1]], [0.25, 0.5, 0.25], 'valid')
    j = t <= self.T_MAX
    s = np.maximum(np.array(m.position.x)[j] - v * self.MARGEN, 4.0)
    vc = v_comoda(k[j])
    a_i = np.where(vc < v, (vc ** 2 - v ** 2) / (2 * s), 0.0)
    a_i = np.maximum(a_i, -0.4 - 0.7 * np.maximum(v - vc, 0.0))  # si sobra poca velocidad, freno suave
    i = int(np.argmin(a_i))
    a_req = float(a_i[i])
    # en curva: sin empuje cuando ya se usa buena parte del giro comodo
    uso = float(np.max(np.abs(k[t <= 2.5]) / np.interp(v, _V, _K_MAX)))
    tope = float(np.interp(uso, [0.45, 0.8], [2.0, 0.0]))
    if not self.frenando:
      self.cnt = self.cnt + 1 if a_req < self.A_EMPEZAR else 0
      if self.cnt >= 4:
        self.frenando, self.a, self.cnt_fin = True, min(a_actual, 0.0), 0
    if self.frenando:
      self.cnt_fin = self.cnt_fin + 1 if a_req > -0.1 else 0
      if self.cnt_fin >= 6:
        self.frenando, self.cnt = False, 0
      paso = self.JERK * self.dt
      self.a = float(np.clip(max(a_req, self.A_MIN), self.a - paso, self.a + paso))
      self.v_obj = float(vc[i])
      return min(self.a, tope)
    return tope if tope < 2.0 else None
