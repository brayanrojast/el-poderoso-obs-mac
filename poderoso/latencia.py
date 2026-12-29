"""Asistente de latencia: mide, explica y ajusta. No necesita internet.

Ojos: la interfaz muestra un patrón claro/oscuro irregular (sin parpadeo rápido) y la cámara
que apunta a la pantalla lo devuelve; el desfase entre ambos es la latencia real de imagen.
Oídos: cada cambio a claro lleva un pitido; su desfase en el audio es la latencia de sonido.
"""
import numpy as np

from .gst import MS, SEG

MEZCLA = 60
COMODA = 200
PASO = 10       # ms
MAXIMO = 5000   # ms


def recomendada(srt):
    """Latencia SRT sugerida: unas 4 veces el viaje de red, más si hay pérdidas."""
    rtt = float(srt.get("rtt") or 0)
    tot = max(1, srt.get("paquetes") or 0)
    perdida = 100 * (srt.get("perdidos") or 0) / tot
    base = max(120, 4 * rtt + 20)
    if perdida > 1:
        base = max(200, 6 * rtt + 40)
    if perdida > 5:
        base = max(400, 8 * rtt + 100)
    return int(min(2000, -(-base // 20) * 20)), round(perdida, 2)


def pasos_iphone(ip, puerto, ms):
    """Instrucciones por app, con los nombres de campo que muestra cada una."""
    return {
        "Mavis Camera": [
            "Abre el destino SRT y toca Editar SRT.",
            "Modo SRT: Caller.",
            f"Dirección IP: {ip}   ·   Puerto SRT: {puerto}",
            "Frase de contraseña: vacía. Longitud de la clave: 0 bits. ID de transmisión: vacío.",
            f"Latencia ms: {ms}  (en SRT manda la más alta de los dos lados)",
            "Calidad: Custom, H.264, GOP 30, 6 MBit/s. Resolución de salida: 1080p. Toca Guardar.",
        ],
        "Larix": ["Escanea el QR de esta cámara: ya lleva la latencia puesta.",
                  f"A mano: Settings > Connections > la conexión > SRT latency: {ms}."],
        "Moblin": [f"Ajustes > Streams > tu stream > URL: srt://{ip}:{puerto}?latency={ms}",
                   f"En SRT(LA), pon Latency en {ms} y desactiva la tasa adaptativa si la red es buena."],
    }


def resumen(motor, c):
    """Para mostrar siempre: cuánto tarda esa cámara (estimado) y qué hacer si está mal. None sin señal."""
    e = c.estado()
    if not e["senal"]:
        return None
    app = int(motor.cfg.d["latencia_srt"])
    neg = int(e["srt"].get("latencia") or app)
    rec, _ = recomendada(e["srt"])
    total = neg + e["colchon"] + MEZCLA + int(motor.cfg.d["camaras"][c.n - 1]["retraso"])
    if neg > max(app, rec) + 40:
        return {"total": total, "nivel": "alta", "que": f"El iPhone pide {neg} ms. En Mavis, Editar SRT, pon {max(app, rec)}."}
    if neg > max(rec, COMODA) + 60:   # por debajo de eso es sana: no vale la pena molestar
        return {"total": total, "nivel": "alta", "que": f"Con tu red bastan {rec} ms. Cámbialo en Latencia."}
    if neg < rec - 40:
        return {"total": total, "nivel": "justa", "que": f"Es poca para esta red y puede haber tirones. Sube a {rec} ms."}
    return {"total": total, "nivel": "bien", "que": ""}


def analizar(motor):
    """Lectura del estado actual: hallazgos por cámara y ajustes propuestos."""
    app = int(motor.cfg.d["latencia_srt"])
    ip = motor.ip()
    camaras, necesarias = [], []
    colchon, saltos = 0, 0
    for c in motor.camaras:
        e = c.estado()
        if not e["senal"]:
            continue
        neg = int(e["srt"].get("latencia") or app)
        rec, perd = recomendada(e["srt"])
        necesarias.append(rec)
        colchon, saltos = max(colchon, e["colchon"]), saltos + e["saltos"]
        ret = motor.cfg.d["camaras"][c.n - 1]["retraso"]
        h = []
        if neg > max(app, rec) + 40:
            nivel = "alto"
            h.append(f"El iPhone está pidiendo {neg} ms. Desde aquí no se puede bajar: cámbialo en el teléfono a {rec} ms.")
        elif neg > rec + 60:
            nivel = "medio"
            h.append(f"Esta app pide {neg} ms y con tu red bastan {rec} ms.")
        elif neg < rec - 40:
            nivel = "riesgo"
            h.append(f"{neg} ms es poco para esta red (ida y vuelta de {e['srt'].get('rtt', 0)} ms, pérdida {perd} %). Sube a {rec} ms.")
        else:
            nivel = "bien"
            h.append(f"{neg} ms es adecuado para esta red.")
        if perd > 1:
            h.append(f"Se pierde {perd} % de los paquetes: acerca el iPhone al router o usa Wi-Fi de 5 GHz.")
        if ret:
            h.append(f"Tiene {ret} ms de retraso manual para sincronizar.")
        camaras.append({"n": c.n, "nivel": nivel, "srt": neg, "recomendada": rec, "colchon": e["colchon"], "mezcla": MEZCLA,
                        "retraso": ret, "total": neg + e["colchon"] + MEZCLA + ret, "rtt": e["srt"].get("rtt", 0),
                        "perdida": perd, "texto": h, "medida": motor.medidas.get(c.n),
                        "telefono": neg > max(app, rec) + 40, "pasos": pasos_iphone(ip, c.puerto, rec)})
    ajustes = []
    if necesarias:
        r = max(necesarias)
        if abs(r - app) >= 40:
            ajustes.append({"accion": "latencia_srt", "valor": r, "texto": f"Latencia SRT de esta app: de {app} a {r} ms"})
        m = motor.margen_ms
        if saltos == 0 and m > 50:
            ajustes.append({"accion": "colchon", "valor": 50, "texto": f"Colchón interno: de {m} a 50 ms (no hubo atrasos)"})
        elif saltos > 5 and m < 120:
            ajustes.append({"accion": "colchon", "valor": 120, "texto": f"Colchón interno: de {m} a 120 ms (hubo {saltos} atrasos)"})
    return {"camaras": camaras, "ajustes": ajustes, "app": app, "margen": motor.margen_ms}


def _correlar(modelo, senal, n_max):
    """Desfase (en pasos) con mejor parecido y cuán claro es."""
    s = senal - senal.mean()
    mejores = np.zeros(n_max)
    for d in range(n_max):
        a, b = modelo[:len(modelo) - d], s[d:]
        if len(a) < len(modelo) // 3:
            break
        a, b = a - a.mean(), b - b.mean()
        mejores[d] = float(np.dot(a, b) / (np.sqrt(np.dot(a, a) * np.dot(b, b)) + 1e-9))
    i = int(np.argmax(mejores))
    lejos = np.concatenate([mejores[:max(0, i - 25)], mejores[i + 26:]])
    segundo = float(lejos.max()) if len(lejos) else 0
    return i, float(mejores[i]), float(mejores[i]) - segundo


def medir(cambios, luz, oido):
    """cambios: [(ns, 0|1)] cuando la pantalla cambió. Devuelve {imagen, sonido} en ms o None."""
    t0, t1 = cambios[0][0], cambios[-1][0]
    fin = t1 + 3 * SEG
    ejes = np.arange(t0, fin, PASO * MS)
    ts = np.array([c[0] for c in cambios])
    vs = np.array([c[1] for c in cambios], float)
    modelo = vs[np.clip(np.searchsorted(ts, ejes, "right") - 1, 0, len(vs) - 1)]
    res = {"imagen": None, "sonido": None}
    n = min(MAXIMO // PASO, int(len(ejes) * .6))
    muestras = [(m, y) for _, m, y in luz if t0 <= m <= fin]
    if len(muestras) > 60:
        tm, y = np.array([m for m, _ in muestras], float), np.array([v for _, v in muestras])
        if y.max() - y.min() > 4:
            i, p, sep = _correlar(modelo, np.interp(ejes, tm, y), n)
            if p > .6 and sep > .12:
                res["imagen"] = i * PASO + MEZCLA
    x, lleno = oido.tramo(t0, fin)
    if lleno > .5:
        k = np.arange(len(x)) / 8000
        v = x * np.exp(-2j * np.pi * 1000 * k)
        q = 80 * max(1, PASO // 10)
        m = len(v) // q
        env = np.abs(v[:m * q].reshape(m, q).mean(axis=1))
        pulsos = np.zeros(m)
        for t, on in cambios:
            if on:
                j = int((t - t0) / (PASO * MS))
                pulsos[j:j + 10] = 1
        if env.max() > 1e-4:
            i, p, sep = _correlar(pulsos, env, min(n, int(m * .6)))
            if p > .5 and sep > .12:
                res["sonido"] = i * PASO + MEZCLA
    return res
