"""capa 4 (extras): que version de Latampilot esta andando de verdad. El commit del registro no alcanza: si los archivos
se copian al Kommu sin commit, queda el anterior. La huella sale del contenido de los archivos que manejan."""
import hashlib
from pathlib import Path

from openpilot.common.basedir import BASEDIR

ARCHIVOS = (
  "openpilot/selfdrive/controls/**/*.py",
  "openpilot/selfdrive/modeld/**/*.py",
  "openpilot/selfdrive/modeld/ka2/*.cc",
  "openpilot/selfdrive/modeld/models/ka2/*",
  "openpilot/common/transformations/*.py",
  "opendbc_repo/opendbc/car/chery/*.py",
  "opendbc_repo/opendbc/safety/modes/chery.h",
)


def huella(base: str = BASEDIR) -> str:
  h = hashlib.sha256()
  raiz = Path(base)
  for ruta in sorted({p for patron in ARCHIVOS for p in raiz.glob(patron) if p.is_file() and "tests" not in p.parts}):
    h.update(str(ruta.relative_to(raiz)).encode() + b"\0")
    with open(ruta, "rb") as f:
      h.update(hashlib.file_digest(f, "sha256").digest())
  return h.hexdigest()[:12]


def version(base: str = BASEDIR) -> str:
  """Primera linea del README, por ejemplo "Latampilot 1.1"."""
  try:
    with open(Path(base) / "README.md") as f:
      return f.readline().strip("# \n")
  except OSError:
    return "desconocida"


def interruptores(datos: str = "/data") -> list[str]:
  return sorted(p.name.removesuffix("_activo") for p in Path(datos).glob("t1_*_activo"))
