"""Parte específica de macOS."""
import os
import re
import subprocess

from .comun import SIN_COPIA, dispositivos_gst, ejecutar, nombre_app, ordenar_ips

NOMBRE = "macOS"
# De mayor a menor preferencia. VideoToolbox elige el chip; la app no lo decide.
DECODIFICADORES = ["vtdec_hw"]
DECODIFICADORES_NO = ["vtdec"]   # sin chip, VideoToolbox es más lento que avdec_h264 y en una máquina virtual cerró la app
CODIFICADORES = ["vtenc_h264_hw", "x264enc"]
TEXTO_MICROFONO = "Micrófono o interfaz del Mac"


def preparar_entorno():
    """El índice de complementos va en la carpeta de datos: la app instalada no se modifica."""
    d = os.environ.get("OBS_DATOS") or carpeta_datos()
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.environ["GST_REGISTRY_1_0"] = os.path.join(d, "gstreamer.bin")


def panel():
    return None   # en Mac nadie puede incrustar la consola


def perfil():
    return {}


def entorno_hijo():
    """Para procesos hijos: gstreamer-bundle vuelve a armar estas variables al arrancar."""
    return {k: v for k, v in os.environ.items() if not k.startswith(("GST_", "GI_", "PYGI_")) and k != "PYTHONPATH"}


def carpeta_datos():
    return os.path.join(os.path.expanduser("~/Library/Application Support"), nombre_app())


def carpeta_videos():
    return os.path.join(os.path.expanduser("~/Movies"), nombre_app())


def direcciones_ip():
    return ordenar_ips(ejecutar("/sbin/ifconfig"), r"inet (\d+\.\d+\.\d+\.\d+)")


def dispositivos_audio():
    return [{"id": n, "nombre": n} for n, _ in dispositivos_gst()]


def fuente_audio(ident):
    from ..gst import Gst
    for n, d in dispositivos_gst():
        if n == ident:
            return d.create_element(None)
    if ident == "predeterminado":
        return Gst.ElementFactory.make("osxaudiosrc", None)
    return None


def abrir_carpeta(ruta):
    subprocess.Popen(["/usr/bin/open", ruta], **SIN_COPIA)


def velocidad():
    """Porcentaje de velocidad que macOS le deja al procesador; baja de 100 cuando se calienta. None si no lo dice."""
    m = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", ejecutar("/usr/bin/pmset", "-g", "therm", espera=2))
    return int(m.group(1)) if m else None


def uso_gpu():
    """Porcentaje de uso por chip según el sistema (indicio, no prueba)."""
    t = ejecutar("/usr/sbin/ioreg", "-r", "-w0", "-d1", "-c", "IOAccelerator")
    salida = []
    for bloque in re.split(r"\n(?=\+-o )", t):
        n = re.search(r"\+-o (\S+)", bloque)
        u = re.search(r'"Device Utilization %"=(\d+)', bloque)
        if n:
            extra = re.findall(r'"([^"]*(?:[Vv]ideo|HWVD|VCE|VCN|UVD)[^"]*)"=(\d+)', bloque)
            salida.append((n.group(1), int(u.group(1)) if u else None, dict(extra[:6])))
    return salida


def info_equipo():
    lineas = [
        "Sistema: macOS " + ejecutar("/usr/bin/sw_vers", "-productVersion").strip(),
        "Modelo: " + ejecutar("/usr/sbin/sysctl", "-n", "hw.model").strip(),
        "Procesador: " + ejecutar("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string").strip(),
    ]
    mem = ejecutar("/usr/sbin/sysctl", "-n", "hw.memsize").strip()
    if mem.isdigit():
        lineas.append(f"Memoria: {int(mem) // 2**30} GB")
    for l in ejecutar("/usr/sbin/system_profiler", "SPDisplaysDataType", espera=30).splitlines():
        if re.search(r"Chipset Model|VRAM|Metal", l):
            lineas.append("Gráficos: " + l.strip())
    return lineas
