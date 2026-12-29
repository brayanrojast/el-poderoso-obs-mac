"""Una cámara = un pipeline SRT propio. Si falla, solo se reconstruye este."""
import collections
import logging
import re
import threading
import time

import numpy as np

from . import gst
from .gst import AUDIO_CAPS, MS, SEG, Gst, Ritmo, ahora, al_recibir, crear, error_de, video_caps

log = logging.getLogger("poderoso")
SIN_SENAL = 1.0      # segundos sin video para declarar la cámara caída
RECONSTRUIR = 4.0    # segundos sin datos para reconstruir el pipeline (10 si apenas arranca)
SEG_AUDIO = 12       # segundos de sonido guardados para medir sincronía


class Oido:
    """Guarda sonido reciente (mono, 8 kHz) con su tiempo, y calcula el medidor."""

    def __init__(self):
        self.trozos = collections.deque()
        self.pico = 0.0
        self.rms = 0.0
        self.candado = threading.Lock()

    def oir(self, buffer, tiempo):
        ok, m = buffer.map(Gst.MapFlags.READ)
        if not ok:
            return
        try:
            x = np.frombuffer(m.data, np.float32).reshape(-1, 2)
            pico = float(np.abs(x).max()) if len(x) else 0.0
            rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
            n = len(x) // 6 * 6
            mono = x[:n].mean(axis=1).reshape(-1, 6).mean(axis=1) if n else None
        finally:
            buffer.unmap(m)
        self.pico = max(pico, self.pico * 0.93)
        self.rms += (rms - self.rms) * (0.5 if rms > self.rms else 0.12)
        if mono is not None:
            with self.candado:
                self.trozos.append((tiempo, mono))
                while self.trozos and self.trozos[0][0] < tiempo - SEG_AUDIO * SEG:
                    self.trozos.popleft()

    def tramo(self, desde, hasta, tasa=8000):
        """Sonido entre dos tiempos comunes, con ceros donde no hubo datos."""
        n = int((hasta - desde) * tasa / SEG)
        y = np.zeros(n, np.float32)
        llenos = 0
        with self.candado:
            trozos = list(self.trozos)
        for t, x in trozos:
            i = int(round((t - desde) * tasa / SEG))
            a, b = max(0, i), min(n, i + len(x))
            if b > a:
                y[a:b] = x[a - i:b - i]
                llenos += b - a
        return y, llenos / max(1, n)

    def callar(self):
        self.pico = self.rms = 0.0


class Ajustador:
    """Convierte el tiempo de la cámara al del mezclador con el menor colchón estable."""

    def __init__(self, margen_ms):
        self.margen = margen_ms * MS
        self.reiniciar()

    def reiniciar(self):
        self.desfase = None
        self.inicio = None
        self.max = None
        self.t_ventana = 0
        self.maximos = collections.deque(maxlen=10)   # el mayor atraso de cada uno de los últimos segundos
        self.atraso = 0
        self.saltos = 0
        self.candado = threading.Lock()

    def medir(self, tiempo):
        t = ahora()
        atraso = t - tiempo
        with self.candado:
            if self.desfase is None:
                self.desfase, self.inicio = atraso + self.margen, t
                self.max, self.t_ventana = atraso, t
                return self.desfase
            self.max = max(self.max, atraso)
            if atraso > self.desfase + self.margen // 2:
                # Llegó tarde de verdad: abrir el colchón ya
                self.desfase = atraso + self.margen
                self.saltos += 1
            if t - self.t_ventana >= SEG:
                self.maximos.append(self.max)
                self.max, self.t_ventana = atraso, t
                self._cerrar(t - self.inicio < 5 * SEG)
            return self.desfase

    def _cerrar(self, calibrando):
        """Un tirón pasajero no puede dejar la imagen atrasada: con 4 s limpios se vuelve a la latencia normal."""
        u = list(self.maximos)
        self.atraso = u[-1]
        for n, sobra in ((1, 15),) if calibrando else ((4, 120), (10, 50)):
            ideal = max(u[-n:]) + self.margen
            if len(u) >= n and self.desfase - ideal > sobra * MS:
                self.desfase = ideal
                return
        if u[-1] + self.margen - self.desfase > self.margen // 2:
            self.desfase = u[-1] + self.margen


