"""Motor: une cámaras, mezclador, gráficas, codificadores y salidas, y atiende las acciones."""
import copy
import logging
import os
import re
import resource
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

from . import REPO, VERSION, claude, colombia, latencia, sincronia, salud
from .camara import Camara, Microfono
from .chat import Chat, video_id
from .codificador import Codificador
from .config import INICIAL, Config, disimular
from .escenas import ENTRADAS, geometria, normalizar
from .graficas import Graficas, fondo
from .gst import MS, SEG, Entrada, Gst, Ritmo, ahora, al_recibir, crear, codificador_disponible, error_de, modo_seguro, preparar_decodificadores, video_caps
from .mezclador import Mezclador
from .plataforma import actual
from .plataforma.comun import SIN_COPIA
from .salidas import Grabacion, Transmision, rescatar_pendientes

log = logging.getLogger("poderoso")
LIMITES = {"volumen": (0, 2), "retraso": (0, 800), "x": (0, 1), "y": (0, 1), "zoom": (1, 4), "tamano": (3, 40),
           "velocidad": (30, 400), "puntos_a": (0, 9999), "puntos_b": (0, 9999), "h": (1000, 20000), "v": (1000, 20000),
           "audio": (64, 320), "fundido": (100, 3000)}


class Aviso(ValueError):
    """Error que se le muestra tal cual a la persona."""


def cambiar(destino, cambios, solo=None):
    """Aplica cambios solo en campos conocidos y del mismo tipo, dentro de límites."""
    for k, v in cambios.items():
        if k not in destino or (solo and k not in solo):
            raise Aviso(f"Campo desconocido: {k}")
        viejo = destino[k]
        if isinstance(viejo, dict):
            if not isinstance(v, dict):
                raise Aviso(f"Valor no válido en {k}")
            cambiar(viejo, v)
        elif isinstance(viejo, bool):
            destino[k] = bool(v)
        elif isinstance(viejo, (int, float)):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
                raise Aviso(f"Valor no válido en {k}")
            a, b = LIMITES.get(k, (-1e9, 1e9))
            destino[k] = type(viejo)(min(b, max(a, v)))
        elif isinstance(viejo, str):
            destino[k] = str(v)[:2000]
        else:
            raise Aviso(f"No se puede cambiar {k}")


class Monitor:
    """Imagen reducida del programa para la interfaz."""

    def __init__(self, motor, ident, W, H, w, h):
        self.p = crear(f"appsrc name=e is-live=true format=time max-buffers=2 max-bytes=0 max-time=0 leaky-type=downstream "
                       f"! queue max-size-buffers=1 leaky=downstream ! videoscale ! video/x-raw,width={w},height={h} ! videoconvert "
                       f"! video/x-raw,format=I420,width={w},height={h} ! jpegenc quality=75 ! appsink name=s sync=false async=false max-buffers=1 drop=true")
        self.e = Entrada(self.p.get_by_name("e"))
        self.ritmo = Ritmo(motor.ritmo_vista)
        self.ultima = None

        def f(_m, b, _t):
            self.ultima = b.extract_dup(0, b.get_size())
            motor.imagen(ident, self.ultima)
        al_recibir(self.p.get_by_name("s"), f)
        self.p.set_state(Gst.State.PLAYING)

    def cerrar(self):
        self.p.set_state(Gst.State.NULL)


class Desahogo:
    """Si el equipo va apretado (calor, otras apps), lo primero que cede son los monitores de la ventana; lo que sale no se toca."""
    RITMOS = (15, 8, 4)      # imágenes por segundo de cada nivel
    TARDE = 150              # ms de atraso del programa que ya son una señal
    LENTO = 80               # % de velocidad del procesador que deja el sistema cuando se calienta
    CALMA = 10               # segundos tranquilos para volver a subir

    def __init__(self):
        self.nivel, self.cambio, self.mal = 0, 0.0, 0.0

    def revisar(self, t, tarde, saltados, velocidad, fresco=False):
        """Devuelve el nivel. Baja la vista enseguida y la sube despacio, para no estar cambiando."""
        piso = 1 if fresco or velocidad is not None and velocidad < self.LENTO else 0
        if tarde > self.TARDE or saltados:
            self.mal = t
            if self.nivel < 2 and t - self.cambio >= 2:
                self.nivel, self.cambio = self.nivel + 1, t
        elif self.nivel > piso and t - self.mal >= self.CALMA and t - self.cambio >= self.CALMA:
            self.nivel, self.cambio = self.nivel - 1, t
        if self.nivel < piso:
            self.nivel, self.cambio = piso, t
        return self.nivel


