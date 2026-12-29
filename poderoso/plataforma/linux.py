"""Parte específica de Linux (VPS de pruebas y la distro "OS" basada en Debian)."""
import os
import platform
import shutil
import subprocess

from .comun import dispositivos_gst, ejecutar, nombre_app, ordenar_ips

NOMBRE = "Linux"
# VA-API si el equipo la tiene; si no, por software. Lo que no exista se omite.
DECODIFICADORES = ["vah264dec", "avdec_h264"]
CODIFICADORES = ["vah264enc", "vah264lpenc", "x264enc"]
TEXTO_MICROFONO = "Micrófono o interfaz del equipo"


def preparar_entorno():
    pass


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


def uso_gpu():
    return []


def info_equipo():
    cpu = next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), "?")
    mem = next((int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemTotal")), 0)
    nombre = next((l.split("=", 1)[1].strip().strip('"') for l in open("/etc/os-release")
                   if l.startswith("PRETTY_NAME")), "Linux") if os.path.exists("/etc/os-release") else "Linux"
    return [f"Sistema: {nombre} ({platform.release()})", f"Procesador: {cpu} ({os.cpu_count()} hilos)",
            f"Memoria: {mem // 1048576} GB"]
