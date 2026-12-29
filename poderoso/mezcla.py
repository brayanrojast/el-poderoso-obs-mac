"""Mezcla de capas sobre NV12: función nativa (mezcla.c) o, si no está compilada, numpy con el mismo resultado."""
import ctypes
import os

import numpy as np

try:
    _c = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_mezcla.so"))  # suelta el candado de Python al llamar
    _p, _n, _i = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int
    _c.mezcla16.argtypes, _c.mezcla16.restype = [_p, _n, _p, _p, _n, _i, _i, _i], None
    _c.mezcla8.argtypes, _c.mezcla8.restype = [_p, _n, _p, _p, _i, _i, _i], None
except OSError:
    _c = None
NATIVA = _c is not None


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


def mezcla16(D, ia, p, q=256):
    """D (alto, ancho) uint8; ia = 255 - opacidad; p = color * opacidad (uint16); q = opacidad general, 0 a 256."""
    if _c is None:
        return np16(D, ia, p, q)
    _c.mezcla16(D.ctypes.data, D.strides[0], ia.ctypes.data, p.ctypes.data, ia.strides[0] // 2, D.shape[1], D.shape[0], q)


def mezcla8(D, a, p):
    """D y p (alto, ancho) o (alto, ancho, 2); a (alto, ancho) uint8, contiguos; p ya multiplicado."""
    if _c is None:
        return np8(D, a, p)
    _c.mezcla8(D.ctypes.data, D.strides[0], a.ctypes.data, p.ctypes.data, a.shape[1], a.shape[0], 1 if p.ndim == 2 else 2)
