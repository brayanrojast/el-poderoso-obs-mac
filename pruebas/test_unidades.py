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
def test_mezcla_nativa_igual_a_numpy(monkeypatch):
    r = np.random.default_rng(3)
    a = r.integers(0, 256, (50, 134)).astype(np.uint16)
    a[:20, :70], a[20:40, 60:] = 0, 255
    c = r.integers(16, 236, a.shape).astype(np.uint16)
    fondo = r.integers(0, 256, (60, 200), np.uint8)
    ia, p16 = 255 - a, a * c
    capa = mezcla.preparar(ia, p16)
    m = capa[3]
    assert set(m.ravel()) == {0, 1, 2}
    for avx2 in {0, mezcla.AVX2}:
        monkeypatch.setattr(mezcla, "AVX2", avx2)
        for q in (256, 255, 130, 3):
            for cy, cx, h, w in ((0, 0, 50, 134), (7, 33, 40, 90), (3, 2, 21, 5), (18, 62, 30, 72)):   # también capas a medio salir
                x, y = fondo.copy(), fondo.copy()
                mezcla.mezcla16(x[5:5 + h, 7:7 + w], *capa, cy, cx, q)
                mezcla.np16(y[5:5 + h, 7:7 + w], ia[cy:cy + h, cx:cx + w], p16[cy:cy + h, cx:cx + w], q)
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


def test_el_colchon_se_cierra_pronto_tras_un_tiron(monkeypatch):
    from poderoso import camara
    reloj = [10**12]
    monkeypatch.setattr(camara, "ahora", lambda: reloj[0])
    a = camara.Ajustador(80)

    def pasar(seg, atraso):
        for _ in range(int(seg * 30)):
            reloj[0] += 33 * MS
            a.medir(reloj[0] - (300 + atraso) * MS)
        return a.desfase // MS
    normal = pasar(20, 0)
    assert normal == 380
    assert pasar(.1, 500) >= 850          # se abre enseguida para no perder imagen
    assert pasar(6, 0) == normal          # y en 6 s vuelve a la latencia de siempre
    assert pasar(30, 10) <= normal + 10   # sin bailar por variaciones normales
    # Un enlace que siempre llega irregular conserva su colchón
    for _ in range(20):
        pasar(1, 0)
        alto = pasar(.1, 200)
    assert alto >= 560


def _motor_falso(avisos):
    import types
    cfg = types.SimpleNamespace(d={"kbps": {"h": 1500, "v": 1000, "audio": 128}}, claves={})
    return types.SimpleNamespace(cfg=cfg, fps=30, avisar=lambda t, n="info": avisos.append(t))


def test_reiniciar_una_transmision_no_deja_muda_a_la_nueva():
    from poderoso.codificador import Codificador
    from poderoso.salidas import Transmision
    m = _motor_falso([])
    m.codificadores = {k: Codificador(m, k) for k in ("h", "audio")}
    d = {"id": "x", "nombre": "x", "formato": "h", "url": "rtmp://127.0.0.1/x"}
    vieja, nueva = Transmision(m, d), Transmision(m, d)
    vieja._abrir("flvmux name=mux ! fakesink")
    nueva._abrir("flvmux name=mux ! fakesink")   # se vuelve a transmitir antes de que la vieja termine de cerrar
    vieja._soltar()
    assert [list(m.codificadores[k].oyentes.values()) for k in ("h", "audio")] == [[nueva._recibir]] * 2


def test_varias_salidas_a_la_vez_quedan_todas_suscritas():
    import threading

    from poderoso.codificador import Codificador
    c = Codificador(_motor_falso([]), "audio")
    antes = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        def trabajar(n):
            for i in range(300):
                c.suscribir(f"{n}", print)
                if i < 299:
                    c.quitar(f"{n}")
        hilos = [threading.Thread(target=trabajar, args=(n,)) for n in range(6)]
        [h.start() for h in hilos]
        [h.join() for h in hilos]
    finally:
        sys.setswitchinterval(antes)
    assert len(c.oyentes) == 6


