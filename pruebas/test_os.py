"""Lo que usa la distro "OS": /salud, consola dentro de su panel y valores iniciales OS_*."""
import http.client
import json
import os
import sys
import threading
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from poderoso import web  # noqa: E402
from poderoso.config import Config  # noqa: E402
from poderoso.motor import Motor  # noqa: E402
from poderoso.plataforma import linux, macos  # noqa: E402

MARCO = {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Dest": "iframe"}


@pytest.fixture
def servidor():
    m = types.SimpleNamespace(mezcla=types.SimpleNamespace(t_cuadro=float("-inf")), fps_real={"h": 0.0}, camaras=[], edicion="clasica",
                              transmisiones={}, grabando=lambda: False, estado=lambda: {"version": "x"}, hechas=[])
    m.transmitiendo = lambda: Motor.transmitiendo(m)
    m.accion = lambda a, d: m.hechas.append(a)
    s = web.Servidor(m, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def pedir(s, ruta, cab=None, metodo="GET", cuerpo=None):
    c = http.client.HTTPConnection("127.0.0.1", s.puerto, timeout=5)
    c.request(metodo, ruta, cuerpo, cab or {})
    r = c.getresponse()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()


def test_salud_siempre_dice_si_transmite_o_graba(servidor):
    codigo, _, d = pedir(servidor, "/salud")
    d = json.loads(d)
    assert codigo == 503 and d["transmitiendo"] is False and d["grabando"] is False
    m = servidor.motor
    m.mezcla.t_cuadro, m.grabando = float("inf"), lambda: True
    for estado, cortes, espera in (("conectando", 0, False), ("transmitiendo", 0, True), ("reconectando", 1, True), ("reconectando", 0, False)):
        m.transmisiones = {"a": types.SimpleNamespace(estado=estado, cortes=cortes)}
        codigo, _, d = pedir(servidor, "/salud")
        d = json.loads(d)
        assert codigo == 200 and d["transmitiendo"] is espera and d["grabando"] is True


@pytest.mark.parametrize("valor", [None, "0", "si"])
def test_sin_os_panel_nadie_la_incrusta(servidor, monkeypatch, valor):
    monkeypatch.delenv("OS_PANEL", raising=False)
    if valor:
        monkeypatch.setenv("OS_PANEL", valor)
    assert pedir(servidor, "/", MARCO)[0] == 403
    _, cab, _ = pedir(servidor, "/")
    assert cab["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in cab["content-security-policy"]


def test_en_mac_sigue_bloqueada(monkeypatch):
    monkeypatch.setenv("OS_PANEL", "1")
    monkeypatch.setenv("OS_ANCHO", "1280")
    assert macos.panel() is None and macos.perfil() == {}


def test_con_os_panel_solo_se_abre_la_pagina(servidor, monkeypatch):
    monkeypatch.setenv("OS_PANEL", "1")
    codigo, cab, _ = pedir(servidor, "/", MARCO)
    assert codigo == 200 and "x-frame-options" not in cab
    assert "frame-ancestors http://127.0.0.1:8801" in cab["content-security-policy"]
    # Nada más cruza de un origen a otro
    for ruta in ("/api/estado", "/ws", "/salud", "/app.js", "/api/imagen/h.jpg"):
        assert pedir(servidor, ruta, MARCO)[0] == 403
    for otra in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Dest": "document"}, {"Sec-Fetch-Dest": "empty"},
                 {"Origin": "http://127.0.0.1:8801"}, {"Host": "malo.example"}):
        assert pedir(servidor, "/", {**MARCO, **otra})[0] == 403
    orden = json.dumps({"accion": "cortar"})
    for cab in ({**MARCO, "X-Poderoso": "1"}, {"Origin": "http://127.0.0.1:8801", "X-Poderoso": "1"}):
        assert pedir(servidor, "/api/accion", cab, "POST", orden)[0] == 403
    assert servidor.motor.hechas == []
    assert pedir(servidor, "/api/accion", {"X-Poderoso": "1", "Sec-Fetch-Site": "same-origin"}, "POST", orden)[0] == 200
    assert pedir(servidor, "/app.js")[1]["x-frame-options"] == "DENY"


def poner(monkeypatch, **v):
    for k in ("CODIFICADOR", "ANCHO", "ALTO", "FPS", "BITRATE_KBPS", "X264_PRESET"):
        monkeypatch.delenv("OS_" + k, raising=False)
    for k, x in v.items():
        monkeypatch.setenv("OS_" + k, x)
    linux.perfil.cache_clear()


def test_perfil(monkeypatch):
    poner(monkeypatch)
    assert linux.perfil() == {}
    poner(monkeypatch, CODIFICADOR="x264enc", ANCHO="854", ALTO="480", FPS="30", BITRATE_KBPS="2000", X264_PRESET="ultrafast")
    assert linux.perfil() == {"codificador": "x264enc", "preset": "ultrafast"}
    poner(monkeypatch, CODIFICADOR="x264enc ! filesink location=/x", ANCHO="1280", ALTO="1024", FPS="0", BITRATE_KBPS="-5", X264_PRESET="veryfast bitrate=1")
    assert linux.perfil() == {}
    poner(monkeypatch, ANCHO="1920", ALTO="1080", FPS="30", BITRATE_KBPS="8000")
    assert linux.perfil() == {"kbps": 8000}


@pytest.mark.parametrize("edicion", ["clasica", "colombia"])
def test_siempre_arranca_en_1080p30(monkeypatch, tmp_path, edicion):
    monkeypatch.setenv("PODEROSO_EDICION", edicion)
    poner(monkeypatch, ANCHO="854", ALTO="480", FPS="25", BITRATE_KBPS="2000")
    m = Motor(Config(str(tmp_path / "d"), str(tmp_path / "v")))
    assert (m.W, m.H, m.fps, m.cfg.d["kbps"]["h"]) == (1920, 1080, 30, 6000)


def test_lo_guardado_manda_sobre_el_perfil(monkeypatch, tmp_path):
    poner(monkeypatch, ANCHO="1920", ALTO="1080", BITRATE_KBPS="4500")
    a = str(tmp_path / "d")
    c = Config(a, str(tmp_path / "v"))
    assert c.d["kbps"] == {"h": 4500, "v": 3000, "audio": 160}
    c.d["kbps"]["h"] = 5200
    c.guardar_ya()
    assert Config(a, str(tmp_path / "v")).d["kbps"]["h"] == 5200
