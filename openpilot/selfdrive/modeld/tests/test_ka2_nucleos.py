from unittest.mock import patch

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.modeld.ka2 import nucleos


class TestNucleos(OpenpilotTestCase):
  def pedir(self, apagado):
    def config(cores, prioridad):
      if apagado and cores == 7:
        raise OSError(22, "Invalid argument")
    with patch.object(nucleos, "nucleo_prendido", return_value=not apagado), \
         patch.object(nucleos, "config_realtime_process", side_effect=config) as c:
      nucleos.tomar_nucleo(7, 5, espera_s=0.0)
    return [x.args for x in c.call_args_list]

  def test_prendido(self):
    assert self.pedir(apagado=False) == [(7, 5)]

  def test_apagado_no_se_cae(self):
    assert self.pedir(apagado=True) == [(7, 5), (nucleos.NUCLEOS_CHICOS, 5)]
