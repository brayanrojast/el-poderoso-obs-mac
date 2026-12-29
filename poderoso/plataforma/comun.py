import os
import re
import socket
import subprocess


def nombre_app():
    """Cada edición guarda sus datos y grabaciones aparte. La fija __main__ con PODEROSO_EDICION."""
    return "La poderosa Colombia" if os.environ.get("PODEROSO_EDICION") == "colombia" else "El poderoso OBS"


# En macOS, copiar (fork) un proceso con video en marcha puede dejar la copia congelada para siempre y colgar a quien la lanzó.
# Con close_fds=False, ruta completa y sin `cwd`, Python usa posix_spawn, que no copia nada. Todo programa se lanza así.
SIN_COPIA = {"close_fds": False}


def ejecutar(*cmd, espera=15):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=espera, **SIN_COPIA).stdout
    except Exception:
        return ""


def ip_principal():
    """IP de la interfaz con la ruta por defecto (un connect UDP no envía nada)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def ordenar_ips(texto, patron):
    todas = [ip for ip in re.findall(patron, texto) if not ip.startswith(("127.", "169.254."))]
    p = ip_principal()
    if p and not p.startswith("127."):
        todas = [p] + [i for i in todas if i != p]
    return list(dict.fromkeys(todas))


def dispositivos_gst():
    """Micrófonos e interfaces que ve GStreamer: [(id, nombre, elemento)]."""
    from ..gst import Gst
    mon = Gst.DeviceMonitor.new()
    mon.add_filter("Audio/Source", None)
    salida = []
    try:
        mon.start()
        for d in mon.get_devices() or []:
            salida.append((d.get_display_name(), d))
    finally:
        mon.stop()
    return salida
