"""Edición "La poderosa Colombia": las escenas, rótulos y tarjetas de la Línea Orquídea, dibujados por el motor.

Las medidas vienen de la página original (1920x1080). La vertical (1080x1920) es una adaptación propia.
Los textos y opciones usan los mismos nombres cortos del paquete original (ver ESTADO).
"""
import functools
import logging
import math
import os
import queue
import re
import threading
import time
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import cortinilla
from .escenas import CAJAS, ENTRADAS, TARJETAS
from .graficas import Capa, Graficas, nv12, rgb
from .gst import MS, SEG

log = logging.getLogger("poderoso")
AQUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ediciones", "colombia")
VERDE, CREMA, ORO, BARRO = "#0d3330", "#fef8ee", "#e3b04b", "#b9561f"

ESTADO = {
    "be": "En vivo", "bt": "Transmisión Especial", "bq": "@carlosgfajardo",
    "cn": "Nombre de la persona", "cm": "Aquí va el comentario o la pregunta",
    "p1n": "Carlos G. Fajardo", "p1c": "Anfitrión · @carlosgfajardo", "p2n": "Lucia Guiterrez", "p2c": "Invitado · @luciotaguititi",
    "p3n": "Camilo Sanchez", "p3c": "Invitado · @elflacopolitico", "p4n": "Ruben Garcia", "p4c": "Invitado · @themarmerto",
    "p5n": "Gustavo Petro", "p5c": "Invitado · @gustavopetro", "p6n": "El Flaco", "p6c": "Invitado · @desnutridoizquierdo",
    "p7n": "", "p7c": "", "p8n": "", "p8c": "",
    "l1p": "Síguenos en", "l1g": "YouTube", "l1i": "1", "l2p": "Afíliate en", "l2g": "carlosgfajardo.com", "l2i": "2",
    "l3p": "Síguenos en", "l3g": "@carlosgfajardo", "l3i": "3", "l4p": "Hazte delegado en", "l4g": "delegados.carlosgfajardo.com", "l4i": "4",
    "l5p": "", "l5g": "", "l5i": "0", "l6p": "", "l6g": "", "l6i": "0",
    "est": "verde", "tam": "2", "flo": "1", "seg": "0", "sal": "1",            # rótulos: color, tamaño, flor, salida sola
    "mos": "1", "mot": "2", "mof": "1", "viv": "0", "hora": "0", "ciu": "Bogotá",
    "chat": "0", "ej": "0", "vid": "",                                         # chat en la esquina, ejemplo, video de YouTube
    "temas": "", "tema": "0", "von": "0", "preg": "", "ops": "", "pct": "", "son": "0", "qr": "0", "qrl": "", "qrt": "",
    "nt": "", "ntl": "Noticias", "ntv": "0", "ntm": "1", "nombres": "",
    "rot": "", "rfin": "0", "cuenta": "0", "te": "0", "tf": "0", "tq": "0", "tt": "120000", "tn": "", "tp": "1",
    "mov": "0",                                                                # fondo en movimiento en las escenas con marco
    "c1": "Ya", "c2": "comienza", "c3": "Hoy · 7:00 p. m.", "c4": "En vivo con Carlos G. Fajardo",
    "v1": "Ya", "v2": "volvemos", "v3": "Quédate con nosotros", "v4": "En vivo con Carlos G. Fajardo",
    "g1": "Gracias por", "g2": "acompañarnos", "g3": "Síguenos en @carlosgfajardo",
}
LIBRES = {k for k in ESTADO if k not in ("rot", "rfin", "cuenta", "te", "tf", "tq", "tt", "tn", "tp")}
VIVOS = ("von", "qr", "son", "tema", "cuenta", "te", "tf", "tq", "tn", "tp", "rot", "rfin", "ntv", "ej")


def lineas(t, n=99):
    return [x.strip() for x in str(t).split("\n") if x.strip()][:n]


def ms():
    return int(time.time() * 1000)


def bogota():
    """Hora de Colombia (UTC-5 todo el año), aunque el equipo tenga otra zona."""
    return time.gmtime(time.time() - 5 * 3600)


# ============================================================ órdenes
def cambiar(X, q):
    """Aplica una orden al estado. Devuelve el texto del error, o None."""
    a, ya = q.get("a"), ms()
    if a == "x":
        for k, v in q.items():
            if k != "a" and (k not in LIBRES or not isinstance(v, str) or len(v) > (1100 if k == "nt" else 700)):
                return "Ese texto no es válido o es muy largo"
        X.update({k: v.replace("\r", "") for k, v in q.items() if k != "a"})
        # Una sola tarjeta a la vez
        for k in ("von", "son", "qr"):
            if q.get(k, "0") != "0":
                X.update({o: "0" for o in ("von", "son", "qr") if o != k})
    elif a == "rot":
        v = str(q.get("v", ""))
        if not re.fullmatch(r"(p[1-8]|l[1-6]|b|c)?", v):
            return "Rótulo desconocido"
        X["rot"] = v
        X["rfin"] = str(ya + int(X["seg"]) * 1000) if v and X["seg"].isdigit() and int(X["seg"]) else "0"
    elif a == "com":
        m = " ".join(str(q.get("m", "")).split())
        if not m:
            return "El comentario está vacío"
        X.update(cn=str(q.get("n", ""))[:40], cm=m[:128] + "…" if len(m) > 130 else m, rot="c", rfin="0")
    elif a == "limpia":
        X.update(rot="", von="0", son="0", qr="0", ntv="0", chat="0", tp="0")
    elif a == "quitar":
        if X["rot"]:
            X["rot"] = ""
        else:
            X.update(von="0", son="0", qr="0")
    elif a == "cuenta":
        h = re.fullmatch(r"(\d{1,2}):(\d\d)", str(q.get("h", "")))
        if h:
            n = bogota()
            f = (int(h[1]) % 24 * 3600 + int(h[2]) % 60 * 60) - (n.tm_hour * 3600 + n.tm_min * 60 + n.tm_sec)
            X["cuenta"] = str(ya + (f if f > 0 else f + 86400) * 1000)
        else:
            s = q.get("s")
            if type(s) is not int or not 0 <= s <= 86400:
                return "Tiempo no válido"
            X["cuenta"] = str(ya + s * 1000) if s else "0"
    elif a == "turno":
        o, te, tf, tq = q.get("op"), X["te"], int(X["tf"] or 0), int(X["tq"] or 0)
        if o == "ini":
            s = q.get("s")
            if type(s) is not int or not 1 <= s <= 7200:
                return "Tiempo no válido"
            X.update(tn=str(q.get("n", X["tn"]))[:40], te="1", tt=str(s * 1000), tf=str(ya + s * 1000), tp="1")
        elif o == "pausa" and te == "1":
            X.update(te="2", tq=str(tf - ya))
        elif o == "sigue" and te == "2":
            X.update(te="1", tf=str(ya + tq))
        elif o == "mas" and te == "1":
            X["tf"] = str(max(tf, ya) + 30000)
        elif o == "mas" and te == "2":
            X["tq"] = str(max(tq, 0) + 30000)
        elif o == "ver":
            X["tp"] = "0" if q.get("v") == "0" else "1"
        elif o == "fin":
            X.update(te="0", tn="")
    else:
        return "Orden desconocida"
    return None


# ============================================================ dibujo
@functools.lru_cache(200)
def tipo(letra, tam):
    f = {"AF": "AbrilFatface-Regular", "RHD": "RedHatDisplay-Bold"}[letra]
    return ImageFont.truetype(os.path.join(AQUI, f + ".ttf"), tam, layout_engine=ImageFont.Layout.BASIC)


def _tiene(c):
    f = tipo("RHD", 20)
    return c.isspace() or f.getmask(c).getbbox() != f.getmask("\uffff").getbbox() or c in "□"