class Motor:
    def __init__(self, cfg=None, baja=False, host_srt="0.0.0.0", puerto_srt=9001):
        self.cfg = cfg or Config()
        self.plataforma = actual
        self.baja = baja
        # Siempre 1080p30 al arrancar; --baja es solo para pruebas
        self.W, self.H, self.fps = (960, 540, 30) if baja else (1920, 1080, 30)
        self.VW, self.VH = (360, 640) if baja else (720, 1280)
        self.mini = (480, 270)
        self.desahogo = Desahogo()
        self.velocidad = None   # % que deja el sistema por calor; None si no lo dice
        self.host_srt, self.puerto_srt = host_srt, puerto_srt
        self.fondos = {}
        self.margen_ms = 80
        self.midiendo_luz = False
        self.medidas = {}
        self.publico = lambda ident, datos: None
        self.hay_publico = False
        self.candado = threading.RLock()
        self.avisos = []
        self.n_aviso = 0
        self.programa = {"tipo": "completa", "cams": [1]}
        self.previo = {"tipo": "completa", "cams": [2]}
        self.fundiendo = 0.0
        self.rescate_de = None
        self.vistas = set()
        self.transmisiones, self.grabaciones = {}, {}
        self.demo = None
        self.sistema = {}
        self.ips = actual.direcciones_ip()
        self.fps_real = {"h": 0.0, "v": 0.0}
        self.perdidos_ini = None   # desde cuándo se cuentan: el arranque no; cada directo empieza de cero
        self.salir = threading.Event()
        self.cerrando = False
        preparar_decodificadores()
        if modo_seguro():
            self.avisar("Modo seguro: la app se cerró de golpe y ahora trabaja sin aceleración de video. Usa más procesador", "alerta")
        for d in self.cfg.d["destinos"]:
            d.setdefault("id", secrets.token_hex(4))
        self.edicion = self.cfg.edicion
        self.corte_ms = 0
        self.firmes = {}
        self.espera = "volvemos" if self.edicion == "colombia" else "pausa"
        if self.edicion == "colombia":
            self.chat = Chat(self)
            crear_g = lambda *a: colombia.Colombia(*a, self)
        else:
            self.chat, crear_g = None, Graficas
        self.graficas = {"h": crear_g("h", self.W, self.H, self.cfg), "v": crear_g("v", self.VW, self.VH, self.cfg)}
        self.codificadores = {k: Codificador(self, k) for k in ("h", "v", "audio")}
        self.mezcla = Mezclador(self)
        self.camaras = [Camara(n, self) for n in range(1, 5)]
        self.mic = Microfono(self)
        self.monitores = {"h": Monitor(self, 5, self.W, self.H, 640, 360), "v": Monitor(self, 6, self.VW, self.VH, 270, 480)}

    # ---- arranque y cierre
    def iniciar(self):
        for g in self.graficas.values():
            g.actualizar()
        for f in "hv":
            self.mezcla.imagenes[f].pedir(self.programa, 0)
        if self.chat:
            self.chat.start()
        for x in (self.mezcla, *self.codificadores.values(), *self.camaras, self.mic):
            x.start()
        threading.Thread(target=self._vigilar, daemon=True, name="vigia").start()
        # Elegir el codificador tarda unos segundos: que no se los quite a la primera grabación o transmisión
        threading.Thread(target=self._elegir_codificador, daemon=True).start()
        threading.Thread(target=rescatar_pendientes, args=(self.cfg.videos,), daemon=True).start()

    def _elegir_codificador(self):
        try:
            codificador_disponible()
        except RuntimeError as e:
            self.avisar(str(e), "alerta")

    def cerrar(self):
        self.cerrando = True   # las cámaras se van a ir porque se apaga, no porque se cayeron
        self.parar_demo()
        for t in self.transmisiones.values():
            t.cerrar()
        for g in self.grabaciones.values():
            g.cerrar()
        for t in [*self.transmisiones.values(), *self.grabaciones.values()]:
            t.join(60)
        self.salir.set()
        partes = [*self.camaras, self.mic, self.mezcla, *self.codificadores.values()]
        for x in partes:
            x.cerrar()
        for x in partes:
            x.join(3)
        for m in self.monitores.values():
            m.cerrar()
        self.cfg.guardar_ya()

    # ---- flujo de datos
    def ritmo_vista(self):
        return Desahogo.RITMOS[self.desahogo.nivel]

    def imagen(self, ident, jpeg):
        self.publico(ident, jpeg)

    def cuadro(self, clave, muestra, buffer, t):
        if clave == "v" and not self.cfg.d["vertical_activa"]:
            return
        b = self.graficas[clave].aplicar(buffer, t)
        self.codificadores[clave].entrar(muestra, b, t)
        if self.hay_publico and self.monitores[clave].ritmo.toca():
            self.monitores[clave].e.empujar(muestra, b, t)

    def sonido(self, muestra, buffer, t):
        self.codificadores["audio"].entrar(muestra, buffer, t)

    # ---- escenas
    def camaras_al_aire(self):
        return set(self.programa["cams"])

    def corte_telon(self, telon):
        """Milisegundos hasta que la cortinilla tapa todo el cuadro."""
        return self.graficas["h"].cort[telon].corte_ms if telon else 0

    def _al_aire(self, escena, dur, telon=None):
        self.programa = escena
        self.vistas = set()
        self.corte_ms = self.corte_telon(telon)
        if telon:
            self.graficas["h"].cort[telon].preparar()
        self.fundiendo = time.monotonic() + (self.graficas["h"].cort[telon].dur_ms if telon else dur) / 1000 if dur or telon else 0
        if self.edicion == "colombia" and self.cfg.d["co"]["sal"] != "0" and self.cfg.d["co"]["rot"]:
            self.cfg.d["co"]["rot"] = ""
        for im in self.mezcla.imagenes.values():
            im.pedir(escena, self.corte_ms if telon else dur, telon)
        if telon:
            threading.Timer(self.corte_ms / 1000, self.mezcla.aplicar_audio).start()
        else:
            self.mezcla.aplicar_audio()

    def fondo_de(self, escena, clave):
        """Imagen fija detrás de las cámaras para esa escena."""
        W, H = (self.W, self.H) if clave == "h" else (self.VW, self.VH)
        t = escena["tipo"]
        if self.edicion == "colombia" and t != "pausa":
            return colombia.fondo_fijo("crema" if t in ENTRADAS else "hojas", W, H)
        k = (clave, t == "pausa")
        if k not in self.fondos:
            self.fondos[k] = fondo(self.cfg, W, H, k[1]).tobytes()
        return self.fondos[k]

    def video_de(self, escena):
        return colombia.video_de(escena["tipo"], self.cfg.d["co"], self.VW, self.VH) if self.edicion == "colombia" else None

    def refrescar_fondo(self):
        self.fondos = {}
        self.mezcla.refrescar_fondos()

    def transicion(self, dur, telon=None):
        with self.candado:
            vieja, nueva = self.programa, self.previo
            self.rescate_de = None
            self._al_aire(nueva, dur, telon)
            self.previo = vieja
        if self.edicion == "colombia":  # cuando termine la transición, si nadie cambió el previo
            t = threading.Timer(3, lambda: self.previo is vieja and self.mezcla.calentar(vieja))
            t.daemon = True
            t.start()

    def _rescatar(self):
        """Si una cámara al aire pierde señal, pone otra que sí tenga."""
        with self.candado:
            vivas = [c.n for c in self.camaras if c.con_senal]
            prog, t = self.programa, time.monotonic()
            self.firmes = {n: self.firmes.get(n, t) for n in vivas}
            if self.rescate_de and prog["tipo"] == self.espera and vivas:
                vuelta = self.rescate_de if set(self.rescate_de["cams"]) <= set(vivas) else {"tipo": "completa", "cams": vivas[:1]}
                self.rescate_de = None
                self._al_aire(vuelta, 0)
                self.avisar("Volvió la señal: cámara " + ", ".join(map(str, vuelta["cams"])) + " al aire")
                return
            caidas = [c for c in prog["cams"] if c in self.vistas and c not in vivas]
            # Una cámara que apenas se conecta puede titubear: solo cuenta si ya llevaba 3 segundos estable
            self.vistas |= {n for n in prog["cams"] if t - self.firmes.get(n, t) > 3}
            if not caidas or not self.cfg.d["rescate"] or self.cerrando:
                return
            quedan = [c for c in prog["cams"] if c in vivas] or vivas
            if quedan:
                self._al_aire({"tipo": "completa", "cams": quedan[:1]}, 0)
                self.avisar(f"Se cayó la cámara {caidas[0]}. Rescate: cámara {quedan[0]} al aire", "alerta")
            else:
                self.rescate_de = prog
                self._al_aire({"tipo": self.espera, "cams": []}, 0)
                self.avisar("Ninguna cámara tiene señal. Se puso " + ("Ya volvemos" if self.espera == "volvemos" else "la pausa"), "alerta")

    def avisar(self, texto, nivel="info"):
        texto = self.cfg.ocultar(texto)
        log.info(texto)
        self.n_aviso += 1
        self.avisos = (self.avisos + [{"id": self.n_aviso, "texto": texto, "nivel": nivel, "hora": time.strftime("%H:%M:%S")}])[-30:]

    # ---- vigilancia
    def _vigilar(self):
        cpu0, t0 = self._cpu(), time.monotonic()
        cu, t_ip = {k: 0 for k in "hv"}, 0
        saltados, t_aviso, t_vista = 0, -1e9, time.monotonic() + 8   # al arrancar siempre hay tirones
        while not self.salir.wait(0.1):
            try:
                self._rescatar()
                if self.edicion == "colombia":
                    X = self.cfg.d["co"]
                    if X["rot"] and int(X["rfin"] or 0) and int(X["rfin"]) <= time.time() * 1000:
                        X.update(rot="", rfin="0")
                for k, g in list(self.grabaciones.items()):
                    if g.estado in ("lista", "error") and not g.salir.is_set():
                        g.salir.set()
                        self.avisar(g.detalle or "La grabación se detuvo", "alerta")
                t = time.monotonic()
                tarde, self.mezcla.tarde = self.mezcla.tarde, 0
                s, saltados = self.mezcla.saltados - saltados, self.mezcla.saltados
                if t > t_vista and self.perdidos_ini is None:
                    self.perdidos_ini = self.mezcla.imagenes["h"].perdidos
                if t > t_vista:
                    antes = self.desahogo.nivel
                    if self.desahogo.revisar(t, tarde, s, self.velocidad, self.cfg.d["fresco"]) > antes == 0 and self.hay_publico and not self.cfg.d["fresco"] and t - t_aviso > 300:
                        t_aviso = t
                        self.avisar("El equipo va apretado: los monitores van más despacio para cuidar la transmisión. Lo que sale no baja de calidad")
                if t - t0 >= 2:
                    for k in "hv":
                        n = self.mezcla.imagenes[k].cuadros
                        self.fps_real[k], cu[k] = round((n - cu[k]) / (t - t0), 1), n
                    c = self._cpu()
                    libre = shutil.disk_usage(self.cfg.videos).free / 1e9
                    kbps = sum(self.cfg.d["kbps"][f] + self.cfg.d["kbps"]["audio"] for f in "hv" if self.cfg.d["grabar"][f])
                    self.sistema = {"cpu": round(100 * (c - cpu0) / (t - t0) / (os.cpu_count() or 1), 1),
                                    "disco_gb": round(libre, 1), "horas": round(libre * 8e6 / max(1, kbps) / 3600, 1),
                                    "memoria_mb": self._memoria()}
                    if t - t_ip >= 6:
                        self.ips, t_ip = actual.direcciones_ip(), t
                        self.velocidad = actual.velocidad()
                    cpu0, t0 = c, t
                if self.demo and self.demo.poll() is not None:
                    self.demo = None
            except Exception:
                log.exception("Vigilancia")

    @staticmethod
    def _cpu():
        r = resource.getrusage(resource.RUSAGE_SELF)
        return r.ru_utime + r.ru_stime

    @staticmethod
    def _memoria():
        try:
            with open("/proc/self/statm") as f:
                return int(f.read().split()[1]) * 4096 // 2**20
        except OSError:
            try:
                return int(subprocess.run(["/bin/ps", "-o", "rss=", "-p", str(os.getpid())], capture_output=True, text=True,
                                          timeout=3, **SIN_COPIA).stdout) // 1024
            except (ValueError, OSError, subprocess.SubprocessError):
                return 0

    # ---- latencia y sincronía
    def ip(self):
        ips = self.ips   # la interfaz lo pide varias veces por segundo: se refresca aparte
        e = self.cfg.d["ip"]
        return e if e in ips else (ips[0] if ips else "127.0.0.1")

    def poner_latencia(self, ms):
        self.cfg.d["latencia_srt"] = int(min(2000, max(80, ms)))
        self.cfg.guardar()
        aire = self.camaras_al_aire()
        for c in self.camaras:
            if c.n not in aire or not c.con_senal:
                c.rehacer.set()

    def poner_colchon(self, ms):
        self.margen_ms = int(min(200, max(30, ms)))
        for x in self.camaras:
            x.ajuste.margen = self.margen_ms * MS

    def analisis_latencia(self):
        return latencia.analizar(self)

    def medir_latencia(self, cambios):
        """cambios: [[ns, 0|1], ...] que la interfaz mostró en pantalla."""
        try:
            cambios = [(int(t), int(bool(v))) for t, v in cambios][:200]
        except (TypeError, ValueError):
            raise Aviso("Medición no válida") from None
        t = ahora()
        if len(cambios) < 6 or not t - 60 * SEG < cambios[0][0] <= cambios[-1][0] <= t + SEG:
            raise Aviso("La medición se interrumpió. Intenta de nuevo.")
        self.midiendo_luz = False
        res = {}
        for c in self.camaras:
            if c.con_senal:
                r = latencia.medir(cambios, list(c.luz), c.oido)
                r["retraso"] = self.cfg.d["camaras"][c.n - 1]["retraso"]
                res[c.n] = r
                if r["imagen"] or r["sonido"]:
                    self.medidas[c.n] = r
        return res

    def sincronizar(self):
        fin = ahora() - 300 * MS
        tramos = {}
        for c in self.camaras:
            if c.con_senal:
                x, lleno = c.oido.tramo(fin - 10 * SEG, fin)
                if lleno > .85:
                    tramos[c.n] = x
        r = sincronia.calcular(tramos)
        if r["seguro"]:
            for n, ms in r["retrasos"].items():
                self.cfg.d["camaras"][n - 1]["retraso"] = ms
            self.cfg.guardar()
        return r

    # ---- demo
    def iniciar_demo(self, camaras=None):
        if self.demo and self.demo.poll() is None:
            return
        camaras = camaras or [c.n for c in self.camaras if not c.con_senal]
        if not camaras:
            raise Aviso("Las cuatro cámaras ya tienen señal")
        tam = "960x540" if self.baja else "1280x720"
        self.demo = subprocess.Popen([sys.executable, "-m", "poderoso.demo", "--camaras", ",".join(map(str, camaras)),
                                      "--puerto", str(self.puerto_srt), "--tamano", tam, "--kbps", "1500" if self.baja else "2500"],
                                     stdin=subprocess.DEVNULL, env=actual.entorno_hijo(), **SIN_COPIA)
        self.avisar("Modo demo: cámaras simuladas " + ", ".join(map(str, camaras)))

    def parar_demo(self):
        d, self.demo = self.demo, None
        if d and d.poll() is None:
            d.terminate()
            try:
                d.wait(6)
            except subprocess.TimeoutExpired:
                d.kill()
                d.wait()

    # ---- acciones de la interfaz
    def accion(self, nombre, p):
        f = getattr(self, "a_" + nombre, None) if isinstance(nombre, str) else None
        if f is None:
            raise Aviso("Acción desconocida")
        if not isinstance(p, dict):
            raise Aviso("Datos no válidos")
        try:
            return f(p)
        except (KeyError, TypeError, IndexError):
            raise Aviso("Faltan datos o no son válidos") from None

    def a_previo(self, p):
        with self.candado:
            self.previo = normalizar(p["escena"])
        if self.edicion == "colombia":
            self.mezcla.calentar(self.previo)

    def a_cortar(self, p):
        self.transicion(0)

    def a_fundir(self, p):
        self.transicion(self.cfg.d["fundido"])

    def a_cortinilla(self, p):
        if self.edicion != "colombia" or p["nombre"] not in self.graficas["h"].cort:
            raise Aviso("Esa cortinilla no está en esta edición")
        self.transicion(0, p["nombre"])

    def a_co(self, p):
        """Rótulos, tarjetas y ajustes de la edición Colombia."""
        if self.edicion != "colombia":
            raise Aviso("Esto es de la edición Colombia")
        a = p.get("a")
        if a == "chat":
            self.chat.mirando = time.monotonic() + 6
            return {"mensajes": self.chat.ultimos(40), "error": "" if self.cfg.d["co"]["ej"] == "1" else self.chat.error}
        if a == "clave":
            k = str(p.get("k", "")).strip()
            if k and not re.fullmatch(r"[\w-]{20,80}", k):
                raise Aviso("Esa clave no tiene la forma correcta")
            self.cfg.poner_clave("youtube_api", k)
            return None
        if a == "x" and p.get("vid"):
            p = {**p, "vid": video_id(p["vid"])}
            if not p["vid"]:
                raise Aviso("No reconozco ese enlace de YouTube")
        with self.candado:
            e = colombia.cambiar(self.cfg.d["co"], p)
            if e:
                raise Aviso(e)
            self.cfg.guardar()
        for g in self.graficas.values():
            g.actualizar()

    def a_revisar(self, p):
        """Revisión antes de salir: [nivel (0 bien, 1 mirar, 2 arreglar), tema, detalle]."""
        d, R = self.cfg.d, []
        for c in self.camaras[:2] if self.edicion == "colombia" else self.camaras:
            n = d["camaras"][c.n - 1]["nombre"]
            if c.con_senal:
                R.append([0 if c.fps > 27 else 1, n, f"Llega bien, {c.fps:.0f} cuadros por segundo"])
            elif self.edicion == "colombia" or c.reconexiones:
                R.append([2, n, f"No llega. Revisa la app del iPhone y el puerto {self.puerto_srt + c.n - 1}"])
        if not any(c.con_senal for c in self.camaras):
            R.append([2, "Cámaras", "Ninguna cámara tiene señal"])
        fuentes = [(d["camaras"][c.n - 1]["nombre"], c.oido, d["camaras"][c.n - 1]["silencio"]) for c in self.camaras if c.con_senal]
        if d["mic"]["dispositivo"]:
            fuentes.append(("Micrófono", self.mic.oido, d["mic"]["silencio"]))
        on = [(n, o) for n, o, s in fuentes if not s]
        suena = [n for n, o in on if o.rms > .002]
        R.append([2, "Sonido", "Todo está apagado"] if not on else [2, "Sonido", "Sin señal: habla para probar"] if not suena else
                 [1 if len(on) > 1 else 0, "Sonido", ", ".join(suena) + " con señal" + (". Deja uno solo para evitar eco" if len(on) > 1 else "")])
        f = self.fps_real["h"]
        R.append([0 if f >= 28 else 2, "Rendimiento", f"{f:.0f} cuadros por segundo"])
        g = self.sistema.get("disco_gb", 0)
        R.append([2 if g < 5 else 1 if g < 15 else 0, "Disco", f"{g:.0f} GB libres"])
        R.append([0 if self.grabando() else 1, "Grabación", "Grabando" if self.grabando() else "Lista, sin empezar"])
        con = [x["nombre"] for x in d["destinos"] if self.cfg.claves.get(x["id"])]
        R.append([0, "Destino", ", ".join(con)] if con else [2, "Destino", "Falta poner a dónde transmitir y su clave"])
        lat = [c for c in self.camaras if c.con_senal and ((c.srt or {}).get("latencia") or 0) > 500]
        if lat:
            R.append([1, "Latencia", f"{d['camaras'][lat[0].n - 1]['nombre']} trabaja con más de medio segundo. Abre Latencia"])
        if self.edicion == "colombia" and d["co"]["ej"] == "1":
            R.append([2, "Chat", "Tiene mensajes de ejemplo: quítalos antes del directo"])
        return R

    def a_camara(self, p):
        n = int(p["n"])
        if not 1 <= n <= 4:
            raise Aviso("Cámara desconocida")
        with self.candado:
            cambiar(self.cfg.d["camaras"][n - 1], p["cambios"])
            self.cfg.guardar()
        self.mezcla.aplicar_audio()
        if "vertical" in p["cambios"]:
            self.mezcla.imagenes["v"].reencuadrar()

    def a_mic(self, p):
        with self.candado:
            cambiar(self.cfg.d["mic"], p["cambios"])
            self.cfg.guardar()
        if "dispositivo" in p["cambios"]:
            self.mic.cambio.set()
        self.mezcla.aplicar_audio()

    def a_master(self, p):
        cambiar(self.cfg.d["master"], p["cambios"])
        self.cfg.guardar()
        self.mezcla.aplicar_audio()

    def a_ajustes(self, p):
        c = p["cambios"]
        with self.candado:
            if "latencia_srt" in c:
                self.poner_latencia(int(c.pop("latencia_srt")))
            if c.get("vertical_activa") is False and salud.vertical_en_uso(self):
                raise Aviso("La vertical está saliendo al aire o grabando. Detén eso primero")
            cambiar(self.cfg.d, c, ("fundido", "ip", "vertical_activa", "fresco", "rescate", "kbps", "grabar", "pausa"))
            if c.get("fresco") is False:
                self.desahogo.nivel = 0   # vuelve de una; si el equipo sigue apretado, baja solo otra vez
            self.cfg.guardar()
        if "pausa" in c:
            self.refrescar_fondo()

    def a_salud(self, p):
        return salud.consejos(self)

    def a_colchon(self, p):
        self.poner_colchon(int(p["valor"]))

    def a_grafica(self, p):
        f, k = p["formato"], p["tipo"]
        if f not in ("h", "v") or k not in INICIAL["graficas"]["h"]:
            raise Aviso("Gráfica desconocida")
        with self.candado:
            cambiar(self.cfg.d["graficas"][f][k], {a: b for a, b in p["cambios"].items() if a != "archivo"})
            self.cfg.guardar()
        self.graficas[f].actualizar()
        d = self.cfg.d["graficas"][f][k]
        if p["cambios"].get("visible") and self.graficas[f].r[k].capa is None:
            d["visible"] = False
            raise Aviso({"nombre": "Escribe un nombre o un cargo primero", "logo": "Sube un logo PNG primero",
                         "cintillo": "Escribe el mensaje del cintillo primero"}.get(k, "No se pudo mostrar"))

    def a_copiar_graficas(self, p):
        o, d = ("h", "v") if p["hacia"] == "v" else ("v", "h")
        with self.candado:
            self.cfg.d["graficas"][d] = copy.deepcopy(self.cfg.d["graficas"][o])
            self.cfg.guardar()
        self.graficas[d].actualizar()

    def poner_logo(self, formato, datos):
        import io

        from PIL import Image
        if formato not in ("h", "v"):
            raise Aviso("Formato desconocido")
        try:
            im = Image.open(io.BytesIO(datos), formats=["PNG"])
            if im.width * im.height > 40_000_000:
                raise Aviso("El logo es demasiado grande")
            im = im.convert("RGBA")
        except Aviso:
            raise
        except Exception:
            raise Aviso("Ese archivo no es un PNG válido") from None
        im.thumbnail((1600, 1600))
        nombre = f"logo_{formato}_{secrets.token_hex(4)}.png"
        im.save(self.cfg.ruta(nombre))
        with self.candado:
            g = self.cfg.d["graficas"]
            viejo, g[formato]["logo"]["archivo"] = g[formato]["logo"]["archivo"], nombre
            if viejo and viejo not in (g["h"]["logo"]["archivo"], g["v"]["logo"]["archivo"]):
                try:
                    os.unlink(self.cfg.ruta(os.path.basename(viejo)))
                except OSError:
                    pass
            self.cfg.guardar()
        self.graficas[formato].actualizar()
        self.refrescar_fondo()

    def _destino(self, ident):
        for d in self.cfg.d["destinos"]:
            if d["id"] == ident:
                return d
        raise Aviso("Ese destino ya no existe")

    def a_destino_guardar(self, p):
        url, clave = str(p.get("url", "")).strip()[:500], str(p.get("clave", "")).strip()[:500]
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("rtmp", "rtmps") or not u.hostname or any(c.isspace() for c in url + clave):
            raise Aviso("La dirección debe empezar por rtmp:// o rtmps://")
        partes = [x for x in u.path.split("/") if x]
        if not clave and len(partes) >= 2 and not p.get("id"):
            # Pegaron la dirección completa: el último tramo es la clave
            clave = partes[-1] + ("?" + u.query if u.query else "")
            url = f"{u.scheme}://{u.netloc}/" + "/".join(partes[:-1])
        with self.candado:
            if p.get("id"):
                d = self._destino(p["id"])
                if d["id"] in self.transmisiones:
                    raise Aviso("Detén la transmisión antes de cambiarla")
            else:
                if len(self.cfg.d["destinos"]) >= 8:
                    raise Aviso("Máximo 8 destinos")
                d = {"id": secrets.token_hex(4)}
                self.cfg.d["destinos"].append(d)
            d.update(nombre=str(p.get("nombre") or u.hostname)[:60], url=url, formato="v" if p.get("formato") == "v" else "h")
            if clave:
                self.cfg.poner_clave(d["id"], clave)
            self.cfg.guardar()

    def a_destino_borrar(self, p):
        with self.candado:
            d = self._destino(p["id"])
            if d["id"] in self.transmisiones:
                raise Aviso("Detén la transmisión antes de borrarla")
            self.cfg.d["destinos"].remove(d)
            self.cfg.poner_clave(d["id"], "")
            self.cfg.guardar()

    def a_transmitir(self, p):
        with self.candado:
            d = self._destino(p["id"])
            t = self.transmisiones.get(d["id"])
            if p["activo"]:
                if t:
                    return
                if d["formato"] == "v" and not self.cfg.d["vertical_activa"]:
                    raise Aviso("Activa primero la salida vertical")
                if not self.transmisiones and not self.grabando():
                    self.perdidos_ini = self.mezcla.imagenes["h"].perdidos
                t = self.transmisiones[d["id"]] = Transmision(self, dict(d))
                t.start()
                self.avisar(f"Transmitiendo a {d['nombre']}")
            elif t:
                del self.transmisiones[d["id"]]
                t.cerrar()
                self.avisar(f"Transmisión a {d['nombre']} detenida")

    def grabando(self):
        return any(g.estado == "grabando" for g in self.grabaciones.values())

    def a_grabar(self, p):
        with self.candado:
            if p["activo"]:
                if self.grabando():
                    return
                formatos = [f for f in "hv" if self.cfg.d["grabar"][f]]
                if "v" in formatos and not self.cfg.d["vertical_activa"]:
                    formatos.remove("v")
                if not formatos:
                    raise Aviso("Elige qué grabar en Ajustes: horizontal o vertical")
                if shutil.disk_usage(self.cfg.videos).free < 2e9:
                    raise Aviso("Quedan menos de 2 GB en el disco")
                if any(g.is_alive() for g in self.grabaciones.values()):
                    raise Aviso("Espera a que termine de guardarse la grabación anterior")
                self.grabaciones = {f: Grabacion(self, f) for f in formatos}
                for g in self.grabaciones.values():
                    g.start()
            else:
                for g in self.grabaciones.values():
                    g.cerrar()

    def a_sincronizar(self, p):
        return self.sincronizar()

    def a_demo(self, p):
        if p["activo"]:
            self.iniciar_demo()
        else:
            self.parar_demo()

    def a_carpeta(self, p):
        actual.abrir_carpeta(self.cfg.videos)

    def a_dispositivos(self, p):
        return {"dispositivos": actual.dispositivos_audio(), "texto": actual.TEXTO_MICROFONO}

    def a_latencia_analizar(self, p):
        return self.analisis_latencia()

    def a_latencia_empezar(self, p):
        for c in self.camaras:
            c.luz.clear()
        self.midiendo_luz = True

    def a_latencia_medir(self, p):
        return self.medir_latencia(p["cambios"])

    def a_claude_clave(self, p):
        self.cfg.poner_clave("claude", str(p["clave"]).strip()[:300])

    def a_claude(self, p):
        try:
            return claude.consultar(self, str(p.get("pregunta", "")), bool(p.get("aplicar")), bool(p.get("ver")))
        except RuntimeError as e:
            raise Aviso(str(e)) from None

    def a_diagnostico(self, p):
        r = subprocess.run([sys.executable, "-m", "poderoso", "--diagnostico"] + (["--baja"] if self.baja else []),
                           capture_output=True, text=True, timeout=400, stdin=subprocess.DEVNULL, env=actual.entorno_hijo(), **SIN_COPIA)
        return {"texto": r.stdout.strip() or "No se pudo completar el diagnóstico"}

    def transmitiendo(self):
        """Al aire en algún destino, o reconectando después de haber estado al aire."""
        return any(t.estado == "transmitiendo" or t.cortes > 0 for t in list(self.transmisiones.values()))

    # ---- estado para la interfaz
    def medidores(self):
        f = lambda o: [round(o.pico, 4), round(o.rms, 4)]
        return {"c": [f(c.oido) for c in self.camaras], "mic": f(self.mic.oido), "m": f(self.mezcla.oido)}

    def direccion_srt(self, n):
        return f"srt://{self.ip()}:{self.puerto_srt + n - 1}"

    def larix(self, n):
        q = urllib.parse.quote
        partes = [("conn[][url]", self.direccion_srt(n)), ("conn[][name]", f"{actual.nombre_app()} {n}"), ("conn[][overwrite]", "on"),
                  ("conn[][mode]", "va"), ("conn[][srtmode]", "c"), ("conn[][srtlatency]", str(self.cfg.d["latencia_srt"])),
                  ("enc[vid][res]", "1920x1080"), ("enc[vid][fps]", "30"), ("enc[vid][bitrate]", "6000"),
                  ("enc[vid][format]", "avc"), ("enc[vid][keyframe]", "1"), ("enc[vid][orientation]", "landscape"),
                  ("enc[aud][bitrate]", "128"), ("enc[aud][channels]", "2"), ("enc[aud][samples]", "48000")]
        return "larix://set/v1?" + "&".join(f"{k}={q(v, safe='')}" for k, v in partes)

    def estado(self):
        d, tx = self.cfg.d, dict(self.transmisiones)
        previo = {"h": geometria(self.previo, 1600, 900), "v": geometria(
            self.previo, 720, 1280, {i + 1: c["vertical"] for i, c in enumerate(d["camaras"])})}
        return {
            "version": VERSION, "repo": REPO, "plataforma": actual.NOMBRE, "baja": self.baja,
            "programa": self.programa, "previo": self.previo, "geometria": previo,
            "fundiendo": time.monotonic() < self.fundiendo, "rescate": self.rescate_de is not None,
            "camaras": [{**c.estado(), "lat": latencia.resumen(self, c), "n": c.n, "cfg": d["camaras"][c.n - 1], "url": self.direccion_srt(c.n)} for c in self.camaras],
            "mic": {**d["mic"], "error": self.mic.error}, "master": d["master"], "graficas": d["graficas"],
            "ajustes": {k: d[k] for k in ("fundido", "latencia_srt", "ip", "vertical_activa", "fresco", "rescate", "kbps", "grabar", "pausa")},
            "colchon": self.margen_ms, "edicion": self.edicion,
            "co": {**d["co"], "clave_yt": bool(self.cfg.claves.get("youtube_api")), "ahora": int(time.time() * 1000)} if self.chat else None,
            "destinos": [{**x, "clave": disimular(self.cfg.claves.get(x["id"], "")),
                          "tx": tx[x["id"]].info() if x["id"] in tx else None} for x in list(d["destinos"])],
            "grabacion": {"activa": self.grabando(), "archivos": [g.info() for g in self.grabaciones.values()]},
            "sistema": {**self.sistema, "fps": self.fps_real, "vista": self.desahogo.nivel, "velocidad": self.velocidad,
                        "perdidos": max(0, self.mezcla.imagenes["h"].perdidos - self.perdidos_ini) if self.perdidos_ini is not None else 0, "codificador": self.codificadores["h"].nombre or self.codificadores["v"].nombre},
            "demo": bool(self.demo), "avisos": self.avisos[-8:], "claude": disimular(self.cfg.claves.get("claude", "")),
        }
