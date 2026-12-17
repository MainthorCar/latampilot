#pragma once

// capa 1 (KommuAssist2): conexion USB con la panda.
// openpilot 1.0 dejo solo SPI; la placa Kedua del KA2 esta en USB (3801:ddcc).
// Es la clase PandaUsbHandle de openpilot 0.10.3 con la misma interfaz que PandaSpiHandle de 1.0.

#include <atomic>
#include <cstdint>
#include <mutex>
#include <string>
#include <vector>

#include <libusb-1.0/libusb.h>

#include "selfdrive/pandad/panda_comms.h"

class PandaUsbHandle {
public:
  std::string hw_serial;
  std::atomic<bool> connected = true;

  PandaUsbHandle(std::string serial);
  ~PandaUsbHandle();

  int control_write(uint8_t request, uint16_t param1, uint16_t param2, unsigned int timeout=TIMEOUT);
  int control_read(uint8_t request, uint16_t param1, uint16_t param2, unsigned char *data, uint16_t length, unsigned int timeout=TIMEOUT);
  int bulk_write(unsigned char endpoint, unsigned char* data, int length, unsigned int timeout=TIMEOUT);
  int bulk_read(unsigned char endpoint, unsigned char* data, int length, unsigned int timeout=TIMEOUT);
  void cleanup();

  static std::vector<std::string> list();

private:
  libusb_context *ctx = NULL;
  libusb_device_handle *dev_handle = NULL;
  std::recursive_mutex hw_lock;
  void handle_usb_issue(int err, const char func[]);
};
