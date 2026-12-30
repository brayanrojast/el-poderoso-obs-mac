#!/usr/bin/env bash
# Baja un OBS, lo abre con el complemento ya instalado y corre su prueba. Uso: obs_real.sh 32|33 CARPETA_DE_SALIDA
set -uo pipefail
serie="$1"; sal="$2"; mkdir -p "$sal"; sal="$(cd "$sal" && pwd)"
v=$(gh api "repos/obsproject/obs-studio/releases?per_page=100" -q '.[]|select(.prerelease|not)|.tag_name' | grep "^$serie\." | head -1)
echo "== OBS $v"; t="$RUNNER_TEMP/obs-$v"; mkdir -p "$t"
if [ "$(uname)" = Darwin ]; then
  [ "$(uname -m)" = arm64 ] && a=Apple || a=Intel
  gh release download "$v" -R obsproject/obs-studio -p "OBS-Studio-*-macOS-$a.dmg" -D "$t" --clobber || exit 1
  m=$(hdiutil attach -nobrowse "$t"/*.dmg | sed -n 's#.*\(/Volumes/.*\)#\1#p' | tail -1)
  rm -rf "$t/OBS.app"; cp -R "$m/OBS.app" "$t/"; hdiutil detach "$m" >/dev/null
  conf="$HOME/Library/Application Support/obs-studio"; exe="$t/OBS.app/Contents/MacOS/OBS"; dir="$t"; export SINCRO_PRUEBA="$sal"
else
  gh release download "$v" -R obsproject/obs-studio -p "OBS-Studio-*-Windows-x64.zip" -D "$t" --clobber || exit 1
  (cd "$t" && 7z x -y ./*.zip >/dev/null)
  conf="$(cygpath "$APPDATA")/obs-studio"; dir="$t/bin/64bit"; exe="./obs64.exe"; export SINCRO_PRUEBA="$(cygpath -w "$sal")"
fi
rm -rf "$conf/basic" "$conf/logs"; mkdir -p "$conf"
for f in global user; do printf '[General]\nFirstRun=true\nEnableAutoUpdates=false\nMacOSPermissionsDialogLastShown=99\n' > "$conf/$f.ini"; done
cd "$dir"
"$exe" --multi --disable-updater --disable-missing-files-check > "$sal/salida.txt" 2>&1 & p=$!
for i in $(seq 90); do kill -0 $p 2>/dev/null || break; sleep 1; done
if kill -0 $p 2>/dev/null; then echo "OBS no cerró solo"; screencapture -x "$sal/pantalla.png" 2>/dev/null; kill -9 $p; c=99; else wait $p; c=$?; fi
echo "salida de OBS: $c a los $i s"
cat "$conf"/logs/*.txt > "$sal/registro.txt" 2>/dev/null
cat "$sal/resultado.txt" 2>/dev/null; grep -a "sincronizar-microfonos.*después\|memory leaks\|Failed to load\|sincronizar-microfonos.*not loaded" "$sal/registro.txt"
[ $c = 0 ] && grep -q "^BIEN  RESULTADO" "$sal/resultado.txt" && exit 0
echo "== FALLÓ en OBS $v"; tail -60 "$sal/registro.txt"; exit 1
