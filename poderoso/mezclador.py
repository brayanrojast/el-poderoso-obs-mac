"""Mezclador: dos compositores (horizontal y vertical) y un audiomixer en un pipeline.

Cada compositor tiene dos juegos de entradas (A/B). La escena nueva se prepara en el
juego oculto y luego se muestra de golpe (corte) o subiendo su opacidad (fundido).
Los cambios se aplican entre cuadro y cuadro, en el hilo del propio compositor.
"""
import logging
import threading
import time

import numpy as np

from .camara import Oido
from .escenas import geometria
from .gst import AUDIO_CAPS, MS, SEG, Entrada, Gst, ahora, al_recibir, crear, error_de, video_caps

log = logging.getLogger("poderoso")


class Imagen:
    """Un formato de salida: horizontal ('h') o vertical ('v')."""

    def __init__(self, mezcla, clave, W, H):
        self.m, self.clave, self.W, self.H = mezcla, clave, W, H
        self.activo = 0
        self.escena = None
        self.pendiente = None
        self.trans = None
        self.espera = 0
        self.cuadros = 0
        self.cajas = [[], []]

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

    def pedir(self, escena, dur):
        self.pendiente = (escena, dur)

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
        if self.trans is None:
            if self.pendiente is None:
                return
            escena, dur = self.pendiente
            self.pendiente = None
            self._colocar(1 - self.activo, escena, 0.0)
            # El recorte vertical necesita unos cuadros para llegar al compositor
            self.espera = 4 if self.cortes else 0
            self.trans = [escena, dur, None]
        if self.espera > 0:
            self.espera -= 1
            return
        escena, dur, t0 = self.trans
        if t0 is None:
            self.trans[2] = t0 = t
        a = 1.0 if dur <= 0 or (self.pendiente and self.pendiente[1] == 0) else min(1.0, (t - t0) / (dur * MS))
        nuevo = 1 - self.activo
        self._alfa(nuevo, a * a * (3 - 2 * a))
        if a >= 1.0:
            viejo, self.activo = self.activo, nuevo
            self._alfa(viejo, 0.0)
            self.trans = None
            self.escena = escena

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

    def __init__(self, motor):
        super().__init__(daemon=True, name="mezclador")
        self.motor = motor
        self.salir = threading.Event()
        self.imagenes = {"h": Imagen(self, "h", motor.W, motor.H), "v": Imagen(self, "v", motor.VW, motor.VH)}
        self.oido = Oido()
        self.entradas = {}
        self.pipe = None
        self.t_cuadro = time.monotonic()
        self.reinicios = 0
        self.fondos = {}

    def _desc(self):
        m, t = self.motor, ahora() + 100 * MS
        agg = f"force-live=true latency={self.LATENCIA * MS} start-time-selection=set start-time={t}"
        cola = "queue max-size-buffers=2 max-size-bytes=0 max-size-time=0"
        entra = "is-live=true format=time max-bytes=0 max-time=0 leaky-type=downstream"
        d = [f"compositor name=comp_h background=black {agg} ! {video_caps(m.W, m.H, m.fps)} ! appsink name=sal_h sync=false async=false max-buffers=3",
             f"compositor name=comp_v background=black {agg} ! {video_caps(m.VW, m.VH, m.fps)} ! appsink name=sal_v sync=false async=false max-buffers=3",
             f"audiomixer name=mix output-buffer-duration={20 * MS} {agg} ! {AUDIO_CAPS} ! volume name=master ! rglimiter "
             "! appsink name=sal_a sync=false async=false max-buffers=20"]
        for f in "hv":
            d.append(f"appsrc name=fondo_{f} {entra} max-buffers=2 ! tee name=tf{f}")
            for j in (0, 1):
                d.append(f"tf{f}. ! {cola} ! comp_{f}.sink_{j * 5}")
        for i in range(1, 5):
            d.append(f"appsrc name=v{i} {entra} max-buffers=45 ! tee name=t{i}")
            for j in (0, 1):
                d.append(f"t{i}. ! {cola} ! comp_h.sink_{j * 5 + i}")
            d.append(f"t{i}. ! {cola} ! valve name=vert{i} ! tee name=tv{i}")
            for j in (0, 1):
                d.append(f"tv{i}. ! {cola} ! videocrop name=corte{j}_{i} ! comp_v.sink_{j * 5 + i}")
        for i in range(1, 6):
            d.append(f"appsrc name=a{i} {entra} max-buffers=120 ! queue max-size-time={100 * MS} ! mix.sink_{i}")
        return " ".join(d)

    # ---- entradas
    def video(self, n, muestra, buffer, t, desfase):
        e = self.entradas.get(f"v{n}")
        if e:
            e.empujar(muestra, buffer, t, desfase)

    def audio(self, n, muestra, buffer, t, desfase):
        e = self.entradas.get(f"a{n}")
        if e:
            e.empujar(muestra, buffer, t, desfase)

    def poner_fondo(self, clave, nv12):
        """Imagen fija detrás de las cámaras (y pantalla de pausa)."""
        self.fondos[clave] = bytes(nv12)

    def _empujar_fondos(self):
        for f, datos in list(self.fondos.items()):
            im, src = self.imagenes[f], self.pipe.get_by_name("fondo_" + f)
            if not src.get_property("caps"):
                src.set_property("caps", Gst.Caps.from_string(video_caps(im.W, im.H, 0)))
            b = Gst.Buffer.new_wrapped(datos)
            b.pts = ahora()
            src.emit("push-buffer", b)

    # ---- salidas
    def _cuadro(self, clave):
        im = self.imagenes[clave]

        def f(muestra, buffer, t):
            if clave == "h":
                self.t_cuadro = time.monotonic()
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
            fuera = i < 5 and c["sigue_video"] and i not in al_aire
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
                p, self.pipe, self.entradas = self.pipe, None, {}
                if p:
                    p.set_state(Gst.State.NULL)
            if not self.salir.is_set():
                self.reinicios += 1
                self.salir.wait(0.3)

    def _vivir(self):
        p = crear(self._desc())
        for im in self.imagenes.values():
            vieja = im.trans[0] if im.trans else im.escena
            im.activo, im.trans, im.escena, im.cajas = 0, None, None, [[], []]
            im.preparar(p)
            if vieja and not im.pendiente:
                im.pedir(vieja, 0)
        al_recibir(p.get_by_name("sal_h"), self._cuadro("h"))
        al_recibir(p.get_by_name("sal_v"), self._cuadro("v"))
        al_recibir(p.get_by_name("sal_a"), self._sonido)
        self.pipe = p
        self.aplicar_audio()
        self._empujar_fondos()
        self.t_cuadro = time.monotonic() + 3
        p.set_state(Gst.State.PLAYING)
        self.entradas = {k: Entrada(p.get_by_name(k)) for k in [f"v{i}" for i in range(1, 5)] + [f"a{i}" for i in range(1, 6)]}
        while not self.salir.is_set():
            m = p.get_bus().timed_pop_filtered(400 * MS, Gst.MessageType.ERROR)
            if m is not None:
                raise RuntimeError(error_de(m))
            if time.monotonic() - self.t_cuadro > 4:
                raise RuntimeError("el mezclador dejó de producir imagen")
            for i in range(1, 5):
                p.get_by_name(f"vert{i}").set_property("drop", not self.motor.cfg.d["vertical_activa"])
            self._empujar_fondos()

    def cerrar(self):
        self.salir.set()
