// capa 1 (KA2): ver rknn_runner.h
#include <cmath>
#include <cstring>
#include <cstddef>
#include <cstdint>

#include "rknn_runner.h"

extern "C" {

// ---------------------------------------------------------------------------
// Preparacion de la imagen para el modelo 1.0, igual que compile_warp.py de comma
// (perspectiva con vecino mas cercano, redondeo "mitad al par", coordenadas recortadas al borde)
// pero en el CPU del KA2. Sale (6, 128, 256) uint8: Y par/par, Y impar/par, Y par/impar,
// Y impar/impar, U, V, el mismo orden que frames_to_tensor.
// frame: buffer NV12 (Y con 'stride' por fila, UV intercalado desde 'uv_offset').
// M_inv: 3x3 por filas, de pixel del modelo (512x256) a pixel de la camara.
static inline int nn_clip(float v, int hi) {
  if (!(v == v)) v = 0.f;  // NaN
  v = nearbyintf(v);       // mitad al par, como Tensor.round
  if (v < 0.f) v = 0.f;
  if (v > (float)hi) v = (float)hi;
  return (int)v;
}

void rkr_warp_nv12(const uint8_t *frame, int cam_w, int cam_h, int stride, int uv_offset,
                   const float *M, uint8_t *out) {
  const int MW = 512, MH = 256, OW = MW / 2, OH = MH / 2, HW = OW * OH;
  // Y
  for (int y = 0; y < MH; y++) {
    const float fy = (float)y;
    uint8_t *row_ch[2] = {out + ((y & 1) + 0) * HW + (y >> 1) * OW, out + ((y & 1) + 2) * HW + (y >> 1) * OW};
    for (int x = 0; x < MW; x++) {
      const float fx = (float)x;
      const float sx = M[0] * fx + M[1] * fy + M[2];
      const float sy = M[3] * fx + M[4] * fy + M[5];
      const float sw = M[6] * fx + M[7] * fy + M[8];
      const int ix = nn_clip(sx / sw, cam_w - 1), iy = nn_clip(sy / sw, cam_h - 1);
      row_ch[x & 1][x >> 1] = frame[(size_t)iy * stride + ix];
    }
  }
  // U y V: M_uv = M * [[1,1,.5],[1,1,.5],[2,2,1]]
  const float U[9] = {M[0], M[1], M[2] * 0.5f, M[3], M[4], M[5] * 0.5f, M[6] * 2.f, M[7] * 2.f, M[8]};
  const int uw = cam_w / 2, uh = cam_h / 2;
  const uint8_t *uv = frame + uv_offset;
  uint8_t *ou = out + 4 * HW, *ov = out + 5 * HW;
  for (int y = 0; y < OH; y++) {
    const float fy = (float)y;
    for (int x = 0; x < OW; x++) {
      const float fx = (float)x;
      const float sx = U[0] * fx + U[1] * fy + U[2];
      const float sy = U[3] * fx + U[4] * fy + U[5];
      const float sw = U[6] * fx + U[7] * fy + U[8];
      const int ix = nn_clip(sx / sw, uw - 1), iy = nn_clip(sy / sw, uh - 1);
      const uint8_t *p = uv + (size_t)iy * stride + 2 * ix;
      ou[y * OW + x] = p[0];
      ov[y * OW + x] = p[1];
    }
  }
}

// Monitoreo del conductor: igual que make_luma_warp de compile_warp.py con --border-fill 16 y salida
// 1440x960, pero escrita directamente reordenada como la usa el modelo: (16, 240, 360) uint8,
// canal = (fila % 4) * 4 + (columna % 4). Fuera de la imagen de la camara: 16.
void rkr_warp_dm(const uint8_t *frame, int cam_w, int cam_h, int stride, const float *M, uint8_t *out) {
  const int OW = 1440, OH = 960, QW = OW / 4, QH = OH / 4, Q = QW * QH;
  // Camino rapido: en comma la transformacion del monitoreo es un recorte (traslacion entera pura).
  // Da exactamente lo mismo que el camino general (x + entero es exacto en float).
  if (M[0] == 1.f && M[1] == 0.f && M[3] == 0.f && M[4] == 1.f && M[6] == 0.f && M[7] == 0.f && M[8] == 1.f &&
      M[2] == nearbyintf(M[2]) && M[5] == nearbyintf(M[5]) && fabsf(M[2]) < 1e6f && fabsf(M[5]) < 1e6f) {
    const int dx = (int)M[2], dy = (int)M[5];
    for (int y = 0; y < OH; y++) {
      uint8_t *base = out + (size_t)((y & 3) * 4) * Q + (size_t)(y >> 2) * QW;
      const int sy = y + dy;
      if (sy < 0 || sy > cam_h - 1) {
        for (int c = 0; c < 4; c++) memset(base + (size_t)c * Q, 16, QW);
        continue;
      }
      const uint8_t *row = frame + (size_t)sy * stride;
      uint8_t *d[4] = {base, base + Q, base + 2 * (size_t)Q, base + 3 * (size_t)Q};
      for (int q = 0; q < QW; q++) {
        const int sx = 4 * q + dx;
        if (sx >= 0 && sx + 3 <= cam_w - 1) {
          const uint8_t *p = row + sx;
          d[0][q] = p[0]; d[1][q] = p[1]; d[2][q] = p[2]; d[3][q] = p[3];
        } else {
          for (int c = 0; c < 4; c++) {
            const int xx = sx + c;
            d[c][q] = (xx >= 0 && xx <= cam_w - 1) ? row[xx] : 16;
          }
        }
      }
    }
    return;
  }
  for (int y = 0; y < OH; y++) {
    const float fy = (float)y;
    uint8_t *base = out + (size_t)((y & 3) * 4) * Q + (size_t)(y >> 2) * QW;
    for (int x = 0; x < OW; x++) {
      const float fx = (float)x;
      const float sx = M[0] * fx + M[1] * fy + M[2];
      const float sy = M[3] * fx + M[4] * fy + M[5];
      const float sw = M[6] * fx + M[7] * fy + M[8];
      float rx = sx / sw, ry = sy / sw;
      if (!(rx == rx)) rx = 0.f;
      if (!(ry == ry)) ry = 0.f;
      rx = nearbyintf(rx);
      ry = nearbyintf(ry);
      uint8_t v = 16;
      if (rx >= 0.f && rx <= (float)(cam_w - 1) && ry >= 0.f && ry <= (float)(cam_h - 1)) {
        v = frame[(size_t)(int)ry * stride + (int)rx];
      }
      base[(size_t)(x & 3) * Q + (x >> 2)] = v;
    }
  }
}

}  // extern "C"
