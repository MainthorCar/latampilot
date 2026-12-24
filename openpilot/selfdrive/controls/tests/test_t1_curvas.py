from types import SimpleNamespace

from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.controls.lib.t1_curvas import GiroCurva

V = 15.0


def giro_extra(k, afuera):
  """Giro extra hacia adentro (m/s2). Curvatura y lineas: derecha +, como en openpilot."""
  centro = afuera if k > 0 else -afuera
  lineas = [SimpleNamespace(y=[centro + y]) for y in (-5.0, -1.7, 1.7, 5.0)]
  m = SimpleNamespace(laneLines=lineas, laneLineProbs=[0.9] * 4)
  giro = GiroCurva(0.01)
  for i in range(300):
    pedido = giro.update(True, (i // 5) * 0.05, m, k, V, False)
  return (abs(pedido) - abs(k)) * V * V


class TestGiroCurva(OpenpilotTestCase):
  @parameterized.expand([(1 / 150,), (-1 / 150,)])
  def test_refuerza_solo_por_afuera(self, k):
    assert 0.05 < giro_extra(k, afuera=0.5) <= GiroCurva.TOPE
    self.assertAlmostEqual(giro_extra(k, afuera=-0.5), 0.0)
    self.assertAlmostEqual(giro_extra(k, afuera=0.0), 0.0)
