# third_party del KA2 (capa 1)

Copiado de bukapilot jetour (Kommu) para compilar en el KommuAssist2:

- `rknpu/include`: cabeceras del NPU de Rockchip (rknn).
- `opencl/include`: cabeceras OpenCL (GPU Mali).
- `linux/include`: cabeceras del kernel que usa camerad de Kommu.
- `libyuv/include`: cabeceras de libyuv. La biblioteca `libyuv.a` de arm64 no esta en el repo
  (en Kommu va por Git LFS): se copia del KA2 a `libyuv/ka2_arm64/lib/` al compilar.