@pytest.mark.parametrize("roto", ["identity name=enc error-after=2", "valve name=enc drop=true"])
def test_si_el_codificador_falla_en_marcha_sigue_el_de_respaldo(monkeypatch, roto):
    """El primero da error; el segundo recibe imagen y se queda callado."""
    import time

    from poderoso import codificador as co
    from poderoso.gst import Gst, ahora, video_caps
    avisos, salen = [], []
    real = co.desc_codificador
    monkeypatch.setattr(co, "codificador_disponible", lambda: "vtenc_falso")
    monkeypatch.setattr(co, "desc_codificador", lambda n, k, f: roto if n == "vtenc_falso" else real(n, k, f))
    monkeypatch.setattr(co.Codificador, "MUDO", .7)
    c = co.Codificador(_motor_falso(avisos), "h")
    c.suscribir("prueba", lambda *a: salen.append(a[3]))
    c.start()
    muestra = Gst.Sample.new(None, Gst.Caps.from_string(video_caps(320, 180, 30)), None, None)
    fin = time.monotonic() + 15
    while time.monotonic() < fin and len(salen) < 10:
        b = Gst.Buffer.new_wrapped(bytes(320 * 180 * 3 // 2))
        b.pts = ahora()
        c.entrar(muestra, b, b.pts)
        time.sleep(1 / 30)
    c.cerrar()
    c.join(5)
    assert c.nombre == "x264enc" and len(salen) >= 10
    assert len(avisos) == 1 and "respaldo" in avisos[0]
    assert salen == sorted(salen)


def test_una_configuracion_danada_se_conserva_aparte(tmp_path):
    (tmp_path / "config.json").write_text('{"destinos": [')
    c = Config(str(tmp_path), str(tmp_path))
    assert c.d["destinos"] == [] and (tmp_path / "config.json.danado").read_text() == '{"destinos": ['


def test_un_cuadro_rezagado_no_pierde_la_escena_pedida():
    """Si el mezclador se reinicia, el último cuadro del viejo no puede consumir el cambio de escena pendiente."""
    import types

    from poderoso import mezclador
    from poderoso.gst import crear
    m = types.SimpleNamespace(W=320, H=180, VW=90, VH=160, fps=30, edicion="clasica", cuadro=lambda *a: None)
    z = mezclador.Mezclador(m)
    z.pipe_nuevo = crear("fakesrc num-buffers=0 ! fakesink name=sal_h")
    recibir = z._cuadro("h")
    z.imagenes["h"].pedir({"tipo": "completa", "cams": [1]}, 0)
    z.pipe = None                                   # ya se apagó
    recibir(None, None, 0)
    assert z.imagenes["h"].pendiente is not None
    z._empujar_fondo("h", 0, b"")                   # tampoco falla


def test_la_ventana_lenta_no_acumula_imagenes():
    """Si la página no ha dibujado lo anterior, lo viejo se reemplaza: nunca pasa después en cámara rápida."""
    import threading
    import time

    from poderoso.web import Cliente

    class Enchufe:
        def __init__(self):
            self.envios = []

        def sendall(self, b):
            self.envios.append(b)
    s = Enchufe()
    c = Cliente(s)
    h = threading.Thread(target=c.enviar, daemon=True)
    h.start()
    c.imagen(5, b"primera")
    time.sleep(.1)
    for i in range(60):
        c.imagen(5, b"foto%02d" % i)
        c.texto("m", '{"n":%d}' % i)
    time.sleep(.1)
    assert len(s.envios) == 1 and b"primera" in s.envios[0]
    c.listo()
    time.sleep(.1)
    assert len(s.envios) == 2 and b"foto59" in s.envios[1] and b"foto58" not in s.envios[1] and b'"n":59' in s.envios[1]
    c.vivo = False
    c.listo()
    h.join(6)
    assert not h.is_alive()


def test_ritmo_por_reloj(monkeypatch):
    from poderoso import gst
    t = [100.0]
    monkeypatch.setattr(gst.time, "monotonic", lambda: t[0])
    r = gst.Ritmo(lambda: 15)
    n = 0
    for _ in range(300):    # 10 s a 30 por segundo
        n += r.toca()
        t[0] += 1 / 30
    assert 145 <= n <= 152
    t[0] += 3
    assert sum(r.toca() for _ in range(90)) == 1   # tres segundos atrasados que llegan de golpe


def test_desahogo_baja_rapido_y_sube_despacio():
    from poderoso.motor import Desahogo
    d = Desahogo()
    assert d.revisar(100, 40, 0, None) == 0
    assert d.revisar(101, 300, 0, None) == 1
    assert d.revisar(101.1, 300, 0, None) == 1
    assert d.revisar(104, 20, 3, None) == 2
    assert d.revisar(110, 20, 0, None) == 2
    assert d.revisar(115, 20, 0, None) == 1
    assert d.revisar(120, 20, 0, None) == 1
    assert d.revisar(126, 20, 0, 100) == 0
    assert d.revisar(127, 20, 0, 60) == 1          # caliente, aunque todavía no se atrase
    assert d.revisar(200, 20, 0, 60) == 1
    assert d.revisar(211, 20, 0, 100) == 0


def test_velocidad_del_procesador_en_mac(monkeypatch):
    from poderoso.plataforma import macos
    monkeypatch.setattr(macos, "ejecutar", lambda *a, **k: "Note: No thermal warning level has been recorded\nCPU Power notify\n\tCPU_Scheduler_Limit \t= 100\n\tCPU_Speed_Limit \t= 73\n")
    assert macos.velocidad() == 73
    monkeypatch.setattr(macos, "ejecutar", lambda *a, **k: "")
    assert macos.velocidad() is None


def test_la_mezcla_compilada_se_comprueba_sola():
    assert mezcla.comprobar()


def test_cuadros_perdidos_por_el_tiempo_de_los_cuadros():
    from poderoso.gst import SEG
    from poderoso.mezclador import Imagen
    im = Imagen(type("M", (), {"motor": type("N", (), {"fps": 30})()})(), "h", 960, 540)
    for i in (0, 1, 2, 5, 6):
        im.tic(i * SEG // 30)
    assert im.perdidos == 2


def test_modo_fresco_baja_los_monitores_sin_esperar_a_que_haya_problemas():
    from poderoso.motor import Desahogo
    d = Desahogo()
    assert d.revisar(100, 20, 0, 100, True) == 1
    assert d.revisar(200, 20, 0, 100, True) == 1
    assert d.revisar(201, 300, 0, 100, True) == 2


def test_la_vertical_se_apaga_y_vuelve_sin_tocar_la_horizontal(tmp_path):
    import time

    from poderoso.motor import Aviso, Motor
    m = Motor(Config(str(tmp_path / "d"), str(tmp_path / "v")), True, "127.0.0.1", 9391)
    m.mezcla.start()
    h, v = (m.mezcla.imagenes[k] for k in "hv")

    def espera(f, s=8):
        t = time.monotonic()
        while not f() and time.monotonic() - t < s:
            time.sleep(.05)
        return f()
    try:
        assert espera(lambda: h.cuadros > 10 and v.cuadros > 10)
        p = m.mezcla.pipe
        m.a_ajustes({"cambios": {"vertical_activa": False}})
        assert espera(lambda: m.mezcla.pipe_v is None)
        a, b = v.cuadros, h.cuadros
        m._al_aire({"tipo": "pausa", "cams": []}, 0)
        assert espera(lambda: h.cuadros > b + 20) and v.cuadros == a
        m.a_ajustes({"cambios": {"vertical_activa": True}})
        assert espera(lambda: v.cuadros > a + 10 and v.escena and v.escena["tipo"] == "pausa")
        assert m.mezcla.pipe is p and m.mezcla.reinicios == 0
        m.transmisiones["x"] = type("T", (), {"destino": {"formato": "v"}, "cortes": 0})()
        with pytest.raises(Aviso):
            m.a_ajustes({"cambios": {"vertical_activa": False}})
        assert m.cfg.d["vertical_activa"] and any(r["titulo"] for r in m.a_salud({}))
    finally:
        m.mezcla.cerrar()
        m.mezcla.join(5)
        for x in m.monitores.values():
            x.cerrar()


@pytest.mark.parametrize("neg,rtt,nivel,dice", [(200, 5, "bien", ""), (1000, 5, "alta", "pon 200"), (200, 90, "justa", "Sube a")])
def test_resumen_de_latencia(neg, rtt, nivel, dice):
    c = type("C", (), {"n": 1, "estado": lambda s: {"senal": True, "colchon": 80, "srt": {"latencia": neg, "rtt": rtt, "paquetes": 1000, "perdidos": 0}}})()
    m = type("M", (), {"cfg": type("G", (), {"d": {"latencia_srt": 200, "camaras": [{"retraso": 0}]}})()})()
    r = latencia.resumen(m, c)
    assert r["nivel"] == nivel and dice in r["que"] and r["total"] == neg + 140


def test_vtdec_siempre_entrega_memoria_normal():
    """Si queda libre, vtdec elige Vulkan y Metal cierra la app de golpe."""
    from poderoso import camara, gst
    assert gst.desc_decodificador("vtdec_hw") == "h264parse ! vtdec_hw ! video/x-raw,format=NV12"
    assert gst.desc_decodificador("vtdec_hw", "h265").startswith("h265parse ! vtdec_hw ! video/x-raw,")
    assert "avdec_h265" in gst.desc_decodificador("avdec_h264", "h265")
    raiz = os.path.dirname(os.path.abspath(camara.__file__))
    for a in ("camara.py", "reproductor.py", "sondeo.py", "diagnostico.py"):
        with open(os.path.join(raiz, a), encoding="utf-8") as f:
            assert "desc_decodificador(" in f.read(), a


def test_dos_fallas_del_decodificador_pasan_al_de_respaldo():
    from poderoso.camara import Camara
    from poderoso.gst import Gst
    avisos = []
    m = type("M", (), {"puerto_srt": 9001, "margen_ms": 80, "avisar": lambda s, *a: avisos.append(a)})()
    c = Camara(1, m)
    e = Gst.ElementFactory.make("identity", None)
    e.get_factory = lambda: type("F", (), {"get_name": lambda s: "vtdec_hw"})()
    c._fallo(e)
    assert not c.respaldo
    c._fallo(e)
    assert c.respaldo and len(avisos) == 1
