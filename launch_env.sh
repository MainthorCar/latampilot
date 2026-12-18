#!/usr/bin/env bash

export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export VECLIB_MAXIMUM_THREADS=1

if [ -z "$AGNOS_VERSION" ]; then
  export AGNOS_VERSION="20.8"
fi

export STAGING_ROOT="/data/safe_staging"

# capa 1 (KA2/T1): no mandar consultas de diagnostico (VIN y versiones) a las computadoras del auto al arrancar.
# bukapilot tampoco las mandaba; sin esto 1.0 manda 171 en cada encendido. El auto se elige en la app (CarName).
export SKIP_FW_QUERY=1
