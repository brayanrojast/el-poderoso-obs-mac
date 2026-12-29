"""Salidas: cada transmisión y cada grabación es un pipeline independiente."""
import glob
import itertools
import logging
import os
import shutil
import struct
import threading
import time

from .gst import PRIMA_AAC, MS, SEG, Entrada, Gst, al_recibir, crear, error_de

log = logging.getLogger("poderoso")
MINIMO_DISCO = 1.0  # GB
_turno = itertools.count(1)


class Salida(threading.Thread):
    """Recibe video y audio ya codificados y los entrega a su propio pipeline."""

    def __init__(self, motor, ident, formato):
        super().__init__(daemon=True, name=ident)
        # Nombre único: al detener y volver a transmitir enseguida, la vieja no puede dar de baja a la nueva
        self.motor, self.ident_salida, self.formato = motor, f"{ident}_{next(_turno)}", formato
        self.salir = threading.Event()
        self.entradas = None
        self.t0 = None
        self.ultimo = 0
        self.estado = "conectando"
        self.detalle = ""
        self.inicio = None
        self.bytes = 0
        self.kbps = 0

    def _recibir(self, tipo, muestra, buffer, t, clave):
        e = self.entradas
        if not e:
            return
        if tipo == "audio":
            t -= PRIMA_AAC
        if self.t0 is None:
            if tipo == "audio" or not clave:
                return
            self.t0 = t
        if t < self.t0:
            return
        self.bytes += buffer.get_size()
        self.ultimo = t
        e["a" if tipo == "audio" else "v"].empujar(muestra, buffer, t, -self.t0)

    def _abrir(self, desc):
        ent = "is-live=false format=time max-bytes=0 max-buffers=0"
        p = crear(f"appsrc name=v {ent} max-time={20 * SEG} ! h264parse ! mux. "
                  f"appsrc name=a {ent} max-time={20 * SEG} ! aacparse ! mux. {desc}")
        self.t0 = None
        self.entradas = {"v": Entrada(p.get_by_name("v")), "a": Entrada(p.get_by_name("a"))}
        self.motor.codificadores[self.formato].suscribir(self.ident_salida, self._recibir)
        self.motor.codificadores["audio"].suscribir(self.ident_salida, self._recibir)
        return p

    def _soltar(self):
        self.motor.codificadores[self.formato].quitar(self.ident_salida)
        self.motor.codificadores["audio"].quitar(self.ident_salida)

    def info(self):
        return {"estado": self.estado, "detalle": self.detalle, "kbps": self.kbps, "formato": self.formato,
                "segundos": int(time.time() - self.inicio) if self.inicio else 0}


