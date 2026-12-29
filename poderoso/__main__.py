"""Punto de entrada: python -m poderoso [--demo] [--diagnostico] [--baja] ..."""
import argparse
import logging
import logging.handlers
import os
import signal
import sys
import threading


class SinClaves(logging.Filter):
    """Ninguna clave de transmisión llega al registro."""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg

    def filter(self, r):
        r.msg, r.args = self.cfg.ocultar(r.getMessage()), ()
        if r.exc_info:
            r.exc_text = self.cfg.ocultar(logging.Formatter().formatException(r.exc_info))
        return True


def main():
    p = argparse.ArgumentParser(prog="poderoso", description="El poderoso OBS")
    p.add_argument("--puerto", type=int, default=8800)
    p.add_argument("--puerto-libre", action="store_true", help="si el puerto está ocupado, usa otro")
    p.add_argument("--edicion", choices=("clasica", "colombia"), default=os.environ.get("PODEROSO_EDICION") or "clasica")
    p.add_argument("--puerto-srt", type=int, help="primer puerto SRT: 9001, o 9100 en la edición colombia")
    p.add_argument("--host-srt", default="0.0.0.0")
    p.add_argument("--baja", action="store_true", help="960x540 para pruebas")
    p.add_argument("--demo", action="store_true", help="arranca con cámaras simuladas")
    p.add_argument("--camaras-demo", default="")
    p.add_argument("--diagnostico", action="store_true")
    p.add_argument("--con-padre", action="store_true", help="se cierra si el lanzador desaparece")
    a = p.parse_args()
    os.environ["PODEROSO_EDICION"] = a.edicion  # antes de importar lo demás: define carpetas y textos
    a.puerto_srt = a.puerto_srt or (9100 if a.edicion == "colombia" else 9001)

    if os.environ.get("OBS_DEPURAR", "").isdigit():
        # Para la compilación: si algo se cuelga, dice en qué línea está cada hilo
        import faulthandler
        faulthandler.enable()
        faulthandler.dump_traceback_later(int(os.environ["OBS_DEPURAR"]), repeat=True)

    # Los programas auxiliares se abren desde aquí (ver SIN_COPIA)
    for k in ("OBS_DATOS", "OBS_VIDEOS"):
        if os.environ.get(k):
            os.environ[k] = os.path.abspath(os.environ[k])
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    if a.diagnostico:
        from .diagnostico import informe
        from .gst import preparar_decodificadores
        logging.basicConfig(level=logging.ERROR)
        preparar_decodificadores()
        print(informe(a.baja), flush=True)
        os._exit(0)   # sin esperar a hilos de GStreamer que ya no hacen falta

    sys.setswitchinterval(0.002)
    from .config import Config
    cfg = Config()
    log = logging.getLogger("poderoso")
    log.setLevel(logging.INFO)
    f = SinClaves(cfg)
    for h in (logging.StreamHandler(sys.stderr),
              logging.handlers.RotatingFileHandler(cfg.ruta("registro.log"), maxBytes=1_000_000, backupCount=2, encoding="utf-8")):
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        h.addFilter(f)
        log.addHandler(h)

    from .motor import Motor
    from .web import Servidor
    m = Motor(cfg, a.baja, a.host_srt, a.puerto_srt)
    try:
        s = Servidor(m, a.puerto)
    except OSError:
        if not a.puerto_libre:
            print(f"El puerto {a.puerto} está ocupado", file=sys.stderr)
            return 1
        s = Servidor(m, 0)
    m.iniciar()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    print(f"LISTO http://127.0.0.1:{s.puerto}/", flush=True)
    if a.demo:
        m.iniciar_demo([int(x) for x in a.camaras_demo.split(",")] if a.camaras_demo else None)

    fin = threading.Event()
    for x in (signal.SIGTERM, signal.SIGINT):
        signal.signal(x, lambda *_: fin.set())
    padre = os.getppid()
    while not fin.wait(0.5):
        if a.con_padre and os.getppid() != padre:
            break
    log.info("Cerrando")
    s.shutdown()
    m.cerrar()
    # Algunos hilos de GStreamer pueden seguir vivos: todo ya quedó guardado
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
