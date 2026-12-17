"""Reescribe un ONNX con opset 20 a opset 19 para el conversor de Rockchip:
reemplaza cada Gelu (opset 20) por su formula equivalente 0.5*x*(1+erf(x/raiz(2))) (o la version tanh).
Uso: python bajar_opset.py entrada.onnx salida.onnx"""
import sys
import numpy as np
import onnx
from onnx import helper, numpy_helper

m = onnx.load(sys.argv[1])
g = m.graph
tipos = {}
inf = onnx.shape_inference.infer_shapes(m)
for vi in list(inf.graph.value_info) + list(inf.graph.input) + list(inf.graph.output):
  tipos[vi.name] = vi.type.tensor_type.elem_type
nuevos = []
consts = {}
TIPO_NP = {onnx.TensorProto.FLOAT: np.float32, onnx.TensorProto.FLOAT16: np.float16}
tipo_actual = [np.float32]


def const(nombre, valor):
  dt = tipo_actual[0]
  nombre = f'{nombre}_{np.dtype(dt).name}'
  if nombre not in consts:
    g.initializer.append(numpy_helper.from_array(np.array(valor, dtype=dt), nombre))
    consts[nombre] = True
  return nombre


n_gelu = 0
for n in g.node:
  if n.op_type != 'Gelu':
    nuevos.append(n)
    continue
  n_gelu += 1
  x, y = n.input[0], n.output[0]
  tipo_actual[0] = TIPO_NP[tipos.get(x, onnx.TensorProto.FLOAT)]
  aprox = next((a.s.decode() for a in n.attribute if a.name == 'approximate'), 'none')
  if '--tanh' in sys.argv:  # el NPU hace tanh; erf puede caer al CPU (mas lento)
    aprox = 'tanh'
  p = f'gelu{n_gelu}_'
  rapidas = next((a.split('=')[1].split(',') for a in sys.argv if a.startswith('--rapidas=')), [])
  if str(n_gelu) in rapidas:  # esta Gelu con la formula rapida x*sigmoid(1.702x) (el NPU la junta con la Conv)
    nuevos += [
      helper.make_node('Mul', [x, const('c_1702', 1.702)], [p + 's']),
      helper.make_node('Sigmoid', [p + 's'], [p + 'g']),
      helper.make_node('Mul', [x, p + 'g'], [y]),
    ]
    continue
  if '--sigt' in sys.argv:  # = forma tanh exacta, escrita como x*sigmoid(x*(1.5957691+0.0713548*x^2)): 6 pasos
    nuevos += [
      helper.make_node('Mul', [x, x], [p + 'x2']),
      helper.make_node('Mul', [p + 'x2', const('c_0713548', 0.0713548)], [p + 'a']),
      helper.make_node('Add', [p + 'a', const('c_15957691', 1.5957691)], [p + 'b']),
      helper.make_node('Mul', [p + 'b', x], [p + 'z']),
      helper.make_node('Sigmoid', [p + 'z'], [p + 'g']),
      helper.make_node('Mul', [x, p + 'g'], [y]),
    ]
    continue
  if '--sig' in sys.argv:  # x*sigmoid(1.702x): 3 operaciones nativas del NPU (en vez de 9)
    nuevos += [
      helper.make_node('Mul', [x, const('c_1702', 1.702)], [p + 's']),
      helper.make_node('Sigmoid', [p + 's'], [p + 'g']),
      helper.make_node('Mul', [x, p + 'g'], [y]),
    ]
    continue
  if aprox == 'tanh':
    # 0.5*x*(1+tanh(sqrt(2/pi)*(x+0.044715*x^3)))
    nuevos += [
      helper.make_node('Mul', [x, x], [p + 'x2']),
      helper.make_node('Mul', [p + 'x2', x], [p + 'x3']),
      helper.make_node('Mul', [p + 'x3', const('c_044715', 0.044715)], [p + 'a']),
      helper.make_node('Add', [x, p + 'a'], [p + 'b']),
      helper.make_node('Mul', [p + 'b', const('c_s2pi', float(np.sqrt(2 / np.pi)))], [p + 'c']),
      helper.make_node('Tanh', [p + 'c'], [p + 'd']),
    ]
  else:
    nuevos += [
      helper.make_node('Mul', [x, const('c_inv_sqrt2', float(1 / np.sqrt(2)))], [p + 'c']),
      helper.make_node('Erf', [p + 'c'], [p + 'd']),
    ]
  nuevos += [
    helper.make_node('Add', [p + 'd', const('c_uno', 1.0)], [p + 'e']),
    helper.make_node('Mul', [x, p + 'e'], [p + 'f']),
    helper.make_node('Mul', [p + 'f', const('c_medio', 0.5)], [y]),
  ]

del g.node[:]
g.node.extend(nuevos)
for o in m.opset_import:
  if o.domain in ('', 'ai.onnx'):
    o.version = 19
onnx.checker.check_model(m)
onnx.save(m, sys.argv[2])
print(f'Gelu reemplazados: {n_gelu} -> {sys.argv[2]}')
