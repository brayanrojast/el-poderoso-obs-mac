"""Servidor local de la interfaz: solo 127.0.0.1, sin dependencias. HTTP + WebSocket."""
import base64
import functools
import hashlib
import io
import json
import logging
import os
import struct
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .gst import ahora
from .motor import Aviso
from .plataforma import actual

log = logging.getLogger("poderoso")
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".ttf": "font/ttf", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg"}
EDICION = os.path.join(os.path.dirname(WEB), "ediciones", "colombia")


class Cliente:
    """Una pestaña abierta. Solo se le manda lo más nuevo, y cuando avisa que ya dibujó lo anterior.

    Sin ese aviso, una ventana lenta acumula imágenes viejas y después las pasa todas en cámara rápida."""
    PACIENCIA = 3   # segundos sin aviso para volver a intentar

    def __init__(self, sock):
        self.sock = sock
        self.cond = threading.Condition()
        self.textos, self.imagenes = {}, {}
        self.libre = True
        self.vivo = True

    def texto(self, clase, t):
        """Cada texto trae el estado completo de su clase: el nuevo reemplaza al que no alcanzó a salir."""
        with self.cond:
            self.textos[clase] = t
            self.cond.notify()

    def imagen(self, ident, datos):
        with self.cond:
            self.imagenes[ident] = datos
            self.cond.notify()

    def listo(self):
        with self.cond:
            self.libre = True
            self.cond.notify()

    def enviar(self):
        try:
            while self.vivo:
                with self.cond:
                    self.cond.wait_for(lambda: self.libre or not self.vivo, self.PACIENCIA)
                    if not self.cond.wait_for(lambda: self.textos or self.imagenes or not self.vivo, 5) or not self.vivo:
                        continue
                    tx, self.textos = self.textos, {}
                    im, self.imagenes = self.imagenes, {}
                    self.libre = False
                # La página contesta a la marca de fin cuando terminó de dibujar
                self.sock.sendall(b"".join([_marco(1, t.encode()) for t in tx.values()] + [_marco(2, bytes([i]) + d) for i, d in im.items()]
                                           + [_marco(1, b'{"t":"fin"}')]))
        except OSError:
            pass
        self.vivo = False


@functools.lru_cache(16)
def _qr(texto):
    """Es Python puro y le quita tiempo al video: se hace una vez y con la máscara fija (probar las ocho cuesta el doble)."""
    import segno
    b = io.BytesIO()
    segno.make(texto, error="l", micro=False, mask=2).save(b, kind="svg", scale=4, border=3, dark="#111", light="#fff")
    return b.getvalue()


def _marco(tipo, datos):
    n = len(datos)
    cab = bytes([0x80 | tipo]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536
                                  else bytes([127]) + struct.pack(">Q", n))
    return cab + datos


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64   # con 5, un navegador que pide varias cosas a la vez espera 1 s o más por cada una

    def __init__(self, motor, puerto):
        super().__init__(("127.0.0.1", puerto), Manejador)
        self.motor = motor
        self.puerto = self.server_address[1]
        self.clientes = []
        self.candado = threading.Lock()
        motor.publico = self._imagen
        threading.Thread(target=self._difundir, daemon=True, name="difusion").start()

    def _imagen(self, ident, datos):
        for c in self.clientes:
            c.imagen(ident, datos)

    def _difundir(self):
        n = 0
        while True:
            time.sleep(1 / 15)
            with self.candado:
                self.clientes = [c for c in self.clientes if c.vivo]
            cl = self.clientes
            self.motor.hay_publico = bool(cl)
            if not cl:
                continue
            n += 1
            try:
                t = json.dumps({"t": "m", **self.motor.medidores()})
                e = json.dumps({"t": "e", **self.motor.estado()}, ensure_ascii=False) if n % 4 == 0 else None
            except Exception:
                log.exception("Estado")
                continue
            for c in cl:
                c.texto("m", t)
                if e:
                    c.texto("e", e)

    def handle_error(self, request, client_address):
        pass


