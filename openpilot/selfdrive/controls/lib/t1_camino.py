"""T1 CAMINO 20-12 (linea): al doblar en una esquina, el volante sale SOLO de la linea que dibuja el modelo.
La linea es el recorrido de la CAMARA, que va 2,1 m adelante del eje trasero y se abre al doblar. Seguirla como si fuera el
recorrido del auto pide casi el doble de volante. Aca se la pasa primero al eje trasero y se lee cuanto dobla por metro en el
lugar donde va a estar el auto cuando el volante responda. Sin topes ni numeros copiados del conductor.
Comprobado con 21 esquinas suyas: la linea pide lo mismo que el puso, diferencia tipica de 10 a 20 grados de volante.
Solo con guinio, a baja velocidad y con la linea doblando para ese lado. Interruptor: /data/t1_camino_activo"""
import os

import numpy as np

from openpilot.selfdrive.controls.lib.t1_giro import curvatura_volante

INTERRUPTOR = "/data/t1_camino_activo"


def camino_activo(CP) -> bool:
  return CP.brand == "chery" and os.path.exists(INTERRUPTOR)


class SigueCamino:
  V_MAX = 32 / 3.6
  CAMARA = 2.1            # m de la camara adelante del eje trasero (medido: la linea y el recorrido real coinciden a 6 cm)
  EDAD = 0.05             # s entre la foto y el mensaje del modelo
  RETARDO = 0.40          # s: solo si todavia no hay demora aprendida
  # T1 APRENDE 20-12: demora = la que aprende el Kommu del volante real (lagd, igual que sunnypilot) + lo que agregan
  # el suavizado de carcontroller (0,05) y la linea que se cierra al acercarse a la esquina (0,05)
  SUAVIZADO = 0.05
  CIERRE = 0.05
  VENTANA = 4.0           # m de linea en los que se mide cuanto dobla
  FILTRO = 0.12           # s: alisa el temblor entre una linea y la siguiente
  ENTRA = 20.0            # grados que tiene que doblar la linea en los proximos 15 m
  SALE = 8.0
  T_MEZCLA = 0.4          # s para pasar de un pedido al otro
  T_MAX = 15.0            # s como maximo por esquina

  def __init__(self, dt):
    self.dt = dt
    self.aprendido = None  # s, lo pone controlsd con lateralDelay
    self.reset()

  def reset(self):
    self.lado = 0
    self.w = 0.0
    self.t = 0.0
    self.t_modelo = None
    self.linea = None
    self.ang = None       # grados de volante pedidos, derecha +

  def _leer(self, m):
    x, y, h = np.array(m.position.x), np.array(m.position.y), np.array(m.orientation.z)
    self.linea = None
    if len(x) < 33 or len(y) < 33 or len(h) < 33:
      return
    # recorrido del eje trasero
    ex, ey = x - self.CAMARA * np.cos(h), y - self.CAMARA * np.sin(h)
    s = np.r_[0.0, np.cumsum(np.hypot(np.diff(ex), np.diff(ey)))]
    if s[-1] > 5.0 and np.all(np.isfinite(s)) and np.all(np.isfinite(h)):
      self.linea = (s, h)

  def update(self, activo, ahora, t_modelo, m, k, k_real, v, izquierda, derecha):
    """k: curvatura que pide el modelo, k_real: la del auto ahora (las dos: derecha +). Devuelve la curvatura a pedir."""
    edad = ahora - t_modelo
    if not activo or v < 0.3 or v >= self.V_MAX or not 0.0 <= edad < 0.3:
      self.reset()
      return k
    if t_modelo != self.t_modelo:
      self.t_modelo = t_modelo
      self._leer(m)
    if self.linea is None:
      self.reset()
      return k
    s, h = self.linea
    dobla = float(np.degrees(np.interp(15.0, s, h)))  # derecha +
    guinio = int(derecha) - int(izquierda)
    if self.lado == 0 and guinio != 0 and dobla * guinio > self.ENTRA:
      self.lado, self.t = guinio, 0.0
    sigue = self.lado != 0 and dobla * self.lado > self.SALE and guinio != -self.lado and self.t < self.T_MAX
    self.t += self.dt
    self.w = float(np.clip(self.w + (1 if sigue else -1) * self.dt / self.T_MEZCLA, 0.0, 1.0))
    if self.w == 0.0:
      self.lado = 0
      self.ang = None
      return k

    # cuanto dobla la linea, por metro, alrededor de donde va a estar el auto cuando el volante responda
    retardo = self.RETARDO
    if self.aprendido is not None and 0.1 < self.aprendido < 0.6:
      retardo = self.aprendido + self.SUAVIZADO + self.CIERRE
    a = min(v * (edad + self.EDAD + retardo + self.FILTRO), s[-1] - 1.0)
    d, f = max(a - self.VENTANA / 2, 0.0), min(a + self.VENTANA / 2, s[-1])
    k_linea = float(np.interp(f, s, h) - np.interp(d, s, h)) / (f - d)

    grado = curvatura_volante(1.0, v)
    if self.ang is None:
      self.ang = k / grado
    self.ang += (k_linea / grado - self.ang) * self.dt / (self.FILTRO + self.dt)
    return float(self.w * self.ang * grado + (1.0 - self.w) * k)
