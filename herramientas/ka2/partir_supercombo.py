"""Parte el supercombo nuevo de comma en:
  - NUCLEO (va al chip NPU del Kommu): recibe las 2 imagenes ya apiladas (uint8 1x12x128x256 c/u),
    la historia de deseos, la historia de rasgos (32 cuadros), trafico y action_t.
  - COLAS (en Python/numpy, trivial): manejan la memoria de cuadros/deseos/rasgos, igual que el modelo original.
Y verifica que nucleo+colas den EXACTAMENTE lo mismo que el modelo entero durante varios pasos.
Uso: python partir_supercombo.py modelo_op19.onnx nucleo.onnx"""
import sys
import numpy as np
import onnx
import onnx.utils
import onnxruntime as ort

ENTRADAS = ['_unsafe_view', '_unsafe_view_1', 'view_1', 'traffic_convention', 'action_t', 'view_2']
SALIDAS = ['outputs', 'unsqueeze_8']


def partir(entrada, salida):
  onnx.utils.extract_model(entrada, salida, ENTRADAS, SALIDAS, check_model=True)
  m = onnx.load(salida)
  # conservar metadatos (output_slices, checkpoint)
  orig = onnx.load(entrada, load_external_data=False)
  del m.metadata_props[:]
  m.metadata_props.extend(orig.metadata_props)
  onnx.save(m, salida)
  print('nucleo guardado:', salida, '| entradas:', [(i.name, [d.dim_value for d in i.type.tensor_type.shape.dim]) for i in m.graph.input])


class Colas:
  """La memoria del modelo, igual que dentro del ONNX original (paso 4 = 5 cuadros por segundo)."""
  def __init__(self):
    self.img = np.zeros((2, 5, 6, 128, 256), np.uint8)
    self.des = np.zeros((132, 1, 8), np.float32)
    self.feat = np.zeros((128, 1, 512), np.float32)

  def entradas(self, new_img, desire, traffic, action_t):
    self.img = np.concatenate([self.img[:, 1:], new_img[:, None]], axis=1)
    self.des = np.concatenate([self.des[1:], desire.reshape(1, 1, 8)], axis=0)
    return {
      '_unsafe_view': self.img[0, 0::4].reshape(1, 12, 128, 256),
      '_unsafe_view_1': self.img[1, 0::4].reshape(1, 12, 128, 256),
      'view_1': self.des.reshape(-1, 4, 1, 8),
      'traffic_convention': traffic, 'action_t': action_t,
      'view_2': self.feat[0::4].transpose(1, 0, 2).reshape(1, 32, 1, 512),
    }

  def despues(self, rasgo_nuevo):
    self.feat = np.concatenate([self.feat[1:], rasgo_nuevo.reshape(1, 1, 512)], axis=0)


if __name__ == '__main__':
  entrada, salida = sys.argv[1], sys.argv[2]
  partir(entrada, salida)
  so = ort.SessionOptions()
  so.log_severity_level = 3
  full = ort.InferenceSession(entrada, so, providers=['CPUExecutionProvider'])
  core = ort.InferenceSession(salida, so, providers=['CPUExecutionProvider'])
  est = {i.name: np.zeros([d for d in i.shape], np.uint8 if 'uint8' in i.type else np.float32)
         for i in full.get_inputs() if i.name.startswith('state_')}
  colas = Colas()
  rng = np.random.default_rng(1)
  peor = 0.0
  for paso in range(12):
    new_img = rng.integers(0, 255, (2, 6, 128, 256)).astype(np.uint8)
    desire = np.zeros(8, np.float32)
    if paso == 3:
      desire[1] = 1
    tr = np.array([[1, 0]], np.float32)
    at = np.array([[0.3, 0.5]], np.float32)
    names = [o.name for o in full.get_outputs()]
    of = dict(zip(names, full.run(names, {**est, 'new_img': new_img, 'desire': desire, 'traffic_convention': tr, 'action_t': at})))
    for k in est:
      est[k] = of['next_' + k]
    oc = core.run(SALIDAS, colas.entradas(new_img, desire, tr, at))
    colas.despues(oc[1])
    dif = float(np.abs(of['outputs'] - oc[0]).max())
    peor = max(peor, dif)
  print(f'verificacion 12 pasos: maxima diferencia entero vs partido = {peor}')
