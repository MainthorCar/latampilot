"""capa 1 (KA2): prepara el modelo de monitoreo del conductor de openpilot 1.0 para el NPU.

  1. Gelu (forma tanh) -> la misma formula escrita con Sigmoid ("sigt"), que el NPU corre.
  2. Corta la entrada: el modelo recibe la imagen 1440x960 aplanada en uint8, la divide por 255 y la
     reordena en 16 canales de 240x360 (cada bloque de 4x4 pixeles -> 16 canales). Ese reordenamiento
     lo hace warp_nv12.cc (rkr_warp_dm) y la division una tabla en rknn_runner.cc, asi el NPU recibe
     'permute_1' (1,16,240,360) ya listo.
  3. Verifica con onnxruntime que (reordenar en numpy + modelo cortado) == modelo original.
  4. Convierte a rknn fp16 (sin cuantizar).
Uso (WSL, ~/rknn_env): python armar_dm_ka2.py dmonitoring_model.onnx carpeta_salida
"""
import os
import subprocess
import sys

import numpy as np
import onnx
import onnx.utils
import onnxruntime as ort

AQUI = os.path.dirname(os.path.abspath(__file__))
orig, sal = sys.argv[1], sys.argv[2]
os.makedirs(sal, exist_ok=True)
sigt = os.path.join(sal, 'dm_sigt.onnx')
cortado = os.path.join(sal, 'dm_ka2.onnx')
subprocess.check_call([sys.executable, os.path.join(AQUI, 'bajar_opset.py'), orig, sigt, '--sigt'])
onnx.utils.extract_model(sigt, cortado, ['permute_1', 'calib'], ['outputs'], check_model=True)
m = onnx.load(cortado)
o = onnx.load(orig, load_external_data=False)
del m.metadata_props[:]
m.metadata_props.extend(o.metadata_props)
onnx.save(m, cortado)


def s2d(img_u8):  # (960, 1440) uint8 -> (1, 16, 240, 360) fp16 / 255, como el modelo
  x = (img_u8.astype(np.float16) / np.float16(255)).reshape(240, 4, 360, 4)  # [rq, rr, cq, cr]
  return x.transpose(1, 3, 0, 2).reshape(1, 16, 240, 360)                   # canal = rr*4 + cr


so = ort.SessionOptions()
so.log_severity_level = 3
s_orig = ort.InferenceSession(orig, so, providers=['CPUExecutionProvider'])
s_sigt = ort.InferenceSession(sigt, so, providers=['CPUExecutionProvider'])
s_cort = ort.InferenceSession(cortado, so, providers=['CPUExecutionProvider'])
rng = np.random.default_rng(0)
peor_corte, peor_formula = 0., 0.
for k in range(4):
  img = rng.integers(0, 256, (960, 1440), dtype=np.uint8)
  calib = (rng.standard_normal((1, 3)) * 0.05).astype(np.float32)
  a = s_sigt.run(None, {'input_img': img.reshape(1, -1), 'calib': calib})[0]
  b = s_cort.run(None, {'permute_1': s2d(img), 'calib': calib})[0]
  c = s_orig.run(None, {'input_img': img.reshape(1, -1), 'calib': calib})[0]
  peor_corte = max(peor_corte, float(np.abs(a.astype(np.float32) - b.astype(np.float32)).max()))
  peor_formula = max(peor_formula, float(np.abs(a.astype(np.float32) - c.astype(np.float32)).max()))
print('corte + reordenamiento en numpy vs modelo sin cortar: max dif', peor_corte, '(tiene que ser 0)')
print('formula Gelu sigt vs original: max dif', peor_formula, '| escala', float(np.abs(c).max()))
assert peor_corte == 0.0

from rknn.api import RKNN  # noqa: E402
r = RKNN(verbose=False)
r.config(target_platform='rk3588', optimization_level=3)
assert r.load_onnx(model=cortado) == 0
assert r.build(do_quantization=False) == 0
assert r.export_rknn(os.path.join(sal, 'dmonitoring_fp16.rknn')) == 0
r.release()
print('listo:', os.path.join(sal, 'dmonitoring_fp16.rknn'))
