import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from poderoso import claude, escenas, latencia, mezcla, sincronia  # noqa: E402
from poderoso.config import Config, disimular  # noqa: E402
from poderoso.gst import MS  # noqa: E402


def voz(n, semilla=1):
    r = np.random.default_rng(semilla)
    return (r.normal(size=n) * np.repeat(r.random(n // 800 + 1) ** 2, 800)[:n] * .2).astype(np.float32)


@pytest.mark.parametrize("ms", [0, 45, 180, 700])
def test_sincronia_encuentra_el_retraso(ms):
    x, r = voz(90000), np.random.default_rng(5)
    d = ms * 8
    a, b = x[8000:88000], x[8000 - d:88000 - d] * .5 + r.normal(size=80000).astype(np.float32) * .01
    s = sincronia.calcular({1: a, 2: b})
    assert s["seguro"] and abs(s["retrasos"][1] - ms) <= 2 and s["retrasos"][2] == 0


def test_sincronia_no_inventa():
    assert not sincronia.calcular({1: voz(80000, 1), 2: voz(80000, 2)})["seguro"]
    assert not sincronia.calcular({1: voz(80000), 2: np.zeros(80000, np.float32)})["seguro"]
    assert not sincronia.calcular({1: voz(80000)})["seguro"]
    tono = np.sin(np.arange(80000) * 2 * np.pi * 440 / 8000).astype(np.float32) * .3
    assert not sincronia.calcular({1: tono, 2: np.roll(tono, 300)})["seguro"]


class OidoFalso:
    def __init__(self, x, t0):
        self.x, self.t0 = x, t0

    def tramo(self, a, b):
        i, n = int((a - self.t0) * 8 / MS), int((b - a) * 8 / MS)
        return self.x[i:i + n], 1.0


@pytest.mark.parametrize("ms", [150, 480, 1300])
def test_latencia_con_ojos_y_oidos(ms):
    r = np.random.default_rng(3)
    t, on, cambios = 5000, 0, []
    while t < 17000:
        cambios.append((t * MS, on))
        on, t = 1 - on, t + int(r.integers(480, 1000))
    ts, vs = np.array([c[0] / MS for c in cambios]), [c[1] for c in cambios]
    luz = [(0, int(k * 33.3 * MS), 60 + 90 * (vs[max(0, np.searchsorted(ts, k * 33.3 - ms) - 1)]) + r.normal() * 3) for k in range(900)]
    x = r.normal(size=8 * 30000).astype(np.float32) * .01
    for c, v in zip(ts, vs):
        if v:
            i = int((c + ms) * 8)
            x[i:i + 800] += .2 * np.sin(2 * np.pi * np.arange(800) / 8)
    m = latencia.medir(cambios, luz, OidoFalso(x, 0))
    assert abs(m["imagen"] - latencia.MEZCLA - ms) <= 40 and abs(m["sonido"] - latencia.MEZCLA - ms) <= 30


def test_latencia_no_inventa():
    cambios = [((5000 + i * 700) * MS, i % 2) for i in range(16)]
    r = np.random.default_rng(1)
    luz = [(0, int(k * 33.3 * MS), 100 + r.normal() * 8) for k in range(900)]
    assert latencia.medir(cambios, luz, OidoFalso(r.normal(size=240000).astype(np.float32) * .05, 0)) == {"imagen": None, "sonido": None}


def test_recomendacion():
    assert latencia.recomendada({"rtt": 5, "paquetes": 1000, "perdidos": 0})[0] == 120
    assert latencia.recomendada({"rtt": 80, "paquetes": 1000, "perdidos": 0})[0] == 340
    assert latencia.recomendada({"rtt": 5, "paquetes": 100, "perdidos": 10})[0] >= 400


def test_escenas_dentro_del_cuadro():
    for W, H in ((1920, 1080), (720, 1280), (960, 540), (360, 640)):
        for t in escenas.TIPOS:
            e = escenas.normalizar({"tipo": t, "cams": [3]})
            assert len(e["cams"]) == escenas.TIPOS[t]
            for k in escenas.geometria(e, W, H, {3: {"x": 1, "y": 0, "zoom": 2}}):
                assert k["x"] >= 0 and k["x"] + k["w"] <= W and k["y"] + k["h"] <= H and k["w"] % 2 == 0
                if k["recorte"]:
                    x, y, w, h = k["recorte"]
                    assert x >= 0 and x + w <= 1.0001 and y + h <= 1.0001
    with pytest.raises(ValueError):
        escenas.normalizar({"tipo": "otra"})


def test_claves(tmp_path):
    c = Config(str(tmp_path / "d"), str(tmp_path / "v"))
    c.poner_clave("x", "abcd-efgh-ijkl-mnop")
    assert os.stat(c.ruta("claves.json")).st_mode & 0o777 == 0o600
    assert "ijkl" not in c.ocultar("fallo en rtmp://a.b/live2/abcd-efgh-ijkl-mnop")
    assert "secreta" not in c.ocultar("rtmps://h:443/app/secreta?x=1")
    assert disimular("abcd-efgh-ijkl-mnop") == "••••mnop" and disimular("corta") == "••••"
    c.guardar_ya()
    assert "efgh" not in open(c.ruta("config.json")).read()


def test_claude_solo_toca_lo_permitido():
    class M:
        hecho = []
        poner_latencia = lambda s, ms: s.hecho.append(("lat", ms))
        poner_colchon = lambda s, ms: s.hecho.append(("col", ms))
        accion = lambda s, n, d: s.hecho.append((n, d))
    m = M()
    claude._ejecutar(m, "ajustar_latencia_srt", {"ms": 200}, True)
    claude._ejecutar(m, "ajustar_retraso", {"camara": 2, "ms": 90}, True)
    assert m.hecho == [("lat", 200), ("camara", {"n": 2, "cambios": {"retraso": 90}})]
    assert "NO se aplicó" in claude._ejecutar(m, "ajustar_colchon", {"ms": 50}, False)[1] and len(m.hecho) == 2
    for n, d in (("ajustar_latencia_srt", {"ms": 5}), ("ajustar_latencia_srt", {"ms": "200"}), ("ajustar_retraso", {"camara": 9, "ms": 1}), ("borrar", {})):
        with pytest.raises(ValueError):
            claude._ejecutar(m, n, d, True)


def test_web_rechaza_a_otros(tmp_path):
    import http.client

    from poderoso.motor import Motor
    from poderoso.web import Servidor
    m = Motor(Config(str(tmp_path / "d"), str(tmp_path / "v")), True, "127.0.0.1", 9201)
    import threading
    s = Servidor(m, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yo = f"127.0.0.1:{s.puerto}"
    assert s.server_address[0] == "127.0.0.1"

    def pedir(metodo, ruta, cuerpo=None, **cab):
        c = http.client.HTTPConnection("127.0.0.1", s.puerto, timeout=5)
        c.request(metodo, ruta, cuerpo, {k.replace("_", "-"): v for k, v in cab.items()})
        r = c.getresponse()
        return r.status, r.read()
    assert pedir("GET", "/api/estado", Host=yo)[0] == 200
    assert pedir("GET", "/api/estado", Host="malo.com")[0] == 403
    assert pedir("GET", "/api/estado", Host=yo, Origin="https://malo.com")[0] == 403
    assert pedir("GET", "/api/estado", Host=yo, Sec_Fetch_Site="cross-site")[0] == 403
    assert pedir("POST", "/api/accion", '{"accion":"cortar"}', Host=yo)[0] == 403
    assert pedir("POST", "/api/accion", '{"accion":"cortar"}', Host=yo, X_Poderoso="1")[0] == 200
    assert pedir("POST", "/api/accion", '{"accion":"camara","datos":{"n":9,"cambios":{}}}', Host=yo, X_Poderoso="1")[0] == 400
    assert pedir("POST", "/api/accion", '{"accion":"__init__"}', Host=yo, X_Poderoso="1")[0] == 400
    assert pedir("GET", "/../../etc/passwd", Host=yo)[0] == 404
    assert pedir("GET", "/%2e%2e/motor.py", Host=yo)[0] == 404
    assert pedir("GET", "/qr/1.svg", Host=yo)[1].startswith(b"<?xml")
    m.accion("destino_guardar", {"url": "rtmp://a.b/live2/clave-pegada-completa", "formato": "h"})
    d = m.cfg.d["destinos"][0]
    assert d["url"] == "rtmp://a.b/live2" and m.cfg.claves[d["id"]] == "clave-pegada-completa"
    assert b"pegada" not in pedir("GET", "/api/estado", Host=yo)[1]
    s.shutdown()
    for x in m.monitores.values():
        x.cerrar()


@pytest.mark.skipif(not mezcla.NATIVA, reason="falta compilar mezcla.c")
def test_mezcla_nativa_igual_a_numpy():
    r = np.random.default_rng(3)
    a = r.integers(0, 256, (50, 134)).astype(np.uint16)
    a[:20, :70], a[20:40, 60:] = 0, 255
    c = r.integers(16, 236, a.shape).astype(np.uint16)
    fondo = r.integers(0, 256, (60, 200), np.uint8)
    for q in (256, 255, 130, 3):
        x, y = fondo.copy(), fondo.copy()
        mezcla.mezcla16(x[5:55, 7:141], 255 - a, a * c, q)
        mezcla.np16(y[5:55, 7:141], 255 - a, a * c, q)
        assert (x == y).all()
    for can in (1, 2):
        p = (c * a // 255).astype(np.uint8)
        p = p if can == 1 else np.stack([p, p], -1)
        fondo = r.integers(0, 256, (60, 134) + p.shape[2:], np.uint8)
        x, y = fondo.copy(), fondo.copy()
        mezcla.mezcla8(x[5:55], a.astype(np.uint8), p)
        mezcla.np8(y[5:55], a.astype(np.uint8), p)
        assert (x == y).all()


def test_los_programas_auxiliares_no_copian_el_proceso(monkeypatch):
    """En macOS un fork con video en marcha congela la app. Aquí se comprueba que se usa posix_spawn."""
    import ast
    import subprocess

    from poderoso import motor
    from poderoso.plataforma import comun

    def prohibido(*a):
        raise AssertionError("fork")
    monkeypatch.setattr(subprocess, "_fork_exec", prohibido)
    monkeypatch.setattr(subprocess, "_USE_POSIX_SPAWN", True)
    assert comun.ejecutar("/bin/echo", "hola") == "hola\n"
    m = type("M", (), {"demo": None, "baja": True, "puerto_srt": 9999, "avisar": lambda *a: None, "parar_demo": motor.Motor.parar_demo})()
    motor.Motor.iniciar_demo(m, [1])
    motor.Motor.parar_demo(m)
    # Y que nadie agregue otro lanzamiento sin esa protección
    raiz = os.path.dirname(os.path.abspath(motor.__file__))
    for base, _, archivos in os.walk(raiz):
        for a in archivos:
            if a.endswith(".py") and a != "linux.py":
                with open(os.path.join(base, a), encoding="utf-8") as f:
                    arbol = ast.parse(f.read())
                for x in ast.walk(arbol):
                    if isinstance(x, ast.Call) and ast.unparse(x.func) in ("subprocess.run", "subprocess.Popen"):
                        o = ast.unparse(x)
                        assert "**SIN_COPIA" in o and "cwd=" not in o, (a, o)


def test_la_direccion_no_lanza_programas_en_cada_consulta(monkeypatch, tmp_path):
    from poderoso import motor
    veces = []
    monkeypatch.setattr(motor.actual, "direcciones_ip", lambda: veces.append(1) or ["10.0.0.7"])
    m = motor.Motor(Config(str(tmp_path / "d"), str(tmp_path / "v")), baja=True)
    for _ in range(20):
        assert m.estado()["camaras"][0]["url"] == "srt://10.0.0.7:9001"
    assert len(veces) == 1


def test_un_codec_que_se_cierra_de_golpe_no_tumba_la_app(monkeypatch):
    import subprocess

    from poderoso import gst
    monkeypatch.setattr(gst, "existe", lambda n: True)
    for k in ("enc_vtenc_h264_hw", "enc_x264enc", "dec_nada"):
        monkeypatch.delenv("PODEROSO_SONDEO_" + k, raising=False)
    gst.funciona.cache_clear()
    monkeypatch.setattr(gst.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, -6, "", ""))
    assert not gst.funciona("enc", "vtenc_h264_hw") and os.environ["PODEROSO_SONDEO_enc_vtenc_h264_hw"] == "0"
    monkeypatch.undo()
    gst.funciona.cache_clear()
    assert gst.funciona("enc", "x264enc") and not gst.funciona("dec", "nada")
    gst.funciona.cache_clear()
    for k in ("enc_vtenc_h264_hw", "enc_x264enc"):
        os.environ.pop("PODEROSO_SONDEO_" + k, None)


def test_modo_seguro(monkeypatch, tmp_path):
    from poderoso import gst
    from poderoso.motor import Motor
    monkeypatch.setenv("PODEROSO_SEGURO", "1")
    gst._codificador.cache_clear()
    m = Motor(Config(str(tmp_path / "d"), str(tmp_path / "v")), baja=True)
    assert gst.codificador_disponible() == "x264enc" and "Modo seguro" in m.avisos[0]["texto"]
