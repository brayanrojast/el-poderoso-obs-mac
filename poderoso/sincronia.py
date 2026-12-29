"""Cálculo de retrasos entre cámaras comparando su sonido (correlación cruzada)."""
import numpy as np

TASA = 8000
MAXIMO = 0.9   # segundos de desfase que se buscan


def _filtrar(x):
    """Quita continua y graves, donde el ruido de sala engaña."""
    y = np.diff(x, prepend=x[:1])
    r = float(np.sqrt(np.mean(y * y)))
    return np.clip(y / r, -5, 5) if r > 0 else y


def comparar(ref, otro):
    """(segundos, confianza 0..1, motivo). Positivo: `otro` llega después que `ref`."""
    n = min(len(ref), len(otro))
    if n < TASA * 3:
        return 0.0, 0.0, "falta sonido grabado"
    a, b = ref[:n], otro[:n]
    if min(np.sqrt(np.mean(a * a)), np.sqrt(np.mean(b * b))) < 10 ** (-55 / 20):
        return 0.0, 0.0, "hay demasiado silencio"
    a, b = _filtrar(a), _filtrar(b)
    for x in (a, b):
        e = np.sort(np.abs(np.fft.rfft(x)) ** 2)[::-1]
        if e[:20].sum() > .7 * e.sum():
            return 0.0, 0.0, "solo se oye un tono o zumbido continuo"
    N = 1 << int(np.ceil(np.log2(2 * n)))
    F = np.fft.rfft(b, N) * np.conj(np.fft.rfft(a, N))
    mag = np.abs(F)
    # Blanqueo parcial: afina el pico sin inflar el ruido
    c = np.fft.irfft(F / (mag ** 0.7 + 1e-9 * mag.max() + 1e-12), N)
    m = int(MAXIMO * TASA)
    c = np.concatenate([c[-m:], c[:m + 1]])
    i = int(np.argmax(c))
    pico = c[i]
    zona = np.ones(len(c), bool)
    zona[max(0, i - 80):i + 81] = False
    segundo = float(c[zona].max())
    ruido = float(np.std(c[zona])) + 1e-12
    sep = 1 - max(0.0, segundo) / pico if pico > 0 else 0
    z = pico / ruido
    d = i - m
    # Parecido real una vez alineadas
    x, y = (a[:n - d], b[d:]) if d >= 0 else (a[-d:], b[:n + d])
    parecido = float(np.dot(x, y) / (np.sqrt(np.dot(x, x) * np.dot(y, y)) + 1e-9))
    conf = max(0.0, min(1.0, sep * 1.6)) * max(0.0, min(1.0, (z - 5) / 10)) * max(0.0, min(1.0, (parecido + .05) / .25))
    motivo = "" if conf >= .5 else ("el sonido se repite y hay varias coincidencias" if z > 12 and sep < .3
                                    else "los micrófonos no oyen lo mismo")
    return d / TASA, conf, motivo


def calcular(tramos, minimo=.5):
    """tramos: {cam: sonido}. Devuelve {seguro, retrasos{cam: ms}, detalle[]}.

    La cámara que llega más tarde queda en 0 y las demás se retrasan para igualarla.
    """
    cams = sorted(tramos)
    if len(cams) < 2:
        return {"seguro": False, "retrasos": {}, "detalle": ["Se necesitan al menos dos cámaras con sonido."]}
    ref = max(cams, key=lambda c: float(np.sqrt(np.mean(tramos[c] ** 2))))
    llegada, detalle, seguro = {ref: 0.0}, [], True
    for c in cams:
        if c == ref:
            continue
        d, conf, motivo = comparar(tramos[ref], tramos[c])
        llegada[c] = d
        if conf >= minimo:
            detalle.append(f"Cámara {c}: {abs(d) * 1000:.0f} ms {'después' if d > 0 else 'antes'} que la cámara {ref} "
                           f"(confianza {conf * 100:.0f} %).")
        else:
            seguro = False
            detalle.append(f"Cámara {c}: no hay seguridad ({motivo}).")
    if not seguro:
        return {"seguro": False, "retrasos": {}, "detalle": detalle}
    tarde = max(llegada.values())
    ret = {c: int(round((tarde - v) * 1000)) for c, v in llegada.items()}
    if max(ret.values()) > 800:
        detalle.append("El desfase supera los 800 ms permitidos.")
        return {"seguro": False, "retrasos": {}, "detalle": detalle}
    return {"seguro": True, "retrasos": ret, "detalle": detalle}
