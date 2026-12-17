import os
from typing import cast

from openpilot.common.hardware.base import HardwareBase
from openpilot.common.hardware.comma.hardware import HardwareComma
from openpilot.common.hardware.pc.hardware import HardwarePc
from openpilot.common.hardware.ka2.hardware import Ka2  # capa 1

AGNOS = os.path.isfile('/AGNOS')
KA2 = os.path.isfile('/KA2')  # capa 1: KommuAssist2
COMMA_HARDWARE = AGNOS
PC = not COMMA_HARDWARE and not KA2


if COMMA_HARDWARE:
  HARDWARE = cast(HardwareBase, HardwareComma())
elif KA2:
  HARDWARE = cast(HardwareBase, Ka2())
else:
  HARDWARE = cast(HardwareBase, HardwarePc())
