#!/usr/bin/env bash
# Entorno de desarrollo y pruebas para Linux, contenido en .dev/ (no toca el sistema).
# conda-forge trae GStreamer 1.28 pero sin SRT: se compila libsrt y el complemento oficial.
set -euo pipefail
cd "$(dirname "$0")/.."
GST=1.28.10
SRT=1.5.7
mkdir -p .dev/bin .dev/dl
D="$PWD/.dev"; E="$D/env"
export MAMBA_ROOT_PREFIX="$D/mamba"
[ -x "$D/bin/micromamba" ] || {
  curl -fsSL https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-linux-64 -o "$D/bin/micromamba"
  chmod +x "$D/bin/micromamba"; }
if [ ! -x "$E/bin/python" ] || [ ! -x "$E/bin/cmake" ]; then
  A=create; [ -d "$E/conda-meta" ] && A=install
  "$D/bin/micromamba" $A -y -q -p "$E" -c conda-forge --override-channels \
    python=3.13 gstreamer=$GST gst-plugins-base gst-plugins-good gst-plugins-bad \
    gst-plugins-ugly gst-libav gst-python numpy pillow segno lz4 pytest \
    pkg-config cmake make c-compiler cxx-compiler
fi
P="$E/lib/gstreamer-1.0/libgstsrt.so"
if [ ! -f "$P" ]; then
  export PATH="$E/bin:$PATH" PKG_CONFIG_PATH="$E/lib/pkgconfig"
  CC=$(ls "$E"/bin/x86_64-conda-linux-gnu-gcc); CXX=$(ls "$E"/bin/x86_64-conda-linux-gnu-g++)
  cd "$D/dl"
  curl -fsSL "https://github.com/Haivision/srt/archive/refs/tags/v$SRT.tar.gz" | tar xz
  curl -fsSL "https://gstreamer.freedesktop.org/src/gst-plugins-bad/gst-plugins-bad-$GST.tar.xz" | tar xJ --wildcards '*/ext/srt/*'
  [ -f srt-inst/lib/libsrt.a ] || {
  cmake -S "srt-$SRT" -B srt-build -DCMAKE_C_COMPILER="$CC" -DCMAKE_CXX_COMPILER="$CXX" \
    -DCMAKE_BUILD_TYPE=Release -DENABLE_SHARED=OFF -DENABLE_STATIC=ON -DENABLE_APPS=OFF \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_PREFIX_PATH="$E" -DOPENSSL_ROOT_DIR="$E" \
    -DCMAKE_INSTALL_PREFIX="$D/dl/srt-inst" -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_POLICY_VERSION_MINIMUM=3.5 >srt-build.log 2>&1
  nice -n 15 cmake --build srt-build -j2 --target install >>srt-build.log 2>&1; }
  S="gst-plugins-bad-$GST/ext/srt"
  (cd "$S"
   T='G_GNUC_INTERNAL GType @enum_name@_get_type (void);\n#define GST_TYPE_@ENUMSHORT@ (@enum_name@_get_type())\n'
   glib-mkenums --fhead '#pragma once\n#include <glib-object.h>\nG_BEGIN_DECLS\n' --vhead "$T" --ftail 'G_END_DECLS\n' gstsrt-enums.h > gstsrt-enumtypes.h
   glib-mkenums --fhead '#include "gstsrt-enumtypes.h"\n#include "gstsrt-enums.h"\n' \
     --vhead 'GType @enum_name@_get_type (void) {\n static gsize id = 0;\n if (g_once_init_enter (&id)) {\n static const G@Type@Value v[] = {\n' \
     --vprod '{ @VALUENAME@, "@VALUENAME@", "@valuenick@" },\n' \
     --vtail '{ 0, NULL, NULL } };\n GType t = g_@type@_register_static ("@EnumName@", v);\n g_once_init_leave (&id, t); }\n return id; }\n' \
     gstsrt-enums.h > gstsrt-enumtypes.c
   printf '#define PACKAGE "gst-plugins-bad"\n#define VERSION "%s"\n#define PACKAGE_VERSION VERSION\n#define GST_LICENSE "LGPL"\n#define GST_PACKAGE_NAME "gst-plugins-bad"\n#define GST_PACKAGE_ORIGIN "gstreamer.freedesktop.org"\n#define GETTEXT_PACKAGE "gst-plugins-bad-1.0"\n' $GST > config.h
   "$CC" -shared -fPIC -O2 -DHAVE_CONFIG_H -I. -I"$D/dl/srt-inst/include" -I"$E/include/gstreamer-1.0" -I"$E/include/glib-2.0" -I"$E/lib/glib-2.0/include" \
     *.c -o "$P" "$D/dl/srt-inst/lib/libsrt.a" \
     -L"$E/lib" -lgstbase-1.0 -lgstreamer-1.0 -lgio-2.0 -lgobject-2.0 -lglib-2.0 -Wl,-rpath,"$E/lib" -lssl -lcrypto -lstdc++ -lm -lpthread)
  cd ../..
fi
rm -rf .dev/dl .dev/mamba/pkgs
CC="$(command -v cc || ls "$E"/bin/x86_64-conda-linux-gnu-gcc)" tools/compilar_mezcla.sh
"$E/bin/gst-inspect-1.0" srtsrc | sed -n '1,12p'
