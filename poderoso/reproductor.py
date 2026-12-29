"""Videos de la edición: fondo en movimiento (en bucle) y entradas con sonido."""
import logging
import threading

import numpy as np

from .gst import AUDIO_CAPS, BASE, MS, RELOJ, Entrada, Gst, al_recibir, crear, error_de, video_caps

log = logging.getLogger("poderoso")


class Reproductor(threading.Thread):
    """Reproduce un archivo hacia el fondo de su escena en el mezclador."""
    MARGEN = 60 * MS

    def __init__(self, mezcla, ruta, escena, bucle, base_v=None):
        super().__init__(daemon=True, name="reproductor")
        self.m, self.ruta, self.escena, self.bucle, self.base_v = mezcla, ruta, escena, bucle, base_v
        self.salir = threading.Event()
        self.ya = threading.Event()      # hasta entonces espera con el primer cuadro listo
        self.empezo = False
        self.dif = 0

    def _video(self, clave):
        im = self.m.imagenes[clave]
        p, es = None, []

        def f(muestra, buffer, t):
            nonlocal p, es
            q, j = self.m.pipe_de(clave), self.m.juego_de(clave, self.escena)
            if self.salir.is_set() or j is None or q is None:
                return
            if q is not p:   # la vertical se puede apagar y encender en medio del video
                p, es = q, [Entrada(q.get_by_name(f"fondo_{clave}{i}")) for i in (0, 1)]
            self.empezo = True
            if clave == "v" and self.base_v is not None:
                # Una entrada 16:9 dentro del vertical: franja centrada sobre el fondo
                W, H = im.W, im.H
                h = self.alto_v
                y0 = (H - h) // 4 * 2
                d = np.frombuffer(self.base_v, np.uint8).copy()
                ok, m = buffer.map(Gst.MapFlags.READ)
                v = np.frombuffer(m.data, np.uint8, W * h * 3 // 2)
                d[y0 * W:(y0 + h) * W] = v[:W * h]
                c = W * H + y0 // 2 * W
                d[c:c + W * h // 2] = v[W * h:]
                del v
                buffer.unmap(m)
                n = Gst.Buffer.new_wrapped(d.tobytes())
                n.pts = buffer.pts
                buffer = n
                muestra = self.muestra_v
            es[j].empujar(muestra, buffer, t + self.dif, self.MARGEN)
        return f

    def run(self):
        ih, iv = self.m.imagenes["h"], self.m.imagenes["v"]
        cola = "queue max-size-buffers=4 max-size-bytes=0 max-size-time=0"
        sal = "appsink sync=true max-buffers=2"
        if self.base_v is None:
            # Recorte centrado de 1920x1080 a la proporción vertical
            lado = (1920 - 1080 * iv.W // iv.H // 2 * 2) // 2
            vert = f"videocrop left={lado} right={lado} ! videoscale ! video/x-raw,width={iv.W},height={iv.H} ! videoconvert ! {video_caps(iv.W, iv.H)}"
        else:
            self.alto_v = iv.W * 9 // 16 // 4 * 4
            vert = f"videoscale add-borders=false ! video/x-raw,width={iv.W},height={self.alto_v} ! videoconvert ! {video_caps(iv.W, self.alto_v)}"
            self.muestra_v = Gst.Sample.new(None, Gst.Caps.from_string(video_caps(iv.W, iv.H, 30)), None, None)
        desc = (f'filesrc location="{self.ruta}" ! decodebin name=d ! video/x-raw ! tee name=t '
                f"t. ! {cola} ! videoscale ! video/x-raw,width={ih.W},height={ih.H} ! videoconvert ! {video_caps(ih.W, ih.H)} ! {sal} name=h "  # por separado cuesta la mitad
                f"t. ! {cola} ! {vert} ! {sal} name=v")
        if not self.bucle:
            desc += f" d. ! audioconvert ! audioresample ! {AUDIO_CAPS} ! queue ! appsink name=a sync=true max-buffers=20"
        p = None
        try:
            p = crear(desc)
            # Al arrancar, un decodificador por software usaría todos los núcleos y le quitaría el turno al vivo
            p.get_by_name("d").connect("deep-element-added", lambda _b, _s, e: e.find_property("max-threads") and e.set_property("max-threads", 2))
            al_recibir(p.get_by_name("h"), self._video("h"))
            al_recibir(p.get_by_name("v"), self._video("v"))
            if not self.bucle:
                e = self.m.entradas["a6"]
                al_recibir(p.get_by_name("a"), lambda m, b, t: None if self.salir.is_set() else e.empujar(m, b, t + self.dif, self.MARGEN))
            p.set_state(Gst.State.PAUSED)
            p.get_state(3 * Gst.SECOND)
            if self.bucle:
                p.seek(1.0, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.SEGMENT, Gst.SeekType.SET, 0, Gst.SeekType.NONE, 0)
                p.get_state(3 * Gst.SECOND)
            while not self.ya.wait(.2):
                if self.salir.is_set():
                    return
            base = RELOJ.get_time() + 20 * MS
            self.dif = base - BASE
            p.set_base_time(base)
            p.set_state(Gst.State.PLAYING)
            while not self.salir.is_set():
                m = p.get_bus().timed_pop_filtered(100 * MS, Gst.MessageType.ERROR | Gst.MessageType.EOS | Gst.MessageType.SEGMENT_DONE)
                if m is None:
                    continue
                if m.type == Gst.MessageType.ERROR:
                    raise RuntimeError(error_de(m))
                if m.type == Gst.MessageType.SEGMENT_DONE:
                    p.seek(1.0, Gst.Format.TIME, Gst.SeekFlags.SEGMENT, Gst.SeekType.SET, 0, Gst.SeekType.NONE, 0)
                else:
                    break  # el último cuadro se queda puesto, como en OBS
        except Exception as e:
            log.warning("No se pudo reproducir el video de la escena: %s", e)
        finally:
            if p:
                p.set_state(Gst.State.NULL)
