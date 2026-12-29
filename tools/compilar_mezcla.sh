#!/usr/bin/env bash
# Compila poderoso/mezcla.c junto al código. Uso: tools/compilar_mezcla.sh [carpeta de poderoso]
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
D="${1:-poderoso}"; COMP="${CC:-cc}"
case "$(uname -m)" in x86_64) M=-msse4.2 ;; *) M= ;; esac
[ "$(uname)" = Darwin ] && M="$M -arch $(uname -m) -mmacosx-version-min=12.0"
"$COMP" -O3 $M -std=c11 -Wall -fPIC -shared poderoso/mezcla.c -o "$D/_mezcla.so"
