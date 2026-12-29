import copy
import os
import types

import numpy as np
import pytest
from dibujo import Mesa, colombia

from poderoso import chat, cortinilla

FONDO = (119, 119, 119)


@pytest.fixture
def X():
    return copy.deepcopy(colombia.ESTADO)


def test_ordenes(X):
    c = lambda **q: colombia.cambiar(X, q)
    assert c(a="x", von="1") is None and X["von"] == "1"
    c(a="x", qr="1")
    assert (X["von"], X["qr"]) == ("0", "1")  # una sola tarjeta a la vez
    assert c(a="x", rot="p1") and c(a="x", inventada="1") and c(a="x", c1="a" * 800) and c(a="x", c1=5)
    assert c(a="rot", v="p9") and c(a="rot", v="p1") is None
    c(a="quitar")
    assert X["rot"] == "" and X["qr"] == "1"  # primero el rótulo, después la tarjeta
    c(a="quitar")
    assert X["qr"] == "0"
    assert c(a="com", m=" ") and c(a="com", n="Ana", m="x" * 200) is None and len(X["cm"]) == 129 and X["rot"] == "c"
    assert c(a="nada") and c(a="cuenta", s=-1) and c(a="cuenta", s=True) and c(a="cuenta", h="25:x")


def test_relojes(X, monkeypatch):
    t = [1_790_000_000_000]
    monkeypatch.setattr(colombia, "ms", lambda: t[0])
    c = lambda **q: colombia.cambiar(X, q)
    c(a="turno", op="ini", n="Lucia", s=90)
    t[0] += 30000
    c(a="turno", op="pausa")
    t[0] += 60000
    c(a="turno", op="sigue")
    assert int(X["tf"]) - t[0] == 60000
    c(a="turno", op="mas")
    assert int(X["tf"]) - t[0] == 90000
    c(a="cuenta", s=300)
    assert int(X["cuenta"]) == t[0] + 300000


def test_limpia_emojis():
    assert colombia.limpio("¡Vamos 🇨🇴 Colombia! 🔥 ñ") == "¡Vamos Colombia! ñ"


@pytest.mark.parametrize("tam", [(960, 540), (540, 960)])
def test_piezas_entran_y_salen(tam):
    m = Mesa(*tam)
    X = m.cfg.d["co"]
    X.update(mos="0", viv="0", hora="0")
    m.escena("completa")
    limpia = np.asarray(m.correr(1)).astype(int)
    for q in ({"rot": "p1"}, {"rot": "l1"}, {"rot": "b"}, {"rot": "c"}, {"von": "1", "temas": "Uno\nDos"}, {"son": "2", "preg": "¿A?", "ops": "Sí\nNo", "pct": "60,40"},
              {"qr": "1", "qrl": "ejemplo.co"}, {"ntv": "1", "nt": "Una\nDos"}, {"ntv": "1", "ntm": "2", "nt": "Una\nDos"}):
        antes = dict(X)
        X.update(q)
        con = np.asarray(m.correr(2)).astype(int)
        assert (abs(con - limpia).max(2) > 40).mean() > .005, q
        X.clear()
        X.update(antes)
        sin = np.asarray(m.correr(2)).astype(int)
        assert abs(sin - limpia).max() < 6, q


def test_textos_largos_no_se_salen():
    m = Mesa(960, 540)
    X = m.cfg.d["co"]
    X.update(p1n="W" * 50, p1c="M" * 60, rot="p1", temas="\n".join(["palabra " * 12] * 6), von="1", preg="larga " * 15, ops="\n".join(["opción " * 9] * 4), qrl="https://a.co/" + "x" * 280)
    for t in ("completa", "marcos", "chat"):
        for k in ("von", "son", "qr"):
            colombia.cambiar(X, {"a": "x", k: "1"})
            m.escena(t)
            m.correr(1.5)


@pytest.mark.parametrize("tam", [(960, 540), (540, 960), (1920, 1080)])
def test_cortinillas(tam):
    W, H = tam
    for n, c in cortinilla.cargar(colombia.AQUI, W, H).items():
        Y, UV = np.full((H, W), 90, np.uint8), np.full((H // 2, W // 2, 2), 128, np.uint8)
        c.pintar(Y, UV, c.corte_ms + 1)
        assert (Y != 90).mean() > .97, f"{n} no tapa el corte"  # el cambio de escena queda escondido
        Y[:], UV[:] = 90, 128
        c.pintar(Y, UV, c.dur_ms + 50)
        assert (Y == 90).all()


def motor_chat(**co):
    m = types.SimpleNamespace(cfg=types.SimpleNamespace(d={"co": {"ej": "0", "vid": "abcdefghijk", "chat": "0", **co}}, claves={"youtube_api": "K"}), programa={"tipo": "completa"})
    return m, chat.Chat(m)


def test_enlaces_de_youtube():
    for t in ("https://www.youtube.com/watch?v=abcdefghijk&t=3", "https://youtu.be/abcdefghijk", "https://youtube.com/live/abcdefghijk?feature=share",
              "https://studio.youtube.com/video/abcdefghijk/livestreaming", "abcdefghijk"):
        assert chat.video_id(t) == "abcdefghijk"
    assert chat.video_id("https://ejemplo.com") == ""


def test_chat_gasta_cupo_solo_si_se_ve(monkeypatch):
    m, c = motor_chat()
    assert not c.hace_falta()
    m.programa = {"tipo": "chat"}
    assert c.hace_falta()
    R = {"videos": {"items": [{"liveStreamingDetails": {"activeLiveChatId": "L"}}]},
         "liveChat/messages": {"nextPageToken": "T", "pollingIntervalMillis": 3000, "items": [
             {"id": "1", "snippet": {"type": "textMessageEvent", "displayMessage": "Hola"}, "authorDetails": {"displayName": "@ana"}},
             {"id": "2", "snippet": {"type": "messageDeletedEvent"}}]}}
    monkeypatch.setattr(c, "_pedir", lambda ruta, **q: R[ruta])
    c.vid = "abcdefghijk"
    assert c._vuelta() == .5 and c._vuelta() == 8
    assert [x["m"] for x in c.ultimos(4)] == ["Hola"] and c.token == "T"


def test_paquete_completo():
    for f in ("fondo.mp4", "entrada-arpa.mp4", "entrada-joropo.mp4", "fondo.jpg", "hojas.cortinilla", "colibri.cortinilla", "mosca.png", "flor.png", "tarjeta.png"):
        assert os.path.getsize(os.path.join(colombia.AQUI, f)) > 1000
