"""Parte específica de Linux (VPS de pruebas y la distro "OS" basada en Debian)."""
import functools
import logging
import os
import platform
import shutil
import subprocess

from .comun import dispositivos_gst, ejecutar, nombre_app, ordenar_ips

log = logging.getLogger("poderoso")
NOMBRE = "Linux"
# VA-API si el equipo la tiene; si no, por software. Lo que no exista se omite.
DECODIFICADORES = ["vah264dec"]
DECODIFICADORES_NO = []
CODIFICADORES = ["vah264enc", "vah264lpenc", "x264enc"]
TEXTO_MICROFONO = "Micrófono o interfaz del equipo"


def preparar_entorno():
    pass


def panel():
    """Con OS_PANEL=1, el panel de la distro "OS" puede mostrar la consola en un marco."""
    return "http://127.0.0.1:8801" if os.environ.get("OS_PANEL") == "1" else None


PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium")


@functools.lru_cache(maxsize=1)
def perfil():
    """Valores iniciales que la distro "OS" mide al arrancar (OS_*). Lo que falte o no sirva se ignora."""
    e, r = os.environ.get, {}

    def numero(n, a, b):
        v = e(n)
        if not v:
            return None
        if v.isascii() and v.isdigit() and a <= int(v) <= b:
            return int(v)
        log.warning("%s no sirve; uso el valor normal", n)
        return None
    # El programa arranca siempre en 1080p30, por decisión del usuario: el tamaño medido solo sirve de aviso,
    # y la calidad calculada para un cuadro menor no se usa.
    w, h, fps = numero("OS_ANCHO", 320, 3840), numero("OS_ALTO", 240, 2160), numero("OS_FPS", 1, 120)
    if (w or 1920) < 1920 or (h or 1080) < 1080 or (fps or 30) < 30:
        log.warning("Este equipo midió %sx%s a %s: arranco en 1080p30 y puede ir justo", w, h, fps)
    else:
        r["kbps"] = numero("OS_BITRATE_KBPS", 1000, 20000)
    for clave, n, validos in (("codificador", "OS_CODIFICADOR", CODIFICADORES), ("preset", "OS_X264_PRESET", PRESETS)):
        if e(n) in validos:
            r[clave] = e(n)
        elif e(n):
            log.warning("%s no sirve; uso el valor normal", n)
    return {k: v for k, v in r.items() if v}


def entorno_hijo():
    return dict(os.environ)


def carpeta_datos():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "el-poderoso-obs" if nombre_app() == "El poderoso OBS" else "la-poderosa-colombia")


def carpeta_videos():
    v = ejecutar("xdg-user-dir", "VIDEOS").strip()
    if not v or v == os.path.expanduser("~"):
        v = os.path.expanduser("~/Videos")
    return os.path.join(v, nombre_app())


def direcciones_ip():
    return ordenar_ips(ejecutar("ip", "-4", "-o", "addr"), r"inet (\d+\.\d+\.\d+\.\d+)")


def dispositivos_audio():
    return [{"id": n, "nombre": n} for n, _ in dispositivos_gst()]


def fuente_audio(ident):
    from ..gst import Gst
    for n, d in dispositivos_gst():
        if n == ident:
            return d.create_element(None)
    if ident == "predeterminado":
        return Gst.ElementFactory.make("autoaudiosrc", None)
    return None


def abrir_carpeta(ruta):
    if shutil.which("xdg-open") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        subprocess.Popen(["xdg-open", ruta], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def velocidad():
    return None


def uso_gpu():
    return []


def info_equipo():
    cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), "?")
    mem = next((int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemTotal")), 0)
    nombre = next((l.split("=", 1)[1].strip().strip('"') for l in open("/etc/os-release")
                   if l.startswith("PRETTY_NAME")), "Linux") if os.path.exists("/etc/os-release") else "Linux"
    return [f"Sistema: {nombre} ({platform.release()})", f"Procesador: {cpu} ({os.cpu_count()} hilos)",
            f"Memoria: {mem // 1048576} GB"]
