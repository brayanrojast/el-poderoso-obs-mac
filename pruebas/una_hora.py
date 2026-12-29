"""Resistencia: la edición Colombia una hora seguida, midiendo memoria y cuadros. Uso: python pruebas/una_hora.py [minutos]

Transmite a un RTMP local que descarta todo y graba 30 s cada 10 min, que se borran. No deja archivos."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["PATH"] = os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"]
MIN = float(sys.argv[1]) if len(sys.argv) > 1 else 60
B, T = "http://127.0.0.1:8813", tempfile.mkdtemp(prefix="poderoso_hora_")
V = os.path.join(T, "videos")


def estado():
    return json.load(urllib.request.urlopen(B + "/api/estado", timeout=10))


def accion(nombre, /, **d):
    r = urllib.request.Request(B + "/api/accion", json.dumps({"accion": nombre, "datos": d}).encode(), {"X-Poderoso": "1"})
    return json.load(urllib.request.urlopen(r, timeout=30)).get("resultado")


rtmp = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-listen", "1", "-i", "rtmp://127.0.0.1:19353/live/hora", "-c", "copy", "-f", "null", "-"],
                        stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
app = subprocess.Popen([sys.executable, "-m", "poderoso", "--edicion", "colombia", "--baja", "--demo", "--camaras-demo", "1,2", "--puerto", "8813", "--puerto-srt", "9121",
                        "--host-srt", "127.0.0.1"], cwd=RAIZ, env=dict(os.environ, OBS_DATOS=T + "/datos", OBS_VIDEOS=V), stdout=subprocess.DEVNULL,
                       stderr=open(T + "/app.log", "w"))
M, F, cortes, mal = [], [], 0, 0
try:
    time.sleep(12)
    accion("destino_guardar", nombre="Local", url="rtmp://127.0.0.1:19353/live", clave="hora", formato="h")
    accion("transmitir", id=estado()["destinos"][-1]["id"], activo=True)
    accion("co", a="x", ej="1", viv="1", hora="1", temas="Uno\nDos\nTres", nt="Una\nDos", ntv="1")
    t0 = time.monotonic()
    ESC = [("completa", "cortinilla", {"nombre": "hojas"}), ("marcos", "cortinilla", {"nombre": "colibri"}), ("chat", "fundir", {}), ("completa", "cortar", {}),
           ("recuadro", "fundir", {}), ("comienza", "cortinilla", {"nombre": "hojas"}), ("arpa", "fundir", {})]
    n, graba = 0, 0
    while time.monotonic() - t0 < MIN * 60:
        tipo, modo, k = ESC[n % len(ESC)]
        accion("previo", escena={"tipo": tipo, "cams": [1 + n % 2, 2 - n % 2]})
        time.sleep(1)
        accion(modo, **k)
        time.sleep(4)
        if tipo in ("completa", "marcos"):
            accion("co", a="rot", v="p1")
        s = time.monotonic() - t0
        if s // 600 >= graba:
            accion("grabar", activo=True)
            time.sleep(30)
            accion("grabar", activo=False)
            time.sleep(5)
            for f in os.listdir(V):
                mal += not f.endswith(".mp4")
                os.unlink(os.path.join(V, f))
            graba += 1
        else:
            time.sleep(15)
        e = estado()
        with open(f"/proc/{app.pid}/status") as f:
            rss = next(int(x.split()[1]) // 1024 for x in f if x.startswith("VmRSS"))
        M.append(rss)
        F.append(e["sistema"]["fps"]["h"])
        cortes = e["destinos"][-1]["tx"]["cortes"]
        n += 1
        if n % 9 == 1:
            print(f"min {s / 60:5.1f}  memoria {rss} MB  cuadros {F[-1]}  cortes {cortes}", flush=True)
finally:
    app.send_signal(signal.SIGTERM)
    try:
        app.wait(60)
    except subprocess.TimeoutExpired:
        app.kill()
    rtmp.kill()
    with open(T + "/app.log") as f:
        reg = f.read()
    shutil.rmtree(T, ignore_errors=True)
    o = sorted(F)
    if o:
        c = max(1, len(M) // 4)
        print(f"FINAL {len(F)} medidas; memoria: primer cuarto {sum(M[c // 2:c]) // max(1, c - c // 2)} MB, último cuarto {sum(M[-c:]) // c} MB, máximo {max(M)} MB")
        print(f"cuadros: mediana {o[len(o) // 2]}, 5 % peor {o[len(o) // 20]}, mínimo {o[0]}; cortes {cortes}; grabaciones malas {mal}; "
              f"reinicios del mezclador {reg.count('lo reinicio')}; errores {reg.count('Traceback')}")
        print("\n".join([x for x in reg.splitlines() if "WARN" in x or "ERROR" in x][-10:]))
