"""Cámaras SRT simuladas: se conectan a la app igual que un iPhone. Corre en otro proceso.

Todas emiten el mismo sonido con un retraso conocido, y un destello con pitido cada
2 segundos, para comprobar sincronía. No son personas ni marcas: solo patrones.
"""
import argparse
import os
import signal
import threading
import time

import numpy as np

RETRASOS = {1: 0, 2: 180, 3: 90, 4: 260}   # ms que "llega tarde" el sonido y la imagen
COLORES = {1: ((36, 74, 110), (228, 168, 72)), 2: ((92, 46, 40), (236, 214, 178)),
           3: ((30, 84, 70), (240, 240, 232)), 4: ((74, 56, 104), (150, 214, 220))}
TASA = 48000


def sonido(t0, n):
    """Sonido común y determinista: ruido con sílabas irregulares y un pitido cada 2 s."""
    i = np.arange(t0, t0 + n)
    t = i / TASA
    bloque = i // 4800
    r = np.sin(bloque * 12.9898) * 43758.5453
    amp = (r - np.floor(r)) ** 2 * .16
    x = np.sin(i * 78.233 + np.sin(i * .37) * 11) * 43758.5453
    ruido = (x - np.floor(x)) * 2 - 1
    f0 = 140 + 90 * ((np.sin(bloque * 4.1) + 1) / 2)
    y = amp * (.35 * ruido + .65 * np.sin(2 * np.pi * f0 * t) * np.sin(2 * np.pi * 730 * t))
    y += np.where((t % 2) < .06, .35 * np.sin(2 * np.pi * 1000 * t), 0)
    return y.astype(np.float32)


class CamaraDemo:
    def __init__(self, n, host, puerto, w, h, fps, kbps, latencia):
        from .gst import AUDIO_CAPS, SEG, Gst, codificador_disponible, crear, desc_codificador, video_caps
        from PIL import Image, ImageDraw
        from .graficas import fuente, nv12
        self.Gst, self.SEG = Gst, SEG
        self.n, self.w, self.h, self.fps = n, w, h, fps
        cod = codificador_disponible()
        enc = desc_codificador(cod, kbps, fps)
        if cod == "x264enc":
            enc = enc.replace("speed-preset=veryfast", "speed-preset=ultrafast").replace("threads=0", "threads=1")
        fondo, tinta = COLORES[n]
        im = Image.new("RGB", (w, h), fondo)
        d = ImageDraw.Draw(im)
        for k in range(12):
            d.polygon([(w * (k / 6 - .6), h), (w * (k / 6 - .45), h), (w * (k / 6 + .05), 0), (w * (k / 6 - .1), 0)],
                      tuple(int(c * (1.12 if k % 2 else .9)) for c in fondo))
        d.text((w * .5, h * .44), str(n), tinta, fuente(h * .55), anchor="mm")
        d.text((w * .5, h * .8), f"CÁMARA DE PRUEBA {n}", tinta, fuente(h * .07, "SemiBold"), anchor="mm")
        self.base = nv12(im)
        self.pipe = crear(
            f"appsrc name=v is-live=true format=time caps=\"{video_caps(w, h, fps)}\" ! queue ! {enc} ! h264parse config-interval=-1 ! mux. "
            f"appsrc name=a is-live=true format=time caps=\"{AUDIO_CAPS}\" ! queue ! audioconvert ! avenc_aac bitrate=128000 ! aacparse ! mux. "
            f"mpegtsmux name=mux alignment=7 ! queue ! srtsink name=s uri=\"srt://{host}:{puerto}?mode=caller\" latency={latencia} "
            "sync=false async=false wait-for-connection=false")

    def cuadro(self, k):
        w, h = self.w, self.h
        f = self.base.copy()
        Y = f[:w * h].reshape(h, w)
        a = h // 14
        x = int((k * (3 + self.n) * w / 960) % (w - a)) // 2 * 2
        Y[int(h * .9) - a // 2:int(h * .9) + a // 2, x:x + a] = 225
        s = (k / self.fps) % 2
        Y[h // 20:h // 20 + a * 2, w // 24:w // 24 + a * 2] = 235 if s < .1 else 40
        # Barra de segundos: da vida a la imagen y deja ver congelamientos
        Y[-h // 60:, :int(w * s / 2)] = 235
        return f.tobytes()

    def correr(self, salir):
        from .gst import PRIMA_AAC, ahora
        Gst, SEG = self.Gst, self.SEG
        v, a = self.pipe.get_by_name("v"), self.pipe.get_by_name("a")
        self.pipe.set_state(Gst.State.PLAYING)
        ret = RETRASOS[self.n] / 1000
        t0 = time.time()
        g0 = ahora()
        # Todas las cámaras comparten la hora del equipo: la misma escena vista a la vez
        k = 0
        muestras = int(TASA / self.fps)
        while not salir.is_set():
            obj = k / self.fps
            esperar = obj - (time.time() - t0)
            if esperar > 0:
                time.sleep(esperar)
            escena = t0 + obj - ret
            kv = int(round((escena % 3600) * self.fps))
            pts = g0 + int(obj * SEG)
            for src, datos, dur in ((v, self.cuadro(kv), SEG // self.fps),
                                    (a, np.repeat(sonido(int(round((escena % 3600) * TASA)), muestras)[:, None], 2, 1).tobytes(),
                                     SEG // self.fps)):
                b = Gst.Buffer.new_wrapped(datos)
                b.pts, b.duration = pts - (PRIMA_AAC if src is a else 0), dur
                src.emit("push-buffer", b)
            k += 1
            m = self.pipe.get_bus().pop_filtered(Gst.MessageType.ERROR)
            if m:
                break
        self.pipe.set_state(Gst.State.NULL)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--camaras", default="1,2,3,4")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--puerto", type=int, default=9001)
    p.add_argument("--tamano", default="1280x720")
    p.add_argument("--kbps", type=int, default=2500)
    p.add_argument("--latencia", type=int, default=120)
    a = p.parse_args(argv)
    # Hereda lo que la app tenía abierto: sin cerrarlo retendría los puertos SRT de las cámaras
    os.closerange(3, 4096)
    w, h = map(int, a.tamano.split("x"))
    salir = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: salir.set())

    def una(n):
        while not salir.is_set():
            try:
                CamaraDemo(n, a.host, a.puerto + n - 1, w, h, 30, a.kbps, a.latencia).correr(salir)
            except Exception as e:
                print("demo:", e, flush=True)
            salir.wait(1)
    hilos = [threading.Thread(target=una, args=(int(n),), daemon=True) for n in a.camaras.split(",")]
    for x in hilos:
        x.start()
    # Si la app se cierra de golpe, las cámaras simuladas también
    padre = os.getppid()
    while not salir.wait(1):
        if os.getppid() != padre:
            break
    salir.set()
    for x in hilos:
        x.join(3)


if __name__ == "__main__":
    main()
