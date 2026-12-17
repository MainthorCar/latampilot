#pragma once

#include "msgq/visionipc/visionbuf.h"

enum VisionStreamValues : VisionStreamType {
  VISION_STREAM_NARROW_ROAD = 0,
  VISION_STREAM_CABIN = 1,
  VISION_STREAM_WIDE_ROAD = 2,
  VISION_STREAM_MAP = 3,

  // capa 1 (KommuAssist2), mismos numeros que bukapilot:
  // flujos DMA privados para encoderd y las 4 camaras laterales de sidecamerad
  VISION_STREAM_ENC_ROAD = 4,
  VISION_STREAM_ENC_DRIVER = 5,
  VISION_STREAM_ENC_WIDE_ROAD = 6,
  VISION_STREAM_SIDE_FRONT_LEFT = 7,
  VISION_STREAM_SIDE_FRONT_RIGHT = 8,
  VISION_STREAM_SIDE_BACK_LEFT = 9,
  VISION_STREAM_SIDE_BACK_RIGHT = 10,
  VISION_STREAM_MAX = 11,

  // nombres viejos que usa el codigo de Kommu
  VISION_STREAM_ROAD = VISION_STREAM_NARROW_ROAD,
  VISION_STREAM_DRIVER = VISION_STREAM_CABIN,
};

// capa 1 (Kommu): flujo privado de encoderd para cada camara
inline VisionStreamType encoder_stream_for_camera(VisionStreamType stream) {
  switch (stream) {
    case VISION_STREAM_ROAD: return VISION_STREAM_ENC_ROAD;
    case VISION_STREAM_DRIVER: return VISION_STREAM_ENC_DRIVER;
    case VISION_STREAM_WIDE_ROAD: return VISION_STREAM_ENC_WIDE_ROAD;
    default: return VISION_STREAM_MAX;
  }
}
