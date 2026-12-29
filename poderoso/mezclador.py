"""Mezclador: un compositor y un audiomixer en un pipeline, y la salida vertical en otro que solo existe si está encendida.

Cada compositor tiene dos juegos de entradas (A/B). La escena nueva se prepara en el
juego oculto y luego se muestra de golpe (corte) o subiendo su opacidad (fundido).
Los cambios se aplican entre cuadro y cuadro, en el hilo del propio compositor.
"""
import logging
import threading
import time

import numpy as np

from .camara import Oido
from .escenas import ENTRADAS, TARJETAS, geometria
from .gst import AUDIO_CAPS, MS, SEG, Entrada, Gst, ahora, al_recibir, crear, error_de, video_caps
from .reproductor import Reproductor

log = logging.getLogger("poderoso")


class Imagen:
    """Un formato de salida: horizontal ('h') o vertical ('v')."""

    def __init__(self, mezcla, clave, W, H):
        self.m, self.clave, self.W, self.H = mezcla, clave, W, H
        self.activo = 0
        self.escena = None
        self.pendiente = None
        self.trans = None
        self.cortes = None
        self.espera = 0
        self.cuadros = 0
        self.perdidos = 0      # huecos en la salida, contados por el tiempo de los cuadros
        self.t_previo = None
        self.cajas = [[], []]
        self.telon = None      # (nombre, inicio) de la cortinilla en curso
        self.alfa = 0.0        # opacidad de la escena que entra

    def preparar(self, pipe):
        c = pipe.get_by_name("comp_" + self.clave)
        self.pads = [[c.get_static_pad(f"sink_{j * 5 + i}") for i in range(5)] for j in (0, 1)]
        self.cortes = [[None] + [pipe.get_by_name(f"corte{j}_{i}") for i in range(1, 5)] for j in (0, 1)] \
            if self.clave == "v" else None
        for j in (0, 1):
            for i, p in enumerate(self.pads[j]):
                p.set_property("alpha", 1.0 if i == 0 and j == 0 else 0.0)
                p.set_property("width", self.W)
                p.set_property("height", self.H)
                if i:
                    p.set_property("max-last-buffer-repeat", 1500 * MS)

    def pedir(self, escena, dur, telon=None):
        """dur en ms; con telón, el cambio ocurre de golpe cuando la cortinilla tapa el cuadro."""
        self.pendiente = (escena, dur, telon)

    def _colocar(self, j, escena, alfa):
        enc = {i + 1: c["vertical"] for i, c in enumerate(self.m.motor.cfg.d["camaras"])}
        cajas = geometria(escena, self.W, self.H, enc)
        self.cajas[j] = cajas
        usados = set()
        for z, k in enumerate(cajas):
            i = k["cam"]
            usados.add(i)
            p = self.pads[j][i]
            for prop, v in (("xpos", k["x"]), ("ypos", k["y"]), ("width", k["w"]), ("height", k["h"]),
                            ("zorder", (100 if j != self.activo else 10) + z + 1), ("alpha", alfa)):
                p.set_property(prop, v)
            if self.cortes:
                self._recortar(self.cortes[j][i], k["recorte"])
        f = self.pads[j][0]
        f.set_property("zorder", 100 if j != self.activo else 10)
        f.set_property("alpha", alfa)
        for i in range(1, 5):
            if i not in usados:
                self.pads[j][i].set_property("alpha", 0.0)

    def _recortar(self, e, r):
        w, h = self.m.motor.W, self.m.motor.H
        x, y, rw, rh = r
        izq, arr = int(x * w) // 2 * 2, int(y * h) // 2 * 2
        cw, ch = int(rw * w) // 2 * 2, int(rh * h) // 2 * 2
        for prop, v in (("left", izq), ("top", arr), ("right", max(0, w - izq - cw)), ("bottom", max(0, h - arr - ch))):
            if e.get_property(prop) != v:
                e.set_property(prop, v)

    def _alfa(self, j, a):
        self.pads[j][0].set_property("alpha", a)
        for k in self.cajas[j]:
            self.pads[j][k["cam"]].set_property("alpha", a)

    def tic(self, t):
        """Se llama una vez por cuadro, entre composición y composición."""
        self.cuadros += 1
        if self.t_previo is not None:
            self.perdidos += max(0, round((t - self.t_previo) * self.m.motor.fps / SEG) - 1)
        self.t_previo = t
        if self.trans is None:
            if self.pendiente is None:
                return
            escena, dur, telon = self.pendiente
            self.pendiente = None
            self.m.vestir(self.clave, 1 - self.activo, escena, telon)
            self._colocar(1 - self.activo, escena, 0.0)
            # El recorte vertical y el fondo nuevo necesitan unos cuadros para llegar al compositor
            self.espera = 4 if self.clave == "v" or self.m.motor.edicion != "clasica" else 0
            self.trans = [escena, dur, None, telon]
        if self.espera > 0:
            self.espera -= 1
            return
        escena, dur, t0, telon = self.trans
        if t0 is None:
            self.trans[2] = t0 = t
            if telon:
                self.telon = (telon, t)
        if telon:
            a = 1.0 if t - t0 >= dur * MS else 0.0
        else:
            a = 1.0 if dur <= 0 or (self.pendiente and self.pendiente[1] == 0) else min(1.0, (t - t0) / (dur * MS))
        nuevo = 1 - self.activo
        self.alfa = a * a * (3 - 2 * a)
        self._alfa(nuevo, self.alfa)
        if a >= 1.0:
            viejo, self.activo = self.activo, nuevo
            self._alfa(viejo, 0.0)
            self.trans = None
            self.alfa = 0.0
            self.escena = escena
            self.m.quitar_video(self.clave, viejo)

    def reencuadrar(self):
        """Cambia el recorte vertical en vivo, sin transición."""
        if not self.cortes:
            return
        enc = {i + 1: c["vertical"] for i, c in enumerate(self.m.motor.cfg.d["camaras"])}
        for j in (0, 1):
            esc = self.escena if j == self.activo else (self.trans or [None])[0]
            if esc:
                for k in geometria(esc, self.W, self.H, enc):
                    self._recortar(self.cortes[j][k["cam"]], k["recorte"])


