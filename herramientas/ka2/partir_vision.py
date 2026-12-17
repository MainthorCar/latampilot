"""Parte el nucleo del modelo 1.0 (Cheddar) en VISION (las convoluciones sobre las 2 imagenes -> mean_1)
y POLITICA (el transformer: mean_1 + historia -> salidas). Verifica que juntos den lo mismo que el nucleo.
Uso: python partir_vision.py nucleo_npu.onnx carpeta_salida"""
import os
import sys
import numpy as np
import onnx
import onnx.utils
import onnxruntime as ort

nucleo, sal = sys.argv[1], sys.argv[2]
os.makedirs(sal, exist_ok=True)
vis, pol = os.path.join(sal, 'vision.onnx'), os.path.join(sal, 'politica.onnx')
onnx.utils.extract_model(nucleo, vis, ['_unsafe_view', '_unsafe_view_1'], ['mean_1'], check_model=True)
onnx.utils.extract_model(nucleo, pol, ['mean_1', 'view_1', 'traffic_convention', 'action_t', 'view_2'],
                         ['outputs', 'unsqueeze_8'], check_model=True)
so = ort.SessionOptions()
so.log_severity_level = 3
sn, sv, sp = (ort.InferenceSession(f, so, providers=['CPUExecutionProvider']) for f in (nucleo, vis, pol))
print('vision  entradas', [(i.name, i.shape) for i in sv.get_inputs()], 'salida', [(o.name, o.shape) for o in sv.get_outputs()])
print('politica entradas', [(i.name, i.shape) for i in sp.get_inputs()])
rng = np.random.default_rng(0)
e = {i.name: (rng.integers(0, 255, i.shape) if 'view' == i.name[:4] and i.shape[1] == 12 else rng.standard_normal(i.shape)).astype(np.float32)
     for i in sn.get_inputs()}
on = sn.run(['outputs'], e)[0]
m1 = sv.run(None, {k: e[k] for k in ('_unsafe_view', '_unsafe_view_1')})[0]
op = sp.run(['outputs'], {'mean_1': m1, **{k: e[k] for k in ('view_1', 'traffic_convention', 'action_t', 'view_2')}})[0]
print('nodos vision', len(onnx.load(vis).graph.node), 'politica', len(onnx.load(pol).graph.node))
print('verificacion: max diferencia partido vs nucleo =', float(np.abs(on - op).max()))