class Transmision(Salida):
    """RTMP/RTMPS con reconexión automática."""

    def __init__(self, motor, destino):
        super().__init__(motor, "tx_" + destino["id"], destino["formato"])
        self.destino = destino
        self.cortes = 0

    def _direccion(self):
        d = self.destino
        clave = self.motor.cfg.claves.get(d["id"], "")
        return d["url"].rstrip("/") + ("/" + clave if clave else "")

    def run(self):
        espera = 1
        while not self.salir.is_set():
            p, vivo = None, False
            try:
                p = self._abrir("flvmux name=mux streamable=true ! queue max-size-bytes=0 max-size-buffers=0 "
                                f"max-size-time={5 * SEG} ! rtmp2sink name=sal sync=false async=false")
                sal = p.get_by_name("sal")
                sal.set_property("location", self._direccion())
                p.set_state(Gst.State.PLAYING)
                vivo = self._vigilar(p, sal)
            except Exception as e:
                self.detalle = self.motor.cfg.ocultar(e)[:160]
            finally:
                self.entradas, ent = None, self.entradas
                self._soltar()
                if p:
                    p.set_state(Gst.State.NULL)
            if self.salir.is_set():
                break
            if vivo:
                self.cortes += 1
                espera = 1
            self.estado, self.kbps, self.inicio = "reconectando", 0, None
            log.warning("Transmisión %s: %s. Reintento en %d s", self.destino["nombre"], self.detalle, espera)
            self.salir.wait(espera)
            espera = min(10, espera * 2)
        self.estado = "detenida"

    def _vigilar(self, p, sal):
        t_ini = t_ant = t_avance = time.monotonic()
        antes, vivo = 0, False
        while not self.salir.is_set():
            m = p.get_bus().timed_pop_filtered(250 * MS, Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if m is not None:
                self.detalle = self.motor.cfg.ocultar(error_de(m))[:160] if m.type == Gst.MessageType.ERROR else "el servidor cerró"
                return vivo
            t = time.monotonic()
            if t - t_ant < 1:
                continue
            s = sal.get_property("stats")
            ok, b = s.get_uint64("out-bytes-total") if s else (False, 0)
            b = b if ok else 0
            if b > antes:
                t_avance = t
                self.kbps = int((b - antes) * 8 / 1000 / (t - t_ant))
                if b > 60000 and not vivo:
                    vivo, self.estado, self.detalle, self.inicio = True, "transmitiendo", "", time.time()
                    log.info("Transmisión %s: en línea", self.destino["nombre"])
            antes, t_ant = b, t
            atraso = self.entradas["v"].src.get_property("current-level-time")
            if t - t_avance > 8 or atraso > 8 * SEG:
                self.detalle = "la red no alcanza a enviar" if atraso > 8 * SEG else "el servidor no responde"
                return vivo
        return vivo

    def cerrar(self):
        self.salir.set()

    def info(self):
        return {**super().info(), "cortes": self.cortes}


class Grabacion(Salida):
    """Graba en MKV (sobrevive a un corte de luz) y al cerrar lo pasa a MP4."""

    def __init__(self, motor, formato):
        super().__init__(motor, "rec_" + formato, formato)
        nombre = time.strftime("%Y-%m-%d %H.%M.%S") + (" vertical" if formato == "v" else "")
        self.mkv = os.path.join(motor.cfg.videos, nombre + ".mkv")
        self.archivo = ""
        self.estado = "grabando"

    def run(self):
        p = None
        try:
            p = self._abrir("matroskamux name=mux ! filesink name=sal sync=false async=false")
            p.get_by_name("sal").set_property("location", self.mkv)
            p.set_state(Gst.State.PLAYING)
            self.inicio = time.time()
            log.info("Grabando %s", os.path.basename(self.mkv))
            antes, t = 0, time.monotonic()
            while not self.salir.is_set():
                m = p.get_bus().timed_pop_filtered(300 * MS, Gst.MessageType.ERROR)
                if m is not None:
                    raise RuntimeError(error_de(m))
                if time.monotonic() - t >= 1:
                    self.kbps = int((self.bytes - antes) * 8 / 1000 / (time.monotonic() - t))
                    antes, t = self.bytes, time.monotonic()
                    if shutil.disk_usage(self.motor.cfg.videos).free / 1e9 < MINIMO_DISCO:
                        self.detalle = "Se detuvo: queda menos de 1 GB en el disco"
                        break
        except Exception as e:
            self.detalle = f"La grabación falló: {e}"
            log.error(self.detalle)
        self._soltar()
        self.estado, self.kbps = "convirtiendo", 0
        if p:
            ent, self.entradas = self.entradas, None
            if self.t0 is not None and ent:
                for e in ent.values():
                    e.src.emit("end-of-stream")
                p.get_bus().timed_pop_filtered(15 * SEG, Gst.MessageType.EOS | Gst.MessageType.ERROR)
            p.set_state(Gst.State.NULL)
        self.inicio = None
        try:
            self.archivo = a_mp4(self.mkv, (self.ultimo - (self.t0 or 0)) / SEG)
            self.estado = "lista"
            log.info("Grabación lista: %s", os.path.basename(self.archivo))
        except Exception as e:
            self.estado, self.archivo = "error", self.mkv
            self.detalle = self.detalle or f"Quedó en MKV: {e}"
            log.error("No se pudo pasar a MP4 (%s); se conserva el MKV", e)

    def cerrar(self):
        self.salir.set()

    def info(self):
        return {**super().info(), "archivo": os.path.basename(self.archivo or self.mkv)}


def duracion(ruta):
    """Duración en segundos según la cabecera (moov/mvhd) de un MP4; 0 si no es válido."""
    with open(ruta, "rb") as f:
        fin = os.path.getsize(ruta)
        while f.tell() + 8 <= fin:
            ini = f.tell()
            n, tipo = struct.unpack(">I4s", f.read(8))
            if n == 1:
                n = struct.unpack(">Q", f.read(8))[0]
            if tipo == b"moov":
                m = f.read(120)
                i = m.find(b"mvhd")
                if i < 0:
                    return 0.0
                v = m[i + 4:]
                esc, dur = struct.unpack(">IQ", v[20:32]) if v[0] == 1 else struct.unpack(">II", v[12:20])
                return dur / esc if esc else 0.0
            if n < 8:
                return 0.0
            f.seek(ini + n)
    return 0.0


def a_mp4(mkv, esperado=0):
    """Cambia el contenedor sin recodificar. Solo borra el MKV si el MP4 quedó completo."""
    if not os.path.exists(mkv) or os.path.getsize(mkv) < 1000:
        if os.path.exists(mkv):
            os.unlink(mkv)
        raise RuntimeError("no llegó a grabarse nada")
    mp4 = mkv[:-4] + ".mp4"
    tmp = mp4 + ".parcial"
    p = crear("filesrc name=f ! matroskademux name=d mp4mux name=m faststart=true ! filesink name=s "
              "d.video_0 ! queue max-size-time=0 max-size-bytes=60000000 max-size-buffers=0 ! h264parse ! m.video_0 "
              "d.audio_0 ! queue max-size-time=0 max-size-bytes=20000000 max-size-buffers=0 ! aacparse ! m.audio_0")
    p.get_by_name("f").set_property("location", mkv)
    p.get_by_name("s").set_property("location", tmp)
    m = p.get_by_name("m")
    try:
        m.set_property("faststart-file", tmp + ".indice")
        p.set_state(Gst.State.PLAYING)
        msg = p.get_bus().timed_pop_filtered(Gst.CLOCK_TIME_NONE, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        if msg.type == Gst.MessageType.ERROR:
            raise RuntimeError(error_de(msg))
    except Exception:
        p.set_state(Gst.State.NULL)
        for x in (tmp, tmp + ".indice"):
            if os.path.exists(x):
                os.unlink(x)
        raise
    p.set_state(Gst.State.NULL)
    if os.path.exists(tmp + ".indice"):
        os.unlink(tmp + ".indice")
    d = duracion(tmp)
    if os.path.getsize(tmp) < os.path.getsize(mkv) * 0.8 or d <= 0 or d < esperado * 0.98 - 1:
        os.unlink(tmp)
        raise RuntimeError("el MP4 quedó incompleto")
    os.replace(tmp, mp4)
    os.unlink(mkv)
    return mp4


def rescatar_pendientes(carpeta):
    """Convierte MKV que quedaron de un cierre inesperado."""
    for f in glob.glob(os.path.join(glob.escape(carpeta), "????-??-?? ??.??.??*.mkv")):
        try:
            log.info("Recuperada: %s", os.path.basename(a_mp4(f)))
        except Exception as e:
            log.warning("No se pudo recuperar %s: %s", os.path.basename(f), e)
