"""Convierte un modelo ONNX de comma al formato del chip del Kommu (RK3588, sin cuantizar = fp16).
Corre en el Linux de la notebook:  ~/rknn_env/bin/python convertir_rknn.py modelo.onnx salida.rknn"""
import sys
from rknn.api import RKNN

entrada, salida = sys.argv[1], sys.argv[2]
r = RKNN(verbose=False)
r.config(target_platform='rk3588', optimization_level=3)
assert r.load_onnx(model=entrada) == 0, 'no pudo leer el ONNX'
assert r.build(do_quantization=False) == 0, 'no pudo convertir'
assert r.export_rknn(salida) == 0, 'no pudo guardar'
print('CONVERTIDO OK ->', salida)
r.release()
