"""Prueba un codificador o decodificador en un proceso aparte. Uso: python -m poderoso.sondeo enc|dec NOMBRE

Los componentes de hardware pueden cerrar el programa de golpe (macOS aborta dentro de Metal). Si pasa, cae solo esta prueba.
"""
import os
import sys


def probar(clase, nombre):
    from .gst import SEG, Gst, crear, desc_codificador, desc_decodificador, error_de, video_caps
    base = f"videotestsrc num-buffers=30 ! {video_caps(1280, 720, 30)} ! "
    fin = " ! fakesink sync=false async=false"
    if clase == "enc":
        d = base + desc_codificador(nombre, 3000, 30) + " ! h264parse" + fin
    else:
        d = base + desc_codificador("x264enc", 3000, 30) + " ! " + (desc_decodificador(nombre) if nombre.startswith("vt") else f"h264parse ! {nombre}") + " ! videoconvert ! video/x-raw,format=NV12" + fin
    p = crear(d)
    p.set_state(Gst.State.PLAYING)
    m = p.get_bus().timed_pop_filtered(12 * SEG, Gst.MessageType.ERROR | Gst.MessageType.EOS)
    p.set_state(Gst.State.NULL)
    if m is None:
        return "no respondió"
    return "" if m.type == Gst.MessageType.EOS else error_de(m)


if __name__ == "__main__":
    e = probar(*sys.argv[1:3])
    print(e, flush=True)
    os._exit(bool(e))
