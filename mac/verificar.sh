#!/usr/bin/env bash
# Instala el .dmg como lo haría una persona y comprueba que la app empaquetada funciona.
set -euo pipefail
DMG="$1"
case "$DMG" in *Colombia*) NOMBRE="La poderosa Colombia"; SRT=9100 ;; *) NOMBRE="El poderoso OBS"; SRT=9001 ;; esac
A="/Applications/$NOMBRE.app"; X="$A/Contents/MacOS/ElPoderosoOBS"
M=$(hdiutil attach -nobrowse "$DMG" | awk -F'\t' '/Volumes/{print $NF}'); rm -rf "$A"; cp -R "$M/$NOMBRE.app" /Applications/; hdiutil detach "$M" >/dev/null
export OBS_DATOS="$RUNNER_TEMP/datos$SRT" OBS_VIDEOS="$RUNNER_TEMP/videos$SRT"
echo "== Diagnóstico"; "$X" --diagnostico --baja | tee "$RUNNER_TEMP/diag.txt"
grep -q "Componentes: completos" "$RUNNER_TEMP/diag.txt"; grep -q "Conexión segura: funciona" "$RUNNER_TEMP/diag.txt"
echo "== Demo en la app con ventana"
open -n "$A" --env OBS_DATOS="$OBS_DATOS" --env OBS_VIDEOS="$OBS_VIDEOS" --args --demo --camaras-demo 1,2 --baja --puerto 8800 --host-srt 127.0.0.1
B=http://127.0.0.1:8800; bien=0
for i in $(seq 60); do
  S=$(curl -s $B/salud || true); echo "$S"
  echo "$S" | grep -q '"camaras": 2' && echo "$S" | grep -qv '"interfaz": 0' && { bien=1; [ "$i" -gt 5 ] && break; }
  sleep 2
done
[ $bien = 1 ] || { cat "$OBS_DATOS/registro.log"; exit 1; }
P() { curl -sf -H 'X-Poderoso: 1' -d "$1" $B/api/accion; echo; }
P '{"accion":"grabar","datos":{"activo":true}}'; sleep 5
P '{"accion":"fundir"}'; sleep 5
# Sin tuberías: grep -q y head cierran antes y, con pipefail, curl contaría como fallo
E=$(curl -s $B/api/estado); echo "${E:0:1500}"
grep -q "\"edicion\": \"$([ $SRT = 9100 ] && echo colombia || echo clasica)\"" <<< "$E"
if [ $SRT = 9100 ]; then
  for t in arpa marcos; do
    P "{\"accion\":\"previo\",\"datos\":{\"escena\":{\"tipo\":\"$t\",\"cams\":[1,2]}}}"; P '{"accion":"cortinilla","datos":{"nombre":"hojas"}}'; sleep 5
    E=$(curl -s $B/api/estado); grep -q "\"programa\": {\"tipo\": \"$t\"" <<< "$E" || { echo "No salió al aire: $t"; exit 1; }
  done
fi
P '{"accion":"grabar","datos":{"activo":false}}'; sleep 6
cat "$OBS_DATOS/registro.log"; ls -l "$OBS_VIDEOS"
ls "$OBS_VIDEOS"/*.mp4 >/dev/null
curl -sf $B/api/imagen/h.jpg | file - | grep JPEG
osascript -e "quit app \"$NOMBRE\"" || pkill -TERM -f ElPoderosoOBS
sleep 6; pgrep -fl 'python3.13 -m poderoso' && { echo "Quedó un proceso vivo"; exit 1; }
codesign --verify --deep --strict "$A" && echo "La firma sigue intacta después de usarla"
if grep -q Traceback "$OBS_DATOS/registro.log"; then exit 1; fi
echo "== Todo bien: $NOMBRE"
