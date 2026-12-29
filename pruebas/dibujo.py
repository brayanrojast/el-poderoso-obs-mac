"""Dibuja las piezas de la edición Colombia sin cámaras ni tiempo real. Lo usan las pruebas y las comparaciones."""
import os
import sys
import tempfile
import time
import types

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PODEROSO_EDICION"] = "colombia"
from poderoso import colombia  # noqa: E402
from poderoso.config import Config  # noqa: E402
from poderoso.gst import SEG  # noqa: E402


class Mesa:
    def __init__(self, W=1920, H=1080, carpeta=None):
        d = carpeta or tempfile.mkdtemp()
        self.cfg = Config(d, d)
        im = types.SimpleNamespace(escena={"tipo": "completa"}, trans=None, alfa=0, telon=None)
        self.motor = types.SimpleNamespace(cfg=self.cfg, programa={"tipo": "completa"}, corte_ms=0, chat=types.SimpleNamespace(ultimos=lambda n: self.msgs[-n:]),
                                           mezcla=types.SimpleNamespace(imagenes={"h": im, "v": im}))
        self.im, self.msgs = im, []
        self.g = colombia.Colombia("h" if W > H else "v", W, H, self.cfg, self.motor)
        self.g.actualizar()
        self.W, self.H, self.t = W, H, 100.0
        self.tiempos, self.base = [], None

    def escena(self, t):
        self.motor.programa = self.im.escena = {"tipo": t}

    def cuadro(self, fondo=(119, 119, 119)):
        from poderoso.graficas import a_yuv
        if self.base is None or self.base[0] is not fondo:
            im = Image.new("RGB", (self.W, self.H), fondo) if isinstance(fondo, tuple) else fondo
            y, uv = a_yuv(im)
            self.base = fondo, np.round(y).astype(np.uint8), np.round(uv).astype(np.uint8)
        Y, UV = self.base[1].copy(), self.base[2].copy()
        t = time.perf_counter()
        self.g.pintar(Y, UV, int(self.t * SEG), 1 / 30)
        self.tiempos.append(time.perf_counter() - t)
        return Y, UV

    def correr(self, seg, fondo=(119, 119, 119), paso=4):
        """Avanza `seg` segundos simulados y devuelve la última imagen en RGB."""
        for i in range(max(2, int(seg * 30 / paso))):
            self.t += paso / 30
            while any(p.pedida and (not p.lista or p.lista[0] != p.pedida) for p in self.g.p.values()):
                time.sleep(.003)
            c = self.cuadro(fondo)
        return a_rgb(*c)


def a_rgb(Y, UV):
    y = (Y.astype(np.float32) - 16) * 1.16438
    uv = np.repeat(np.repeat(UV.astype(np.float32) - 128, 2, 0), 2, 1)
    u, v = uv[..., 0], uv[..., 1]
    return Image.fromarray(np.clip(np.stack([y + 1.79274 * v, y - .21325 * u - .53291 * v, y + 2.1124 * u], -1), 0, 255).astype(np.uint8))
