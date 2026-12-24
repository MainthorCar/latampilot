import tempfile
from pathlib import Path

from openpilot.common.test import OpenpilotTestCase
from openpilot.system.huella import huella, interruptores, version


class TestHuella(OpenpilotTestCase):
  def test_cambia_con_el_codigo(self):
    with tempfile.TemporaryDirectory() as d:
      f = Path(d) / "openpilot/selfdrive/controls/lib/t1_curvas.py"
      f.parent.mkdir(parents=True)
      f.write_text("a = 1\n")
      (Path(d) / "README.md").write_text("# Latampilot 1.1\n\ntexto\n")
      antes = huella(d)
      assert huella(d) == antes
      f.write_text("a = -1\n")
      assert huella(d) != antes
      assert version(d) == "Latampilot 1.1"

  def test_interruptores(self):
    with tempfile.TemporaryDirectory() as d:
      for n in ("t1_giro_activo", "t1_curvas_activo", "otro"):
        (Path(d) / n).touch()
      assert interruptores(d) == ["t1_curvas", "t1_giro"]
