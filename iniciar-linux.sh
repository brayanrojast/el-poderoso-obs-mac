#!/usr/bin/env bash
# Arranca la consola en http://127.0.0.1:8800 sin abrir navegador. Ver LINUX.md.
# Respeta OBS_DATOS (configuración) y OBS_VIDEOS (grabaciones). Admite argumentos: --demo, --baja...
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
PY="${OBS_PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x .dev/env/bin/python ]; then PY=.dev/env/bin/python; export PATH="$PWD/.dev/env/bin:$PATH"; else PY=python3; fi
fi
# Mezcla de gráficas en C: opcional, pero mucho más ligera
[ -f poderoso/_mezcla.so ] || tools/compilar_mezcla.sh 2>/dev/null || true
exec "$PY" -m poderoso --puerto 8800 "$@"
