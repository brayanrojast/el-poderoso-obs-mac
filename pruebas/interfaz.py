"""Prueba de la consola en un navegador real, en las dos ediciones. Uso: python pruebas/interfaz.py [edicion] [carpeta para capturas]

Necesita playwright-core y chromium-headless-shell (variables PLAYWRIGHT y CHROMIUM si no están en .dev)."""
import glob
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ediciones = [sys.argv[1]] if len(sys.argv) > 1 else ["clasica", "colombia"]
amb = dict(os.environ, PATH=os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"])
amb.setdefault("PLAYWRIGHT", os.path.join(RAIZ, ".dev", "playwright-core"))
if "CHROMIUM" not in amb:
    amb["CHROMIUM"] = next((x for x in glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/*headless*shell")) if os.access(x, os.X_OK)), "")
mal = 0
for i, ed in enumerate(ediciones):
    T = tempfile.mkdtemp(prefix="poderoso_ui_")
    base = f"http://127.0.0.1:{8816 + i}"
    app = subprocess.Popen([sys.executable, "-m", "poderoso", "--edicion", ed, "--baja", "--demo", "--camaras-demo", "1,2", "--puerto", str(8816 + i),
                            "--puerto-srt", str(9171 + 10 * i), "--host-srt", "127.0.0.1"], cwd=RAIZ, env=dict(amb, OBS_DATOS=T + "/d", OBS_VIDEOS=T + "/v"),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(base + "/salud", timeout=2)
                break
            except OSError:
                time.sleep(.5)
        if not os.environ.get("SOLO_ATRASO"):
            mal += subprocess.run(["node", os.path.join(RAIZ, "pruebas", "interfaz.js"), ed, base, *sys.argv[2:3]], env=amb, timeout=150).returncode != 0
        mal += subprocess.run(["node", os.path.join(RAIZ, "pruebas", "atraso.js"), base], env=amb, timeout=60).returncode != 0
    finally:
        app.send_signal(signal.SIGTERM)
        try:
            app.wait(20)
        except subprocess.TimeoutExpired:
            app.kill()
        shutil.rmtree(T, ignore_errors=True)
print("RESULTADO:", "todo bien" if not mal else "hay fallas")
sys.exit(bool(mal))
