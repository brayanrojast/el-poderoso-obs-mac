#!/usr/bin/env bash
# Corre un comando pesado respetando las reglas del VPS compartido (ver CLAUDE.md).
revisar() {
  A=$(free -m | awk '/^Mem:/{print $7}'); C=$(cut -d' ' -f1 /proc/loadavg); D=$(df -Pm / | awk 'NR==2{print $4}')
  echo "[pesado] disponible=${A}MB carga=${C} disco=${D}MB" >&2
  [ "$A" -ge 2500 ] && awk "BEGIN{exit !($C<3)}" && [ "$D" -ge 8192 ]
}
revisar || { echo "[pesado] sin recursos: no se corre" >&2; exit 75; }
exec 9>/tmp/pruebas-pesadas.lock
flock -w "${ESPERA:-90}" 9 || { echo "[pesado] el otro Claude tiene el candado" >&2; exit 75; }
revisar || { echo "[pesado] sin recursos: no se corre" >&2; exit 75; }
setsid nice -n 15 "$@" 9>&- & P=$!
trap 'kill -TERM -$P 2>/dev/null' INT TERM
M=99999
while kill -0 $P 2>/dev/null; do
  A=$(free -m | awk '/^Mem:/{print $7}'); [ "$A" -lt $M ] && M=$A
  if [ "$A" -lt 1000 ]; then echo "[pesado] RAM baja (${A}MB): detengo mi prueba" >&2; kill -TERM -$P; sleep 3; kill -KILL -$P 2>/dev/null; wait $P; exit 76; fi
  sleep 1
done
wait $P; R=$?; echo "[pesado] fin código=$R, mínimo disponible=${M}MB" >&2; exit $R
