// capa 1 (KA2): ver rknn_runner.h
#include <cmath>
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

}  // extern "C"