class Mezclador(threading.Thread):
    LATENCIA = 60  # ms
    TARDE = 400    # ms de atraso con que empieza a saltar cuadros; menos que eso se recupera solo

    def __init__(self, motor):
        super().__init__(daemon=True, name="mezclador")
        self.motor = motor
        self.salir = threading.Event()
        self.imagenes = {"h": Imagen(self, "h", motor.W, motor.H), "v": Imagen(self, "v", motor.VW, motor.VH)}
        self.oido = Oido()
        self.entradas = {}
        self.pipe = None
        self.pipe_v = None     # la salida vertical; None = apagada, y entonces no gasta nada
        self.entradas_v = {}
        self.t_cuadro = time.monotonic()
        self.reinicios = 0
        self.saltados = 0
        self.tarde = 0         # el mayor atraso (ms) desde la última revisión del motor
        self.fondos = {}       # (formato, juego) -> imagen fija
        self.videos = {}       # juego -> Reproductor
        self.tibio = None      # Reproductor de la escena en previo, listo para arrancar
        self.cv = threading.Lock()

    def _desc(self):
        m, t = self.motor, ahora() + 100 * MS
        agg = f"force-live=true latency={self.LATENCIA * MS} start-time-selection=set start-time={t}"
        cola = "queue max-size-buffers=2 max-size-bytes=0 max-size-time=0"
        entra = "is-live=true format=time max-bytes=0 max-time=0 leaky-type=downstream"
        d = [f"compositor name=comp_h background=black {agg} ! {video_caps(m.W, m.H, m.fps)} ! appsink name=sal_h sync=false async=false max-buffers=3",
             f"audiomixer name=mix output-buffer-duration={20 * MS} {agg} ! {AUDIO_CAPS} ! volume name=master ! rglimiter "
             "! appsink name=sal_a sync=false async=false max-buffers=20"]
        d += self._ramas("h", cola, entra)
        for i in range(1, 7):
            d.append(f"appsrc name=a{i} {entra} max-buffers=120 ! queue max-size-time={100 * MS} ! mix.sink_{i}")
        return " ".join(d)

    def _desc_v(self):
        m, t = self.motor, ahora() + 100 * MS
        return " ".join([f"compositor name=comp_v background=black force-live=true latency={self.LATENCIA * MS} start-time-selection=set start-time={t} "
                         f"! {video_caps(m.VW, m.VH, m.fps)} ! appsink name=sal_v sync=false async=false max-buffers=3",
                         *self._ramas("v", "queue max-size-buffers=2 max-size-bytes=0 max-size-time=0",
                                      "is-live=true format=time max-bytes=0 max-time=0 leaky-type=downstream")])

    @staticmethod
    def _ramas(f, cola, entra):
        """Fondos y cámaras hacia los dos juegos de entradas de un compositor."""
        d = [f"appsrc name=fondo_{f}{j} {entra} max-buffers=8 ! comp_{f}.sink_{j * 5}" for j in (0, 1)]
        for i in range(1, 5):
            d.append(f"appsrc name=v{i} {entra} max-buffers=45 ! tee name=t{i}")
            for j in (0, 1):
                corte = f"videocrop name=corte{j}_{i} ! " if f == "v" else ""
                d.append(f"t{i}. ! {cola} ! {corte}comp_{f}.sink_{j * 5 + i}")
        return d

    def pipe_de(self, clave):
        return self.pipe if clave == "h" else self.pipe_v

    # ---- entradas
    def video(self, n, muestra, buffer, t, desfase):
        for e in (self.entradas.get(f"v{n}"), self.entradas_v.get(f"v{n}")):
            if e:
                e.empujar(muestra, buffer, t, desfase)

    def audio(self, n, muestra, buffer, t, desfase):
        e = self.entradas.get(f"a{n}")
        if e:
            e.empujar(muestra, buffer, t, desfase)

    def vestir(self, clave, j, escena, telon=None):
        """Prepara el fondo de la escena en el juego oculto: imagen fija y, si lo lleva, su video."""
        m = self.motor
        self.fondos[clave, j] = m.fondo_de(escena, clave)
        self._empujar_fondo(clave, j, self.fondos[clave, j])
        if clave != "h":
            return
        v = m.video_de(escena)
        with self.cv:
            viejo = self.videos.pop(j, None)
            if viejo:
                viejo.salir.set()
            if v and self.entradas:
                r, self.tibio = self.tibio, None
                if not (r and self._sirve(r, v)):
                    if r:
                        r.salir.set()
                    r = Reproductor(self, v[0], escena, v[1], v[2])
                    r.start()
                r.escena = escena
                self.videos[j] = r
                # Con cortinilla, el video empieza justo cuando se descubre
                threading.Timer(self.motor.corte_telon(telon) / 1000, r.ya.set).start()

    @staticmethod
    def _sirve(r, v):
        return r.is_alive() and (r.ruta, r.bucle) == (v[0], v[1]) and (r.base_v is None) == (v[2] is None)

    def calentar(self, escena):
        """Deja cargado el video de la escena en previo: abrirlo en el momento del corte robaría tiempo al vivo."""
        v = self.motor.video_de(escena)
        with self.cv:
            if v and self.tibio and self._sirve(self.tibio, v):
                return
            if self.tibio:
                self.tibio.salir.set()
            self.tibio = Reproductor(self, v[0], escena, v[1], v[2]) if v and self.entradas else None
            if self.tibio:
                self.tibio.start()

    def juego_de(self, clave, escena):
        """En qué juego (0 o 1) está puesta esa escena; None si ya salió. h y v pueden no coincidir."""
        im = self.imagenes[clave]
        if im.trans and im.trans[0] is escena:
            return 1 - im.activo
        return im.activo if im.escena is escena else None

    def quitar_video(self, clave, j):
        if clave == "h":
            with self.cv:
                r = self.videos.pop(j, None)
                if r:
                    r.salir.set()

    def refrescar_fondos(self):
        """Vuelve a dibujar el fondo de lo que está puesto (cambió un ajuste)."""
        for c, im in self.imagenes.items():
            for j, e in ((im.activo, im.escena), (1 - im.activo, (im.trans or [None])[0])):
                if e:
                    self.fondos[c, j] = self.motor.fondo_de(e, c)

    def _empujar_fondo(self, f, j, datos):
        im, p = self.imagenes[f], self.pipe_de(f)
        if p is None:   # apagado, o se apagó en este instante; al volver se empujan todos los fondos
            return
        src = p.get_by_name(f"fondo_{f}{j}")
        if not src.get_property("caps"):
            src.set_property("caps", Gst.Caps.from_string(video_caps(im.W, im.H, 0)))
        b = Gst.Buffer.new_wrapped(datos)
        b.pts = ahora() - (src.get_static_pad("src").get_offset() or 0)
        src.emit("push-buffer", b)

    def _empujar_fondos(self):
        for (f, j), datos in list(self.fondos.items()):
            if not any(v.empezo and self.juego_de(f, v.escena) == j for v in list(self.videos.values())):
                self._empujar_fondo(f, j, datos)

    # ---- salidas
    def _cuadro(self, clave, p=None):
        im = self.imagenes[clave]
        p = p or self.pipe_nuevo
        pad = p.get_by_name("sal_" + clave).get_static_pad("sink")

        def f(muestra, buffer, t):
            if self.pipe_de(clave) is not p:   # cuadro rezagado de un mezclador que ya se está apagando
                return
            if clave == "h":
                self.t_cuadro = time.monotonic()
            # Si el equipo no alcanza, se saltan cuadros: acumular atraso separaría la imagen del sonido
            tarde = ahora() - t - self.LATENCIA * MS
            if clave == "h":
                self.tarde = max(self.tarde, tarde // MS)
            if tarde > self.TARDE * MS:
                self.saltados += 1
                pad.push_event(Gst.Event.new_qos(Gst.QOSType.UNDERFLOW, 1.0, tarde // 2, t))
            self.motor.cuadro(clave, muestra, buffer, t)
            im.tic(t)
        return f

    def _sonido(self, muestra, buffer, t):
        self.oido.oir(buffer, t)
        self.motor.sonido(muestra, buffer, t)

    def aplicar_audio(self):
        """Volúmenes, silencios y 'el audio sigue al video'."""
        p = self.pipe
        if not p:
            return
        d = self.motor.cfg.d
        al_aire = self.motor.camaras_al_aire()
        for i in range(1, 6):
            c = d["camaras"][i - 1] if i < 5 else d["mic"]
            fuera = i < 5 and (self.motor.programa["tipo"] in ENTRADAS + TARJETAS or c["sigue_video"] and i not in al_aire)
            pad = p.get_by_name("mix").get_static_pad(f"sink_{i}")
            pad.set_property("volume", float(c["volumen"]))
            pad.set_property("mute", bool(c["silencio"] or fuera))
        ms = p.get_by_name("master")
        ms.set_property("volume", float(d["master"]["volumen"]))
        ms.set_property("mute", bool(d["master"]["silencio"]))

    def run(self):
        while not self.salir.is_set():
            try:
                self._vivir()
            except Exception:
                log.exception("El mezclador falló; lo reinicio")
            finally:
                self._apagar_v()
                p, self.pipe, self.entradas = self.pipe, None, {}
                with self.cv:
                    for r in self.videos.values():
                        r.salir.set()
                    self.videos = {}
                    if self.tibio:
                        self.tibio.salir.set()
                        self.tibio = None
                if p:
                    p.set_state(Gst.State.NULL)
            if not self.salir.is_set():
                self.reinicios += 1
                self.salir.wait(0.3)

    def _vaciar(self, im, p):
        """Deja la imagen lista para un pipeline nuevo, con la escena que tenía."""
        vieja = im.trans[0] if im.trans else im.escena
        im.activo, im.trans, im.escena, im.cajas, im.telon, im.alfa = 0, None, None, [[], []], None, 0.0
        im.t_previo = None
        im.preparar(p)
        for j in (0, 1):
            self.fondos[im.clave, j] = self.motor.fondo_de(vieja or self.motor.programa, im.clave)
        if vieja and not im.pendiente:
            im.pedir(vieja, 0)

    def _encender_v(self):
        p = crear(self._desc_v())
        try:
            self._vaciar(self.imagenes["v"], p)
            self.imagenes["v"].pedir(self.motor.programa, 0)   # la escena pudo cambiar mientras estaba apagada
            al_recibir(p.get_by_name("sal_v"), self._cuadro("v", p))
            self.pipe_v = p
            self._empujar_fondos()
            p.set_state(Gst.State.PLAYING)
            self.entradas_v = {f"v{i}": Entrada(p.get_by_name(f"v{i}")) for i in range(1, 5)}
        except Exception:
            self.pipe_v = None
            p.set_state(Gst.State.NULL)
            raise

    def _apagar_v(self):
        p, self.pipe_v, self.entradas_v = self.pipe_v, None, {}
        if p:
            p.set_state(Gst.State.NULL)
            self.imagenes["v"].cortes = None

    def _vertical(self):
        """Enciende o apaga la salida vertical sin tocar la horizontal; si falla, se rehace sola."""
        quiere = bool(self.motor.cfg.d["vertical_activa"])
        try:
            if self.pipe_v:
                m = self.pipe_v.get_bus().pop_filtered(Gst.MessageType.ERROR)
                if m is not None:
                    log.error("Salida vertical: %s", error_de(m))
                    self._apagar_v()
                elif not quiere:
                    self._apagar_v()
            if quiere and not self.pipe_v:
                self._encender_v()
        except Exception:
            log.exception("No se pudo preparar la salida vertical")

    def _vivir(self):
        p = self.pipe_nuevo = crear(self._desc())
        self._vaciar(self.imagenes["h"], p)
        al_recibir(p.get_by_name("sal_h"), self._cuadro("h"))
        al_recibir(p.get_by_name("sal_a"), self._sonido)
        self.pipe = p
        self.aplicar_audio()
        self._empujar_fondos()
        self.t_cuadro = time.monotonic() + 3
        p.set_state(Gst.State.PLAYING)
        self.entradas = {k: Entrada(p.get_by_name(k)) for k in [f"v{i}" for i in range(1, 5)] + [f"a{i}" for i in range(1, 7)]}
        while not self.salir.is_set():
            self._vertical()
            m = p.get_bus().timed_pop_filtered(400 * MS, Gst.MessageType.ERROR)
            if m is not None:
                raise RuntimeError(error_de(m))
            if time.monotonic() - self.t_cuadro > 4:
                raise RuntimeError("el mezclador dejó de producir imagen")
            self._empujar_fondos()

    def cerrar(self):
        self.salir.set()
