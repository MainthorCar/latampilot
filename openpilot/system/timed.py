#!/usr/bin/env python3
import datetime
import os
import subprocess
import time
from typing import NoReturn

import openpilot.cereal.messaging as messaging
from openpilot.common.time_helpers import min_date, MAX_DATE, system_time_valid
from openpilot.common.swaglog import cloudlog
from openpilot.common.params import Params
from openpilot.common.gps import get_gps_location_service
from openpilot.common.hardware import KA2

# capa Kommu: el chip de hora del KA2 no tiene bateria. Sin internet arrancaba siempre en la misma
# fecha vieja y dos viajes podian llevar el mismo nombre. Se guarda la ultima hora y se retoma al arrancar.
KA2_LAST_TIME_PATH = "/data/ultima_hora"
KA2_SAVE_EVERY_S = 60.


def set_time(new_time):
  diff = datetime.datetime.now(datetime.UTC).replace(tzinfo=None) - new_time
  if abs(diff) < datetime.timedelta(seconds=10):
    cloudlog.debug(f"Time diff too small: {diff}")
    return

  cloudlog.debug(f"Setting time to {new_time}")
  sudo = "sudo -n " if KA2 else ""  # capa Kommu: en el KA2 este proceso no es root
  try:
    subprocess.run(f"{sudo}date -u -s '{new_time}'", shell=True, check=True)
  except subprocess.CalledProcessError:
    cloudlog.exception("timed.failed_setting_time")


def save_last_time(path: str = KA2_LAST_TIME_PATH) -> None:
  try:
    with open(path + ".tmp", "w") as f:
      f.write(str(time.time_ns() // 10**9))
      f.flush()
      os.fsync(f.fileno())
    os.replace(path + ".tmp", path)
  except OSError:
    cloudlog.exception("timed.failed_saving_time")


def restore_last_time(path: str = KA2_LAST_TIME_PATH) -> None:
  """Solo adelanta el reloj, nunca lo atrasa. El GPS o internet ponen despues la hora exacta."""
  try:
    with open(path) as f:
      saved = datetime.datetime.fromtimestamp(int(f.read()), datetime.UTC).replace(tzinfo=None)
  except (OSError, ValueError, OverflowError):
    return
  now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
  if now < saved < MAX_DATE:
    set_time(saved)


def main() -> NoReturn:
  """
    timed has two responsibilities:
    - getting the current time from GPS
    - publishing the time in the logs

    AGNOS will also use NTP to update the time.
  """

  if KA2:
    restore_last_time()
  last_save = 0.

  params = Params()
  gps_location_service = get_gps_location_service(params)

  pm = messaging.PubMaster(['clocks'])
  sm = messaging.SubMaster([gps_location_service])
  while True:
    sm.update(1000)

    msg = messaging.new_message('clocks')
    msg.valid = system_time_valid()
    msg.clocks.wallTimeNanos = time.time_ns()
    pm.send('clocks', msg)

    if KA2 and time.monotonic() - last_save > KA2_SAVE_EVERY_S:
      save_last_time()
      last_save = time.monotonic()

    gps = sm[gps_location_service]
    gps_time = datetime.datetime.fromtimestamp(gps.unixTimestampMillis / 1000., datetime.UTC).replace(tzinfo=None)
    if not sm.updated[gps_location_service] or (time.monotonic() - sm.logMonoTime[gps_location_service] / 1e9) > 2.0:
      continue
    if not gps.hasFix:
      continue
    if gps_time < min_date() or gps_time > MAX_DATE:
      continue

    set_time(gps_time)
    time.sleep(10)

if __name__ == "__main__":
  main()
