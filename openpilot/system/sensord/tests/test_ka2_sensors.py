# capa 1 (KA2): los sensores del KA2 tienen que armar mensajes validos con el esquema de 1.0
# (17-12: se cayeron en el auto por campos que 1.0 saco: version, sensor, type, status)
import time
import pytest

from openpilot.system.sensord.sensors.icm42670_accel import ICM42670_Accel
from openpilot.system.sensord.sensors.icm42670_gyro import ICM42670_Gyro
from openpilot.system.sensord.sensors.icm42670_temp import ICM42670_Temp
from openpilot.system.sensord.sensors.lis2mdl_magn import LIS2MDL_Magn


@pytest.mark.parametrize("cls", [ICM42670_Accel, ICM42670_Gyro, ICM42670_Temp, LIS2MDL_Magn])
def test_evento_valido(cls):
  s = cls.__new__(cls)
  s.source = 0
  s.bias_counts = (0.0, 0.0, 0.0)
  s.read = lambda reg, n: bytes(range(1, n + 1))
  ev = s.get_event(time.monotonic_ns())
  assert ev.which() in ("acceleration", "gyroUncalibrated", "temperature", "magneticUncalibrated")
  ev.as_reader()
