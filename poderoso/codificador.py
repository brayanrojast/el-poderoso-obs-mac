"""Codificadores compartidos: una sola codificación por formato para todas las salidas."""
import logging
import threading

from .gst import AUDIO_CAPS, MS, SEG, Entrada, Gst, GstVideo, al_recibir, codificador_disponible, crear, desc_codificador, error_de

log = logging.getLogger("poderoso")


class Codificador(threading.Thread):
    """Solo trabaja mientras alguna salida lo use."""

    def __init__(self, motor, clave):
        super().__init__(daemon=True, name="codificador_" + clave)
        self.motor, self.clave = motor, clave
        self.oyentes = {}
        self.cambio = threading.Event()
        self.salir = threading.Event()
        self.entrada = None
        self.pipe = None
        self.caps = None
        self.nombre = ""

    def suscribir(self, ident, funcion):
        self.oyentes = {**self.oyentes, ident: funcion}
        self.cambio.set()
        self.pedir_clave()

    def quitar(self, ident):
        self.oyentes = {k: v for k, v in self.oyentes.items() if k != ident}
        self.cambio.set()

    def pedir_clave(self):
        p = self.pipe
        if p and self.clave != "audio":
            p.get_by_name("sal").send_event(GstVideo.video_event_new_upstream_force_key_unit(Gst.CLOCK_TIME_NONE, True, 0))

    def entrar(self, muestra, buffer, t):
        e = self.entrada
        if e:
            e.empujar(muestra, buffer, t)

    def _salida(self, muestra, buffer, t):
        clave = not buffer.has_flags(Gst.BufferFlags.DELTA_UNIT)
        for f in list(self.oyentes.values()):
            f(self.clave, muestra, buffer, t, clave)

    def _desc(self):
        kbps = int(self.motor.cfg.d["kbps"][self.clave])
        if self.clave == "audio":
            self.nombre = "avenc_aac"
            return (f"appsrc name=ent is-live=true format=time max-buffers=200 max-bytes=0 max-time=0 leaky-type=downstream "
                    f"! {AUDIO_CAPS} ! audioconvert ! avenc_aac bitrate={kbps * 1000} ! aacparse "
                    "! audio/mpeg,mpegversion=4,stream-format=raw ! appsink name=sal sync=false async=false")
        self.nombre = codificador_disponible()
        return ("appsrc name=ent is-live=true format=time max-buffers=8 max-bytes=0 max-time=0 leaky-type=downstream "
                f"! {desc_codificador(self.nombre, kbps, self.motor.fps)} ! h264parse "
                "! video/x-h264,stream-format=avc,alignment=au ! appsink name=sal sync=false async=false")

    def run(self):
        while not self.salir.is_set():
            self.cambio.clear()
            if not self.oyentes:
                self.cambio.wait(1)
                continue
            p = None
            try:
                p = crear(self._desc())
                al_recibir(p.get_by_name("sal"), self._salida)
                p.set_state(Gst.State.PLAYING)
                self.pipe, self.entrada = p, Entrada(p.get_by_name("ent"))
                while self.oyentes and not self.salir.is_set():
                    m = p.get_bus().timed_pop_filtered(300 * MS, Gst.MessageType.ERROR)
                    if m is not None:
                        raise RuntimeError(error_de(m))
            except Exception as e:
                log.error("Codificador %s: %s", self.clave, e)
                self.salir.wait(1)
            finally:
                self.pipe = self.entrada = None
                if p:
                    p.set_state(Gst.State.NULL)

    def cerrar(self):
        self.salir.set()
        self.cambio.set()
