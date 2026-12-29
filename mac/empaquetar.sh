#!/usr/bin/env bash
# Construye la .app y el .dmg en un Mac Intel. Uso: mac/empaquetar.sh VERSION
set -euo pipefail
cd "$(dirname "$0")/.."
V="$1"; PBS=20261215; PY=3.13.18
[ "$(uname -m)" = x86_64 ] || { echo "Esto se compila en Intel"; exit 1; }
C="$PWD/build/cache"; APP="$PWD/build/El poderoso OBS.app"
mkdir -p "$C" dist; rm -rf "$APP"
# El Python ya podado queda en la caché de Actions
if [ ! -f "$C/python/.listo" ]; then
  rm -rf "$C/python"
  curl -fsSL --retry 3 "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS/cpython-$PY+$PBS-x86_64-apple-darwin-install_only_stripped.tar.gz" | tar xz -C "$C"
  P="$C/python/bin/python3.13"
  "$P" -m pip install -q --disable-pip-version-check --no-cache-dir --only-binary=:all: --no-deps -r mac/requisitos.txt
  "$P" -m pip install -q --disable-pip-version-check --no-cache-dir --only-binary=:all: -r mac/requisitos-python.txt
  L="$C/python/lib/python3.13"
  "$P" -S mac/podar.py "$L/site-packages"
  rm -rf "$L"/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3} "$L"/site-packages/{pip,pip-*,setuptools,numpy/tests,numpy/*/tests} \
    "$C"/python/{include,share} "$C"/python/lib/{tcl*,tk*,itcl*,thread*,libtcl*,libtk*,pkgconfig} "$L"/lib-dynload/_tkinter*
  touch "$C/python/.listo"
fi
R="$APP/Contents/Resources"
mkdir -p "$APP/Contents/MacOS" "$R/app"
cp -R "$C/python" "$R/python"; rm -f "$R/python/.listo"
cp -R poderoso "$R/app/"; find "$R/app" -name __pycache__ -prune -exec rm -rf {} +
sed "s/@VERSION@/$V/g" mac/Info.plist > "$APP/Contents/Info.plist"; plutil -lint "$APP/Contents/Info.plist"
"$R/python/bin/python3.13" mac/icono.py build/icono.iconset && iconutil -c icns build/icono.iconset -o "$R/icono.icns"
clang -arch x86_64 -mmacosx-version-min=12.0 -fobjc-arc -O2 -Wall -framework Cocoa -framework WebKit -framework AVFoundation \
  mac/lanzador.m -o "$APP/Contents/MacOS/ElPoderosoOBS"
# Todo compilado de antemano: escribir dentro de la app rompería la firma
"$R/python/bin/python3.13" -m compileall -q -j 4 --invalidation-mode unchecked-hash "$R/app" "$R/python/lib/python3.13" || true
xattr -cr "$APP"
echo "Firmando"
find "$APP/Contents/Resources" -type f \( -name '*.dylib' -o -name '*.so' -o -perm +111 \) -print0 | while IFS= read -r -d '' f; do
  file -b "$f" | grep -q Mach-O && printf '%s\0' "$f"; done | xargs -0 -n 40 codesign --force --sign - --timestamp=none 2>/dev/null
codesign --force --sign - --timestamp=none "$APP"
codesign --verify --deep --strict "$APP" && echo "Firma ad-hoc correcta"
du -sh "$APP"
D=build/dmg; rm -rf $D; mkdir -p $D; mv "$APP" $D/; ln -s /Applications $D/Applications; cp mac/LEEME.txt "$D/LÉEME.txt"
N="El-poderoso-OBS-$V-intel.dmg"; rm -f "dist/$N"
for i in 1 2 3; do hdiutil create -volname "El poderoso OBS" -srcfolder $D -ov -format ULFO "dist/$N" && break; sleep 5; done
(cd dist && shasum -a 256 "$N" | tee "$N.sha256"); ls -lh dist
