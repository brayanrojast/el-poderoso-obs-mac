"""Base común de GStreamer: reloj y base_time compartidos por todos los pipelines."""
import functools
import logging
import os
import subprocess
import sys
import threading
import time

from .plataforma import actual as _plataforma

_plataforma.preparar_entorno()
import gi  # noqa: E402

gi.require_version("Gst", "1.0")
gi.require_version("GstApp", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import Gst, GstApp, GstVideo  # noqa: E402,F401

Gst.init(None)
log = logging.getLogger("poderoso")
MS = Gst.MSECOND
SEG = Gst.SECOND
RELOJ = Gst.SystemClock.obtain()
BASE = RELOJ.get_time()


def ahora():
    """Tiempo común de toda la app, en nanosegundos."""
    return RELOJ.get_time() - BASE


def crear(desc):
    p = Gst.parse_launch(desc)
    if not isinstance(p, Gst.Pipeline):
        t = Gst.Pipeline.new(None)
        t.add(p)
        p = t
    p.use_clock(RELOJ)
    p.set_start_time(Gst.CLOCK_TIME_NONE)
    p.set_base_time(BASE)
    return p


def existe(nombre):
    return Gst.ElementFactory.find(nombre) is not None


# avenc_aac antepone 1024 muestras de silencio y no lo descuenta de los tiempos: el sonido saldría 21 ms tarde
PRIMA_AAC = 1024 * SEG // 48000


def al_recibir(sink, funcion):
    """Conecta un appsink. funcion(sample, buffer, tiempo_comun)."""
    def _nuevo(s):
        m = s.emit("pull-sample")
        if m is None:
            return Gst.FlowReturn.EOS
        b = m.get_buffer()
        try:
            t = b.pts
            if t == Gst.CLOCK_TIME_NONE:
                return Gst.FlowReturn.OK
            r = m.get_segment().to_running_time(Gst.Format.TIME, t)
            if r != Gst.CLOCK_TIME_NONE:
                funcion(m, b, r)
        except Exception:
            log.exception("Error procesando datos de %s", s.get_name())
        return Gst.FlowReturn.OK
    sink.set_property("emit-signals", True)
    sink.connect("new-sample", _nuevo)


def error_de(msg):
    """Texto del error de un mensaje del bus (sin rutas ni direcciones de red)."""
    e, _ = msg.parse_error()
    return e.message


def video_caps(w, h, fps=None):
    c = f"video/x-raw,format=NV12,width={w},height={h},pixel-aspect-ratio=1/1,colorimetry=bt709"
    return c + (f",framerate={fps}/1" if fps else "")


AUDIO_CAPS = "audio/x-raw,format=F32LE,rate=48000,channels=2,layout=interleaved"


class Entrada:
    """Un appsrc de otro pipeline al que se le empujan buffers con un desfase propio.

    El desfase se aplica en el pad (no en el buffer) para no copiar imágenes.
    """

    def __init__(self, appsrc):
        self.src = appsrc
        self.pad = appsrc.get_static_pad("src")
        self.caps = None
        self.desfase = None

    def empujar(self, muestra, buffer, tiempo, desfase=0):
        """`tiempo` es el tiempo común del buffer; saldrá en tiempo + desfase."""
        caps = muestra.get_caps() if muestra is not None else None
        if caps is not None and (self.caps is None or not caps.is_equal(self.caps)):
            self.caps = caps
            self.src.set_property("caps", caps)
        total = int(tiempo + desfase) - int(buffer.pts)
        if self.desfase is None or abs(total - self.desfase) > MS // 2:
            self.desfase = total
            self.pad.set_offset(total)
        return self.src.emit("push-buffer", buffer)


class Ritmo:
    """Deja pasar como mucho `por_segundo()` imágenes por segundo de reloj, no de video: si llegan varias atrasadas de golpe, no se ven corriendo."""

    def __init__(self, por_segundo):
        self.por_segundo = por_segundo
        self.proximo = 0.0

    def toca(self):
        t = time.monotonic()
        if t < self.proximo - 0.008:
            return False
        paso = 1 / self.por_segundo()
        self.proximo = self.proximo + paso if t - self.proximo < paso else t + paso
        return True


_candado = threading.Lock()


def codificador_disponible():
    with _candado:
        return _codificador()


@functools.lru_cache(maxsize=None)
def funciona(clase, nombre):
    """¿Sirve de verdad en este equipo? Se prueba en otro proceso: si se cierra de golpe, la app sigue."""
    from .plataforma import actual
    from .plataforma.comun import SIN_COPIA
    if not existe(nombre):
        return False
    k = f"PODEROSO_SONDEO_{clase}_{nombre}"   # lo heredan los procesos hijos para no repetir la prueba
    if k not in os.environ:
        try:
            r = subprocess.run([sys.executable, "-m", "poderoso.sondeo", clase, nombre], stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=45, env=actual.entorno_hijo(), **SIN_COPIA)
            bien, detalle = r.returncode == 0, (r.stdout.strip().splitlines() or [f"se cerró de golpe ({r.returncode})"])[-1]
        except (OSError, subprocess.SubprocessError) as e:
            bien, detalle = False, type(e).__name__
        if not bien:
            log.warning("%s no funciona aquí: %s", nombre, detalle)
        os.environ[k] = "1" if bien else "0"
    return os.environ[k] == "1"


def modo_seguro():
    """Todo por software. Lo pide el lanzador si la app se cerró de golpe varias veces."""
    return os.environ.get("PODEROSO_SEGURO") == "1"


@functools.lru_cache(maxsize=None)
def _codificador():
    """Primer codificador H.264 que de verdad funciona en este equipo."""
    from .plataforma import actual
    pedido = actual.perfil().get("codificador")   # se prueba igual: si falla, siguen los demás
    for n in sorted(actual.CODIFICADORES, key=lambda n: n != pedido):
        if n == "x264enc" and existe(n) or not modo_seguro() and n != "x264enc" and funciona("enc", n):
            log.info("Codificador H.264: %s", n)
            return n
    raise RuntimeError("No hay codificador H.264 disponible")


def desc_codificador(nombre, kbps, fps):
    """Tiempo real, sin reordenar cuadros y cuadro clave cada 2 segundos."""
    gop = fps * 2
    if nombre.startswith("vtenc"):
        return (f"{nombre} name=enc realtime=true allow-frame-reordering=false bitrate={kbps} "
                f"max-keyframe-interval={gop} max-keyframe-interval-duration={2 * SEG}")
    if nombre.startswith("va"):
        return f"{nombre} name=enc bitrate={kbps} key-int-max={gop} b-frames=0 rate-control=cbr"
    from .plataforma import actual
    return (f"x264enc name=enc tune=zerolatency speed-preset={actual.perfil().get('preset', 'veryfast')} bitrate={kbps} "
            f"key-int-max={gop} bframes=0 threads=0 vbv-buf-capacity=1000")


decodificador = "avdec_h264"   # el elegido por preparar_decodificadores


def desc_decodificador(nombre, codec="h264"):
    """Analizador y decodificador de una pista. A vtdec hay que pedirle memoria normal en la misma unión: si queda libre
    entrega imágenes de Vulkan, y abrir Vulkan aborta la app en algunos Mac ("Command Queue Creation Validation")."""
    if nombre.startswith("vtdec"):
        return f"{codec}parse ! {nombre} ! video/x-raw,format=NV12"
    return f"{codec}parse ! avdec_{codec} max-threads=2 thread-type=slice"   # los hilos por cuadro suman retraso


def preparar_decodificadores():
    """Deja a decodebin un solo camino: el hardware si aquí funciona de verdad; si no, software (avdec_h264)."""
    from .plataforma import actual
    reg = Gst.Registry.get()
    forzado = os.environ.get("PODEROSO_DECODIFICADOR")   # solo para investigar fallos en la compilación
    elegido = forzado or next((n for n in actual.DECODIFICADORES if not modo_seguro() and funciona("dec", n)), None)
    for n in actual.DECODIFICADORES + actual.DECODIFICADORES_NO:
        f = reg.lookup_feature(n)
        if f:
            f.set_rank(Gst.Rank.PRIMARY + 100 if n == elegido else Gst.Rank.NONE)
    global decodificador
    decodificador = elegido or "avdec_h264"
    log.info("Decodificador de video: %s", decodificador)
