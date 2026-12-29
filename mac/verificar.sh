#!/usr/bin/env bash
# Instala el .dmg como lo haría una persona y comprueba que la app empaquetada funciona.
set -euo pipefail
DMG="$1"
# macOS no trae `timeout`: cada paso tiene su límite y dice cuál se colgó
L() { local s=$1; shift; echo "[$(date +%T)] $*" | cut -c1-160 >&2; perl -e 'alarm shift; exec @ARGV or die $!' "$s" "$@" || { local r=$?; [ $r = 142 ] && echo "SE COLGÓ más de $s s: $*" >&2; return $r; }; }
falla() {
  r=$?; [ $r = 0 ] && return; set +e +o pipefail
  echo "== Falló ($r): $DMG"; echo "-- registro"; tail -45 "$OBS_DATOS/registro.log" | cut -c1-220
  echo "-- motor"; grep -v '^ *File .*lib/python3.13/\|^$' "$RUNNER_TEMP/motor$SRT.txt" | cut -c1-200 | head -90
  echo "-- cierres"; /usr/bin/python3 mac/cierres.py
  echo "-- procesos"; ps ax -o pid,etime,pcpu,command | grep "[p]oderos" | cut -c1-160
  pkill -KILL -f "$A/" ; return $r
}
trap falla EXIT
case "$DMG" in *Colombia*) NOMBRE="La poderosa Colombia"; SRT=9100 ;; *) NOMBRE="El poderoso OBS"; SRT=9001 ;; esac
A="/Applications/$NOMBRE.app"; X="$A/Contents/MacOS/ElPoderosoOBS"
M=$(L 120 hdiutil attach -nobrowse "$DMG" | awk -F'\t' '/Volumes/{print $NF}'); rm -rf "$A"; cp -R "$M/$NOMBRE.app" /Applications/; L 60 hdiutil detach "$M" >/dev/null
export OBS_DATOS="$RUNNER_TEMP/datos$SRT" OBS_VIDEOS="$RUNNER_TEMP/videos$SRT"
echo "== Diagnóstico"; OBS_DEPURAR=100 L 210 "$X" --diagnostico --baja 2>&1 | tee "$RUNNER_TEMP/diag.txt"
grep -q "Componentes: completos" "$RUNNER_TEMP/diag.txt"; grep -q "Mezcla de gráficas: nativa.*exacta" "$RUNNER_TEMP/diag.txt"; grep -q "App para: $(uname -m)" "$RUNNER_TEMP/diag.txt"; grep -q "Conexión segura: funciona" "$RUNNER_TEMP/diag.txt"
echo "== Demo en la app con ventana"
L 60 open -n "$A" --stderr "$RUNNER_TEMP/motor$SRT.txt" --env OBS_DEPURAR=75 --env OBS_DATOS="$OBS_DATOS" --env OBS_VIDEOS="$OBS_VIDEOS" --args --demo --camaras-demo 1,2 --baja --puerto 8800 --host-srt 127.0.0.1
B=http://127.0.0.1:8800; bien=0
for i in $(seq 35); do
  S=$(curl -s -m 5 $B/salud || true); echo "$S"
  echo "$S" | grep -q '"camaras": 2' && echo "$S" | grep -qv '"interfaz": 0' && { bien=1; [ "$i" -gt 5 ] && break; }
  sleep 2
done
[ $bien = 1 ] || { echo "No llegaron las dos cámaras"; exit 1; }
P() { curl -sf -m 40 -H 'X-Poderoso: 1' -d "$1" $B/api/accion; echo; }
P '{"accion":"grabar","datos":{"activo":true}}'; sleep 5
P '{"accion":"fundir"}'; sleep 5
# Sin tuberías: grep -q y head cierran antes y, con pipefail, curl contaría como fallo
E=$(curl -s -m 10 $B/api/estado); echo "${E:0:1500}"
grep -q "\"edicion\": \"$([ $SRT = 9100 ] && echo colombia || echo clasica)\"" <<< "$E"
if [ $SRT = 9100 ]; then
  for t in arpa marcos; do
    P "{\"accion\":\"previo\",\"datos\":{\"escena\":{\"tipo\":\"$t\",\"cams\":[1,2]}}}"; P '{"accion":"cortinilla","datos":{"nombre":"hojas"}}'; sleep 5
    E=$(curl -s -m 10 $B/api/estado); grep -q "\"programa\": {\"tipo\": \"$t\"" <<< "$E" || { echo "No salió al aire: $t"; exit 1; }
  done
fi
P '{"accion":"grabar","datos":{"activo":false}}'; sleep 6
[ "$(grep -c "Modo demo: cámaras" "$OBS_DATOS/registro.log")" = 1 ] || { echo "El motor se reinició solo"; exit 1; }
cat "$OBS_DATOS/registro.log"; ls -l "$OBS_VIDEOS"
ls "$OBS_VIDEOS"/*.mp4 >/dev/null
# La vertical se apaga y se enciende sin tocar la horizontal
P '{"accion":"ajustes","datos":{"cambios":{"vertical_activa":false}}}'; sleep 5
E=$(curl -s -m 10 $B/api/estado); grep -q '"v": 0.0' <<< "$E" || { echo "La vertical no se apagó"; exit 1; }
P '{"accion":"ajustes","datos":{"cambios":{"vertical_activa":true}}}'; sleep 6
E=$(curl -s -m 10 $B/api/estado); grep -q '"v": 0.0' <<< "$E" && { echo "La vertical no volvió"; exit 1; }
curl -sf -m 10 $B/api/imagen/h.jpg -o "$RUNNER_TEMP/h.jpg"; file "$RUNNER_TEMP/h.jpg" | grep JPEG
[ "$(pgrep -f "python3.13 -m poderoso --" | wc -l)" -le 1 ] || { echo "Hay procesos congelados"; exit 1; }
L 25 osascript -e "quit app \"$NOMBRE\"" || pkill -TERM -f ElPoderosoOBS
for i in $(seq 20); do pgrep -f "python3.13 -m poderoso" >/dev/null || break; sleep 1; done; pgrep -fl 'python3.13 -m poderoso' && { echo "Quedó un proceso vivo"; exit 1; }
codesign --verify --deep --strict "$A" && echo "La firma sigue intacta después de usarla"
if grep -q Traceback "$OBS_DATOS/registro.log"; then exit 1; fi
if grep -qi "vulkan\|failed assertion" "$RUNNER_TEMP/motor$SRT.txt"; then echo "El decodificador usó Vulkan"; exit 1; fi
echo "== Todo bien: $NOMBRE"