def limpio(t):
    """Sin emojis ni signos que la tipografía no tiene (saldrían como cuadros)."""
    t = unicodedata.normalize("NFC", str(t))
    return " ".join("".join(c for c in t if unicodedata.category(c) not in ("So", "Cs", "Co", "Cn", "Cf", "Sk") and _tiene(c)).split())


@functools.lru_cache(32)
def _recurso(nombre):
    return Image.open(os.path.join(AQUI, nombre)).convert("RGBA")


@functools.lru_cache(64)
def recurso(nombre, w, h):
    return _recurso(nombre).resize((max(1, round(w)), max(1, round(h))), Image.LANCZOS)


def renglones(t, f, ancho, equilibrar=False):
    ancho *= 1.025  # Pillow no junta los pares de letras como el navegador: sale un poco más ancho
    def partir(a):
        r = [""]
        for p in t.split():
            while f.getlength(p) > a and len(p) > 1:      # palabra más larga que el renglón
                n = max(1, next((i for i in range(len(p), 0, -1) if f.getlength(p[:i]) <= a), 1))
                r += [p[:n], ""] if not r[-1] else [p[:n], ""]
                p = p[n:]
            c = (r[-1] + " " + p).strip()
            if f.getlength(c) <= a:
                r[-1] = c
            else:
                r.append(p)
        return [x for x in r if x]
    r = partir(ancho)
    if equilibrar and len(r) > 1:
        a, b = ancho * .3, ancho
        while b - a > 4:
            m = (a + b) / 2
            a, b = (a, m) if len(partir(m)) <= len(r) and max(f.getlength(x) for x in partir(m)) <= m else (m, b)
        r = partir(b)
    return r


class Lienzo:
    """Imagen RGBA que se dibuja en píxeles del diseño y sale a la escala pedida."""

    def __init__(self, w, h, e, margen=0):
        self.e, self.m = e, margen
        self.im = Image.new("RGBA", (math.ceil((w + 2 * margen) * e), math.ceil((h + 2 * margen) * e)))
        self.d = ImageDraw.Draw(self.im)

    def caja(self, x, y, w, h, r, color, linea=None, sombra=0, esquinas=None, adentro=(6, 8.5), op=.36, sy=8, sg=13):
        e, S = self.e, 3
        W, H = self.im.size

        def mascara(g, rad):
            m = Image.new("L", (W * S, H * S))
            c = [(x + self.m + g) * e * S, (y + self.m + g) * e * S, (x + self.m + w - g) * e * S - 1, (y + self.m + h - g) * e * S - 1]
            ImageDraw.Draw(m).rounded_rectangle(c, max(0, rad - g) * e * S, fill=255, corners=esquinas)
            return m.resize((W, H), Image.BOX)
        m = mascara(0, r)
        if sombra:
            s = Image.new("L", (W, H))
            s.paste(m, (0, round(sy * e)))
            s = s.filter(ImageFilter.GaussianBlur(sg * e)).point(lambda v: int(v * op))
            self.im.alpha_composite(Image.merge("RGBA", [Image.new("L", (W, H))] * 3 + [s]))
        for g, c in ((0, color),) + (((adentro[0], linea), (adentro[1], color)) if linea else ()):
            mm = m if g == 0 else mascara(g, r)
            capa = Image.new("RGBA", (W, H), rgb(c) + (0,))
            capa.putalpha(mm)
            self.im.alpha_composite(capa)
        self.d = ImageDraw.Draw(self.im)

    def texto(self, x, y, alto, t, letra, tam, color, ancla="l", ancho=None):
        """Un renglón de altura `alto`, centrado como lo hace el navegador."""
        f = tipo(letra, max(6, round(tam * self.e, 1)))
        # A tamaños pequeños el avance de las letras se redondea: se ajusta para medir lo mismo que en el diseño
        real, debe = f.getlength(t), ancho_de(t, letra, tam) * self.e
        if real > debe * 1.004:
            f = tipo(letra, max(6, math.floor(f.size * debe / real * 10) / 10))
        a, b = f.getmetrics()
        base = (y + self.m) * self.e + (alto * self.e - (a + b)) / 2 + a
        self.d.text(((x + self.m) * self.e, base), t, rgb(color) + (255,), f, anchor=ancla + "s")
        return f.getlength(t) / self.e

    def pegar(self, im, x, y):
        self.im.alpha_composite(im, (max(0, round((x + self.m) * self.e)), max(0, round((y + self.m) * self.e))))

    def disco(self, x, y, d, color):
        S, e = 4, self.e
        n = max(2, round(d * e))
        m = Image.new("L", (n * S, n * S))
        ImageDraw.Draw(m).ellipse((0, 0, n * S - 1, n * S - 1), fill=255)
        c = Image.new("RGBA", (n, n), rgb(color) + (0,))
        c.putalpha(m.resize((n, n), Image.BOX))
        self.pegar(c, x, y)


def ancho_de(t, letra, tam):
    return tipo(letra, tam).getlength(t)


def _bezier(x1, y1, x2, y2, n=256):
    s = np.linspace(0, 1, 2000)
    c = lambda a, b: 3 * (1 - s) ** 2 * s * a + 3 * (1 - s) * s ** 2 * b + s ** 3
    return np.interp(np.linspace(0, 1, n + 1), c(x1, x2), c(y1, y2))


_CURVA = _bezier(.2, .8, .2, 1)


def curva(v):
    return float(_CURVA[int(max(0.0, min(1.0, v)) * 256)])


class Sub:
    """Una parte de una pieza, con su propia entrada."""
    __slots__ = ("capa", "x", "y", "ret", "dx", "dy", "dur", "peso", "corte", "nace")

    def __init__(self, capa, x, y, ret=None, dx=0, dy=0, dur=.45, peso=None, corte=None, nace=None):
        self.capa, self.x, self.y, self.ret, self.dx, self.dy, self.dur = capa, x, y, ret, dx, dy, dur
        self.peso, self.corte, self.nace = peso, corte, nace


class Pieza:
    """Algo que aparece y se va suave: (entrada en segundos, salida en segundos, desplazamiento)."""

    def __init__(self, dx=0, dy=0, entra=.55, sale=.28, reentra=False):
        self.dx, self.dy, self.entra, self.sale, self.reentra = dx, dy, entra, sale, reentra
        self.subs, self.firma, self.pedida, self.lista = [], None, None, None
        self.t0 = self.t1 = None        # inicio de la entrada y de la salida
        self.espera = 0
        self.mov = (dx, dy)

    def puesta(self):
        return self.t0 is not None


