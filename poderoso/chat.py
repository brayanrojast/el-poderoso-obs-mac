"""Chat de YouTube con la API oficial (clave del usuario). Solo consulta mientras hace falta: cada consulta gasta cupo."""
import json
import logging
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("poderoso")
BASE = "https://www.googleapis.com/youtube/v3/"
EJEMPLO = [("Persona uno", "Mensaje de ejemplo"), ("Persona dos", "Mensaje de ejemplo un poco más largo para ver los renglones"),
           ("Persona tres", "Así se ven los comentarios del público"), ("Persona cuatro", "Mensaje de ejemplo"),
           ("Persona cinco", "Este es el último mensaje de ejemplo")]


def video_id(t):
    t = str(t).strip()
    m = re.search(r"(?:v=|youtu\.be/|/live/|/video/)([\w-]{11})", t) or re.fullmatch(r"([\w-]{11})", t)
    return m[1] if m else ""


def _ssl():
    c = ssl.create_default_context()
    if not c.cert_store_stats()["x509_ca"] and os.path.exists("/etc/ssl/cert.pem"):
        c.load_verify_locations("/etc/ssl/cert.pem")
    return c


class Chat(threading.Thread):
    def __init__(self, motor):
        super().__init__(daemon=True, name="chat")
        self.m = motor
        self.mensajes, self.error, self.mirando = [], "", 0
        self.vid = self.chat = self.token = ""
        self.ejemplo = [{"id": f"e{i}", "n": n, "m": m} for i, (n, m) in enumerate(EJEMPLO)]
        self.salir = threading.Event()

    def ultimos(self, n):
        return (self.ejemplo if self.m.cfg.d["co"]["ej"] == "1" else self.mensajes)[-n:]

    def hace_falta(self):
        X, t = self.m.cfg.d["co"], self.m.programa["tipo"]
        return time.monotonic() < self.mirando or t == "chat" or X["chat"] == "1"

    def _pedir(self, ruta, **q):
        r = urllib.request.Request(BASE + ruta + "?" + urllib.parse.urlencode(q), headers={"X-Goog-Api-Key": self.m.cfg.claves["youtube_api"]})
        with urllib.request.urlopen(r, timeout=10, context=_ssl()) as f:
            return json.load(f)

    def _vuelta(self):
        """Una consulta; devuelve los segundos hasta la siguiente."""
        if not self.chat:
            d = self._pedir("videos", part="liveStreamingDetails", id=self.vid)
            self.chat = ((d.get("items") or [{}])[0].get("liveStreamingDetails") or {}).get("activeLiveChatId", "")
            self.error = "" if self.chat else "Ese directo todavía no tiene chat activo."
            return 0.5 if self.chat else 15
        q = {"part": "snippet,authorDetails", "maxResults": 200, "liveChatId": self.chat}
        if self.token:
            q["pageToken"] = self.token
        self._leer(self._pedir("liveChat/messages", **q))
        return max(8, self.espera)

    def _leer(self, d):
        self.token, self.error = d.get("nextPageToken", ""), ""
        self.espera = (d.get("pollingIntervalMillis") or 0) / 1000
        for x in d.get("items") or []:
            s = x.get("snippet") or {}
            m = str(s.get("displayMessage") or "").strip()
            if m and s.get("type") in ("textMessageEvent", "superChatEvent"):
                self.mensajes.append({"id": str(x.get("id")), "n": str((x.get("authorDetails") or {}).get("displayName", ""))[:60],
                                      "m": m[:300], "super": s["type"] == "superChatEvent"})
        self.mensajes = self.mensajes[-60:]

    def run(self):
        while not self.salir.wait(.5):
            v = self.m.cfg.d["co"]["vid"]
            if v != self.vid:
                self.vid, self.chat, self.token, self.mensajes, self.error = v, "", "", [], ""
            if not self.hace_falta():
                continue
            if not self.m.cfg.claves.get("youtube_api") or not v:
                self.error = "Falta la clave de YouTube Data API v3." if v else "Falta el enlace del directo."
                continue
            try:
                espera = self._vuelta()
            except urllib.error.HTTPError as e:
                try:
                    t = json.dumps(json.load(e))
                except ValueError:
                    t = ""
                espera = 30
                if "pageToken" in t:
                    self.token = ""
                if "liveChat" in t:
                    self.chat = ""
                self.error = ("Se acabó el cupo de hoy de la clave de YouTube." if "quota" in t.lower() else
                              "La clave de YouTube no sirve." if "API key" in t or "keyInvalid" in t else
                              "Falta activar YouTube Data API v3 en Google Cloud." if "accessNotConfigured" in t or "SERVICE_DISABLED" in t else
                              "El chat de ese directo no está activo." if "liveChat" in t else "YouTube no dejó leer el chat.")
            except (OSError, ValueError):
                self.error, espera = "No se pudo consultar YouTube.", 10
            fin = time.monotonic() + espera
            while time.monotonic() < fin and not self.salir.wait(.5) and self.vid == self.m.cfg.d["co"]["vid"]:
                pass
