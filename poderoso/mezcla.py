"""Mezcla de capas sobre NV12: función nativa (mezcla.c) o, si no está compilada, numpy con el mismo resultado."""
import ctypes
import os

import numpy as np

try:
    _c = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_mezcla.so"))  # suelta el candado de Python al llamar
    _p, _n, _i = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int
    _c.mezcla16.argtypes, _c.mezcla16.restype = [_p, _n, _p, _p, _p, _n, _p, _n, _i, _i, _i, _i, _i], None
    _c.mezcla8.argtypes, _c.mezcla8.restype = [_p, _n, _p, _p, _i, _i, _i, _i], None
    AVX2 = _c.con_avx2()
except (OSError, AttributeError):   # sin compilar, o compilada antes de un cambio
    _c, AVX2 = None, 0
NATIVA = _c is not None
BLOQUE = 32


def preparar(ia, p):
    """Lo que necesita mezcla16: la capa, su color en 8 bits y el mapa de zonas."""
    v = p + np.uint16(128)
    return ia, p, ((v + (v >> 8)) >> 8).astype(np.uint8), mapa_de(ia)


def mapa_de(ia):
    """Por cada 32 puntos de una fila: 0 si la capa está vacía ahí, 2 si tapa todo, 1 si se mezcla."""
    h, w = ia.shape
    ini = np.arange(0, w, BLOQUE)
    return np.where(np.minimum.reduceat(ia, ini, 1) == 255, 0, np.where(np.maximum.reduceat(ia, ini, 1) == 0, 2, 1)).astype(np.uint8)


def np16(D, ia, p, q=256):
    if q < 256:
        a = ((255 - ia) * np.uint16(q)) >> 8
        ia, p = np.uint16(255) - a, ((p.astype(np.uint32) * q) >> 8).astype(np.uint16)
    v = D * ia
    v += p
    v += 128
    v += v >> 8
    v >>= 8
    D[...] = v


def np8(D, a, p):
    if not a.any():
        return
    ia = (255 - a).astype(np.uint16)
    v = D * (ia if p.ndim == 2 else ia[..., None])
    v += 128
    v += v >> 8
    v >>= 8
    v += p
    D[...] = np.minimum(v, 255)


def comprobar():
    """¿La versión compilada da la misma imagen que numpy en este procesador?"""
    r = np.random.default_rng(7)
    for w in (31, 64, 333):
        a = r.integers(0, 256, (24, w), np.uint8)
        a[:8], a[8:12] = 0, 255
        c = r.integers(0, 256, (24, w), np.uint8)
        ia, p = (255 - a).astype(np.uint16), a.astype(np.uint16) * c
        for q in (256, 90):
            D = r.integers(0, 256, (24, w), np.uint8)
            E = D.copy()
            mezcla16(D, *preparar(ia, p), 0, 0, q)
            np16(E, ia, p, q)
            if not np.array_equal(D, E):
                return False
        p8 = ((p + 128 + ((p + 128) >> 8)) >> 8).astype(np.uint8)
        D = r.integers(0, 256, (24, w), np.uint8)
        E = D.copy()
        mezcla8(D, a, p8)
        np8(E, a, p8)
        if not np.array_equal(D, E):
            return False
    return True


def mezcla16(D, ia, p, p8, mapa, y0, x0, q=256):
    """D (alto, ancho) uint8, lo que se ve; ia = 255 - opacidad y p = color * opacidad (uint16) son la capa completa,
    con p8 y mapa (ver `preparar`); (y0, x0) = punto de la capa que cae en la esquina de D; q = opacidad general, 0 a 256."""
    h, w = D.shape
    if _c is None:
        return np16(D, ia[y0:y0 + h, x0:x0 + w], p[y0:y0 + h, x0:x0 + w], q)
    o = y0 * ia.shape[1] * 2
    _c.mezcla16(D.ctypes.data, D.strides[0], ia.ctypes.data + o, p.ctypes.data + o, p8.ctypes.data + o // 2, ia.shape[1],
                mapa.ctypes.data + y0 * mapa.shape[1], mapa.shape[1], x0, w, h, q, AVX2)


def mezcla8(D, a, p):
    """D y p (alto, ancho) o (alto, ancho, 2); a (alto, ancho) uint8, contiguos; p ya multiplicado."""
    if _c is None:
        return np8(D, a, p)
    _c.mezcla8(D.ctypes.data, D.strides[0], a.ctypes.data, p.ctypes.data, a.shape[1], a.shape[0], 1 if p.ndim == 2 else 2, AVX2)
