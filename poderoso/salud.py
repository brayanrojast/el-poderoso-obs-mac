"""Cómo va el equipo y qué se puede hacer, en palabras de todos los días."""
from . import latencia


def vertical_en_uso(m):
    return any(t.destino.get("formato") == "v" for t in list(m.transmisiones.values())) or m.grabando() and "v" in m.grabaciones


def consejos(m):
    """[{nivel: 0 bien | 1 aviso | 2 mal, titulo, texto, accion}], primero lo que afecta lo que sale."""
    s, R = m.sistema, []
    caliente = m.velocidad is not None and m.velocidad < m.desahogo.LENTO
    fresco, vertical = m.cfg.d["fresco"], m.cfg.d["vertical_activa"]

    def di(nivel, titulo, texto, boton=None, cambios=None):
        R.append({"nivel": nivel, "titulo": titulo, "texto": texto, "boton": boton, "cambios": cambios})
    f = m.fps_real["h"]
    if f < 28:
        di(2, "Se pierden cuadros en lo que sale", f"Van {f:.0f} de 30 por segundo. Cierra otras aplicaciones y apaga lo que no uses.")
    if caliente:
        di(1, "El equipo está caliente", f"El sistema lo dejó al {m.velocidad} % de su velocidad. Pon el ventilador y conéctalo a la corriente.")
    if (caliente or f < 28 or s.get("cpu", 0) > 70) and not fresco:
        di(1, "Dale un respiro", "El modo fresco pone los monitores más despacio. Lo que sale no cambia.", "Activar modo fresco", {"fresco": True})
    if vertical and not vertical_en_uso(m):
        di(1 if caliente or f < 28 else 0, "La vertical está encendida y no se usa", "Apagarla le quita trabajo al equipo.", "Apagar vertical", {"vertical_activa": False})
    for c in m.camaras:
        r = latencia.resumen(m, c)
        if r and r["nivel"] != "bien":
            di(1, f"{m.cfg.d['camaras'][c.n - 1]['nombre']}: latencia {r['nivel']}", r["que"])
    if any(t.cortes for t in list(m.transmisiones.values())):
        di(1, "La transmisión se cortó y volvió", "Revisa el internet de subida. Por cable es más firme que por Wi-Fi.")
    if s.get("disco_gb", 99) < 10:
        di(1, "Queda poco disco", f"{s['disco_gb']:.0f} GB libres.")
    if not any(r["nivel"] for r in R):
        R.insert(0, {"nivel": 0, "titulo": "Todo va bien", "texto": "No hay nada que cambiar.", "boton": None, "cambios": None})
    return sorted(R, key=lambda r: -r["nivel"])