class Manejador(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "PoderosoOBS"
    sys_version = ""
    timeout = 60

    def log_message(self, *a):
        pass

    # ---- seguridad: nadie más que esta interfaz
    def _permitido(self, escribir=False):
        p = self.server.puerto
        hosts = {f"127.0.0.1:{p}", f"localhost:{p}"}
        if self.headers.get("Host", "") not in hosts:
            return False
        o = self.headers.get("Origin")
        if o is not None and o not in {"http://" + h for h in hosts}:
            return False
        sitio = self.headers.get("Sec-Fetch-Site")
        if sitio is not None and sitio not in ("same-origin", "none"):
            return False
        # Un formulario de otra página no puede poner esta cabecera
        return not escribir or self.headers.get("X-Poderoso") == "1"

    def _en_panel(self, ruta):
        """Solo la página, solo para mostrarla en el marco del panel de "OS". Órdenes, estado y WebSocket no pasan por aquí."""
        return bool(actual.panel() and ruta in ("/", "/index.html") and self.headers.get("Host") == f"127.0.0.1:{self.server.puerto}"
                    and self.headers.get("Origin") is None and self.headers.get("Sec-Fetch-Site") == "same-site"
                    and self.headers.get("Sec-Fetch-Dest") == "iframe")

    def _responder(self, codigo, tipo, datos, extra=()):
        # Quién puede incrustarla lo hace cumplir el navegador con frame-ancestors
        panel = actual.panel() if urllib.parse.urlsplit(self.path).path in ("/", "/index.html") else None
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if not panel:
            self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
                         f"connect-src 'self' ws://127.0.0.1:{self.server.puerto} ws://localhost:{self.server.puerto}; frame-ancestors {panel or "'none'"}")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(datos)

    def _json(self, codigo, obj):
        self._responder(codigo, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False).encode())

    def do_GET(self):
        ruta = urllib.parse.urlsplit(self.path).path
        if not self._permitido() and not self._en_panel(ruta):
            self.close_connection = True
            return self._json(403, {"error": "Petición rechazada"})
        m = self.server.motor
        if ruta == "/salud":
            vivo = time.monotonic() - m.mezcla.t_cuadro < 5
            return self._json(200 if vivo else 503, {"estado": "bien" if vivo else "sin imagen", "version": m.estado()["version"],
                                                     "fps": m.fps_real["h"], "camaras": sum(c.con_senal for c in m.camaras),
                                                     "interfaz": len(self.server.clientes),
                                                     "transmitiendo": bool(m.transmitiendo()), "grabando": bool(m.grabando())})
        if ruta == "/ws":
            return self._ws()
        if ruta == "/api/estado":
            return self._json(200, m.estado())
        if ruta == "/api/reloj":
            return self._json(200, {"ns": ahora()})
        if ruta in ("/api/imagen/h.jpg", "/api/imagen/v.jpg"):
            j = m.monitores[ruta[12]].ultima
            return self._responder(200, "image/jpeg", j) if j else self._json(404, {"error": "Aún no hay imagen"})
        if ruta.startswith("/qr/") and ruta[4:] in ("1.svg", "2.svg", "3.svg", "4.svg"):
            return self._responder(200, "image/svg+xml", _qr(m.larix(int(ruta[4]))))
        if ruta.startswith("/co/marco/") and m.edicion == "colombia":
            d = m.graficas["h"].marcos.get(ruta[10:-4])
            if not d:
                return self._json(404, {"error": "No existe"})
            b = io.BytesIO()
            d[1].resize((960, 540)).save(b, "PNG", compress_level=1)
            return self._responder(200, "image/png", b.getvalue())
        if ruta.startswith("/co/"):
            r = os.path.join(EDICION, os.path.basename(ruta)) if m.edicion == "colombia" else ""
        elif ruta.startswith("/logo/") and ruta[6:] in ("h", "v"):
            a = m.cfg.d["graficas"][ruta[6:]]["logo"]["archivo"]
            r = m.cfg.ruta(os.path.basename(a)) if a else ""
        else:
            r = os.path.realpath(os.path.join(WEB, ruta.lstrip("/") or "index.html"))
            if not r.startswith(os.path.realpath(WEB) + os.sep):
                r = ""
        ext = os.path.splitext(r)[1]
        if not r or ext not in TIPOS or not os.path.isfile(r):
            return self._json(404, {"error": "No existe"})
        with open(r, "rb") as f:
            self._responder(200, TIPOS[ext], f.read())

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not self._permitido(True) or not 0 <= n <= 12_000_000:
            self.close_connection = True
            return self._json(403, {"error": "Petición rechazada"})
        cuerpo = self.rfile.read(n)
        u = urllib.parse.urlsplit(self.path)
        m = self.server.motor
        try:
            if u.path == "/api/logo":
                m.poner_logo(urllib.parse.parse_qs(u.query).get("formato", ["h"])[0], cuerpo)
                return self._json(200, {"ok": True})
            if u.path != "/api/accion":
                return self._json(404, {"error": "No existe"})
            d = json.loads(cuerpo)
            if not isinstance(d, dict):
                raise Aviso("Datos no válidos")
            r = m.accion(d.get("accion"), d.get("datos") or {})
            self._json(200, {"ok": True, "resultado": r})
        except Aviso as e:
            self._json(400, {"error": m.cfg.ocultar(e)})
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json(400, {"error": "Datos no válidos"})
        except ValueError as e:
            self._json(400, {"error": m.cfg.ocultar(e)})
        except Exception:
            log.exception("Acción")
            self._json(500, {"error": "Algo falló; mira el registro"})

    # ---- WebSocket
    def _ws(self):
        k = self.headers.get("Sec-WebSocket-Key")
        if not k or self.headers.get("Upgrade", "").lower() != "websocket" or self.headers.get("Origin") is None:
            return self._json(400, {"error": "Se esperaba WebSocket"})
        acepta = base64.b64encode(hashlib.sha1((k + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Accept: {acepta}\r\n\r\n").encode())
        self.wfile.flush()
        self.close_connection = True
        self.connection.settimeout(None)
        c = Cliente(self.connection)
        with self.server.candado:
            self.server.clientes = self.server.clientes + [c]
        c.texto("e", json.dumps({"t": "e", **self.server.motor.estado()}, ensure_ascii=False))
        threading.Thread(target=c.enviar, daemon=True).start()
        try:
            while c.vivo:
                a = self.rfile.read(2)
                if len(a) < 2:
                    break
                n = a[1] & 127
                if n == 126:
                    n = struct.unpack(">H", self.rfile.read(2))[0]
                elif n == 127:
                    break
                if not a[1] & 128:
                    break
                self.rfile.read(4 + n)
                if a[0] & 15 == 8:
                    break
                c.listo()
        except OSError:
            pass
        finally:
            c.vivo = False
            with c.cond:
                c.cond.notify()
