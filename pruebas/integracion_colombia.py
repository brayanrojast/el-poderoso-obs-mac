"""Prueba de la edición Colombia en Linux, solo en 127.0.0.1: escenas, cortinillas, entradas con sonido, rótulos y grabación.

Uso: python pruebas/integracion_colombia.py   (necesita ffmpeg y ffprobe; deja todo borrado al terminar)
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"]
PUERTO, SRT = 8812, 9111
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


def ffprobe(f):
    return json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", f],
                                     capture_output=True, text=True).stdout)


def cuadro(f, t, ancho=64, alto=36):
    d = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", f, "-frames:v", "1", "-vf", f"scale={ancho}:{alto}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True).stdout
    return np.frombuffer(d, np.uint8).reshape(alto, ancho, 3).astype(int)


def volumen(f, t, d):
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-t", str(d), "-i", f, "-vn", "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                                     capture_output=True).stdout, np.float32)
    return 20 * np.log10(max(1e-6, float(np.sqrt(np.mean(x ** 2)))))


def main():
    vid = os.path.join(T, "videos")
    amb = dict(os.environ, OBS_DATOS=os.path.join(T, "datos"), OBS_VIDEOS=vid)
    app = lanzar(sys.executable, "-m", "poderoso", "--edicion", "colombia", "--baja", "--demo", "--camaras-demo", "1,2", "--puerto", str(PUERTO),
                 "--puerto-srt", str(SRT), "--host-srt", "127.0.0.1", env=amb, stdout=subprocess.DEVNULL, stderr=open(os.path.join(T, "app.log"), "w"))
    t = esperar(lambda: all(c["senal"] and c["fps"] > 25 for c in estado()["camaras"][:2]), 30)
    probar("La edición arranca con dos cámaras", t is not None and estado()["edicion"] == "colombia", f"{t} s")
    time.sleep(3.5)
    accion("grabar", activo=True)
    esperar(lambda: estado()["grabacion"]["activa"], 5)
    t0 = time.monotonic()
    accion("co", **{"a": "x", "ej": "1", "von": "0", "temas": "Uno\nDos"})
    marcas, lentos = {}, []

    def ir(tipo, modo, cams=(1, 2), seg=3.6, **k):
        accion("previo", escena={"tipo": tipo, "cams": list(cams)})
        time.sleep(.6)  # lo que tarda una persona en pulsar el corte
        accion(modo, **k)
        time.sleep(seg)
        marcas[tipo] = time.monotonic() - t0
        e = estado()
        lentos.append(min(e["sistema"]["fps"].values()))
        probar(f"{tipo} al aire", e["programa"]["tipo"] == tipo, e["sistema"]["fps"])

    ir("comienza", "cortar", ())
    ir("arpa", "fundir", (), 4.5)
    ir("completa", "cortinilla", (1,), nombre="hojas")
    accion("co", a="rot", v="p1")
    time.sleep(1.5)
    marcas["rotulo"] = time.monotonic() - t0
    ir("marcos", "cortinilla", nombre="colibri")
    ir("chat", "fundir", (1,))
    # Cambios muy seguidos: no puede quedarse pegado ni perder la última orden
    for i in range(8):
        accion("previo", escena={"tipo": ("marcos", "completa", "volvemos", "chat")[i % 4], "cams": [1, 2]})
        accion(("cortar", "cortinilla", "fundir")[i % 3], **({"nombre": "hojas"} if i % 3 == 1 else {}))
        time.sleep(.25)
    ir("gracias", "cortinilla", (), 4, nombre="hojas")
    grabado = time.monotonic() - t0
    accion("grabar", activo=False)
    probar("La grabación pasó a MP4", esperar(lambda: all(a["estado"] == "lista" for a in estado()["grabacion"]["archivos"]), 30) is not None)
    # En equipos sin aceleración se decodifican a la vez dos videos de 1080p y dos cámaras: se tolera un bache corto
    probar("Cuadros por segundo en las escenas", np.median(lentos) >= 27 and min(lentos) >= 15, lentos)
    parar(app)
    probar("La app cierra bien", app.returncode == 0)

    f = os.path.join(vid, next(x for x in os.listdir(vid) if x.endswith(".mp4")))
    dur = float(ffprobe(f)["format"]["duration"])
    probar("Duración completa", abs(dur - grabado) < 2.5, f"{dur:.1f} s de {grabado:.1f} s")
    d = dur - grabado  # la grabación puede empezar un poco antes o después
    c = {k: cuadro(f, v + d - .4) for k, v in marcas.items()}
    crema = lambda x: (x.min(1) > 200).mean()
    azul = lambda x: (x[..., 2] > x[..., 0] + 25).mean()
    verde = lambda x: ((x[..., 1] > x[..., 0] + 8) & (x[..., 1] >= x[..., 2]) & (x.sum(2) < 260)).mean()
    probar("Ya comienza: tarjeta crema sobre hojas", crema(c["comienza"].reshape(-1, 3)) > .3 and verde(c["comienza"]) > .08, round(crema(c["comienza"].reshape(-1, 3)), 2))
    probar("General: la cámara llena el cuadro", azul(c["completa"]) > .7, round(azul(c["completa"]), 2))
    probar("El rótulo aparece abajo a la izquierda", verde(c["rotulo"][27:31, 8:26]) > .4 and verde(c["completa"][27:31, 8:26]) < .1,
           (round(verde(c["rotulo"][27:31, 8:26]), 2), round(verde(c["completa"][27:31, 8:26]), 2)))
    probar("Dos con marco: hojas alrededor de las cámaras", verde(c["marcos"][24:, :30]) > .3 and azul(c["marcos"][9:22, 3:29]) > .5)
    probar("Gracias: tarjeta final", crema(c["gracias"].reshape(-1, 3)) > .3)
    va, vc = volumen(f, marcas["arpa"] + d - 2.5, 2), volumen(f, marcas["comienza"] + d - 1.5, 1.2)
    probar("La entrada suena y Ya comienza calla las cámaras", va > -45 and vc < -60, f"{va:.0f} dB y {vc:.0f} dB")
    pts = [float(x.strip(",")) for x in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts_time", "-of", "csv=p=0", f],
                                                       capture_output=True, text=True).stdout.split()]
    s = np.diff(sorted(pts))
    probar("Sin huecos largos en el video", s.max() < .6, f"mayor salto {s.max() * 1000:.0f} ms, en el segundo {sorted(pts)[int(s.argmax())]:.1f}; escenas {({k: round(v, 1) for k, v in marcas.items()})}")
    with open(os.path.join(T, "app.log")) as r:
        reg = r.read()
    probar("Sin errores internos", "Traceback" not in reg and "ERROR" not in reg and "No se pudo" not in reg)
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
