"""Geometría de las escenas. La interfaz recibe lo mismo para dibujar el Previo."""

TIPOS = {"completa": 1, "recuadro": 2, "dos": 2, "cuatro": 4, "pausa": 0}


def normalizar(escena):
    tipo = escena.get("tipo")
    if tipo not in TIPOS:
        raise ValueError("Escena desconocida")
    cams = []
    for c in escena.get("cams", []):
        c = int(c)
        if 1 <= c <= 4 and c not in cams:
            cams.append(c)
    n = TIPOS[tipo]
    for c in (1, 2, 3, 4):
        if len(cams) < n and c not in cams:
            cams.append(c)
    return {"tipo": tipo, "cams": cams[:n]}


def _par(v):
    return int(round(v / 2)) * 2


def geometria(escena, W, H, encuadres=None):
    """Lista de {cam, x, y, w, h, recorte}; recorte = (x, y, w, h) en fracción de la cámara o None."""
    c = escena["cams"]
    t = escena["tipo"]
    vertical = H > W
    if t == "pausa":
        cajas = []
    elif t == "completa":
        cajas = [(0, 0, 1, 1)]
    elif t == "recuadro":
        cajas = [(0, 0, 1, 1), (.56, .105, .38, .24) if vertical else (.68, .06, .28, .28)]
    elif t == "dos":
        cajas = [(0, 0, 1, .497), (0, .503, 1, .497)] if vertical else [(.01, .255, .485, .485), (.505, .255, .485, .485)]
    else:
        g = .004
        m = .5 - g / 2
        cajas = [(0, 0, m, m), (.5 + g / 2, 0, m, m), (0, .5 + g / 2, m, m), (.5 + g / 2, .5 + g / 2, m, m)]
    salida = []
    for cam, (x, y, w, h) in zip(c, cajas):
        p = {"cam": cam, "x": _par(x * W), "y": _par(y * H), "w": _par(w * W), "h": _par(h * H), "recorte": None}
        if vertical:
            e = (encuadres or {}).get(cam) or {"x": .5, "y": .5, "zoom": 1}
            forma = (p["w"] / p["h"]) / (16 / 9)
            rw, rh = (forma, 1.0) if forma < 1 else (1.0, 1 / forma)
            z = max(1.0, min(4.0, float(e["zoom"])))
            rw, rh = rw / z, rh / z
            p["recorte"] = ((1 - rw) * min(1, max(0, e["x"])), (1 - rh) * min(1, max(0, e["y"])), rw, rh)
        salida.append(p)
    return salida
