# modeld en el KA2 (capa 1)

En comma 1.0 el modelo de manejo corre entero en la GPU con tinygrad. El KA2 lo corre en su NPU:

| Pieza | Archivo | Qué hace |
|---|---|---|
| Preparar la imagen | `warp_nv12.cc` | Misma perspectiva que `compile_warp.py` de comma (vecino más cercano). Probado: 0 píxeles distintos. 1,8 ms por cámara en un núcleo grande. |
| Correr en el NPU | `rknn_runner.cc` | Escribe las entradas directo en la memoria del NPU, ya en float16 y en su formato nativo. Probado: da byte por byte lo mismo que la herramienta oficial de Rockchip. |
| Memoria del modelo | `npu_model.py` | Lleva los cuadros, deseos y rasgos anteriores, que el ONNX de comma guarda adentro. Probado: da exactamente igual que esas colas. |
| Medir | `medir_npu.cc` | `medir_npu vision.rknn politica.rknn [cuadros] [máscara visión] [máscara política]` |

Medido el 17-12-2026 en el KA2, con el modelo 1.0 partido "sigt": 33 ms por cuadro (visión 15 + política 12 en el NPU, más preparación), núcleos 0-4 y modo ahorro (auto apagado). El modelo viejo tarda hoy 40,7 ms en producción.

## Archivos del modelo (no van en git, pesan 115 MB)

`models/ka2/vision_fp16.rknn` y `models/ka2/politica_fp16.rknn` salen de `driving_supercombo.onnx` de comma:

1. `argpilot/herramientas/bajar_opset.py --sigt`: Gelu exacta escrita como x·sigmoid(…), que el NPU sí corre.
2. `partir_supercombo.py`, luego `partir_vision.py`: núcleo, después visión (→ mean_1) + política.
3. Conversión a rknn fp16, sin cuantizar (rk3588, optimization_level 3).

`models/ka2/metadata.json` guarda las porciones de la salida y el sha256 del ONNX de origen. Hay que regenerarlo cuando cambie el modelo.

## Cuando salga un modelo nuevo de comma

Repetir los 3 pasos y regenerar metadata.json. Después comprobar dos cosas:
- `medir_npu` con `RKR_MUESTRAS` y muestras reales: comparar el camino con el ONNX original.
- La prueba de estado: ModelStateKA2 contra las colas de `partir_supercombo.py`.
