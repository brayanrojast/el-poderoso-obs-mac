"""Cortinillas con transparencia (Hojas, Colibrí). Formato propio: ver tools/convertir_cortinilla.py."""
import functools
import os
import struct
import threading
from concurrent.futures import ThreadPoolExecutor

import lz4.block
import numpy as np

from .mezcla import mezcla8

ADELANTO = 5
_grupo = ThreadPoolExecutor(3, "cortinilla")


class Cinta:
    """Los cuadros comprimidos de un archivo. La horizontal y la vertical comparten cada descompresión."""

    def __init__(self, ruta):
        with open(ruta, "rb") as f:
            b = memoryview(f.read())
        marca, self.w, self.h, n = struct.unpack("<4sHHH", b[:10])
        if marca != b"COR4":
            raise ValueError("cortinilla no válida")
        self.cuadros, o = [], 10
        for _ in range(n):
            y0, y1, l = struct.unpack("<HHI", b[o:o + 8])
            self.cuadros.append((y0, y1, b[o + 8:o + 8 + l]))
            o += 8 + l
        self.listos, self.candado = {}, threading.Lock()

    def pedir(self, i):
        """El cuadro i; de paso adelanta los que siguen en otros hilos."""
        with self.candado:
            # La otra imagen puede ir unos cuadros atrás: se conservan los últimos
            for k in [k for k in self.listos if not i - 3 <= k <= i + ADELANTO]:
                del self.listos[k]
            for k in range(i, min(i + ADELANTO, len(self.cuadros))):
                if k not in self.listos:
                    self.listos[k] = _grupo.submit(self._abrir, k)
            return self.listos[i]

    def soltar(self):
        with self.candado:
            self.listos.clear()

    def _abrir(self, i):
        y0, y1, z = self.cuadros[i]
        if y1 <= y0:
            return None
        d = np.frombuffer(lz4.block.decompress(z), np.uint8)
        h, w = y1 - y0, self.w
        k = h * w
        return (y0, y1, d[:k].reshape(h, w), d[k:2 * k].reshape(h, w), d[2 * k:2 * k + k // 4].reshape(h // 2, w // 2),
                d[2 * k + k // 4:].reshape(h // 2, w // 2, 2))


cinta = functools.lru_cache(4)(Cinta)


class Cortinilla:
    def __init__(self, ruta, corte_ms, W, H):
        c = self.cinta = cinta(ruta)
        self.corte_ms, self.cuadros = corte_ms, c.cuadros
        self.dur_ms = len(c.cuadros) * 1000 / 30
        # Cubre el cuadro completo, recortando lo que sobre
        k = max(W / c.w, H / c.h)
        self.igual = (W, H) == (c.w, c.h)
        i = lambda n, t: np.clip(((np.arange(n) + .5 - n / 2) / k + t / 2).astype(int), 0, t - 1)
        self.iy, self.ix = i(H, c.h), i(W, c.w)
        self.iy2, self.ix2 = i(H // 2, c.h // 2), i(W // 2, c.w // 2)

    def preparar(self):
        """Antes de empezar, para que el primer cuadro ya esté listo."""
        self.cinta.pedir(0)

    def soltar(self):
        self.cinta.soltar()

    def _escalar(self, y0, y1, a, p, a2, uv):
        f, f2 = np.flatnonzero((self.iy >= y0) & (self.iy < y1)), np.flatnonzero((self.iy2 >= y0 // 2) & (self.iy2 < y1 // 2))
        if len(f) < 2 or len(f2) < 2:
            return None
        ini, fin = max(f[0] // 2, f2[0]), min((f[-1] + 1) // 2, f2[-1] + 1)
        yy, yy2 = np.clip(self.iy[ini * 2:fin * 2] - y0, 0, y1 - y0 - 1), self.iy2[ini:fin] - y0 // 2
        g = lambda m, r, c: np.take(np.take(m, r, 0), c, 1)
        return int(ini * 2), g(a, yy, self.ix), g(p, yy, self.ix), g(a2, yy2, self.ix2), g(uv, yy2, self.ix2)

    def pintar(self, Y, UV, ms):
        i = int(ms * 30 / 1000)
        if not 0 <= i < len(self.cuadros):
            return
        c = self.cinta.pedir(i).result()
        if c is None:
            return
        c = (c[0], *c[2:]) if self.igual else self._escalar(*c)
        if c is None:
            return
        y0, a, p, a2, uv = c
        mezcla8(Y[y0:y0 + len(a)], a, p)
        mezcla8(UV[y0 // 2:y0 // 2 + len(a2)], a2, uv)


def cargar(carpeta, W, H):
    return {n: Cortinilla(os.path.join(carpeta, n + ".cortinilla"), ms, W, H) for n, ms in (("hojas", 600), ("colibri", 1000))}
