"""T1 GIRO 19-12 / 20-12: el guinio a baja velocidad le avisa al modelo que se va a doblar (deseos turnLeft / turnRight de comma).
El aviso se da UNA vez (repetirlo le afloja el giro) y se sostiene hasta terminar la esquina: solo, el modelo se lo olvida
a los 6,6 s y endereza a mitad del giro. Interruptor: /data/t1_giro_activo"""
import math
import os

from openpilot.common.realtime import DT_MDL

INTERRUPTOR = "/data/t1_giro_activo"
V_AVISO = 32 / 3.6
EDAD_AVISO = 100      # cuadros (5 s): edad en la que queda el aviso mientras se sostiene
RUMBO_FIN = 65.0      # grados ya doblados: deja de sostenerlo (el modelo lo recuerda 1,6 s mas, lo que falta de la esquina)


def giro_activo(brand) -> bool:
  return brand == "chery" and os.path.exists(INTERRUPTOR)


def curvatura_volante(angulo, v) -> float:
  """Curvatura (1/m, izquierda +) que da el volante en el T1. Medida con el giroscopo: error < 6 % hasta 360 grados."""
  return math.radians(angulo) / (41.44 * (1 + 0.0016 * v * v))


class T1Aviso:
  def __init__(self, dt=DT_MDL):
    self.dt = dt
    self.reset()

  def reset(self):
    self.lado = 0
    self.rumbo = 0.0      # grados doblados hacia el lado del guinio
    self.termino = False
    self.sostener = False

  def update(self, CS, activo) -> int:
    """1 izquierda, -1 derecha, 0 sin aviso. Cada vez que pasa de 0 a un lado cuenta como aviso nuevo para el modelo."""
    lado = 0 if CS.leftBlinker == CS.rightBlinker else (1 if CS.leftBlinker else -1)
    if lado == 0 or not activo:
      self.reset()
      return 0
    if lado != self.lado:
      self.reset()
      self.lado = lado
      return 0
    self.rumbo = max(self.rumbo + lado * math.degrees(CS.vEgo * curvatura_volante(CS.steeringAngleDeg, CS.vEgo)) * self.dt, 0.0)
    self.termino = self.termino or self.rumbo >= RUMBO_FIN
    if CS.vEgo >= V_AVISO or CS.vEgo < 0.3 or self.termino:
      self.sostener = False
      return 0
    self.sostener = True
    return lado


def sostener_aviso(hist) -> None:
  """hist: memoria de avisos del modelo (cuadros x deseos, el mas nuevo al final). No deja que el aviso de giro se venza."""
  n = len(hist)
  q = hist[:, 1:3].max(axis=1).nonzero()[0]
  if len(q) and n - q[-1] > EDAD_AVISO:
    col = 1 + int(hist[q[-1], 1:3].argmax())
    hist[:, 1:3] = 0
    hist[n - EDAD_AVISO, col] = 1
