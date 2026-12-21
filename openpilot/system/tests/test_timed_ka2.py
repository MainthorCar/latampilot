import datetime

from openpilot.system import timed


class Reloj:
  def __init__(self, monkeypatch):
    self.puesto = []
    monkeypatch.setattr(timed, "set_time", self.puesto.append)


def test_guarda_y_retoma_hacia_adelante(monkeypatch, tmp_path):
  r = Reloj(monkeypatch)
  p = tmp_path / "hora"
  futuro = int(datetime.datetime.now(datetime.UTC).timestamp()) + 3600
  p.write_text(str(futuro))
  timed.restore_last_time(str(p))
  assert [t.replace(tzinfo=datetime.UTC).timestamp() for t in r.puesto] == [futuro]


def test_nunca_atrasa_ni_usa_basura(monkeypatch, tmp_path):
  r = Reloj(monkeypatch)
  p = tmp_path / "hora"
  timed.restore_last_time(str(p))  # no existe
  for txt in ("", "hola", "1000", "99999999999", "9" * 40):
    p.write_text(txt)
    timed.restore_last_time(str(p))
  assert r.puesto == []


def test_guardar(tmp_path):
  p = tmp_path / "hora"
  timed.save_last_time(str(p))
  assert abs(int(p.read_text()) - datetime.datetime.now(datetime.UTC).timestamp()) < 3