class Colombia(Graficas):
    """Reemplaza a Graficas en esta edición. Cada formato tiene la suya."""

    def __init__(self, clave, W, H, cfg, motor):
        super().__init__(clave, W, H, cfg)
        self.motor = motor
        self.v = self.vertical
        self.e = W / (1080 if self.v else 1920)
        self.X = cfg.d["co"]
        self.lugar, self.zona, self.escena = "nada", "no", None
        self.cambio = None
        P = Pieza
        self.p = {"chat": P(entra=.45), "cin": P(dy=32), "viv": P(dy=-22), "mos": P(), "ave": P(dy=14, entra=.6, sale=.5),
                  "rot": P(dy=32, entra=.5, sale=.5, reentra=True), "temas": P(-48), "son": P(-48), "qr": P(-48),
                  "cue": P(dy=32), "tur": P(dy=-22), "hor": P(dy=-22)}
        self.marcos = {}
        self.firma_marcos = {}
        self.cola = queue.Queue()
        self.cort = cortinilla.cargar(AQUI, W, H)
        self.valores = [0.0] * 4
        self.sondeo_t = None
        self.tema = (0, 0, -9)          # anterior, actual, cuándo cambió
        self.mensajes = {}
        self.cifras = {}
        threading.Thread(target=self._obrero, daemon=True, name="dibujo_" + clave).start()

    # ---------------------------------------------------- marcos y tarjetas de escena
    def actualizar(self):
        for t in ("marcos", "chat", *TARJETAS):
            X = self.X
            f = repr([X[k] for k in {"marcos": ("be", "bt", "bq"), "chat": ("be", "bt"), "comienza": ("c1", "c2", "c3", "c4"),
                                     "volvemos": ("v1", "v2", "v3", "v4"), "gracias": ("g1", "g2", "g3")}[t]])
            if self.firma_marcos.get(t) != f:
                self.firma_marcos[t] = f
                try:
                    im = self.dibujar_marco(t)
                    self.marcos[t] = (Capa(im), im)
                except Exception:
                    log.exception("Marco %s", t)

    def _tarjeta_v(self):
        L = Lienzo(1080, 1920, 1)
        o = _recurso("tarjeta.png")
        L.caja(60, 300, 960, 1420, 70, CREMA, ORO, 1, adentro=(22, 25))
        ave = o.crop((112, 130, 880, 930)).resize((614, 640), Image.LANCZOS)
        L.pegar(ave, 170, 350)
        L.pegar(o.crop((1470, 0, 1824, 310)).crop((0, 0, 354, 310)), 1470 - 1684 + 1020, 200)
        L.pegar(o.crop((1215, 712, 1824, 1080)), 1215 - 1684 + 1020, 712 - 978 + 1720)
        L.pegar(o.crop((935, 590, 1190, 620)), 135, 1300)
        return L.im

    def dibujar_marco(self, t):
        X, v = self.X, self.v
        L = Lienzo(1080 if v else 1920, 1920 if v else 1080, 1)

        def fijo(x, y, txt, letra, tam, color, ancho):
            txt = limpio(txt)
            w = ancho_de(txt, letra, tam)
            if w > ancho:
                tam *= ancho / w
            f = tipo(letra, tam)
            L.d.text((x, y - f.getbbox("Á|")[1]), txt, rgb(color) + (255,), f)
        if t in TARJETAS:
            if v:
                L.im = self._tarjeta_v()
            else:
                L.pegar(_recurso("tarjeta-gracias.png" if t == "gracias" else "tarjeta.png"), 96, 0)
            L.d = ImageDraw.Draw(L.im)
            if t == "gracias":
                f = [(1030, 300, "g1", "AF", 96, VERDE, 706), (1030, 404, "g2", "AF", 96, VERDE, 706), (1036, 609, "g3", "RHD", 38, BARRO, 696)]
                fv = [(140, 1040, "g1", "AF", 112, VERDE, 800), (140, 1160, "g2", "AF", 112, VERDE, 800), (140, 1350, "g3", "RHD", 44, BARRO, 800)]
            else:
                k = "cv"[t == "volvemos"]
                f = [(1030, 255, k + "1", "AF", 150, VERDE, 706), (1030, 397, k + "2", "AF", 150, VERDE, 706),
                     (1036, 639, k + "3", "RHD", 46, VERDE, 696), (1037, 705, k + "4", "RHD", 36, BARRO, 696)]
                fv = [(140, 1005, k + "1", "AF", 140, VERDE, 800), (140, 1140, k + "2", "AF", 140, VERDE, 800),
                      (140, 1350, k + "3", "RHD", 50, VERDE, 800), (140, 1420, k + "4", "RHD", 38, BARRO, 800)]
            for x, y, c, letra, tam, color, an in (fv if v else f):
                fijo(x, y, X[c], letra, tam, color, an)
        elif v:
            cajas = CAJAS[t, True]
            for x, y, w, h in cajas:
                L.caja(x - 14, y - 14, w + 28, h + 28, 50, VERDE, None, 1)
            m = Image.new("L", (1080, 1920), 255)
            oro = Image.new("L", (1080, 1920), 0)
            for x, y, w, h in cajas:
                ImageDraw.Draw(oro).rounded_rectangle((x - 5, y - 5, x + w + 4, y + h + 4), 38, fill=255)
                ImageDraw.Draw(m).rounded_rectangle((x, y, x + w - 1, y + h - 1), 34, fill=0)
            capa = Image.new("RGBA", (1080, 1920), rgb(ORO) + (0,))
            capa.putalpha(oro)
            L.im.alpha_composite(capa)
            a = np.minimum(np.asarray(L.im.getchannel("A")), np.asarray(m))
            L.im.putalpha(Image.fromarray(a))
            y0 = 108 if t == "marcos" else 713
            L.caja(40, y0, 1000, 158, 40, VERDE, ORO, 1, adentro=(6, 8.5))
            L.pegar(recurso("redondo-0.png", 124, 124), 896, y0 + 17)
            fijo(80, y0 + 20, X["be"], "RHD", 29, ORO, 500)
            fijo(78, y0 + 56, X["bt"], "AF", 64, CREMA, 790)
            if t == "chat":
                L.caja(40, 905, 1000, 880, 40, VERDE, None, 1)
                L.texto(80, 925, 50, "Chat en vivo", "RHD", 34, ORO)
                L.texto(80, 1725, 40, "Escribe tu pregunta en YouTube", "RHD", 28, CREMA)
        else:
            L.im = _recurso("marco-dos-camaras.png" if t == "marcos" else "marco-camara-chat.png").copy()
            L.d = ImageDraw.Draw(L.im)
            y0 = 0 if t == "marcos" else 804
            fijo(92, 69 + y0, X["be"], "RHD", 27, ORO, 596)
            fijo(90, 99 + y0, X["bt"], "AF", 57, CREMA, 1046 if t == "marcos" else 1266)
            if t == "marcos":
                fijo(1487, 101, X["bq"], "RHD", 30, ORO, 245)
        return L.im if L.im.size == (self.W, self.H) else L.im.resize((self.W, self.H), Image.LANCZOS)

    # ---------------------------------------------------- qué debe verse
    @staticmethod
    def lugar_de(t):
        return "nada" if t in ENTRADAS or t == "pausa" else "tarjeta" if t in TARJETAS else "dos" if t == "marcos" else "chat" if t == "chat" else "solo"

    def zona_de(self, lugar):
        X = self.X
        if lugar == "solo":
            return "R" if X["qr"] == "1" and X["chat"] != "1" and not self.v else "A"
        if lugar == "dos":
            return "no" if X["chat"] == "1" or X["rot"] == "c" else "D"
        return {"chat": "K", "tarjeta": "T"}.get(lugar, "no")

    def deseos(self):
        """{pieza: firma o None}. Cambiar la firma vuelve a dibujar esa pieza."""
        X, l, z = self.X, self.lugar, self.zona
        cam, solo = l in ("solo", "dos", "chat"), l == "solo"
        c, ya = z in "ADK", ms()
        fin = int(X["cuenta"] or 0)
        hay = fin > 0 and self.escena in ("comienza", "volvemos") and ya < fin + 90000
        T, O = lineas(X["temas"], 6), lineas(X["ops"], 4)
        d = {"cin": cam and X["ntv"] == "1" and lineas(X["nt"], 8) and (X["nt"], X["ntl"], X["ntm"]),
             "viv": solo and X["viv"] == "1" and ("viv",), "mos": solo and X["mos"] != "0" and (X["mot"], X["mof"]),
             "temas": c and X["von"] == "1" and T and (z, X["temas"], X["tam"], self._desde(T)),
             "son": c and X["son"] in ("1", "2") and O and (z, X["preg"], X["ops"], X["tam"], X["son"]),
             "qr": z != "no" and X["qr"] == "1" and X["qrl"].strip() and not (z == "T" and hay) and (z, self.escena == "gracias", X["qrl"], X["qrt"]),
             "cue": hay and (self.escena, fin > ya), "hor": cam and X["hora"] == "1" and (l, X["viv"], X["ciu"], self._hora()),
             "chat": (l == "chat" or solo and X["chat"] == "1") and ((l, self.v and l == "chat" and self._hay_tarjeta()) + tuple(m["id"] for m in self.motor.chat.ultimos(4)))}
        if X["te"] != "0" and X["tp"] != "0" and cam:
            q = self._quedan()
            d["tur"] = (l, X["tn"], "ya" if q == 0 else "poco" if q <= 30 else "")
        if X["rot"] and cam:
            r = X["rot"]
            d["rot"] = (r, l, X["est"], X["flo"], X["tam"]) + ((X[r + "n"], X[r + "c"]) if r[0] == "p" else
                                                              (X[r + "p"], X[r + "g"], X[r + "i"]) if r[0] == "l" else
                                                              (X["be"], X["bt"]) if r == "b" else (X["cn"], X["cm"]))
        d["ave"] = l == "chat" and not self.v and not any(d.get(k) for k in ("temas", "son", "qr")) and ("ave",)
        return {k: (d.get(k) or None) for k in self.p}

    def _hay_tarjeta(self):
        X = self.X
        return X["von"] == "1" or X["son"] != "0" or X["qr"] == "1"

    def _desde(self, T):
        """En el recuadro del chat solo caben cuatro temas."""
        a = min(int(self.X["tema"] or 0), len(T) - 1)
        return max(0, min(a - 1, len(T) - 4)) if self.zona == "K" else 0

    def _quedan(self):
        X = self.X
        return max(0, math.ceil((int(X["tq"] or 0) if X["te"] == "2" else int(X["tf"] or 0) - ms()) / 1000))

    def _hora(self):
        t = bogota()
        return f"{(t.tm_hour + 11) % 12 + 1}:{t.tm_min:02d} {'a' if t.tm_hour < 12 else 'p'}. m."

    # ---------------------------------------------------- hilo que dibuja
    def _obrero(self):
        while True:
            k, firma, zona, lugar = self.cola.get()
            try:
                subs = getattr(self, "_" + k)(zona, lugar)
            except Exception:
                log.exception("Pieza %s", k)
                subs = []
            self.p[k].lista = (firma, subs)

    def _sub(self, L, x, y, **k):
        """x, y en píxeles del diseño; descuenta el margen de la sombra."""
        return Sub(Capa(L.im), (x - L.m) * self.e, (y - L.m) * self.e, **k)

    def _suelto(self, w, h, dibujar, x, y, **k):
        L = Lienzo(w, h, self.e)
        dibujar(L)
        return self._sub(L, x, y, **k)

    @property
    def ancho(self):
        return 1080 if self.v else 1920

    @property
    def alto(self):
        return 1920 if self.v else 1080

    def _viv(self, z, l):
        w = 56 + 14 + 18 + ancho_de("EN VIVO", "RHD", 32) - 8
        L = Lienzo(w, 60, self.e)
        L.caja(0, 0, w, 60, 20, "#d3262b")
        L.disco(24, 21, 18, "#ffffff")
        L.texto(56, 0, 60, "EN VIVO", "RHD", 32, "#ffffff")
        return [self._sub(L, *((40, 140) if self.v else (100, 60)))]

    def _mos(self, z, l):
        m = {"1": 104, "3": 164}.get(self.X["mot"], 132)
        L = Lienzo(m, m, self.e, 12)
        im = recurso("mosca-blanca.png" if self.X["mof"] == "2" else "mosca.png", m * self.e, m * self.e)
        s = Image.new("RGBA", L.im.size)
        s.paste((0, 0, 0, 255), (round(12 * self.e), round(14 * self.e)), im.getchannel("A").point(lambda v: int(v * (.7 if self.X["mof"] == "2" else .4))))
        L.im.alpha_composite(s.filter(ImageFilter.GaussianBlur((1.5 if self.X["mof"] == "2" else 2.5) * self.e)))
        L.pegar(im, 0, 0)
        return [self._sub(L, self.ancho - (40 if self.v else 60) - m, 120 if self.v else 46)]

    def _ave(self, z, l):
        L = Lienzo(448, 350, self.e, 44)
        L.caja(0, 0, 448, 350, 36, CREMA, None, 1, op=.3)
        L.pegar(recurso("ave.png", 304 * self.e, 302 * self.e), 72, 24)
        return [self._sub(L, 1424, 56)]

    def _hor(self, z, l):
        ciu, hora = limpio(self.X["ciu"]) or "Bogotá", self._hora()
        a, b = ancho_de(ciu, "RHD", 27), ancho_de(hora, "RHD", 27)
        pad = 0 if l == "dos" and not self.v else 26
        w = 2 * pad + a + 12 + 7 + 12 + b
        L = Lienzo(w, 60, self.e, 44)
        if pad:
            L.caja(0, 0, w, 60, 18, VERDE, ORO, 1)
        L.texto(pad, 0, 60, ciu, "RHD", 27, CREMA)
        L.disco(pad + a + 12, 26.5, 7, ORO)
        L.texto(pad + a + 31, 0, 60, hora, "RHD", 27, CREMA)
        viv = l == "solo" and self.X["viv"] == "1"
        if self.v:
            x, y = {"dos": (40, 36), "chat": (40, 36)}.get(l, (274 if viv else 40, 140))
        else:
            x, y = {"dos": (1920 - 469 - w, 94), "chat": (100, 108)}.get(l, (334 if viv else 100, 60))
        return [self._sub(L, x, y)]

    # ---- rótulos
    def _rot(self, z, l):
        X = self.X
        r = X["rot"]
        if not r:
            return []
        fondo, nombre, detalle, linea = {"crema": (CREMA, VERDE, BARRO, ORO), "dorado": (ORO, VERDE, VERDE, VERDE),
                                         "terracota": ("#a94b18", CREMA, CREMA, CREMA)}.get(X["est"], (VERDE, CREMA, ORO, ORO))
        flor = X["flo"] != "0"
        t = {"1": .85, "3": 1.2}.get(X["tam"], 1)
        k = .8 * min(t, 1) if l == "chat" else min(t, 1) if r == "c" or l == "dos" else t
        if r[0] == "p":
            alto, x0, y0, h, g, d = 180, 60, 10, 160, X[r + "n"], X[r + "c"]
            tg, td, izq, der, icono = 70, 33, 150, 134 if flor else 48, ("redondo-0.png", 180)
        elif r[0] == "l":
            alto, x0, y0, h, g, d = 150, 60, 14, 122, X[r + "g"], X[r + "p"]
            tg, td, izq, der, icono, flor = 46, 26, 113, 46, (f"redondo-{X[r + 'i'] if X[r + 'i'] in '01234' else 0}.png", 150), False
        elif r == "b":
            alto, x0, y0, h, g, d = 142, 0, 0, 142, X["bt"], X["be"]
            tg, td, izq, der, icono = 54, 26, 42, 128 if flor else 48, None
        else:
            return self._comentario(k, l)
        g, d = limpio(g), limpio(d)
        tope = 700 if r[0] == "l" else 660
        wg, wd = ancho_de(g, "AF", tg), ancho_de(d, "RHD", td)
        if wg > tope:
            tg, wg = tg * tope / wg, tope
        if wd > tope:
            td, wd = td * tope / wd, tope
        w = izq + max(wg, wd) + der
        if r[0] != "l":
            w = max(480, w)
        total = x0 + w + (90 if flor else 0)
        if self.v:
            k = min(k * 1.1, 1000 / total)
        e = self.e * k
        L = Lienzo(total, alto + 90, e, 44)
        L.caja(x0, 90 + y0, w, h, 36, fondo, linea, 1, adentro=(5, 7.5), op=.3)
        X0, Y0 = x0 + izq, 90 + y0
        if r[0] == "p":
            if d:
                L.texto(X0, Y0 + 14, 84, g, "AF", tg, nombre)
                L.texto(X0, Y0 + 98, 40, d, "RHD", td, detalle)
            else:
                L.texto(X0, Y0 + 14, 128, g, "AF", tg, nombre)
        else:
            a, b = (15, 58) if r[0] == "l" else (16, 72)
            L.texto(X0, Y0 + a, 34, d, "RHD", td, detalle)
            L.texto(X0, Y0 + a + 34, b, g, "AF", tg, nombre)
        if flor:
            L.pegar(recurso("flor.png", 200 * e, 170 * e), x0 + w + 90 - 200, Y0 - 74)
        if icono:
            L.pegar(recurso(icono[0], icono[1] * e, icono[1] * e), 0, 90)
        return [self._pie(L, alto + 90, k, l)]

    def _pie(self, L, alto, k, l):
        """Rótulo apoyado abajo a la izquierda."""
        x, y = (40, 330 if l == "solo" else 60) if self.v else (100, 302 if l == "chat" else 100)
        return Sub(Capa(L.im), (x - L.m * k) * self.e, (self.alto - y - (alto + L.m) * k) * self.e)

    def _comentario(self, k, l):
        n, m = limpio(self.X["cn"]), limpio(self.X["cm"])
        w = 1000 if self.v else 1200
        if self.v:
            k = 1
        t = 32 if len(m) > 95 else 38
        R = renglones(m, tipo("RHD", t), w - 220)[:5]
        h = max(176, 24 + 36 + 46 * len(R) + 28)
        L = Lienzo(w, h, self.e * k, 44)
        L.caja(0, 0, w, h, 36, CREMA, ORO, 1, adentro=(5, 7.5), op=.3)
        L.disco(32, 32, 112, VERDE)
        L.texto(88, 32, 108, "?", "AF", 72, ORO, "m")
        L.texto(172, 24, 36, n, "RHD", 27, BARRO)
        for i, x in enumerate(R):
            L.texto(172, 60 + 46 * i, 46, x, "RHD", t, VERDE)
        return [self._pie(L, h, k, l)]

    # ---- tarjetas
    def _sitio(self, z, h):
        """Esquina superior izquierda y ancho de una tarjeta de altura h."""
        if self.v:
            return 60 if self.lugar == "chat" else 190, 1920 - (580 if self.lugar == "solo" else 80) - h, 700
        if z == "D":
            return 976, 764, 896
        if z == "K":
            return 1424, 56, 448
        return 100, 1080 - (390 if self.X["tam"] == "3" else 354) - h, 700

    def _temas(self, z, l):
        z = "A" if self.v else z
        T = [limpio(t) for t in lineas(self.X["temas"], 6)]
        largo = len(T) > 4 or any(len(t) > 32 for t in T)
        px, py, te, le, mt, gap, tam, lh, minimo, gn, gg, pi, pd = {
            "A": (36, 32, 26, 32, 14, 8, 27 if largo else 32, 1.12, 58 if largo else 64, 38, 12, 14, 18),
            "D": (32, 26, 26, 32, 14, 8, 22 if largo else 26, 1.08 if largo else 1.12, 0, 32, 10, 10, 14),
            "K": (28, 26, 21, 26, 10, 6, 23, 1.1, 60, 28, 10, 8, 12)}[z]
        ini = self._desde(T) if z == "K" else 0
        filas = list(range(ini, min(len(T), ini + 4))) if z == "K" else list(range(len(T)))
        W = 896 if z == "D" else 448 if z == "K" else 700
        f = max(2, -(-len(T) // 2)) if z == "D" else 0
        cols = -(-len(T) // f) if f else 1
        an = (W - 2 * px - 16 * (cols - 1)) / cols
        fu, R, altos = tipo("RHD", tam), {}, {}
        for i in filas:
            R[i] = renglones(T[i], fu, an - pi - gn - gg - pd) or [""]
            altos[i] = (170 - 8 * (f - 1)) / f if z == "D" else max(minimo, len(R[i]) * tam * lh + (12 if z == "A" else 0))
        y, pos = py + le + mt, {}
        for n, i in enumerate(filas):
            if z == "D":
                pos[i] = (px + (n // f) * (an + 16), py + le + mt + (n % f) * (altos[i] + 8))
            else:
                pos[i] = (px, y)
                y += altos[i] + gap
        h = {"D": 268, "K": 350}.get(z) or y - gap + 34
        x0, y0, _ = self._sitio(z, h)
        L = Lienzo(W, h, self.e, 44)
        L.caja(0, 0, W, h, 36 if z == "K" else 32, VERDE, ORO, 1)
        L.texto(px, py, le, "Hoy hablamos de", "RHD", te, ORO)
        S = [self._sub(L, x0, y0)]
        # El marcador dorado se desliza hasta el tema actual
        for i in filas:
            B = Lienzo(an, altos[i], self.e)
            B.caja(0, 0, an, altos[i], 16, ORO)
            s = self._sub(B, x0 + pos[i][0], y0 + pos[i][1], ret=.45, dur=.5)
            s.peso = ("mar", i)
            S.append(s)
        self.lugar_temas = {i: ((x0 + pos[i][0]) * self.e, (y0 + pos[i][1]) * self.e) for i in filas}
        for n, i in enumerate(filas):
            for modo, c, cn in (("", CREMA, ORO), ("es", VERDE, VERDE), ("ya", "#9fb8af", "#9fb8af")):
                B = Lienzo(an, altos[i], self.e)
                B.texto(pi + gn / 2, 0, altos[i], str(i + 1), "AF", 26 if z == "K" else 28 if z == "D" else 32, cn, "m")
                for j, x in enumerate(R[i]):
                    B.texto(pi + gn + gg, (altos[i] - len(R[i]) * tam * lh) / 2 + j * tam * lh, tam * lh, x, "RHD", tam, c)
                S.append(self._sub(B, x0 + pos[i][0], y0 + pos[i][1], ret=.14 + n * .07, dx=-22, peso=("tema", i, modo)))
        return S

    def _son(self, z, l):
        X = self.X
        z = "A" if self.v else z
        O, preg, res = [limpio(o) for o in lineas(X["ops"], 4)], limpio(X["preg"]), X["son"] == "2"
        largo, muchas = len(preg) > 52 or any(len(o) > 26 for o in O), len(O) > 2
        et = "Vota en el chat de YouTube" if not res else "Sondeo del chat, no encuesta" if z == "K" else "Esto respondió el chat"
        n = len(O)
        if z == "A":
            W, tp, to, tn, min_o, gap, rad, pi, pd = 700, 37 if largo else 42, 27 if largo else 31, 36 if largo else 40, 60 if largo else 68, 10, 16, 20, 20
            R = renglones(preg, tipo("AF", tp), W - 72, True)
            yo = 32 + 32 + 4 + len(R) * tp * 1.14 + 20
            h = yo + n * min_o + (n - 1) * gap + 16 + 26 + 34
            xo, wo, ho = 36, W - 72, min_o
        elif z == "D":
            W, h, tp, to, tn, gap, rad, pi, pd = 896, 268, 27 if largo else 33, 22 if muchas else 25, 28 if muchas else 32, 8, 13 if muchas else 16, 18, 18
            R = renglones(preg, tipo("AF", tp), 326, True)
            ho = (216 - 8 * (n - 1)) / n if muchas else 72
            xo, wo = 32 + 326 + 32, W - 64 - 358
            yo = 26 + (216 - n * ho - (n - 1) * gap) / 2
        else:
            W, h, tp, to, tn, gap, rad, pi, pd = 448, 350, 23 if largo else 30, 19 if muchas or largo else 23, 24 if muchas else 27, 6, 12, 14, 14
            R = renglones(preg, tipo("AF", tp), 392, True)
            arriba = 26 + 26 + 4 + len(R) * tp * 1.12 + 12
            ho = min(66, (324 - arriba - gap * (n - 1)) / n)
            xo, wo, yo = 28, 392, 324 - n * ho - (n - 1) * gap
        x0, y0, _ = self._sitio(z, h)
        L = Lienzo(W, h, self.e, 44)
        L.caja(0, 0, W, h, 36 if z == "K" else 32, VERDE, ORO, 1)
        px, py, te, le, lh = {"A": (36, 32, 26, 32, 1.14), "D": (32, 26, 22, 28, 1.12), "K": (28, 26, 21, 26, 1.12)}[z]
        L.texto(px, py, le, et, "RHD", te, ORO)
        for i, x in enumerate(R):
            L.texto(px, py + le + 4 + i * tp * lh, tp * lh, x, "AF", tp, CREMA)
        pie = "Sondeo del chat. No es una encuesta."
        if z == "A":
            L.texto(px, h - 34 - 26, 26, pie, "RHD", 22, "#c9d6d0")
        elif z == "D":
            for i, x in enumerate(renglones(pie, tipo("RHD", 20), 326)[::-1]):
                L.texto(px, 268 - 26 - 24 * (i + 1), 24, x, "RHD", 20, "#c9d6d0")
        S = [self._sub(L, x0, y0)]
        for i, o in enumerate(O):
            while ancho_de(o, "RHD", to) > wo - pi - pd - tn * 2.4 and len(o) > 3:
                o = o[:-2].rstrip() + "…"
            for modo, fondo, c in (("", "#1d4a45", CREMA), ("barra", "#4b7f74", CREMA), ("gana", ORO, VERDE)):
                B = Lienzo(wo, ho, self.e)
                B.caja(0, 0, wo, ho, rad, fondo)
                B.texto(pi, 0, ho, o, "RHD", to, c)
                S.append(self._sub(B, x0 + xo, y0 + yo + i * (ho + gap), ret=.2 + i * .08, dx=-22, peso=("op", i, modo)))
        self.sitio_op = [((x0 + xo + wo - pd) * self.e, (y0 + yo + i * (ho + gap)) * self.e, ho * self.e, wo * self.e, tn * self.e) for i in range(n)]
        return S

    def _qr(self, z, l):
        import segno
        X = self.X
        u = X["qrl"].strip()
        u = u if re.match(r"(?i)^[a-z][a-z0-9+.-]*:", u) else "https://" + u
        M = [list(f) for f in segno.make(u, error="m", micro=False).matrix]
        n = len(M)
        q = Image.new("RGB", (n + 4, n + 4), rgb(CREMA))
        for y, f in enumerate(M):
            for x, b in enumerate(f):
                if b:
                    q.putpixel((x + 2, y + 2), rgb(VERDE))
        c = re.sub(r"(?i)^https?://(www\.)?", "", u)
        c = re.sub(r"[?#].*$", "", c).rstrip("/")
        c = c.split("/")[0] if len(c) > 34 else c
        t = limpio(X["qrt"]) or "Síguenos"
        g = self.escena == "gracias"

        def codigo(L, x, y, lado):
            m = max(n + 4, round(lado * self.e))
            L.pegar(q.resize((m, m), Image.NEAREST).convert("RGBA"), x, y)
        if z == "T":
            lado, tt, tl = (184, 38, 19) if g else (156, 34, 19)
            if self.v:
                lado, tt, tl = 200, 44, 24
            hueco = (20 if g else 18) + lado
            W = 800 if self.v else 476 if g else 470
            R = renglones(t, tipo("AF", tt), W - hueco, True)
            C = renglones(c, tipo("RHD", tl), W - hueco)
            L = Lienzo(W, lado, self.e)
            codigo(L, 0, 0, lado)
            y = (lado - len(R) * tt * 1.08 - 6 - len(C) * tl * 1.2) / 2
            for x in R:
                L.texto(hueco, y, tt * 1.08, x, "AF", tt, VERDE)
                y += tt * 1.08
            for x in C:
                L.texto(hueco, y + 6, tl * 1.2, x, "RHD", tl, BARRO)
                y += tl * 1.2
            return [self._sub(L, *((140, 1480) if self.v else (1034, 724 if g else 786)))]
        if z == "D" and not self.v:
            L = Lienzo(896, 268, self.e, 44)
            L.caja(0, 0, 896, 268, 32, CREMA, ORO, 1)
            codigo(L, 30, 26, 216)
            R = renglones(t, tipo("AF", 58), 582, True)[:3]
            tt = 58 if len(R) < 3 else 46
            C = renglones(c, tipo("RHD", 29), 582)[:2]
            y = (268 - len(R) * tt * 1.08 - 10 - len(C) * 35) / 2
            for x in R:
                L.texto(274, y, tt * 1.08, x, "AF", tt, VERDE)
                y += tt * 1.08
            for x in C:
                L.texto(274, y + 10, 35, x, "RHD", 29, BARRO)
                y += 35
            return [self._sub(L, 976, 764)]
        if z == "K" and not self.v:
            R = renglones(t, tipo("AF", 32), 392, True)[:2]
            L = Lienzo(448, 350, self.e, 44)
            L.caja(0, 0, 448, 350, 36, CREMA, ORO, 1)
            lado = 240 if len(R) == 1 else 212
            y = (350 - lado - 8 - len(R) * 34.6) / 2
            codigo(L, (448 - lado) / 2, y, lado)
            for i, x in enumerate(R):
                L.texto(224, y + lado + 8 + i * 34.6, 34.6, x, "AF", 32, VERDE, "m")
            return [self._sub(L, 1424, 56)]
        R, C = renglones(t, tipo("AF", 34), 274, True), renglones(c, tipo("RHD", 18), 274)
        h = 30 + 270 + 14 + len(R) * 36.7 + 6 + len(C) * 21.6 + 28
        L = Lienzo(330, h, self.e, 44)
        L.caja(0, 0, 330, h, 32, CREMA, ORO, 1)
        codigo(L, 30, 30, 270)
        for i, x in enumerate(R):
            L.texto(165, 314 + i * 36.7, 36.7, x, "AF", 34, VERDE, "m")
        for i, x in enumerate(C):
            L.texto(165, 320 + len(R) * 36.7 + i * 21.6, 21.6, x, "RHD", 18, BARRO, "m")
        if self.v:
            return [self._sub(L, 660 if l == "chat" else 375, self._sitio("A", h)[1])]
        return [self._sub(L, 1920 - 430, 1080 - 100 - h) if z == "R" else self._sub(L, 100, 1080 - 354 - h)]

    # ---- relojes
    def _cifra(self, c, tam, color):
        k = (c, tam, color)
        if k not in self.cifras:
            w = tam * (.3 if c == ":" else .62)
            L = Lienzo(w, tam * 1.15, self.e)
            L.texto(w / 2, 0, tam, c, "AF", tam, color, "m")
            self.cifras[k] = Capa(L.im)
        return self.cifras[k]

    def _reloj(self, id_, texto, x, y, tam, color, Y, UV, k, t, centro=False):
        """Cifras que entran desde abajo cuando cambian. x, y ya en píxeles de salida."""
        an = [tam * self.e * (.3 if c == ":" else .62) for c in texto]
        if centro:
            x -= sum(an) / 2
        viejo = self.mensajes.get(id_, ("", [0] * 9))
        if viejo[0] != texto:
            igual = len(viejo[0]) == len(texto)
            viejo = (texto, [viejo[1][i] if igual and viejo[0][i] == c else (t if igual else 0) for i, c in enumerate(texto)])
            self.mensajes[id_] = viejo
        for c, w, n in zip(texto, an, viejo[1]):
            a = curva((t - n) / .3) if n else 1
            self._cifra(c, tam, color).pintar(Y, UV, x, y + (1 - a) * .38 * tam * self.e, k * a)
            x += w

    def _cue(self, z, l):
        L = Lienzo(420, 36, self.e)
        L.texto(0, 0, 36, ("Volvemos en" if self.escena == "volvemos" else "Empezamos en") if int(self.X["cuenta"]) > ms() else "En un momento", "RHD", 30, BARRO)
        return [self._sub(L, *((140, 1490) if self.v else (1040, 786)))]

    def _tur(self, z, l):
        q, n = self._quedan(), limpio(self.X["tn"])
        fondo, linea, c = ("#b3261e", CREMA, "#ffffff") if q == 0 else (ORO, VERDE, VERDE) if q <= 30 else (VERDE, ORO, CREMA)
        w = max(212, 56 + ancho_de(n, "RHD", 24), 56 + 64 * .62 * (3 if self._quedan() < 600 else 4) + 64 * .3)
        h = 16 + (28 if n else 0) + 3 + 64 + 14
        L = Lienzo(w, h, self.e, 44)
        L.caja(0, 0, w, h, 24, fondo, linea, 1)
        if n:
            L.texto(w / 2, 16, 28, n, "RHD", 24, c if c != CREMA else ORO, "m")
        if self.v:
            # Entre las dos cámaras, o en la esquina de la única, para no tapar las tarjetas
            x, y = {"dos": ((1080 - w) / 2, 872 - h / 2), "chat": (1026 - 20 - w, 154)}.get(l, ((1080 - w) / 2, 250))
        else:
            x, y = {"dos": ((1920 - w) / 2, 1080 - 342 - h), "chat": (1920 - 568 - w, 108)}.get(l, (1920 - 60 - w, 232))
        self.sitio_tur = ((x + w / 2) * self.e, (y + h - 14 - 64) * self.e, c)
        return [self._sub(L, x, y)]

    # ---- chat
    def _burbuja(self, m, ancho):
        k = 1.25 if self.v else 1
        f = tipo("RHD", 24)
        hueco = ancho / k - 14 - 46 - 12 - 20
        n = limpio(m["n"]) or "Alguien"
        while ancho_de(n, "RHD", 19) > hueco:
            n = n[:-2].rstrip() + "…"
        R = renglones(limpio(m["m"]) or "…", f, hueco)
        if len(R) > 3:
            R = R[:3]
            while f.getlength(R[2] + "…") > hueco:
                R[2] = R[2][:-1]
            R[2] += "…"
        w = 14 + 46 + 12 + max([ancho_de(n, "RHD", 19)] + [f.getlength(r) for r in R]) + 20
        h = max(12 + 46 + 14, 12 + 23 + 29 * len(R) + 14)
        L = Lienzo(w, h, self.e * k, 22)
        L.caja(0, 0, w, h, 26, ORO if m.get("super") else CREMA, None, 1, esquinas=(True, True, True, False), op=.28, sy=4, sg=7)
        L.disco(14, 12, 46, VERDE)
        L.texto(37, 12, 46, n.lstrip("@")[:1].upper(), "RHD", 24, ORO, "m")
        L.texto(72, 12, 23, n, "RHD", 19, BARRO)
        for i, r in enumerate(R):
            L.texto(72, 35 + 29 * i, 29, r, "RHD", 24, VERDE)
        return Capa(L.im), h * k, 22 * k

    def _chat(self, z, l):
        if self.v:
            x, abajo, an, alto = (60, 1715, 960, 720) if l == "chat" else (60, 1330, 760, 560)
            if l == "chat" and self._hay_tarjeta():  # la tarjeta ocupa la parte baja del recuadro
                abajo, alto = 1280, 290
        else:
            x, abajo, an, alto = (1424, 972, 448, 560) if l == "chat" else (1412, 980, 448, 560)
        S, y, ya = [], abajo - 10, self.t or 0
        for m in reversed(self.motor.chat.ultimos(4)):
            c, h, mg = self._burbuja(m, an - 32)
            if y - h < abajo - alto:
                break
            nace = self.mensajes.setdefault(("b", m["id"]), ya / SEG)
            S.append(Sub(c, (x + 16 - mg) * self.e, (y - h - mg) * self.e, dy=26, nace=nace))
            y -= h + 12
        if len(self.mensajes) > 300:
            self.mensajes = {k: v for k, v in self.mensajes.items() if k[0] != "b"}
        return S[::-1]

    # ---- cintillo
    def _cin(self, z, l):
        X = self.X
        N, et = [limpio(x) for x in lineas(X["nt"], 8)], limpio(X["ntl"]) or "Noticias"
        k = 1.3 if self.v else 1
        a, W = 46 * k, self.ancho
        F = Lienzo(W, a, self.e)
        F.d.rectangle((0, 0, F.im.width, F.im.height), rgb(VERDE) + (255,))
        F.d.rectangle((0, 0, F.im.width, max(1, round(3 * self.e))), rgb(ORO) + (255,))
        we = 60 * k + ancho_de(et, "RHD", 23 * k)
        E = Lienzo(we, a - 3, self.e)
        E.d.rectangle((0, 0, E.im.width, E.im.height), rgb(ORO) + (255,))
        E.texto(32 * k, 0, 43 * k, et, "RHD", 23 * k, VERDE)
        y = self.alto - a
        S = [self._sub(F, 0, y)]
        if X["ntm"] == "2":
            sep = 34 * k
            R = N * max(1, math.ceil(W / max(1, sum(ancho_de(n, "RHD", 25 * k) + 2 * sep + 9 for n in N))))
            w = sum(ancho_de(n, "RHD", 25 * k) + 2 * sep + 9 for n in R)
            T, x = Lienzo(w, 42 * k, self.e), 0
            for n in R:
                x += sep + T.texto(x + sep, 0, 42 * k, n, "RHD", 25 * k, CREMA) + sep
                T.disco(x, 17 * k, 9 * k, ORO)
                x += 9
            S.append(self._sub(T, 0, y + 3, peso=("corre",)))
        else:
            for i, n in enumerate(N):
                t, w, M = 25 * k, ancho_de(n, "RHD", 25 * k), W - we - 56
                if w > M:
                    t *= M / w
                T = Lienzo(min(w, M) + 4, 42 * k, self.e)
                T.texto(0, 0, 42 * k, n, "RHD", t, CREMA)
                S.append(self._sub(T, we + 28 * k, y + 3, peso=("turna", i, len(N))))
        S.append(self._sub(E, 0, y + 3))
        return S

    # ---------------------------------------------------- cuadro a cuadro
    def _capas_escena(self):
        """Marcos de la escena al aire y de la que entra, con su opacidad."""
        im = self.motor.mezcla.imagenes[self.clave]
        a = im.alfa if im.trans else 0
        v, n = (im.escena or {}).get("tipo"), im.trans[0]["tipo"] if im.trans else None
        if v == n:
            a, n = 0, None
        return [(self.marcos[x][0], k) for x, k in ((v, 1 - a), (n, a)) if x in self.marcos and k > 0]

    def activas(self):
        return True

    def _ordenar(self, t):
        """Decide qué entra y qué sale en este cuadro."""
        prog = self.motor.programa["tipo"]
        if prog != self.escena or (self.cambio and self.cambio[0] != prog):
            if not self.cambio or self.cambio[0] != prog:
                hay = any(p.puesta() for k, p in self.p.items() if k != "cin")
                l = self.lugar_de(prog)
                mismo = l == self.lugar and l in ("solo", "chat", "dos")
                self.cambio = (prog, t if mismo else t + max(.3 if hay else 0, self.motor.corte_ms / 1000 - .12))
        if self.cambio and t >= self.cambio[1]:
            self.escena, self.cambio = self.cambio[0], None
            self.lugar = self.lugar_de(self.escena)
        z = self.zona_de(self.lugar)
        cambia_zona = z != self.zona
        self.zona = z
        saliendo = self.cambio is not None
        D = self.deseos()
        tarjetas = ("temas", "son", "qr")
        for k, p in self.p.items():
            f = D[k]
            if saliendo and k != "cin":
                f = None
            if p.t1 is not None and t - p.t1 >= p.sale:
                p.t0 = p.t1 = None
            if f is None:
                if p.puesta() and p.t1 is None:
                    p.t1 = t
                continue
            if p.pedida != f:
                p.pedida = f
                self.cola.put((k, f, self.zona, self.lugar))
            if p.puesta() and p.t1 is None and p.firma != f and (p.reentra or cambia_zona and k in tarjetas):
                p.t1 = t
            if p.t1 is not None:
                continue
            if p.lista and p.lista[0] == f and p.firma != f:
                p.firma, p.subs = p.lista
                if k == "son" and not p.puesta():
                    self.valores = [0.0] * 4
                if k == "son":
                    self.sondeo_t = (t + (.45 if self.X["son"] == "2" else 0), list(self.valores))
            if not p.puesta() and p.firma == f:
                otra = k in tarjetas and any(self.p[o].puesta() for o in (*tarjetas, "ave") if o != k)
                if k == "ave" and any(self.p[o].puesta() for o in tarjetas):
                    continue
                if otra and any(self.p[o].t1 is None and self.p[o].puesta() for o in (*tarjetas, "ave") if o != k):
                    continue
                p.t0 = t + (.24 if otra else 0)
                if k in tarjetas:
                    p.mov = (0, 32) if self.zona in "DT" else (0, 14) if self.zona == "K" else (48, 0) if self.zona == "R" else (-48, 0)
                if k == "son":
                    self.valores, self.sondeo_t = [0.0] * 4, (p.t0 + .45, [0.0] * 4)

    def _porcentajes(self, t):
        if self.X["son"] != "2":
            meta = [0] * 4
        else:
            meta = [min(100, max(0, int(x))) if x.strip().isdigit() else 0 for x in (self.X["pct"].split(",") + ["0"] * 4)[:4]]
        t0, des = self.sondeo_t or (t, [0] * 4)
        fin = True
        for i in range(4):
            u = min(1, max(0, (t - t0 - i * .14) / 1.5))
            fin = fin and u >= 1
            self.valores[i] = des[i] + (meta[i] - des[i]) * (1 - (1 - u) ** 3)
        return max(meta) if fin and max(meta) > 0 else None

    def pintar(self, Y, UV, t_ns, dt):
        t, e, X = t_ns / SEG, self.e, self.X
        for c, k in self._capas_escena():
            c.pintar(Y, UV, 0, 0, k)
        self._ordenar(t)
        a = int(X["tema"] or 0)
        if a != self.tema[1]:
            self.tema = (self.tema[1], a, t)
        for k, p in self.p.items():
            if not p.puesta() or t < p.t0:
                continue
            q = curva((t - p.t0) / p.entra)
            op, mv = min(1, q * 1.02), 1 - q
            if p.t1 is not None:
                op *= max(0, 1 - (t - p.t1) / p.sale)
            dx, dy = p.mov[0] * mv * e, p.mov[1] * mv * e
            gana = self._porcentajes(t) if k == "son" else None
            for s in p.subs:
                self._parte(Y, UV, s, t, t - p.t0, op, dx, dy, gana)
            if k == "son" and X["son"] == "2" and p.subs:
                for i, (x, y, h, w, tam) in enumerate(self.sitio_op[:len(lineas(X["ops"], 4))]):
                    n, es = f"{round(self.valores[i])} %", gana is not None and round(self.valores[i]) == gana
                    dentro = curva((t - p.t0 - .2 - i * .08) / .45)
                    c = self._numero(n, tam, VERDE if es and self.valores[i] > 88 else CREMA)
                    c.pintar(Y, UV, x + dx - c.w - 22 * e * (1 - dentro), y + dy + (h - c.h) / 2, op * dentro)
            if k == "cue":
                r = max(0, math.ceil((int(X["cuenta"] or 0) - ms()) / 1000))
                if r:
                    h, m = r // 3600, f"{r // 60 % 60:02d}:{r % 60:02d}"
                    x, y = (136, 1528) if self.v else (1036, 824)
                    self._reloj("cue", (f"{h}:" if h else "") + m, x * e + dx, y * e + dy, 88, VERDE, Y, UV, op, t)
            if k == "tur" and p.subs:
                r = self._quedan()
                x, y, c = self.sitio_tur
                self._reloj("tur", f"{r // 60}:{r % 60:02d}", x + dx, y + dy, 64, c, Y, UV, op, t, True)
        im = self.motor.mezcla.imagenes[self.clave]
        if im.telon:
            c = self.cort[im.telon[0]]
            v = (t_ns - im.telon[1]) / MS
            if v >= c.dur_ms:
                im.telon = None
                c.soltar()
            else:
                c.pintar(Y, UV, v)

    def _numero(self, n, tam, color):
        k = (n, tam, color)
        if k not in self.cifras:
            f = tipo("AF", max(6, round(tam, 1)))
            im = Image.new("RGBA", (math.ceil(f.getlength(n)) + 2, math.ceil(tam * 1.3)))
            ImageDraw.Draw(im).text((0, im.height / 2), n, rgb(color) + (255,), f, anchor="lm")
            self.cifras[k] = Capa(im)
        return self.cifras[k]

    def _parte(self, Y, UV, s, t, tv, op, dx, dy, gana):
        x, y, ancho = s.x + dx, s.y + dy, None
        if s.nace is not None:
            a = curva((t - s.nace) / s.dur)
            op, y = op * a, y + s.dy * self.e * (1 - a)
        elif s.ret is not None:
            a = curva((tv - s.ret) / s.dur)
            if s.peso and s.peso[0] == "mar":
                ancho = s.capa.w * a
            else:
                op *= a
            x += s.dx * self.e * (1 - a)
        if s.peso:
            m = s.peso
            ant, act, cuando = self.tema
            if m[0] == "mar":
                if m[1] != min(act, max(self.lugar_temas)):
                    return
                o = self.lugar_temas.get(ant)
                if o:
                    b = curva((t - cuando) / .55)
                    x, y = x + (o[0] - s.x) * (1 - b), y + (o[1] - s.y) * (1 - b)
            elif m[0] == "tema":
                b = min(1, (t - cuando) / .4)
                es = lambda i, c: "es" if i == c else "ya" if i < c else ""
                op *= (1 - b) * (es(m[1], ant) == m[2]) + b * (es(m[1], act) == m[2])
            elif m[0] == "op":
                v = self.valores[m[1]]
                es = gana is not None and round(v) == gana
                if m[2]:
                    if v <= 0 or (m[2] == "gana") != es:
                        return
                    ancho = s.capa.w * v / 100
            elif m[0] == "corre":
                largo = s.capa.w
                d = int(t * 30) * max(2, round(110 * self.e / 60) * 2) % largo
                x -= d
                while x < self.W:
                    s.capa.pintar(Y, UV, x, y, op)
                    x += largo
                return
            elif m[0] == "turna":
                n = tv / 7 if m[2] > 1 else 0
                i, f = int(n) % m[2], (n % 1) * 7
                if m[1] == i:
                    a = curva(f / .5)
                    op, y = op * a, y + (1 - a) * 25 * self.e
                elif m[1] == (i - 1) % m[2] and int(n) > 0 and f < .4:
                    op, y = op * (1 - f / .4), y - 25 * self.e * f / .4
                else:
                    return
        s.capa.pintar(Y, UV, x, y, op, ancho)


@functools.lru_cache(8)
def fondo_fijo(nombre, W, H):
    """Fondo de una escena en NV12: hojas y orquídeas, o el crema con que empiezan las entradas."""
    if nombre == "crema" and W > H:
        return nv12(Image.new("RGB", (W, H), rgb("#fef9ee"))).tobytes()
    im = _recurso("fondo.jpg").convert("RGB")
    if H > W:
        a = im.height * W // H
        im = im.crop(((im.width - a) // 2, 0, (im.width + a) // 2, im.height))
    return nv12(im.resize((W, H), Image.LANCZOS)).tobytes()


def video_de(tipo_, X, W, H):
    """(ruta, en bucle, fondo vertical de la franja) o None."""
    if tipo_ in ENTRADAS:
        return os.path.join(AQUI, f"entrada-{tipo_}.mp4"), False, fondo_fijo("hojas", W, H)
    if tipo_ in TARJETAS or tipo_ in ("marcos", "chat") and X["mov"] == "1":
        return os.path.join(AQUI, "fondo.mp4"), True, None
    return None
