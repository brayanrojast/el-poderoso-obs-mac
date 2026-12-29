"""Prueba completa en Linux, solo en 127.0.0.1: RTMP con caída, cámara que se va, grabación y MP4.

Uso: python pruebas/integracion.py   (necesita ffmpeg y ffprobe; deja todo borrado al terminar)
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"]
PUERTO, SRT, RTMP = 8811, 9101, 19350
B = f"http://127.0.0.1:{PUERTO}"
T = tempfile.mkdtemp(prefix="poderoso_")
fallas, procesos = [], []


def estado():
    return json.load(urllib.request.urlopen(B + "/api/estado", timeout=5))


def accion(nombre, /, **d):
    r = urllib.request.Request(B + "/api/accion", json.dumps({"accion": nombre, "datos": d}).encode(), {"X-Poderoso": "1"})
    return json.load(urllib.request.urlopen(r, timeout=30)).get("resultado")


def probar(nombre, bien, detalle=""):
    print(("BIEN  " if bien else "FALLA ") + nombre + (f": {detalle}" if detalle != "" else ""), flush=True)
    if not bien:
        fallas.append(nombre)


def esperar(f, seg):
    t = time.monotonic()
    while time.monotonic() - t < seg:
        try:
            if f():
                return round(time.monotonic() - t, 1)
        except (OSError, KeyError):
            pass
        time.sleep(0.1)
    return None


def lanzar(*cmd, **k):
    p = subprocess.Popen(cmd, cwd=RAIZ, stdin=subprocess.DEVNULL, **k)
    procesos.append(p)
    return p


def parar(p, s=signal.SIGTERM):
    if p.poll() is None:
        p.send_signal(s)
        try:
            p.wait(70)
        except subprocess.TimeoutExpired:
            p.kill()


def servidor(puerto, salida):
    return lanzar("ffmpeg", "-loglevel", "error", "-y", "-listen", "1", "-i", f"rtmp://127.0.0.1:{puerto}/live/prueba-clave",
                  "-c", "copy", "-f", "flv", salida, stderr=subprocess.DEVNULL)


def camara(n):
    return lanzar(sys.executable, "-m", "poderoso.demo", "--camaras", str(n), "--puerto", str(SRT), "--tamano", "960x540", "--kbps", "1500")


def ffprobe(f):
    return json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", f],
                                     capture_output=True, text=True).stdout)


def sincronia(f):
    """Diferencia entre el destello y el pitido que emiten a la vez las cámaras simuladas."""
    v = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-an", "-vf", "crop=40:40:50:36,scale=1:1,format=gray", "-fps_mode", "passthrough",
                        "-f", "rawvideo", "-"], capture_output=True).stdout
    pts = [float(x.strip(",")) for x in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pts_time",
                                             "-of", "csv=p=0"] + [f], capture_output=True, text=True).stdout.split()]
    a = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-vn", "-af", "aresample=8000:async=1:first_pts=0", "-ac", "1", "-f", "f32le", "-"],
                                     capture_output=True).stdout, np.float32)
    y = np.frombuffer(v, np.uint8).astype(float)
    n = min(len(y), len(pts))
    on = [pts[i] for i in range(1, n) if y[i] > 150 >= y[i - 1]]
    e = np.abs(np.convolve(a * np.exp(-2j * np.pi * 1000 * np.arange(len(a)) / 8000), np.ones(80) / 80, "same"))
    u = e > .07
    au = [i / 8000 for i in np.flatnonzero(u[1:] & ~u[:-1])]
    d = [min((x - t for x in au), key=abs) for t in on if au]
    return [round(x * 1000) for x in d if abs(x) < .5], np.diff(pts[:n])


def main():
    vid = os.path.join(T, "videos")
    amb = dict(os.environ, OBS_DATOS=os.path.join(T, "datos"), OBS_VIDEOS=vid)
    app = lanzar(sys.executable, "-m", "poderoso", "--baja", "--puerto", str(PUERTO), "--puerto-srt", str(SRT), "--host-srt", "127.0.0.1",
                 env=amb, stdout=subprocess.DEVNULL, stderr=open(os.path.join(T, "app.log"), "w"))
    probar("La consola responde en /salud", esperar(lambda: urllib.request.urlopen(B + "/salud").status == 200, 25) is not None)
    c1, _ = camara(1), camara(2)
    t = esperar(lambda: all(c["senal"] and c["fps"] > 25 for c in estado()["camaras"][:2]), 20)
    probar("Dos cámaras SRT conectadas", t is not None, f"{t} s")
    s1, _s2 = servidor(RTMP, T + "/h1.flv"), servidor(RTMP + 1, T + "/v.flv")
    for i, f in enumerate("hv"):
        accion("destino_guardar", nombre="Local " + f, url=f"rtmp://127.0.0.1:{RTMP + i}/live", clave="prueba-clave", formato=f)
    for d in estado()["destinos"]:
        probar(f"La clave de {d['nombre']} no se muestra", "prueba-clave" not in json.dumps(d))
        accion("transmitir", id=d["id"], activo=True)
    accion("grabar", activo=True)
    t0 = time.monotonic()
    tx = lambda i: estado()["destinos"][i]["tx"]["estado"]
    t = esperar(lambda: tx(0) == tx(1) == "transmitiendo", 20)
    probar("Dos transmisiones a la vez", t is not None, f"{t} s")
    time.sleep(6)

    s1.kill()
    s1.wait()
    t = esperar(lambda: tx(0) == "reconectando", 12)
    probar("Detecta que el servidor cayó", t is not None, f"{t} s")
    e = estado()
    probar("La grabación y la otra transmisión siguen", e["grabacion"]["activa"] and tx(1) == "transmitiendo")
    time.sleep(3)
    servidor(RTMP, T + "/h2.flv")
    t = esperar(lambda: tx(0) == "transmitiendo", 20)
    probar("Reconecta sola", t is not None, f"{t} s")

    parar(c1, signal.SIGKILL)
    t = esperar(lambda: estado()["programa"] == {"tipo": "completa", "cams": [2]}, 8)
    probar("Rescate al caerse la cámara al aire", t is not None, f"{t} s")
    camara(1)
    t = esperar(lambda: estado()["camaras"][0]["senal"] and estado()["camaras"][0]["fps"] > 25, 25)
    probar("La cámara vuelve sola", t is not None, f"{t} s")
    accion("previo", escena={"tipo": "completa", "cams": [1]})
    accion("fundir")
    time.sleep(6)
    e = estado()
    probar("Cuadros por segundo del programa", e["sistema"]["fps"]["h"] >= 28, e["sistema"]["fps"])
    grabado = time.monotonic() - t0
    accion("grabar", activo=False)
    t = esperar(lambda: all(a["estado"] == "lista" for a in estado()["grabacion"]["archivos"]), 30)
    probar("La grabación pasó a MP4", t is not None, f"{t} s")
    parar(app)
    probar("La app cierra bien", app.returncode == 0)

    mp4 = [x for x in os.listdir(vid) if x.endswith(".mp4")]
    probar("Queda un MP4 y ningún MKV", len(mp4) == 1 and len(os.listdir(vid)) == 1, os.listdir(vid))
    f = os.path.join(vid, mp4[0])
    i = ffprobe(f)
    dur = float(i["format"]["duration"])
    probar("Duración completa a pesar de la caída", abs(dur - grabado) < 2.5, f"{dur:.1f} s de {grabado:.1f} s")
    v = next(s for s in i["streams"] if s["codec_type"] == "video")
    a = next(s for s in i["streams"] if s["codec_type"] == "audio")
    probar("H.264 sin cuadros B y AAC", v["codec_name"] == "h264" and v["has_b_frames"] == 0 and a["codec_name"] == "aac",
           f"{v['width']}x{v['height']} {v['avg_frame_rate']}")
    difs, saltos = sincronia(f)
    probar("Imagen y sonido juntos", len(difs) >= 5 and abs(np.median(difs)) <= 60, f"mediana {np.median(difs) if difs else '?'} ms en {len(difs)} destellos {difs}")
    probar("Sin huecos en el video", saltos.max() < .11, f"mayor salto {saltos.max() * 1000:.0f} ms, a los {saltos[:saltos.argmax()].sum():.1f} s")
    w = next(s for s in ffprobe(T + "/v.flv")["streams"] if s["codec_type"] == "video")
    probar("La vertical llegó vertical", w["height"] > w["width"], f"{w['width']}x{w['height']}")
    probar("Lo transmitido tras reconectar se puede ver", os.path.getsize(T + "/h2.flv") > 200000)
    with open(os.path.join(T, "app.log")) as r:
        reg = r.read()
    probar("Ninguna clave en el registro", "prueba-clave" not in reg)
    probar("Archivo de claves privado", oct(os.stat(os.path.join(T, "datos", "claves.json")).st_mode & 0o777) == "0o600")
    probar("Sin errores internos", "Traceback" not in reg and "ERROR" not in reg)
    if fallas:
        print(reg[-3000:])


try:
    main()
except Exception:
    fallas.append("excepción")
    import traceback
    traceback.print_exc()
    print(open(os.path.join(T, "app.log")).read()[-2500:])
finally:
    for p in procesos:
        if p.poll() is None:
            p.kill()
    if os.environ.get("CONSERVAR"):
        print("Archivos en", T)
    else:
        shutil.rmtree(T, ignore_errors=True)
print("RESULTADO:", "todo bien" if not fallas else f"{len(fallas)} fallas: {fallas}")
sys.exit(bool(fallas))
