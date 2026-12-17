"""capa Kommu: Params con el comportamiento de openpilot 0.10 que espera el codigo de Kommu.

En openpilot 1.0, Params.put() y put_bool() escriben en segundo plano (no esperan al disco) y
ya no existen put_nonblocking()/put_bool_nonblocking(). El codigo que viene de bukapilot
(app, navegacion, subida de viajes, camaras laterales, etc.) a veces escribe un ajuste y otro
proceso lo lee enseguida, asi que aca put()/put_bool() vuelven a esperar al disco, como antes.

Ademas la app manda casi todo como texto: si un ajuste es numero/JSON/si-no y llega texto,
se convierte aca en vez de fallar.
"""
import json

from openpilot.common.params import Params as _Params, ParamKeyFlag, ParamKeyType, UnknownKeyName

__all__ = ["Params", "ParamKeyFlag", "ParamKeyType", "UnknownKeyName"]


def _from_text(t, dat):
  if not isinstance(dat, str):
    return dat
  if t == ParamKeyType.INT:
    return int(float(dat.strip()))
  if t == ParamKeyType.FLOAT:
    return float(dat.strip())
  if t == ParamKeyType.BOOL:
    return dat.strip().lower() in ("1", "true", "yes", "on")
  if t == ParamKeyType.JSON:
    return json.loads(dat)
  if t == ParamKeyType.BYTES:
    return dat.encode()
  return dat


class Params(_Params):
  def put(self, key, dat, block=True):
    try:
      super().put(key, dat, block=block)
    except TypeError:
      super().put(key, _from_text(self.get_type(key), dat), block=block)

  def put_bool(self, key, val, block=True):
    super().put_bool(key, val, block=block)

  def put_nonblocking(self, key, dat):
    self.put(key, dat, block=False)

  def put_bool_nonblocking(self, key, val):
    super().put_bool(key, val, block=False)
