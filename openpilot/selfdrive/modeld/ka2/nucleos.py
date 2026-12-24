"""capa 1 (KA2): en ahorro de energia (auto apagado) hardwared apaga los nucleos 5, 6 y 7. Pedir un nucleo apagado da
OSError 22 y el proceso se cae. Aca se lo espera un momento y, si sigue apagado, se usan los nucleos chicos."""
import time
from pathlib import Path

from openpilot.common.realtime import config_realtime_process
from openpilot.common.swaglog import cloudlog

NUCLEOS_CHICOS = [0, 1, 2, 3]  # nunca se apagan
ESPERA_S = 3.0                 # al dar contacto los nucleos vuelven enseguida


def nucleo_prendido(nucleo: int) -> bool:
  try:
    return Path(f"/sys/devices/system/cpu/cpu{nucleo}/online").read_text().strip() == "1"
  except FileNotFoundError:
    return True  # un nucleo sin este archivo no se puede apagar


def tomar_nucleo(nucleo: int, prioridad: int, espera_s: float = ESPERA_S) -> None:
  limite = time.monotonic() + espera_s
  while not nucleo_prendido(nucleo) and time.monotonic() < limite:
    time.sleep(0.05)
  try:
    config_realtime_process(nucleo, prioridad)
  except OSError:
    cloudlog.warning(f"nucleo {nucleo} apagado: sigue en los nucleos {NUCLEOS_CHICOS}")
    config_realtime_process(NUCLEOS_CHICOS, prioridad)
