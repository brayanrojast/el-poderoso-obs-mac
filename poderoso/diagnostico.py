"""Mide decodificación y codificación en este equipo y arma un texto para compartir."""
import os
import platform
import tempfile
import time

from . import VERSION, mezcla
from .gst import SEG, Gst, codificador_disponible, crear, desc_codificador, desc_decodificador, error_de, existe, funciona, video_caps
from .plataforma import actual
from .plataforma.comun import nombre_app


def _cronometrar(desc, cuadros):
    p = None
    try:
        p = crear(desc)
        t = time.monotonic()
        p.set_state(Gst.State.PLAYING)
        m = p.get_bus().timed_pop_filtered(60 * SEG, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        dt = time.monotonic() - t
        if m is None:
            return None, "no terminó en 60 s"
        if m.type == Gst.MessageType.ERROR:
            return None, error_de(m)
        return cuadros / dt, ""
    except Exception as e:
        return None, str(e)
    finally:
        if p:
            p.set_state(Gst.State.NULL)


def _tls():
    """¿RTMPS funcionará? Solo saluda al servidor; no envía ninguna clave."""
    from gi.repository import Gio
    try:
        c = Gio.SocketClient(tls=True, timeout=8)
        c.connect_to_host("a.rtmps.youtube.com:443", 443, None).close(None)
        return "funciona"
    except Exception as e:
        return f"falló ({getattr(e, 'message', e)})"


def informe(rapido=False):
    W, H = (640, 360) if rapido else (1920, 1080)
    n = 90 if rapido else 300
    L = [f"{nombre_app()} {VERSION} · diagnóstico", *actual.info_equipo(), Gst.version_string(), f"App para: {platform.machine()}",
         f"Codificador elegido: {codificador_disponible()}", f"Prueba: {n} cuadros a {W}x{H}", ""]
    with tempfile.TemporaryDirectory() as d:
        muestra = os.path.join(d, "m.h264")
        # Primero una muestra por software, para medir la decodificación aparte
        _, e = _cronometrar(f"videotestsrc num-buffers={n} pattern=smpte ! {video_caps(W, H, 30)} ! "
                            f"{desc_codificador('x264enc', 6000, 30).replace('veryfast', 'ultrafast')} ! h264parse ! "
                            f"video/x-h264,stream-format=byte-stream ! filesink location={muestra}", n)
        if e:
            L.append("Muestra x264: " + e)
        gpu0 = actual.uso_gpu()
        gpu1 = []
        for nombre in dict.fromkeys(actual.DECODIFICADORES + ["avdec_h264"]):
            if not existe(nombre):
                L.append(f"Decodificar  {nombre}: no disponible")
                continue
            if nombre != "avdec_h264" and not funciona("dec", nombre):
                L.append(f"Decodificar  {nombre}: no funciona en este equipo; se usa avdec_h264")
                continue
            v, e = _cronometrar(f"filesrc location={muestra} ! " + (desc_decodificador(nombre) if nombre.startswith("vt") else f"h264parse ! {nombre}") + " ! videoconvert ! "
                                "video/x-raw,format=NV12 ! fakesink sync=false async=false", n)
            L.append(f"Decodificar  {nombre}: " + (f"{v:.0f} cuadros/s ({v / 30:.1f} cámaras a 30)" if v else "falló: " + e))
        for nombre in dict.fromkeys(actual.CODIFICADORES + ["x264enc"]):
            if not existe(nombre):
                L.append(f"Codificar    {nombre}: no disponible")
                continue
            if nombre != "x264enc" and not funciona("enc", nombre):
                L.append(f"Codificar    {nombre}: no funciona en este equipo")
                continue
            v, e = _cronometrar(f"videotestsrc num-buffers={n} pattern=smpte ! {video_caps(W, H, 30)} ! "
                                f"{desc_codificador(nombre, 6000, 30)} ! h264parse ! fakesink sync=false async=false", n)
            L.append(f"Codificar    {nombre}: " + (f"{v:.0f} cuadros/s ({v / 30:.1f} salidas a 30)" if v else "falló: " + e))
            gpu1 = actual.uso_gpu() or gpu1
    if gpu0:
        L += ["", "Uso de cada chip según macOS (en reposo > justo después de codificar):"]
        for a in gpu0:
            b = next((x for x in gpu1 if x[0] == a[0]), a)
            L.append(f"  {a[0]}: {a[1]} % > {b[1]} %  {b[2] or ''}")
        L.append("Es solo un indicio: VideoToolbox elige el chip y no informa cuál usó.")
    faltan = [x for x in ("srtsrc", "rtmp2sink", "avenc_aac", "x264enc", "compositor", "audiomixer", "rglimiter", "mp4mux",
                          "matroskamux", "flvmux", "jpegenc", "tsdemux") if not existe(x)]
    L += ["", "Componentes: " + ("completos" if not faltan else "FALTAN " + ", ".join(faltan))]
    L.append("Mezcla de gráficas: " + ("LENTA, falta la parte compilada" if not mezcla.NATIVA else "nativa" + (" con AVX2" if mezcla.AVX2 else " para Apple Silicon" if platform.machine() == "arm64" else "")
                                       + (", exacta" if mezcla.comprobar() else ", CON ERRORES")))
    L.append("Conexión segura: " + _tls())
    return "\n".join(L)
