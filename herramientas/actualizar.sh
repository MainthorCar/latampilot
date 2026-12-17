#!/usr/bin/env bash
# Actualiza la base de comma y vuelve a apoyar las capas encima.
# Uso: ./herramientas/actualizar.sh v1.1
set -euo pipefail
TAG="${1:?Falta la version de comma, por ejemplo v1.1}"
CAPAS=(capa-1-ka2 capa-2-chery capa-3-t1 capa-4-extras)
cd "$(git rev-parse --show-toplevel)"

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Hay cambios sin guardar. Guardalos (commit) antes de actualizar."; exit 1
fi

echo "== 1. Bajando $TAG de comma"
git fetch origin "refs/tags/$TAG:refs/tags/comma-$TAG" --no-tags
VIEJA=$(git rev-parse base-comma)
NUEVA=$(git rev-parse "comma-$TAG^{commit}")
git branch -f base-comma-anterior "$VIEJA"
for c in "${CAPAS[@]}"; do git branch -f "$c-anterior" "$c"; done
echo "   Copias de seguridad: base-comma-anterior y capa-*-anterior"

echo "== 2. Apoyando las capas sobre $TAG"
ABAJO_VIEJO=$VIEJA
ABAJO_NUEVO=$NUEVA
for c in "${CAPAS[@]}"; do
  echo "-- $c"
  ARRIBA_VIEJO=$(git rev-parse "$c")
  if ! git rebase --onto "$ABAJO_NUEVO" "$ABAJO_VIEJO" "$c"; then
    echo
    echo "CHOQUE en $c. Archivos a arreglar:"
    git diff --name-only --diff-filter=U | sed 's/^/   /'
    echo "Arreglarlos, 'git add' y 'git rebase --continue'; despues correr de nuevo desde esta capa."
    echo "Para volver atras: git rebase --abort (las ramas *-anterior quedan intactas)."
    exit 2
  fi
  ABAJO_VIEJO=$ARRIBA_VIEJO
  ABAJO_NUEVO=$(git rev-parse "$c")
done
git branch -f base-comma "$NUEVA"

echo "== 3. Submodulos de la version nueva"
git submodule update --init --recursive

echo "== 4. Pruebas"
if [ -x herramientas/probar.sh ]; then herramientas/probar.sh; else echo "   (todavia no hay herramientas/probar.sh)"; fi
echo "Listo: capas apoyadas sobre $TAG."
