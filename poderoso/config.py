"""Configuración y claves en disco. Las claves van aparte, con permisos 600."""
import copy
import json
import logging
import os
import re
import tempfile
import threading
import time

from .plataforma import actual

log = logging.getLogger("poderoso")

GRAFICAS = {
    "nombre": {"visible": False, "nombre": "", "cargo": "", "color": "#e8b33a", "fondo": "#14171c", "texto": "#ffffff"},
    "logo": {"visible": False, "archivo": "", "posicion": "derecha", "tamano": 12},
    "marcador": {"visible": False, "a": "", "b": "", "puntos_a": 0, "puntos_b": 0, "periodo": "",
                 "color_a": "#c8372d", "color_b": "#2f6fb7", "fondo": "#14171c", "texto": "#ffffff"},
    "cintillo": {"visible": False, "etiqueta": "", "mensaje": "", "velocidad": 120, "color": "#c8372d",
                 "fondo": "#14171c", "texto": "#ffffff"},
}

INICIAL = {
    "camaras": [{"nombre": f"Cámara {i}", "volumen": 1.0, "silencio": False, "sigue_video": False, "retraso": 0,
                 "vertical": {"x": 0.5, "y": 0.5, "zoom": 1.0}} for i in range(1, 5)],
    "mic": {"dispositivo": "", "volumen": 1.0, "silencio": False, "retraso": 0},
    "master": {"volumen": 1.0, "silencio": False},
    "graficas": {"h": GRAFICAS, "v": GRAFICAS},
    "pausa": {"texto": "", "fondo": "#14171c", "color": "#ffffff"},
    "fundido": 500,
    "latencia_srt": 200,
    "ip": "",
    "vertical_activa": True,
    "fresco": False,          # monitores más despacio, para que el equipo se caliente menos
    "rescate": True,
    "kbps": {"h": 6000, "v": 4000, "audio": 160},
    "grabar": {"h": True, "v": False},
    "destinos": [],
    "co": {},
}


def _mezclar(base, dato):
    if isinstance(base, dict) and isinstance(dato, dict):
        r = {k: _mezclar(v, dato[k]) if k in dato else copy.deepcopy(v) for k, v in base.items()}
        return r
    return dato if type(dato) is type(base) or isinstance(dato, (int, float)) and isinstance(base, (int, float)) \
        else copy.deepcopy(base)


def escribir_privado(ruta, texto):
    """Escritura atómica; mkstemp ya crea el archivo con permisos 600."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(ruta))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        os.replace(tmp, ruta)
    except BaseException:
        os.unlink(tmp)
        raise


class Config:
    def __init__(self, datos=None, videos=None):
        self.carpeta = datos or os.environ.get("OBS_DATOS") or actual.carpeta_datos()
        self.videos = videos or os.environ.get("OBS_VIDEOS") or actual.carpeta_videos()
        os.makedirs(self.carpeta, mode=0o700, exist_ok=True)
        os.makedirs(self.videos, exist_ok=True)
        self.candado = threading.RLock()
        self._pendiente = None
        self.d = self._leer("config.json", self._inicial())
        cams = self.d["camaras"] if isinstance(self.d["camaras"], list) else []
        base = self._inicial()["camaras"]
        self._vencer()
        self.d["camaras"] = [_mezclar(base[i], cams[i] if i < len(cams) else {}) for i in range(4)]
        try:
            with open(self.ruta("claves.json"), encoding="utf-8") as f:
                self.claves = {str(k): str(v) for k, v in json.load(f).items()}
            os.chmod(self.ruta("claves.json"), 0o600)
        except (OSError, ValueError, AttributeError):
            self.claves = {}

    def _inicial(self):
        """La edición Colombia trae sus textos; su chat, relojes y tarjetas se limpian si pasaron más de 3 horas."""
        self.edicion = os.environ.get("PODEROSO_EDICION", "clasica")
        d = copy.deepcopy(INICIAL)
        kbps = actual.perfil().get("kbps")
        if kbps:
            d["kbps"].update(h=kbps, v=max(1000, kbps * 2 // 3))
        if self.edicion != "colombia":
            return d
        from .colombia import ESTADO
        d["co"] = dict(ESTADO)
        for i, n in enumerate(("General", "Cerca")):
            d["camaras"][i]["nombre"] = n
        d["camaras"][1]["silencio"] = True  # un solo micrófono encendido, como pide el paquete original
        return d

    def _vencer(self):
        try:
            viejo = time.time() - os.path.getmtime(self.ruta("config.json")) > 3 * 3600
        except OSError:
            return
        if viejo and self.edicion == "colombia":
            from .colombia import ESTADO, VIVOS
            self.d["co"].update({k: ESTADO[k] for k in VIVOS})

    def ruta(self, nombre):
        return os.path.join(self.carpeta, nombre)

    def _leer(self, nombre, base):
        try:
            with open(self.ruta(nombre), encoding="utf-8") as f:
                return _mezclar(base, json.load(f))
        except FileNotFoundError:
            return copy.deepcopy(base)
        except (OSError, ValueError):
            log.warning("No se pudo leer %s; uso los valores iniciales", nombre)
            try:   # que el próximo guardado no borre lo que se pueda rescatar a mano
                os.replace(self.ruta(nombre), self.ruta(nombre + ".danado"))
            except OSError:
                pass
            return copy.deepcopy(base)

    def guardar(self):
        """Guarda medio segundo después del último cambio."""
        with self.candado:
            if self._pendiente:
                self._pendiente.cancel()
            self._pendiente = threading.Timer(0.5, self.guardar_ya)
            self._pendiente.daemon = True
            self._pendiente.start()

    def guardar_ya(self):
        with self.candado:
            escribir_privado(self.ruta("config.json"), json.dumps(self.d, ensure_ascii=False, indent=1))

    def poner_clave(self, ident, clave):
        with self.candado:
            if clave:
                self.claves[ident] = clave
            else:
                self.claves.pop(ident, None)
            escribir_privado(self.ruta("claves.json"), json.dumps(self.claves))

    def ocultar(self, texto):
        """Quita de un texto cualquier clave de transmisión."""
        texto = str(texto)
        for c in list(self.claves.values()):
            if len(c) >= 4:
                texto = texto.replace(c, "••••")
        return re.sub(r"(rtmps?://[^/\s\"']+/[^/\s\"']+/)[^\s\"']+", r"\1••••", texto)


def disimular(clave):
    if not clave:
        return ""
    return "••••" + (clave[-4:] if len(clave) >= 12 else "")
