"""Gráficas animadas, dibujadas con Pillow y mezcladas sobre NV12 (ver mezcla.py).

Solo se tocan los rectángulos ocupados. Cuando no hay nada visible, el cuadro pasa sin copiarse.
"""
import logging
import os
import threading

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .gst import SEG, Gst
from .mezcla import mezcla16, preparar

log = logging.getLogger("poderoso")
FUENTES = os.path.join(os.path.dirname(__file__), "web", "fuentes")


def fuente(tam, peso="Bold", cond=True):
    return ImageFont.truetype(os.path.join(FUENTES, f"Barlow{'Condensed' if cond else ''}-{peso}.ttf"), max(8, int(tam)))


def rgb(h):
    h = str(h).lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (255, 255, 255)


def a_yuv(img):
    """RGB (alto, ancho, 3) a Y y UV BT.709 en rango de video."""
    a = np.asarray(img, np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    y = 16 + 0.18259 * r + 0.61423 * g + 0.06201 * b
    u = 128 - 0.10064 * r - 0.33857 * g + 0.43922 * b
    v = 128 + 0.43922 * r - 0.39894 * g - 0.04027 * b
    uv = np.stack([u, v], -1)
    h, w = y.shape[0] // 2 * 2, y.shape[1] // 2 * 2
    uv = uv[:h, :w].reshape(h // 2, 2, w // 2, 2, 2).mean(axis=(1, 3))
    return y[:h, :w], uv


def nv12(img):
    y, uv = a_yuv(img.convert("RGB"))
    return np.concatenate([np.round(y).astype(np.uint8).ravel(), np.round(uv).astype(np.uint8).ravel()])


class Capa:
    """Imagen RGBA lista para mezclarse: color multiplicado por su opacidad y opacidad inversa."""

    def __init__(self, img):
        w, h = (img.width + 1) // 2 * 2, (img.height + 1) // 2 * 2
        if (w, h) != img.size:
            n = Image.new("RGBA", (w, h))
            n.paste(img, (0, 0))
            img = n
        self.w, self.h = w, h
        a = np.asarray(img.getchannel("A"), np.float32) / 255
        y, uv = a_yuv(img.convert("RGB"))
        a2 = a.reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))[..., None]
        # La opacidad de UV va repetida por canal: así los dos planos se mezclan igual
        r = lambda v: np.ascontiguousarray(v.round().astype(np.uint16))
        self.y = preparar(r(255 - a * 255), r(y * a * 255))
        self.uv = preparar(r(255 - np.repeat(a2, 2, 2).reshape(h // 2, w) * 255), r((uv * a2).reshape(h // 2, w) * 255))

    def pintar(self, Y, UV, x, y, k=1.0, ancho=None):
        """Mezcla en (x, y); k = opacidad general; ancho = parte visible desde la izquierda."""
        x, y = int(x) // 2 * 2, int(y) // 2 * 2
        H, W = Y.shape
        w = self.w if ancho is None else max(0, min(self.w, int(ancho) // 2 * 2))
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + self.h)
        if x1 <= x0 or y1 <= y0 or k <= 0.003:
            return
        q = 256 if k >= .997 else int(k * 256)
        mezcla16(Y[y0:y1, x0:x1], *self.y, y0 - y, x0 - x, q)
        mezcla16(UV.reshape(H // 2, W)[y0 // 2:y1 // 2, x0:x1], *self.uv, (y0 - y) // 2, x0 - x, q)


def suave(a):
    a = max(0.0, min(1.0, a))
    return 1 - (1 - a) ** 3


class Rotulo:
    """Una gráfica con su animación de entrada y salida (0 = fuera, 1 = dentro)."""
    DUR = {"nombre": .55, "logo": .4, "marcador": .45, "cintillo": .45}

    def __init__(self):
        self.capa = None
        self.extra = None
        self.visible = False
        self.fase = 0.0


class Graficas:
    def __init__(self, clave, W, H, cfg):
        self.clave, self.W, self.H, self.cfg = clave, W, H, cfg
        self.vertical = H > W
        self.s = (W / 720 if self.vertical else H / 1080)
        self.r = {k: Rotulo() for k in ("logo", "marcador", "nombre", "cintillo")}
        self.t = None
        self.candado = threading.Lock()
        self._firmas = {}
        # Memoria reutilizada: pedir 3 MB nuevos en cada cuadro obliga al sistema a limpiarlos cada vez
        self.reserva = Gst.BufferPool.new()
        c = self.reserva.get_config()
        Gst.BufferPool.config_set_params(c, None, W * H * 3 // 2, 0, 0)
        self.reserva.set_config(c)
        self.reserva.set_active(True)

    # ---- dibujo (en el hilo que cambia los datos, no en el de video)
    def actualizar(self):
        with self.candado:
            g = self.cfg.d["graficas"][self.clave]
            for k, r in self.r.items():
                d = g[k]
                firma = repr(sorted((a, b) for a, b in d.items() if a != "visible"))
                if self._firmas.get(k) != firma:
                    try:
                        r.capa, r.extra = getattr(self, "_" + k)(d)
                    except Exception as e:
                        log.warning("Gráfica %s: %s", k, e)
                        r.capa = None
                    self._firmas[k] = firma
                r.visible = bool(d["visible"]) and r.capa is not None

    def _nombre(self, d):
        if not (d["nombre"] or d["cargo"]):
            return None, None
        s = self.s * (1.0 if self.vertical else 1.15)
        f1, f2 = fuente(58 * s, "Bold"), fuente(34 * s, "Medium", False)
        maximo = self.W - 90 * s
        while f1.size > 14 and f1.getlength(d["nombre"]) > maximo - 70 * s:
            f1 = fuente(f1.size * .94, "Bold")
        while f2.size > 10 and f2.getlength(d["cargo"]) > maximo - 70 * s:
            f2 = fuente(f2.size * .94, "Medium", False)
        w = int(max(f1.getlength(d["nombre"]), f2.getlength(d["cargo"])) + 66 * s)
        a1 = int(74 * s) if d["nombre"] else 0
        a2 = int(50 * s) if d["cargo"] else 0
        h = a1 + a2 + int(20 * s)
        im = Image.new("RGBA", (w, h))
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, w, h), rgb(d["fondo"]) + (235,))
        dr.rectangle((0, 0, int(12 * s), h), rgb(d["color"]) + (255,))
        if d["nombre"]:
            dr.text((34 * s, 10 * s + a1 / 2), d["nombre"], rgb(d["texto"]) + (255,), f1, anchor="lm")
        if d["cargo"]:
            dr.text((34 * s, 6 * s + a1 + a2 / 2), d["cargo"], rgb(d["color"]) + (255,), f2, anchor="lm")
        return Capa(im), None

    def _logo(self, d):
        ruta = self.cfg.ruta(os.path.basename(d["archivo"])) if d["archivo"] else ""
        if not ruta or not os.path.exists(ruta):
            return None, None
        im = Image.open(ruta).convert("RGBA")
        lado = max(16, int(self.W * d["tamano"] / 100 * (1.6 if self.vertical else 1)))
        im.thumbnail((lado, lado), Image.LANCZOS)
        return Capa(im), None

    def _marcador(self, d):
        s = self.s * (1 if self.vertical else 1.15)
        f, fp = fuente(40 * s, "SemiBold"), fuente(50 * s, "Bold")
        h = int(64 * s)
        maximo = 190 * s if self.vertical else 420 * s

        def recortar(t):
            while t and f.getlength(t) > maximo:
                t = t[:-1]
            return t
        a, b = recortar(d["a"]), recortar(d["b"])
        eq = [int(max(f.getlength(t), 60 * s) + 48 * s) for t in (a, b)]
        pts = int(max(fp.getlength(str(d["puntos_a"])), fp.getlength(str(d["puntos_b"])), 40 * s) + 28 * s)
        pw = int(f.getlength(d["periodo"]) + 36 * s) if d["periodo"] else 0
        w = eq[0] + eq[1] + pts * 2 + pw
        im = Image.new("RGBA", (w, h))
        dr = ImageDraw.Draw(im)
        txt = rgb(d["texto"]) + (255,)
        x = 0
        for ancho, t, color, fu in ((eq[0], a, d["color_a"], f), (pts, str(d["puntos_a"]), d["fondo"], fp),
                                    (pts, str(d["puntos_b"]), d["fondo"], fp), (eq[1], b, d["color_b"], f),
                                    (pw, d["periodo"], "#ffffff", f)):
            if ancho:
                dr.rectangle((x, 0, x + ancho - 1, h), rgb(color) + (245,))
                dr.text((x + ancho / 2, h / 2), t, (rgb("#14171c") + (255,)) if t and t == d["periodo"] and ancho == pw else txt,
                        fu, anchor="mm")
            x += ancho
        return Capa(im), None

    def _cintillo(self, d):
        if not d["mensaje"]:
            return None, None
        s = self.s * (1.1 if self.vertical else 1.15)
        h = int(60 * s) // 2 * 2
        f = fuente(38 * s, "Medium")
        texto = " ".join(d["mensaje"].split())[:1500]
        sep = 90 * s
        largo = int(f.getlength(texto) + sep) // 2 * 2
        veces = -(-self.W // max(2, largo)) if largo < self.W else 1
        im = Image.new("RGB", (largo * veces, h), rgb(d["fondo"]))
        dr = ImageDraw.Draw(im)
        for i in range(veces):
            dr.text((i * largo, h / 2), texto, rgb(d["texto"]), f, anchor="lm")
            cx = i * largo + largo - sep / 2
            dr.rectangle((cx - 5 * s, h / 2 - 5 * s, cx + 5 * s, h / 2 + 5 * s), rgb(d["color"]))
        y, uv = a_yuv(im)
        y, uv = np.round(y).astype(np.uint8), np.round(uv).astype(np.uint8)
        # Se repite un ancho de pantalla para poder leer la tira de corrido
        n = self.W // (largo * veces) + 1
        y = np.concatenate([y] + [y] * n, axis=1)
        uv = np.concatenate([uv] + [uv] * n, axis=1)
        et = None
        if d["etiqueta"]:
            fe = fuente(38 * s, "Bold")
            e = Image.new("RGBA", (int(fe.getlength(d["etiqueta"]) + 44 * s), h), rgb(d["color"]) + (255,))
            ImageDraw.Draw(e).text((e.width / 2, h / 2), d["etiqueta"], rgb(d["texto"]) + (255,), fe, anchor="mm")
            et = Capa(e)
        # Desplazamiento por cuadro par, para que la chroma no tiemble
        paso = max(2, round(d["velocidad"] * self.s / 30 / 2) * 2)
        return (y, uv, largo * veces, h, paso), et

    # ---- cuadro a cuadro
    def activas(self):
        return any(r.capa is not None and (r.visible or r.fase > 0) for r in self.r.values())

    def aplicar(self, buffer, t):
        """Devuelve el mismo buffer si no hay gráficas, o uno nuevo con ellas."""
        dt = 0 if self.t is None else min(.2, max(0, (t - self.t) / SEG))
        self.t = t
        if not self.activas():
            return buffer
        W, H = self.W, self.H
        total = W * H * 3 // 2
        r, nuevo = self.reserva.acquire_buffer(None)
        if r != Gst.FlowReturn.OK:
            return buffer
        nuevo.pts, nuevo.duration = buffer.pts, buffer.duration
        ok1, a = buffer.map(Gst.MapFlags.READ)
        ok2, b = nuevo.map(Gst.MapFlags.WRITE)
        try:
            if not ok1 or not ok2 or a.size < total:
                return buffer
            f = np.frombuffer(b.data, np.uint8)
            f[:] = np.frombuffer(a.data, np.uint8, total)
            self.pintar(f[:W * H].reshape(H, W), f[W * H:].reshape(H // 2, W // 2, 2), t, dt)
            del f
        finally:
            if ok1:
                buffer.unmap(a)
            if ok2:
                nuevo.unmap(b)
        return nuevo

    def pintar(self, Y, UV, t, dt):
        W, H, s = self.W, self.H, self.s
        for k, r in self.r.items():
            if r.capa is None:
                r.fase = 0
                continue
            paso = dt / Rotulo.DUR[k]
            r.fase = min(1, r.fase + paso) if r.visible else max(0, r.fase - paso)
            if r.fase <= 0:
                continue
            a = suave(r.fase)
            g = self.cfg.d["graficas"][self.clave]
            c = r.capa
            if k == "nombre":
                base = H - (250 if self.vertical else 120) * s - (64 * s * suave(self.r["cintillo"].fase))
                c.pintar(Y, UV, (40 if self.vertical else 90) * s - (1 - a) * 40 * s, base - c.h, min(1, r.fase * 1.6), c.w * a)
            elif k == "logo":
                m = (30 if self.vertical else 56) * s
                p = g[k]["posicion"]
                x = m if p == "izquierda" else (W - c.w) / 2 if p == "centro" else W - m - c.w
                y = (120 if self.vertical else 48) * s
                c.pintar(Y, UV, x, y, a)
            elif k == "marcador":
                y = (50 if self.vertical else 48) * s
                x = (W - c.w) / 2 if self.vertical or g["logo"]["posicion"] == "izquierda" else 56 * s
                c.pintar(Y, UV, x, y - (1 - a) * (y + c.h), 1)
            else:
                ty, tuv, largo, h, px = c
                y0 = int(H - h * a) // 2 * 2
                alto = H - y0
                d = int(round(t * 30 / SEG)) * px % largo
                Y[y0:H] = ty[:alto, d:d + W]
                UV[y0 // 2:H // 2] = tuv[:alto // 2, d // 2:(d + W) // 2]
                if r.extra:
                    r.extra.pintar(Y, UV, 0, y0)


def fondo(cfg, W, H, pausa):
    """Fondo de las escenas; en pausa lleva el texto y el logo del usuario."""
    d = cfg.d["pausa"]
    base = np.array(rgb(d["fondo"]), np.float32)
    luz = np.linspace(1.25, .7, H)[:, None, None]
    im = Image.fromarray(np.clip(base * luz + np.zeros((H, W, 3), np.float32), 0, 255).astype(np.uint8))
    if pausa:
        dr = ImageDraw.Draw(im)
        texto = d["texto"].strip()
        y = H / 2
        clave = "v" if H > W else "h"
        logo = cfg.d["graficas"][clave]["logo"]["archivo"]
        if logo and os.path.exists(cfg.ruta(os.path.basename(logo))):
            l = Image.open(cfg.ruta(os.path.basename(logo))).convert("RGBA")
            l.thumbnail((int(W * .5), int(H * .28)), Image.LANCZOS)
            im.paste(l, ((W - l.width) // 2, int(H * .46 - l.height)), l)
            y = H * .6
        if texto:
            tam = min(W, H) * .1
            f = fuente(tam)
            while f.size > 12 and max(f.getlength(l) for l in texto.splitlines()) > W * .88:
                f = fuente(f.size * .94)
            dr.multiline_text((W / 2, y), texto, rgb(d["color"]), f, anchor="mm", align="center")
    return nv12(im)
