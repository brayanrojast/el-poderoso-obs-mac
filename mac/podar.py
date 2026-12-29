"""Deja en el paquete solo los complementos usados, sus bibliotecas y la arquitectura de este Mac."""
import os
import platform
import re
import subprocess
import sys

SP = sys.argv[1]   # site-packages
ARQ = platform.machine()   # x86_64 o arm64
COMPLEMENTOS = set("""coreelements app compositor audiomixer audioconvert audioresample audiorate audiotestsrc videotestsrc
videoconvertscale videorate volume typefindfunctions playback autodetect applemedia srt rtmp2 libav x264 flv matroska isomp4
mpegtsdemux mpegtsmux audioparsers videoparsersbad jpeg replaygain videocrop osxaudio audiofx level tcp gio opengl""".split())


def mach(r):
    try:
        with open(r, "rb") as f:
            return f.read(4) in (b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe")
    except OSError:
        return False


def deps(r):
    t = subprocess.run(["otool", "-L", r], capture_output=True, text=True).stdout
    return {os.path.basename(m) for m in re.findall(r"^\s+(\S+) \(", t, re.M) if not m.startswith(("/usr/lib", "/System"))}


paquetes = [os.path.join(SP, d) for d in os.listdir(SP) if d.startswith("gstreamer_") and not d.endswith(".dist-info")]
libs, raices, borrar = {}, [], []
for p in paquetes:
    for base, dirs, arch in os.walk(p):
        if os.path.basename(base) in ("include", "gst-validate-launcher", "locale", "pkgconfig", "doc", "man"):
            for a in arch:
                borrar.append(os.path.join(base, a))
        for a in arch:
            r = os.path.join(base, a)
            if a.endswith((".a", ".h", ".pc", ".la", ".cmake", ".gir")) or "/include/" in r or "/locale/" in r:
                borrar.append(r)
            elif mach(r):
                m = re.fullmatch(r"libgst(\w+)\.dylib", a)
                if base.endswith("lib/gstreamer-1.0"):
                    (raices if m and m.group(1) in COMPLEMENTOS else borrar).append(r)
                elif "/gio/modules" in base or a.endswith(".so") or "gst-plugin-scanner" in a:
                    raices.append(r)
                elif "/bin" in base[len(p):] or "/libexec" in base[len(p):] or "/validate" in base:
                    borrar.append(r)
                else:
                    libs[a] = r
encontrados = {m.group(1) for r in raices if (m := re.fullmatch(r"libgst(\w+)\.dylib", os.path.basename(r)))}
print("Complementos que no trae el paquete:", sorted(COMPLEMENTOS - encontrados))
# Bibliotecas que PyGObject abre por nombre desde los typelib
pendientes = raices + [r for n, r in libs.items() if re.match(
    r"lib(glib|gobject|gio|gmodule|girepository|gstreamer|gstbase|gstapp|gstvideo|gstaudio|gsttag|gstpbutils|gstnet|ffi|intl)-?[\d.]*(-\d\.\d)?[\d.]*\.dylib", n)]
usadas = set()
while pendientes:
    r = pendientes.pop()
    if r in usadas:
        continue
    usadas.add(r)
    pendientes += [libs[d] for d in deps(r) if d in libs]
borrar += [r for r in libs.values() if r not in usadas]
antes = sum(os.path.getsize(r) for r in set(borrar) if os.path.exists(r))
for r in set(borrar):
    if os.path.lexists(r):
        os.unlink(r)
for r in usadas:
    if ARQ not in (a := subprocess.run(["lipo", "-archs", r], capture_output=True, text=True).stdout).split():
        sys.exit(f"{r} no tiene {ARQ} ({a})")
    if len(a.split()) > 1:
        subprocess.run(["lipo", r, "-thin", ARQ, "-output", r], check=True)
print(f"Quitados {antes // 2**20} MB; quedan {len(usadas)} binarios")