class Camara(threading.Thread):
    def __init__(self, n, motor):
        super().__init__(daemon=True, name=f"camara{n}")
        self.n = n
        self.motor = motor
        self.puerto = motor.puerto_srt + n - 1
        self.oido = Oido()
        self.ajuste = Ajustador(motor.margen_ms)
        self.salir = threading.Event()
        self.rehacer = threading.Event()
        self.pipe = None
        self.limpiar()
        self.reconexiones = 0
        self.fallas = 0        # seguidas del decodificador del equipo
        self.respaldo = False  # con dos, se sigue por software

    def limpiar(self):
        self.t_video = self.t_audio = 0.0
        self.cuadros = 0
        self.fps = 0.0
        self.kbps = 0
        self.decodificador = ""
        self.formato = ""
        self.srt = {}
        self.mini = None
        self.luz = collections.deque(maxlen=900)

    @property
    def con_senal(self):
        return time.monotonic() - self.t_video < SIN_SENAL

    # ---- construcción
    def _construir(self):
        lat = int(self.motor.cfg.d["latencia_srt"])
        p = crear(f'srtsrc name=src uri="srt://{self.motor.host_srt}:{self.puerto}?mode=listener" latency={lat} '
                  "keep-listening=false ! queue name=q max-size-buffers=0 max-size-time=0 max-size-bytes=8000000 "
                  "! decodebin name=d")
        p.connect("deep-element-added", self._elemento)
        d = p.get_by_name("d")
        d.connect("autoplug-continue", lambda _d, _p, caps: not self._propia(caps.to_string()))
        d.connect("pad-added", self._pista)
        p.get_by_name("src").connect("caller-removed", lambda *a: self.rehacer.set())
        self._ramas = {}
        return p

    @staticmethod
    def _propia(tipo):
        """Pistas que se decodifican aquí y no en decodebin, que dejaría a vtdec elegir Vulkan. En Linux, VA-API sigue por decodebin."""
        return tipo.startswith(("video/x-h264", "video/x-h265")) and gst.decodificador.startswith(("vtdec", "avdec"))

    def _elemento(self, _p, _b, e):
        f = e.get_factory()
        if not f:
            return
        n = f.get_name()
        if n == "tsdemux":
            e.set_property("latency", 40)   # por defecto agrega 700 ms
        elif n.startswith("avdec_") and "Video" in f.get_metadata("klass"):
            e.set_property("max-threads", 2)
            Gst.util_set_object_arg(e, "thread-type", "slice")   # los hilos por cuadro suman retraso
        if "Decoder/Video" in f.get_metadata("klass") or f.get_metadata("klass").startswith("Codec/Decoder/Video"):
            self.decodificador = n

    def _pista(self, d, pad):
        caps = pad.get_current_caps() or pad.query_caps(None)
        tipo = caps.to_string()
        m = self.motor
        propia = self._propia(tipo)
        if propia or tipo.startswith("video/x-raw"):
            clase = "video"
            self.formato = ""
            antes = ""
            if propia:
                nombre = "avdec_h264" if self.respaldo else gst.decodificador
                antes = f"{gst.desc_decodificador(nombre, tipo[8:12])} ! "
            desc = (f"{antes}queue name=crudo max-size-buffers=4 max-size-bytes=0 ! videorate drop-only=true max-rate={m.fps + 1} "
                    f"! videoconvertscale n-threads=2 add-borders=true ! {video_caps(m.W, m.H)} ! tee name=t "
                    "t. ! queue max-size-buffers=3 max-size-bytes=0 ! appsink name=v sync=false async=false max-buffers=4 "
                    "t. ! queue max-size-buffers=1 leaky=downstream ! valve name=llave "
                    f"! videoscale ! video/x-raw,width={m.mini[0]},height={m.mini[1]} ! videoconvert ! video/x-raw,format=I420 "
                    "! jpegenc quality=72 ! appsink name=j sync=false async=false max-buffers=1 drop=true")
            b = Gst.parse_bin_from_description(desc, True)
            al_recibir(b.get_by_name("v"), self._video)
            al_recibir(b.get_by_name("j"), self._mini)
            ritmo = Ritmo(m.ritmo_vista)
            b.get_by_name("llave").get_static_pad("src").add_probe(
                Gst.PadProbeType.BUFFER, lambda *a: Gst.PadProbeReturn.OK if ritmo.toca() else Gst.PadProbeReturn.DROP)
        elif tipo.startswith("audio/x-raw"):
            clase = "audio"
            b = Gst.parse_bin_from_description(
                f"queue ! audioconvert ! audioresample ! {AUDIO_CAPS} ! appsink name=a sync=false async=false max-buffers=50", True)
            al_recibir(b.get_by_name("a"), self._audio)
        else:
            clase = None
            b = Gst.ElementFactory.make("fakesink", None)
            b.set_property("sync", False)
        # Si el emisor cambia su lista de pistas a mitad de camino (primero solo video y luego
        # video + audio), llega una pista nueva del mismo tipo: reemplaza a la anterior.
        vieja = self._ramas.pop(clase, None) if clase else None
        if vieja:
            vieja.set_state(Gst.State.NULL)
            d.get_parent().remove(vieja)
        if clase:
            self._ramas[clase] = b
        d.get_parent().add(b)
        b.sync_state_with_parent()
        pad.link(b.get_static_pad("sink"))

    # ---- datos
    def _video(self, muestra, buffer, t):
        self.t_video = time.monotonic()
        self.cuadros += 1
        d = self.ajuste.medir(t)
        if self.motor.midiendo_luz:
            ok, m = buffer.map(Gst.MapFlags.READ)
            if ok:
                y = np.frombuffer(m.data, np.uint8, self.motor.W * self.motor.H)
                self.luz.append((ahora(), t + d, float(y[::97].mean())))
                buffer.unmap(m)
        self.motor.mezcla.video(self.n, muestra, buffer, t, d + self._retraso())

    def _audio(self, muestra, buffer, t):
        self.t_audio = time.monotonic()
        d = self.ajuste.medir(t)
        self.oido.oir(buffer, t + d)
        self.motor.mezcla.audio(self.n, muestra, buffer, t, d + self._retraso())

    def _mini(self, _m, buffer, _t):
        self.mini = buffer.extract_dup(0, buffer.get_size())
        self.motor.imagen(self.n, self.mini)

    def _retraso(self):
        return int(self.motor.cfg.d["camaras"][self.n - 1]["retraso"]) * MS

    # ---- ciclo de vida
    def run(self):
        while not self.salir.is_set():
            self.rehacer.clear()
            try:
                self._vivir()
            except Exception as e:
                log.warning("Cámara %d: %s", self.n, self.motor.cfg.ocultar(e))
            finally:
                p, self.pipe = self.pipe, None
                if p:
                    p.set_state(Gst.State.NULL)
                    p.get_bus().set_flushing(True)
                estaba = self.cuadros > 0
                self.limpiar()
                self.oido.callar()
                self.ajuste.reiniciar()
                if estaba:
                    self.reconexiones += 1
                    log.info("Cámara %d: desconectada; esperando que vuelva", self.n)
            self.salir.wait(0.3)

    def _vivir(self):
        self.pipe = p = self._construir()
        if p.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            m = p.get_bus().pop_filtered(Gst.MessageType.ERROR)
            self.salir.wait(2)
            raise RuntimeError(f"no se pudo abrir el puerto {self.puerto}: {error_de(m) if m else ''}")
        src, bus = p.get_by_name("src"), p.get_bus()
        antes, cuadros, bytes_ = time.monotonic(), 0, 0
        avisado = False
        while not self.salir.is_set() and not self.rehacer.is_set():
            m = bus.timed_pop_filtered(200 * MS, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if m is not None:
                if m.type == Gst.MessageType.ERROR:
                    log.info("Cámara %d: %s", self.n, error_de(m))
                    self._fallo(m.src)
                return
            t = time.monotonic()
            if self.cuadros and not self.formato:
                self._medidas(p.get_by_name("crudo"))
            if self.cuadros and not avisado:
                avisado = True
                log.info("Cámara %d: conectada (%s, %s)", self.n, self.formato, self.decodificador)
            if self.cuadros and t - self.t_video > (RECONSTRUIR if self.cuadros > 30 else 10):
                return
            v = p.get_by_name("llave")
            if v:
                v.set_property("drop", not self.motor.hay_publico)
            if t - antes >= 1:
                self.fps = (self.cuadros - cuadros) / (t - antes)
                self.srt = self._estadisticas(src)
                b = self.srt.get("bytes", 0)
                self.kbps = max(0, int((b - bytes_) * 8 / 1000 / (t - antes)))
                antes, cuadros, bytes_ = t, self.cuadros, b

    def _medidas(self, e):
        caps = e and e.get_static_pad("sink").get_current_caps()
        # Del texto y no de get_structure(): en GStreamer 1.26 (Debian 13) ese objeto no trae get_value.
        m = [re.search(rf"\b{k}=\(int\)(\d+)", caps.to_string()) for k in ("width", "height")] if caps else [None]
        self.formato = "×".join(x.group(1) for x in m) if all(m) else ""

    def _fallo(self, quien):
        """Si falla dos veces el decodificador del equipo, mejor más procesador que quedarse sin cámara."""
        f = quien.get_factory() if isinstance(quien, Gst.Element) else None
        if f and f.get_name().startswith("vtdec"):
            self.fallas = self.fallas + 1 if self.cuadros < 900 else 1
            if self.fallas >= 2 and not self.respaldo:
                self.respaldo = True
                self.motor.avisar(f"Cámara {self.n}: el decodificador del equipo falló. Sigo con el de respaldo, que usa más procesador", "alerta")

    @staticmethod
    def _estadisticas(src):
        padre = s = src.get_property("stats")   # `padre` mantiene viva la memoria de sus hijos
        if padre is None:
            return {}
        try:
            c = s.get_value("callers") if s.has_field("callers") else None
            if c is not None:
                c = list(c)
                if not c:
                    return {}
                s = c[-1]
        except Exception:
            return {}

        def v(k):
            try:
                return s.get_value(k) or 0
            except Exception:
                return 0
        return {"bytes": v("bytes-received"), "latencia": v("negotiated-latency-ms"), "rtt": round(v("rtt-ms"), 1),
                "paquetes": v("packets-received"), "perdidos": v("packets-received-lost"),
                "retransmitidos": v("packets-received-retransmitted"), "descartados": v("packets-received-dropped")}

    def cerrar(self):
        self.salir.set()

    def estado(self):
        a = self.ajuste
        return {"senal": self.con_senal, "fps": round(self.fps, 1), "kbps": self.kbps, "decodificador": self.decodificador,
                "formato": self.formato, "srt": self.srt, "puerto": self.puerto, "reconexiones": self.reconexiones,
                "colchon": round(max(0, (a.desfase or 0) - a.atraso) / MS) if a.desfase is not None else 0,
                "saltos": a.saltos}


class Microfono(threading.Thread):
    """Micrófono o interfaz del equipo, en su propio pipeline."""

    def __init__(self, motor):
        super().__init__(daemon=True, name="microfono")
        self.motor = motor
        self.oido = Oido()
        self.ajuste = Ajustador(40)
        self.salir = threading.Event()
        self.cambio = threading.Event()
        self.t_audio = 0.0
        self.error = ""

    def run(self):
        while not self.salir.is_set():
            self.cambio.clear()
            ident = self.motor.cfg.d["mic"]["dispositivo"]
            if not ident:
                self.error = ""
                self.cambio.wait(1)
                continue
            p = None
            try:
                p = self._abrir(ident)
                while not self.salir.is_set() and not self.cambio.is_set():
                    m = p.get_bus().timed_pop_filtered(300 * MS, Gst.MessageType.ERROR | Gst.MessageType.EOS)
                    if m is not None:
                        raise RuntimeError(error_de(m) if m.type == Gst.MessageType.ERROR else "se cerró")
                    if self.t_audio:
                        self.error = ""
            except Exception as e:
                self.error = str(e)
                log.warning("Micrófono: %s", e)
                self.cambio.wait(3)
            finally:
                if p:
                    p.set_state(Gst.State.NULL)
                self.oido.callar()
                self.ajuste.reiniciar()
                self.t_audio = 0.0

    def _abrir(self, ident):
        if ident == "prueba":
            src = Gst.ElementFactory.make("audiotestsrc", None)
            src.set_property("is-live", True)
        else:
            src = self.motor.plataforma.fuente_audio(ident)
        if src is None:
            raise RuntimeError("no se encuentra el dispositivo elegido")
        p = crear(f"queue name=q ! audioconvert ! audioresample ! {AUDIO_CAPS} ! appsink name=a sync=false async=false max-buffers=50")
        p.add(src)
        src.link(p.get_by_name("q"))
        al_recibir(p.get_by_name("a"), self._audio)
        p.set_state(Gst.State.PLAYING)
        return p

    def _audio(self, muestra, buffer, t):
        self.t_audio = time.monotonic()
        d = self.ajuste.medir(t)
        self.oido.oir(buffer, t + d)
        self.motor.mezcla.audio(5, muestra, buffer, t, d + int(self.motor.cfg.d["mic"]["retraso"]) * MS)

    def cerrar(self):
        self.salir.set()
        self.cambio.set()
